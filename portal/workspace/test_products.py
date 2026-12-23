import json
from tempfile import NamedTemporaryFile
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase, override_settings
from rest_framework.test import APIClient
from config.testing import integrated_portal

from app.erp import ERPPermissionError, ERPSessionExpired
from quality.models import InspectionGroup, InspectionMeasurement
from .session import username


class FakeERP:
    def __init__(self):
        self.docs = {}
        self.denied = set()
        self.printed = []
        self.add("Item", "AX-5", item_name="서보 모터", item_code="AX-5")
        self.add("Item", "AX-50", item_name="서보 모터 B", item_code="AX-50")
        self.add("Batch", "LOT-77", item="AX-5")
        self.add("Serial No", "SN-123", item_code="AX-5")
        self.add("BOM", "BOM-A", item="AX-5")
        self.add("File", "F", file_name="ECN-155_ECR-146.pdf", attached_to_doctype="BOM", attached_to_name="BOM-A")
        self.add("Quality Inspection", "Q-DRAFT", item_code="AX-5", docstatus=0)
        self.add("Delivery Note Item", "row-1", parent="DN", item_code="AX-5")
        self.add("Delivery Note", "DN", items=[{"item_code":"AX-5"}])

    def add(self, dt, name, **values):
        self.docs[dt, name] = dict(doctype=dt, name=name, modified="2026-11-01", **values)

    def get_doc(self, dt, name):
        if (dt, name) in self.denied:
            raise ERPPermissionError("denied")
        return self.docs[dt, name]

    def get_list(self, dt, filters, fields, limit, start, parent=None):
        def ok(value, op, target):
            if op == "like":
                return target.strip("%").lower() in str(value).lower()
            return value in target if op == "in" else value == target
        return [{k:d.get(k) for k in fields} for (kind, _), d in self.docs.items()
                if kind == dt and all(ok(d.get(k), op, v) for k,op,v in filters)][start:start+limit]

    def print_view(self, dt, name):
        self.printed.append((dt, name))
        return '<div class="print-format"><div class="print-heading"><small class="sub-heading">'+name+'</small></div></div>'


