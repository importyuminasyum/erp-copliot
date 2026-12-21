"""실제 생산 근거와 생산 시점까지의 승인·배포 이력을 모의 ERP에서 대조한다."""
import json

import pytest

from app.erp import ERPError
from app.flow.engineering import build_register
from app.flow.erpnext import collect
from app.flow.builder import build_flow
from app.flow.release_log import read_log
from test_engineering import CONFIG, Records, LOT


SOURCE = dict(CONFIG, actual_started_at="actual_start_date", actual_applied_ecn="recorded_ecn",
              timezone="Asia/Seoul")


class ProductionERP(Records):
    def __init__(self, **changes):
        super().__init__()
        self.changes = changes
        self.sent = "2025-01-03T02:00:00Z"

    def get_list(self, doctype, **kwargs):
        rows = super().get_list(doctype, **kwargs)
        if doctype == "Drawing Dispatch":
            return [dict(rows[0], notice="ECN-004", sent_at="2025-01-02 11:00:00"),
                    dict(rows[0], sent_at=self.sent), rows[1]]
        if doctype == "Work Order" and "recorded_ecn" in kwargs["fields"]:
            return [dict(dict(row, docstatus=1, actual_start_date="2025-01-03 11:00:00",
                              recorded_ecn="ECN-004"), **self.changes) for row in rows]
        return rows


def register(monkeypatch, erp, source=SOURCE):
    monkeypatch.setenv("COPILOT_ECN_SOURCE", json.dumps(source))
    flow = build_flow(collect(erp, LOT))
    return next(r for r in flow["engineering"] if r["item"] == "JM-3")


@pytest.mark.parametrize("start,actual,expected,status", [
    ("2025-01-03 10:59:59", "ECN-004", "ECN-004", "적용"),
    ("2025-01-03 11:00:00", "ECN-004", "ECN-005", "미적용"),
    ("2025-01-03T02:00:00Z", "ECN-005", "ECN-005", "적용"),
    ("2025-01-03 11:00:00", "ECN-006", "ECN-005", "확인 필요"),
    ("2025-01-03 11:00:00", None, "ECN-005", "확인 필요"),
    ("2025-01-01 09:00:00", "ECN-004", None, "확인 필요"),
    ("2099-01-03 10:00:00", "ECN-005", None, "확인 필요"),
    (None, "ECN-005", None, "확인 필요"),
])
def test_actual_start_and_actual_ecn_are_independent_of_plan(monkeypatch, start, actual, expected, status):
    row = register(monkeypatch, ProductionERP(actual_start_date=start, recorded_ecn=actual))
    assert row["orders"] == [{"number": "MFG-WO-1", "ecn": "ECN-004"}]
    assert row["latest"]["number"] == "ECN-005"
    assert row["proof_state"] == "ready"
    [proof] = row["proofs"]
    assert proof["order"] == "MFG-WO-1" and proof["applied"] == actual
    assert proof["started_at"] == start and proof["expected"] == expected and proof["status"] == status
    if expected == "ECN-005":
        assert proof["approved_at"] == "2025-01-02 10:00:00" and proof["sent_at"] == "2025-01-03T02:00:00Z"
    assert {p["serial"] for p in proof["products"]} == {"RA6-26-0278", "RA6-26-0279"}
    assert [p["customer"] for p in proof["products"]] == ["세종오토부품(가상)", None]


@pytest.mark.parametrize("changes", [
    {"actual_applied_ecn": CONFIG["work_order_ecn"]},
    {"actual_started_at": "planned_start_date"},
    {"actual_started_at": "bad field"},
    {"actual_applied_ecn": None},
])
def test_invalid_maps_never_use_work_order_intent(monkeypatch, changes):
    row = register(monkeypatch, ProductionERP(), dict(SOURCE, **changes))
    assert row["proof_state"] == "limited" and not row["proofs"]
    assert row["latest"]["number"] == "ECN-005"


def test_unconfigured_and_denied_production_records(monkeypatch):
    class Restricted(ProductionERP):
        def get_list(self, doctype, **kwargs):
            if "recorded_ecn" in kwargs["fields"]:
                raise ERPError("실적 조회 권한 없음")
            return super().get_list(doctype, **kwargs)

    row = register(monkeypatch, Restricted(), CONFIG)
    assert row["proof_state"] == "unconfigured" and not row["proofs"]
    for erp in (Restricted(), ProductionERP(production_item="기타"), ProductionERP(docstatus=2)):
        row = register(monkeypatch, erp)
        assert row["proof_state"] == "limited" and not row["proofs"]


def test_incomplete_or_ambiguous_evidence(monkeypatch):
    erp = ProductionERP()
    erp.sent = "2025-01-02T02:00:00Z"  # 다른 ECN과 같은 발송 시각
    assert register(monkeypatch, erp)["proofs"][0]["status"] == "확인 필요"
    erp.sent = None
    assert register(monkeypatch, erp)["proofs"][0]["status"] == "확인 필요"
    for zone, start in [(None, "2025-01-03 11:00:00"), ("America/New_York", "2025-11-02 01:30:00")]:
        row = register(monkeypatch, ProductionERP(actual_start_date=start), dict(SOURCE, timezone=zone))
        assert row["proofs"][0]["status"] == "확인 필요"


def test_products_and_customers_follow_the_order_branch_only(monkeypatch):
    monkeypatch.setenv("COPILOT_ECN_SOURCE", json.dumps(SOURCE))
    orders = {n: {"production_item": "JM-3"} for n in ("MFG-WO-1", "MFG-WO-2")}
    log = read_log(ProductionERP(production_item="JM-3"), ["JM-3", "RA-6"], orders)
    units = [
        dict(id="A", label="A", item_code="JM-3", made_by="SE1", shipped={"customer":"고객1", "delivery_note":"DN1"}),
        dict(id="B", label="B", item_code="JM-3", made_by="SE2"),
        dict(id="C", label="C", item_code="RA-6", shipping_status="restricted"),
    ]
    facts = {"lot": {}, "release_log": log, "impact": {"edges": [{"source":"B", "target":"C"}]},
             "productions": {f"SE{i}": {"order": {"item_code":"JM-3", "number":f"MFG-WO-{i}"}} for i in (1, 2)}}
    first, second = build_register(facts, [], units)[0]["proofs"]
    assert [p["serial"] for p in first["products"]] == ["A"]
    assert first["products"][0]["customer"] == "고객1"
    assert second["products"] == [{"item":"RA-6", "serial":"C", "customer":None,
                                  "shipping_status":"restricted", "delivery":None}]
