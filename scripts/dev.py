"""백엔드 + 화면을 Docker 없이 한 번에 켠다 (Windows용. 맥에서는 ./scripts/dev.sh 와 같음).

    Windows : scripts\\dev.bat   (또는  py -3 scripts\\dev.py)
    → http://localhost:5173 · Ctrl+C 로 둘 다 끔
ERPNext는 Docker로 따로 떠 있어야 합니다 (erp\\install.bat).
"""
import os
import shutil
import signal
import subprocess
import sys
import urllib.request
import venv
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BACK, FRONT = ROOT / "backend", ROOT / "frontend"
os.environ["PYTHONUTF8"] = "1"
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")


def kill_tree(p: subprocess.Popen):
    """프로세스와 그 자식까지 끈다."""
    if p.poll() is not None:
        return
    if os.name == "nt":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True)
        return
    try:
        os.killpg(os.getpgid(p.pid), signal.SIGTERM)
        p.wait(timeout=10)
    except subprocess.TimeoutExpired:
        os.killpg(os.getpgid(p.pid), signal.SIGKILL)
    except ProcessLookupError:
        pass


def main():
    if not (ROOT / ".env").exists():
        sys.exit("✖ .env 가 없어요. 먼저 ERPNext 설치(erp\\install.bat 또는 ./erp/install.sh)를 실행하세요.")
    npm = shutil.which("npm")
    if not npm:
        sys.exit("✖ Node.js가 필요해요: https://nodejs.org (LTS)")

    py = BACK / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    marker = BACK / ".venv" / ".copilot-ready"
    requirements = [BACK / "requirements.txt", BACK / "requirements-dev.txt"]
    if not py.exists() or not marker.exists() or any(r.stat().st_mtime > marker.stat().st_mtime for r in requirements):
        print("▶ 백엔드 의존성 준비", flush=True)
        if not py.exists():
            venv.create(BACK / ".venv", with_pip=True)
        subprocess.run([str(py), "-m", "pip", "install", "--quiet", "--disable-pip-version-check",
                        "-r", str(BACK / "requirements.txt"), "-r", str(BACK / "requirements-dev.txt")], check=True)
        marker.touch()
    if not (FRONT / "node_modules" / "vite" / "package.json").exists():
        print("▶ 화면 준비 (처음 한 번)", flush=True)
        subprocess.run([npm, "ci", "--no-audit", "--no-fund"], cwd=FRONT, check=True)

    try:
        urllib.request.urlopen("http://localhost:11434/api/version", timeout=2)
        print("▶ LLM: Ollama 켜져 있음")
    except OSError:
        print("▶ LLM: Ollama 꺼짐 → 규칙 기반으로 동작")

    def stop(*_):
        raise KeyboardInterrupt

    signal.signal(signal.SIGINT, stop)  # Ctrl+C
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, stop)  # 창 닫기·kill

    print("▶ 백엔드 http://localhost:8001 · 화면 http://localhost:5173  (끄기: Ctrl+C)", flush=True)
    # 각자 새 프로세스 그룹으로 띄워서, 끌 때 자식(npm → vite)까지 한꺼번에 끈다
    group = ({"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt" else {"start_new_session": True})
    back = subprocess.Popen([str(py), "-m", "uvicorn", "app.main:app", "--port", "8001"], cwd=BACK, **group)
    front = subprocess.Popen([npm, "run", "dev", "--", "--strictPort"], cwd=FRONT, **group)
    failed = False
    try:
        while back.poll() is None and front.poll() is None:
            try:
                back.wait(timeout=1)
            except subprocess.TimeoutExpired:
                pass
        failed = any(p.poll() not in (None, 0) for p in (back, front))
    except KeyboardInterrupt:
        pass
    finally:
        for p in (front, back):
            kill_tree(p)
        print("\n끔.")
    if failed:
        sys.exit("서버가 중단됐습니다. 위 로그에서 포트와 설치 상태를 확인하세요.")


if __name__ == "__main__":
    main()
