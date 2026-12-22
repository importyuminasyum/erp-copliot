"""LOT 없이 시작하는 설계·생산 조회에서 실물 문서와 증빙을 구분한다."""
import json

import pytest

from app.erp import ERPPermissionError
from app.flow.workcases import CaseRef, workflow


class ERP:
    def __init__(self):
        self.denied = set()
        self.rows = {
            "Item": [dict(name="X")],
            "BOM": [dict(name="BOM-X", item="X", is_active=1, is_default=1, docstatus=1)],
            "File": [dict(name="F1", attached_to_doctype="Item", attached_to_name="X", file_name="DWG-X.pdf"),
                     dict(name="F2", attached_to_doctype="Item", attached_to_name="X", file_name="ECR-42.pdf"),
                     dict(name="F3", attached_to_doctype="BOM", attached_to_name="BOM-X", file_name="ECN-99.pdf"),
                     dict(name="F4", attached_to_doctype="Item", attached_to_name="Y", file_name="ECN-OTHER.pdf")],
            "Work Order": [dict(name="WO", docstatus=1, production_item="X", bom_no="BOM-X", qty=2,
                                produced_qty=2, stock_uom="Nos", applied="ECN-01", actual="2024-01-04 10:00:00")],
            "Stock Entry": [dict(name=f"STE-{i}", docstatus=1, purpose="Manufacture", work_order="WO",
                                 items=[dict(is_finished_item=1, item_code="X", stock_uom="Nos", transfer_qty=1)],
                                 fg_completed_qty=1) for i in (1, 2)],
            "Dispatch": [dict(item="X", ecn=f"ECN-0{i}", approval="OK", approved_at="2024-01-01 09:00:00",
                              mail_status="Sent", sent_at=f"2024-01-0{i+1} 11:00:00") for i in (1, 2, 3)]
        }

    def get_doc(self, doctype, name):
        if name in self.denied:
            raise ERPPermissionError()
        return next(r for r in self.rows[doctype] if r["name"] == name)

    def get_list(self, doctype, fields, filters, limit):
        if doctype in self.denied:
            raise ERPPermissionError()
        rows = self.rows[doctype]
        for field, op, value in filters:
            rows = [r for r in rows if r[field] in value] if op == "in" else [r for r in rows if r[field] == value]
        return [{key: r[key] for key in fields} for r in rows[:limit]]

    def steps(self, team="생산"):
        return workflow(self, CaseRef(team=team, number="X" if team == "설계" else "WO"))["steps"]


@pytest.fixture
def erp(monkeypatch):
    config = {key: key for key in ("item", "ecn", "approval", "approved_at", "mail_status", "sent_at")}
    config.update(doctype="Dispatch", timezone="Asia/Seoul", approved_value="OK", sent_value="Sent",
                  actual_started_at="actual", actual_applied_ecn="applied")
    monkeypatch.setenv("COPILOT_ECN_SOURCE", json.dumps(config))
    return ERP()


def test_design_attachments_are_not_dispatch_evidence(erp, monkeypatch):
    steps = erp.steps("설계")
    assert [s["number"] for s in steps] == ["X", "DWG-X.pdf", "ECR-42", "ECN-99", "ECN-03"]
    erp.rows["Dispatch"][-1]["mail_status"] = "Queued"
    assert erp.steps("설계")[-1]["number"] == "ECN-02"
    monkeypatch.delenv("COPILOT_ECN_SOURCE")
    assert erp.steps("설계")[-1]["state"] == "unknown"
    assert erp.steps()[-1]["state"] == "unknown"


def test_denied_sources_do_not_reveal_numbers(erp):
    erp.denied.update(["F3", "Dispatch", "BOM-X", "STE-1"])
    steps = erp.steps()
    assert all(s["state"] == "limited" for s in steps[1:])
    assert all(n not in str(steps) for n in ("STE-1", "BOM-X", "ECN-01"))
    design = erp.steps("설계")
    assert "ECN-99" not in str(design)
    assert design[1]["number"] == "DWG-X.pdf" and design[3]["state"] == "limited"


@pytest.mark.parametrize("applied,state", [("ECN-01", "attention"), ("ECN-02", "confirmed"),
                                          ("ECN-03", "unknown"), (None, "unknown")])
def test_production_uses_actual_start_not_current_date(erp, applied, state):
    erp.rows["Work Order"][0]["applied"] = applied
    proof = erp.steps()[-1]
    assert proof["number"] == "ECN-02" and proof["state"] == state


def test_only_submitted_manufacturing_entries_count(erp):
    first = erp.rows["Stock Entry"][0]
    for fields in (dict(docstatus=2), dict(purpose="Material Transfer for Manufacture"), dict(work_order="OTHER")):
        erp.rows["Stock Entry"].append(dict(first, name="EXCLUDED", **fields))
    steps = erp.steps()
    assert steps[1]["number"] == "BOM-X" and steps[2]["state"] == "confirmed"
    assert "EXCLUDED" not in str(steps)
    erp.rows["Work Order"][0]["qty"] = 3
    assert erp.steps()[2]["state"] == "attention"
    assert "목표 대비 1개 부족" in erp.steps()[2]["facts"]
    first["items"][0]["item_code"] = "OTHER"
    assert erp.steps()[2]["state"] == "unknown"


@pytest.mark.parametrize("change", [dict(stock_uom="kg"), dict(transfer_qty=2), dict(transfer_qty=None)])
def test_output_quantity_requires_stock_unit_and_complete_evidence(erp, change):
    erp.rows["Stock Entry"][0]["items"][0].update(change)
    assert erp.steps()[2]["state"] == "unknown"


def test_unsubmitted_order_and_partial_lists_are_not_proof(erp):
    erp.rows["Stock Entry"] *= 4
    assert erp.steps()[2]["state"] == "limited"
    erp.rows["Work Order"][0]["docstatus"] = 2
    assert [s["state"] for s in erp.steps()[2:]] == ["unknown", "unknown"]
