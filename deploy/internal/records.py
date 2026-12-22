"""사내 Docker records 전용. 중지된 API를 확인하고 로컬 전용 ZIP을 새로 만든다."""
import argparse
import hashlib
import os
import re
import sqlite3
import stat
import subprocess
import sys
import tempfile
from contextlib import closing
from pathlib import Path
from zipfile import BadZipFile, ZipFile, ZIP_STORED

HERE = Path(__file__).resolve().parent
DBS = ("copilot.db", "agent_checkpoints.db")
UPLOAD = re.compile(r"uploads/[a-f0-9]{12}\.pdf")
MANIFEST = "sha256-v1.txt"


class Stop(Exception):
    pass


def _copy(source, dest):
    checksum = hashlib.sha256()
    while block := source.read(1024 * 1024):
        checksum.update(block)
        dest.write(block)
    return checksum.hexdigest()


def _pack(root, output):
    """컨테이너 내부에서만 호출한다. 원본 볼륨은 읽기 전용이며 SQLite 연결도 하지 않는다."""
    uploads = root / "uploads"
    if uploads.is_symlink() or not uploads.is_dir():
        raise Stop("첨부 폴더를 확인하세요.")
    for db in DBS:
        for suffix in ("-wal", "-journal"):
            sidecar = root / (db + suffix)
            if sidecar.is_symlink() or (sidecar.exists() and sidecar.stat().st_size):
                raise Stop("SQLite 쓰기 기록이 남아 있습니다. 파일을 삭제하지 말고 정상 종료 상태를 확인하세요.")
    hashes = []
    with ZipFile(output, "w", compression=ZIP_STORED) as archive:
        for name in [*DBS, *sorted("uploads/" + f.name for f in uploads.iterdir())]:
            path = root / name
            if (name not in DBS and not UPLOAD.fullmatch(name)) or not stat.S_ISREG(path.lstat().st_mode):
                raise Stop("지원하지 않는 첨부 또는 링크가 있습니다.")
            with path.open("rb") as src, archive.open(name, "w", force_zip64=True) as dst:
                hashes.append(_copy(src, dst) + "  " + name + "\n")
        archive.writestr(MANIFEST, "".join(hashes))


def _check_sqlite(root):
    """검증용 복사본만 읽는다. 첫 실행 전에는 체크포인트 파일이 비어 있을 수 있다."""
    registered = False
    for name, expected in zip(DBS, ({"audit_logs", "change_requests", "run_access"}, {"checkpoints", "writes"})):
        path = root / name
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
            if db.execute("PRAGMA integrity_check(1)").fetchall() != [("ok",)]:
                raise Stop("SQLite 무결성 검사를 통과하지 못했습니다.")
            tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if name == DBS[1] and path.stat().st_size == 0 and not registered:
                continue
            if not expected <= tables:
                raise Stop("DB 구조를 확인할 수 없습니다. 사용 중인 버전과 백업을 확인하세요.")
            if name == DBS[0]:
                registered = db.execute("SELECT 1 FROM run_access LIMIT 1").fetchone() is not None
                records = db.execute("SELECT run_id FROM run_access WHERE deleted_at IS NULL")
                if {f"{run}.pdf" for run, in records} != {f.name for f in (root / "uploads").iterdir()}:
                    raise Stop("원본 등록 내역과 보관된 첨부가 일치하지 않습니다.")


def verify(archive_path, destination=None):
    """검증이 끝난 후에만 새 폴더를 만든다. 기존 폴더는 비어 있어도 거절한다."""
    if destination and (destination.exists() or destination.is_symlink()):
        raise Stop("복구할 새 폴더 이름을 지정하세요. 기존 경로에는 쓰지 않습니다.")
    parent = destination.parent if destination else archive_path.parent
    with tempfile.TemporaryDirectory(dir=parent) as temp, ZipFile(archive_path) as archive:
        stage = Path(temp).resolve()
        (stage / "uploads").mkdir(mode=0o700)
        entries = archive.infolist()
        names = {entry.filename for entry in entries}
        if not {MANIFEST, *DBS} <= names or len(entries) != len(names):
            raise Stop("백업의 필수 파일이 없거나 중복된 항목이 있습니다.")
        hashes = []
        for entry in entries:
            name = entry.filename
            if (name != entry.orig_filename or entry.compress_type != ZIP_STORED
                    or stat.S_ISLNK(entry.external_attr >> 16)
                    or (name not in (*DBS, MANIFEST) and not UPLOAD.fullmatch(name))):
                raise Stop("지원하지 않는 백업 항목입니다.")
            if name != MANIFEST:
                with archive.open(entry) as src, (stage / name).open("xb") as dst:
                    os.fchmod(dst.fileno(), 0o600)
                    hashes.append(_copy(src, dst) + "  " + name + "\n")
        expected = "".join(hashes).encode()
        if archive.getinfo(MANIFEST).file_size != len(expected) or archive.read(MANIFEST) != expected:
            raise Stop("파일 목록 또는 SHA-256이 일치하지 않습니다.")
        _check_sqlite(stage)
        if destination:
            destination.mkdir(mode=0o700)
            for member in (*DBS, "uploads"):
                (stage / member).rename(destination / member)


