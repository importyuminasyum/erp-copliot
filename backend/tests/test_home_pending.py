"""홈의 미처리 문서는 현재 직원이 작성했고 ERP에서 열 수 있어야 한다."""
from collections import Counter, defaultdict

import httpx
import pytest

from app.erp import ERPError, ERPPermissionError, ERPSessionExpired
from app.home_pending import pending

USER = {"usr": "employee@example.test"}
WORK, PURCHASE, QUALITY, DELIVERY = "Work Order", "Purchase Order", "Quality Inspection", "Delivery Note"


class ERP:
    def __init__(self):
        self.lists = defaultdict(list)
        self.docs = {}
        self.queries = []
        self.reads = []
        self.errors = {}

    def add(self, kind, number, state=0, **values):
        self.lists[kind, state].append({"name": number})
        self.docs[kind, number] = {
            "name": number, "owner": USER["usr"], "docstatus": state, "doctype": kind,
            "status": "Draft", "supplier": "내부 정보", **values,
        }

    def get_list(self, kind, *, fields, filters, limit, start=0):
        assert kind in (WORK, PURCHASE, QUALITY, DELIVERY)
        assert fields == ["name"] and limit == 5
        assert ["owner", "=", USER["usr"]] in filters
        state, = [value for key, op, value in filters if key == "docstatus" and op == "="]
        if state == 1:
            assert kind in (WORK, PURCHASE)
            statuses, = [value for key, op, value in filters if key == "status" and op == "in"]
            assert not set(statuses) & {"Completed", "Closed", "On Hold", "Stopped", "Cancelled", "To Bill"}
            if kind == PURCHASE:
                assert "To Receive" in statuses and ["per_received", "<", 100] in filters
            else:
                assert "In Process" in statuses and ["qty", ">", 0] in filters
        else:
            assert state == 0
        self.queries.append((kind, state))
        if kind in self.errors:
            raise self.errors[kind]
        return self.lists[kind, state][start:start + limit]

    def get_doc(self, kind, number):
        self.reads.append((kind, number))
        if number in self.errors:
            raise self.errors[number]
        return self.docs[kind, number]


def test_drafts_only_include_the_four_submittable_documents():
    erp = ERP()
    erp.add(WORK, "WO", planned_end_date="2000-01-02 13:14:00")
    erp.add(PURCHASE, "PO", schedule_date="2099-02-28")
    erp.add(QUALITY, "QI", status="Rejected", report_date="2000-02-01")
    erp.add(DELIVERY, "DN", posting_date="2000-02-01")
    result = pending(erp, USER)
    assert not result["limited"] and not result["more"]
    rows = result["items"]
    assert [(r["number"], r["team"]) for r in rows] == [("WO", "생산"), ("PO", "구매"), ("DN", "영업"), ("QI", "품질")]
    assert [r["due"] for r in rows] == ["2000-01-02", "2099-02-28", None, None]
    assert [r["priority"] for r in rows] == ["high", "normal", "normal", "normal"]
    assert all(r["kind"] == "pending" and r["title"] and r["from_team"] is None and
               "미제출" in r["reason"] and "제출" in r["action"] for r in rows)
    assert USER["usr"] not in str(result) and "내부 정보" not in str(result)


def test_active_orders_require_positive_remaining_quantity_or_incomplete_receipt():
    erp = ERP()
    erp.add(WORK, "WO1", 1, status="In Process", qty="1.1", produced_qty="0.8", stock_uom="kg")
    erp.add(WORK, "WO2", 1, status="Not Started", qty=10, produced_qty=0, stock_uom="Nos")
    erp.add(PURCHASE, "PO1", 1, status="To Receive and Bill", per_received=45.25, schedule_date="2025-02-30")
    erp.add(PURCHASE, "PO2", 1, status="To Receive", per_received=0)
    rows = {r["number"]: r for r in pending(erp, USER)["items"]}
    assert "0.3kg" in rows["WO1"]["reason"] and "10개" in rows["WO2"]["reason"]
    assert "45.25%" in rows["PO1"]["reason"] and "0%" in rows["PO2"]["reason"]
    assert rows["PO1"]["due"] is None


