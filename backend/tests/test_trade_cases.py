"""구매·영업의 업무 흐름은 LOT 권한이나 품번만으로 추정한 문서에 의존하지 않는다."""
import pytest

from app.erp import ERPError, ERPPermissionError
from app.flow.trade_cases import trade_steps


class TradeERP:
    def __init__(self):
        self.docs = {}
        self.hidden = set()
        self.receipts = []
        self.reads = []

    def get_list(self, doctype, *, filters, fields, limit):
        assert doctype == "Purchase Receipt"
        assert ["Purchase Receipt Item", "purchase_order", "=", "PO1"] in filters
        assert ["Purchase Receipt", "docstatus", "=", 1] in filters
        assert fields == ["name"]
        return [{"name": n} for n in self.receipts[:limit]]

    def get_doc(self, doctype, name):
        assert doctype in ("Purchase Receipt", "Sales Order", "Serial and Batch Bundle")
        self.reads.append(name)
        if name in self.hidden:
            raise ERPPermissionError(name)
        return self.docs[doctype, name]


@pytest.fixture
def purchase():
    erp = TradeERP()
    order = dict(name="PO1", supplier="한빛", docstatus=1, items=[
        dict(name="line1", item_code="A", qty=8, received_qty=5, uom="Nos", stock_uom="Nos", conversion_factor=1),
    ])
    receipt = dict(name="PR1", docstatus=1, supplier="한빛", items=[
        dict(purchase_order="PO1", purchase_order_item="line1", item_code="A", qty=5, uom="Nos", rejected_qty=0),
        dict(purchase_order="다른 발주", item_code="다른 물품", qty=100),
    ])
    erp.receipts = ["PR1", "PR1"]
    erp.docs["Purchase Receipt", "PR1"] = receipt
    return erp, order, receipt


def test_outstanding_quantity_by_order_line_with_duplicate_references(purchase):
    erp, order, receipt = purchase
    order["items"].append(dict(order["items"][0], name="line2", qty="1.2", received_qty="0.9"))
    receipt["items"].append(dict(receipt["items"][0], purchase_order_item="line2", qty="0.9"))
    steps = trade_steps(erp, "구매", order)
    assert [s["number"] for s in steps] == ["PO1", "PR1"] and erp.reads == ["PR1"]
    assert steps[0]["state"] == "attention" and steps[0]["action"]
    assert "잔량 3개" in str(steps) and "잔량 0.3개" in str(steps)
    assert "다른 물품" not in str(steps)


@pytest.mark.parametrize("qty, state, expected", [(5, "confirmed", "잔량 0개"), (4, "attention", "초과 입고 1개")])
def test_received_and_over_received(purchase, qty, state, expected):
    erp, order, _ = purchase
    order["items"][0]["qty"] = qty
    steps = trade_steps(erp, "구매", order)
    assert steps[0]["state"] == state and expected in str(steps)


@pytest.mark.parametrize("field, value", [
    ("item_code", "B"), ("purchase_order", "PO2"), ("purchase_order_item", "unknown"),
    ("uom", "kg"), ("qty", 3), ("qty", "NaN"), ("rejected_qty", 1), ("conversion_factor", 10),
])
def test_receipts_without_consistent_quantities_are_never_used_for_balance(purchase, field, value):
    erp, order, receipt = purchase
    receipt["items"][0][field] = value
    steps = trade_steps(erp, "구매", order)
    assert "잔량 확인 필요" in str(steps) and "잔량 3" not in str(steps)


@pytest.mark.parametrize("changes", [{"supplier": "타사"}, {"is_return": 1}, {"docstatus": 2}])
def test_unverified_receipt_is_not_linked(purchase, changes):
    erp, order, receipt = purchase
    receipt.update(changes)
    steps = trade_steps(erp, "구매", order)
    assert steps[-1]["state"] == "unknown" and "PR1" not in str(steps)


def test_partial_read_is_separate_from_no_receipt(purchase):
    erp, order, _ = purchase
    erp.receipts.append("숨긴입고")
    erp.hidden.add("숨긴입고")
    steps = trade_steps(erp, "구매", order)
    assert "숨긴입고" not in str(steps) and "잔량 3" not in str(steps)
    assert steps[-1]["state"] == "limited" and steps[-1]["number"] is None
    erp.receipts = []
    order["items"][0]["received_qty"] = 0
    steps = trade_steps(erp, "구매", order)
    assert "잔량 8개" in str(steps) and steps[-1]["state"] == "attention"


