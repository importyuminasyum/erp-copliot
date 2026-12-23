"""Read only the allowlisted fields needed for an ERP question."""
from dataclasses import replace
from datetime import date
from heapq import nsmallest
from itertools import islice
import re
import httpx
from django.utils import timezone

from app.erp import ERPError, ERPPermissionError, ERPSessionExpired
from app.flow.workcase_model import valid_number
from . import overview, progress, shipments
from .directory import list_fields
from .query_dates import basis, verified_day
from .events import record
from .product_erp import Access, DIRECT, TABLES, STATUS
from .query_plan import SOURCES, STATES, TEAMS, remember

ROOT = {kind:team for team,kind in TEAMS.items()}
MASTER = {"Customer":"customer_name", "Supplier":"supplier_name", "Warehouse":"warehouse_name",
          "Item":"item_name"}


def accept(row, state):
    if not state:
        return True
    p = row.get("progress", {})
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


def candidates(access, plan, team, exact):
    """Page stable IDs. Child matches are hints until the parent passes list and read checks."""
    kind, key = plan.kind, plan.key
    if key and not exact and kind in TABLES:
        seen = set()
        for line in access.listing(TABLES[kind][2], [["item_code","=",key]], kind):
            name = line.get("parent")
            if valid_number(name) and name not in seen:
                seen.add(name)
                yield name, None, False
        return

    filters = []
    if key:
        field = "name" if exact else (DIRECT[kind][2] if kind in DIRECT else "item_code")
        filters.append([field,"=",key])
    if plan.subset is not None:
        if not plan.subset:
            return
        filters.append(["name","in",list(plan.subset)])
    # Push down day ranges only for Date fields. Recheck the document under
    # the employee session, including when ERP disallows filtering that column.
    field = basis(plan)[1]
    # A live Delivery Note supersedes its snapshot even when its date changed.
    shared_shipments = team=="영업" and any("shipment" in b for b in access.shared.values())
    ranged = plan.since and field not in ("modified","actual_end_date") and not shared_shipments

    def fetch(start, size):
        nonlocal ranged
        def page(conditions):
            if team:
                return overview.employee_list(access.erp,kind,"",start,size,filters=conditions,recent=False)
            return access.erp.get_list(kind,fields=["name"],filters=conditions,limit=size,start=start)
        if ranged:
            try:
                return page(filters+[[field,"between",[plan.since,plan.until]]])
            except ERPSessionExpired:
                raise
            except ERPPermissionError:
                if start:
                    raise
                ranged = False
        return page(filters)

    public = {name:brief for (area,name),brief in access.shared.items()
              if area==team and (not key or exact and key==name)}
    for hit in access.listing(kind, filters, fetch=fetch):
        name = hit["name"]
        if not valid_number(name) or (exact and key!=name):
            continue
        brief = public.pop(name, None)
        if team and (not brief or str(hit.get("modified") or "") > brief["modified"]):
            brief = list_fields(team,hit)
        yield name, brief, True
    for name, brief in public.items():
        yield name, brief, None  # public index only, never attempt a read


def event_matches(plan, doc):
    if not plan.event:
        return True
    if plan.kind in ("Delivery Note","Purchase Receipt","Stock Entry"):
        return shipments.submitted(doc) and (not plan.manufacture or doc.get("purpose")=="Manufacture")
    return doc.get("docstatus")==1 and doc.get("status") not in ("Draft","Cancelled")


