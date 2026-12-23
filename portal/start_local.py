"""Run the NIST workspace or connect to the dedicated read-only ERPNext demo."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
ENV = ROOT / ".venv"
PYTHON = ENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def prepare():
    npm = shutil.which("npm.cmd" if os.name == "nt" else "npm")
    if not npm:
        raise SystemExit("Node.js 24와 npm 설치 후 새 터미널에서 다시 실행하세요.")
    if not PYTHON.is_file():
        subprocess.run([sys.executable, "-m", "venv", str(ENV)], check=True)
    if not (ENV / "pyvenv.cfg").is_file():
        raise SystemExit("portal/.venv의 Python 가상환경을 확인하세요.")
    if subprocess.run([str(PYTHON), "-c", "import pip"], stderr=subprocess.DEVNULL).returncode:
        subprocess.run([str(PYTHON), "-m", "ensurepip"], check=True)
    subprocess.run([str(PYTHON), "-m", "pip", "install", "-r", "requirements.txt"], check=True)
    subprocess.run([npm, "ci"], cwd=ROOT / "web", check=True)
    subprocess.run([npm, "run", "build"], cwd=ROOT / "web", check=True)


def serve(port):
    import django
    from django.conf import settings
    from django.contrib.auth import get_user_model
    from django.core.management import call_command

    django.setup()
    if settings.ERP_WRITE or (not settings.NIST_ONLY and settings.MODE != "showcase"):
        raise SystemExit("로컬 모드 설정을 확인하세요.")
    call_command("migrate", interactive=False, verbosity=0)
    call_command("load_nist")
    if settings.MODE == "local" and not get_user_model().objects.filter(is_active=True).exists():
        print("이 컴퓨터에서만 사용할 로그인 계정을 만드세요. 이메일은 생략할 수 있습니다.")
        call_command("createsuperuser")
        if not get_user_model().objects.filter(is_active=True).exists():
            return
    print(f"브라우저에서 http://127.0.0.1:{port}/ 를 여세요. 종료는 Ctrl+C입니다.", flush=True)
    call_command("runserver", f"127.0.0.1:{port}", use_reloader=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--setup", action="store_true", help="의존성을 다시 설치하고 Vue를 빌드합니다.")
    demo = parser.add_mutually_exclusive_group()
    demo.add_argument("--showcase-erp", action="store_true", help="실행 중인 전용 ERPNext에 연결해 전체 시연을 엽니다. ERP는 읽기 전용입니다.")
    demo.add_argument("--showcase-login", action="store_true", help="시연 ERP를 계정 확인에만 사용합니다.")
    parser.add_argument("--port", type=int, default=18350)
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("포트는 1~65535 사이로 입력하세요.")
    showcase = args.showcase_login or args.showcase_erp
    if showcase and args.port != 18350:
        parser.error("시연 계정 로그인은 18350 포트에서만 가능합니다.")
    os.chdir(ROOT)
    # Keep employee ERP settings and the local data store separate even in a reused terminal.
    os.environ.update(DJANGO_SETTINGS_MODULE="config.settings", PORTAL_MODE="showcase" if showcase else "local",
                      PORTAL_NIST_ONLY="0" if args.showcase_erp else "1", PORTAL_ERP_WRITE="0")
    if args.setup or not PYTHON.is_file() or not (ROOT / "web/dist/index.html").is_file():
        prepare()
    if Path(sys.prefix).resolve() != ENV.resolve():
        command = [str(PYTHON), str(ROOT / "start_local.py"), "--port", str(args.port)]
        if showcase:
            command.append("--showcase-erp" if args.showcase_erp else "--showcase-login")
        return subprocess.call(command)
    serve(args.port)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        pass
    except subprocess.CalledProcessError as error:
        sys.exit(error.returncode)
