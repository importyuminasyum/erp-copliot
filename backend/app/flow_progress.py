"""현재 요청에서 읽은 전표에 연결된 미완료 업무. 제품 이동이나 전표 간격으로 지연을 추측하지 않는다."""
from datetime import date, datetime, timezone
from functools import cache

import httpx

from . import auth, settings
from .erp import ERPError, ERPPermissionError, ERPSessionExpired
from .flow.workcase_model import read, valid_number
from .flow.workcases import ROOTS, ROOT_KINDS
from .home_assignments import _due, _sender, _sender_team, _visible

TYPES = {ROOT_KINDS[team]: doctype for team, doctype in ROOTS.items()}
TYPES.update(receipt="Purchase Receipt", material_request="Material Request",
             sales_order="Sales Order", customer_claim="Warranty Claim",
             nonconformance="Non Conformance", corrective_action="Quality Action")
LIMIT = 32


def _references(flow):
    """번호가 같아도 유형이 다른 문서는 별개의 전표다. 품번 배정은 특정 ECN의 승인과 무관하다."""
    if "steps" in flow:
        # 부서 업무의 연결 단계에서 item은 BOM일 수 있어 품번 배정은 설계 진입 문서에만 연결한다.
        yield ROOT_KINDS[flow["team"]], flow["number"]
        for step in flow["steps"][1:]:
            if (step["kind"] in TYPES and step["kind"] != "item" and step["state"] == "confirmed"
                    and valid_number(step.get("number"))):
                yield step["kind"], step["number"]
        return
    for doc in flow["docs"]:
        if doc["kind"] in TYPES:
            for number in doc["numbers"]:
                if valid_number(number):
                    yield doc["kind"], number
        if doc["kind"] in ("drawing", "design_change") and valid_number(doc.get("item_code")):
            yield "item", doc["item_code"]


def _personal(erp, refs, result):
    user = auth.current()
    uid = user.get("usr")
    if not isinstance(uid, str) or not uid.strip() or uid == "Guest":
        result["limited"] = True
        return
    teams = user.get("teams") or []

    def role_name(role):
        if role and settings.SHOWCASE:
            return role.removeprefix("시연 ")
        return role

    recipient = role_name(teams[0]) if len(teams) == 1 else None
    index = {(TYPES[kind], number): kind for kind, number in refs}
    if not index:
        return
    # 홈 목록의 첫 페이지와 무관하게 해당 전표만 조회한다. 과도한 URL과 원본 요청은 제한한다.
    filters = [["allocated_to", "=", uid], ["status", "=", "Open"]]
    names = sorted({number for _, number in index})
    if sum(len(s.encode()) * 3 + 16 for s in names) < 3800:
        filters.append(["reference_name", "in", names])
    rows = erp.get_list("ToDo", fields=["name"], filters=filters, limit=LIMIT + 1)
    result["limited"] = len(rows) > LIMIT
    visible = cache(lambda kind, number: _visible(erp, kind, number))
    sender_team = cache(lambda sender: _sender_team(erp, sender))
    for key in dict.fromkeys(row.get("name") for row in rows[:LIMIT]):
        task, _ = read(erp, "ToDo", key)
        if task is None:
            result["limited"] = True
            continue
        if task.get("status") != "Open" or task.get("allocated_to") != uid:
            continue
        doctype, number = task.get("reference_type"), task.get("reference_name")
        kind = index.get((doctype, number))
        if not kind:
            continue
        if not visible(doctype, number):
            result["limited"] = True
            continue
        sender = _sender(task, uid)
        result["tasks"].append({
            "kind": kind, "number": number, "handoff": bool(sender),
            "from_team": role_name(sender_team(sender)) if sender else None, "to_team": recipient,
            "due": _due(task.get("date")),
        })


def with_progress(erp, flow):
    """권한·기한을 확인할 수 없으면 빈 범위로 표시하고 기존 문서 조회는 유지한다."""
    result = {"today": date.today().isoformat(), "tasks": [], "limited": False,
              "scope": "personal" if settings.PRODUCTION else "documents",
              "approval_days": settings.APPROVAL_DAYS}
    if settings.PRODUCTION:
        try:
            _personal(erp, _references(flow), result)
        except ERPSessionExpired:
            raise
        except ERPPermissionError:
            result["limited"] = True
        except (ERPError, httpx.HTTPError, KeyError):
            result["error"] = True
    return {**flow, "progress": result}


def request_day(created):
    # SQLAlchemy SQLite가 돌려주는 naive 시각도 db.now()에서 기록한 UTC다.
    if not isinstance(created, datetime):
        return None
    if created.tzinfo is None:
        created = created.replace(tzinfo=timezone.utc)
    return created.astimezone().date().isoformat()
