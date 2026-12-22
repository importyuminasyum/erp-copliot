from unittest.mock import Mock, patch
from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from rest_framework.test import APIClient
from app.erp import ERPPermissionError
from .models import Activity, ChangeRequest
from .session import username


@override_settings(MODE="erp", ERP_WRITE=True)
class ApprovalTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.erp = Mock()
        self.batch = dict(name="R-2411-07", item="RD-80", batch_qty=20, disabled=0, modified="2026-12-03")
        self.erp.get_doc.return_value = self.batch
        self.erp.trace_forward.return_value = []
        self.erp.set_batch_disabled.return_value = {"disabled": 1}
        self.erp.add_comment.return_value = {"name": "comment1"}
        role = patch("app.auth.resolve")
        self.resolve = role.start()
        self.addCleanup(role.stop)
        self.login("writer")

    def login(self, uid, approve=False, team="품질", audit=False):
        user, _ = get_user_model().objects.get_or_create(username=username(uid))
        self.client.force_login(user)
        state = self.client.session
        state["erp"] = "test"
        state.save()
        self.resolve.return_value = self.erp, dict(usr=uid, teams=[team], can_approve=approve, can_audit=audit)

    def propose(self, preview=False, passed=False):
        path = next((settings.BASE_DIR.parent / "backend/samples").glob("QC-2411*.pdf" if passed else "QC-2412*.pdf"))
        with path.open("rb") as file:
            return self.client.post("/api/changes/propose/", {"file":file, "preview": int(preview)})

    def decide(self, action="approve", version=1):
        row = ChangeRequest.objects.get()
        return self.client.post(f"/api/changes/{row.pk}/",
            {"action":action, "version":version, "reason":"대상과 근거 확인"}, format="json")

    @override_settings(MODE="showcase")
    def test_showcase_is_always_read_only(self):
        self.assertEqual(self.propose().status_code, 403)
        self.assertEqual(self.propose(preview=True).status_code, 200)
        self.assertFalse(ChangeRequest.objects.exists())
        self.erp.set_batch_disabled.assert_not_called()

    def test_evidence_and_duplicates(self):
        self.assertEqual(self.propose(passed=True).status_code, 422)
        self.batch["item"] = "other"
        self.assertEqual(self.propose().status_code, 409)
        self.batch["item"] = "RD-80"
        result = self.propose()
        self.assertEqual(result.status_code, 201, result.content[:200])
        self.assertEqual(self.propose().status_code, 409)
        self.assertEqual(ChangeRequest.objects.count(), 1)
        self.erp.set_batch_disabled.assert_not_called()

    def test_separation_and_revocation(self):
        self.propose()
        self.assertEqual(self.decide().status_code, 403)
        self.login("writer", True)
        self.assertEqual(self.decide().status_code, 403)
        self.login("boss", True, team="영업")
        self.assertEqual(self.decide().status_code, 404)
        self.login("boss", True)
        self.erp.get_doc.side_effect = ERPPermissionError("denied")
        self.assertEqual(self.client.get("/api/changes/").json()["items"], [])
        self.assertEqual(self.decide().status_code, 403)
        self.erp.set_batch_disabled.assert_not_called()

    def test_changed_or_rejected(self):
        self.propose()
        self.login("boss", True)
        self.batch["batch_qty"] = 5
        self.assertEqual(self.decide().status_code, 409)
        self.assertEqual(ChangeRequest.objects.get().status, "stale")
        self.erp.set_batch_disabled.assert_not_called()

    def test_rejection(self):
        self.propose()
        self.login("boss", True)
        self.assertEqual(self.decide("reject").json()["status"], "rejected")
        self.assertEqual(self.decide().status_code, 409)
        self.erp.set_batch_disabled.assert_not_called()

    def test_apply_once(self):
        self.propose()
        self.login("boss", True)
        self.assertEqual(self.decide().json()["status"], "applied")
        self.assertEqual(self.decide().status_code, 409)
        self.assertEqual(self.propose().status_code, 409)
        self.erp.set_batch_disabled.assert_called_once_with("R-2411-07", True)
        self.erp.add_comment.assert_called_once()
        self.assertEqual(Activity.objects.filter(action="ERP 단계 결과").count(), 2)

    def test_lost_response_and_recovery(self):
        self.propose()
        self.erp.add_comment.side_effect = TimeoutError
        self.login("boss", True)
        row = self.decide().json()
        self.assertEqual(row["status"], "uncertain")
        self.batch["disabled"] = 1
        self.erp.batch_comments.return_value = [{"name":"c1","content":self.erp.add_comment.call_args.args[2]}]
        self.assertEqual(self.decide("recover", row["version"]).json()["status"], "applied")
        self.erp.add_comment.assert_called_once()
        self.erp.set_batch_disabled.assert_called_once()

    def test_missing_comment_only(self):
        self.propose()
        self.erp.set_batch_disabled.side_effect = TimeoutError
        self.login("boss", True)
        row = self.decide().json()
        self.erp.add_comment.assert_not_called()
        self.batch["disabled"] = 1
        self.erp.batch_comments.return_value = []
        self.assertEqual(self.decide("recover", row["version"]).json()["status"], "applied")
        self.erp.add_comment.assert_called_once()
        self.erp.set_batch_disabled.assert_called_once()

    def test_audit_scope_filter_and_export(self):
        self.propose()
        self.login("boss", True)
        self.decide()
        self.assertEqual(self.client.get("/api/audit/").status_code, 403)
        self.assertEqual(self.client.get("/api/audit/?download=csv").status_code, 403)
        self.login("manager", audit=True)
        result = self.client.get("/api/audit/", {"days":"all", "action":"변경 요청 승인"}).json()
        self.assertEqual(result["total"], 1)
        self.assertEqual(result["items"][0]["actor"], "boss")
        self.assertEqual(result["items"][0]["reason"], "대상과 근거 확인")
        self.assertEqual(self.client.get("/api/audit/?days=10").status_code, 400)
        Activity.objects.filter(action="변경 요청 승인").update(detail={"decision":"=1+2"})
        exported = self.client.get("/api/audit/?download=csv").content.decode("utf-8-sig")
        self.assertIn("'=1+2", exported)
        self.assertIn("ERP 반영 결과", exported)
        self.assertNotIn("R-2411-07", exported)
        self.assertNotIn("fingerprint", exported)
        self.assertTrue(Activity.objects.filter(action="감사 기록 내보내기").exists())

    def test_no_replay_when_erp_confirms_no_change(self):
        self.propose()
        self.erp.set_batch_disabled.side_effect = TimeoutError
        self.login("boss", True)
        row = self.decide().json()
        self.erp.batch_comments.return_value = []
        self.assertEqual(self.decide("recover", row["version"]).json()["status"], "failed")
        self.erp.set_batch_disabled.assert_called_once()
        self.erp.add_comment.assert_not_called()

    def test_no_write_after_read_only_switch(self):
        self.propose()
        self.login("boss", True)
        with override_settings(ERP_WRITE=False):
            self.assertEqual(self.decide().status_code, 403)
        self.erp.set_batch_disabled.assert_not_called()

    @patch("workspace.focus.batch_data")
    def test_selected_node_scope(self, graph):
        graph.return_value = {"docs": [], "lot": "R-2411-07", "trace": {
            "edges": [], "nodes": [{"kind": "lot", "id": "root", "label": "R-2411-07"}]}}
        body = {"id": "root", "question": "승인해줘"}
        path = "/api/batch/ask/?lot=R-2411-07"
        self.assertIn("읽기 전용", self.client.post(path, body, format="json").json()["text"])
        body["id"] = "not-in-live-data"
        self.assertEqual(self.client.post(path, body, format="json").status_code, 404)
        self.erp.set_batch_disabled.assert_not_called()
