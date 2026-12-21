"""ERPNext 어댑터: ERPNext에서 LOT 관련 서류를 읽어 공통 facts로 만든다 (읽기만).

다른 ERP에 붙일 때는 이 파일처럼 collect()만 새로 만들면 된다.
ERPNext 서류 이름(DocType)과 칸 이름은 이 파일 안에만 있다.
"""
import io
import re
from urllib.parse import quote

import httpx

from ..erp import ERPClient, ERPError
from .. import settings
from .model import display_unit, quantity
from .engineering import REF, identity
from .release_log import read_log
from ..trace import build_impact

RESULT = {"Accepted": "합격", "Rejected": "불합격"}
# 공통 서류 종류가 ERPNext 어디에 올라가나 (화면에 보여 줄 메뉴 경로) — 부서마다 올리는 곳이 다르다는 걸 보이게
PLACES = {
    "material_request": "구매 › 구매 요청", "purchase_order": "구매 › 발주서", "receipt": "재고 › 입고",
    "inspection_attachment": "입고 검사 서류에 첨부",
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


def visible_deliveries(erp: ERPClient, impact: dict) -> list[dict]:
    """추적 리포트 중 현재 계정으로 전표를 대조할 수 있는 출하만 남긴다."""
    shipments = [n for n in impact["nodes"] if n.get("shipped")]
    names = sorted({n["shipped"]["delivery_note"] for n in shipments})
    if not names:
        return []
    try:
        docs = erp.get_list("Delivery Note", filters=[["name", "in", names]],
                            fields=["name", "posting_date", "customer", "docstatus", "is_return"], limit=len(names))
    except (KeyError, ERPError, httpx.HTTPError, PermissionError):
        docs = []
    visible = {d["name"]: d for d in docs if d["name"] in names
               and d.get("docstatus", 1) == 1 and not d.get("is_return")}
    allowed = set()
    for n in shipments:
        shipped = n["shipped"]
        doc = visible.get(shipped["delivery_note"])
        if not doc or doc.get("customer") != shipped["customer"]:
            n.pop("shipped")
            n["shipping_status"] = "restricted"
        else:
            allowed.add((n["id"], "customer:" + shipped["customer"]))
    customers = {target for _, target in allowed}
    impact["nodes"] = [n for n in impact["nodes"] if n["kind"] != "customer" or n["id"] in customers]
    impact["edges"] = [e for e in impact["edges"] if not e["target"].startswith("customer:")
                       or (e["source"], e["target"]) in allowed]
    impact["summary"].update(customers=len(customers), shipped=len(allowed))
    if len(allowed) < len(shipments):
        impact["summary"]["shipping_restricted"] = len(shipments) - len(allowed)
    return [visible[name] for name in sorted({n["shipped"]["delivery_note"] for n in shipments if n.get("shipped")})]


def _purchases(erp, lot, item, qis, optional, unsupported):
    """입고 행에서 시작해 발주·구매 요청의 실제 참조 행만 거슬러 올라간다."""
    def read(kind, doctype, filters, fields, parent=None):
        rows = optional(kind, lambda: erp.get_list(doctype, filters=filters, fields=fields, parent=parent,
                                                   limit=501), [])
        if len(rows) > 500:
            unsupported.append(kind)
            return []  # 일부 행만으로 전체 수량을 표시하지 않는다.
        return rows

    def document(doctype, header, rows, verb):
        qty, uom = quantity(rows)
        if qty is not None:
            value = f"{item} {qty:g}{display_unit(uom)} {verb}"
        else:
            value = f"{item} 단위·수량 확인 필요" if rows else None
        return {"number": header["name"], "date": header.get("posting_date") or header.get("transaction_date"),
                "status": STATUS.get(header.get("docstatus")), "url": _url(erp, doctype, header["name"]),
                "qty": qty, "uom": uom, "value": value, "rows": rows}

    def row_data(row, header):
        return {"number": row["parent"], "row_id": row.get("name"), "item_code": item, "lot": lot,
                "qty": row.get("qty"), "uom": row.get("uom"), "status": STATUS.get(header.get("docstatus"))}

    def resolve(rows, key, kind, doctype, extra):
        names = sorted({r[key + "_number"] for r in rows if r.get(key + "_number")})
        if not names:
            return {}
        headers = {h["name"]: h for h in read(kind, doctype, [["name", "in", names]],
                                               ["name", "transaction_date", "docstatus"])
                   if h["name"] in names and h.get("docstatus", 1) == 1}
        candidates = read(kind, doctype + " Item", [["parent", "in", sorted(headers)], ["item_code", "=", item]],
                          ["name", "parent", "item_code", "qty", "uom", *extra], doctype) if headers else []
        selected = {}
        for row in rows:
            name, ref = row.get(key + "_number"), row.get(key + "_row_id")
            if not name:
                continue
            matches = [r for r in candidates if r["parent"] == name and r.get("item_code", item) == item
                       and (not ref or ref == r.get("name"))]
            if name not in headers or len(matches) != 1:
                # 품목만 같고 행을 특정하지 못하면 다른 요청으로 이어 붙이지 않는다.
                unsupported.append(kind)
                row[key + "_number"] = row[key + "_row_id"] = None
                row[key + "_restricted"] = True
                continue
            match = matches[0]
            row[key + "_row_id"] = match.get("name")
            linked = row_data(match, headers[name])
            if extra:
                linked.update(request_number=match.get("material_request"),
                              request_row_id=match.get("material_request_item"))
            selected.setdefault(name, {})[match.get("name")] = linked
        return {name: document(doctype, headers[name], list(lines.values()), "발주" if key == "order" else "요청")
                for name, lines in selected.items()}

    items = read("receipt", "Purchase Receipt Item", [["batch_no", "=", lot], ["item_code", "=", item]],
                 ["name", "parent", "item_code", "batch_no", "purchase_order", "purchase_order_item", "qty", "uom"],
                 "Purchase Receipt")
    items = [r for r in items if r.get("batch_no", lot) == lot and r.get("item_code", item) == item]
    names = {r["parent"] for r in items} | {q["reference_name"] for q in qis
            if q.get("reference_type") == "Purchase Receipt" and q.get("reference_name")}
    headers = read("receipt", "Purchase Receipt", [["name", "in", sorted(names)]],
                   ["name", "posting_date", "supplier", "docstatus", "is_return"]) if names else []
    if names - {h["name"] for h in headers}:
        unsupported.append("receipt")
    receipts, excluded = [], []
    for h in headers:
        if h["name"] not in names:
            continue
        lines = [r for r in items if r["parent"] == h["name"]]
        if h.get("docstatus") != 1 or h.get("is_return"):
            for line in lines:
                row = row_data(line, h)
                if h.get("is_return"):
                    row["status"] = "반품"
                excluded.append(row)
            continue
        rows = [dict(row_data(r, h), order_number=r.get("purchase_order"),
                     order_row_id=r.get("purchase_order_item")) for r in lines]
        receipts.append(dict(document("Purchase Receipt", h, rows, "입고"), supplier=h.get("supplier")))
    orders = resolve([r for d in receipts for r in d["rows"]], "order", "purchase_order", "Purchase Order",
                     ["material_request", "material_request_item"])
    requests = resolve([r for d in orders.values() for r in d["rows"]], "request", "material_request",
                       "Material Request", [])
    for documents, key, lookup in ((orders.values(), "request", requests), (receipts, "order", orders)):
        for doc in documents:
            refs = dict.fromkeys(r[key + "_number"] for r in doc["rows"] if r.get(key + "_number"))
            linked = [lookup[ref] for ref in refs]
            doc[key + "s"] = linked
            doc[key] = linked[0] if len(linked) == 1 else None
    return receipts, excluded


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
    qis = optional("incoming_inspection", lambda: erp.get_list(
        "Quality Inspection", filters=[["batch_no", "=", lot], ["docstatus", "=", 1],
                                       ["item_code", "=", item], ["inspection_type", "=", "Incoming"]],
        fields=["name", "report_date", "status", "reference_type", "reference_name", "quality_inspection_template"],
        limit=501), [])
    if len(qis) > 500:
        unsupported.append("incoming_inspection")
    files = optional("supplier_cert", lambda: erp.get_list(
        "File", filters=[["attached_to_doctype", "=", "Quality Inspection"],
                         ["attached_to_name", "in", [q["name"] for q in qis] or ["-"]]],
        fields=["file_name", "file_url", "attached_to_name"], limit=501), []) if qis else []
    if len(files) > 500:
        unsupported.append("supplier_cert")

    facts["receipts"], facts["excluded_receipts"] = _purchases(erp, lot, item, qis, optional, unsupported)
    pr_date = {p["number"]: p["date"] for p in facts["receipts"]}
    readings = optional("incoming_inspection", lambda: erp.get_list(
        "Quality Inspection Reading", parent="Quality Inspection", filters=[["parent", "in", [q["name"] for q in qis] or ["-"]]],
        fields=["parent", "specification", "reading_1", "max_value"], limit=500), [])
    reading_of = {}
    for r in readings:
        # 필드 권한으로 일부 칸만 내려올 수 있다. 확인 가능한 검사와 측정값은 유지한다.
        if not r.get("parent") or not r.get("specification") or r.get("reading_1") in (None, ""):
            unsupported.append("incoming_inspection")
            continue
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
                  for f in files if f.get("attached_to_name") == q["name"] and f.get("file_name")],
        "standard": ({"number": q["quality_inspection_template"],
                      "url": _url(erp, "Quality Inspection Template", q["quality_inspection_template"])}
                     if q.get("quality_inspection_template") in standards else None),
    } for q in qis]

    # 생산·출하: 추적 리포트 (지금 영향 분석과 같은 결과)
    impact = build_impact(erp.trace_forward(item, lot), lot, item)
    facts["impact"] = impact
    units = [n for n in impact["nodes"] if n["kind"] == "unit"]
    se_names = sorted({n["made_by"] for n in units if n.get("made_by")})
    ses = optional("production", lambda: erp.get_list(
        "Stock Entry", filters=[["name", "in", se_names]], fields=["name", "posting_date", "work_order"],
        limit=len(se_names)), []) if se_names else []
    if settings.PRODUCTION or "production" in unsupported:
        visible_entries = {s["name"] for s in ses}
        for unit in units:
            if unit.get("made_by") and unit["made_by"] not in visible_entries:
                unsupported.append("production")
                unit.pop("made_by", None)
    wo_names = sorted({s["work_order"] for s in ses if s.get("work_order")})
    wos = {w["name"]: w for w in optional("work_order", lambda: erp.get_list(
        "Work Order", filters=[["name", "in", wo_names]], fields=["name", "planned_start_date", "sales_order", "qty", "production_item"],
        limit=len(wo_names)), [])} if wo_names else {}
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

    dns = visible_deliveries(erp, impact)
    if impact["summary"].get("shipping_restricted"):
        unsupported.append("delivery")
    dn_names = [d["name"] for d in dns]
    dn_lines = optional("sales_order", lambda: erp.get_list(
        "Delivery Note Item", parent="Delivery Note", filters=[["parent", "in", dn_names]],
        fields=["parent", "item_code", "serial_no", "against_sales_order"], limit=501), []) if dn_names else []
    if len(dn_lines) > 500:
        unsupported.append("sales_order")
        dn_lines = []
    # 합포장한 전표에도 이 LOT와 무관한 제품·수주가 함께 실릴 수 있다.
    refs = {name: set() for name in dn_names}
    missing_orders = set()
    for unit in units:
        if not unit.get("shipped"):
            continue
        dn = unit["shipped"]["delivery_note"]
        matched = [row for row in dn_lines if row["parent"] == dn
                   and row.get("item_code", unit["item_code"]) == unit["item_code"]]
        exact = [row for row in matched if unit["label"] in (row.get("serial_no") or "").splitlines()]
        rows = exact or [row for row in matched if not row.get("serial_no")]
        row_orders = {row.get("against_sales_order") for row in rows}
        if len(row_orders) > 1 or not rows:
            unsupported.append("sales_order")
        elif None in row_orders or "" in row_orders:
            missing_orders.add(dn)
        else:
            refs[dn].update(row_orders)
    so_names = sorted({name for group in refs.values() for name in group})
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
    orders = {}
    for name in so_names:
        if name not in so_date:
            continue
        order_files = [{"name": f["file_name"], "url": _file_url(erp, f.get("file_url"))}
                       for f in so_files if f.get("attached_to_name") == name and f.get("file_name")]
        lines = [line for line in so_lines if line["parent"] == name]
        for file in order_files:
            if (identity(file["name"]) or "").startswith("ECR-"):
                file["kind"] = "engineering_request"
                codes = {line["item_code"] for line in lines}
                if len(codes) == 1:
                    file["item_code"] = next(iter(codes))
        orders[name] = {"number": name, "url": _url(erp, "Sales Order", name), "date": so_date[name],
                        "files": order_files,
                        "value": ", ".join(f"{r['item_code']} {r.get('qty') or 0:g}대 주문" for r in lines) or None}
    facts["deliveries"] = {}
    for delivery in dns:
        name = delivery["name"]
        linked = [orders[k] for k in sorted(refs[name]) if k in orders]
        facts["deliveries"][name] = {
            "date": delivery.get("posting_date"), "customer": delivery.get("customer"),
            "url": _url(erp, "Delivery Note", name), "orders": linked, "missing_order": name in missing_orders,
            "order": linked[0] if len(linked) == 1 else None,
        }

    # 서비스: 출하된 시리얼의 고객 클레임
    serials = sorted(n["label"] for n in units if n.get("shipped"))
    claims = optional("customer_claim", lambda: erp.get_list(
        "Warranty Claim", filters=[["serial_no", "in", serials or ["-"]]],
        fields=["name", "complaint_date", "serial_no", "customer", "status", "complaint"], limit=100), [])
    facts["claims"] = [{"number": c["name"], "date": c.get("complaint_date"), "serial": c.get("serial_no"),
                        "customer": c.get("customer"), "status": c.get("status"), "value": c.get("complaint"),
                        "url": _url(erp, "Warranty Claim", c["name"])} for c in claims if c.get("serial_no") in serials]

    # 서비스: 현장 점검 (점검 줄의 시리얼, 이전 서류 = 고객 클레임)
    vlines = optional("maintenance_visit", lambda: erp.get_list(
        "Maintenance Visit Purpose", parent="Maintenance Visit", filters=[["serial_no", "in", serials or ["-"]]],
        fields=["parent", "serial_no", "prevdoc_doctype", "prevdoc_docname", "work_done"], limit=100), [])
    vlines = [v for v in vlines if v.get("serial_no") in serials]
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
    facts["design_files"] = design
    facts["places"] = PLACES
    facts["unsupported"] = list(dict.fromkeys(unsupported))  # 같은 종류를 여러 번 물었을 때 한 번만
    return facts
