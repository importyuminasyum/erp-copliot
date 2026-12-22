"""Offline WSGI rehearsal with temporary storage. Run in portal/ after building Vue."""
import os
from pathlib import Path
import secrets
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main():
    with tempfile.TemporaryDirectory() as store:
        os.environ.update(DJANGO_SETTINGS_MODULE="config.settings", PORTAL_MODE="erp", PORTAL_NIST_ONLY="0",
                          PORTAL_ERP_WRITE="0", PORTAL_DATA_ROOT=store, PORTAL_HOST="pilot.example.invalid",
                          PORTAL_SECRET=secrets.token_urlsafe(60), PORTAL_ERP_URL="https://erp.example.invalid",
                          PORTAL_TEAMS="품질,생산", PORTAL_PRODUCT_LINKS="", PORTAL_PROGRESS_DIRECTORY="")
        from config.wsgi import application
        from django.conf import settings
        from django.core.management import call_command
        from django.core.checks import run_checks, WARNING
        from django.test import Client
        from django.db import connections
        from app import settings as adapter
        try:
            assert application and not settings.ERP_WRITE and adapter.ERP_READ_ONLY
            assert Path(settings.DATABASES["default"]["NAME"]).parent == Path(store) / "erp"
            call_command("migrate", interactive=False, verbosity=0)
            # Company DNS and preload enrollment are outside this single-host rehearsal.
            for issue in run_checks(include_deployment_checks=True):
                if issue.id in {"security.W005", "security.W021"}:
                    print("Domain policy review:", issue.id)
                elif issue.level >= WARNING:
                    raise RuntimeError(str(issue))
            c = Client(HTTP_HOST=os.environ["PORTAL_HOST"])
            assert c.get("/ready/").status_code == 301
            assert c.get("/ready/", secure=True).json() == {"ready": True}
            session = c.get("/api/session/", secure=True).json()
            assert session["mode"] == "erp" and not session["roles"] and not session["user"]
            assert c.get("/api/handoffs/", secure=True).status_code == 401
            assert c.get("/api/changes/", secure=True).status_code == 401
            assert c.get("/flow", secure=True).status_code == 200
            print("ERP pilot PASS: WSGI, HTTPS, read-only, no demo roles, migrations and Vue")
        finally:
            connections.close_all()


if __name__ == "__main__":
    main()
