"""Welcome page and existing session API, without an ERP connection."""
import secrets
from pathlib import Path
from tempfile import TemporaryDirectory

from django.contrib.auth import get_user_model
from django.test import Client, TestCase, override_settings


@override_settings(MODE="local", NIST_ONLY=True, ROOT_URLCONF="config.shared_urls")
class WelcomeTests(TestCase):
    def setUp(self):
        self.client = Client(enforce_csrf_checks=True)
        self.password = secrets.token_urlsafe(24)
        self.account = get_user_model().objects.create_user("welcome-test", password=self.password)

    def credentials(self):
        return {"username": self.account.username, "password": self.password}

    def test_public_landing_is_separate_from_home_and_never_accepts_passwords(self):
        with TemporaryDirectory() as tmp, self.settings(DIST=Path(tmp)):
            root = Path(tmp)
            (root / "welcome").mkdir()
            (root / "index.html").write_text("portal")
            (root / "welcome/index.html").write_text("public")
            for url, expected in [("/welcome/", b"public"), ("/home", b"portal")]:
                response = self.client.get(url)
                self.assertEqual(response.status_code, 200)
                self.assertIn("no-store", response["Cache-Control"])
                self.assertEqual(b"".join(response.streaming_content), expected)
            self.assertEqual(self.client.head("/welcome/").status_code, 200)
            token = self.client.get("/api/session/").json()["csrf"]
            self.assertEqual(self.client.post("/welcome/", {}, HTTP_X_CSRFTOKEN=token).status_code, 405)

    def test_csrf_and_authenticated_review_access(self):
        path = "/api/session/"
        initial = self.client.get(path).json()
        self.assertIsNone(initial["user"])
        self.assertEqual(initial["roles"], [])
        self.assertEqual(self.client.get("/api/reviews/").status_code, 401)
        self.assertEqual(self.client.post(path, self.credentials(), content_type="application/json").status_code, 403)
        response = self.client.post(path, self.credentials(), content_type="application/json",
                                    HTTP_X_CSRFTOKEN=initial["csrf"])
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.client.get(path).json()["user"]["name"], self.account.username)
        self.assertEqual(self.client.get("/api/reviews/").status_code, 200)
        self.assertEqual(self.client.delete(path).status_code, 403)
        self.assertEqual(self.client.delete(path, HTTP_X_CSRFTOKEN=response.json()["csrf"]).status_code, 204)
        self.assertIsNone(self.client.get(path).json()["user"])
        self.assertEqual(self.client.get("/api/reviews/").status_code, 401)

    def test_wrong_password_and_showcase_role_cannot_open_local_workspace(self):
        token = self.client.get("/api/session/").json()["csrf"]
        for data in [{"key": "manager"}, {**self.credentials(), "password": secrets.token_urlsafe(24)}]:
            res = self.client.post("/api/session/", data, content_type="application/json", HTTP_X_CSRFTOKEN=token)
            self.assertIn(res.status_code, [400, 401])
            self.assertIsNone(self.client.get("/api/session/").json()["user"])
        self.assertEqual(self.client.put("/api/session/", {}, content_type="application/json",
                                         HTTP_X_CSRFTOKEN=token).status_code, 405)

    def password_login(self, payload=None):
        csrf = self.client.get("/api/session/").json()["csrf"]
        return self.client.post("/api/session/password/", payload or self.credentials(),
                                content_type="application/json", HTTP_X_CSRFTOKEN=csrf)

    def test_installer_requires_password_session_even_for_legacy_bookmark(self):
        with TemporaryDirectory() as tmp, self.settings(INSTALLER=Path(tmp) / "sample.zip"):
            from django.conf import settings
            settings.INSTALLER.write_bytes(b"test artifact")
            urls = ("/api/downloads/installer/", "/ERP-Copilot.zip")
            for url in urls:
                self.assertEqual(self.client.get(url).status_code, 401)
                self.assertEqual(self.client.head(url).status_code, 401)
            self.client.force_login(self.account)
            self.assertFalse(self.client.get("/api/session/").json()["password_verified"])
            for url in urls:
                self.assertEqual(self.client.get(url).status_code, 403)
            self.assertEqual(self.password_login({"key": "manager"}).status_code, 400)
            self.assertEqual(self.password_login({**self.credentials(), "password": secrets.token_urlsafe()}).status_code, 401)
            self.assertEqual(self.client.get(urls[0]).status_code, 403)
            logged_in = self.password_login()
            self.assertEqual(logged_in.status_code, 200)
            self.assertTrue(self.client.get("/api/session/").json()["password_verified"])
            for url in urls:
                res = self.client.get(url)
                self.assertEqual(res.status_code, 200)
                self.assertEqual(res["Content-Type"], "application/zip")
                self.assertIn('attachment', res["Content-Disposition"])
                self.assertIn("no-store", res["Cache-Control"])
                self.assertEqual(b"".join(res.streaming_content), b"test artifact")
            self.assertEqual(self.client.delete("/api/session/", HTTP_X_CSRFTOKEN=logged_in.json()["csrf"]).status_code, 204)
            for url in urls:
                self.assertEqual(self.client.get(url).status_code, 401)

    def test_password_endpoint_rejects_csrf_bypass_and_missing_package(self):
        with TemporaryDirectory() as tmp, self.settings(INSTALLER=Path(tmp) / "missing.zip"):
            res = self.client.post("/api/session/password/", self.credentials(), content_type="application/json")
            self.assertEqual(res.status_code, 403)
            self.assertEqual(self.password_login().status_code, 200)
            self.assertFalse(self.client.get("/api/session/").json()["installer_available"])
            self.assertEqual(self.client.get("/api/downloads/installer/").status_code, 404)

    @override_settings(MODE="showcase")
    def test_showcase_password_cannot_choose_role_or_external_user(self):
        from unittest.mock import patch
        with patch("workspace.login.auth.production_login") as login:
            self.assertEqual(self.password_login({"key":"manager"}).status_code, 400)
            self.assertEqual(self.password_login().status_code, 403)
            with patch("workspace.login.check_showcase_origin"):
                self.assertEqual(self.password_login().status_code, 401)
            login.assert_not_called()
