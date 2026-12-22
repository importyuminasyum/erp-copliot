"""Read-only evidence shared by the agent and product history. No item-only joins to customers."""
from collections import defaultdict
from datetime import date
import re

from app.erp import ERPPermissionError, ERPSessionExpired


def positive(line):
    try:
        return float(line.get("qty")) > 0
    except (TypeError, ValueError, OverflowError):
        return False


def submitted(doc):
    return (doc and doc.get("docstatus") == 1 and doc.get("is_return") in (None, 0, "0", False)
            and doc.get("status") not in {"Draft", "Cancelled", "Return", "Return Issued", "Closed"})


def parents(access, table, kind, code, *, drafts=False):
    hits = access.listing(table, [["item_code", "=", code]], kind)
    for name in dict.fromkeys(h.get("parent") for h in hits):
        doc = access.get(kind, name)
        if not doc or doc.get("name") != name:
            access.limited = True
        elif doc.get("docstatus") == 1 or (drafts and doc.get("docstatus") == 0):
            yield doc


def receipt(doc):
    return {"team": "영업", "number": doc["name"], "date": str(doc.get("posting_date") or "")[:10],
            "customer": doc.get("customer_name") or doc.get("customer") or ""}


def deliveries(access, code, *, drafts=False):
    for doc in parents(access, "Delivery Note Item", "Delivery Note", code, drafts=drafts):
        if submitted(doc) or (drafts and doc.get("docstatus") == 0 and not doc.get("is_return")
                              and doc.get("status") in (None, "", "Draft")):
            for line in doc.get("items") or []:
                if line.get("item_code") == code and positive(line):
                    yield doc, line


def recent(access):
    """Limit document reads. Order in ERP before pagination, independently of last edit."""
    result = []
    try:
        rows = access.erp.get_list("Delivery Note", filters=[["docstatus", "=", 1], ["is_return", "=", 0]],
                                   fields=["name"], limit=20, start=0, posted=True)
        for row in rows:
            doc = access.get("Delivery Note", row.get("name"), listed=True)
            if not submitted(doc) or doc["name"] != row.get("name") or not doc.get("posting_date"):
                continue
            codes = dict.fromkeys(r.get("item_code") for r in doc.get("items") or [] if positive(r))
            for code in codes:
                if code and access.get("Item", code):
                    result.append(dict(receipt(doc), code=code))
                    if len(result) == 5:
                        return result
    except ERPSessionExpired:
        raise
    except (ERPPermissionError, KeyError):
        access.limited = True
    return result


def serials(access, kind, doc, line):
    raw = line.get("serial_no") or ""
    if raw.strip():
        return {v.strip() for v in re.split(r"[\r\n,]", raw) if v.strip()}
    return {r["serial_no"] for r in bundle_entries(access, kind, doc, line) if r.get("serial_no")}


def bundle_entries(access, kind, doc, line):
    bundle = line.get("serial_and_batch_bundle")
    if not bundle:
        return []
    data = access.get("Serial and Batch Bundle", bundle)
    if (not data or data.get("docstatus") != 1 or data.get("voucher_type") != kind
            or data.get("voucher_no") != doc["name"] or data.get("item_code") != line.get("item_code")
            or (data.get("voucher_detail_no") and data["voucher_detail_no"] != line.get("name"))):
        return []
    return data.get("entries") or []


