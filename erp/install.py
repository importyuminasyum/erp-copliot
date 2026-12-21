"""ERP Copilot — ERPNext 한 번에 설치 (Windows용. 맥·리눅스에서도 동작)

    Windows : erp\\install.bat   (또는  py -3 erp\\install.py)
    맥      : ./erp/install.sh  (같은 일을 하는 bash 버전)

결과: http://localhost:8080 에 ERPNext v16 + ETA 로보틱스(가상) 데이터 + ERP Copilot 메뉴
다시 실행해도 안전합니다 (이미 된 단계는 건너뜀).
    SKIP_DOCKER=1   도커 단계 없이 설정·데이터만 (이미 떠 있는 ERPNext에)
    ERP_URL=...     ERPNext 주소 (기본 http://localhost:8080)
"""
import os
import shutil
import subprocess
import sys
import venv
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ERP = ROOT / "erp"
FD_DIR = ERP / ".frappe_docker"  # .gitignore 대상
FD_COMMIT = "5f553cca6b45e22c375e52dd7826e1b8a5252e86"  # frappe/erpnext:v16.63.0 을 쓰는 pwd.yml
COMPOSE = ["docker", "compose", "-p", "erpcopilot", "-f", str(FD_DIR / "pwd.yml")]

os.environ.setdefault("ERP_URL", "http://localhost:8080")
os.environ["PYTHONUTF8"] = "1"  # 하위 프로세스도 한글 출력
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")


def say(msg: str):
    print(f"\n▶ {msg}", flush=True)


def die(msg: str):
    print(f"\n✖ {msg}", file=sys.stderr, flush=True)
    sys.exit(1)


def run(cmd: list[str], **kw) -> subprocess.CompletedProcess:
    r = subprocess.run(cmd, **kw)
    if r.returncode != 0:
        die(f"실패: {' '.join(cmd)}")
    return r


def out(cmd: list[str]) -> str:
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace").stdout.strip()


def ok(cmd: list[str]) -> bool:
    try:
        return subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0
    except FileNotFoundError:
        return False


def docker_part():
    say("도커 확인")
    if not shutil.which("docker"):
        die("Docker Desktop을 먼저 설치해 주세요: https://www.docker.com/products/docker-desktop/")
    if not ok(["docker", "info"]):
        die("Docker가 꺼져 있어요. Docker Desktop을 실행하고 'Engine running'이 된 뒤 다시 해 주세요.")
    if not ok(["docker", "compose", "version"]):
        die("docker compose 가 없어요. Docker Desktop을 최신으로 업데이트해 주세요.")
    if not shutil.which("git"):
        die("git 이 필요해요: https://git-scm.com/download/win")

    say("ERPNext 설치 파일 받기 (frappe_docker, 고정 버전)")
    if not (FD_DIR / ".git").exists():
        # Windows에서 줄바꿈이 바뀌면 컨테이너 안 스크립트가 깨지므로 autocrlf 끔
        run(["git", "clone", "--quiet", "-c", "core.autocrlf=false",
             "https://github.com/frappe/frappe_docker.git", str(FD_DIR)])
    subprocess.run(["git", "-C", str(FD_DIR), "fetch", "--quiet", "origin", FD_COMMIT], stderr=subprocess.DEVNULL)
    run(["git", "-C", str(FD_DIR), "checkout", "--quiet", FD_COMMIT])

    say("ERPNext 컨테이너 시작 (처음엔 이미지 내려받기로 몇 분 걸려요)")
    run(COMPOSE + ["up", "-d"])

    # 웹서버는 사이트 생성(create-site)보다 먼저 켜진다 → 사이트 생성이 끝날 때까지 기다린다
    say("ERPNext 사이트 만드는 중 (처음엔 5~10분)")
    cs = out(COMPOSE + ["ps", "-a", "-q", "create-site"])
    if cs:
        code = out(["docker", "wait", cs])
        if code != "0":
            r = subprocess.run(["docker", "logs", cs], capture_output=True, text=True, encoding="utf-8", errors="replace")
            logs = r.stdout + r.stderr
            if "already exists" in logs:
                print("  사이트가 이미 있어요 — 계속 진행")
            else:
                print(logs[-3000:])
                die("ERPNext 사이트 만들기 실패 (위 로그 참고)")
        print("  사이트 준비 완료")


def venv_python() -> str:
    d = ERP / ".venv"
    py = d / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if not py.exists():
        venv.create(d, with_pip=True)
    return str(py)


def main():
    if os.environ.get("SKIP_DOCKER") != "1":
        docker_part()

    say("파이썬 준비")
    py = venv_python()
    run([py, "-m", "pip", "install", "--quiet", "--disable-pip-version-check", "-r", str(ERP / "requirements.txt")])

    say("첫 설정 (설치 마법사 · 관리자 비밀번호)")
    run([py, str(ERP / "setup_site.py")], cwd=ROOT)

    say("가상 데이터 넣기 (ETA 로보틱스)")
    run([py, str(ERP / "seed" / "seed_erpnext.py")], cwd=ROOT)

    say("ERPNext 안에 ERP Copilot 메뉴 만들기")
    run([py, str(ERP / "setup_menu.py")], cwd=ROOT)

    url = os.environ["ERP_URL"]
    print(f"""
✔ 끝났어요.
  ERPNext 관리자 화면 : {url}   (아이디 Administrator, 비밀번호는 .env 의 ERP_PASSWORD)
  ERP Copilot 메뉴    : ERPNext 왼쪽 'Quality' 메뉴 아래, 또는 {url}/desk/erp-copilot
  멈추기              : docker compose -p erpcopilot -f erp/.frappe_docker/pwd.yml stop
  다시 켜기           : docker compose -p erpcopilot -f erp/.frappe_docker/pwd.yml start
  완전히 지우기       : docker compose -p erpcopilot -f erp/.frappe_docker/pwd.yml down -v
""")


if __name__ == "__main__":
    if sys.version_info < (3, 10):
        die("Python 3.10 이상이 필요해요: https://www.python.org/downloads/")
    main()
