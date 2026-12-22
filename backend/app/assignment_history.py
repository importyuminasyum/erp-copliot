"""내가 요청하고 완료를 확인한 배정 중 지금도 열람할 수 있는 항목만 제공한다."""
from collections import defaultdict
from datetime import timedelta, timezone

import httpx
from fastapi import APIRouter, HTTPException
from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError

from . import auth, settings
from .assignment_actions import AssignmentRef
from .db import AuditLog, SessionLocal, now
from .erp import ERPError, ERPPermissionError, ERPSessionExpired, get_erp
from .flow.workcase_model import read
from .flow.workcases import ROOTS
from .home_assignments import GUIDE

router = APIRouter()
DAYS, LIMIT = 30, 10
AUDIT_LIMIT, CHECK_LIMIT = 200, 20
REQUEST, RESULT, CHECK = "배정 업무 완료 요청", "배정 업무 완료 결과", "배정 업무 재확인"


def _candidates(uid, page):
    until = now()
    with SessionLocal() as db:
        rows = db.query(AuditLog).filter(
            AuditLog.actor == uid, AuditLog.action.in_((REQUEST, RESULT, CHECK)),
            AuditLog.at.between(until - timedelta(days=DAYS), until),
        ).order_by(AuditLog.at.desc(), AuditLog.id.desc()).limit(AUDIT_LIMIT + 1).all()

    # 이미 닫힌 업무를 타인이 처리한 뒤 내가 조회한 기록은 내 완료 근거가 아니다.
    # 같은 배정·버전·원본에 대한 본인의 명시적 요청과 최초 확인을 순서대로 연결한다.
    page["more"] = len(rows) > AUDIT_LIMIT
    requested, confirmed = {}, {}
    for event in reversed(rows[:AUDIT_LIMIT]):
        detail = event.detail if isinstance(event.detail, dict) else {}
        key = event.target
        status = detail.get("status")
        if event.action == REQUEST:
            requested.pop(key, None)
            confirmed.pop(key, None)
        try:
            ref = AssignmentRef(team=detail.get("team"), number=detail.get("number"),
                                version=detail.get("version"), todo_id=key)
        except ValidationError:
            page["limited"] = True
            continue
        if event.action == REQUEST:
            if status == "requested" and detail.get("before") == "Open" and detail.get("confirmed") is True:
                requested[key] = ref
            continue
        if event.action == CHECK and status == "open":
            requested.pop(key, None)
            confirmed.pop(key, None)
            continue
        if requested.get(key) != ref:
            if event.action == RESULT and status == "completed":
                page["limited"] = True
            continue
        if event.action == RESULT and status == "unverified":
            continue  # 응답 유실 뒤 같은 요청에서 다시 확인한 닫힘만 인정한다.
        requested.pop(key)
        if detail.get("after") != "Closed":
            if status in ("completed", "already_closed"):
                page["limited"] = True
            continue
        if (event.action, status) in ((RESULT, "completed"), (CHECK, "already_closed")):
            confirmed[key] = (ref, event.at, "completed" if event.action == RESULT else "rechecked")
    if requested:
        page["limited"] = True
    return list(reversed(confirmed.values()))


def _listed(erp, kind, names, *conditions):
    try:
        rows = erp.get_list(kind, fields=["name"], limit=len(names),
                            filters=[["name", "in", sorted(names)], *conditions])
    except (KeyError, ERPPermissionError):
        return set()
    return {row.get("name") for row in rows}


def _append_current(erp, uid, candidates, page):
    """목록은 종류별로 한 번씩, 문서 상세는 현재도 배정이 일치하는 원본만 대조한다."""
    names = {ref.todo_id for ref, _, _ in candidates}
    listed = _listed(erp, "ToDo", names, ["allocated_to", "=", uid], ["status", "=", "Closed"])
    roots = defaultdict(set)
    current = []
    for ref, at, method in candidates:
        task = read(erp, "ToDo", ref.todo_id)[0] if ref.todo_id in listed else None
        kind = ROOTS[ref.team]
        if (not task or task.get("status") != "Closed" or task.get("allocated_to") != uid
                or task.get("reference_type") != kind or task.get("reference_name") != ref.number):
            page["limited"] = True
            continue
        roots[kind].add(ref.number)
        current.append((ref, at, method))

    visible = {kind: _listed(erp, kind, numbers) for kind, numbers in roots.items()}
    checked = {}
    for ref, at, method in current:
        if len(page["items"]) >= LIMIT:
            page["more"] = True
            break
        kind = ROOTS[ref.team]
        key = (kind, ref.number)
        if key not in checked:
            checked[key] = ref.number in visible[kind] and read(erp, kind, ref.number)[0] is not None
        if not checked[key]:
            page["limited"] = True
            continue
        # SQLite에서 시간대 없이 읽힌 감사 시각도 저장 기준인 UTC로 표시한다.
        utc = at.astimezone(timezone.utc) if at.tzinfo else at.replace(tzinfo=timezone.utc)
        page["items"].append({
            "team": ref.team, "number": ref.number, "title": GUIDE[ref.team][0],
            "todo_id": ref.todo_id, "confirmed_at": utc.isoformat(), "method": method,
        })


@router.get("/home/assignments/history")
def history():
    if not settings.PRODUCTION:
        raise HTTPException(404, "사내 업무에서만 사용할 수 있습니다.")
    uid = auth.current().get("usr")
    if not isinstance(uid, str) or not uid.strip() or uid == "Guest":
        raise HTTPException(401, "로그인이 필요합니다.")
    page = {"items": [], "days": DAYS, "limit": LIMIT, "more": False, "limited": False, "error": False}
    try:
        candidates = _candidates(uid, page)
        for start in range(0, len(candidates), LIMIT):
            if start >= CHECK_LIMIT or len(page["items"]) >= LIMIT:
                page["more"] = True
                break
            _append_current(get_erp(), uid, candidates[start:start + LIMIT], page)
    except ERPSessionExpired:
        raise
    except (ERPError, httpx.HTTPError, ValueError, SQLAlchemyError):
        page["error"] = True
    return page