def build_paths(access, code, *, finished=False, entries=None):
    boms = defaultdict(list)
    if finished:
        for bom in access.rows("BOM", [["item", "=", code]]):
            if bom.get("item") == code and bom.get("docstatus") == 1:
                boms[code].append(bom)
    else:
        for bom in parents(access, "BOM Item", "BOM", code):
            if any(r.get("item_code") == code and positive(r) for r in bom.get("items") or []):
                boms[bom.get("item")].append(bom)

    if entries is None:
        entries = parents(access, "Stock Entry Detail", "Stock Entry", code)
    for doc in entries:
        if doc.get("docstatus") != 1 or doc.get("purpose") != "Manufacture" or doc.get("status") == "Cancelled":
            continue
        lines = [r for r in doc.get("items") or [] if positive(r)]
        inputs = [r for r in lines if (finished or r.get("item_code") == code) and r.get("s_warehouse")
                  and not r.get("t_warehouse") and not r.get("is_finished_item")]
        outputs = [r for r in lines if r.get("is_finished_item") == 1 and r.get("t_warehouse")]
        if not inputs or len(outputs) != 1:
            continue
        output = outputs[0]
        product = output.get("item_code")
        if (product == code) != finished or not access.get("Item", product):
            continue
        parts = set()
        for line in inputs:
            parts.update(serials(access, "Stock Entry", doc, line))
        order = access.get("Work Order", doc["work_order"]) if doc.get("work_order") else None
        if not order or order.get("docstatus") != 1 or order.get("production_item") != product:
            order = {}
        source = doc.get("bom_no") or order.get("bom_no")
        components = sorted({r["item_code"] for r in inputs if r.get("item_code")})
        options = [b["name"] for b in boms[product] if not finished or
                   any(r.get("item_code") in components and positive(r) for r in b.get("items") or [])]
        bom = source if source in options else ""
        reference = not source and len(options) == 1
        for serial in sorted(serials(access, "Stock Entry", doc, output)) or [""]:
            yield {"tracking": code, "components": components, "product": product, "serial": serial, "parts": sorted(parts), "entry": doc["name"],
                   "date": str(doc.get("posting_date") or "")[:10], "order": order.get("name", ""),
                   "bom": options[0] if reference else bom, "reference": reference, "delivery": None}


def chronological(path, note):
    try:
        return date.fromisoformat(path["date"]) <= date.fromisoformat(note["date"])
    except ValueError:
        return False


def serial_record(access, path):
    serial = path["serial"]
    doc = access.get("Serial No", serial) if serial else None
    if (doc and doc.get("name") == serial and doc.get("item_code") == path["product"]
            and doc.get("serial_no", serial) == serial):
        return doc
    return {}


def hold_order(access, path, line):
    # Do not infer a sales order from its product, date or customer alone.
    if not line.get("against_sales_order") or not line.get("so_detail"):
        return None
    order = access.get("Sales Order", line["against_sales_order"])
    if (order and order.get("name") == line["against_sales_order"] and order.get("docstatus") == 1
            and order.get("status") == "On Hold"
            and any(row.get("name") == line["so_detail"] and row.get("item_code") == path["product"]
                    for row in order.get("items") or [])):
        return order
    return None


def pending(access, path, conflict, drafts, inspections, unassigned):
    serial = serial_record(access, path)
    state = serial.get("status")
    stage = "제조 완료"
    facts = [f"{path['date']} 제조 전표 {path['entry']}"]
    if state == "Active" and serial.get("warehouse"):
        stage = "창고 보관"
        facts.append(f"시리얼 대장 · {serial['warehouse']}")
    elif state in ("Delivered", "Consumed", "Inactive"):
        stage = {"Delivered":"대장상 출하", "Consumed":"후속 공정 투입", "Inactive":"시리얼 비활성"}[state]
        facts.append(f"시리얼 대장 · {stage}")

    gap = "열람 가능한 제출 출하 전표에 일치하는 품번·시리얼이 없습니다."
    reason = "출하 지연 사유 미확인"
    action = "영업에서 시리얼별 출하 지시와 전표 제출 여부를 확인하세요."
    if not path["serial"]:
        gap = "제조 전표의 완제품 시리얼을 확인할 수 없습니다."
        action = "생산에서 완제품 시리얼과 제조 전표를 대조하세요."
    elif conflict:
        gap = "제조·출하 전표가 중복되거나 날짜 순서를 검증할 수 없습니다."
        action = "생산과 영업에서 전표 중복과 기재 날짜를 대조하세요."
    elif state == "Delivered":
        action = "영업에서 시리얼 대장과 출하 전표의 불일치 및 열람 권한을 확인하세요."
    elif state == "Consumed":
        action = "생산에서 이 시리얼이 투입된 다음 조립품을 확인하세요."
    else:
        valid = [(doc, line) for doc, line in drafts if chronological(path, receipt(doc))]
        if len(valid) == 1:
            doc, line = valid[0]
            stage = "출하 전표 작성 중"
            facts.append(f"미제출 초안 · {doc['name']}")
            gap = "동일 시리얼의 출하 초안은 있지만 제출 전표는 확인되지 않습니다."
            action = "영업에서 출하 초안의 검토·제출 상태를 확인하세요."
            order = hold_order(access, path, line)
            if order:
                stage = "연결 수주 보류"
                reason = "수주 보류 · " + (order.get("hold_reason") or "보류 사유 미기재")
                facts.append(f"수주 · {order['name']}")
                action = "영업에서 수주 보류가 이 출하에 미친 영향과 해제 조건을 확인하세요."
        if not valid and any(chronological(path, note) for note in unassigned):
            gap += " 같은 품번의 초안은 시리얼이 비어 있어 이 제품과 연결하지 않았습니다."
            action = "영업에서 출하 지시와 초안의 대상 시리얼을 대조하고 전표 제출 여부를 확인하세요."
        if len(valid) > 1:
            gap = "동일 시리얼의 출하 초안이 여러 건입니다. 제출 내역은 확인되지 않습니다."
        if inspections:
            latest = max(inspections, key=lambda d: d.get("report_date") or "")
            if latest.get("status") == "Rejected" and chronological(path, {"date": latest.get("report_date") or ""}):
                facts.append(f"출하 검사 불합격 기록 · {latest['name']} (출하 보류 여부 별도 확인)")
                action = "품질에서 재검사와 출하 승인 기록을 확인하세요. " + action
    return {"stage": stage, "facts": facts, "gap": gap, "reason": reason, "action": action}


