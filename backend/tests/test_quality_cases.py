"""품질 업무에서 현재 계정으로 확인되는 검사·입고·LOT만 연결한다."""
import json

import pytest

from app.erp import ERPError, ERPPermissionError
from app.flow.quality_cases import quality_steps


class ERP:
    def __init__(self):
        self.calls = []
        self.line = {"name": "LINE-A", "item_code": "RD-80", "quality_inspection": "QA-1",
                     "qty": 60.0, "uom": "Nos", "batch_no": "LOT-7"}
        self.receipt = {"name": "PR-2", "docstatus": 1, "is_return": 0, "posting_date": "2026-11-14",
                        "items": [dict(self.line, name="LINE-B", quality_inspection="QA-2",
                                       qty=100, batch_no="OTHER-LOT"), self.line]}
        self.batch = {"name": "LOT-7", "item": "RD-80", "batch_qty": 54.0, "stock_uom": "Nos", "disabled": 0}
        self.docs = {("Purchase Receipt", "PR-2"): self.receipt, ("Batch", "LOT-7"): self.batch}

    def get_doc(self, doctype, name):
        self.calls.append((doctype, name))
        value = self.docs[doctype, name]
        if isinstance(value, Exception):
            raise value
        return value


@pytest.fixture
def case():
    root = {"name": "QA-1", "docstatus": 1, "status": "Accepted", "item_code": "RD-80",
            "inspection_type": "Incoming", "report_date": "2026-12-11", "batch_no": "LOT-7",
            "reference_type": "Purchase Receipt", "reference_name": "PR-2", "child_row_reference": "LINE-A",
            "readings": [{"specification": "백래시 (arcmin)", "reading_1": "0.8", "reading_2": 0,
                          "numeric": 1, "min_value": 0, "max_value": 1.0, "status": "Accepted"}]}
    return ERP(), root


def test_exact_row_and_stock_are_separate(case):
    erp, root = case
    inspection, receipt, batch = quality_steps(erp, "품질", root)
    assert [s["number"] for s in (inspection, receipt, batch)] == ["QA-1", "PR-2", "LOT-7"]
    assert all(s["state"] == "confirmed" and s["action"] for s in (inspection, receipt, batch))
    assert "백래시 (arcmin) · 측정 0.8, 0 · 하한 0 · 상한 1.0 · 합격" in inspection["facts"]
    assert "검사일 2026-12-11" in inspection["facts"] and "전표일 2026-11-14" in receipt["facts"]
    assert "입고 수량 60개" in receipt["facts"] and "현재 재고 54개" in batch["facts"]
    assert "OTHER-LOT" not in str(receipt)


@pytest.mark.parametrize("status", ["Accepted", "Rejected"])
@pytest.mark.parametrize("submission, label, state", [
    (0, "임시저장", "attention"), (2, "취소", "attention"), (None, "제출 상태 미확인", "unknown"),
])
def test_unsubmitted_verdict_is_not_final_but_measurements_remain(case, status, submission, label, state):
    erp, root = case
    root.update(status=status, docstatus=submission)
    root["readings"][0]["status"] = status
    inspection = quality_steps(erp, "품질", root)[0]
    assert inspection["state"] == state
    assert label in inspection["facts"][0] and "합격" not in str(inspection)
    assert "검사일 2026-12-11" in inspection["facts"] and "품번 RD-80" in inspection["facts"]
    assert "백래시 (arcmin) · 측정 0.8, 0 · 하한 0 · 상한 1.0" in str(inspection["facts"])
    assert "LOT 격리" not in inspection["action"]


@pytest.mark.parametrize("rows", [[], [{"specification": "외관", "status": "Accepted", "reading_value": "  "}],
                                  [{"specification": "간격", "status": "Accepted", "reading_1": "  "}]])
def test_default_accepted_draft_without_evidence_is_unconfirmed(case, rows):
    erp, root = case
    root.update(docstatus=0, readings=rows)
    inspection = quality_steps(erp, "품질", root)[0]
    assert "임시저장 · 판정 미확정" in inspection["facts"][0]
    assert "측정 근거 미확인" in str(inspection["facts"]) and "합격" not in str(inspection)
    assert "측정" in inspection["action"]


