from unittest.mock import Mock, patch
from django.contrib.auth import get_user_model
from django.conf import settings
from django.test import TestCase, override_settings
from rest_framework.test import APIClient
from config.testing import integrated_portal

from app.erp import ERPPermissionError
from .session import username


@integrated_portal(MODE="showcase", NIST_AI=True, PROGRESS_DIRECTORY="")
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

    def test_question_help_precedes_erp_lookup_and_conversation(self):
        for question in ("질문기능 설명", "**질문 기능 설명**", "어떤 질문을 할 수 있어?",
                         "AI 에이전트 사용법", "질문은 어떻게 하나요?", "도움말"):
            with self.subTest(question=question):
                answer = self.chat(question, previous_item="AX-5", drawing_context=True).json()
                self.assertEqual(answer["source"], "AI 에이전트 · 사용 안내")
                self.assertIn("최근 발주서 3건", answer["text"])
                self.assertIn("엑셀 양식 채우기", answer["text"])
                self.assertNotIn("conversational", answer)
        self.assertEqual(self.erp.method_calls, [])

    def test_question_prefix_keeps_business_guidance(self):
        answer = self.chat("질문: 발주서 대조 방법 설명해줘").json()
        self.assertIn("구매 문서 대조", answer["text"])

    def test_sheet_help_does_not_open_a_second_editor(self):
        for question in ("엑셀 양식 채우기 사용법", "항목 불러오기는 어떻게 해?", "다른 엑셀에서 가져오는 방법"):
            with self.subTest(question=question):
                answer = self.chat(question).json()
                self.assertIn("항목 불러오기", answer["text"])
                self.assertIn("작성본 다운로드", answer["text"])
                self.assertNotIn("sheet", answer)
        self.assertTrue(self.chat("엑셀 양식 채우기").json()["sheet"])
        self.assertEqual(self.erp.method_calls, [])

    def test_recent_shipments_without_item_ignore_stale_context(self):
        notes = {key: dict(name=key, docstatus=1, posting_date="2026-12-12", customer=key,
                          items=[dict(item_code="RA-6", qty=1), dict(item_code="RA-6", qty=2)])
                 for key in ("draft", "return", "cancel", "DN")}
        notes["draft"]["docstatus"] = 0
        notes["return"]["is_return"] = 1
        notes["cancel"]["docstatus"] = 2

        def listing(kind, **options):
            if kind == "Delivery Note":
                self.assertTrue(options["posted"])
                return list(notes.values())
            return [{"name":"RA-6"}] if kind == "Item" else []
        self.erp.get_list.side_effect = listing
        self.erp.get_doc.side_effect = lambda dt, key: notes[key] if dt == "Delivery Note" else {"name":key}
        for question, previous in [("최근 납품한 제품 품번", "JM-3"), ("조회해줘", ""), ("최신 출하 품번 뭐야?", "")]:
            data = self.chat(question, **({"previous_item": previous} if previous else {})).json()
            self.assertEqual(data["delivery_item"], "RA-6")
            self.assertEqual([r["number"] for r in data["deliveries"]], ["DN"])
            self.assertIn("RA-6", data["text"])

    def test_drawing_and_followup_recheck_shipping_evidence(self):
        docs = {
            "Item": {"JM-3":{"name":"JM-3"}},
            "File": {"D":{"name":"D","file_name":"DWG-JM3-RevB.pdf",
                          "attached_to_doctype":"Item","attached_to_name":"JM-3"}},
            "Delivery Note": {},
            "Delivery Note Item": {},
        }
        for i, extra in enumerate([{}, {"docstatus":0}, {"docstatus":2}, {"is_return":1},
                                   {"items":[{"item_code":"JM-30","qty":2}]}, {"items":[{"item_code":"JM-3","qty":0}]}]):
            dn = f"DN-{i}"
            docs["Delivery Note"][dn] = {"name":dn,"docstatus":1,"items":[{"item_code":"JM-3","qty":1}],
                                         "customer":"고객"+str(i), **extra}
            docs["Delivery Note Item"][dn] = {"name":"line-"+dn,"parent":dn}

        def keys(kind, **kw):
            return list(docs[kind].values())[kw.get("start",0):]
        self.erp.get_list.side_effect = keys
        self.erp.get_doc.side_effect = lambda kind, name: docs[kind][name]
        first = self.chat("최근 도면 파일이랑 납품 완료 됐는지").json()
        self.assertEqual(first["drawings"][0]["item"], "JM-3")
        self.assertEqual(first["delivery_item"], "JM-3")
        for text in ["납품 했어 ?", "어디서 확인해 ?", "조회해줘"]:
            r = self.chat(text, previous_item=first["delivery_item"]).json()
            self.assertEqual([doc["number"] for doc in r["deliveries"]], ["DN-0"])
            self.assertIn("고객 인수", r["text"])
            self.assertNotIn("고객1", str(r))
            self.assertNotIn("완료했습니다", str(r))
        docs["Delivery Note"]["DN-0"]["docstatus"] = 2
        self.assertEqual(self.chat("조회해줘", previous_item="JM-3").json()["deliveries"], [])
        self.erp.get_doc.side_effect = ERPPermissionError("denied")
        denied = self.chat("JM-3 납품 확인").json()
        self.assertEqual(denied["deliveries"], [])
        self.assertNotIn("고객0", str(denied))
        for text in ["납품 했어 ?", "어디서 확인해 ?", "조회해줘"]:
            self.assertIn("품번", self.chat(text).json()["text"])
        with self.settings(NIST_ONLY=True):
            self.assertIn("실측 전용", self.chat("납품했어?").json()["text"])

    def test_published_shipment_codes_only_without_private_documents(self):
        self.erp.get_list.side_effect = ERPPermissionError("denied")
        with self.settings(PROGRESS_DIRECTORY=settings.BASE_DIR/"workspace"/"showcase_progress.json"):
            data = self.chat("최근 납품한 제품 품번").json()
            self.assertEqual(data["shared_codes"], ["RA-6"])
            self.assertIn("2026-12-12", data["text"])
            self.assertNotIn("MAT-DN-", str(data))
            self.assertNotIn("customer", str(data))
            self.assertEqual(data["deliveries"], [])
            locked = self.chat("설계팀 자료 리스트").json()["catalog"]
            self.assertEqual(len(locked), 6)
            self.assertTrue(all(not r["open"] for r in locked))
        self.assertNotIn("RA-6", str(self.chat("최근 납품한 제품 품번").json()))
        self.erp.get_doc.assert_not_called()

    def test_design_list_and_release_match_exact_ecn(self):
        from .test_products import FakeERP
        fake = FakeERP()
        for i in range(7):
            fake.add("File", f"F{i}", file_name=f"DWG-A{i}.pdf", attached_to_doctype="Item",
                     attached_to_name="AX-5" if i == 0 else "AX-50")
        fake.denied.add(("File","F6"))
        self.erp.get_list.side_effect = fake.get_list
        self.erp.get_doc.side_effect = fake.get_doc
        result = self.chat("설계팀 자료 리스트").json()
        self.assertEqual(len(result["drawings"]), 6)
        self.assertNotIn("DWG-A6", str(result))
        self.assertIn("BOM-A", str(result["catalog"]))
        self.assertEqual(len(self.chat("도면 리스트").json()["drawings"]), 6)
        row = {"item":"AX-5","ecn":"ECN-10","approved":True,"approved_at":"2020-11-10 09:00",
               "sent":True,"sent_at":"2020-11-10 12:00"}
        log = {"state":"ready","rows":[row],"timezone":"Asia/Seoul"}
        def check():
            res = self.chat("도면 출도 했나?",previous_item="AX-5").json()
            self.assertEqual(len(res["drawings"]), 1)
            return res["drawings"][0]["release"]["status"]
        with patch("workspace.design_chat.read_log",return_value=log), patch(
                "workspace.design_chat.reference",return_value=("ECN-10","")):
            self.assertEqual(check(), "연결 ECN 배포 확인")
            for values in [dict(item="AX-50"),dict(ecn="ECN-11"),dict(approved=False),dict(sent=False),
                           dict(sent_at="2020-11-10 08:00")]:
                with self.subTest(values=values), patch.dict(row, values):
                    self.assertEqual(check(), "출도 미확인")
        self.assertIn("실행하지 않습니다", self.chat("도면 출도해줘").json()["text"])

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

    def test_overview_keeps_listed_numbers_but_excludes_restricted_content(self):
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
        self.assertEqual(result["count"],4)
        self.assertEqual(result["open_count"],3)
        self.assertEqual(result["late"],2)
        restricted = next(r for g in result["groups"] for r in g["rows"] if r["number"]=="hidden")
        self.assertFalse(restricted["can_open"])
        self.assertEqual(restricted["tasks"],[])
        self.assertNotIn("other",str(result))
        self.assertIn("공통 진행 목록",str(result))
        self.assertIn("인계 대기",str(result))
        self.assertNotIn("합격",str(result))
        self.assertEqual(self.client.get("/api/workcases/overview/").json(),result)

    @override_settings(PROGRESS_DIRECTORY=settings.BASE_DIR/"workspace"/"showcase_progress.json")
    def test_shared_lookup_does_not_grant_doc_access(self):
        self.erp.get_list.side_effect = ERPPermissionError("denied")
        data = self.chat("전체 흐름").json()["overview"]
        self.assertEqual(data["open_count"],0)
        self.assertTrue(all(g["rows"] for g in data["groups"]))
        self.assertTrue(data["published"])
        ref = {"team":"생산","number":"MFG-WO-2026-00001"}
        page = self.client.get("/api/workcases/documents/",{"team":"생산","q":"wo-2026-00001"}).json()
        self.assertEqual(page["count"],1)
        row = page["groups"][0]["rows"][0]
        self.assertFalse(row["can_open"])
        self.assertEqual(row["number"],ref["number"])
        self.assertEqual(page["numbers"],[])
        self.assertEqual(self.client.get("/api/workcases/flow/",ref).status_code,403)
        self.assertEqual(self.client.post("/api/agent/ask/",{**ref,"question":"상세"},format="json").status_code,403)
        self.erp.get_doc.assert_not_called()

    @override_settings(PROGRESS_DIRECTORY=settings.BASE_DIR/"workspace"/"showcase_progress.json")
    def test_partial_role_and_paging(self):
        def keys(kind,**kw):
            if kind!="Item":
                return []
            return [{"name":"JM-3","modified":"2026-12-23"},{"name":"NEW","modified":"2026-12-24"}]
        self.erp.get_list.side_effect=keys
        self.erp.get_doc.side_effect=lambda kind,name:{"name":name}
        pages = [self.client.get("/api/workcases/overview/",{"offset":n}).json() for n in [0,4]]
        rows = [r for page in pages for r in page["groups"][0]["rows"]]
        self.assertEqual(len(rows),7)
        self.assertEqual(len({r["number"] for r in rows}),7)
        self.assertEqual([r["number"] for r in rows if r["can_open"]],["NEW","JM-3"])
        self.assertTrue(pages[0]["groups"][0]["more"])
        self.assertFalse(pages[1]["groups"][0]["more"])

    def test_agent_progress_uses_same_scope_and_counts(self):
        self.erp.get_list.side_effect = ERPPermissionError("denied")
        with self.settings(PROGRESS_DIRECTORY=settings.BASE_DIR/"workspace"/"showcase_progress.json"):
            data = self.client.get("/api/workcases/overview/").json()
            result = self.chat("부서별 지연 현황").json()
            self.assertEqual(data["metrics"], result["overview"]["metrics"])
            self.assertEqual(data["metrics"]["late"], data["late"])
            self.assertIn(f"기한 경과 {data['late']}건", result["text"])
            self.assertEqual(data["open_count"], 0)
            self.assertNotIn("owner", result["text"])

    def test_explicit_deadlines_and_unknowns(self):
        from datetime import date
        from .progress import classify, summarize
        today = date(2026, 12, 22)
        def build(status, **extra):
            row = {"status":status, "due":"", "tasks":[], **extra}
            return {"progress": classify(row, today)}
        rows = [build("상태 미확인"), build("취소"), build("제출됨"), build("완료"),
                build("승인 대기", approval_due="2026-12-21"),
                build("완료", tasks=[dict(label="인계 대기", due="2026-12-20", late=True)])]
        totals = summarize(rows)
        self.assertEqual((totals["percent"], totals["late"], totals["unknown"]), (33, 2, 2))
        self.assertEqual((totals["approval_late"], totals["handoff_late"]), (1,1))
        self.assertIsNone(summarize(rows[:3])["percent"])
        self.assertFalse(build("승인 대기")["progress"]["approval_late"])

    def test_erp_list_fallback_is_minimal(self):
        def keys(kind,fields,**kw):
            if fields!=["name"]:
                raise ERPPermissionError("no extra fields")
            return [{"name":"Q-1","status":"Rejected","customer":"private"}]
        self.erp.get_list.side_effect=keys
        self.erp.get_doc.side_effect=ERPPermissionError("no details")
        page = self.client.get("/api/workcases/documents/",{"team":"품질"}).json()
        self.assertEqual(page["count"],1)
        self.assertEqual(page["open_count"],0)
        self.assertNotIn("private",str(page))
        self.assertNotIn("Rejected",str(page))

    @override_settings(MODE="local")
    def test_local(self):
        self.assertIn("ERP 연결",self.chat("최근 작업 도면").json()["source"])
        self.assertIn("ERP 연결",self.chat("전체 흐름").json()["source"])
        self.assertEqual(self.client.get("/api/workcases/overview/").status_code,403)
