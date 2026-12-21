"""거래별 연결, 시리얼 분기, 조회 제한을 모의 ERP 전표로 확인한다."""
import json

import pytest

from app import settings
from app.erp import ERPError
from app.flow import erpnext
from app.flow.builder import build_flow
from app.trace import TraceConflict, build_impact, summarize


class Documents:
    url = "http://test"

    def __init__(self, rows=None):
        self.rows = rows or []
        self.tables = {}
        self.denied = set()

    def trace_forward(self, item, lot):
        return self.rows

    def get_doc(self, doctype, name):
        assert doctype == "Batch"
        return dict(item="RD-80", name="L")

    def get_list(self, doctype, **kw):
        if doctype in self.denied:
            raise ERPError("조회 제한")
        if doctype == "File" and kw["filters"][0][2] != "Quality Inspection":
            return []
        return self.tables.get(doctype, [])

    def flow(self):
        return build_flow(erpnext.collect(self, "L"))


def receipt(name, parent, qty, po=None, ref=None, unit="개"):
    return dict(name=name, parent=parent, qty=qty, uom=unit, batch_no="L", item_code="RD-80",
                purchase_order=po, purchase_order_item=ref)


def orders():
    erp = Documents()
    erp.tables = {
        "Purchase Receipt": [dict(name="PR", docstatus=1)],
        "Purchase Receipt Item": [receipt("R1", "PR", 5, "PO", "P1")],
        "Purchase Order": [dict(name="PO", docstatus=1)],
        "Purchase Order Item": [
            dict(name="P1", parent="PO", item_code="RD-80", qty=10, uom="개",
                 material_request="MR", material_request_item="M1"),
            dict(name="P2", parent="PO", item_code="다른 품목", qty=20, uom="개", material_request="MR-B")],
        "Material Request": [dict(name="MR", docstatus=1), dict(name="MR-B", docstatus=1)],
        "Material Request Item": [
            dict(name="M1", parent="MR", item_code="RD-80", qty=11, uom="개"),
            dict(name="M2", parent="MR", item_code="RD-80", qty=25, uom="개")],
    }
    return erp


def test_only_matching_order_and_request_rows_contribute():
    erp = orders()
    flow = erp.flow()
    docs = {d["number"]: d for d in flow["docs"]}
    assert docs["PO"]["value"] == "RD-80 10개 발주"
    assert docs["MR"]["value"] == "RD-80 11개 요청"
    assert "MR-B" not in str(flow)
    assert docs["PR"]["rows"][0]["order_row_id"] == "P1"
    assert docs["PO"]["rows"][0]["request_row_id"] == "M1"
    erp.tables["Purchase Order Item"][1]["item_code"] = "RD-80"
    assert "MR-B" not in str(erp.flow())


def test_return_draft_and_cancelled_rows_do_not_increase_receipts():
    erp = orders()
    for name, status, returned in [("취소", 2, 0), ("초안", 0, 0), ("반품", 1, 1)]:
        erp.tables["Purchase Receipt"].append(dict(name=name, docstatus=status, is_return=returned))
        erp.tables["Purchase Receipt Item"].append(receipt(name, name, 7))
    flow = erp.flow()
    assert flow["received_qty"] == 5
    assert {r["status"] for r in flow["excluded_receipts"]} == {"취소", "초안", "반품"}
    assert not any(m["kind"] == "purchase_order" for m in flow["missing"])


