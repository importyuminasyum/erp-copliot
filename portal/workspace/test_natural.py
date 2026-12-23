"""Queries must use the current ERP session, even when refining a previous answer."""
from datetime import date
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from rest_framework.test import APIClient
from config.testing import integrated_portal

from .session import username
from .test_products import FakeERP


class Records(FakeERP):
    def get_list(self, dt, filters, fields, limit, start=0, parent=None, recent=False):
        # The fixture ERP can return a shorter page than requested.
        plain = [f for f in filters if f[1]!="between"]
        rows = super().get_list(dt, plain, ["name"], len(self.docs), 0, parent)
        docs = [self.docs[dt,r["name"]] for r in rows]
        for field, op, bounds in filters:
            if op=="between":
                docs = [d for d in docs if bounds[0]<=str(d.get(field) or "")<=bounds[1]]
        return [{f:d.get(f) for f in fields} for d in docs[start:start+min(limit,7)]]


@integrated_portal(MODE="showcase", NIST_AI=False, PRODUCT_LINKS="", PROGRESS_DIRECTORY="")
class NaturalQueryTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.erp = Records()
        self.employee = {"usr":"buyer@test.invalid","teams":["구매"]}
        self.client.force_login(get_user_model().objects.create_user(username(self.employee["usr"])))
        session = self.client.session
        session["erp"] = "session"
        session.save()
        for name, value in [("app.auth.resolve", (self.erp,self.employee)), ("django.utils.timezone.localdate",date(2026,11,2))]:
            stub = patch(name,return_value=value)
            stub.start()
            self.addCleanup(stub.stop)
        self.erp.add("Purchase Order", "PO-1", docstatus=0, transaction_date="2026-11-01", supplier="테스트 A", items=[{"item_code":"AX-5"}])
        self.erp.add("Purchase Order", "PO-2", docstatus=0, transaction_date="2026-11-01", supplier="테스트 B", items=[{"item_code":"AX-50"}])
        self.erp.add("Purchase Order Item", "line-1", parent="PO-1", item_code="AX-5")
        self.erp.add("Purchase Order Item", "wrong", parent="PO-2", item_code="AX-5")

    def ask(self,question,**kw):
        response = self.client.post("/api/agent/chat/",dict(question=question,**kw),format="json")
        self.assertEqual(response.status_code,200,response.content)
        return response.json()

    def test_combined_query(self):
        for q in ["ERP서버에서 AX-5 발주서 찾아줘", "구매 주문 AX-5 미제출", "PO-1 상세 조회", "발주서 '테스트 A'"]:
            self.assertEqual([r["number"] for r in self.ask(q)["erp_rows"]],["PO-1"],q)
        self.assertEqual(len(self.ask("어제 발주서")["erp_rows"]),2)
        self.assertEqual(self.ask("어제 발주한 문서")["erp_rows"],[])  # drafts
        self.assertEqual(self.ask("오늘 발주한 문서")["erp_rows"],[])
        self.assertEqual(self.ask("지난달 발주서")["erp_rows"],[])
        self.assertEqual(self.ask("최근 발주서 1건")["erp_rows"][0]["team"],"구매")

    def test_explicit_dates_and_invalid_dates(self):
        self.assertEqual(len(self.ask("2026-11-01 발주서")["erp_rows"]),2)
        self.assertEqual(self.ask("2026-11-02 발주서")["erp_rows"],[])
        self.assertEqual(self.ask("2026-11-30 ~ 2026-11-01 발주서")["source"],"조회 기간 확인")

    def test_followup_is_scoped_and_reauthorizes(self):
        ctx=self.ask("최근 발주서 1건")["query_context"]
        self.assertEqual(len(self.ask("그중 미처리만",query_context=ctx)["erp_rows"]),1)
        self.erp.denied.add(("Purchase Order","PO-1"))
        result=self.ask("그중 미제출만",query_context=ctx)
        self.assertTrue(result["erp_rows"][0]["locked"])
        self.assertNotIn("테스트 A",str(result))
        self.assertNotIn("query_context",self.ask("그중 미제출만",query_context=ctx+"x"))
        other=self.ask("이번 달에 받은 주문들 좀 찾아줄래?",previous_item="AX-5",query_context=ctx)
        self.assertNotIn("AX-5",other["query_filters"])
        self.assertEqual(other["source"],"ERPNext · 수주서")

    def test_catalog_and_inventory(self):
        self.erp.add("Bin","bin1",item_code="AX-5",warehouse="창고A",actual_qty=0,stock_uom="개")
        self.erp.add("Customer","C1",customer_name="고객1",email="private@invalid")
        self.erp.add("Quality Inspection","QA1",docstatus=1,status="Rejected",item_code="AX-5")
        for q,number in [("AX-5 재고 얼마야","bin1"),("고객사 리스트","C1"),("최근 불합격한 검사 결과","QA1")]:
            data=self.ask(q)
            self.assertEqual([r["number"] for r in data["erp_rows"]],[number],q)
            self.assertNotIn("private@",str(data))
        self.assertIn("현재고 0 개",str(self.ask("AX-5 창고 재고")))
        self.assertIn("query_choices",self.ask("수주서랑 발주서 목록"))
        self.assertIn("query_choices",self.ask("ERP 거래처 목록"))
        self.assertNotIn("erp_rows",self.ask("발주서 삭제해줘"))
        self.assertNotIn("erp_rows",self.ask("발주서 대조 방법"))
        with self.settings(NIST_ONLY=True):
            self.assertNotIn("erp_rows",self.ask("최근 발주서"))

    @override_settings(NIST_AI=True)
    @patch("workspace.query_plan.httpx.Client.post")
    def test_semantic_routing_is_bounded(self,post):
        request="ERP에서 업체한테 주문 넣어 둔 자료 좀 볼래"
        post.return_value.raise_for_status.return_value.json.return_value={"message":{"content":"Purchase Order"}}
        self.assertEqual(self.ask(request)["source"],"ERPNext · 발주서")
        self.assertNotIn("테스트 A",str(post.call_args))
        post.return_value.raise_for_status.return_value.json.return_value={"message":{"content":"User"}}
        self.assertIn("query_choices",self.ask(request))
        post.side_effect=ValueError()
        self.assertIn("query_choices",self.ask(request))

    def test_bom_catalog_pages_keep_read_checks(self):
        for i in range(32):
            self.erp.add("BOM",f"BOM-{i:02}",docstatus=1,item="AX-5")
        self.erp.denied.add(("BOM","BOM-31"))
        page=self.ask("**bom erp 서버**")
        self.assertEqual(page["query_total"],32)
        titles=[]
        for _ in range(4):
            titles.extend(r["title"] for r in page["catalog"])
            if page["query_more"]:
                page=self.ask("다음 페이지",query_context=page["query_context"])
        self.assertEqual(len(set(titles)),32)
        self.assertNotIn("BOM-31",titles)
        self.erp.denied.add(("Item","AX-5"))
        self.assertEqual(self.ask("전체 BOM 목록")["catalog"],[])

    def test_business_days_are_not_edit_dates(self):
        for kind, label, field, question in [
                ("Purchase Order","발주일","transaction_date","발주한 건"),
                ("Purchase Receipt","입고일","posting_date","입고된 물건"),
                ("Delivery Note","출하일","posting_date","출하한 제품과 고객"),
                ("Stock Entry","생산일","posting_date","생산한 제품")]:
            with self.subTest(kind=kind):
                for i,day in enumerate(["2026-10-20","2026-10-25",None,"2026-10-21","2026-10-22"]):
                    self.erp.add(kind,f"T-{i}",docstatus=[1,1,1,0,2][i],purpose="Manufacture",
                                 items=[dict(item_code="AX-5",qty=1,is_finished_item=1,t_warehouse="완제품")],
                                 **{field:day})
                result=self.ask("지난달 "+question)
                self.assertEqual(result.get("date_label"),label,result)
                self.assertEqual([r["number"] for r in result["erp_rows"]],["T-1","T-0"])
                self.assertEqual(result["erp_rows"][0]["date"],"2026-10-25")
                self.assertEqual(self.ask("어제 "+question)["erp_rows"],[])
                self.assertEqual(self.ask("10월 20일부터 24일까지 "+question)["query_total"],1)
                self.assertEqual(self.ask("2026-10-25 "+question)["query_total"],1)
                self.assertEqual(self.ask(label+" 기준 최근 1건")["erp_rows"][0]["number"],"T-1")

    def test_production_and_shipment_evidence(self):
        for name,purpose in [("S1","Manufacture"),("S2","Material Transfer")]:
            self.erp.add("Stock Entry",name,posting_date="2026-10-31",docstatus=1,purpose=purpose,
                         items=[dict(item_code="AX-5",qty=1,s_warehouse="창고"),
                                dict(item_code="AX-50",qty=1,t_warehouse="완제품",is_finished_item=1)])
            for suffix,key in enumerate(["AX-5","AX-50"]):
                self.erp.add("Stock Entry Detail",name+str(suffix),parent=name,item_code=key)
        self.erp.add("Work Order","WO-8",production_item="AX-50",docstatus=1,actual_end_date="2026-10-30 22:59:40")
        self.erp.add("Work Order","WO-9",production_item="AX-50",docstatus=1,planned_end_date="2026-10-30")
        self.assertEqual(self.ask("지난주 생산 이력")["query_total"],1)
        self.assertEqual(self.ask("지난주 AX-50 생산 실적")["erp_rows"][0]["item"],"AX-50")
        self.assertEqual(self.ask("지난주 AX-5 생산 실적")["erp_rows"],[])
        self.assertEqual(self.ask("지난주 작업 지시서")["query_total"],1)
        self.erp.add("Delivery Note","DN-1",posting_date="2026-10-30",docstatus=1,is_return=1)
        self.erp.add("Delivery Note","DN-2",posting_date="2026-10-30",docstatus=1,customer="거래처")
        self.erp.add("Purchase Receipt","PRE-8",posting_date="2026-10-30",docstatus=1,is_return=1)
        self.assertEqual(self.ask("지난주 납품한 제품 품번")["query_total"],1)
        self.assertEqual(self.ask("지난주 출하 고객")["erp_rows"][0]["number"],"DN-2")
        self.assertEqual(self.ask("지난주 입고 실적")["query_total"],0)

    def test_all_pages_short_reads_and_stable_followups(self):
        for i in range(37):
            name=f"PO-{100+i}"
            self.erp.add("Purchase Order",name,transaction_date="2026-11-02",docstatus=1,
                         supplier="공급사"+str(i),items=[{"item_code":"AX-5"}])
            self.erp.add("Purchase Order Item",name+"-A",parent=name,item_code="AX-5")
            self.erp.add("Customer","고객"+str(i),customer_name="회사"+str(i))
        self.assertEqual(self.ask("오늘 발주한 '공급사36'")["erp_rows"][0]["number"],"PO-136")
        self.assertEqual(self.ask("고객사 '회사36'")["query_total"],1)
        page=self.ask("오늘 AX-5 발주 10건")
        self.assertEqual(page["query_total"],37)
        ctx=page["query_context"]
        self.assertNotIn("erp_rows",self.ask("다음 페이지",query_context=ctx+"bad"))
        seen=[]
        while True:
            seen.extend(r["number"] for r in page["erp_rows"])
            if not page["query_more"]:
                break
            page=self.ask("다음 페이지",query_context=page["query_context"])
            self.assertLess(len(seen),38)
        self.assertEqual(seen,[f"PO-{100+i}" for i in range(37)])
        self.erp.denied.update({("Purchase Order","PO-110"),("Purchase Order","PO-101")})
        next_page=self.ask("다음 3건",query_context=ctx)
        self.assertEqual([r["number"] for r in next_page["erp_rows"]],["PO-111","PO-112","PO-113"])
        self.assertNotIn("공급사10",str(next_page))
        self.assertEqual(self.ask("그중 2건",query_context=next_page["query_context"])["query_total"],3)

    def test_locked_date_missing_and_invalid_days(self):
        self.erp.denied.add(("Purchase Order","PO-1"))
        self.erp.add("Purchase Order","PO-3",docstatus=1)
        data=self.ask("발주서 목록")
        self.assertEqual(data["query_total"],3)
        self.assertEqual(data["erp_rows"][0]["number"],"PO-2")
        self.assertTrue(all(not r["date"] for r in data["erp_rows"][1:]))
        self.assertEqual(self.ask("어제 발주서")["query_total"],1)
        for q in ("2026년 2월 29일 발주서","11월 5일부터 3일까지 입고","2026-13-01 출하일"):
            self.assertEqual(self.ask(q)["source"],"조회 기간 확인")

    def test_item_before_day_and_period_followup(self):
        self.assertEqual(self.ask("AX-5 2026-11-02 발주서")["query_total"],0)
        self.assertEqual(self.ask("AX-5 2026년 11월 1일 발주서")["query_total"],1)
        data=self.ask("ERP 2026-11-01 발주서")
        self.assertEqual(data["query_total"],2)
        self.assertEqual(self.ask("그럼 오늘은?",query_context=data["query_context"])["query_total"],0)

    def test_live_shipment_supersedes_published_summary(self):
        shared = {("영업","DN-2"):dict(shipment=("2026-10-22",["AX-50"]),status="제출됨",
                                        modified="2026-11-01",due="")}
        with patch("workspace.product_erp.directory",return_value=(shared,"2026-11-01","")):
            data=self.ask("10월 22일 출하 내역")
            self.assertTrue(data["erp_rows"][0]["locked"])
            self.assertIn("공개 자료",data["text"])
            self.erp.add("Delivery Note","DN-2",posting_date="2026-10-25",docstatus=1,customer="영업고객")
            self.assertEqual(self.ask("10월 22일 출하 내역")["query_total"],0)
            self.assertIn("영업고객",str(self.ask("10월 25일 출하 내역")))

    def test_receipt_drafts_are_searchable_only_as_documents(self):
        self.erp.add("Purchase Receipt","PRE-1",status="Draft",docstatus=0,posting_date="2026-11-02")
        self.erp.add("Purchase Receipt","PRE-2",status="Cancelled",docstatus=2,posting_date="2026-11-02")
        self.assertEqual(self.ask("오늘 입고된 자재")["query_total"],0)
        self.assertEqual(self.ask("오늘 미제출 입고 전표")["erp_rows"][0]["number"],"PRE-1")
        self.assertEqual(self.ask("오늘 취소된 입고 전표")["erp_rows"][0]["number"],"PRE-2")
