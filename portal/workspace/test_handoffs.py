from unittest.mock import Mock, patch

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from rest_framework.test import APIClient
from config.testing import integrated_portal

from quality.models import InspectionMeasurement
from .models import Activity, ChangeRequest, FailureRequest
from .session import username


@integrated_portal(MODE="showcase", ERP_WRITE=False)
class HandoffTests(TestCase):
    url = "/api/handoffs/"

    @classmethod
    def setUpTestData(cls):
        call_command("load_nist", verbosity=0)

    def setUp(self):
        self.erp = Mock()
        self.resolve = patch("app.auth.resolve").start()
        self.addCleanup(patch.stopall)
        self.login("등록자", "품질")

    def login(self, name, department, approve=False):
        employee = {"usr": name, "name": name, "teams": ["시연 "+department],
                    "can_approve": approve, "erp_read_only": True}
        self.client = APIClient()
        self.client.force_login(get_user_model().objects.get_or_create(username=username(name))[0])
        session = self.client.session
        session["erp"] = "demo"
        session.save()
        self.resolve.return_value = self.erp, employee

    def propose(self, kind="hold", **fields):
        body = dict(measurement=5, kind=kind, note="근거 검토 요청")
        return self.client.post(self.url, {**body, **fields}, format="json")

    def act(self, row, action, **fields):
        return self.client.post(self.url+row["id"]+"/", {"version": row["version"], "action": action,
                                                       **fields}, format="json")

    def tearDown(self):
        self.assertEqual(self.erp.mock_calls, [])
        self.assertFalse(ChangeRequest.objects.exists())

    def test_handoff_department_approval_and_audit(self):
        hold = self.propose().json()
        check = self.propose("reinspect").json()
        self.assertEqual((check["department"], hold["department"]), ("품질", "영업"))
        self.assertEqual(hold["status"], "pending")
        self.assertIn("0.047", hold["evidence"]["reason"])
        self.assertEqual(hold["evidence"]["impact_origin"], "simulated")
        self.assertEqual(self.propose().status_code, 409)
        self.login("설계", "설계")
        self.assertEqual(self.client.get(self.url).json()["items"], [])
        self.assertEqual(self.act(hold, "receive").status_code, 404)
        self.assertEqual(self.client.get("/api/measurements/5/impact/").json()["handoffs"], [])
        self.login("영업", "영업")
        self.assertEqual([x["id"] for x in self.client.get(self.url).json()["items"]], [hold["id"]])
        self.assertEqual(self.act(hold, "approve", reason="대조 완료").status_code, 403)
        self.assertEqual(self.act(hold, "receive").status_code, 403)
        self.login("승인자", "품질", True)
        self.assertEqual(self.act(hold, "approve").status_code, 400)
        result = self.act(hold, "approve", reason="추가 출하 확인").json()
        self.assertEqual(result["status"], "approved")
        self.assertEqual(self.act(hold, "approve", reason="중복").status_code, 409)
        self.assertEqual(self.act(result, "receive").status_code, 403)
        self.login("담당", "영업")
        self.assertEqual(self.act(result, "receive").json()["recipient"], "담당")
        self.assertEqual(self.client.get(self.url+"?open=1").json()["items"], [])
        self.assertEqual(self.propose().status_code, 409)
        events = Activity.objects.filter(detail__run_id=hold["id"]).order_by("pk")
        self.assertEqual(list(events.filter(detail__simulated=True).values_list("outcome", flat=True)),
                         ["pending", "approved", "received"])

    def test_agent_returns_only_visible_handoffs_and_does_not_approve(self):
        def ask(q):
            return self.client.post("/api/agent/chat/", {"question":q}, format="json").json()
        self.propose()
        self.propose("reinspect")
        self.login("영업", "영업")
        rows = ask("재검사·출하 보류 요청")["handoffs"]
        self.assertEqual([r["department"] for r in rows], ["영업"])
        self.assertEqual(ask("재검사 요청")["handoffs"], [])
        self.assertIn("실행하지 않습니다", ask("출하 보류 승인해줘")["text"])
        self.assertEqual(FailureRequest.objects.filter(status="pending").count(), 2)

    def test_owner_separation_and_reissue(self):
        self.login("매니저", "품질", True)
        row = self.propose("reinspect", measurement=1294).json()
        self.assertEqual(self.act(row, "approve", reason="본인").status_code, 403)
        self.assertEqual(self.act(row, "cancel").json()["status"], "cancelled")
        row = self.propose("reinspect", measurement=1294).json()
        self.login("다른 승인자", "생산", True)
        self.assertEqual(self.act(row, "reject", reason="재확인").json()["status"], "rejected")
        self.assertEqual(self.propose("reinspect", measurement=1294).status_code, 201)

    def test_flow_tracks_latest_visible_state_for_each_failure_and_kind(self):
        def summary():
            return self.client.get(self.url+"?flow=1").json()["items"]

        hold = self.propose().json()
        check = self.propose("reinspect").json()
        self.propose("reinspect", measurement=1294)
        self.login("승인자", "품질", True)
        self.act(hold, "reject", reason="남은 출하량 확인 필요")
        approved = self.act(check, "approve", reason="확인").json()
        current = {row["id"]: row for row in summary()}
        self.assertEqual(len(current), 3)
        self.assertEqual(current[hold["id"]]["decision"], "남은 출하량 확인 필요")
        self.assertNotIn("note", current[check["id"]])
        self.assertNotIn("evidence", current[hold["id"]])
        self.assertEqual(current[check["id"]]["status"], "approved")
        self.login("담당", "품질")
        self.act(approved, "receive")
        self.assertEqual({item["department"] for item in summary()}, {"품질"})
        self.login("영업", "영업")
        self.assertEqual([item["status"] for item in summary()], ["rejected"])
        self.login("등록자", "품질")
        path = "/api/measurements/5/impact/"
        self.assertEqual({r["status"] for r in self.client.get(path).json()["handoffs"]},
                         {"received", "rejected"})
        replacement = self.propose().json()
        self.assertEqual([item["id"] for item in summary() if item["kind"] == "hold"], [replacement["id"]])
        self.act(replacement, "cancel")
        self.assertEqual({r["status"] for r in self.client.get(path).json()["handoffs"]},
                         {"received", "cancelled"})
        self.assertEqual(len(self.client.get(self.url).json()["items"]), 4)
        self.login("다른 직원", "구매")
        self.assertEqual(summary(), [])

    def test_revalidate_source_and_mode(self):
        self.assertEqual(APIClient().get(self.url).status_code, 401)
        self.assertEqual(self.propose(department="품질", status="approved").status_code, 400)
        self.assertEqual(self.propose(note=" ").status_code, 400)
        self.assertEqual(self.propose("apply").status_code, 400)
        passed = InspectionMeasurement.objects.filter(characteristic_status="PASS").first()
        self.assertEqual(self.propose(measurement=passed.pk).status_code, 404)
        row = self.propose().json()
        self.login("승인자", "품질", True)
        with self.settings(MODE="erp", ERP_WRITE=True):
            self.assertEqual(self.client.get(self.url).status_code, 404)
            self.assertEqual(self.propose().status_code, 404)
            self.assertEqual(self.act(row, "approve", reason="확인").status_code, 404)
        with self.settings(NIST_ONLY=True):
            self.assertIn(self.propose().status_code, (403, 404))
        InspectionMeasurement.objects.filter(pk=5).update(measured_value="87.2")
        self.assertEqual(self.act(row, "approve", reason="확인").status_code, 409)
        self.assertEqual(FailureRequest.objects.get().status, "pending")

    def test_drawing_handoff_keeps_erp_details_scoped(self):
        from .drawing_impact import source
        url = "/api/agent/drawing-impact/"
        run = "SIM-JM-02"
        report = {"run":run, "evidence":source(run), "paths":[{"customer":"private customer"}]}
        inspect = patch("workspace.drawing_impact.inspect_run", return_value=report).start()
        ticket = self.client.get(url, {"run":run}).json()["ticket"]
        def create(**changes):
            proposal = dict(drawing_run=run, ticket=ticket, kind="hold", note="영업에서 출하 여부 확인")
            return self.client.post(self.url, {**proposal, **changes}, format="json")
        self.assertEqual(create(department="설계").status_code, 400)
        self.assertEqual(create(measurement=5).status_code, 400)
        inspect.return_value = {**report,"paths":[]}
        self.assertEqual(create().status_code, 409)
        inspect.return_value = report
        self.login("등록자2","구매")
        self.assertEqual(create().status_code, 409)
        self.login("등록자","품질")
        created = create()
        self.assertEqual(created.status_code, 201, created.content)
        hold = created.json()
        self.assertEqual(hold["department"], "영업")
        self.assertIsNone(hold["measurement"])
        self.assertNotIn("private customer", str(hold))
        self.assertEqual(create().status_code, 409)
        self.assertEqual(create(kind="reinspect").json()["department"], "품질")
        self.propose()
        self.assertEqual(len(self.client.get(self.url+"?flow=1").json()["items"]), 3)
        self.login("영업담당", "영업")
        self.assertNotIn("private customer", str(self.client.get(self.url).json()))
        self.assertEqual(self.act(hold,"receive").status_code, 403)
        self.login("검토자", "품질", True)
        with patch("workspace.drawing_impact.source", return_value={"changed":True}):
            self.assertEqual(self.act(hold,"approve",reason="근거 확인").status_code, 409)
        approved = self.act(hold,"approve",reason="검토 완료").json()
        self.login("영업담당", "영업")
        self.assertEqual(self.act(approved,"receive").json()["status"],"received")
        self.assertEqual(Activity.objects.filter(detail__drawing_run=run,detail__run_id=hold["id"]).count(), 3)

    def test_only_missed_runs_in_showcase(self):
        url = "/api/agent/drawing-impact/"
        self.assertEqual(self.client.get(url,{"run":"SIM-JM-01"}).status_code,404)
        self.assertEqual(self.client.get(url,{"run":"unknown"}).status_code,404)
        with self.settings(MODE="erp"):
            self.assertEqual(self.client.get(url,{"run":"SIM-JM-02"}).status_code,404)
