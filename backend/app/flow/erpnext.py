"""ERPNext 어댑터: ERPNext에서 LOT 관련 서류를 읽어 공통 facts로 만든다 (읽기만).

다른 ERP에 붙일 때는 이 파일처럼 collect()만 새로 만들면 된다.
ERPNext 서류 이름(DocType)과 칸 이름은 이 파일 안에만 있다.
"""
import io
import re
from urllib.parse import quote

from ..erp import ERPClient
from .. import settings
from .engineering import REF, identity
from .release_log import read_log
from ..trace import build_impact

RESULT = {"Accepted": "합격", "Rejected": "불합격"}
# 공통 서류 종류가 ERPNext 어디에 올라가나 (화면에 보여 줄 메뉴 경로) — 부서마다 올리는 곳이 다르다는 걸 보이게
PLACES = {
    "material_request": "구매 › 구매 요청", "purchase_order": "구매 › 발주서", "receipt": "재고 › 입고",
    "supplier_cert": "입고 검사 서류에 첨부", "inspection_standard": "품질 › 검사 기준 템플릿",
    "incoming_inspection": "품질 › 품질 검사", "nonconformance": "품질 › 부적합", "corrective_action": "품질 › 품질 조치",
    "work_order": "제조 › 작업 지시", "production": "재고 › 재고 이동(생산)", "sales_order": "판매 › 수주",
    "customer_spec": "수주 서류에 첨부", "delivery": "재고 › 출하", "customer_claim": "지원 › 보증 클레임",
    "maintenance_visit": "지원 › 유지보수 방문", "drawing": "품목 서류에 첨부", "design_change": "BOM 서류에 첨부",
    "work_standard": "품목 또는 BOM 첨부", "engineering_request": "수주·품목·BOM 첨부",
    "recheck_report": "ERP 밖 (Copilot에 업로드)", "change_request": "Copilot 변경 요청",
}
STATUS = {0: "초안", 1: "제출", 2: "취소"}


def _url(erp: ERPClient, doctype: str, name: str) -> str:
    return f"{erp.url}/app/{doctype.lower().replace(' ', '-')}/{quote(name)}"


def _file_url(erp: ERPClient, file_url: str | None) -> str | None:
    return f"{erp.url}{file_url}" if file_url else None


# 문서 본문에서 찾을 ERPNext 서류 번호·LOT 모양 (설계 쪽엔 연결 칸이 없어 글자로만 이어짐)
NUMBER = re.compile(r"\b(?:[A-Z]{2,5}-[A-Z]{2,5}-\d{4}-\d{5}|QA-NC-\d{5}|R-\d{4}-\d{2})\b")


LOT_NO = re.compile(r"R-\d{4}-\d{2}")  # 이 가상 회사의 LOT 번호 모양


def _mentions(erp: ERPClient, file_url: str | None) -> list[str]:
    """첨부 PDF의 글자에서 서류 번호를 찾는다. 못 읽으면 빈 목록 (연결만 안 보일 뿐 화면은 그대로)."""
    if not file_url or not re.fullmatch(r"/(?:private/)?files/[^/\\?#]+\.pdf", file_url, re.I):
        return []
    try:
        from pypdf import PdfReader

        text = " ".join(p.extract_text() or "" for p in PdfReader(io.BytesIO(erp.get_file(file_url))).pages)
    except Exception:  # noqa: BLE001
        return []
    return sorted(set(NUMBER.findall(text)) | {n.upper() for n in REF.findall(text)})


