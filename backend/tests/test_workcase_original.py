"""개인 세션의 현재 업무 단계로만 ERP 표준 인쇄본을 연다."""
import pytest
from fastapi.testclient import TestClient

from app import auth, main, settings
from app.erp import ERPError, ERPPermissionError, ERPSessionExpired
from app.flow import engineering_cases

URL = "/workcases/original"
FLOW = "/workcases/flow"
SALE = dict(team="영업", number="DN", index=1, kind="sales_order", step_number="SO")


def document(doctype, name, **data):
    return dict(doctype=doctype, name=name, docstatus=1, **data)


def printed(number):
    return ('<div>외부</div><div class="print-format"><div class="print-heading"><h2>'
            f'<div>가상 전표</div><small class="sub-heading">{number}</small></h2></div>'
            '<table><tr><td colspan="2">제품 &amp; 확인</td></tr></table>'
            '<script>숨김</script><a href="https://example.invalid">연결</a></div>')


class Records:
    def __init__(self):
        self.docs = {doc["name"]: doc for doc in [
            document("Item", "A"),
            document("File", "F", attached_to_doctype="Item", attached_to_name="A", file_name="DWG-A.dwg"),
            document("Work Order", "WO", production_item="A", bom_no="BOM-A", stock_uom="Nos", qty=2, produced_qty=1),
            document("BOM", "BOM-A", item="A"),
            document("Stock Entry", "SE", work_order="WO", purpose="Manufacture", fg_completed_qty=1,
                     items=[dict(item_code="A", is_finished_item=1, stock_uom="Nos", transfer_qty=1)]),
            document("Purchase Order", "PO", supplier="S", items=[dict(item_code="A", name="PO-1")]),
            document("Purchase Receipt", "PR", supplier="S", items=[
                dict(item_code="A", purchase_order="PO", purchase_order_item="PO-1", quality_inspection="QI")]),
            document("Quality Inspection", "QI", item_code="A", batch_no="L", status="Accepted",
                     reference_type="Purchase Receipt", reference_name="PR",
                     readings=[dict(specification="외관", reading_value="양호", status="Accepted")]),
            document("Batch", "L", item="A", disabled=0),
            document("Delivery Note", "DN", customer="C", items=[dict(item_code="A", against_sales_order="SO")]),
            document("Sales Order", "SO", customer="C", items=[dict(item_code="A")]),
        ]}
        self.block = None
        self.prints = []
        self.print_failure = None
        self.printed = printed

    def get_list(self, doctype, filters, fields, limit):
        rows = [doc for doc in self.docs.values() if doc["doctype"] == doctype]
        for *_, field, op, value in filters:
            if field != "purchase_order":
                rows = [doc for doc in rows if doc.get(field) == value]
        if self.block == ("list", doctype):
            return []
        return [{"name": doc["name"]} for doc in rows[:limit]]

    def get_doc(self, doctype, number):
        if self.block == ("read", doctype):
            raise ERPPermissionError()
        return self.docs[number]

    def print_view(self, doctype, number):
        self.prints.append((doctype, number))
        if self.print_failure:
            raise self.print_failure("다른 문서의 내용")
        return self.printed(number)


@pytest.fixture
def scoped(monkeypatch):
    erp = Records()

    def resolve(token):
        if token != "user":
            raise auth.AuthError(401, "로그인 필요")
        return erp, {"usr": "user"}

    monkeypatch.setattr(settings, "PRODUCTION", True)
    monkeypatch.setattr(settings, "ERP_READ_ONLY", True)
    monkeypatch.setattr(auth, "resolve", resolve)
    monkeypatch.setattr(engineering_cases, "read_log", lambda *a: {"state": "unconfigured"})
    return TestClient(main.app, headers={"authorization": "Bearer user"}), erp


@pytest.mark.parametrize("team,root,index,doctype,name", [
    ("설계", "A", 0, "Item", "A"), ("생산", "WO", 0, "Work Order", "WO"),
    ("구매", "PO", 0, "Purchase Order", "PO"), ("품질", "QI", 0, "Quality Inspection", "QI"),
    ("영업", "DN", 0, "Delivery Note", "DN"), ("생산", "WO", 1, "BOM", "BOM-A"),
    ("생산", "WO", 2, "Stock Entry", "SE"), ("구매", "PO", 1, "Purchase Receipt", "PR"),
    ("품질", "QI", 1, "Purchase Receipt", "PR"), ("품질", "QI", 2, "Batch", "L"),
    ("영업", "DN", 1, "Sales Order", "SO"),
])
def test_verified_step_only_even_in_read_only_mode(scoped, team, root, index, doctype, name):
    client, erp = scoped
    ref = dict(team=team, number=root)
    node = client.get(FLOW, params=ref).json()["steps"][index]
    assert node["original"] is True and node["number"] == name and not erp.prints
    r = client.get(URL, params=dict(ref, index=index, kind=node["kind"], step_number=name))
    assert r.status_code == 200 and erp.prints == [(doctype, name)]
    assert "no-store" in r.headers["cache-control"] and r.headers["x-content-type-options"] == "nosniff"
    assert set(r.json()) == {"print"}
    html = r.json()["print"]
    assert f"<small>{name}</small>" in html and '<td colspan="2">제품 &amp; 확인</td>' in html
    assert not any(token in html for token in ("외부", "숨김", "script", "href", "https:"))