@pytest.mark.parametrize("fields", [
    {"owner": "other@example.test"}, {"owner": None}, {"docstatus": 1}, {"docstatus": 2},
    {"status": "Stopped"}, {"status": "Closed"}, {"status": "Completed"}, {"status": "Cancelled"},
    {"doctype": QUALITY}, {"name": "다른 문서"},
])
def test_detail_must_still_match_the_owner_state_and_reference(fields):
    erp = ERP()
    erp.add(WORK, "WO", **fields)
    assert pending(erp, USER)["items"] == []


@pytest.mark.parametrize("kind,fields", [
    (WORK, {"qty": 2, "produced_qty": 2}), (WORK, {"qty": 2, "produced_qty": 3}),
    (WORK, {"qty": 1}), (WORK, {"qty": "NaN", "produced_qty": 0}),
    (WORK, {"qty": 1, "produced_qty": -1}), (WORK, {"qty": 1, "produced_qty": 0, "status": "Stopped"}),
    (PURCHASE, {"per_received": 100}), (PURCHASE, {"per_received": -1}), (PURCHASE, {}),
    (PURCHASE, {"per_received": "NaN"}), (PURCHASE, {"per_received": 80, "status": "On Hold"}),
    (PURCHASE, {"per_received": 80, "status": "To Bill"}),
])
def test_no_completed_stopped_or_unverifiable_orders(kind, fields):
    erp = ERP()
    erp.add(kind, "ORDER", 1, **{"status": "In Process" if kind == WORK else "To Receive", **fields})
    assert pending(erp, USER)["items"] == []


def test_permission_denials_deleted_and_invalid_numbers_do_not_expose_references():
    erp = ERP()
    erp.errors[WORK] = ERPPermissionError()
    erp.add(QUALITY, "HIDDEN")
    erp.errors["HIDDEN"] = ERPPermissionError()
    erp.add(PURCHASE, "GONE")
    erp.errors["GONE"] = KeyError()
    erp.add(DELIVERY, "../invalid")
    erp.add(DELIVERY, "DN")
    result = pending(erp, USER)
    assert result["limited"] and not result["more"]
    assert [r["number"] for r in result["items"]] == ["DN"]
    assert "HIDDEN" not in str(result) and (DELIVERY, "../invalid") not in erp.reads


def test_read_budget_and_balanced_selection():
    erp = ERP()
    for i in range(8):
        for kind in (WORK, PURCHASE, QUALITY, DELIVERY):
            erp.add(kind, f"DRAFT-{i}")
        erp.add(WORK, f"OPEN-{i}", 1, status="In Process", qty=3, produced_qty=2)
    result = pending(erp, USER)
    assert result["more"] and not result["limited"]
    assert len(erp.queries) == 6
    assert Counter(kind for kind, _ in erp.reads) == {kind: 4 for kind in (WORK, PURCHASE, QUALITY, DELIVERY)}
    assert len(result["items"]) == 16
    assert (WORK, "DRAFT-0") in erp.reads and (WORK, "OPEN-0") in erp.reads


@pytest.mark.parametrize("error", [ERPSessionExpired(), ERPError(), httpx.ConnectError("연결 끊김")])
@pytest.mark.parametrize("where", [QUALITY, "QI"])
def test_expiry_and_transport_errors_propagate(error, where):
    erp = ERP()
    erp.add(QUALITY, "QI")
    erp.errors[where] = error
    with pytest.raises(type(error)):
        pending(erp, USER)


@pytest.mark.parametrize("uid", [None, "", " ", "Guest"])
def test_no_erp_queries_without_employee_identity(uid):
    erp = ERP()
    assert pending(erp, {"usr": uid}) == {"items": [], "limited": True, "more": False}
    assert not erp.queries