def test_multiple_receipts_and_page_limit(purchase):
    erp, order, receipt = purchase
    erp.receipts = ["PR1", "PR2"]
    erp.docs["Purchase Receipt", "PR2"] = dict(receipt, name="PR2", items=[dict(receipt["items"][0], qty=2)])
    order["items"][0]["received_qty"] = 7
    steps = trade_steps(erp, "구매", order)
    assert "입고 7개 · 잔량 1개" in str(steps)
    erp.receipts.extend(["PR2"] * 4 + ["PR7"])
    steps = trade_steps(erp, "구매", order)
    assert steps[-1]["state"] == "limited" and "PR7" not in str(steps)
    assert "잔량 1개" not in str(steps) and "입고 7개" not in str(steps)


@pytest.fixture
def sales():
    erp = TradeERP()
    delivery = dict(name="DN1", customer="한빛자동차", docstatus=1, items=[
        dict(name="D1", item_code="RA-6", qty=2, uom="Nos", against_sales_order="SO1", so_detail="S1",
             serial_no="RA-001\nRA-002", serial_and_batch_bundle="SB1"),
    ])
    order = dict(name="SO1", customer="한빛자동차", docstatus=1, items=[dict(name="S1", item_code="RA-6")])
    erp.docs["Sales Order", "SO1"] = order
    return erp, delivery, order


def test_sales_order_customer_serials_and_missing_reference(sales):
    erp, delivery, _ = sales
    delivery["items"].append(dict(item_code="RA-6", serial_no="RA-003"))
    steps = trade_steps(erp, "영업", delivery)
    assert [s["number"] for s in steps] == ["DN1", None, "SO1"] and erp.reads == ["SO1"]
    assert steps[1]["state"] == "attention" and steps[1]["action"]
    assert all(text in str(steps[0]) for text in ("한빛자동차", "RA-6", "RA-001", "RA-002", "RA-003"))


def test_unavailable_link_does_not_leak_number(sales):
    erp, delivery, _ = sales
    delivery["items"][0].pop("serial_no")
    erp.hidden.update(["SO1", "SB1"])
    steps = trade_steps(erp, "영업", delivery)
    assert [s["state"] for s in steps[1:]] == ["limited", "limited"]
    assert "SO1" not in str(steps) and "SB1" not in str(steps)


def test_serial_count_must_match_recorded_stock_qty(sales):
    erp, delivery, _ = sales
    delivery["items"][0]["stock_qty"] = 3
    root = trade_steps(erp, "영업", delivery)[0]
    assert root["state"] == "attention" and "시리얼 개수" in root["action"]


def test_missing_sales_document_and_scope_limit(sales):
    erp, delivery, _ = sales
    delivery["items"] = [dict(delivery["items"][0], against_sales_order=f"SO{i}") for i in range(1, 8)]
    steps = trade_steps(erp, "영업", delivery)
    assert steps[1]["state"] == "confirmed" and steps[2]["state"] == "unknown"
    assert len(erp.reads) == 6 and steps[-1]["state"] == "limited"
    assert "SO7" not in str(steps)


@pytest.mark.parametrize("changes", [{"customer": "타사"}, {"docstatus": 2}, {"items": [{"item_code": "RA-6"}]},
                                     {"items": [{"name": "S1", "item_code": "RA-8"}]}])
def test_unverified_sales_order_is_not_linked(sales, changes):
    erp, delivery, order = sales
    order.update(changes)
    steps = trade_steps(erp, "영업", delivery)
    assert steps[-1]["state"] == "unknown" and "SO1" not in str(steps)


def test_serial_bundle_must_match_delivery(sales):
    erp, delivery, _ = sales
    delivery["items"][0].pop("serial_no")
    bundle = dict(name="SB1", item_code="RA-6", docstatus=1, voucher_no="DN1", voucher_detail_no="D1",
                  entries=[dict(serial_no="RA-001"), dict(serial_no="RA-002")])
    erp.docs["Serial and Batch Bundle", "SB1"] = bundle
    assert "RA-001, RA-002" in str(trade_steps(erp, "영업", delivery))
    bundle["voucher_no"] = "DN2"
    steps = trade_steps(erp, "영업", delivery)
    assert "RA-001" not in str(steps) and steps[0]["state"] == "attention"


def test_no_lookups_for_draft_or_return(sales):
    erp, delivery, _ = sales
    for change in ({"docstatus": 0}, {"is_return": 1}):
        steps = trade_steps(erp, "영업", {**delivery, **change})
        assert steps[0]["state"] == "attention" and not erp.reads


def test_connection_failure_is_not_an_absent_document(sales, monkeypatch):
    erp, delivery, _ = sales

    def unavailable(*args):
        raise ERPError("일시적 조회 오류")

    monkeypatch.setattr(erp, "get_doc", unavailable)
    with pytest.raises(ERPError):
        trade_steps(erp, "영업", delivery)
