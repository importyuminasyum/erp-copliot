from unittest.mock import Mock, patch
from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from rest_framework.test import APIClient
from config.testing import integrated_portal
from .models import Activity, InspectionDraft
from .session import username


@integrated_portal(MODE="erp", ERP_WRITE=True, INSPECTION_TEAM="품질")
class DraftTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.erp = Mock()
        self.erp.get_doc.side_effect = self.read
        self.erp.get_list.return_value = []
        self.erp._request.side_effect = self.write
        role = patch("app.auth.resolve")
        self.resolve = role.start()
        self.addCleanup(role.stop)
        self.file = next((settings.BASE_DIR.parent / "backend/samples").glob("QC-2412-003*.pdf"))
        self.login("author")

    def login(self, uid):
        account, _ = get_user_model().objects.get_or_create(username=username(uid))
        self.client.force_login(account)
        session = self.client.session
        session["erp"] = "test"
        session.save()
        self.resolve.return_value = self.erp, dict(usr=uid, teams=["품질"], can_approve=True)

    def read(self, kind, name):
        if kind == "Batch":
            return dict(name=name, item="RD-80", modified="a")
        if kind == "Purchase Receipt":
            return dict(name=name, docstatus=0, modified="a",
                        items=[dict(item_code="RD-80", batch_no="R-2411-07", qty=5)])
        if kind == "Quality Inspection":
            return dict(self.saved, name=name, status="Rejected")
        if kind == "File":
            return dict(attached_to_doctype="Quality Inspection", attached_to_name="QI-1",
                        is_private=1, file_url="/private/files/inspection.pdf")
        self.fail(kind)

    def write(self, method, path, **kw):
        self.assertEqual(method, "POST")
        if path == "/api/resource/Quality Inspection":
            self.saved = kw["json"]
            self.assertEqual(self.saved["docstatus"], 0)
            self.assertEqual(self.saved["readings"][0]["reading_1"], "1.4")
            return {"data":{"name":"QI-1"}}
        self.assertEqual(path, "/api/method/upload_file")
        self.assertEqual(kw["data"]["is_private"], "1")
        self.erp.get_file.return_value = kw["files"]["file"][1]
        return {"message":{"name":"file1"}}

    def submit(self, action):
        with self.file.open("rb") as f:
            url = "1/" if action == "approve" else "prepare/"
            return self.client.post("/api/inspection-drafts/"+url, dict(
                action=action, file=f, reason="대조 완료", confirmed="1", receipt="PR-1", size="1"))

    def test_approval(self):
        self.assertEqual(self.submit("request").status_code, 201)
        self.assertEqual(self.submit("request").status_code, 409)
        self.assertEqual(self.submit("approve").status_code, 403)
        self.erp._request.assert_not_called()
        self.login("other")
        self.assertEqual(self.submit("approve").json()["status"], "applied")
        self.assertEqual(self.submit("approve").status_code, 409)
        self.assertEqual(self.erp._request.call_count, 2)
        self.assertEqual(Activity.objects.filter(target="품질검사 초안 #1").count(), 3)

    @override_settings(MODE="showcase")
    def test_showcase(self):
        self.assertEqual(self.submit("preview").json()["report"]["verdict"], "불합격")
        self.assertEqual(self.submit("request").status_code, 403)
        self.assertFalse(InspectionDraft.objects.exists())
        self.erp._request.assert_not_called()
