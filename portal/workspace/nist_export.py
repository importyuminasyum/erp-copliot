"""Create an immutable, source-checked payload. No ERP writes here."""
import json
from django.core.management import call_command
from quality.models import InspectionGroup, InspectionMeasurement, ProcessFile
from . import nist_case, nist_schema as ns


def values(row, fields):
    return {k:int(getattr(row,k)) if k in ns.NUMERIC else getattr(row,k) for k in fields}


def payload():
    from quality.management.commands.load_nist import FIXTURE
    import gzip
    call_command("load_nist")
    # Reject any locally edited snapshot, including changes that preserve totals.
    fixture = json.loads(gzip.decompress(FIXTURE.read_bytes())) + json.loads(FIXTURE.with_name("processes.json").read_text(encoding="utf-8"))
    for model in (InspectionGroup,InspectionMeasurement,ProcessFile):
        actual = {r.pop("id"):r for r in model.objects.values()}
        for entry in fixture:
            if entry["model"]!=model._meta.label_lower:
                continue
            fields = entry["fields"].copy()
            if "group" in fields:
                fields["group_id"]=fields.pop("group")
            for key in ns.INTEGER.intersection(fields):
                fields[key]=int(fields[key])
            if actual.pop(entry["pk"])!=fields:
                raise ValueError(f"Modified source: {model.__name__} {entry['pk']}")
        if actual:
            raise ValueError("Unexpected source records")
    product = nist_case.template()
    chain = product["chain"]
    items = [dict(item_code=code, item_name=title+" (가상)", stock_uom="Nos",item_group=group,
                  is_stock_item=0,is_purchase_item=0,is_sales_item=0,description="Copilot NIST demo v1 - simulated")
             for code,title,group in [(product["code"],product["name"],"Products"),
             *((p["code"],p["part"],"Raw Material") for p in chain["components"])]]
    docs=[]
    def reference(part):
        return dict(reference_item="SIM-"+part.upper(), dataset_id=ns.VERSION,
                    relation_note="Reference by part family only. No verified LOT or serial mapping.")
    for group in InspectionGroup.objects.prefetch_related("measurements").order_by("id"):
        lines=sorted(group.measurements.all(),key=lambda x:x.pk)
        assert len({r.part for r in lines})==1
        docs.append(dict(doctype=ns.GROUP,record_code=f"NIST-QIF-{group.pk:04}",row_id=group.pk,
                         origin=ns.SOURCE, **values(group,ns.GROUP_FIELDS),**reference(lines[0].part),
                         readings=[dict(row_id=r.pk,**values(r,ns.READING_FIELDS)) for r in lines]))
    for row in ProcessFile.objects.order_by("id"):
        docs.append(dict(doctype=ns.PROCESS,record_code=f"NIST-MT-{row.pk:04}",row_id=row.pk,
                         origin=ns.FILES, **values(row,ns.PROCESS_FIELDS),**reference(row.part_type)))
    steps=[]
    for d in product["documents"]:
        if d["origin"]!="simulated":
            continue
        links={"refs":d["refs"],"parents":[e["source"] for e in chain["edges"]
                                          if e["target"]==d["id"] and e["basis"]=="simulated"]}
        steps.append(dict(stage_name=d["stage"], doc_no=d["number"], doc_label=d["label"],
                          step_state=d["status"],event_day=d["date"],part_family=d["part"],
                          step_title=d["title"],step_note=d["note"],origin=ns.DEMO,
                          links_json=json.dumps(links,ensure_ascii=False)))
    route = {k:chain[k] for k in ("stages","components","work","delivery","customer_id","references")}
    route["aliases"] = product["aliases"]
    docs.append(dict(doctype=ns.CASE,record_code=product["code"],dataset_id=ns.VERSION,
                     finished_item=product["code"],product_title=product["name"],customer_title=chain["customer"],
                     serial_code=chain["serial"],ecn_no=chain["ecn"],ecr_no=chain["ecr"],origin=ns.DEMO,
                     steps=steps,route_json=json.dumps(route,ensure_ascii=False)))
    return dict(schema=ns.schema(),children=[ns.STEP,ns.READING],roles=ns.ROLES,items=items,docs=docs,
                tag="ERP Copilot - NIST isolated demo v1",
                counts={ns.GROUP:118,ns.READING:4229,ns.PROCESS:60,ns.CASE:1,ns.STEP:17})
