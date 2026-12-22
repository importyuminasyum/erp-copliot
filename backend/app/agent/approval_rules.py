"""Share the same evidence and impact checks across the two web entry points."""
import re

from .. import settings
from ..trace import TraceConflict, build_impact, summarize


def _review_reason(s: dict) -> str | None:
    ex, j = s["extraction"], s["judgment"]
    f = ex["fields"]
    # 판정 결과는 보존하고, 대상이나 근거가 불확실하면 제안 전에 멈춘다.
    for key, label in (("lot_no", "LOT"), ("item_code", "품목"), ("doc_no", "문서 번호")):
        quote = (ex["evidence"].get(key) or {}).get("quote", "")
        code = f.get(key, "")
        if not code or not re.search(rf"(?<![A-Za-z0-9_-]){re.escape(code)}(?![A-Za-z0-9_-])", quote):
            return f"원본에서 {label} 근거를 확인할 수 없습니다."
        other = (ex.get("cross_check") or {}).get("rules", {}).get(key)
        if other and other != f[key]:
            return f"{label} 불일치 — AI {f[key]} / 규칙 {other}"
    if j.get("unit_conflicts"):
        return "측정값과 기준의 단위를 확인하세요. " + ", ".join(j["unit_conflicts"])
    for source in (f, (ex.get("cross_check") or {}).get("rules", {})):
        for m in source.get("measurements", []):
            if m.get("review"):
                return f"{m['name']} · {m['review']}"
        if any(m.get("ambiguous_number") for m in source.get("measurements", [])):
            return "소수점과 자릿수 구분이 모호한 수치가 있습니다. 원본을 확인하세요."
    cc = j.get("cross_check")
    if cc and not cc["agree"]:
        return "AI와 규칙의 결과가 다릅니다. " + ", ".join(cc["conflicts"] + j.get("review_reasons", []))
    if j.get("review_reasons"):
        return " · ".join(j["review_reasons"])
    if j["agrees_with_doc"] is False and j["verdict"] in ("합격", "불합격"):
        return f"문서 종합 판정({j['doc_overall']})과 수치 판정({j['verdict']})이 다릅니다."
    return None


def _approval_impact(erp, batch: dict) -> dict:
    lot, item = batch["name"], batch["item"]
    rows = erp.trace_forward(item, lot)
    if not isinstance(rows, list):
        raise TraceConflict("ERP 추적 결과를 확인할 수 없습니다.")
    g = build_impact(rows, lot, item)
    if settings.PRODUCTION:
        from ..flow.erpnext import visible_deliveries
        visible_deliveries(erp, g)
        if g["summary"].get("shipping_restricted"):
            raise TraceConflict("출하 전표 열람이 제한되어 영향 범위를 확정할 수 없습니다.")
    impact = summarize(g)
    # 정렬된 원본 연결까지 보관한다. 출하 건수가 같아도 고객·전표·투입 관계가 바뀔 수 있다.
    impact["shipments"] = [{"serial": n["label"], **n["shipped"]} for n in g["nodes"] if n.get("shipped")]
    impact["paths"] = g["edges"]
    return impact
