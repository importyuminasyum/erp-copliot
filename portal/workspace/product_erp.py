"""Product lookup uses only the signed-in ERP client. All caches are request local."""
from collections import defaultdict
import json
import os
import re
from urllib.parse import urljoin

from django.core import signing
from django.http import HttpResponse
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.response import Response

from app.erp import ERPPermissionError, ERPSessionExpired
from app.flow.engineering import REF
from app.flow.workcase_model import valid_number, read
from app.flow.original import read_original
from app.flow.case_print import checked_print
from app.flow.release_log import FIELD_NAME
from app.flow.workcases import ROOTS
from .directory import directory
from .overview import STATUSES
from .product_keys import candidate, published

SALT = "workspace.product.document.v1"
# doctype -> department, display label, direct item field
DIRECT = {
    "Item": ("설계", "품목", "name"),
    "BOM": ("설계", "BOM", "item"),
    "Batch": ("자재", "LOT", "item"),
    "Serial No": ("생산", "시리얼", "item_code"),
    "Work Order": ("생산", "작업 지시", "production_item"),
    "Quality Inspection": ("품질", "검사", "item_code"),
}
# Always verify the matching row on its readable parent before using a child-table hit.
TABLES = {
    "Purchase Order": ("구매", "발주", "Purchase Order Item"),
    "Purchase Receipt": ("구매", "입고", "Purchase Receipt Item"),
    "Stock Entry": ("자재", "수불", "Stock Entry Detail"),
    "Sales Order": ("영업", "수주", "Sales Order Item"),
    "Delivery Note": ("영업", "출하", "Delivery Note Item"),
}
ATTACH_TO = ("Item", "BOM", "Work Order")
STATUS = {**STATUSES, "Consumed":"사용 완료", "Delivered":"출하", "Available":"사용 가능",
          "Active":"활성", "Inactive":"비활성", "Cancelled":"취소", "Draft":"작성 중"}
MISSING = "제품을 다시 검색하고 ERP 권한을 확인하세요."


def change_refs(doc):
    return [(m[0][:3].lower(), m[0].upper()) for m in REF.finditer(doc.get("file_name") or "")]


def sources():
    for kind in ("ecn", "ecr"):
        raw = os.getenv("COPILOT_" + kind.upper() + "_SOURCE", "")
        if not raw:
            continue
        config = json.loads(raw)
        if (not re.fullmatch(r"[\w -]{1,100}", config["doctype"])
                or not FIELD_NAME.fullmatch(config["item"]) or not FIELD_NAME.fullmatch(config[kind])
                or config["item"] == config[kind]):
            raise ValueError
        yield kind, config["doctype"], config["item"], config[kind]


