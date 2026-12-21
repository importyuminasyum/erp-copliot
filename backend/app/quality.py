"""품질 이력: ERPNext 입고 검사(Quality Inspection)를 공급사·품목·LOT 단위로 정리한다."""
import re

from .erp import ERPClient

RESULT = {"Accepted": "합격", "Rejected": "불합격"}


def _num(v) -> float | None:
    try:
        return float(str(v).strip())
    except (TypeError, ValueError):
        return None


def inspections(erp: ERPClient) -> list[dict]:
    qis = erp.get_list("Quality Inspection", filters=[["docstatus", "=", 1], ["inspection_type", "=", "Incoming"]],
                       fields=["name", "report_date", "item_code", "batch_no", "status", "reference_name", "remarks"],
                       limit=1000)
    if not qis:
        return []
    names = [q["name"] for q in qis]
    readings = erp.get_list("Quality Inspection Reading", parent="Quality Inspection",
                            filters=[["parent", "in", names]],
                            fields=["parent", "specification", "reading_1", "max_value", "min_value"], limit=5000)
    first = {}
    for r in readings:
        first.setdefault(r["parent"], r)
    refs = sorted({q["reference_name"] for q in qis if q.get("reference_name")})
    receipts = {p["name"]: p for p in erp.get_list("Purchase Receipt", filters=[["name", "in", refs]],
                                                    fields=["name", "supplier", "docstatus", "posting_date"], limit=1000)} if refs else {}
    disabled = {b["name"] for b in erp.get_list("Batch", filters=[["disabled", "=", 1]], fields=["name"], limit=1000)}

    out = []
    for q in qis:
        r = first.get(q["name"], {})
        pr = receipts.get(q.get("reference_name") or "", {})
        m = re.match(r"(?:입고 검사|공급사 출하 성적서)\s*([A-Z0-9-]+)", q.get("remarks") or "")
        lot = q.get("batch_no") or (m.group(1) if m and q.get("remarks", "").startswith("입고 검사") else None)
        result = RESULT.get(q["status"], q["status"])
        out.append({
            # 입고일 기준 (검사 문서의 날짜는 입력한 날이 들어가 있을 수 있음)
            "inspection": q["name"], "date": pr.get("posting_date") or q.get("report_date"), "supplier": pr.get("supplier"),
            "item_code": q["item_code"], "lot": lot, "spec": r.get("specification"),
            "value": _num(r.get("reading_1")), "limit": _num(r.get("max_value")), "result": result,
            "received": pr.get("docstatus") == 1, "receipt": q.get("reference_name"),
            # 입고 검사는 합격했지만 나중에 LOT가 사용 중지됨 (예: 재검사 불합격 → 에이전트 제안 → 승인)
            "blocked_after_receipt": result == "합격" and bool(q.get("batch_no")) and q["batch_no"] in disabled,
        })
    out.sort(key=lambda x: (x["date"] or "", x["inspection"]))
    return out
