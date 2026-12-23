"""Read the showcase dataset via the signed-in employee, with no fixture fallback."""
import json
from collections import defaultdict

from django.conf import settings
from rest_framework.exceptions import APIException
from quality.models import InspectionGroup, InspectionMeasurement, ProcessFile
from . import nist_schema as ns
from .product_nist import serials


class Unavailable(APIException):
    status_code = 503
    default_detail = "ERPNext 실측 원본 또는 시연 연결을 확인할 수 없습니다. 권한과 등록 자료를 확인하세요."


def active():
    return settings.MODE=="showcase" and not settings.NIST_ONLY and settings.NIST_ERP


def require(condition):
    if not condition:
        raise Unavailable()


def pages(erp, kind, fields, parent=None):
    """Page under the employee's ERP permissions, including child-table parent checks."""
    seen = set()
    start = 0
    while True:
        batch = erp.get_list(kind,fields=["name",*fields],filters=[],parent=parent,start=start,limit=2000)
        if not batch:
            return
        for row in batch:
            require(row["name"] and row["name"] not in seen)
            seen.add(row["name"])
            yield row
        start += len(batch)


def index(rows):
    result = {}
    for row in rows:
        pk = row["row_id"]
        require(type(pk) is int and pk>0 and pk not in result)
        result[pk] = row
    return result


def check_index(model, records, fields):
    # Existing reviews and handoffs refer to local primary keys. Only use that
    # search index after checking every value and original key against ERP.
    require(len(records)==model.objects.count())
    for entry in model.objects.values("id", *fields).iterator():
        row = records[entry["id"]]
        for key in fields:
            local,remote = entry[key],row[key]
            if not (local==remote or (local is None and remote=="")):
                raise Unavailable(f"ERPNext 실측과 검색 색인이 다릅니다. {model._meta.verbose_name} #{entry['id']} · {key}")


def snapshot(request):
    if not active():
        return None
    if hasattr(request,"_nist_snapshot"):
        return request._nist_snapshot
    try:
        erp = request.erp
        meta = ["row_id","dataset_id","origin","reference_item"]
        groups = index(pages(erp,ns.GROUP,[*meta,*ns.GROUP_FIELDS]))
        processes = index(pages(erp,ns.PROCESS,[*meta,*ns.PROCESS_FIELDS]))
        require(len(groups)==118 and len(processes)==60)
        allowed = {g["name"]:pk for pk,g in groups.items()}
        values = index(pages(erp,ns.READING,["row_id","parent","parenttype","parentfield",*ns.READING_FIELDS],ns.GROUP))
        require(len(values)==4229)
        by_group = defaultdict(list)
        for pk,line in sorted(values.items()):
            require(line["parenttype"]==ns.GROUP and line["parentfield"]=="readings")
            line["group_id"] = allowed[line["parent"]]
            by_group[line["group_id"]].append(line)
        for pk,g in groups.items():
            require(g["name"]==f"NIST-QIF-{pk:04}" and g["origin"]==ns.SOURCE and g["dataset_id"]==ns.VERSION)
            lines = by_group[pk]
            require(lines and len(lines)==g["characteristic_count"] and
                    sum(v["characteristic_status"]=="FAIL" for v in lines)==g["failed_characteristics"])
            require(all(g["reference_item"]=="SIM-"+v["part"].upper() for v in lines))
        for pk,p in processes.items():
            require(p["name"]==f"NIST-MT-{pk:04}" and p["origin"]==ns.FILES and p["dataset_id"]==ns.VERSION
                    and p["inspection_join_state"]=="UNVERIFIED" and p["reference_item"]=="SIM-"+p["part_type"].upper())
        check_index(InspectionGroup,groups,ns.GROUP_FIELDS)
        check_index(InspectionMeasurement,values,[*ns.READING_FIELDS,"group_id"])
        check_index(ProcessFile,processes,ns.PROCESS_FIELDS)
        request._nist_snapshot = (groups,by_group,processes)
        return request._nist_snapshot
    except (KeyError,TypeError,ValueError,AttributeError) as exc:
        raise Unavailable() from exc