def reconcile(access, paths):
    grouped = defaultdict(list)
    for path in paths:
        grouped[path["product"], path["serial"]].append(path)
    for product in {key[0] for key in grouped}:
        matches, drafts, inspections = defaultdict(dict), defaultdict(list), defaultdict(list)
        unassigned = []
        for doc, line in deliveries(access, product, drafts=True):
            numbers = serials(access, "Delivery Note", doc, line)
            if doc["docstatus"] == 0 and not numbers and not line.get("serial_and_batch_bundle"):
                unassigned.append(receipt(doc))
            for serial in numbers:
                if doc["docstatus"] == 0:
                    drafts[serial].append((doc, line))
                else:
                    matches[serial][doc["name"]] = receipt(doc)
        unresolved = []
        for (item, serial), builds in grouped.items():
            if item != product:
                continue
            notes = matches[serial]
            if len(builds) == len(notes) == 1:
                note = next(iter(notes.values()))
                if chronological(builds[0], note):
                    builds[0]["delivery"] = note
                    continue
            unresolved.extend((p, len(builds) > 1 or bool(notes)) for p in builds)
        if unresolved:
            for doc in access.rows("Quality Inspection", [["item_code", "=", product], ["inspection_type", "=", "Outgoing"]]):
                if (doc.get("docstatus") == 1 and doc.get("item_code") == product
                        and doc.get("inspection_type") == "Outgoing" and doc.get("item_serial_no")):
                    inspections[doc["item_serial_no"]].append(doc)
        for path, conflict in unresolved:
            sn = path["serial"]
            path["progress"] = pending(access, path, conflict, drafts[sn], inspections[sn], unassigned)
    return sorted(paths, key=lambda p: (p["date"], p["entry"], p["serial"]), reverse=True)


def component(access, code, *, finished=False):
    if not access.get("Item", code):
        return []
    return reconcile(access, list(build_paths(access, code, finished=finished)))


def recent_pending(access):
    """Bound this overview to the latest 20 updated, submitted manufacturing records."""
    docs = defaultdict(list)
    used = set()
    try:
        rows = access.erp.get_list("Stock Entry", filters=[["purpose", "=", "Manufacture"], ["docstatus", "=", 1]],
                                   fields=["name"], limit=20, start=0, recent=True)
        for row in rows:
            doc = access.get("Stock Entry", row.get("name"), listed=True)
            if not doc or doc.get("docstatus") != 1 or doc.get("purpose") != "Manufacture":
                continue
            for line in doc.get("items") or []:
                if line.get("is_finished_item") == 1 and line.get("item_code"):
                    docs[line["item_code"]].append(doc)
                elif line.get("s_warehouse") and positive(line):
                    for sn in serials(access, "Stock Entry", doc, line):
                        used.add((line.get("item_code"), sn))
    except ERPSessionExpired:
        raise
    except (ERPPermissionError, KeyError):
        access.limited = True
    paths = [p for product, entries in docs.items()
             for p in build_paths(access, product, finished=True, entries=entries)
             if (product, p["serial"]) not in used and serial_record(access, p).get("status") != "Consumed"]
    return [p for p in reconcile(access, paths) if not p["delivery"]]