def test_split_and_combined_receipts_retain_all_references_and_units():
    erp = orders()
    erp.tables["Purchase Receipt"].append(dict(name="PR2", docstatus=1))
    erp.tables["Purchase Order"].append(dict(name="PO2", docstatus=1))
    erp.tables["Purchase Order Item"].append(dict(parent="PO2", name="P3", item_code="RD-80", qty=3, uom="개"))
    erp.tables["Purchase Receipt Item"] += [receipt("R2", "PR2", 5, "PO", "P1"), receipt("R3", "PR2", 3, "PO2", "P3")]
    flow = erp.flow()
    assert flow["received_qty"] == 13
    assert {(e["source"], e["target"]) for e in flow["links"] if e["source"].startswith("purchase_order:")} == {
        ("purchase_order:PO", "receipt:PR"), ("purchase_order:PO", "receipt:PR2"),
        ("purchase_order:PO2", "receipt:PR2")}
    assert next(d for d in flow["docs"] if d["number"] == "PO")["value"] == "RD-80 10개 발주"
    erp.tables["Purchase Receipt Item"][-1]["uom"] = "상자"
    flow = erp.flow()
    assert flow["received_qty"] is None
    assert "8개" not in next(d for d in flow["docs"] if d["number"] == "PR2")["value"]


def test_each_receipt_has_its_own_gaps_and_unclassified_attachments():
    erp = orders()
    erp.tables["Purchase Receipt"].append(dict(name="PR2", docstatus=1))
    erp.tables["Purchase Receipt Item"].append(receipt("R2", "PR2", 1))
    erp.tables["Quality Inspection"] = [dict(name="Q1", reference_type="Purchase Receipt", reference_name="PR"),
                                        dict(name="Q2", reference_type="Purchase Receipt", reference_name="PR2")]
    erp.tables["File"] = [dict(file_name="QC-2411-009_합격.pdf", attached_to_name="Q1"),
                          dict(file_name="작업사진.png", attached_to_name="Q2")]
    flow = erp.flow()
    gaps = {m["kind"]: m for m in flow["missing"]}
    assert gaps["purchase_order"]["documents"] == ["PR2"]
    assert gaps["supplier_cert"]["documents"] == ["Q2"]
    assert not {"production", "work_order", "delivery", "sales_order"} & gaps.keys()
    assert not any(d["kind"] == "supplier_cert" and d["number"] == "작업사진.png" for d in flow["docs"])
    assert any(d["kind"] == "inspection_attachment" and d["number"] == "작업사진.png" for d in flow["docs"])


def step(ref, serial, qty, item=None):
    return dict(reference_name=ref, reference_doctype="Stock Entry", qty=qty,
                serial_no=serial, batch_no=None if serial else "L", item_code=item or serial or "RD-80")


def ship(ref, serial, customer):
    return dict(reference_name=ref, reference_doctype="Delivery Note", qty=-1, serial_no=serial,
                customer=customer, item_code=serial)


def branches():
    return [step("SE-1", None, -1), step("SE-1", "A", 1),
            step("SE-2", None, -1), step("SE-2", "B", 1),
            step("SE-3", "B", -1), step("SE-3", "C", 1),
            ship("DN-1", "A", "고객1"), ship("DN-2", "C", "고객2")]


@pytest.mark.parametrize("packed", [False, True])
def test_each_shipment_uses_its_serial_path(packed):
    rows = branches()
    if packed:
        rows[-1] = ship("DN-1", "C", "고객1")
    impact = build_impact(rows + rows, "L", "RD-80")
    flow = build_flow(dict(lot=dict(id="L"), impact=impact))
    assert [r["serial"] for r in flow["outputs"]] == ["A", "C"]
    assert [r["serial"] for r in summarize(impact)["robots"]] == ["A", "C"]
    assert impact["summary"]["customers"] == (1 if packed else 2)
    assert {(e["source"], e["target"]) for e in flow["links"] if e["via"] == "serial"} == {
        ("production:SE-2", "production:SE-3"), ("production:SE-1", "delivery:DN-1"),
        ("production:SE-3", "delivery:DN-1" if packed else "delivery:DN-2")}


def test_rework_is_not_silently_attributed_to_first_entry():
    with pytest.raises(TraceConflict):
        build_impact(branches() + [step("SE-4", "A", -1), step("SE-4", "A", 1)], "L", "RD-80")