def collect(erp: ERPClient, lot: str) -> dict:
    unsupported: list[str] = []

    def optional(kind: str, fn, default):
        """선택 서류: 이 ERP(또는 이 사이트)에 없으면 빈 값 + '조회할 수 없음'으로 표시."""
        try:
            return fn()
        except Exception:  # noqa: BLE001 - 서류 종류가 없거나 권한이 없을 때
            unsupported.append(kind)
            return default

    b = erp.get_doc("Batch", lot)
    item = b["item"]
    facts: dict = {"erp": "ERPNext",
                   "lot": {"id": lot, "item_code": item, "disabled": bool(b.get("disabled")), "qty": b.get("batch_qty")}}

    # 입고 검사 (LOT 칸)
    qis = erp.get_list("Quality Inspection", filters=[["batch_no", "=", lot], ["docstatus", "=", 1]],
                       fields=["name", "report_date", "status", "reference_type", "reference_name", "quality_inspection_template"],
                       limit=100)
    files = optional("supplier_cert", lambda: erp.get_list(
        "File", filters=[["attached_to_doctype", "=", "Quality Inspection"],
                         ["attached_to_name", "in", [q["name"] for q in qis] or ["-"]]],
        fields=["file_name", "file_url", "attached_to_name"], limit=100), [])

    # 입고: 품목 줄의 LOT 칸 + 입고 검사가 가리키는 입고
    lines = erp.get_list("Purchase Receipt Item", parent="Purchase Receipt", filters=[["batch_no", "=", lot]],
                         fields=["parent", "purchase_order", "qty"], limit=100)
    pr_names = sorted({l["parent"] for l in lines} |
                      {q["reference_name"] for q in qis if q.get("reference_type") == "Purchase Receipt"})
    prs = erp.get_list("Purchase Receipt", filters=[["name", "in", pr_names]],
                       fields=["name", "posting_date", "supplier", "docstatus"], limit=100) if pr_names else []
    po_of = {l["parent"]: l["purchase_order"] for l in lines if l.get("purchase_order")}
    po_names = sorted(set(po_of.values()))
    pos = {p["name"]: p for p in optional("purchase_order", lambda: erp.get_list(
        "Purchase Order", filters=[["name", "in", po_names]], fields=["name", "transaction_date"], limit=100), [])} if po_names else {}
    po_lines = optional("material_request", lambda: erp.get_list(
        "Purchase Order Item", parent="Purchase Order", filters=[["parent", "in", po_names]],
        fields=["parent", "material_request", "qty"], limit=500), []) if po_names else []
    mr_of = {l["parent"]: l["material_request"] for l in po_lines if l.get("material_request")}
    po_qty: dict[str, float] = {}
    for l in po_lines:
        po_qty[l["parent"]] = po_qty.get(l["parent"], 0) + (l.get("qty") or 0)
    mrs = {m["name"]: m for m in optional("material_request", lambda: erp.get_list(
        "Material Request", filters=[["name", "in", sorted(set(mr_of.values()))]],
        fields=["name", "transaction_date"], limit=100), [])} if mr_of else {}
    mr_qty: dict[str, float] = {}
    for l in optional("material_request", lambda: erp.get_list(
            "Material Request Item", parent="Material Request", filters=[["parent", "in", sorted(mrs) or ["-"]]],
            fields=["parent", "qty"], limit=500), []) if mrs else []:
        mr_qty[l["parent"]] = mr_qty.get(l["parent"], 0) + (l.get("qty") or 0)

    if set(po_names) - pos.keys():
        unsupported.append("purchase_order")
    if set(mr_of.values()) - mrs.keys():
        unsupported.append("material_request")

    def order(po: str) -> dict:
        mr = mr_of.get(po)
        return {"number": po, "date": (pos.get(po) or {}).get("transaction_date"), "url": _url(erp, "Purchase Order", po),
                "value": f"{item} {po_qty[po]:g}개 발주" if po in po_qty else None,
                "request": ({"number": mr, "date": (mrs.get(mr) or {}).get("transaction_date"),
                             "url": _url(erp, "Material Request", mr),
                             "value": f"{item} {mr_qty[mr]:g}개 요청" if mr in mr_qty else None} if mr in mrs else None)}
    facts["receipts"] = [{
        "number": p["name"], "date": p.get("posting_date"), "supplier": p.get("supplier"),
        "status": STATUS.get(p.get("docstatus")), "url": _url(erp, "Purchase Receipt", p["name"]),
        "order": order(po_of[p["name"]]) if po_of.get(p["name"]) in pos else None,
        "qty": sum(l.get("qty") or 0 for l in lines if l["parent"] == p["name"]),
        "value": (f"{item} {sum(l.get('qty') or 0 for l in lines if l['parent'] == p['name']):g}개 입고"
                  if any(l["parent"] == p["name"] for l in lines) else None),
    } for p in prs]
    pr_date = {p["name"]: p.get("posting_date") for p in prs}
    readings = optional("incoming_inspection", lambda: erp.get_list(
        "Quality Inspection Reading", parent="Quality Inspection", filters=[["parent", "in", [q["name"] for q in qis] or ["-"]]],
        fields=["parent", "specification", "reading_1", "max_value"], limit=500), [])
    reading_of = {}
    for r in readings:
        reading_of.setdefault(r["parent"], r)
    standards = {q["quality_inspection_template"] for q in qis if q.get("quality_inspection_template")}
    if settings.PRODUCTION and standards:
        allowed = optional("inspection_standard", lambda: erp.get_list("Quality Inspection Template",
            fields=["name"], filters=[["name","in",sorted(standards)]], limit=len(standards)), [])
        if standards - {r["name"] for r in allowed}:
            unsupported.append("inspection_standard")
        standards &= {r["name"] for r in allowed}
    facts["inspections"] = [{
        # 검사 서류의 날짜 칸엔 입력한 날이 들어가 있을 수 있어 입고일을 쓴다 (품질 이력 화면과 같은 기준)
        "number": q["name"], "date": pr_date.get(q.get("reference_name") or "") or q.get("report_date"),
        "result": RESULT.get(q.get("status"), q.get("status")),
        "value": (f"{reading_of[q['name']]['specification']} {reading_of[q['name']]['reading_1']}"
                  + (f" / 기준 {reading_of[q['name']]['max_value']:g} 이하" if reading_of[q['name']].get('max_value') else "")
                  if q["name"] in reading_of else None),
        "url": _url(erp, "Quality Inspection", q["name"]),
        "receipt": q.get("reference_name") if q.get("reference_type") == "Purchase Receipt" else None,
        "files": [{"name": f["file_name"], "url": _file_url(erp, f.get("file_url"))}
                  for f in files if f.get("attached_to_name") == q["name"]],
        "standard": ({"number": q["quality_inspection_template"],
                      "url": _url(erp, "Quality Inspection Template", q["quality_inspection_template"])}
                     if q.get("quality_inspection_template") in standards else None),
    } for q in qis]

    # 생산·출하: 추적 리포트 (지금 영향 분석과 같은 결과)
    impact = build_impact(erp.trace_forward(item, lot), lot, item)
    facts["impact"] = impact
    units = [n for n in impact["nodes"] if n["kind"] == "unit"]
    se_names = sorted({n["made_by"] for n in units if n.get("made_by")})
    ses = erp.get_list("Stock Entry", filters=[["name", "in", se_names]],
                       fields=["name", "posting_date", "work_order"], limit=500) if se_names else []
    if settings.PRODUCTION:
        visible_entries = {s["name"] for s in ses}
        for unit in units:
            if unit.get("made_by") and unit["made_by"] not in visible_entries:
                unsupported.append("production")
                unit.pop("made_by", None)
    wo_names = sorted({s["work_order"] for s in ses if s.get("work_order")})
    wos = {w["name"]: w for w in optional("work_order", lambda: erp.get_list(
        "Work Order", filters=[["name", "in", wo_names]], fields=["name", "planned_start_date", "sales_order", "qty", "production_item"],
        limit=100), [])} if wo_names else {}
    items = sorted({item, *(n["item_code"] for n in units)})
    facts["release_log"] = read_log(erp, items, wos)
    if set(wo_names) - wos.keys():
        unsupported.append("work_order")
    facts["productions"] = {s["name"]: {
        "date": s.get("posting_date"), "url": _url(erp, "Stock Entry", s["name"]),
        "order": ({"number": s["work_order"], "date": (wos.get(s["work_order"]) or {}).get("planned_start_date"),
                   "url": _url(erp, "Work Order", s["work_order"]),
                   "item_code": wos[s["work_order"]].get("production_item"),
                   "ecn": wos[s["work_order"]].get("_ecn"),
                   "sales_order": (wos.get(s["work_order"]) or {}).get("sales_order"),
                   "value": (f"{wos[s['work_order']].get('production_item')} {wos[s['work_order']].get('qty'):g}개 지시"
                             if s["work_order"] in wos and wos[s["work_order"]].get("qty") else None)}
                  if s.get("work_order") in wos else None),
    } for s in ses}

    dn_names = sorted({n["shipped"]["delivery_note"] for n in units if n.get("shipped")})
    dns = erp.get_list("Delivery Note", filters=[["name", "in", dn_names]],
                       fields=["name", "posting_date", "customer"], limit=100) if dn_names else []
    if settings.PRODUCTION:
        visible_delivery = {d["name"] for d in dns}
        for unit in units:
            if unit.get("shipped") and unit["shipped"]["delivery_note"] not in visible_delivery:
                unsupported.append("delivery")
                unit.pop("shipped", None)
        dn_names = sorted(visible_delivery)
        allowed_shipments = {(n["id"], "customer:" + n["shipped"]["customer"]) for n in units if n.get("shipped")}
        customers = {dest for _,dest in allowed_shipments}
        impact["nodes"] = [n for n in impact["nodes"] if n["kind"] != "customer" or n["id"] in customers]
        impact["edges"] = [e for e in impact["edges"] if not e["target"].startswith("customer:")
                           or (e["source"], e["target"]) in allowed_shipments]
        impact["summary"].update(customers=len(customers), shipped=sum(bool(n.get("shipped")) for n in units))
    dn_lines = erp.get_list("Delivery Note Item", parent="Delivery Note", filters=[["parent", "in", dn_names]],
                            fields=["parent", "against_sales_order"], limit=500) if dn_names else []
    so_of = {l["parent"]: l["against_sales_order"] for l in dn_lines if l.get("against_sales_order")}
    so_names = sorted(set(so_of.values()))
    so_files = optional("customer_spec", lambda: erp.get_list(
        "File", filters=[["attached_to_doctype", "=", "Sales Order"], ["attached_to_name", "in", so_names or ["-"]]],
        fields=["file_name", "file_url", "attached_to_name"], limit=100), []) if so_names else []
    so_lines = optional("sales_order", lambda: erp.get_list(
        "Sales Order Item", parent="Sales Order", filters=[["parent", "in", so_names or ["-"]]],
        fields=["parent", "item_code", "qty"], limit=500), []) if so_names else []
    so_date = {o["name"]: o.get("transaction_date") for o in optional("sales_order", lambda: erp.get_list(
        "Sales Order", filters=[["name", "in", so_names or ["-"]]], fields=["name", "transaction_date"], limit=100), [])} if so_names else {}
    if set(so_names) - so_date.keys():
        unsupported.extend(["sales_order", "customer_spec"])
    facts["deliveries"] = {d["name"]: {
        "date": d.get("posting_date"), "customer": d.get("customer"), "url": _url(erp, "Delivery Note", d["name"]),
        "order": ({"number": so_of[d["name"]], "url": _url(erp, "Sales Order", so_of[d["name"]]),
                   "date": so_date.get(so_of[d["name"]]),
                   "files": [{"name": f["file_name"], "url": _file_url(erp, f.get("file_url"))}
                             for f in so_files if f.get("attached_to_name") == so_of[d["name"]]],
                   "value": ", ".join(f"{l['item_code']} {l.get('qty') or 0:g}대 주문" for l in so_lines
                                      if l["parent"] == so_of[d["name"]]) or None}
                  if so_of.get(d["name"]) in so_date else None),
    } for d in dns}

    # 서비스: 출하된 시리얼의 고객 클레임
    serials = sorted(n["label"] for n in units if n.get("shipped"))
    claims = optional("customer_claim", lambda: erp.get_list(
        "Warranty Claim", filters=[["serial_no", "in", serials or ["-"]]],
        fields=["name", "complaint_date", "serial_no", "customer", "status", "complaint"], limit=100), [])
    facts["claims"] = [{"number": c["name"], "date": c.get("complaint_date"), "serial": c.get("serial_no"),
                        "customer": c.get("customer"), "status": c.get("status"), "value": c.get("complaint"),
                        "url": _url(erp, "Warranty Claim", c["name"])} for c in claims]

    # 서비스: 현장 점검 (점검 줄의 시리얼, 이전 서류 = 고객 클레임)
    vlines = optional("maintenance_visit", lambda: erp.get_list(
        "Maintenance Visit Purpose", parent="Maintenance Visit", filters=[["serial_no", "in", serials or ["-"]]],
        fields=["parent", "serial_no", "prevdoc_doctype", "prevdoc_docname", "work_done"], limit=100), [])
    vnames = sorted({v["parent"] for v in vlines})
    visits = {v["name"]: v for v in optional("maintenance_visit", lambda: erp.get_list(
        "Maintenance Visit", filters=[["name", "in", vnames]], fields=["name", "mntc_date", "completion_status"],
        limit=100), [])} if vnames else {}
    facts["visits"] = [{"number": v["parent"], "date": (visits.get(v["parent"]) or {}).get("mntc_date"),
                        "status": (visits.get(v["parent"]) or {}).get("completion_status"), "serial": v.get("serial_no"),
                        "claim": v.get("prevdoc_docname") if v.get("prevdoc_doctype") == "Warranty Claim" else None,
                        "value": v.get("work_done"),
                        "url": _url(erp, "Maintenance Visit", v["parent"])} for v in vlines if v["parent"] in visits]

    # 품질: 부적합 보고 — LOT 칸이 없어 제목 글자로만 찾는다 (LOT 또는 출하된 시리얼, 약한 연결)
    ncs: dict[str, dict] = {}
    for key in [lot, *serials]:
        for n in optional("nonconformance", lambda key=key: erp.get_list(
                "Non Conformance", filters=[["subject", "like", f"%{key}%"]],
                fields=["name", "creation", "status", "subject"], limit=100), []):
            ncs.setdefault(n["name"], n)
    facts["nonconformances"] = [{"number": n["name"], "date": n.get("creation"), "status": n.get("status"),
                                 "subject": n.get("subject"), "url": _url(erp, "Non Conformance", n["name"])}
                                for n in ncs.values()]

    # 품질: 시정 조치 — ERPNext 시정 조치에는 부적합 링크 칸이 없다. 해결 내용에 적힌 부적합 번호로만 찾는다
    cas: dict[str, dict] = {}
    for nc in ncs:
        for r in optional("corrective_action", lambda nc=nc: erp.get_list(
                "Quality Action Resolution", parent="Quality Action", filters=[["problem", "like", f"%{nc}%"]],
                fields=["parent", "problem"], limit=100), []):
            cas.setdefault(r["parent"], {"mentions": nc, "note": r.get("problem")})
    qa = {q["name"]: q for q in optional("corrective_action", lambda: erp.get_list(
        "Quality Action", filters=[["name", "in", sorted(cas)]], fields=["name", "date", "status"], limit=100), [])} if cas else {}
    facts["corrective_actions"] = [{"number": n, "date": (qa.get(n) or {}).get("date"), "status": (qa.get(n) or {}).get("status"),
                                    "url": _url(erp, "Quality Action", n), **c} for n, c in cas.items() if n in qa]

    # 문서 목록과 첨부 부모를 같은 ERP 계정으로 확인한다.
    visible_items = items
    if settings.PRODUCTION:
        visible_items = [r["name"] for r in optional("drawing", lambda: erp.get_list(
            "Item", filters=[["name","in",items]], fields=["name"],limit=len(items)), []) if r["name"] in items]
        if set(visible_items) != set(items):
            unsupported.append("drawing")
    boms = {b["name"]: b["item"] for b in optional("design_change", lambda: erp.get_list("BOM", filters=[["item", "in", items], ["is_default", "=", 1]],
                                                       fields=["name", "item"], limit=100), []) if b["item"] in items}
    design: list[dict] = []
    for doctype, names, kind in (("Item", visible_items, "drawing"), ("BOM", sorted(boms), "design_change")):
        for f in optional(kind, lambda doctype=doctype, names=names: erp.get_list(
                "File", filters=[["attached_to_doctype", "=", doctype], ["attached_to_name", "in", names or ["-"]]],
                fields=["file_name", "file_url", "attached_to_name"], limit=100), []):
            if f.get("attached_to_name") not in names or not f.get("file_name"):
                continue
            ref = identity(f["file_name"]) or ""
            category = ("engineering_request" if ref.startswith("ECR-") else
                        "design_change" if ref.startswith("ECN-") else
                        "work_standard" if re.search(r"작업.?표준|^WI-", f["file_name"], re.I) else kind)
            design.append({"kind": category, "name": f["file_name"], "url": _file_url(erp, f.get("file_url")),
                           "item_code": boms.get(f["attached_to_name"], f["attached_to_name"]),
                           "attached_to": f"{'품목' if doctype == 'Item' else 'BOM'} {f['attached_to_name']}",
                           "mentions": (m := _mentions(erp, f.get("file_url"))),
                           "lots": [x for x in m if LOT_NO.fullmatch(x)]})
    if set(cas) - qa.keys():
        unsupported.append("corrective_action")
    for delivery in facts["deliveries"].values():
        order = delivery.get("order")
        if not order:
            continue
        for file in order["files"]:
            if (identity(file["name"]) or "").startswith("ECR-"):
                file["kind"] = "engineering_request"
                codes = {l["item_code"] for l in so_lines if l["parent"] == order["number"]}
                if len(codes) == 1:
                    file["item_code"] = next(iter(codes))
    facts["design_files"] = design
    facts["places"] = PLACES
    facts["unsupported"] = list(dict.fromkeys(unsupported))  # 같은 종류를 여러 번 물었을 때 한 번만
    return facts
