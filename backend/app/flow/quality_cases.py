"""품질 검사 원본에서 입고 행과 LOT를 각각 확인한다. 판정은 ERP에 기록된 값만 표시한다."""
from .model import display_unit
from .workcase_model import read, step
from ..quality import RESULT


def _amount(value, unit):
    text = str(int(value)) if isinstance(value, float) and value.is_integer() else str(value)
    return text + (display_unit(unit) if unit else "")


def _inspection(root):
    submitted = root.get("docstatus")
    if type(submitted) is not int:
        submitted = None
    status = {0: "임시저장", 1: "제출", 2: "취소"}.get(submitted, "제출 상태 미확인")
    # ERP 초안은 측정 전에도 종합·항목 상태가 Accepted일 수 있다.
    result = RESULT.get(root.get("status")) if submitted == 1 else None
    if submitted == 1:
        facts = [f"{status} · ERP 판정 {result or '미확인'}"]
    else:
        facts = ["취소 · 유효한 판정 없음" if submitted == 2 else f"{status} · 판정 미확정"]
    if root.get("item_code"):
        facts.append(f"품번 {root['item_code']}")
    if root.get("report_date"):
        facts.append(f"검사일 {root['report_date']}")

    # 표본 수와 실제 기록된 측정값 개수는 다를 수 있다.
    rows = root.get("readings") or []
    incomplete = not rows
    measured = False
    rejected = False
    for row in rows:
        if not row.get("specification") or row.get("parent") not in (None, root["name"]):
            incomplete = True
            continue
        values = (row.get(f"reading_{i}") for i in range(1, 11))
        readings = [str(v).strip() for v in values if v is not None and str(v).strip()]
        value = row.get("reading_value")
        if not readings and value is not None and str(value).strip():
            readings = [str(value).strip()]
        measured |= bool(readings)
        details = [row["specification"], "측정 " + (", ".join(readings) or "미확인")]
        if row.get("formula_based_criteria"):
            details.append("수식 기준")
        elif row.get("numeric") != 0:
            for key, label in (("min_value", "하한"), ("max_value", "상한")):
                if row.get(key) not in (None, ""):
                    details.append(f"{label} {row[key]}")
        if submitted == 1:
            verdict = RESULT.get(row.get("status"))
            details.append(verdict or "항목 판정 미확인")
            rejected |= verdict == "불합격"
            incomplete |= not verdict
        facts.append(" · ".join(details))
        incomplete |= not readings
    if submitted == 0 and not measured:
        facts[0] += " · 측정 근거 미확인"
    elif incomplete:
        facts.append("검사 상세에서 일부 항목이나 측정 근거를 확인할 수 없습니다.")

    if submitted == 0:
        state, action = "attention", "측정값과 검사 기준을 확인하고 검사서 제출 여부를 검토하세요."
    elif submitted == 2:
        state, action = "attention", "취소된 검사 대신 유효하게 제출된 검사서를 확인하세요."
    elif submitted != 1:
        state, action = "unknown", "ERP 원본에서 검사서가 제출되었는지 먼저 확인하세요."
    elif result == "불합격" or rejected:
        state, action = "attention", "불합격 항목과 종합 판정을 대조하고 입고 보류와 LOT 격리 여부를 확인하세요."
    elif not result or incomplete:
        state, action = "unknown", "검사 원본의 제출 상태와 항목별 측정값·판정을 확인하세요."
    else:
        state, action = "confirmed", "검사 품번과 입고 전표, LOT의 현재 사용 중지 여부를 대조하세요."
    label = "입고 검사" if root.get("inspection_type") == "Incoming" else "품질 검사"
    return step("incoming_inspection", label, root["name"], state=state, facts=facts, action=action)


def _unavailable(kind, label, limited, via):
    if limited:
        return step(kind, label, state="limited", via=via, facts=["현재 계정의 조회 범위가 제한됩니다."],
                    action="담당자에게 ERP 열람 범위를 확인하세요.")
    return step(kind, label, state="unknown", via=via, facts=["연결된 원본을 확인할 수 없습니다."],
                action=f"검사 원본에서 {label} 참조를 대조하세요.")