@integrated_portal(MODE="showcase", PRODUCT_LINKS="", PROGRESS_DIRECTORY="")
class ProductTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.erp = FakeERP()
        self.employee = {"usr":"buyer@test.invalid","teams":["구매"]}
        self.client.force_login(get_user_model().objects.create_user(username(self.employee["usr"])))
        session = self.client.session
        session["erp"] = "session"
        session.save()
        resolve = patch("app.auth.resolve",return_value=(self.erp,self.employee))
        resolve.start()
        self.addCleanup(resolve.stop)

    def find(self, term, kind="auto"):
        r = self.client.get("/api/products/", {"q":term,"kind":kind})
        self.assertEqual(r.status_code, 200, r.content)
        return [c["id"] for c in r.json()["candidates"]]

    def history(self, key="AX-5"):
        response = self.client.get("/api/products/history/", {"id":key})
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()["documents"]

    def preview(self, token):
        return self.client.get("/api/products/original/", {"ref":token})

    def manufacture(self):
        self.erp.add("BOM Item", "bi", item_code="AX-5", parent="BOM-P")
        self.erp.add("BOM", "BOM-P", item="AX-50", docstatus=1, items=[dict(item_code="AX-5", qty=1)])
        self.erp.add("Stock Entry Detail", "s", item_code="AX-5", parent="STE")
        self.erp.add("Stock Entry", "STE", purpose="Manufacture", posting_date="2026-12-10", docstatus=1,
                     items=[dict(item_code="AX-5", s_warehouse="raw", serial_no="C1", qty=1),
                            dict(item_code="AX-50", is_finished_item=1, t_warehouse="out", serial_no="S1", qty=1)])
        self.erp.add("Delivery Note Item", "d", item_code="AX-50", parent="DN-2")
        self.erp.add("Delivery Note", "DN-2", customer="customer-A", posting_date="2026-12-12", docstatus=1,
                     items=[dict(item_code="AX-50", serial_no="S1", qty=1)])

    def trace(self):
        return self.client.get("/api/products/history/", {"id":"AX-5"}).json()["assembly"]

    @patch("workspace.drawing_impact.reference", return_value=("ECN-2611-004", ""))
    def test_drawing_agent_checks_delivery_and_rejects_changed_impact(self, reference):
        self.manufacture()
        self.erp.add("Item", "JM-3", item_code="JM-3")
        self.erp.add("File", "DWG", file_name="DWG-JM3-RevB_관절모듈_도면.pdf",
                     attached_to_doctype="Item", attached_to_name="JM-3")
        self.erp.docs["Stock Entry Detail","s"]["item_code"] = "JM-3"
        self.erp.docs["Stock Entry","STE"]["items"][0].update(item_code="JM-3", serial_no="JM3-2429-2")
        path = "/api/agent/drawing-impact/"
        args = {"run":"SIM-JM-02"}
        result = self.client.get(path, args).json()
        self.assertEqual(result["paths"][0]["delivery"]["customer"], "customer-A")
        body = {"drawing_run":args["run"],"kind":"hold","ticket":result["ticket"],"note":"출하 예정분 검토"}
        self.erp.denied.add(("Delivery Note","DN-2"))
        self.assertEqual(self.client.post("/api/handoffs/", body, format="json").status_code, 409)
        limited = self.client.get(path, args).json()
        self.assertIsNone(limited["paths"][0]["delivery"])
        self.assertNotIn("customer-A", str(limited))
        self.erp.denied.add(("File","DWG"))
        self.assertEqual(self.client.get(path, args).status_code, 404)

    @patch("workspace.design_chat.reference", return_value=("ECN-2611-004", ""))
    def test_simulated_ecr_rechecks_file_ecn_and_only_displays_authorized_shipments(self, ref):
        self.manufacture()
        self.erp.add("Item", "JM-3", item_code="JM-3")
        self.erp.add("File", "DWG", file_name="DWG-JM3-RevB_관절모듈_도면.pdf",
                     attached_to_doctype="Item", attached_to_name="JM-3")
        self.erp.docs["Stock Entry Detail","s"]["item_code"] = "JM-3"
        self.erp.docs["Stock Entry","STE"]["items"][0].update(
            item_code="JM-3", serial_no="JM3-2428-2,JM3-2428-3,JM3-2428-4")
        ecr = "ECR-SIM-JM3-001"

        def ask(text):
            return self.client.post("/api/agent/chat/", {"question":text, "previous_item":"JM-3"}, format="json").json()

        self.assertEqual(self.find(ecr), ["JM-3"])
        data = self.client.get("/api/products/history/", {"id":"JM-3"}).json()
        self.assertIn(ecr, data["aliases"]["ecr"])
        form = next(d for d in data["documents"] if d["number"] == ecr)
        self.assertEqual(form["origin"], "simulated")
        self.assertNotIn("preview", form)
        self.assertIn("ECN-2611-004", form["source"])
        for q in ["ECR 번호", "JM-3 ECR부터 출하 고객까지", ecr]:
            result = ask(q)
            self.assertEqual(result["ecr_path"], data["drawing_demo"])
            self.assertIn("customer-A", result["text"])
            self.assertIn("가상 ECR", result["text"])
        self.erp.denied.add(("Delivery Note","DN-2"))
        limited = ask("ECR 번호")
        self.assertNotIn("customer-A", str(limited))
        self.assertIn("출하 고객 미확인", limited["text"])
        self.erp.denied.add(("Stock Entry","STE"))
        self.assertNotIn("S1", str(ask("ECR 번호")["ecr_path"]))
        with self.settings(MODE="erp"):
            self.assertNotIn(ecr, str(ask("ECR 번호")))
            self.assertFalse(self.find(ecr))
        ref.return_value = ("ECN-OTHER","")
        self.assertFalse(self.find(ecr))
        self.assertNotIn(ecr, str(ask("JM-3 ECR 번호")))
        ref.return_value = ("ECN-2611-004","")
        self.erp.denied.add(("File","DWG"))
        self.assertFalse(self.find(ecr))
        self.assertNotIn("ecr_path", ask("ECR 번호"))

    def test_component_agent_and_history_agree(self):
        self.manufacture()
        paths = self.trace()
        self.assertEqual(paths[0]["delivery"]["customer"], "customer-A")
        self.assertTrue(paths[0]["reference"])
        self.assertEqual(paths[0]["parts"], ["C1"])
        self.erp.docs["Stock Entry", "STE"]["bom_no"] = "BOM-P"
        paths = self.trace()
        self.assertFalse(paths[0]["reference"])
        response = self.client.post("/api/agent/chat/", {"question":"AX-5가 들어간 완제품이 출하됐는지"}, format="json")
        self.assertEqual(response.json()["assembly"], paths)
        self.erp.denied.add(("Delivery Note", "DN-2"))
        self.assertIsNone(self.trace()[0]["delivery"])
        self.erp.denied.add(("Stock Entry", "STE"))
        self.assertEqual(self.trace(), [])

    def test_component_rejects_weak_matches(self):
        self.manufacture()
        doc = self.erp.docs["Delivery Note", "DN-2"]
        for extra in [dict(docstatus=0), dict(docstatus=2), dict(is_return=1), dict(posting_date="2026-12-01"),
                      dict(items=[dict(item_code="AX-50", qty=1)]),
                      dict(items=[dict(item_code="AX-50", qty=1, serial_no="S10")]),
                      dict(items=[dict(item_code="AX-5", qty=1, serial_no="S1")])]:
            with self.subTest(extra=extra), patch.dict(doc, extra):
                self.assertIsNone(self.trace()[0]["delivery"])
        self.erp.add("Delivery Note Item", "dup", item_code="AX-50", parent="DN-3")
        self.erp.add("Delivery Note", "DN-3", customer="customer-B", posting_date="2026-12-13", docstatus=1,
                     items=doc["items"])
        self.assertIsNone(self.trace()[0]["delivery"])
        self.erp.docs["Stock Entry", "STE"]["docstatus"] = 0
        self.assertEqual(self.trace(), [])

    def waiting(self):
        self.manufacture()
        self.erp.add("Stock Entry Detail", "output", item_code="AX-50", parent="STE")
        self.erp.add("Serial No", "S1", item_code="AX-50", status="Active", warehouse="FG Stores")
        doc = self.erp.docs["Delivery Note", "DN-2"]
        doc["docstatus"] = 0
        return doc

    def ask_progress(self, question, previous=""):
        response = self.client.post("/api/agent/chat/", {"question":question,"previous_item":previous}, format="json")
        self.assertEqual(response.status_code, 200)
        return response.json()["assembly"]

    def test_pending_by_serial_and_previous_item_do_not_claim_an_unidentified_draft(self):
        doc = self.waiting()
        doc["items"][0].pop("serial_no")
        path = self.trace()[0]
        self.assertEqual(path["progress"]["stage"], "창고 보관")
        self.assertIn("FG Stores", str(path))
        self.assertIn("시리얼이 비어", path["progress"]["gap"])
        self.assertNotIn("DN-2", str(path))
        self.assertIn("사유 미확인", path["progress"]["reason"])
        for question, previous in [("왜 출하 안됐어?", "S1"), ("왜 안 나갔어?", "AX-5"),
                                   ("AX-50 출하 미확인 제품 진행 상황", "")]:
            answer = self.ask_progress(question, previous)
            self.assertEqual(answer[0]["progress"], path["progress"])
            self.assertNotIn("customer-A", str(answer))

    def test_only_exact_draft_and_sales_row_can_explain_a_hold(self):
        doc = self.waiting()
        doc["items"][0].update(against_sales_order="SO-1", so_detail="row")
        self.erp.add("Sales Order", "SO-1", docstatus=1, status="On Hold", hold_reason="주소 재확인",
                     items=[dict(name="row", item_code="AX-50")])
        state = self.trace()[0]["progress"]
        self.assertIn("주소 재확인", state["reason"])
        self.assertIn("DN-2", str(state))
        doc["items"][0]["so_detail"] = "different"
        self.assertNotIn("주소 재확인", str(self.trace()))
        doc["items"][0]["so_detail"] = "row"
        self.erp.denied.add(("Sales Order", "SO-1"))
        self.assertEqual(self.trace()[0]["progress"]["stage"], "출하 전표 작성 중")
        self.assertNotIn("주소 재확인", str(self.trace()))
        self.erp.denied.update({("Serial No","S1"),("Delivery Note","DN-2")})
        state = self.trace()[0]["progress"]
        self.assertEqual(state["stage"], "제조 완료")
        self.assertNotIn("FG Stores", str(state))
        self.assertNotIn("DN-2", str(state))

    def test_outgoing_quality_evidence_is_not_a_hold(self):
        self.waiting()
        self.erp.add("Quality Inspection", "QI-1", docstatus=1, inspection_type="Outgoing", item_code="AX-50",
                     item_serial_no="S10", status="Rejected", report_date="2026-12-11")
        self.assertNotIn("QI-1", str(self.trace()))
        self.erp.docs["Quality Inspection","QI-1"]["item_serial_no"] = "S1"
        state = self.trace()[0]["progress"]
        self.assertIn("QI-1", str(state))
        self.assertIn("사유 미확인", state["reason"])
        self.erp.docs["Delivery Note","DN-2"]["docstatus"] = 1
        self.assertNotIn("progress", self.trace()[0])

    def test_six_terms_one_product_and_same_history(self):
        expected = self.history()
        self.assertEqual({d["number"] for d in expected},
                         {"AX-5", "BOM-A", "LOT-77", "SN-123", "DN", "F", "Q-DRAFT"})
        for term in ["서보 모터 B", "서보"]:
            self.assertIn("AX-50", self.find(term))
        for q in ["서보 모터", "ax-5", "ECN No. 155", "ecr-146", "LOT-77", "시리얼 번호 SN-123"]:
            ids = self.find(q)
            self.assertIn("AX-5", ids)
            if q != "서보 모터":
                self.assertEqual(ids, ["AX-5"])
            self.assertEqual([r["number"] for r in self.history(ids[0])], [r["number"] for r in expected])
        self.assertFalse(self.find("AX-5", "serial"))
        self.assertFalse(self.find("ECN-15"))
        self.assertFalse(self.find("SN-12"))

    @patch("workspace.design_chat.reference")
    def test_drawing_ecn_followup_rechecks_item_file_and_permissions(self, reference):
        def ask(question, **context):
            return self.client.post("/api/agent/chat/", {"question":question, **context}, format="json").json()

        for key, code in (("A","AX-5"), ("B","AX-5"), ("C","AX-50")):
            self.erp.add("File", key, file_name=f"DWG-AX-5-{key}_도면.pdf",
                         attached_to_doctype="Item", attached_to_name=code)
        reference.side_effect = lambda erp, file: ({"A":"ECN-101","B":"","C":"ECN-303"}[file["name"]], "")
        self.assertEqual(ask("ecn no 알려줘")["source"], "조회 대상 확인")
        self.assertEqual(ask("AX-5 AX-50 ECN 번호")["source"], "조회 대상 확인")
        reference.assert_not_called()
        ctx = {"previous_item":"AX-5", "previous_drawing":"DWG-AX-5-A_도면.pdf"}
        for q in ("ecn no 알려줘", "ECN No. 알려 주세요", "그 도면 ECN 번호가 뭐야?", "ecn번호?", "ECN은?"):
            result = ask(q, **ctx)
            self.assertIn("AX-5 도면의 ECN 번호는 ECN-101", result["text"])
            self.assertEqual(len(result["drawings"]), 1)
            self.assertNotIn("ECN-303", str(result))
        self.assertIn("ECN-303", ask("AX-50 ECN No.", **ctx)["text"])
        multiple = ask("AX-5 도면 ECN 번호 알려줘")
        self.assertCountEqual([row["drawing_ecn"] for row in multiple["drawings"]], ["ECN-101",""])
        self.assertIn("하나로 확인할 수 없습니다", ask("ECN 번호", previous_item="AX-5",
                                               previous_drawing="DWG-AX-5-B_도면.pdf")["text"])
        self.assertEqual(ask("ECN No. 155", **ctx)["products"][0]["id"], "AX-5")
        self.erp.denied.add(("File","A"))
        reference.reset_mock()
        self.assertEqual(ask("ECN No.", **ctx)["drawings"], [])
        self.erp.denied.add(("Item","AX-50"))
        self.assertEqual(ask("AX-50 ECN 번호 알려줘", **ctx)["drawings"], [])
        reference.assert_not_called()
        with self.settings(NIST_ONLY=True):
            self.assertEqual(ask("ecn no 알려줘", **ctx)["source"], "NIST · 조회 범위")

    def test_followup_lot_requires_matching_manufacture_and_material(self):
        self.manufacture()
        self.erp.add("Stock Entry Detail", "o", item_code="AX-50", parent="STE")
        entry = self.erp.docs["Stock Entry","STE"]
        line = entry["items"][0]
        line.update(serial_and_batch_bundle="bundle", name="s")
        self.erp.add("Serial and Batch Bundle", "bundle", docstatus=1, item_code="AX-5",
                     voucher_type="Stock Entry", voucher_no="STE", voucher_detail_no="s",
                     entries=[dict(batch_no="LOT-77")])

        def lots():
            return self.client.post("/api/agent/chat/", {"question":"LOT 번호 목록",
                                    "previous_item":"AX-50"}, format="json").json()["text"]

        self.assertIn("투입 부품 AX-5 · LOT LOT-77", lots())
        self.assertNotIn("자체 LOT", lots())
        self.erp.docs["Serial and Batch Bundle","bundle"]["voucher_no"] = "STE-other"
        self.assertNotIn("LOT-77", lots())
        line.update(batch_no="LOT-77")
        self.assertIn("LOT-77", lots())
        entry["docstatus"] = 0
        self.assertNotIn("LOT-77", lots())
        entry["docstatus"] = 1
        self.erp.denied.add(("Stock Entry","STE"))
        self.assertNotIn("LOT-77", lots())

    def test_bom_server_catalog_and_scoped_followup(self):
        def ask(question, key=""):
            response = self.client.post("/api/agent/chat/", {"question":question, "previous_item":key}, format="json")
            self.assertEqual(response.status_code, 200, response.content)
            return response.json()

        self.manufacture()
        self.erp.add("BOM", "CANCELLED", item="AX-5", docstatus=2)
        for term in ("bom erp 서버", "**bom erp 서버**", "BOM\u200b ERP서버", "ERP Next 서버에 있는 BOM", "ERPNext 서버에서 BOM 조회해줘", "ERP BOM", "자재 명세서", "bom"):
            data = ask(term)
            self.assertEqual(data["source"], "ERPNext · BOM 목록", term)
            self.assertEqual([r["title"] for r in data["catalog"]], ["BOM-A", "BOM-P"])
            self.assertEqual(data["catalog"][0]["document"], "BOM:BOM-A")
        self.assertIn("BOM-A", ask("bom erp 서버", "AX-5")["text"])
        for term in ("ERP 서버 AX-50 BOM", "bom AX-50 조회", "AX-50 BOM ERPNext"):
            result = ask(term, "AX-5")
            self.assertEqual(result["product_item"], "AX-50", term)
            self.assertIn("BOM-P", result["text"])
        self.assertNotIn("catalog", ask("BOM 삭제해줘"))
        self.assertIn("자재명세서", ask("BOM이 뭐야?")["text"])
        self.erp.denied.update({("Item","AX-5"),("BOM","BOM-P")})
        hidden = ask("전체 BOM 목록", "AX-50")
        self.assertEqual(hidden["catalog"], [])
        self.assertNotIn("BOM-A", str(hidden))
        self.assertNotIn("BOM-P", str(hidden))
        with self.settings(NIST_ONLY=True):
            self.assertEqual(ask("bom erp 서버")["source"], "NIST · 조회 범위")

    def test_product_followups_recheck_evidence_and_change_target(self):
        self.manufacture()
        self.erp.add("Work Order", "WO-1", production_item="AX-5", status="In Process")
        self.erp.add("Delivery Note Item", "direct", item_code="AX-5", parent="DIRECT")
        self.erp.add("Delivery Note", "DIRECT", customer="direct-A", posting_date="2026-12-13",
                     docstatus=1, items=[dict(item_code="AX-5", qty=1)])

        def ask(question, key="AX-5"):
            result = self.client.post("/api/agent/chat/", {"question":question, "previous_item":key}, format="json")
            self.assertEqual(result.status_code, 200, result.content)
            return result.json()

        for q, expected in [("ecr no 알려줘", "ECR-146"), ("BOM도 보여줘", "BOM-A"),
                            ("그럼 LOT 번호는?", "LOT-77"), ("생산 이력", "WO-1"),
                            ("생산 이력 조회해줘", "S1"), ("출하 고객은 누구야?", "customer-A"),
                            ("납품처 알려줘", "direct-A")]:
            result = ask(q)
            self.assertEqual(result.get("product_item") or result.get("delivery_item"), "AX-5")
            self.assertIn(expected, result["text"])
            self.assertEqual(ask(q,"")["source"], "조회 대상 확인")
        self.assertIn("BOM-P", ask("BOM")["text"])
        self.assertNotIn("BOM-A", ask("AX-50 BOM")["text"])
        self.assertEqual(ask("AX-50 생산 이력")["product_item"], "AX-50")
        for term in ("LOT-77", "ECR No. 146"):
            self.assertEqual(ask(term)["products"][0]["id"], "AX-5")
        self.erp.denied.update({("File","F"),("BOM","BOM-A"),("Batch","LOT-77"),
                                ("Work Order","WO-1"),("Stock Entry","STE"),("Delivery Note","DIRECT"),
                                ("Delivery Note","DN-2")})
        for q, hidden in [("ECR 번호", "ECR-146"), ("BOM", "BOM-A"), ("LOT","LOT-77"),
                          ("생산 이력", "WO-1"), ("생산 이력","S1"), ("출하 고객", "customer-A"),
                          ("출하 고객", "direct-A")]:
            self.assertNotIn(hidden, str(ask(q)))
        with self.settings(NIST_ONLY=True):
            self.assertEqual(ask("BOM")["source"], "NIST · 조회 범위")

    def test_chat_reuses_product_search_for_all_six_keys(self):
        for term in ["제품명 서보 모터", "품번 AX-5", "ECN No. 155", "ecr-146", "LOT-77", "시리얼 번호 SN-123"]:
            response = self.client.post("/api/agent/chat/", {"question":term+" 이력 조회"}, format="json")
            self.assertEqual(response.status_code, 200)
            result = response.json()
            self.assertIn("AX-5", [item["id"] for item in result["products"]], term)
            self.assertNotIn("documents", result)
        self.assertFalse(self.client.post("/api/agent/chat/", {"question":"ECN-15"}, format="json").json()["products"])

    def test_recheck_parent_and_doc_on_open(self):
        docs = {d["number"]:d for d in self.history()}
        self.assertNotIn("preview", docs["Q-DRAFT"])
        ref = docs["DN"]["preview"]
        self.assertEqual(self.preview(ref).status_code, 200)
        self.erp.denied.add(("Delivery Note", "DN"))
        self.assertEqual(self.preview(ref).status_code, 404)
        self.assertEqual(self.preview(ref+"x").status_code, 404)
        self.assertEqual(self.erp.printed, [("Delivery Note","DN")])
        self.erp.denied.add(("BOM", "BOM-A"))
        self.assertFalse(self.find("ECN-155"))
        self.assertEqual(self.preview(docs["F"]["preview"]).status_code, 404)
        self.assertNotIn("ECN-155", str(self.history()))

    def test_no_implicit_fallback_and_no_wrong_parent(self):
        self.erp.docs["Delivery Note","DN"]["items"] = [{"item_code":"AX-50"}]
        self.assertNotIn("DN", [r["number"] for r in self.history()])
        with patch.object(self.erp, "get_list", side_effect=ERPSessionExpired("expired")):
            self.assertEqual(self.client.get("/api/products/", {"q":"test"}).status_code, 401)
        self.assertEqual(APIClient().get("/api/products/", {"q":"AX"}).status_code, 401)

    def test_long_history_and_erp_page_limit(self):
        for i in range(517):
            self.erp.add("Serial No", f"LONG-{i}", item_code="AX-5")
        original = self.erp.get_list

        def short_page(*args, **kwargs):
            kwargs["limit"] = min(37, kwargs["limit"])
            return original(*args, **kwargs)

        with patch.object(self.erp, "get_list", side_effect=short_page):
            docs = self.history()
            self.assertEqual(len([d for d in docs if d["number"].startswith("LONG-")]), 517)
            self.assertEqual(self.find("LONG-516"), ["AX-5"])

    def test_public_links_show_only_published_metadata(self):
        self.erp.denied.add(("Delivery Note","DN"))
        with NamedTemporaryFile(mode="w") as out, self.settings(PRODUCT_LINKS=out.name):
            json.dump({"source":"erp","products":[{"id":"AX-5","documents":[
                {"team":"영업","number":"DN"},{"team":"영업","number":"NOT-PUBLISHED"}]}]}, out)
            out.flush()
            shared = {("영업","DN"):{"status":"제출됨", "modified":"2026-11-01"}}
            with patch("workspace.product_erp.directory",return_value=(shared,"2026-11-01","")):
                docs = {d["number"]:d for d in self.history()}
                self.assertEqual(docs["DN"]["status"], "제출됨")
                self.assertNotIn("preview", docs["DN"])
                self.assertNotIn("NOT-PUBLISHED", docs)

    def test_configured_change_register(self):
        self.erp.add("Change Request", "CR2", part="AX-5", change_number="CH-5")
        cfg = json.dumps({"doctype":"Change Request","item":"part","ecr":"change_number"})
        with patch.dict("os.environ", {"COPILOT_ECR_SOURCE":cfg}):
            self.assertEqual(self.find("CH-5"), ["AX-5"])
            self.assertIn("CR2", [d["number"] for d in self.history()])
            self.erp.denied.add(("Change Request","CR2"))
            self.assertFalse(self.find("CH-5"))

    @override_settings(NIST_ONLY=True)
    def test_serial_collision_group_identity_and_explicit_mapping(self):
        for part, serial in [("Plate","1; 2"),("Cover","1"),("Box","10")]:
            group = InspectionGroup.objects.create(group_key=part, source_file="FAIR/"+part, inspection_group_id="117",
                serial_numbers=serial, inspection_status="PASS", characteristic_count=1, failed_characteristics=0)
            InspectionMeasurement.objects.create(group=group, part=part, measurement_key=part,
                characteristic_id="1", characteristic_status="PASS", characteristic_type="Cone")
        with patch.object(self.erp,"get_list",side_effect=AssertionError("unexpected ERP data")):
            self.assertEqual(self.find("1"), ["Cover","Plate"])
            self.assertEqual(self.find("시리얼 2"), ["Plate"])
            self.assertEqual(self.find("플레이트"), ["Plate"])
            self.assertFalse(self.find("ECN-155"))
            pk = self.history("Plate")[0]["group_id"]
            page = self.client.get("/api/measurements/", {"group_id":pk}).json()
            self.assertEqual([r["part"] for r in page["results"]], ["Plate"])
            with NamedTemporaryFile(mode="w") as out, self.settings(PRODUCT_LINKS=out.name):
                json.dump({"source":"nist","products":[{"id":"Plate","code":["P-2"],"lot":["L1"],
                    "ecn":["ECN-155"],"ecr":["ECR-5"]}]}, out)
                out.flush()
                for term in ["plate","P-2","L1","ecn-155","ECR-5","2"]:
                    self.assertEqual(self.find(term), ["Plate"])
                    self.assertEqual(self.history("Plate")[0]["group_id"], pk)

    def test_simulation_is_not_an_erp_record(self):
        params = {"id":"SIM-CASE-01", "dataset":"nist-case"}
        self.assertEqual(self.client.get("/api/products/history/", {"id":"SIM-CASE-01"}).status_code, 404)
        regular=self.client.get("/api/products/history/", {"id":"AX-5","dataset":"erp"}).json()
        self.assertEqual(regular["origin"], "erp-demo")
        self.assertTrue(all(d["id"] and d["origin"]=="erp-demo" for d in regular["documents"]))
        self.assertEqual(self.client.get("/api/products/history/", {"id":"AX-5","dataset":"nist"}).status_code,400)
        self.assertEqual(self.client.get("/api/products/history/", dict(params, id="AX-5")).status_code, 404)
        self.assertEqual(APIClient().get("/api/products/history/", params).status_code, 401)
        for mode, only in [("erp",False),("showcase",True)]:
            with self.settings(MODE=mode, NIST_ONLY=only):
                self.assertFalse(self.find("SIM-CASE-01"))
                self.assertEqual(self.client.get("/api/products/history/", params).status_code, 404)
        missing = self.client.get("/api/products/history/", params).json()
        self.assertIn("Box", missing["warning"])
        self.assertFalse(any(d["origin"]=="nist" for d in missing["documents"]))

    def test_simulation_sources_search_and_trace(self):
        call_command("load_nist", verbosity=0)
        for term in ["정밀 제어함", "SIM-CASE-01", "ECN-SIM-001", "ECR-SIM-001", "LOT-SIM-BOX-01",
                     "LOT-SIM-COVER-01", "LOT-SIM-PLATE-01", "SN-SIM-001", "Plate", "SIM-COVER"]:
            self.assertEqual(self.find(term), ["SIM-CASE-01"])
        with patch.object(self.erp,"get_doc",side_effect=AssertionError("No ERP document in simulation")):
            result = self.client.get("/api/products/history/", {"id":"SIM-CASE-01","dataset":"nist-case"}).json()
        self.assertFalse(result["warning"])
        docs=result["documents"]
        by_id={r["id"]:r for r in docs}
        self.assertEqual(len(by_id),len(docs))
        self.assertTrue(all(r["id"].endswith(r["source"]+"#"+r["number"]) for r in docs if r.get("group_id")))
        self.assertFalse(any("preview" in d for d in docs))
        real=[d for d in docs if d["origin"]=="nist"]
        self.assertEqual(len(real),178)
        self.assertEqual(sum(d.get("count",0) for d in real),4229)
        self.assertEqual(sum(d.get("failed",0) for d in real),154)
        self.assertEqual(sum(d.get("flagged",0) for d in real),76)
        self.assertEqual({r["part"] for r in real},{"Box","Plate","Cover"})
        edges=result["chain"]["edges"]
        reached={"ECR-SIM-001"}
        for edge in edges:
            a,b=by_id[edge["source"]],by_id[edge["target"]]
            self.assertEqual(b["origin"],"simulated")
            if a["origin"]=="nist":
                self.assertEqual(edge["basis"],"reference")
                self.assertIn(b["stage"],["품질","생산"])
                self.assertFalse(a.get("lot"))
                continue
            self.assertEqual(edge["basis"],"simulated")
            self.assertLessEqual(a["date"],b["date"])
            if a["id"] in reached:
                reached.add(b["id"])
        self.assertEqual(reached,{r["id"] for r in docs if r["origin"]=="simulated"})
        self.assertIn("CUST-SIM-001",reached)
        self.assertLess(by_id["ECN-SIM-001"]["date"],by_id["MAIL-SIM-001"]["date"])
        self.assertLess(by_id["MAIL-SIM-001"]["date"],by_id["WO-SIM-001"]["date"])
        answer=self.client.post("/api/agent/chat/",{"question":"SN-SIM-001 출하 고객 알려줘"},format="json").json()
        self.assertIn("다온자동화(가상)",answer["text"])
        self.assertIn("NIST 실측",answer["text"])
        self.assertIn("FAIL 149",answer["text"])
        self.assertEqual(answer["related"]["query"]["productSearch"], "SIM-CASE-01")
        self.assertEqual(InspectionMeasurement.objects.count(),4229)

    def test_failure_paths_are_scoped_to_the_source_measurement(self):
        call_command("load_nist", verbosity=0)
        failures = InspectionMeasurement.objects.select_related("group").filter(characteristic_status="FAIL")
        self.assertEqual(failures.count(),154)
        comparisons = []
        for m in failures:
            response = self.client.get(f"/api/measurements/{m.pk}/impact/")
            self.assertEqual(response.status_code,200)
            path = response.json()
            self.assertEqual(path["group"],"qif:"+m.group.group_key)
            self.assertEqual(path["measurement"]["id"],m.pk)
            self.assertEqual(path["measurement"]["measured_value"],m.measured_value)
            fail,part,lot,unit,customer = path["nodes"]
            self.assertEqual(part["title"],m.part)
            self.assertEqual(lot["title"],f"LOT-SIM-{m.part.upper()}-01")
            self.assertEqual([d["part"] for d in lot["docs"]],[m.part,m.part])
            self.assertEqual(unit["title"],"SN-SIM-001")
            self.assertEqual(customer["title"],"다온자동화(가상)")
            agent = path["agent"]
            comparisons.append(agent["finding"]["comparison"])
            self.assertEqual(agent["finding"]["measurement"],m.pk)
            self.assertEqual(agent["finding"]["origin"],"nist")
            self.assertIn(m.measured_value,agent["finding"]["reason"])
            self.assertNotIn("가상", agent["finding"]["reason"])
            self.assertEqual(agent["impact"]["origin"],"simulated")
            for node in [lot, unit, customer]:
                self.assertIn(node["title"],agent["impact"]["text"])
            self.assertEqual(agent["impact"]["delivery"],customer["detail"])
            self.assertIn("확인되지",agent["impact"]["limit"])
            self.assertEqual(len(agent["actions"]),3)
            if m.pk == 5:
                self.assertIn("하한 89보다 0.047",agent["finding"]["reason"])
            if m.pk == 3629:
                self.assertIn("상한 2.754보다 0.4495",agent["finding"]["reason"])
            if not m.minimum:
                self.assertIn("계산할 수 없습니다",agent["finding"]["reason"])
                self.assertIn("공차",agent["actions"][0])
            self.assertEqual([n["origin"] for n in path["nodes"]],["nist"]*2+["simulated"]*3)
            self.assertEqual([e["basis"] for e in path["edges"]],["nist","reference","simulated","simulated"])
        self.assertEqual(comparisons.count("missing"),5)
        self.assertEqual(comparisons.count("above")+comparisons.count("below"),149)
        url=f"/api/measurements/{failures.first().pk}/impact/"
        self.assertEqual(APIClient().get(url).status_code,401)
        for mode,only in [("erp",False),("showcase",True)]:
            with self.settings(MODE=mode,NIST_ONLY=only):
                self.assertEqual(self.client.get(url).status_code,404)
        for flag in [False,True]:
            m = InspectionMeasurement.objects.filter(characteristic_status="PASS",needs_check=flag).first()
            self.assertEqual(self.client.get(f"/api/measurements/{m.pk}/impact/").status_code,404)

    def test_incomplete_impact_chain_never_substitutes_a_customer(self):
        from . import nist_case
        call_command("load_nist", verbosity=0)
        product=nist_case.history(nist_case.CODE)
        failed=InspectionMeasurement.objects.filter(characteristic_status="FAIL").first()
        for target in [product["chain"]["work"], product["chain"]["delivery"],product["chain"]["customer_id"]]:
            modified={**product,"chain":{**product["chain"],"edges":[
                e for e in product["chain"]["edges"] if e["target"]!=target]}}
            with patch("workspace.nist_case.history",return_value=modified):
                r=self.client.get(f"/api/measurements/{failed.pk}/impact/")
                self.assertEqual(r.status_code,404)
                self.assertNotIn("다온",str(r.json()))

    @override_settings(NIST_AI=True)
    def test_failure_agent_never_uses_model_values_or_bypasses_scope(self):
        import httpx
        call_command("load_nist", verbosity=0)

        def ask(pk, text):
            return self.client.post(f"/api/measurements/{pk}/ask/",
                                    {"question":text,"scope":"failure"}, format="json")
        with patch("quality.questions.httpx.Client.post") as post:
            post.return_value.raise_for_status.return_value.json.return_value = {"message":{"content":"impact"}}
            reply=ask(5,"영향받은 고객은 어디인가요?").json()
            self.assertEqual(reply["method"],"로컬 모델 분류")
            self.assertEqual(reply["source"],"가상 시나리오")
            self.assertIn("SN-SIM-001",reply["text"])
            self.assertIn("확인되지",reply["text"])
            post.return_value.raise_for_status.return_value.json.return_value = {"message":{"content":"고객 9999곳"}}
            self.assertNotIn("9999",ask(5,"출하 고객은?").json()["text"])
            post.reset_mock()
            passed=InspectionMeasurement.objects.filter(characteristic_status="PASS").first()
            self.assertEqual(ask(passed.pk,"영향").status_code,404)
            with self.settings(NIST_ONLY=True):
                self.assertEqual(ask(5,"영향").status_code,404)
            with self.settings(MODE="erp"):
                self.assertEqual(ask(5,"영향").status_code,404)
            post.assert_not_called()
        with patch("quality.questions.httpx.Client.post", side_effect=httpx.ConnectError("offline")):
            self.assertIn("0.047",ask(5,"불합격 사유").json()["text"])
            self.assertIn("근본 원인",ask(5,"공정 원인은?").json()["text"])
            self.assertIn("기준서",ask(1294,"다음 조치").json()["text"])
            self.assertIn("LOT-SIM-BOX-01",ask(1766,"가상 출하 고객").json()["text"])
