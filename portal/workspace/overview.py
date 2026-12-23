"""Employee-wide document directory. Detail access is checked independently per record."""
import httpx
from django.utils import timezone
from rest_framework.decorators import api_view
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from app.erp import ERPError, ERPPermissionError, ERPSessionExpired
from app.flow.workcases import ROOTS, PAGE_SIZE
from app.flow.workcase_model import read, valid_number
from app.home_assignments import GUIDE, _due as task_due, _sender
from app.home_pending import OPEN, _due, _evidence
from .events import record
from .progress import classify, summarize
from .directory import directory, list_fields
from .views import employee_view

PAGE = 4
ORDER = ("설계", "구매", "품질", "생산", "영업")
STATUSES = {"Pending Approval":"승인 대기", "Awaiting Approval":"승인 대기", "Completed":"완료", "Closed":"마감", "Stopped":"중지", "Accepted":"합격",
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
    elif doc.get("workflow_state") in ("Pending Approval", "Awaiting Approval", "승인 대기"):
        label = "승인 대기"
        due = _due(team, doc)
    elif state == 0:
        label = "제출 전"
        due = _due(team, doc)
    else:
        label = STATUSES.get(doc.get("status"), "제출됨")
        if label == "승인 대기":
            due = _due(team, doc)
        elif team in OPEN and (evidence := _evidence(team, 1, doc)):
            label = evidence[0]
            due = _due(team, doc)
    return {"number":doc["name"], "team":team, "status":label,
            "due":due.isoformat() if due else "", "late":bool(due and due < today),
            "tasks":[], "modified":str(doc.get("modified") or "")[:10]}


def attach_tasks(erp, index, today, *, listing=None):
    # Filter by the readable roots. Check both the ToDo and its exact reference type.
    names = sorted({name for _, name in index})
    if not names:
        return False
    limited = False
    for start in range(0, len(names), 5):
        filters = [["status","=","Open"], ["reference_name","in",names[start:start+5]]]
        if listing:
            keys = listing("ToDo", filters)
        else:
            page = erp.get_list("ToDo", fields=["name"], filters=filters, limit=9, recent=True)
            limited |= len(page) > 8
            keys = page[:8]
        for entry in keys:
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


def employee_list(erp, kind, query, start, limit, *, filters=None, recent=True):
    if filters is None:
        filters = [["name","like","%"+query+"%"]] if query else []
    try:
        return erp.get_list(kind, fields=["name","modified","docstatus"], filters=filters,
                            limit=limit, start=start, recent=recent)
    except ERPPermissionError:
        # Some roles can list names but cannot request additional columns.
        return erp.get_list(kind, fields=["name"], filters=filters, limit=limit, start=start, recent=recent)


def department(erp, team, offset, size, query, today, shared, opened=None):
    kind = ROOTS[team]
    group = {"team":team, "title":GUIDE[team][0], "rows":[], "notice":""}
    catalog = {name:entry for (area,name),entry in shared.items()
               if area==team and query.casefold() in name.casefold()}
    # To select the first N distinct rows of a union, only the first N ERP keys are needed.
    start = 0 if catalog else offset
    skip = offset - start
    keys = []
    try:
        filters = None
        if team=="설계" and not query:
            from . import nist_case, nist_erp
            if nist_erp.active():
                # Reference-only Items are a single showcase journey. Do not
                # count four new design completions or displace delayed work.
                filters = [["name", "not in", nist_case.aliases()["code"]]]
        keys = employee_list(erp, kind, query, start, skip+size+1, filters=filters)
    except ERPSessionExpired:
        raise
    except ERPPermissionError:
        if not shared:
            group["notice"] = "공통 진행 목록이 연결되지 않았습니다."
    except (ERPError, KeyError, httpx.HTTPError):
        group["notice"] = "ERP 목록을 확인할 수 없습니다."
    live = {r["name"]:list_fields(team,r) for r in keys if valid_number(r.get("name"))}
    # Stable ordering within a department follows ERP modified desc, name asc.
    merged = {**catalog, **live}
    names = sorted(sorted(merged), key=lambda n:merged[n]["modified"] or catalog.get(n,{}).get("modified",""),
                   reverse=True)
    group["more"] = len(names) > skip+size
    for name in names[skip:skip+size]:
        doc = None
        if name in live:
            try:
                doc, _ = read(erp, kind, name)
            except ERPSessionExpired:
                raise
            except (ERPError, httpx.HTTPError):
                group["notice"] = "일부 문서의 열기 권한을 확인하지 못했습니다."
        if doc:
            # Optional per-request cache. Never serialize the full documents.
            if opened is not None:
                opened[kind,name] = doc
            row = describe(team, doc, today)
        else:
            brief = catalog.get(name,merged[name])
            if name in live and live[name]["modified"] > brief["modified"]:
                brief = live[name]
            due = brief["due"]
            row = {"team":team,"number":name,"status":brief["status"],"due":due,
                   "late":bool(due and due<today.isoformat()),"modified":brief["modified"][:10],"tasks":[]}
        row["can_open"] = bool(doc)
        group["rows"].append(row)
    return group


def listing(request, areas, offset, size, query, *, opened=None):
    today = timezone.localdate()
    from . import nist_erp
    shared, published, warning = directory()
    groups = [department(request.erp,team,offset,size,query,today,shared,opened) for team in areas]
    rows = [row for group in groups for row in group["rows"]]
    index = {(ROOTS[r["team"]],r["number"]):r for r in rows if r["can_open"]}
    try:
        limited = attach_tasks(request.erp, index, today)
    except ERPSessionExpired:
        raise
    except (ERPError, KeyError, httpx.HTTPError):
        limited = True
    for row in rows:
        shared_row = shared.get((row["team"],row["number"]),{})
        due = shared_row.get("handoff_due")
        if row["status"] == "승인 대기":
            row["approval_due"] = shared_row.get("approval_due") or ""
        if due and not any(t["label"]=="인계 대기" and t["due"]==due for t in row["tasks"]):
            row["tasks"].append({"label":"인계 대기", "due":due, "late":due<today.isoformat(), "shared":True})
        row["progress"] = classify(row, today)
    for group in groups:
        group["metrics"] = summarize(group["rows"])
    metrics = summarize(rows)
    return {"groups":groups, "nist_erp":nist_erp.active(), "tasks_limited":limited, "today":today.isoformat(), "offset":offset,
            "size":size, "count":len(rows), "open_count":len(index), "late":metrics["late"], "metrics":metrics, "query":query,
            "published":published, "warning":warning, "partial":bool(limited or any(g["notice"] or g["more"] for g in groups))}


def overview(request, offset=0, query=""):
    data = listing(request, ORDER, offset, PAGE, query)
    record(request, "전체 흐름 조회", f"{data['count']}건")
    return data


def parameters(request):
    offset = request.query_params.get("offset","0")
    if not offset.isdecimal() or len(offset)>8 or int(offset)>10000:
        raise ValidationError("조회 위치를 확인하세요.")
    return int(offset), request.query_params.get("q","").strip()[:100]


@api_view(["GET"])
@employee_view
def documents(request):
    team = request.query_params.get("team")
    if team not in ROOTS:
        raise ValidationError("부서를 확인하세요.")
    offset, query = parameters(request)
    result = listing(request, [team], offset, PAGE_SIZE, query)
    group = result["groups"][0]
    # Keep the historical shortcut list limited to documents that can actually open.
    result.update(numbers=[r["number"] for r in group["rows"] if r["can_open"]],
                  limited=result["count"]>result["open_count"], more=group["more"], page_size=PAGE_SIZE)
    return Response(result)


@api_view(["GET"])
@employee_view
def summary(request):
    return Response(overview(request,*parameters(request)))