@pytest.mark.parametrize("change,status", [
    (dict(index=-1), 422), (dict(index=0), 404), (dict(index=2), 404), (dict(kind="receipt"), 404),
    (dict(step_number="DN"), 404), (dict(step_number=".."), 422), (dict(doctype="Sales Order"), 422),
    (dict(step_number="다른/번호"), 422), (dict(url="https://example.invalid"), 422),
])
def test_only_exact_current_reference_can_print(scoped, change, status):
    client, erp = scoped
    assert client.get(URL, params={**SALE, **change}).status_code == status and not erp.prints


@pytest.mark.parametrize("block,status", [
    (("list", "Delivery Note"), 404), (("read", "Delivery Note"), 403),
    (("list", "Sales Order"), 404), (("read", "Sales Order"), 404),
])
def test_visibility_rechecked_on_open(scoped, block, status):
    client, erp = scoped
    assert client.get(URL, params=SALE).status_code == 200
    erp.block = block
    assert client.get(URL, params=SALE).status_code == status and len(erp.prints) == 1


@pytest.mark.parametrize("change", [{"name": "OTHER"}, {"doctype": "Item"}, {"customer": "다른 고객"}])
def test_related_document_changed(scoped, change):
    client, erp = scoped
    erp.docs["SO"].update(change)
    assert client.get(URL, params=SALE).status_code == 404 and not erp.prints


@pytest.mark.parametrize("status", [0, 2, None, "1", True])
def test_unsubmitted_inspection_never_prints_default_accepted(scoped, status):
    client, erp = scoped
    erp.docs["QI"]["docstatus"] = status
    ref = dict(team="품질", number="QI")
    assert not client.get(FLOW, params=ref).json()["steps"][0]["original"]
    request = dict(ref, index=0, kind="incoming_inspection", step_number="QI")
    assert client.get(URL, params=request).status_code == 404 and not erp.prints


def test_file_and_unconfirmed_references_are_not_printable(scoped):
    client, erp = scoped
    ref = dict(team="설계", number="A")
    nodes = client.get(FLOW, params=ref).json()["steps"]
    assert nodes[1]["number"] == "DWG-A.dwg" and not any(n["original"] for n in nodes[1:])
    request = dict(ref, index=1, kind="drawing", step_number="DWG-A.dwg")
    assert client.get(URL, params=request).status_code == 404
    erp.docs["PR"]["items"][0]["item_code"] = "OTHER"
    receipt = client.get(FLOW, params=dict(team="품질", number="QI")).json()["steps"][1]
    assert receipt["number"] == "PR" and receipt["state"] == "unknown" and not receipt["original"]
    assert not erp.prints


@pytest.mark.parametrize("failure,status", [
    (ERPPermissionError, 403), (ERPSessionExpired, 401), (KeyError, 404), (ERPError, 502),
])
def test_print_permission_and_errors_do_not_expose_erp_details(scoped, failure, status):
    client, erp = scoped
    erp.print_failure = failure
    r = client.get(URL, params=SALE)
    assert r.status_code == status and "다른 문서의 내용" not in r.text and "no-store" in r.headers["cache-control"]


@pytest.mark.parametrize("content", [
    printed("OTHER").replace("제품", "SO"), printed("SO-2"), printed("SO") + printed("OTHER"),
    '<div class="print-format"><small class="sub-heading">SO</small></div>', "<p>로그인 필요</p>",
])
def test_printed_header_number_must_match(scoped, content):
    client, erp = scoped
    erp.printed = lambda n: content
    r = client.get(URL, params=SALE)
    assert r.status_code == 502 and "print" not in r.json() and "OTHER" not in r.text


def test_only_authenticated_production_sessions(scoped, monkeypatch):
    client, erp = scoped
    assert TestClient(main.app).get(URL, params=SALE).status_code == 401
    monkeypatch.setattr(settings, "PRODUCTION", False)
    monkeypatch.setattr(main, "get_erp", lambda: erp)
    assert not any(n["original"] for n in client.get(FLOW, params={"team": "영업", "number": "DN"}).json()["steps"])
    assert client.get(URL, params=SALE).status_code == 404 and not erp.prints
