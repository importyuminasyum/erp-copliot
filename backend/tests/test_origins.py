"""실제 ERP 응답에서 저장한 시연 리포트와 권한별 가짜 문서를 함께 사용한다."""
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import main
from app.erp import ERPError
from app.flow.origins import Lookup
from app.trace import TraceConflict, build_impact

ROWS = json.loads((Path(__file__).parent / "trace_rows_R-2411-07.json").read_text(encoding="utf-8"))
LOT = "R-2411-07"
SERIAL = "RA6-26-0278"
DN = "MAT-DN-2026-00001"
CUSTOMER = "세종오토부품(가상)"


class Records:
    def __init__(self):
        self.forward = 0
        self.documents = {
            ("Customer", CUSTOMER): {},
            ("Delivery Note", DN): {"docstatus": 1, "customer": CUSTOMER,
                                    "items": [{"item_code": "RA-6", "serial_and_batch_bundle": "SB1"}]},
            ("Serial and Batch Bundle", "SB1"): {"docstatus": 1, "entries": [{"serial_no": SERIAL}]*2},
            ("Serial No", SERIAL): {"item_code": "RA-6"},
            ("Batch", LOT): {"item": "RD-80", "disabled": 0},
            ("Purchase Order", "PO"): {"docstatus": 1},
            ("Purchase Receipt", "PR"): {"docstatus": 1, "items": [
                {"batch_no": "Other", "purchase_order": "PO2"}, {"batch_no": LOT, "purchase_order": "PO"}]},
        }

    def get_doc(self, kind, name):
        if name == "hidden":
            raise ERPError("열람할 수 없는 LOT")
        return {"name": name, **self.documents[kind, name]}

    def get_list(self, kind, **kw):
        return {"Delivery Note": [{"name": DN}], "Purchase Receipt Item": [{"parent":"PR"}]}[kind]

    def trace_backward(self, item, serial):
        assert serial == SERIAL
        return [{"item_code": item, "serial_no": SERIAL}, {"batch_no":LOT}, {"batch_no": LOT}, {"batch_no":"hidden"}]

    def trace_forward(self, item, lot):
        self.forward += 1
        return ROWS


def test_customer_verifies_each_product_and_deduplicates():
    erp = Records()
    result = Lookup(erp).find("고객", CUSTOMER)
    assert len(result["paths"]) == erp.forward == 1
    p = result["paths"][0]
    assert p["serial"] == SERIAL and p["lot"] == LOT and p["document"] == DN
    assert p["layers"] == [["JM3-2428-2", "JM3-2428-3", "JM3-2428-4"]]
    assert result["unavailable"] == ["LOT 대조"] and "hidden" not in str(result)


def test_delivery_without_forward_match_does_not_invent_path():
    erp = Records()
    erp.trace_forward = lambda *_: [r for r in ROWS if r.get("reference_doctype") != "Delivery Note"]
    result = Lookup(erp).find("고객", CUSTOMER)
    assert not result["paths"] and "정방향 이력 불일치" in result["unavailable"]
    assert Lookup(erp).find("제품", SERIAL)["paths"][0]["customer"] is None


def test_order_matches_only_its_own_lines():
    erp = Records()
    assert [r["lot"] for r in Lookup(erp).find("발주서", "PO")["paths"]] == [LOT]
    erp.documents["Purchase Receipt", "PR"]["docstatus"] = 2
    assert Lookup(erp).find("발주서", "PO")["paths"] == []


def test_trace_endpoint_is_scoped(monkeypatch):
    monkeypatch.setattr(main, "get_erp", lambda: Records())
    c = TestClient(main.app)
    assert c.get("/trace/origins", params={"kind":"고객", "name": CUSTOMER}).json()["paths"][0]["delivery"] == DN
    assert c.get("/trace/origins", params={"kind":"기타", "name": LOT}).status_code == 400


def test_cycle_is_held_and_unkeyed_rows_not_connected():
    def step(ref, serial, qty, item):
        return dict(reference_doctype="Stock Entry", reference_name=ref, serial_no=serial, qty=qty, item_code=item)
    assert build_impact(ROWS+[step(None, SERIAL,-1,"RA-6"),step(None,"NEW",1,"P")],LOT,"RD-80") == build_impact(ROWS,LOT,"RD-80")
    with pytest.raises(TraceConflict):
        build_impact(ROWS+[step("rework",SERIAL,-1,"RA-6"),step("rework","JM3-2428-2",1,"JM-3")],LOT,"RD-80")


def test_unreadable_serials_count_towards_limit():
    from app.flow.origins import MAX_SERIALS

    erp = Records()
    erp.documents["Serial and Batch Bundle", "SB1"]["entries"] = [
        {"serial_no": f"missing-{i}"} for i in range(MAX_SERIALS + 3)]
    lookup = Lookup(erp)
    result = lookup.find("고객", CUSTOMER)
    assert result["limited"] and not result["paths"]
    assert len([k for k in lookup.docs if k[0] == "제품"]) == MAX_SERIALS
