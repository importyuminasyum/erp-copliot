"""Read-only showcase ERP with a disposable Copilot DB. Run from portal/, port 18350 free."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.update(PORTAL_MODE="showcase", PORTAL_ERP_WRITE="0", DJANGO_SETTINGS_MODULE="config.settings")
from django.conf import settings
from django.core.management import call_command
from django.test.testcases import LiveServerThread, _StaticFilesHandler
import django


class IsolatedServer(LiveServerThread.server_class):
    def __init__(self, *args, **kwargs):
        kwargs["allow_reuse_address"] = True
        super().__init__(*args, **kwargs)


def main():
    with tempfile.TemporaryDirectory() as stage:
        settings.DATABASES["default"]["NAME"] = Path(stage) / "tmp.sqlite3"
        settings.STATIC_URL = "/static/"
        django.setup()
        if settings.MODE != "showcase" or settings.ERP_WRITE:
            raise SystemExit("읽기 전용 시연 ERP가 필요합니다.")
        call_command("migrate", interactive=False, verbosity=0)
        call_command("load_nist")
        if not settings.NIST_ONLY:
            call_command("loaddata", "sample_reviews")
        server = LiveServerThread("127.0.0.1", _StaticFilesHandler, port=18350)
        server.server_class = IsolatedServer
        server.daemon = True
        server.start()
        if not server.is_ready.wait(15) or server.error:
            raise SystemExit(str(server.error or "시연 포트를 확인하세요."))
        failures = []
        suite = ["products", "nist"] if settings.NIST_ONLY else [
            "products", "handoffs", "failure-impact", "journey", "flow", "agent", "approval", "smoke", "workbench", "drawing-handoff", "presentation"]
        env = dict(os.environ, DISPOSABLE_HANDOFF_TEST="1")
        (ROOT / ".state" / "ui").mkdir(exist_ok=True)
        try:
            for name in suite:
                try:
                    subprocess.run(["node", f"tests/{name}.mjs"], cwd=ROOT/"web", env=env, check=True, timeout=200)
                except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
                    failures.append(name)
                else:
                    print("PASS", name, flush=True)
        finally:
            server.terminate()
        if failures:
            raise SystemExit("실패한 시나리오 " + ", ".join(failures))


if __name__ == "__main__":
    main()
