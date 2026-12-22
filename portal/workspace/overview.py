"""Cross-department overview of readable ERP documents, independent of personal inbox ownership."""
from datetime import date
import httpx
from rest_framework.decorators import api_view
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from app.erp import ERPError, ERPPermissionError, ERPSessionExpired
from app.flow.workcases import ROOTS
from app.flow.workcase_model import read
from app.home_assignments import GUIDE, _due as task_due, _sender
from app.home_pending import OPEN, _due, _evidence
from .events import record
from .views import employee_view

PAGE = 4
ORDER = ("설계", "구매", "품질", "생산", "영업")
STATUSES = {"Completed":"완료", "Closed":"마감", "Stopped":"중지", "Accepted":"합격",
            "Rejected":"불합격", "Pending":"판정 대기", "To Bill":"청구 전",
            "To Receive":"입고 대기", "To Receive and Bill":"입고·청구 대기",
            "In Process":"진행 중", "Not Started":"시작 전", "On Hold":"보류",
            "Material Transferred for Manufacturing":"자재 이동", "Stock Reserved":"재고 예약"}


def describe(team, doc, today):
    state = doc.get("docstatus")
    due = None
    if team == "설계":
        label = "사용 중지" if doc.get("disabled") else "품목 등록"
    elif type(state) is not int or state not in (0, 1, 2):
        label = "상태 미확인"
    elif state == 2:
        label = "취소"
    elif state == 0:
        label = "제출 전"
        due = _due(team, doc)
    else:
        label = STATUSES.get(doc.get("status"), "제출됨")
        if team in OPEN and (evidence := _evidence(team, 1, doc)):
            label = evidence[0]
            due = _due(team, doc)
    return {"number":doc["name"], "team":team, "status":label,
            "due":due.isoformat() if due else "", "late":bool(due and due < today),
            "tasks":[], "modified":str(doc.get("modified") or "")[:10]}


def attach_tasks(erp, index, today):
    # Filter by the readable roots. Check both the ToDo and its exact reference type.
    names = sorted({name for _, name in index})
    if not names:
        return False
    limited = False
    for start in range(0, len(names), 5):
        filters = [["status","=","Open"], ["reference_name","in",names[start:start+5]]]
        keys = erp.get_list("ToDo", fields=["name"], filters=filters, limit=9, recent=True)
        limited |= len(keys) > 8
        for entry in keys[:8]:
            task, denied = read(erp, "ToDo", entry.get("name"))
            limited |= denied or not task
            if not task or task.get("status") != "Open":
                continue
            row = index.get((task.get("reference_type"),task.get("reference_name")))
            if not row or task.get("reference_name") not in names[start:start+5]:
                continue
            uid = task.get("allocated_to")
            handoff = isinstance(uid,str) and uid.strip() and _sender(task,uid)
            due = task_due(task.get("date"))
            row["tasks"].append({"label":"인계 대기" if handoff else "배정 미완료",
                                 "due":due or "", "late":bool(due and due < today.isoformat())})
    return limited


def overview(request, offset=0, query=""):
    erp = request.erp
    today = date.today()
    groups, index = [], {}
    filters = [["name","like","%"+query+"%"]] if query else []
    for team in ORDER:
        kind = ROOTS[team]
        group = {"team":team, "title":GUIDE[team][0], "rows":[], "more":False, "notice":""}
        groups.append(group)
        try:
            keys = erp.get_list(kind, fields=["name"], filters=filters, limit=PAGE+1, start=offset, recent=True)
            group["more"] = len(keys) > PAGE
            for key in keys[:PAGE]:
                doc, denied = read(erp, kind, key.get("name"))
                if denied or not doc:
                    group["notice"] = "일부 열람 제한 또는 미확인"
                    continue
                row = describe(team, doc, today)
                group["rows"].append(row)
                index[kind,doc["name"]] = row
        except ERPSessionExpired:
            raise
        except ERPPermissionError:
            group["notice"] = "조회 제한"
        except (ERPError, KeyError, httpx.HTTPError):
            group["notice"] = "조회 실패"
    try:
        limited = attach_tasks(erp, index, today)
    except ERPSessionExpired:
        raise
    except (ERPError, KeyError, httpx.HTTPError):
        limited = True
    late = sum(row["late"] or any(t["late"] for t in row["tasks"]) for row in index.values())
    record(request, "전체 흐름 조회", f"{len(index)}건")
    return {"groups":groups, "tasks_limited":limited, "today":today.isoformat(), "offset":offset,
            "size":PAGE, "count":len(index), "late":late, "query":query}


@api_view(["GET"])
@employee_view
def summary(request):
    offset = request.query_params.get("offset","0")
    if not offset.isdecimal() or len(offset)>8:
        raise ValidationError("조회 위치를 확인하세요.")
    return Response(overview(request, int(offset), request.query_params.get("q","").strip()[:100]))
