"""Read only the allowlisted fields needed for an ERP question."""
import re
import httpx
from django.utils import timezone

from app.erp import ERPError, ERPPermissionError, ERPSessionExpired
from app.flow.workcase_model import valid_number
from . import overview, progress
from .events import record
from .product_erp import Access, DIRECT, TABLES, STATUS
from .query_plan import SOURCES, STATES, TEAMS, remember

WINDOW = 24
ROOT = {kind:team for team,kind in TEAMS.items()}
MASTER = {"Customer":"customer_name", "Supplier":"supplier_name", "Warehouse":"warehouse_name",
          "Item":"item_name"}


def accept(row, state):
    if not state:
        return True
    p = row["progress"]
    if state in ("approval","handoff","approval_late","handoff_late"):
        return p[state]
    if state=="unreceived":
        return row["status"].startswith("입고")
    if state == "late":
        return p["days"] > 0
    if state in ("open","done"):
        return p["state"] == state
    return row["status"] == STATES[state][0]


def items(kind, doc):
    if kind in TABLES:
        return list(dict.fromkeys(r["item_code"] for r in doc.get("items") or []
                                  if valid_number(r.get("item_code"))))
    field = DIRECT[kind][2] if kind in DIRECT else "item_code"
    value = doc.get(field)
    return [value] if valid_number(value) else []


def facts(kind, doc, codes):
    fields = [doc.get(MASTER.get(kind,"")), doc.get("supplier_name") or doc.get("supplier"),
              doc.get("customer_name") or doc.get("customer"), doc.get("warehouse")]
    if kind=="Bin" and doc.get("actual_qty") is not None:
        fields.append(f"현재고 {doc['actual_qty']} {doc.get('stock_uom') or ''}".strip())
    elif kind=="Work Order" and doc.get("qty") is not None:
        fields.append(f"지시 수량 {doc['qty']} {doc.get('stock_uom') or ''}".strip())
    parts = codes[:4] if kind!="Bin" else []
    if len(codes)>4:
        parts.append(f"외 {len(codes)-4}개 품번")
    return " · ".join(dict.fromkeys([*parts, *(str(s) for s in fields if s)]))


def parents(access, plan, exact):
    """Limit ERP round trips, recheck child hits against readable parent rows."""
    kind, key = plan.kind, plan.key
    if key and not exact and kind in TABLES:
        child = TABLES[kind][2]
        hits = access.listing(child, [["item_code","=",key]], kind)
        seen = set()
        for i, hit in enumerate(hits):
            if i >= WINDOW:
                access.limited = True
                break
            name = hit.get("parent")
            if valid_number(name) and name not in seen:
                seen.add(name)
                doc = access.get(kind, name)
                if doc and key in items(kind, doc):
                    yield doc
        return
    filters = []
    if key:
        field = "name" if exact else (DIRECT[kind][2] if kind in DIRECT else "item_code")
        filters = [[field,"=",key]]
    try:
        names = access.erp.get_list(kind, fields=["name"], filters=filters, limit=WINDOW+1, start=0, recent=True)
    except ERPPermissionError:
        access.limited = True
        return
    access.limited |= len(names)>WINDOW
    for hit in names[:WINDOW]:
        doc = access.get(kind, hit.get("name"), listed=True)
        if doc and (not key or doc.get(field)==key):
            yield doc


