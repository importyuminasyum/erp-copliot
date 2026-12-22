"""전용 시연의 준비 상태를 확인한다. --install 때만 없는 의존성을 설치한다."""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
REQUIREMENTS = ("backend/requirements.txt", "erp/requirements.txt")
WINDOWS = os.name == "nt"


def run(*args, cwd=None, install=False):
    # 시연 실행기와 같은 로컬 Docker 컨텍스트를 사용한다. 외부 도구의 출력에는
    # 저장소 주소·인증 정보 등이 섞일 수 있어 성공 여부와 필요한 값만 내부에서 읽는다.
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith((
        "DOCKER_HOST", "DOCKER_CONTEXT", "DOCKER_TLS", "COMPOSE_", "ERP_", "COPILOT_",
        "VITE_", "AUTH_", "DATABASE_URL", "SHOWCASE_", "PYTHONPATH", "PYTHONHOME",
        "PIP_TARGET", "PIP_PREFIX", "PIP_USER", "NPM_CONFIG_PREFIX",
    ))}
    env.update(PIP_DISABLE_PIP_VERSION_CHECK="1", NPM_CONFIG_UPDATE_NOTIFIER="false",
               NPM_CONFIG_LOGS_MAX="0")
    try:
        result = subprocess.run(
            args, cwd=cwd or ROOT, env=env, timeout=1200 if install else 25,
            stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL if install else subprocess.PIPE,
            encoding="utf-8", errors="replace",
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return (result.stdout or "").strip() if result.returncode == 0 else None


def report(ok, label, hint):
    print(f"[준비] {label}" if ok else f"[확인 필요] {label} · {hint}", flush=True)
    return bool(ok)


def docker_ready():
    docker = shutil.which("docker")
    host = docker and run(docker, "context", "inspect", "--format", "{{.Endpoints.docker.Host}}")
    if not host or not host.startswith(("unix:///", "npipe:////./pipe/")):
        return report(False, "로컬 Docker", "Docker Desktop을 설치하고 로컬 컨텍스트를 선택하세요.")
    linux = run(docker, "info", "--format", "{{.OSType}}") == "linux"
    compose = run(docker, "compose", "version", "--short") or ""
    engine_ok = report(linux, "로컬 Docker", "Docker Desktop을 켜고 Linux 컨테이너를 사용하세요.")
    compose_ok = report(re.match(r"^v?(?:[2-9]|\d{2,})\.", compose),
                        "Docker Compose", "Docker Compose v2 이상을 확인하세요.")
    return engine_ok and compose_ok


def python_packages(python):
    """pip check가 놓치는 직접 의존성 누락과 고정 버전 불일치도 확인한다."""
    data = run(python, "-I", "-B", "-m", "pip", "list", "--local", "--format=json")
    if not data:
        return False
    try:
        installed = {pkg["name"].lower().replace("_", "-"): pkg["version"] for pkg in json.loads(data)}
        required = {}
        for file in REQUIREMENTS:
            for line in (ROOT / file).read_text(encoding="utf-8").splitlines():
                pin = line.partition("#")[0].strip()
                if pin:
                    name, version = pin.split("==")
                    key = name.partition("[")[0].lower().replace("_", "-")
                    required[key] = version
                    if key == "psycopg" and "[binary]" in name:
                        required["psycopg-binary"] = version
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return False
    valid = True
    for name, version in required.items():
        actual = installed.get(name)
        if actual == version:
            continue
        valid = False
        numeric = r"[0-9]{1,6}(?:\.[0-9]{1,6}){0,4}"
        if re.fullmatch(r"[a-z0-9][a-z0-9.-]{0,60}", name) and re.fullmatch(numeric, version):
            state = "누락" if actual is None else "설치 버전 불일치"
            if isinstance(actual, str) and re.fullmatch(numeric, actual):
                state = f"설치 {actual}"
            print(f"  · {name} {state} / 필요 {version}")
    if not valid:
        return False
    return run(python, "-I", "-B", "-m", "pip", "check") is not None


def backend_ready(install):
    venv = ROOT / "backend/.venv"
    python = venv / ("Scripts/python.exe" if WINDOWS else "bin/python")
    missing = not os.path.lexists(venv)
    if missing:
        if not install:
            return report(False, "backend/.venv 없음", "--install 옵션으로 준비하세요.")
        if not all((ROOT / file).is_file() for file in REQUIREMENTS):
            return report(False, "Python 설치 파일 누락", "ZIP을 새 폴더에 다시 풀어 주세요.")
        print("전용 Python 환경을 만드는 중입니다.", flush=True)
        if run(sys.executable, "-I", "-m", "venv", str(venv), install=True) is None:
            return report(False, "가상환경 생성 실패", "Python 3.12 venv와 폴더 쓰기 권한을 확인하세요.")
    verify = ("import sys, pathlib; sys.exit(not (sys.version_info[:2] == (3, 12) and "
              "sys.prefix != sys.base_prefix and pathlib.Path(sys.prefix).samefile(sys.argv[1])))")
    if not python.is_file() or run(str(python), "-I", "-B", "-c", verify, str(venv)) is None:
        return report(False, "backend/.venv", "기존 폴더는 유지합니다. 새 폴더에서 Python 3.12로 준비하세요.")
    if missing:
        print("Python 패키지를 설치하는 중입니다.", flush=True)
        if run(str(python), "-I", "-m", "pip", "install", "-r", REQUIREMENTS[0],
               "-r", REQUIREMENTS[1], install=True) is None:
            return report(False, "Python 패키지 설치 실패", "인터넷 연결을 확인하고 새 폴더에서 다시 준비하세요.")
    return report(python_packages(str(python)), "Python 패키지",
                  "backend/.venv의 누락이나 버전 충돌을 확인하세요. 기존 환경은 자동 수정하지 않습니다.")


def frontend_packages(front):
    """npm ci 없이 직접 의존성과 개발 도구가 잠금 파일의 버전대로 있는지 확인한다."""
    def read(path):
        return json.loads(path.read_text(encoding="utf-8"))

    try:
        manifest = read(front / "package.json")
        packages = read(front / "package-lock.json")["packages"]
        for group in ("dependencies", "devDependencies"):
            if not manifest[group] or manifest[group] != packages[""][group]:
                return False
            for name in manifest[group]:
                key = "node_modules/" + name
                if read(front / key / "package.json")["version"] != packages[key]["version"]:
                    return False
    except (OSError, ValueError, TypeError, KeyError):
        return False
    return True


def frontend_ready(install):
    node = shutil.which("node")
    npm = shutil.which("npm.cmd" if WINDOWS else "npm")
    version = re.fullmatch(r"v(\d+)\.(\d+)\.\d+", (node and run(node, "--version")) or "")
    node_ok = version and tuple(map(int, version.groups())) >= (22, 13)
    if node_ok and version[1] != "24":
        print("[권장] 시연에는 Node.js 24를 권장합니다.")
    report(node_ok, "Node.js", "Node.js 24를 설치하세요. 최소 버전은 22.13입니다.")
    npm_ok = report(npm and run(npm, "--version"), "npm", "Node.js 설치와 npm 실행 경로를 확인하세요.")
    front = ROOT / "frontend"
    if not os.path.lexists(front / "node_modules"):
        if not install or not node_ok or not npm_ok:
            return report(False, "frontend/node_modules 없음", "Node.js와 npm 확인 후 --install로 준비하세요.")
        if not all((front / name).is_file() for name in ("package.json", "package-lock.json")):
            return report(False, "화면 설치 파일 누락", "ZIP을 새 폴더에 다시 풀어 주세요.")
        print("화면 패키지를 설치하는 중입니다.", flush=True)
        if run(npm, "ci", "--no-fund", "--no-audit", cwd=front, install=True) is None:
            return report(False, "화면 패키지 설치 실패", "인터넷 연결과 frontend/package-lock.json을 확인하세요.")
    packages_ok = report(frontend_packages(front), "화면 패키지",
                         "frontend/node_modules의 누락이나 버전을 확인하세요. 기존 폴더는 자동 수정하지 않습니다.")
    return bool(node_ok and npm_ok and packages_ok)


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    if args not in ([], ["--install"]):
        print("사용법  python3.12 scripts/showcase_setup.py [--install]")
        return 0 if args in (["--help"], ["-h"]) else 2
    install = bool(args)
    print("시연 설치 준비 · 없는 패키지 폴더만 생성합니다." if install else "시연 준비 점검 · 설치하지 않습니다.")
    python = report(sys.version_info[:2] == (3, 12), "Python 3.12",
                    "Python 3.12로 실행하세요. Windows에서는 py -3.12를 사용하세요.")
    docker = docker_ready()
    backend = backend_ready(install and python)
    frontend = frontend_ready(install)
    if python and docker and backend and frontend:
        print("시연을 시작할 준비가 됐습니다. docs/showcase.md의 실행 방법을 확인하세요.")
        return 0
    print("위 항목을 확인한 뒤 다시 점검하세요. 도움이 필요하면 docs/showcase.md를 참고하세요.")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
