"""Executed with the dedicated bench Python by publish_nist.py. No site credentials in payload."""
import json
import sys
import copy
import frappe

data = json.load(sys.stdin)
frappe.init(site="frontend", sites_path="sites")
frappe.connect()
try:
    if not frappe.conf.mute_emails or not frappe.conf.pause_scheduler or "erpnext" not in frappe.get_installed_apps():
        raise RuntimeError("Expected the isolated, mail-disabled demonstration site")
    for role in data["roles"]:
        if not frappe.db.exists("Role", role):
            raise RuntimeError("Missing showcase role: "+role)
    # Frappe defaults several DocPerm flags (including writes) to true.
    flags = [f.fieldname for f in frappe.get_meta("DocPerm").fields if f.fieldtype=="Check"]
    read_only = {key:int(key=="read") for key in flags}
    def verify_roles(meta):
        if (sorted(p.role for p in meta.permissions)!=sorted(data["roles"])
                or any(p.permlevel or p.if_owner for p in meta.permissions)
                or frappe.db.count("Custom DocPerm", {"parent":meta.name})):
            raise RuntimeError("Unexpected permission configuration: "+meta.name)

    def restricted(meta):
        return all(all(int(p.get(key) or 0)==v for key,v in read_only.items()) for p in meta.permissions)

    # Schema creation may commit DDL. Preflight every existing name before any inserts.
    for dt, fields in data["schema"].items():
        if frappe.db.exists("DocType",dt):
            meta = frappe.get_doc("DocType", dt)
            actual = [(f.fieldname, f.fieldtype, f.options or "") for f in meta.fields]
            wanted = [(f["fieldname"], f["fieldtype"], f["options"] or "") for f in fields]
            if (not meta.custom or meta.description != data["tag"] or actual!=wanted
                    or bool(meta.istable)!=(dt in data["children"])):
                raise RuntimeError("DocType conflict: "+dt)
            if dt not in data["children"]:
                verify_roles(meta)
    for item in data["items"]:
        code=item["item_code"]
        if frappe.db.exists("Item", code):
            doc=frappe.get_doc("Item",code)
            if any(doc.get(k)!=v for k,v in item.items()):
                raise RuntimeError("Item conflict: "+code)
    for dt, fields in data["schema"].items():
        if not frappe.db.exists("DocType",dt):
            child = dt in data["children"]
            frappe.get_doc(dict(doctype="DocType", name=dt, module="Stock", custom=1,
                description=data["tag"], istable=int(child), autoname="" if child else "field:record_code",
                fields=fields, permissions=[] if child else [
                    {"role":role, **read_only} for role in data["roles"]
                ])).insert()
            frappe.clear_cache(doctype=dt)
        if dt not in data["children"]:
            meta = frappe.get_doc("DocType",dt)
            verify_roles(meta)
            if not restricted(meta):
                for rule in meta.permissions:
                    rule.update(read_only)
                meta.save()
                frappe.clear_cache(doctype=dt)
            actual_meta = frappe.get_doc("DocType",dt)
            verify_roles(actual_meta)
            if not restricted(actual_meta):
                raise RuntimeError("Expected read-only roles: "+dt)
    added = 0
    for item in data["items"]:
        if not frappe.db.exists("Item", item["item_code"]):
            frappe.get_doc(dict(doctype="Item", **item)).insert()
            added+=1
        saved = frappe.get_doc("Item",item["item_code"])
        if any(saved.get(k)!=v for k,v in item.items()):
            raise RuntimeError("Item mismatch: "+saved.name)

    def compare(doc, expected):
        for k,v in expected.items():
            value=doc.get(k)
            if isinstance(v,list):
                if len(value)!=len(v):
                    raise RuntimeError(f"Row count conflict {doc.name} {k}")
                for child,entry in zip(value,v):
                    compare(child,entry)
            elif str(value if value is not None else "") != str(v if v is not None else ""):
                raise RuntimeError(f"Value conflict {doc.name} {k}")

    for entry in data["docs"]:
        dt,key=entry["doctype"], entry["record_code"]
        if not frappe.db.exists(dt, key):
            frappe.get_doc(copy.deepcopy(entry)).insert()
            added+=1
        compare(frappe.get_doc(dt,key),entry)
    for dt,n in data["counts"].items():
        count=frappe.db.count(dt)
        if count!=n:
            raise RuntimeError(f"{dt} count mismatch {count} != {n}")
    frappe.db.commit()
    print("Verified",data["counts"],"new parent documents and items:",added)
except Exception:
    frappe.db.rollback()
    raise
finally:
    frappe.destroy()