def summaries(access, plan, team, today):
    kind, key = plan.kind, plan.key
    prefix = SOURCES[kind].prefix
    exact = bool(key and (kind=="Item" or prefix and re.match("^(?:"+prefix+")-",key,re.I)))
    field = basis(plan)[1]
    for name, brief, listed in candidates(access,plan,team,exact):
        if plan.subset is not None and name not in plan.subset:
            continue
        doc = access.get(kind,name,listed=listed) if listed is not None else None
        access.cache.pop((kind,name),None)  # don't retain every ERP body for the whole request
        if doc:
            if not event_matches(plan,doc):
                continue
            codes = items(kind,doc)
            if plan.manufacture:
                codes = list(dict.fromkeys(line["item_code"] for line in doc.get("items") or []
                             if line.get("is_finished_item")==1 and line.get("t_warehouse")
                             and shipments.positive(line) and valid_number(line.get("item_code"))))
                if not codes:
                    continue
            if key and not exact and key not in codes:
                continue
            if kind=="BOM":
                if doc.get("docstatus")==2 and plan.state!="cancel":
                    continue
                if not codes or not access.get("Item",codes[0]):
                    continue
            stamp = verified_day(doc.get(field))
            detail = facts(kind,doc,codes)
            if plan.manufacture and valid_number(doc.get("work_order")):
                detail += " · 작업 지시 " + doc["work_order"]
            if team:
                row = overview.describe(team,doc,today)
            else:
                raw = doc.get("status")
                status = STATUS.get(raw,raw) or {0:"제출 전",1:"제출됨",2:"취소"}.get(doc.get("docstatus"),"")
                if kind in TABLES and doc.get("docstatus") in (0,2):
                    status = "제출 전" if doc["docstatus"]==0 else "취소"
                if kind in MASTER:
                    status = "사용 중지" if doc.get("disabled") else "등록"
                row = {"number":name,"status":status}
        elif team and brief and (not key or exact):
            # Only the operator's deliberately published shipment summary
            # can supply a business day without read access to a document.
            stamp,codes = brief.get("shipment",("",[]))
            if field=="modified":
                stamp = verified_day(brief["modified"])
            detail = " · ".join(codes)
            due = brief["due"]
            row = {"number":name,"status":brief["status"],"due":due,"tasks":[],
                   "late":bool(due and due<today.isoformat())}
        else:
            continue
        if (plan.event and not stamp) or (plan.since and not plan.since<=stamp<=plan.until):
            continue
        if plan.term and plan.term.casefold() not in " ".join([name,detail,*codes]).casefold():
            continue
        if not doc and stamp and kind=="Delivery Note":
            row["published"] = access.published
        row.update(date=stamp,detail=detail,locked=not doc)
        if kind=="Bin" and codes:
            row.update(item=codes[0],document="",stock=True)
        if doc and len(codes)==1 and (kind in DIRECT or kind in TABLES):
            row.update(item=codes[0],document=kind+":"+name)
        yield row


def classify(access, team, rows, today):
    if not team:
        return
    index = {(TEAMS[team],r["number"]):r for r in rows if not r["locked"]}
    try:
        partial = overview.attach_tasks(access.erp,index,today,listing=access.listing)
        access.limited |= partial
    except ERPSessionExpired:
        raise
    except (ERPError, KeyError, httpx.HTTPError):
        access.limited = True
    for row in rows:
        public = access.shared.get((team,row["number"]),{})
        if row["status"]=="승인 대기":
            row["approval_due"]=public.get("approval_due","")
        if due:=public.get("handoff_due"):
            row["tasks"].append({"label":"인계 대기","due":due,"late":due<today.isoformat()})
        p = row["progress"] = progress.classify(row,today)
        row.update(team=team, days=p["days"], action=p["action"] if p["state"]=="open" else "")


def sort_key(row):
    return (-date.fromisoformat(row["date"]).toordinal() if row["date"] else 0, row["number"])


def evidence(request, plan):
    access = Access(request)
    today = timezone.localdate()
    team = ROOT.get(plan.kind)
    total = remaining = 0
    cursor = tuple(plan.after) if plan.after else None

    def matches():
        nonlocal total, remaining
        source = summaries(access,plan,team,today)
        while batch:=list(islice(source,50)):
            if plan.state:
                classify(access,team,batch,today)
            for row in batch:
                if not accept(row,plan.state):
                    continue
                total += 1
                if not cursor or sort_key(row)>cursor:
                    remaining += 1
                    yield row

    visible = nsmallest(plan.limit,matches(),key=sort_key)
    if not plan.state:
        classify(access,team,visible,today)
    for row in visible:
        for field in ("progress","late","tasks","approval_due","modified"):
            row.pop(field,None)
    return visible,total,remaining-len(visible),access.notice()


