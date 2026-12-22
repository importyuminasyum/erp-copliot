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


def parents(access, table, kind, code):
    hits = access.listing(table, [["item_code", "=", code]], kind)
    for name in dict.fromkeys(h.get("parent") for h in hits):
        doc = access.get(kind, name)
        if not doc or doc.get("name") != name:
            access.limited = True
        elif doc.get("docstatus") == 1:
            yield doc


def receipt(doc):
    return {"team": "영업", "number": doc["name"], "date": str(doc.get("posting_date") or "")[:10],
            "customer": doc.get("customer_name") or doc.get("customer") or ""}


def deliveries(access, code):
    for doc in parents(access, "Delivery Note Item", "Delivery Note", code):
        if submitted(doc):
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
    bundle = line.get("serial_and_batch_bundle")
    if not bundle:
        return set()
    data = access.get("Serial and Batch Bundle", bundle)
    if (not data or data.get("docstatus") != 1 or data.get("voucher_type") != kind
            or data.get("voucher_no") != doc["name"] or data.get("item_code") != line.get("item_code")
            or (data.get("voucher_detail_no") and data["voucher_detail_no"] != line.get("name"))):
        return set()
    return {r["serial_no"] for r in data.get("entries") or [] if r.get("serial_no")}


def build_paths(access, code):
    boms = defaultdict(list)
    for bom in parents(access, "BOM Item", "BOM", code):
        if any(r.get("item_code") == code and positive(r) for r in bom.get("items") or []):
            boms[bom.get("item")].append(bom["name"])

    for doc in parents(access, "Stock Entry Detail", "Stock Entry", code):
        if doc.get("purpose") != "Manufacture" or doc.get("status") == "Cancelled":
            continue
        lines = [r for r in doc.get("items") or [] if positive(r)]
        inputs = [r for r in lines if r.get("item_code") == code and r.get("s_warehouse")
                  and not r.get("t_warehouse") and not r.get("is_finished_item")]
        outputs = [r for r in lines if r.get("is_finished_item") == 1 and r.get("t_warehouse")]
        if not inputs or len(outputs) != 1:
            continue
        output = outputs[0]
        product = output.get("item_code")
        if product == code or not access.get("Item", product):
            continue
        parts = set()
        for line in inputs:
            parts.update(serials(access, "Stock Entry", doc, line))
        order = access.get("Work Order", doc["work_order"]) if doc.get("work_order") else None
        if not order or order.get("docstatus") != 1 or order.get("production_item") != product:
            order = {}
        source = doc.get("bom_no") or order.get("bom_no")
        options = boms[product]
        bom = source if source in options else ""
        reference = not source and len(options) == 1
        for serial in sorted(serials(access, "Stock Entry", doc, output)) or [""]:
            yield {"product": product, "serial": serial, "parts": sorted(parts), "entry": doc["name"],
                   "date": str(doc.get("posting_date") or "")[:10], "order": order.get("name", ""),
                   "bom": options[0] if reference else bom, "reference": reference, "delivery": None}


def chronological(path, note):
    try:
        return date.fromisoformat(path["date"]) <= date.fromisoformat(note["date"])
    except ValueError:
        return False


def component(access, code):
    if not access.get("Item", code):
        return []
    paths = list(build_paths(access, code))
    # A BOM describes possible use. Only the same submitted manufacture entry proves consumption.
    grouped = defaultdict(list)
    for path in paths:
        if path["serial"]:
            grouped[path["product"], path["serial"]].append(path)
    for product in {key[0] for key in grouped}:
        matches = defaultdict(dict)
        for doc, line in deliveries(access, product):
            for serial in serials(access, "Delivery Note", doc, line):
                matches[serial][doc["name"]] = receipt(doc)
        for serial, notes in matches.items():
            builds = grouped.get((product, serial), [])
            if len(builds) == len(notes) == 1:
                note = next(iter(notes.values()))
                if chronological(builds[0], note):
                    builds[0]["delivery"] = note
    return sorted(paths, key=lambda p: (p["date"], p["entry"], p["serial"]), reverse=True)
