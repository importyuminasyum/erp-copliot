from pathlib import Path
from unittest.mock import patch
from django.contrib.auth import get_user_model
from django.conf import settings
from django.test import TestCase
from rest_framework.test import APIClient
from django.core.files.uploadedfile import SimpleUploadedFile
from config.testing import integrated_portal
from app import auth
from app.erp import active_client, ERPPermissionError
from .session import username
from .models import Activity


@integrated_portal(MODE="local")
class LocalTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.client.force_login(get_user_model().objects.create_user("researcher"))

    def test_local_has_no_erp_fallback(self):
        for path in ("home/inbox/", "workcases/documents/", "workcases/flow/", "batch/"):
            self.assertEqual(self.client.get("/api/" + path).status_code, 403)
        self.assertEqual(self.client.post("/api/agent/ask/", {}, format="json").status_code, 403)

    def test_quality_pdfs(self):
        for file in (settings.BASE_DIR.parent / "backend/samples").glob("QC-*.pdf"):
            with file.open("rb") as stream:
                result = self.client.post("/api/agent/pdf/", {"file":stream})
            self.assertEqual(result.status_code, 200)
            self.assertEqual(result.json()["judgment"]["verdict"], "불합격" if "불합격" in file.name else "합격")
        self.assertEqual(Activity.objects.count(), 2)
        self.assertEqual(self.client.post("/api/agent/pdf/", {"file":SimpleUploadedFile("bad.pdf",b"invalid")}).status_code, 422)
        self.client.force_login(get_user_model().objects.create_user("other"))
        self.assertEqual(self.client.get("/api/history/").json(), [])


@integrated_portal(MODE="showcase")
class SessionTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.client.force_login(get_user_model().objects.create_user(username("staff")))
        state = self.client.session
        state["erp"] = "test"
        state.save()

    def test_no_shortcut_off_showcase(self):
        self.client.logout()
        self.assertEqual(self.client.post("/api/session/", {"key":"buy"}, format="json").status_code, 403)

    @patch("app.auth.resolve", side_effect=auth.AuthError(401,"만료"))
    def test_expired_erp_blocks_even_discussion(self, resolve):
        self.assertEqual(self.client.get("/api/reviews/").status_code, 401)
        self.assertNotIn("erp", self.client.session)

    @patch("app.auth.resolve", return_value=(object(), {"usr":"other"}))
    def test_identity_must_match(self, resolve):
        self.assertEqual(self.client.get("/api/summary/").status_code, 401)

    @patch("app.auth.resolve", return_value=(object(), {"usr":"staff"}))
    def test_recheck_permissions_and_reset(self, resolve):
        with patch("workspace.overview.employee_list", side_effect=ERPPermissionError()):
            response = self.client.get("/api/workcases/documents/", {"team":"설계"})
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json()["numbers"], [])
        self.assertIsNone(auth.identity.get())
        self.assertIsNone(active_client.get())
        self.assertEqual(self.client.get("/api/workcases/flow/", {"team":"생산","number":""}).status_code, 400)
        self.assertEqual(self.client.post("/api/workcases/flow/", {}, format="json").status_code, 405)
        self.assertEqual(resolve.call_count, 3)
