"""Run explicitly after building Vue. Uses Django's disposable test DB, never ERPNext."""
import os
import secrets
import subprocess
from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import LiveServerTestCase, override_settings


@override_settings(MODE="local", NIST_AI=False, STATIC_URL="/static/")
class ReviewBrowser(LiveServerTestCase):
    fixtures = ["nist.json.gz", "processes.json", "sample_reviews.json"]

    def test_two_employees(self):
        password = secrets.token_urlsafe()
        for name in ("reviewer", "colleague"):
            get_user_model().objects.create_user(name, password=password)
        subprocess.run(
            ["node", "tests/reviews.mjs"], cwd=settings.BASE_DIR / "web",
            env={**os.environ, "TEST_BASE": self.live_server_url, "TEST_PASSWORD": password},
            check=True, timeout=85,
        )