def evidence(request, plan):
    kind, key = plan.kind, plan.key
    access = Access(request)
    today = timezone.localdate()
    prefix = SOURCES[kind].prefix
    exact = bool(key and (kind=="Item" or prefix and re.match("^(?:"+prefix+")-", key, re.I)))
    team = ROOT.get(kind)
    # Common progress rows may be listed without read access. Never use
    # restricted detail fields to establish an item, party or status match.
    directory = team and (not key or exact)
    rows = []
    warning = ""
    if directory:
        opened = {}
        data = overview.listing(request, [team], 0, WINDOW, key, opened=opened)
        group = data["groups"][0]
        access.limited |= data["partial"]
        warning = group["notice"]
        for row in group["rows"]:
            if key and row["number"] != key:
                continue
            doc = opened.get((kind,row["number"]))
            rows.append((row,doc))
    else:
        index = {}
        for doc in parents(access, plan, exact):
            if team:
                row = overview.describe(team,doc,today)
                index[kind,doc["name"]] = row
                public = access.shared.get((team,doc["name"]),{})
                if row["status"]=="승인 대기":
                    row["approval_due"]=public.get("approval_due","")
                if due:=public.get("handoff_due"):
                    row["tasks"].append({"label":"인계 대기","due":due,"late":due<today.isoformat()})
            else:
                raw = doc.get("status")
                status = STATUS.get(raw,raw) or {0:"제출 전",1:"제출됨",2:"취소"}.get(doc.get("docstatus"),"")
                if kind in MASTER:
                    status = "사용 중지" if doc.get("disabled") else "등록"
                row = {"number":doc["name"],"status":status,"modified":str(doc.get("modified") or "")[:10]}
            rows.append((row,doc))
        if index:
            try:
                access.limited |= overview.attach_tasks(request.erp,index,today)
            except ERPSessionExpired:
                raise
            except (ERPError, KeyError, httpx.HTTPError):
                access.limited = True

    found = []
    for row,doc in rows:
        if plan.subset is not None and row["number"] not in plan.subset:
            continue
        if team and not directory:
            row["progress"] = progress.classify(row,today)
        if plan.since and not plan.since <= row["modified"] <= plan.until:
            continue
        if not accept(row, plan.state):
            continue
        codes = items(kind,doc) if doc else []
        detail = facts(kind,doc,codes) if doc else ""
        if plan.term and plan.term.casefold() not in " ".join([row["number"],detail,*codes]).casefold():
            continue
        result = {k:row[k] for k in ("number","status","modified")}
        result.update(detail=detail, locked=not doc)
        if team:
            p = row["progress"]
            result.update(team=team,days=p["days"],action=p["action"],due=row["due"])
            if p["state"]!="open":
                result["action"]=""
        if kind == "Bin" and codes:
            result.update(item=codes[0],document="",stock=True)
        if doc and len(codes)==1 and (kind in DIRECT or kind in TABLES):
            result.update(item=codes[0],document=kind+":"+doc["name"])
        found.append(result)
    found.sort(key=lambda r:r["modified"],reverse=True)
    return found, warning or access.notice()


def answer(request, plan):
    label = SOURCES[plan.kind].label
    source = "ERPNext · "+label
    if plan.key and not valid_number(plan.key):
        return {"source":source,"text":"품번이나 문서 번호를 다시 입력하세요."}
    if plan.state=="unreceived" and plan.kind!="Purchase Order":
        return {"source":source,"text":"입고 대기 여부는 발주서에서 확인하세요.","query_choices":["미입고 발주서"]}
    if plan.state and plan.kind not in ROOT and plan.state not in ("draft","cancel","active"):
        return {"source":source,"text":f"{label}에서 이 상태를 판정할 수 없습니다. 상태 조건 없이 조회해 주세요."}
    filters = ["로컬 모델 분류" if plan.inferred else "", "이전 표시 결과 중" if plan.subset is not None else "",
               plan.key, STATES[plan.state][0] if plan.state else "", plan.term,
               f"수정일 {plan.since} ~ {plan.until}" if plan.since else "최근 수정순"]
    try:
        rows, warning = evidence(request,plan)
    except ERPSessionExpired:
        raise
    except (httpx.HTTPError, ERPError, KeyError):
        record(request,"ERP 문서 조회",label+" 조회 불가")
        return {"source":source,"text":"ERP 자료를 불러오지 못했습니다. 연결 상태와 열람 권한을 확인해 주세요."}
    visible=rows[:plan.limit]
    message = f"조회 범위에서 {len(rows)}건 확인" if rows else "현재 조회 범위에서 조건에 맞는 자료를 확인하지 못했습니다."
    if len(visible)<len(rows):
        message+=f" · {len(visible)}건 표시"
    if warning:
        message+="\n"+warning+f" (조회 후보 최대 {WINDOW}건)"
    if plan.kind=="Delivery Note" and rows:
        message+="\n출하 전표 목록입니다. 작성 중인 전표는 출하 근거가 아니며 고객 수령은 별도 확인이 필요합니다."
    record(request,"ERP 문서 조회",f"{label} {len(visible)}건")
    result={"source":source,"text":message,"query_filters":[f for f in filters if f],
            "erp_rows":visible,"query_context":remember(request,plan,visible)}
    codes={row.get("item") for row in visible}
    if len(codes)==1 and None not in codes:
        result["product_item"]=codes.pop()
    return result