@pytest.mark.parametrize("denied", [True, False])
def test_restricted_shipping_does_not_become_no_shipment(monkeypatch, denied):
    monkeypatch.setattr(settings, "PRODUCTION", True)
    erp = Documents(branches() + [step("SE-4", None, -1), step("SE-4", "D", 1)])
    if denied:
        erp.denied.add("Delivery Note")
    else:
        erp.tables["Delivery Note"] = [dict(name="DN-2", customer="고객2")]
    flow = erp.flow()
    outputs = {r["serial"]: r for r in flow["outputs"]}
    assert outputs["A"]["shipping_status"] == "restricted"
    assert outputs["C"]["shipping_status"] == ("restricted" if denied else "shipped")
    assert outputs["D"]["shipping_status"] == "none"
    assert "고객1" not in json.dumps(flow, ensure_ascii=False) and "DN-1" not in str(flow)
    assert "delivery" in {u["kind"] for u in flow["unavailable"]}
    assert "delivery" not in {m["kind"] for m in flow["missing"]}


def test_receipt_known_blank_and_inaccessible_order_are_distinct():
    erp = orders()
    erp.denied.add("Purchase Order")
    erp.tables["Purchase Receipt"].append(dict(name="PR2", docstatus=1))
    erp.tables["Purchase Receipt Item"].append(receipt("R2", "PR2", 1))
    flow = erp.flow()
    assert [g["documents"] for g in flow["missing"] if g["kind"] == "purchase_order"] == [["PR2"]]
    assert any(m["kind"] == "purchase_order" for m in flow["unavailable"])
    assert not any(d["kind"] in ("purchase_order", "material_request") for d in flow["docs"])
    assert not next(d for d in flow["docs"] if d["number"] == "PR")["rows"][0]["order_number"]


def test_uncertain_row_or_incomplete_listing_does_not_invent_evidence():
    erp = orders()
    erp.tables["Purchase Receipt Item"][0]["purchase_order_item"] = None
    erp.tables["Purchase Order Item"][1]["item_code"] = "RD-80"
    flow = erp.flow()
    assert "MR-B" not in str(flow)
    assert any(m["kind"] == "purchase_order" for m in flow["unavailable"])
    erp.tables["Purchase Receipt Item"] = [receipt(f"R{i}", "PR", 1) for i in range(501)]
    flow = erp.flow()
    assert flow["received_qty"] is None
    assert any(m["kind"] == "receipt" for m in flow["unavailable"])
    assert "receipt" not in {m["kind"] for m in flow["missing"]}


def test_packed_delivery_keeps_only_relevant_sales_orders():
    rows = branches()
    rows[-1] = ship("DN-1", "C", "고객1")
    erp = Documents(rows)
    erp.tables["Delivery Note"] = [dict(name="DN-1", customer="고객1")]
    erp.tables["Delivery Note Item"] = [
        dict(parent="DN-1", serial_no=serial, against_sales_order="SO-" + serial, item_code=item)
        for serial, item in [("A", "A"), ("C", "C"), ("X", "A")]]
    erp.tables["Sales Order"] = [dict(name="SO-" + serial) for serial in ("A", "C", "X")]
    flow = erp.flow()
    assert {d["number"] for d in flow["docs"] if d["kind"] == "sales_order"} == {"SO-A", "SO-C"}
    assert [d["number"] for d in flow["docs"] if d["kind"] == "delivery"] == ["DN-1"]
    assert "SO-X" not in str(flow)


def test_same_item_multiple_customers_do_not_share_production_links():
    rows = [step("SE-1", None, -1), step("SE-1", "A", 1, "P"), step("SE-2", None, -1),
            step("SE-2", "B", 1, "P"), dict(ship("DN-1", "A", "고객1"), item_code="P"),
            dict(ship("DN-2", "B", "고객2"), item_code="P")]
    flow = build_flow(dict(lot=dict(id="L"), impact=build_impact(rows, "L", "RD-80")))
    assert {(e["source"], e["target"]) for e in flow["links"] if e["via"] == "serial"} == {
        ("production:SE-1", "delivery:DN-1"), ("production:SE-2", "delivery:DN-2")}
