"""품질 이력 정리 테스트 (가짜 ERP 응답)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.quality import inspections  # noqa: E402


class FakeERP:
    def get_list(self, doctype, filters=None, fields=None, limit=500, parent=None, *, start=0):
        return {
            "Quality Inspection": [
                {"name": "QI-1", "report_date": "2026-12-11", "item_code": "RD-80", "batch_no": "R-2411-07",
                 "status": "Accepted", "reference_name": "PR-1", "remarks": "공급사 출하 성적서 QC-2411-009: ..."},
                {"name": "QI-2", "report_date": "2026-09-16", "item_code": "RD-80", "batch_no": "R-2609-02",
                 "status": "Rejected", "reference_name": "PR-2", "remarks": "입고 검사 R-2609-02: ..."},
                {"name": "QI-3", "report_date": "2026-08-25", "item_code": "EN-17", "batch_no": None,
                 "status": "Rejected", "reference_name": "PR-3", "remarks": "입고 검사 E-2608-01: 신호 오차 ..."},
            ],
            "Quality Inspection Reading": [
                {"name": "READ-1", "idx": 1, "parent": "QI-1", "specification": "백래시 (arcmin)", "reading_1": "0.8", "max_value": 1.0},
                {"name": "READ-2", "idx": 1, "parent": "QI-2", "specification": "백래시 (arcmin)", "reading_1": "1.08", "max_value": 1.0},
                {"name": "READ-3", "idx": 1, "parent": "QI-3", "specification": "신호 오차 (%)", "reading_1": "0.62", "max_value": 0.5},
            ],
            "Purchase Receipt": [
                {"name": "PR-1", "supplier": "한빛정밀(가상)", "docstatus": 1, "posting_date": "2026-11-14"},
                {"name": "PR-2", "supplier": "한빛정밀(가상)", "docstatus": 0, "posting_date": "2026-09-16"},
                {"name": "PR-3", "supplier": "서진모션(가상)", "docstatus": 0, "posting_date": "2026-08-25"},
            ],
            "Batch": [{"name": "R-2411-07"}, {"name": "R-2609-02"}],
        }[doctype][start:start + limit]


def test_inspections():
    rows = {r["inspection"]: r for r in inspections(FakeERP())}
    a = rows["QI-1"]
    assert a["date"] == "2026-11-14"  # 검사 문서 날짜가 아니라 입고일
    assert a["result"] == "합격" and a["received"] and a["blocked_after_receipt"]  # 합격 후 나중에 사용 중지
    b = rows["QI-2"]
    assert b["result"] == "불합격" and not b["received"] and not b["blocked_after_receipt"]
    c = rows["QI-3"]
    assert c["lot"] == "E-2608-01" and c["value"] == 0.62 and c["supplier"] == "서진모션(가상)"
    assert [r["inspection"] for r in inspections(FakeERP())] == ["QI-3", "QI-2", "QI-1"]  # 날짜순
