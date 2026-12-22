"""Public progress fields are independent of ERP permissions to read document bodies."""
import json
from datetime import date, datetime
from pathlib import Path

from django.conf import settings

from app.flow.workcase_model import valid_number
from app.flow.workcases import ROOTS
from app.home_assignments import _due

STATES = {"품목 등록", "사용 중지", "제출 전", "제출됨", "취소", "완료", "진행 중", "검토 중",
          "인계 대기", "승인 대기", "청구 전", "보류", "마감", "입고 대기", "시작 전", "중지"}


def directory():
    """Only accept an operator-published directory. Never collect other employees' private data."""
    path = settings.PROGRESS_DIRECTORY
    if not path:
        return {}, "", ""
    try:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        published = _due(raw["published"])
        if not published or not isinstance(raw["rows"], list):
            raise ValueError
        result = {}
        for entry in raw["rows"]:
            team, name, status = entry["team"], entry["number"], entry["status"]
            modified = entry["modified"]
            datetime.fromisoformat(modified)
            due = entry.get("due") or ""
            handoff = entry.get("handoff_due") or ""
            approval = entry.get("approval_due") or ""
            if (team not in ROOTS or not valid_number(name) or status not in STATES
                    or (team, name) in result or (due and not _due(due)) or (handoff and not _due(handoff))
                    or (approval and not _due(approval))):
                raise ValueError
            result[team,name] = {"status":status, "modified":modified, "due":due, "handoff_due":handoff, "approval_due":approval}
            # Shipment summaries are opt-in. A document number or modification date
            # alone never establishes an item, a posting date or a shipment.
            if team == "영업" and status in {"제출됨", "청구 전", "완료"}:
                stamp = entry.get("shipment_date")
                codes = entry.get("shipment_codes")
                if (isinstance(stamp, str) and _due(stamp) and date.fromisoformat(stamp) <= date.fromisoformat(published)
                        and isinstance(codes, list) and codes and all(valid_number(c) for c in codes)):
                    result[team,name]["shipment"] = (stamp, list(dict.fromkeys(codes)))
        return result, published, ""
    except (OSError, KeyError, TypeError, AttributeError, ValueError):
        return {}, "", "공통 진행 목록을 읽지 못했습니다. ERP가 제공한 목록만 표시합니다."


def list_fields(team, entry):
    # Even if ERP returns extra list fields, never forward them to a user without detail access.
    state = entry.get("docstatus")
    label = "상태 미확인"
    if team == "설계":
        label = "품목 등록"
    elif type(state) is int:
        label = {0:"제출 전", 1:"제출됨", 2:"취소"}.get(state, label)
    return {"status":label, "modified":str(entry.get("modified") or ""), "due":"", "handoff_due":""}
