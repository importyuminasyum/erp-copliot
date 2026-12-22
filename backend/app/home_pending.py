"""내가 ERP에 작성한 미제출 문서와 생산·입고가 끝나지 않은 주문을 조회한다."""
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from itertools import zip_longest

from .erp import ERPPermissionError
from .flow.model import display_unit
from .flow.workcase_model import read, valid_number
from .flow.workcases import ROOTS
from .home_assignments import GUIDE

LIMIT = 4
# 품목은 제출 절차가 없어 docstatus=0으로 미처리를 판단할 수 없다.
DRAFT_ACTIONS = {
    "생산": "작업 지시서 제출 전 생산 품번·수량과 적용 BOM을 확인하세요.",
    "구매": "발주서 제출 전 공급사·발주 수량과 납기를 확인하세요.",
    "품질": "검사서 제출 전 측정값과 판정 근거를 대조하세요.",
    "영업": "출하 전표 제출 전 고객·품번과 출하 수량을 확인하세요.",
}
OPEN = {
    "생산": ["Not Started", "In Process", "Material Transferred for Manufacturing", "Stock Reserved"],
    "구매": ["To Receive", "To Receive and Bill"],
}


def _candidates(erp, team, uid, starts):
    """초안이 많아도 진행 중인 문서가 보이도록 두 목록을 번갈아 확인한다."""
    def names(state, *conditions):
        rows = erp.get_list(ROOTS[team], fields=["name"], limit=LIMIT + 1, start=starts[state],
                            filters=[["owner", "=", uid], ["docstatus", "=", state], *conditions])
        return [row.get("name") for row in rows]

    drafts = names(0)
    active = []
    if team in OPEN:
        check = ["qty", ">", 0] if team == "생산" else ["per_received", "<", 100]
        active = names(1, ["status", "in", OPEN[team]], check)
    missing = object()
    for pair in zip_longest(drafts, active, fillvalue=missing):
        for state, name in enumerate(pair):
            if name is not missing:
                yield state, name


def _quantity(value):
    try:
        n = Decimal(str(value))
    except InvalidOperation:
        return None
    return n if n.is_finite() and n >= 0 else None


def _due(team, doc):
    field = {"생산": "planned_end_date", "구매": "schedule_date"}.get(team)
    value = doc.get(field) if field else None
    if isinstance(value, str):
        try:
            return datetime.fromisoformat(value).date()
        except ValueError:
            return None
    return None


def _evidence(team, state, doc):
    status = doc.get("status")
    if state == 0:
        # 품질 검사 결과와 검사서 제출은 별개다.
        if status in (None, "", "Draft") or (team == "품질" and status in ("Accepted", "Rejected", "Pending")):
            return "내가 작성한 미제출 문서", DRAFT_ACTIONS[team]
        return None
    if status not in OPEN[team]:
        return None
    if team == "생산":
        target, done = _quantity(doc.get("qty")), _quantity(doc.get("produced_qty"))
        if target is not None and done is not None and target > done:
            unit = doc.get("stock_uom")
            remaining = format((target - done).normalize(), "f")
            return (f"생산 잔량 {remaining}{display_unit(unit) if unit else ''}",
                    "작업 지시 수량과 제조 전표의 생산 실적을 대조하세요.")
    if team == "구매":
        received = _quantity(doc.get("per_received"))
        if received is not None and received < 100:
            return (f"입고율 {received.normalize():f}% · 입고 미완료",
                    "발주 품목별 입고 전표를 대조하고 남은 수량의 납기를 확인하세요.")
    return None


def pending(erp, user: dict, *, team=None, offsets=()) -> dict:
    uid = user.get("usr")
    if not isinstance(uid, str) or not uid.strip() or uid == "Guest":
        return {"items": [], "more": False, "limited": True}

    items = []
    more = limited = False
    today = date.today()
    teams = (team,) if team else tuple(DRAFT_ACTIONS)
    positions = list(offsets) if offsets else [0] * (2 * len(teams))
    for index, team in enumerate(teams):
        base = 2 * index
        seen = set()
        try:
            candidates = _candidates(erp, team, uid, positions[base:base + 2])
            for consumed, (state, name) in enumerate(candidates):
                if consumed >= LIMIT:
                    more = True
                    break
                # 접근 제한·상태 변경 행도 소비해야 빈 페이지에서 다음 단계로 넘어갈 수 있다.
                positions[base + state] += 1
                if not valid_number(name):
                    limited = True
                    continue
                if name in seen:
                    continue
                seen.add(name)
                doc, denied = read(erp, ROOTS[team], name)
                limited |= denied
                if not doc or doc.get("owner") != uid or doc.get("docstatus") != state:
                    continue
                evidence = _evidence(team, state, doc)
                if evidence:
                    reason, action = evidence
                    due = _due(team, doc)
                    items.append({
                        "team": team, "number": name, "kind": "pending", "title": GUIDE[team][0],
                        "reason": reason, "action": action, "from_team": None,
                        "due": due.isoformat() if due else None,
                        "priority": "high" if due and due < today else "normal",
                    })
        except ERPPermissionError:
            limited = True
    items.sort(key=lambda item: (item["due"] is None, item["due"], item["number"]))
    result = {"items": items, "more": more, "limited": limited}
    if more:
        result["offsets"] = tuple(positions)
    return result
