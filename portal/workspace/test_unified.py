from unittest.mock import Mock, patch
from django.contrib.auth import get_user_model
from django.conf import settings
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from app.erp import ERPPermissionError
from .session import username


@override_settings(MODE="showcase", NIST_AI=True)
class UnifiedAgentTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.erp = Mock(url="http://erp.test")
        self.employee = {"usr":"buyer@test.invalid","teams":["구매"]}
        self.login()
        resolve = patch("app.auth.resolve",return_value=(self.erp,self.employee))
        resolve.start()
        self.addCleanup(resolve.stop)
        model = patch("workspace.assistant.general",side_effect=AssertionError("Unexpected model call"))
        model.start()
        self.addCleanup(model.stop)

    def login(self):
        self.client.force_login(get_user_model().objects.create_user(username(self.employee["usr"])))
        session = self.client.session
        session["erp"]="session"
        session.save()

    def chat(self,text,**params):
        return self.client.post("/api/agent/chat/",{"question":text,**params},format="json")

    def test_drawing_and_preview_recheck(self):
        file = dict(name="FILE",file_name="DWG-JM3-RevB.pdf",file_url="/private/files/DWG-JM3-RevB.pdf",
                    modified="2026-12-21",attached_to_doctype="Item",attached_to_name="JM-3")
        blocked = dict(file,name="BLOCK",file_name="도면-비공개.pdf",attached_to_name="hidden")
        self.erp.get_list.return_value = [blocked,file,dict(file,file_name="ECR-142.pdf")]
        def read(kind, name):
            if name=="hidden":
                raise ERPPermissionError("limited")
            return {"FILE":file,"BLOCK":blocked,"JM-3":{"name":"JM-3","item_name":"모듈"}}[name]
        self.erp.get_doc.side_effect = read
        data = self.chat("최근 작업 도면",mode="general").json()
        self.assertTrue(self.erp.get_list.call_args.kwargs["recent"])
        self.assertNotIn("비공개",str(data))
        self.assertEqual([r["item"] for r in data["drawings"]],["JM-3"])
        self.assertFalse(self.chat("JM-4 도면").json()["drawings"])
        self.assertFalse(self.chat("내가 작업한 도면").json()["drawings"])
        ref = data["drawings"][0]["preview"]
        self.erp.get_file.return_value = b"%PDF-1.4\n"
        def view():
            return self.client.get("/api/agent/drawings/original/",{"ref":ref})
        self.assertEqual(view().status_code,200)
        file["modified"]="2026-12-22"
        self.assertEqual(view().status_code,404)
        file["modified"]="2026-12-21"
        self.employee["usr"]="other@test.invalid"
        self.login()
        self.assertEqual(view().status_code,404)
        self.erp.get_file.assert_called_once()

    @patch("app.agent.inbox_chat.answer",return_value={"text":"업무 결과"})
    def test_routes_without_model(self,inbox):
        self.assertEqual(self.chat("오늘 할 일").json()["text"],"업무 결과")
        self.assertIn("구매 문서 대조",self.chat("발주서 대조 방법").json()["text"])
        self.assertIn("실행하지 않습니다",self.chat("도면 삭제해줘").json()["text"])
        self.assertTrue(self.chat("엑셀 양식 채워줘").json()["sheet"])
        with (settings.BASE_DIR.parent/"backend"/"samples"/"QC-2412-003_재검사_불합격.pdf").open("rb") as f:
            response = self.client.post("/api/agent/file/",{"file":f},format="multipart")
        self.assertEqual(response.json()["judgment"]["verdict"],"불합격")

    def test_overview_includes_other_owners_and_excludes_denied_records(self):
        records = {
            "Purchase Order":[dict(name="PO-1",owner="other",docstatus=1,status="To Receive",
                                    per_received=20,schedule_date="2001-01-01"),{"name":"hidden"}],
            "Item":[dict(name="JM-3",docstatus=0)], "Quality Inspection":[dict(name="QC",status="Accepted",docstatus=0)],
            "ToDo":[dict(name="task",status="Open",reference_name="JM-3",reference_type="Item",date="2001-01-01",
                         assigned_by="from",allocated_to="to")]}
        def keys(kind,**kw):
            if kind=="Delivery Note":
                raise ERPPermissionError("denied")
            self.assertNotIn("owner",str(kw.get("filters")))
            return [{"name":r["name"]} for r in records.get(kind,[])]
        def read(kind,name):
            if name=="hidden":
                raise ERPPermissionError("denied")
            return next(r for r in records[kind] if r["name"]==name)
        self.erp.get_list.side_effect=keys
        self.erp.get_doc.side_effect=read
        result = self.chat("전체 업무 흐름 보여줘").json()["overview"]
        self.assertEqual(result["count"],3)
        self.assertEqual(result["late"],2)
        self.assertNotIn("hidden",str(result))
        self.assertNotIn("other",str(result))
        self.assertIn("조회 제한",str(result))
        self.assertIn("인계 대기",str(result))
        self.assertNotIn("합격",str(result))
        self.assertEqual(self.client.get("/api/workcases/overview/").json(),result)

    @override_settings(MODE="local")
    def test_local(self):
        self.assertIn("ERP 연결",self.chat("최근 작업 도면").json()["source"])
        self.assertIn("ERP 연결",self.chat("전체 흐름").json()["source"])
        self.assertEqual(self.client.get("/api/workcases/overview/").status_code,403)