class Access:
    def __init__(self, request):
        self.erp, self.uid = request.erp, request.user.pk
        self.cache, self.limited = {}, False
        self.links, self.warning = published("erp")
        self.shared, self.published, note = directory()
        self.public_docs = {key: entry.pop("documents", []) for key, entry in self.links.items()}
        self.warning = (self.warning + " " + note).strip()
        try:
            self.changes = list(sources())
        except (TypeError, KeyError, ValueError):
            self.changes = []
            self.limited = True

    def notice(self):
        note = "일부 목록은 ERP 권한이나 조회 범위 제한으로 제외됐을 수 있습니다." if self.limited else ""
        return (self.warning + " " + note).strip()

    def listing(self, dt, filters, parent=None, *, fetch=None):
        # The adapter orders by the unique name whenever start is set. Continue even
        # after a short page (the ERP can impose its own smaller page size).
        seen = set()
        offset = 0
        try:
            while True:
                if fetch:
                    rows = fetch(offset, 100)
                else:
                    rows = self.erp.get_list(dt, filters=filters, fields=["name", "parent"] if parent else ["name"],
                                             parent=parent, limit=100, start=offset)
                if not rows:
                    return
                before = len(seen)
                for row in rows:
                    name = row.get("name")
                    if not name or name in seen:
                        self.limited = True
                        continue
                    seen.add(name)
                    yield row
                if len(seen) == before:
                    break
                offset += len(rows)
        except ERPSessionExpired:
            raise
        except (ERPPermissionError, KeyError):
            pass
        self.limited = True

    def get(self, dt, name, *, listed=False):
        if not valid_number(name):
            return None
        key = (dt, name)
        if key not in self.cache:
            doc = None
            if listed or any(row.get("name") == name for row in self.listing(dt, [["name", "=", name]])):
                doc, denied = read(self.erp, dt, name)
                self.limited |= denied
            self.cache[key] = doc
        return self.cache[key]

    def rows(self, dt, filters):
        for row in self.listing(dt, filters):
            doc = self.get(dt, row.get("name"), listed=True)
            if doc:
                yield doc

    def item(self, key):
        doc = self.get("Item", key)
        if doc:
            return doc
        if ("설계", key) in self.shared or key in self.links:
            return {"name": key, "item_code": key, "shared_only": True}
        return None

    def search(self, q):
        hits = defaultdict(lambda: defaultdict(list))

        def add(key, kind, value):
            if valid_number(key) and isinstance(value, str) and q.matches(kind, value):
                hits[key][kind].append(value)

        for team, name in self.shared:
            if team == "설계":
                add(name, "code", name)
        for key, aliases in self.links.items():
            add(key, "code", key)
            for kind, values in aliases.items():
                for value in values:
                    add(key, kind, value)

        terms = sorted(set(q.values + [s.upper() for s in q.values]))
        if q.accepts("code"):
            for doc in self.rows("Item", [["item_code", "in", terms]]):
                add(doc["name"], "code", doc.get("item_code"))
        if q.accepts("name"):
            # LIKE is a candidate filter only. Match again on the authenticated document.
            term = max(re.split(r"[\s%_]+", q.values[-1]), key=len)
            if term:
                for doc in self.rows("Item", [["item_name", "like", "%" + term + "%"]]):
                    add(doc["name"], "name", doc.get("item_name"))
        for kind, dt, field in (("lot", "Batch", "item"), ("serial", "Serial No", "item_code")):
            if q.accepts(kind):
                for doc in self.rows(dt, [["name", "in", terms]]):
                    add(doc.get(field), kind, doc["name"])
        if q.accepts("lot"):
            for dt in ("Serial No", "Quality Inspection"):
                for doc in self.rows(dt, [["batch_no", "in", terms]]):
                    add(doc.get("item_code"), "lot", doc.get("batch_no"))
        for kind, dt, item, field in self.changes:
            if q.accepts(kind):
                for doc in self.rows(dt, [[field, "in", terms]]):
                    add(doc.get(item), kind, doc.get(field))
        if q.accepts("ecn") or q.accepts("ecr"):
            for term in terms:
                if not REF.fullmatch(term) or term != term.upper():
                    continue
                for file in self.rows("File", [["file_name", "like", "%" + term + "%"],
                                               ["attached_to_doctype", "in", list(ATTACH_TO)]]):
                    dt = file.get("attached_to_doctype")
                    if dt not in ATTACH_TO:
                        continue
                    parent = self.get(dt, file.get("attached_to_name"))
                    if parent:
                        for kind, ref in change_refs(file):
                            add(parent.get(DIRECT[dt][2]), kind, ref)
        result = []
        for key, aliases in hits.items():
            item = self.item(key)
            if item:
                title = item.get("item_name") or next(iter(self.links.get(key, {}).get("name", [])), key)
                result.append(candidate(key, title, item.get("item_code") or key, aliases, q))
        return sorted(result, key=lambda x: x["id"]), self.notice()

    def history(self, key, *, focus=None):
        item = self.item(key)
        if not item:
            raise NotFound(MISSING)
        aliases = self.links.get(key, {})
        docs, parents = [], defaultdict(list)

        def append(dt, doc, stage, label, refs=(), parent=None):
            name = doc["name"]
            shared = doc.get("shared_only")
            draft = dt == "Quality Inspection" and doc.get("docstatus") != 1
            row = {"id": f"{dt}:{name}", "stage": stage, "label": label, "number": name,
                   "title": doc.get("file_name") if parent else name,
                   "status": doc.get("status") or {0:"작성 중", 1:"제출", 2:"취소"}.get(doc.get("docstatus"), ""),
                   "date": doc.get("posting_date") or doc.get("creation") or doc.get("modified") or "",
                   "refs": list(refs)}
            row["status"] = STATUS.get(row["status"], row["status"])
            if parent:
                row["status"] = ""
            if shared:
                state = self.shared.get((stage, name), {})
                row["status"] = state.get("status", "공유 품번")
                row["date"] = state.get("modified", "")
                row["published"] = self.published if state else ""
            elif not draft:
                row["preview"] = signing.dumps([self.uid, key, dt, name, doc.get("modified"), parent],
                                               salt=SALT, compress=True)
            if parent:
                row["parent"] = parent[1]
            elif dt in ATTACH_TO and not shared:
                parents[dt].append(name)
            for kind, value in refs:
                aliases.setdefault(kind, []).append(value)
            docs.append(row)

        code = item.get("item_code") or key
        title = item.get("item_name") or next(iter(aliases.get("name", [])), key)
        append("Item", item, "설계", "품목", [("code", code), ("name", title)])
        for dt, (stage, label, field) in DIRECT.items():
            if dt == "Item" or (focus == "ecr" and dt not in ATTACH_TO):
                continue
            if focus == "lot" and dt not in ("Batch", "Serial No", "Quality Inspection"):
                continue
            for doc in self.rows(dt, [[field, "=", key]]):
                if doc.get(field) == key:
                    kind = {"Batch":"lot", "Serial No":"serial"}.get(dt)
                    refs = [(kind, doc["name"])] if kind else []
                    if doc.get("batch_no"):
                        refs.append(("lot", doc["batch_no"]))
                    append(dt, doc, stage, label, refs)
        for dt, (stage, label, child) in TABLES.items():
            if focus:
                continue
            names = dict.fromkeys(r.get("parent") for r in self.listing(child, [["item_code", "=", key]], dt))
            for name in names:
                doc = self.get(dt, name)
                if doc and any(row.get("item_code") == key for row in doc.get("items", [])):
                    append(dt, doc, stage, label)
        # Only explicitly published links may add a restricted row to a product.
        included = {(d["stage"], d["number"]) for d in docs}
        for team, number in self.public_docs.get(key, []):
            if (team, number) not in self.shared or (team, number) in included:
                continue
            dt = ROOTS[team]
            label = (DIRECT.get(dt) or TABLES[dt])[1]
            append(dt, {"name":number, "shared_only":True}, team, label)
        for kind, dt, field, number in self.changes:
            if focus and kind != focus:
                continue
            for doc in self.rows(dt, [[field, "=", key]]):
                if doc.get(field) == key and isinstance(doc.get(number), str) and doc[number]:
                    append(dt, doc, "설계", kind.upper() + " 대장", [(kind, doc[number])])
        for dt, names in parents.items():
            if focus == "lot":
                continue
            for first in range(0, len(names), 40):
                chunk = names[first:first+40]
                for file in self.rows("File", [["attached_to_doctype", "=", dt], ["attached_to_name", "in", chunk]]):
                    name = file.get("attached_to_name")
                    if file.get("attached_to_doctype") == dt and name in chunk and file.get("file_name"):
                        append("File", file, DIRECT[dt][0], "첨부", change_refs(file), [dt, name])
        return {"code": code, "name": title, "warning": self.notice(),
                "aliases": {k: list(dict.fromkeys(v)) for k,v in aliases.items()},
                "documents": sorted(docs, key=lambda d: (not d["date"], d["date"], d["number"]))}

    def original(self, token):
        try:
            uid, key, dt, name, stamp, parent = signing.loads(token, salt=SALT, max_age=1800)
        except signing.BadSignature:
            raise NotFound(MISSING)
        if uid != self.uid:
            raise NotFound(MISSING)
        if not self.item(key):
            raise NotFound(MISSING)
        doc = self.get(dt, name)
        if not doc or doc.get("modified") != stamp:
            raise NotFound(MISSING)
        if parent:
            pdt, pid = parent
            linked = self.get(pdt, pid)
            if (dt != "File" or not linked or linked.get(DIRECT[pdt][2]) != key
                    or (doc.get("attached_to_doctype"), doc.get("attached_to_name")) != (pdt, pid)):
                raise NotFound(MISSING)
            file = {"numbers": [name], "where": "erp_file", "url": urljoin(self.erp.url, doc.get("file_url") or "")}
            try:
                mime, content = read_original(self.erp, file, name)
            except ValueError:
                return Response({"detail": "PDF, PNG, JPG만 미리 볼 수 있습니다."}, status=415)
            return HttpResponse(content, content_type=mime)
        if dt == "Quality Inspection" and doc.get("docstatus") != 1:
            raise PermissionDenied("제출된 검사 문서만 열 수 있습니다.")
        if dt in DIRECT:
            linked = doc.get(DIRECT[dt][2]) == key
        elif dt in TABLES:
            linked = any(row.get("item_code") == key for row in doc.get("items", []))
        else:
            linked = any(t == dt and doc.get(field) == key for _, t, field, _ in self.changes)
        if not linked:
            raise NotFound(MISSING)
        return Response({"print": checked_print(self.erp, dt, name)})
