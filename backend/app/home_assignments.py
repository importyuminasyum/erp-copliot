"""현재 ERP 계정에 배정된 미완료 업무를 열람 가능한 문서 단위로 묶는다."""
import hashlib
import json
from collections import defaultdict
from datetime import date
from functools import cache

from . import settings
from .erp import ERPPermissionError
from .flow.workcase_model import read, valid_number
from .flow.workcases import ROOTS

LIMIT = 12
TEAMS_BY_TYPE = {doctype: team for team, doctype in ROOTS.items()}
GUIDE = {
    "설계": ("품목", "품번별 도면과 최신 ECN의 승인·배포 여부를 확인하세요."),
    "생산": ("작업 지시서", "작업 지시의 품번과 적용 ECN, 생산 실적을 대조하세요."),
    "구매": ("발주서", "발주 수량과 입고 전표를 대조하고 잔량을 확인하세요."),
    "품질": ("품질 검사서", "검사 판정과 측정값을 확인하고 입고 전표를 대조하세요."),
    "영업": ("출하 전표", "수주 전표와 출하 고객·품번·시리얼을 대조하세요."),
}


def _visible(erp, doctype, number):
    """목록 권한과 원본 권한이 모두 확인된 번호만 홈에서 열 수 있다."""
    try:
        rows = erp.get_list(doctype, filters=[["name", "=", number]], fields=["name"], limit=1)
    except (KeyError, ERPPermissionError):
        return False
    if not any(row.get("name") == number for row in rows):
        return False
    doc, _ = read(erp, doctype, number)
    return doc is not None


def _sender_team(erp, sender):
    if not settings.TEAMS:
        return None
    doc, _ = read(erp, "User", sender)
    if not doc:
        return None
    roles = {r["role"] for r in doc.get("roles") or [] if isinstance(r, dict) and isinstance(r.get("role"), str)}
    matches = roles & settings.TEAMS
    return matches.pop() if len(matches) == 1 else None


def _due(value):
    if not isinstance(value, str):
        return None
    try:
        return value if date.fromisoformat(value).isoformat() == value else None
    except ValueError:
        return None


def task_version(task):
    """수정 시점과 확인한 배정 내용이 모두 같아야 한다. 배정자 식별자는 화면에 내보내지 않는다."""
    if not isinstance(task.get("modified"), str) or not task["modified"].strip():
        return None
    fields = ("name", "modified", "allocated_to", "assigned_by", "reference_type", "reference_name",
              "status", "priority", "date")
    snapshot = json.dumps([task.get(k) for k in fields], ensure_ascii=False)
    return hashlib.sha256(snapshot.encode()).hexdigest()


def _sender(task, uid):
    sender = task.get("assigned_by")
    if isinstance(sender, str) and sender.strip() and sender.strip().casefold() != uid.casefold():
        return sender
    return None


def assignments(erp, user: dict, *, offsets=(0,)) -> dict:
    """부서는 문서 종류로 분류한다. 인계 여부는 ToDo의 명시적인 배정자만 근거로 삼는다."""
    uid = user.get("usr")
    if not isinstance(uid, str) or not uid.strip() or uid == "Guest":
        return {"items": [], "limited": True, "more": False}
    start, = offsets
    try:
        # 첫 페이지도 start=0을 넘겨 모든 페이지에서 같은 문서 번호순을 쓴다.
        rows = erp.get_list("ToDo", fields=["name"], limit=LIMIT + 1, start=start,
                            filters=[["allocated_to", "=", uid], ["status", "=", "Open"]])
    except ERPPermissionError:
        return {"items": [], "limited": True, "more": False}

    limited = False
    grouped = defaultdict(list)
    for name in dict.fromkeys(row.get("name") for row in rows[:LIMIT]):
        task, _ = read(erp, "ToDo", name)
        if not task:
            limited = True
            continue
        if task.get("allocated_to") != uid or task.get("status") != "Open":
            continue  # 목록 조회 이후 완료되었거나 담당자가 바뀐 업무
        doctype, number = task.get("reference_type"), task.get("reference_name")
        if doctype not in TEAMS_BY_TYPE or not valid_number(number):
            limited = True
            continue
        grouped[doctype, number].append(task)

    # 같은 화면에서 동일 배정자의 부서를 한 번만 확인한다. 계정·요청 간에는 공유하지 않는다.
    @cache
    def sender_team(sender):
        return _sender_team(erp, sender)

    items = []
    for (doctype, number), tasks in grouped.items():
        if not _visible(erp, doctype, number):
            limited = True
            continue
        team = TEAMS_BY_TYPE[doctype]
        title, action = GUIDE[team]
        senders = {s for t in tasks if (s := _sender(t, uid))}
        origins = {sender_team(s) for s in senders}
        dates = [_due(t.get("date")) for t in tasks]
        item = {
            "team": team, "number": number, "title": title, "action": action,
            "kind": "handoff" if senders else "assigned",
            "reason": "다른 담당자가 내게 배정한 ERP 업무" if senders else "내게 배정된 ERP 업무",
            "from_team": origins.pop() if len(origins) == 1 else None,
            "due": min((d for d in dates if d), default=None),
            "priority": "high" if any(t.get("priority") == "High" for t in tasks) else "normal",
        }
        if settings.PRODUCTION:
            # 한 문서에 배정된 여러 업무는 확인 화면에서 각각 선택한다.
            todos = []
            for task in tasks:
                version = task_version(task)
                if not version:
                    continue
                sender = _sender(task, uid)
                todos.append({
                    "todo_id": task["name"], "version": version,
                    "kind": "handoff" if sender else "assigned",
                    "from_team": sender_team(sender) if sender else None,
                    "due": _due(task.get("date")),
                    "priority": "high" if task.get("priority") == "High" else "normal",
                })
            if todos:
                item["todos"] = todos
        items.append(item)
    items.sort(key=lambda item: (item["kind"] != "handoff", item["priority"] != "high",
                                 item["due"] is None, item["due"], item["number"]))
    result = {"items": items, "limited": limited, "more": len(rows) > LIMIT}
    if result["more"]:
        # 한 문서에 배정이 여러 건이어도 화면 행 수가 아닌 ERP에서 읽은 ToDo 수만큼 이동한다.
        result["offsets"] = (start + LIMIT,)
    return result