def answer(request, plan):
    label = "생산 실적" if plan.manufacture else SOURCES[plan.kind].label
    day = basis(plan)[0]
    source = "ERPNext · "+label
    if plan.key and not valid_number(plan.key):
        return {"source":source,"text":"품번이나 문서 번호를 다시 입력하세요."}
    if plan.state=="unreceived" and plan.kind!="Purchase Order":
        return {"source":source,"text":"입고 대기 여부는 발주서에서 확인하세요.","query_choices":["미입고 발주서"]}
    if plan.state and plan.kind not in ROOT and plan.state not in ("draft","cancel","active"):
        return {"source":source,"text":f"{label}에서 이 상태를 판정할 수 없습니다. 상태 조건 없이 조회해 주세요."}
    filters = ["로컬 모델 분류" if plan.inferred else "", "이전 표시 결과 중" if plan.subset is not None else "",
               plan.key, STATES[plan.state][0] if plan.state else "", plan.term,
               "제출된 제조 전표 · 완제품 입고" if plan.manufacture else "제출 전표 기준" if plan.event else "",
               f"{day} {plan.since} ~ {plan.until}" if plan.since else f"{day} 최신순"]
    try:
        visible,total,more,warning = evidence(request,plan)
    except ERPSessionExpired:
        raise
    except (httpx.HTTPError, ERPError, KeyError):
        record(request,"ERP 문서 조회",label+" 조회 불가")
        return {"source":source,"text":"ERP 자료를 불러오지 못했습니다. 연결 상태와 열람 권한을 확인해 주세요."}
    message = f"조회 범위에서 {total}건 확인" if total else "현재 조회 범위에서 조건에 맞는 자료를 확인하지 못했습니다."
    if visible and len(visible)<total:
        last = total-more
        span = str(last) if len(visible)==1 else f"{last-len(visible)+1}~{last}"
        message += f" · {span}번째 표시"
    if plan.after and not visible:
        message = "현재 조회 범위에서 더 표시할 자료가 없습니다."
    if warning:
        message+="\n"+warning
    if plan.kind=="Delivery Note" and visible:
        message+="\n" + ("" if plan.event else "작성 중인 전표는 출하 근거가 아닙니다. ") + "고객 수령 여부는 별도 확인이 필요합니다."
        if published := next((row["published"] for row in visible if row.get("published")), ""):
            message+=f"\n목록만 표시된 출하 건은 {published} 기준 공개 자료입니다. 고객명은 원본 열람 권한이 필요합니다."
    record(request,"ERP 문서 조회",f"{label} {len(visible)}건")
    next_plan = replace(plan,after=sort_key(visible[-1]) if more else None)
    result={"source":source,"text":message,"query_filters":[f for f in filters if f],
            "erp_rows":visible,"query_context":remember(request,next_plan,visible),
            "date_label":day,"query_total":total,"query_more":min(plan.limit,more)}
    if plan.kind=="BOM":
        # The general query engine handles pagination and date constraints.
        # Preserve the existing BOM links and item-specific follow-up contract.
        catalog = [dict(kind="BOM", title=r["number"], item=r["item"], open=True,
                        status=r["status"], document=r["document"], date=r["date"]) for r in visible]
        result.pop("erp_rows")
        result.update(source="ERPNext · BOM 목록", bom_list=True, catalog=catalog)
        if not catalog and not plan.after:
            result["text"] = "현재 계정과 조회 조건으로 열 수 있는 BOM이 없습니다."
            if warning:
                result["text"] += "\n" + warning
            result["query_choices"] = ["품목 목록", "설계팀 자료 리스트"]
        return result
    codes={row.get("item") for row in visible}
    if len(codes)==1 and None not in codes:
        result["product_item"]=codes.pop()
    return result