@pytest.mark.parametrize("error,state", [(ERPPermissionError, "limited"), (KeyError, "unknown")])
def test_inaccessible_references_are_not_disclosed(case, error, state):
    erp, root = case
    erp.docs = {key: error("비공개 정보") for key in erp.docs}
    steps = quality_steps(erp, "품질", root)
    assert all(n["state"] == state and n["number"] is None for n in steps[1:])
    text = json.dumps(steps, ensure_ascii=False)
    assert all(hidden not in text for hidden in ["PR-2", "LOT-7", "비공개 정보", "현재 재고"])


def test_read_only_the_direct_lot_even_if_receipt_is_restricted(case):
    erp, root = case
    erp.docs["Purchase Receipt", "PR-2"] = ERPPermissionError()
    erp.batch["disabled"] = 1
    inspection, receipt, lot = quality_steps(erp, "품질", root)
    assert inspection["state"] == "confirmed" and receipt["state"] == "limited"
    assert lot["state"] == "attention" and "사용 중지" in lot["facts"]
    assert lot["via"] == "검사의 LOT 참조" and lot["number"] == "LOT-7"


@pytest.mark.parametrize("flags", [{"docstatus": 0}, {"docstatus": 2}, {"is_return": 1}])
def test_rejected_inspection_does_not_turn_draft_cancelled_or_return_into_receipt(case, flags):
    erp, root = case
    root.update(status="Rejected", batch_no=None, remarks="입고 검사 LOT-7")
    root["readings"][0].update(status="Rejected", reading_1="1.4")
    erp.receipt.update(flags)
    inspection, receipt, lot = quality_steps(erp, "품질", root)
    assert inspection["state"] == receipt["state"] == "attention"
    assert "불합격" in str(inspection["facts"]) and "1.4" in str(inspection["facts"])
    assert "입고 수량" not in str(receipt) and lot["state"] == "unknown"
    assert erp.calls == [("Purchase Receipt", "PR-2")]


def test_receipt_row_needs_explicit_reference_and_separate_lot_permission(case):
    erp, root = case
    root.update(child_row_reference=None, batch_no=None)
    assert quality_steps(erp, "품질", root)[2]["number"] == "LOT-7"
    erp.docs["Batch", "LOT-7"] = ERPPermissionError()
    steps = quality_steps(erp, "품질", root)
    assert steps[2]["state"] == "limited" and "LOT-7" not in str(steps)
    erp.line.pop("quality_inspection")
    erp.calls.clear()
    steps = quality_steps(erp, "품질", root)
    assert steps[1]["state"] == steps[2]["state"] == "unknown"
    assert erp.calls == [("Purchase Receipt", "PR-2")]


@pytest.mark.parametrize("change", [{"item_code": "X"}, {"quality_inspection": "QA-2"},
                                    {"name": "LINE-Z"}, {"batch_no": "OTHER-LOT"}])
def test_mismatched_receipt_line_cannot_supply_quantity(case, change):
    erp, root = case
    erp.line.update(change)
    _, receipt, lot = quality_steps(erp, "품질", root)
    assert "입고 수량" not in str(receipt) and receipt["state"] == "unknown"
    assert lot["number"] == "LOT-7" and ("Batch", "OTHER-LOT") not in erp.calls


def test_partial_reading_and_wrong_batch_are_unconfirmed(case):
    erp, root = case
    root["readings"] = [{"parent": "OTHER", "specification": "다른 검사"}, {"reading_1": "0.7"}]
    erp.batch["item"] = "OTHER"
    inspection, _, lot = quality_steps(erp, "품질", root)
    assert inspection["state"] == lot["state"] == "unknown"
    assert "다른 검사" not in str(inspection) and "현재 재고" not in str(lot)


def test_connection_failure_is_not_absent_reference(case):
    erp, root = case
    erp.docs["Purchase Receipt", "PR-2"] = ERPError()
    with pytest.raises(ERPError):
        quality_steps(erp, "품질", root)
