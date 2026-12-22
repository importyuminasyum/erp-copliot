"""부서 업무 질문은 원본을 재조회하고, 전표에 있는 근거와 조치만 답한다."""
import re

from ..erp import ERPPermissionError
from ..flow.workcases import CaseRef, workflow

DOC = re.compile(r"(?<![A-Z0-9-])(?:MFG-WO|MAT-QA|MAT-DN|PUR-ORD)-\d{4}-\d+(?![A-Z0-9-])", re.I)
PREFIX = {"MFG-WO": "생산", "MAT-QA": "품질", "MAT-DN": "영업", "PUR-ORD": "구매"}
STATES = {"confirmed": "확인", "attention": "검토 필요", "limited": "조회 제한", "unknown": "미확인"}


def referenced(question):
    """기존 발주 대조와 LOT 질문은 유지하고 문서로 시작하는 업무 질문만 처리한다."""
    numbers = list(dict.fromkeys(n.upper() for n in DOC.findall(question)))
    if not numbers and re.search(r"도면|설계|배포|ECN|ECR", question, re.I):
        item = re.search(r"품번\s*[:：]?\s*([A-Z][A-Z0-9]*(?:-[A-Z0-9]+)+)(?![A-Z0-9-])", question, re.I)
        if item and not item[1].upper().startswith(("ECN-", "ECR-")):
            return CaseRef(team="설계", number=item[1].upper()) if len(item[1]) <= 140 else None
    if len(numbers) != 1:
        return None
    number = numbers[0]
    team = PREFIX[number.rsplit("-", 2)[0]]
    if team == "구매" and not re.search(r"흐름|인계|다음|연결|부서|누락", question):
        return None
    return CaseRef(team=team, number=number)


def _question_kinds(team, question):
    """복합 용어를 먼저 구분하고, 함께 물은 근거는 모두 흐름도 순서로 보여 준다."""
    text = re.sub(r"\s+", "", question)
    kinds = set()
    for pattern, targets in (
        ("ECN|ECR|배포|설계변경", {"design_change", "engineering_request"}),
        ("도면", {"drawing"}),
        ("시리얼|고객|출하처|수주", {"delivery", "sales_order"}),
        ("검사|판정|불합격|측정값|측정결과", {"incoming_inspection", "recheck_report"}),
        ("입고(?!검사)|발주", {"receipt", "purchase_order"}),
        ("재고|LOT|로트", {"lot"}),
        ("실적|생산량|생산수량", {"production", "work_order"}),
    ):
        if re.search(pattern, text, re.I):
            kinds.update(targets)
    if "잔량" in text:
        if team == "생산" and not re.search("발주|입고", text):
            kinds.update(("production", "work_order"))
        else:
            kinds.update(("receipt", "purchase_order"))
    if team == "생산" and re.search("BOM|자재명세서", text, re.I):
        kinds.add("item")
    return kinds


def answer(erp, ref, question):
    if re.search(r"(?:승인|변경|등록|발송|발행|반영|수정|취소|중지|삭제|출하|출고|입고|처리|적용|배포)\s*(?:해|시켜|하자|부탁|해줘|하라|하세요)", question):
        return {"text": "이 업무에서는 문서만 조회합니다. 변경 작업은 실행하지 않았습니다.", "source": "읽기 전용"}
    if any(n.upper() != ref.number.upper() for n in DOC.findall(question)):
        return {"text": "선택한 문서와 질문의 번호가 다릅니다. 확인할 문서 한 건을 다시 선택하세요.", "source": "입력 확인"}
    try:
        case = workflow(erp, ref)
    except (KeyError, ERPPermissionError):
        return {"error": "선택한 문서를 확인할 수 없습니다. 번호와 ERP 열람 권한을 확인하세요."}
    steps = case["steps"]
    attention = [s for s in steps if s["state"] != "confirmed"]
    gaps = bool(re.search(r"빠진|누락|미확인|제한|주의|문제|위험", question))
    if re.search(r"다음|할\s*일|해야|인계|조치", question):
        focus = [s for s in steps if s["action"]]
    elif gaps and not re.search(r"판정|실적|잔량|출하처", question):
        focus = attention
    else:
        kinds = _question_kinds(ref.team, question)
        focus = [s for s in steps if not kinds or s["kind"] in kinds or (gaps and s in attention)]
    # 선택한 근거의 조치만 권한다. 모두 확인된 흐름에서는 첫 단계에 부서 인계 안내가 붙는다.
    actions = list(dict.fromkeys(s["action"] for s in attention + focus if s in focus and s["action"]))
    if focus and not actions and not attention and steps[0]["action"]:
        actions.append(steps[0]["action"])
    lines = [f"{ref.team} · {ref.number}"]
    if not focus:
        lines.append("조회 범위에서 별도로 표시된 점검 항목이 없습니다." if gaps
                     else "조회한 문서에서 해당 항목을 확인할 수 없습니다.")
    for row in steps:
        if row not in focus:
            continue
        title = " ".join(filter(None, (row["label"], row["number"])))
        lines.append(f"• {title} · {STATES[row['state']]}")
        if row["via"]:
            lines.append("  연결 근거 · " + row["via"])
        lines.extend("  " + fact for fact in row["facts"][:6])
        if len(row["facts"]) > 6:
            lines.append("  나머지 항목은 흐름도에서 확인하세요.")
    if any(s["state"] == "limited" for s in steps):
        lines.append("조회가 제한된 자료는 누락 여부를 판단할 수 없습니다.")
    if actions:
        lines.append("다음 할 일")
        lines.extend("• " + a for a in actions[:3])
    return {"text": "\n".join(lines), "source": "ERPNext · 문서 재조회", "page": "flow",
            "workcase": ref.model_dump(), "case_focus": [i for i, s in enumerate(steps) if s in focus]}