def _docker(*args):
    return subprocess.check_output(["docker", *args], text=True, stderr=subprocess.DEVNULL).strip()


def backup(archive, env_file, project):
    if archive.exists() or archive.is_symlink():
        raise Stop("기존 백업은 덮어쓸 수 없습니다. 새 파일 이름을 지정하세요.")
    host = _docker("context", "inspect", "--format", "{{.Endpoints.docker.Host}}")
    if not host.startswith("unix://") or not os.getenv("DOCKER_HOST", host).startswith("unix://"):
        raise Stop("로컬 Docker 소켓에서만 백업할 수 있습니다.")
    api = _docker("compose", "-p", project, "--env-file", env_file, "-f", str(HERE / "compose.yaml"),
                  "ps", "--all", "--quiet", "api")
    if not re.fullmatch("[a-f0-9]{12,64}", api):
        raise Stop("중지된 단일 사내 API 컨테이너가 필요합니다. 프로젝트 이름을 확인하세요.")
    template = ('{{.State.Status}} {{.Image}} {{range .Mounts}}'
                '{{if eq .Destination "/var/lib/copilot"}}{{.Name}}{{end}}{{end}}')
    status, image, volume = _docker("inspect", "--format", template, api).split()
    if status != "exited" or volume != project + "_records" or _docker("ps", "-q", "--filter", "volume=" + volume):
        raise Stop("전용 records 볼륨과 서비스 중지 상태를 확인하세요.")
    # 트랜잭션 파일을 누락하지 않도록 중지된 API와 동일한 이미지로 읽고, 원본은 읽기 전용으로 마운트한다.
    command = ["docker", "run", "--rm", "-i", "--pull=never", "--network=none", "--read-only",
               "--cap-drop=ALL", "--security-opt=no-new-privileges", "--mount",
               f"type=volume,source={volume},target=/records,readonly,volume-nocopy",
               "--entrypoint", "python", image, "-", "_pack"]
    with tempfile.NamedTemporaryFile(dir=archive.parent) as out, Path(__file__).open("rb") as script:
        subprocess.run(command, stdin=script, stdout=out, stderr=subprocess.DEVNULL, check=True)
        os.fsync(out.fileno())
        verify(Path(out.name))
        os.link(out.name, archive)  # 같은 파일시스템에 새 이름으로만 게시한다.


def main():
    if sys.argv == ["-", "_pack"]:
        _pack(Path("/records"), sys.stdout.buffer)
        return
    cli = argparse.ArgumentParser(description="사내 Docker 전용 오프라인 백업·검증·복구")
    commands = cli.add_subparsers(dest="command", required=True)
    save = commands.add_parser("backup")
    save.add_argument("--env-file", required=True)
    save.add_argument("--project", default="erp-copilot-internal")
    commands.add_parser("verify")
    restore = commands.add_parser("restore")
    for command in commands.choices.values():
        command.add_argument("archive", type=Path)
    restore.add_argument("destination", type=Path)
    args = cli.parse_args()
    if args.command == "backup":
        backup(args.archive, args.env_file, args.project)
    else:
        verify(args.archive, getattr(args, "destination", None))
    print("무결성 검사와 작업을 마쳤습니다. 접근 권한과 원본·백업 보존 기한을 확인하세요.")


if __name__ == "__main__":
    try:
        main()
    except Stop as exc:
        sys.exit(str(exc))
    except subprocess.CalledProcessError:
        sys.exit("Docker 작업에 실패했습니다. 중지 상태, 이미지, 볼륨과 SQLite 쓰기 기록을 확인하세요.")
    except (OSError, ValueError, sqlite3.Error, BadZipFile, RuntimeError, EOFError):
        sys.exit("작업에 실패했습니다. 저장 공간, 권한, 백업 형식과 DB 상태를 확인하세요.")
