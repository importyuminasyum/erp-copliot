"""Queries must use the current ERP session, even when refining a previous answer."""
from datetime import date
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from .session import username
from .test_products import FakeERP


class Records(FakeERP):
    def get_list(self, dt, filters, fields, limit, start=0, parent=None, recent=False):
        return super().get_list(dt, filters, fields, limit, start, parent)


@override_settings(MODE="showcase", NIST_ONLY=False, NIST_AI=False, PRODUCT_LINKS="", PROGRESS_DIRECTORY="")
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
        self.erp.add("Purchase Order", "PO-1", docstatus=0, supplier="테스트 A", items=[{"item_code":"AX-5"}])
        self.erp.add("Purchase Order", "PO-2", docstatus=0, supplier="테스트 B", items=[{"item_code":"AX-50"}])
        self.erp.add("Purchase Order Item", "line-1", parent="PO-1", item_code="AX-5")
        self.erp.add("Purchase Order Item", "wrong", parent="PO-2", item_code="AX-5")

    def ask(self,question,**kw):
        response = self.client.post("/api/agent/chat/",dict(question=question,**kw),format="json")
        self.assertEqual(response.status_code,200,response.content)
        return response.json()

    def test_combined_query(self):
        for q in ["ERP서버에서 AX-5 발주서 찾아줘", "구매 주문 AX-5 미제출", "PO-1 상세 조회", "발주서 '테스트 A'"]:
            self.assertEqual([r["number"] for r in self.ask(q)["erp_rows"]],["PO-1"],q)
        self.assertEqual(len(self.ask("어제 발주한 문서")["erp_rows"]),2)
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