def evidence(request, part):
    groups,lines,files = snapshot(request)
    for pk,g in sorted(groups.items(),key=lambda pair:(pair[1]["source_file"],pair[0])):
        data = lines[pk]
        if data[0]["part"]!=part:
            continue
        units = serials(g["serial_numbers"] or "")
        parts = list(dict.fromkeys(r["measured_value"] for r in data
                                  if r["characteristic_name"]=="Part Number" and r["measured_value"]))
        yield dict(id="qif:"+g["group_key"],origin="nist",part=part,erp_id=g["name"],
                   stage="초도 검사" if g["source_file"].startswith("FAIR/") else "입고 검사",
                   label="QIF",number=g["inspection_group_id"],title="검사 그룹 "+g["inspection_group_id"],
                   source=g["source_file"],status=g["inspection_status"],serial=units,group_id=pk,
                   count=len(data),failed=g["failed_characteristics"],flagged=sum(r["needs_check"] for r in data),
                   part_numbers=parts,refs=[["serial",s] for s in units]+[["part_number",s] for s in parts])
    for pk,p in sorted(files.items(),key=lambda pair:pair[1]["first_timestamp_in_file"]):
        if p["part_type"]==part:
            yield dict(id="mt:"+p["source_file"],origin="nist",part=part,erp_id=p["name"],
                       stage="가공 파일",label="MTConnect",number=p["source_file"],
                       title=p["machine"]+" · 파일 "+str(p["file_instance_number"]),
                       date=p["first_timestamp_in_file"],until=p["last_timestamp_in_file"],
                       events=p["event_count"],process=pk,refs=[])


def scenario(request):
    """One read-only ERP record owns the fictitious links, separate from measurements."""
    if hasattr(request,"_nist_case"):
        return request._nist_case
    from .nist_case import CODE, PARTS, STAGES, QIF, MT
    try:
        row = request.erp.get_doc(ns.CASE,CODE)
        require(row["name"]==CODE==row["finished_item"] and row["origin"]==ns.DEMO
                and row["dataset_id"]==ns.VERSION and row["doctype"]==ns.CASE)
        route = json.loads(row["route_json"])
        require(tuple(route["stages"])==STAGES and route["references"]==[QIF,MT])
        components = route["components"]
        require([c["part"] for c in components]==list(PARTS))
        docs,edges = [],[]
        ids = set()
        for s in row["steps"]:
            key = s["doc_no"]
            require(key and key not in ids and s["stage_name"] in STAGES and s["origin"]==ns.DEMO)
            links = json.loads(s["links_json"])
            for parent in links["parents"]:
                require(parent in ids)
                edges.append(dict(source=parent,target=key,basis="simulated",relation=s["doc_label"]))
            ids.add(key)
            docs.append(dict(id=key,number=key,origin="simulated",stage=s["stage_name"],label=s["doc_label"],
                             title=s["step_title"],status=s["step_state"],date=s["event_day"],
                             note=s["step_note"],part=s.get("part_family") or "",refs=links["refs"],erp_id=CODE))
        require(len(ids)==17)
        chain = dict(route,edges=edges,customer=row["customer_title"],serial=row["serial_code"],
                     ecr=row["ecr_no"],ecn=row["ecn_no"])
        aliases = chain.pop("aliases")
        aliases.update(ecn=[chain["ecn"]],ecr=[chain["ecr"]],serial=[chain["serial"]])
        require(all(chain[k] in ids for k in ("ecr","ecn","work","serial","delivery","customer_id")))
        require(docs[-1]["id"]==chain["customer_id"] and docs[-1]["title"]==chain["customer"])
        # Check continuity before claiming a path to a customer.
        by_id = {d["id"]:d for d in docs}
        connections = {(e["source"],e["target"]) for e in edges}
        def connected(*path):
            return all((start,end) in connections for start,end in zip(path,path[1:]))
        require(connected(chain["work"],chain["serial"],chain["delivery"],chain["customer_id"]))
        require(connected(chain["ecr"],chain["ecn"],"MAIL-SIM-001","BOM-SIM-001"))
        for c in components:
            require(connected("BOM-SIM-001","PO-SIM-"+c["part"].upper(),c["receipt"],c["inspection"],chain["work"]))
            require(["lot",c["lot"]] in by_id[c["receipt"]]["refs"])
            require(by_id[c["inspection"]]["part"]==by_id[c["receipt"]]["part"]==c["part"])
            require(c["code"]=="SIM-"+c["part"].upper() and c["origin"]=="simulated" and c["quantity"]==1)
            require(c["inspection"] in ids and c["receipt"] in ids and c["lot"] in aliases["lot"])
        request._nist_case = dict(id=CODE,name=row["product_title"],code=CODE,aliases=aliases,origin="simulated",
                                  dataset="nist-case",documents=docs,chain=chain,provider="ERPNext",
                                  erp_revision=row["modified"])
        return request._nist_case
    except (KeyError,TypeError,ValueError,AttributeError,IndexError) as exc:
        raise Unavailable() from exc