def _receipt(erp, root):
    via = "검사의 입고 전표 참조"
    ref = root.get("reference_name") if root.get("reference_type") == "Purchase Receipt" else None
    doc, limited = read(erp, "Purchase Receipt", ref)
    if not doc:
        return _unavailable("receipt", "입고 전표", limited, via), None
    facts = [f"전표일 {doc['posting_date']}"] if doc.get("posting_date") else []
    status = doc.get("docstatus")
    valid = status == 1 and not doc.get("is_return")
    if not valid:
        reason = "반품" if doc.get("is_return") else {0: "임시저장", 2: "취소"}.get(status, "제출 상태 미확인")
        return step("receipt", "입고 전표", ref, state="attention", via=via,
                    facts=[reason, *facts], action="입고 완료로 집계하지 말고 자재 담당자에게 처리 상태를 확인하세요."), None

    # 같은 품번이 여러 행에 나올 수 있다. 검사에 기록된 행 또는 입고 행의 역참조를 사용한다.
    child = root.get("child_row_reference")
    matches = [r for r in doc.get("items") or [] if
               (r.get("name") == child if child else r.get("quality_inspection") == root["name"])]
    row = matches[0] if len(matches) == 1 else None
    if (not row or not root.get("item_code") or row.get("item_code") != root["item_code"]
            or row.get("quality_inspection") not in (None, "", root["name"])
            or (root.get("batch_no") and row.get("batch_no") and row["batch_no"] != root["batch_no"])):
        return step("receipt", "입고 전표", ref, state="unknown", facts=["제출 · 일치하는 입고 행 미확인", *facts],
                    via=via, action="검사가 연결된 입고 행의 품번과 LOT를 원본에서 대조하세요."), None
    facts.insert(0, f"제출 · 품번 {row['item_code']}")
    if row.get("qty") not in (None, ""):
        facts.append("입고 수량 " + _amount(row["qty"], row.get("uom")))
    return step("receipt", "입고 전표", ref, facts=facts, via=via,
                action="이 입고 행의 수량과 LOT의 현재 재고를 구분해 확인하세요."), row.get("batch_no")


def _lot(erp, root, receipt_lot):
    via = "검사의 LOT 참조" if root.get("batch_no") or not receipt_lot else "검사와 연결된 입고 행의 LOT"
    doc, limited = read(erp, "Batch", root.get("batch_no") or receipt_lot)
    if not doc:
        return _unavailable("lot", "자재 LOT", limited, via)
    if not root.get("item_code") or doc.get("item") != root["item_code"]:
        return step("lot", "자재 LOT", doc["name"], state="unknown", facts=["품번 일치 미확인"], via=via,
                    action="품질 검사와 LOT 원본의 품번을 확인하세요.")
    facts = [f"품번 {doc['item']}"]
    if doc.get("batch_qty") not in (None, ""):
        facts.append("현재 재고 " + _amount(doc["batch_qty"], doc.get("stock_uom")))
    if doc.get("disabled") == 1:
        state, status, action = "attention", "사용 중지", "LOT 사용 중지 사유와 이미 투입된 제품의 영향 범위를 확인하세요."
    elif doc.get("disabled") == 0:
        state, status, action = "confirmed", "사용 중지 아님", "업무 흐름도에서 LOT 투입 제품과 출하 기록을 확인하세요."
    else:
        state, status, action = "unknown", "사용 상태 미확인", "자재 담당자에게 현재 LOT 사용 상태를 확인하세요."
    return step("lot", "자재 LOT", doc["name"], state=state, facts=[status, *facts], via=via, action=action)


def quality_steps(erp, team, root):
    receipt, lot = _receipt(erp, root)
    return [_inspection(root), receipt, _lot(erp, root, lot)]
