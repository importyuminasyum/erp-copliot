"""ERPNext의 역방향 후보를 실제 문서와 정방향 LOT 경로로 확인한다."""
from collections import deque
from dataclasses import dataclass

from .. import settings
from ..erp import ERPClient, ERPError
from .erpnext import visible_deliveries
from ..trace import TraceConflict, build_impact

# 외부에서 ERP 문서 종류·필터를 지정할 수 없게 검색 결과에서 지원하는 항목만 허용한다.
TYPES = {
    "제품": "Serial No", "고객": "Customer", "출하": "Delivery Note", "수주": "Sales Order",
    "공급사": "Supplier", "발주서": "Purchase Order", "입고": "Purchase Receipt",
    "검사": "Quality Inspection", "재고 이동": "Stock Entry", "작업 지시": "Work Order",
}
MAX_DOCS, MAX_SERIALS, MAX_LOTS = 10, 12, 12


@dataclass(frozen=True)
class Candidate:
    serial: str = ""
    delivery: str = ""
    customer: str = ""
    production: str = ""
    document: str = ""
    supplier: str = ""
    item: str = ""


def route(graph, serial):
    """선택한 시리얼에서 LOT까지 실제 이동 간선만 역순으로 따라간다."""
    nodes = {n["id"]: n for n in graph["nodes"]}
    target = "unit:" + serial
    if target not in nodes:
        return None, []
    parents = {}
    for edge in graph["edges"]:
        parents.setdefault(edge["target"], []).append(edge["source"])
    queue = deque([target])
    seen = {target}
    while queue:
        for key in parents.get(queue.popleft(), []):
            if key not in seen:
                seen.add(key)
                queue.append(key)
    if "lot:" + graph["batch_no"] not in seen:
        return None, []
    layers = {}
    for n in graph["nodes"]:
        if n["kind"] == "unit" and n["id"] in seen and n["id"] != target:
            layers.setdefault(n["level"], []).append(n["label"])
    return nodes[target], [sorted(layers[i]) for i in sorted(layers, reverse=True)]


class Lookup:
    def __init__(self, erp: ERPClient):
        self.erp = erp
        self.unavailable = set()
        self.limited = False
        self.docs = {}
        self.serials = {}
        self.candidates = {}
        self.paths = []

    def optional(self, label, fn, default=None):
        try:
            return fn()
        except TraceConflict:
            self.unavailable.add("생산 이력 순환")
            return default
        except (KeyError, ERPError):
            self.unavailable.add(label)
            return default

    def doc(self, kind, name):
        if not name:
            return None
        key = (kind, name)
        if key not in self.docs:
            def get():
                d = self.erp.get_doc(TYPES[kind], name)
                if d["name"] != name:
                    raise KeyError(name)
                return d
            self.docs[key] = self.optional(kind, get)
        return self.docs[key]

    def related(self, kind, field, value, child=None):
        parent = TYPES[kind]
        key = "parent" if child else "name"
        filters = [[field, "=", value], ["docstatus", "=", 1]]
        rows = self.optional(kind, lambda: self.erp.get_list(
            child or parent, parent=parent if child else None, fields=[key],
            filters=filters, limit=MAX_DOCS + 1), [])
        self.limited |= len(rows) > MAX_DOCS
        return list(dict.fromkeys(r[key] for r in rows[:MAX_DOCS]))

    def add(self, lot, candidate):
        if lot:
            if lot not in self.candidates and len(self.candidates) >= MAX_LOTS:
                self.limited = True
                return
            self.candidates.setdefault(lot, {})[candidate] = None

    def from_serial(self, c, item=None):
        if c.serial not in self.serials:
            if len(self.serials) >= MAX_SERIALS:
                self.limited = True
                return
            # 권한이 없거나 사라진 시리얼도 조회 한도에 포함한다.
            self.serials[c.serial] = None, []
            doc = self.doc("제품", c.serial)
            if not doc or not doc.get("item_code"):
                return
            code = doc["item_code"]
            rows = self.optional("시리얼 역추적", lambda: self.erp.trace_backward(code, c.serial), [])
            if not any(r.get("serial_no") == c.serial and r.get("item_code") == code for r in rows):
                self.unavailable.add("시리얼 생산 근거")
                self.serials[c.serial] = code, []
                return
            self.serials[c.serial] = code, sorted({r["batch_no"] for r in rows if r.get("batch_no")})
        code, lots = self.serials[c.serial]
        if not code:
            return
        if item and code != item:
            self.unavailable.add("시리얼 품목 대조")
            return
        for lot in lots:
            self.add(lot, c)

    def entries(self, line):
        if line.get("serial_no") or line.get("batch_no"):
            return [line]
        bundle = line.get("serial_and_batch_bundle")
        if not bundle:
            return []
        doc = self.optional("시리얼 묶음", lambda: self.erp.get_doc("Serial and Batch Bundle", bundle))
        return doc.get("entries", []) if doc and doc.get("docstatus") == 1 else []

    def source(self, kind, name):
        doc = self.doc(kind, name)
        if not doc:
            return
        if kind == "제품":
            self.from_serial(Candidate(serial=name))
            return
        if kind not in ("공급사", "고객") and doc.get("docstatus") != 1:
            self.unavailable.add("제출된 문서만 추적 가능")
            return
        if kind == "검사":
            self.add(doc.get("batch_no"), Candidate(document=name, item=doc.get("item_code") or ""))
            return
        if kind in ("공급사", "발주서", "입고"):
            if kind == "공급사":
                ids = self.related("입고", "supplier", name)
            elif kind == "발주서":
                ids = self.related("입고", "purchase_order", name, "Purchase Receipt Item")
            else:
                ids = [name]
            for ref in ids:
                pr = self.doc("입고", ref)
                if not pr or pr.get("docstatus") != 1 or pr.get("is_return"):
                    continue
                if kind == "공급사" and pr.get("supplier") != name:
                    continue
                for line in pr["items"]:
                    if kind == "발주서" and line.get("purchase_order") != name:
                        continue
                    for entry in self.entries(line):
                        self.add(entry.get("batch_no"), Candidate(
                            document=name if kind == "발주서" else ref, item=line.get("item_code") or "",
                            supplier=name if kind == "공급사" else ""))
            return
        production = kind in ("작업 지시", "재고 이동")
        label = "재고 이동" if production else "출하"
        if kind == "고객":
            ids = self.related(label, "customer", name)
        elif kind == "수주":
            ids = self.related(label, "against_sales_order", name, "Delivery Note Item")
        elif kind == "작업 지시":
            ids = self.related(label, "work_order", name)
        else:
            ids = [name]
        for ref in ids:
            d = self.doc(label, ref)
            if not d or d.get("docstatus") != 1 or d.get("is_return"):
                continue
            if ((kind == "고객" and d.get("customer") != name)
                    or (kind == "작업 지시" and d.get("work_order") != name)):
                continue
            for line in d["items"]:
                if production and not line.get("is_finished_item"):
                    continue
                if kind == "수주" and line.get("against_sales_order") != name:
                    continue
                for entry in self.entries(line):
                    for serial in (entry.get("serial_no") or "").splitlines():
                        if serial.strip():
                            self.from_serial(Candidate(
                                serial=serial.strip(), production=ref if production else "",
                                delivery="" if production else ref, customer=d.get("customer") or "",
                                document=name if kind in ("수주", "작업 지시") else ref,
                            ), line.get("item_code"))

    def verify(self, lot, candidates):
        b = self.erp.get_doc("Batch", lot)
        if b["name"] != lot:
            raise KeyError(lot)
        base = {"lot": lot, "item": b["item"], "disabled": bool(b.get("disabled"))}
        graph = None
        for c in candidates:
            if not c.serial:
                if c.item and c.item != b["item"]:
                    self.unavailable.add("LOT 품목 불일치")
                    continue
                node = "supplier:" + c.supplier if c.supplier else "lot:" + lot
                self.paths.append({**base, "document": c.document, "node": node, "layers": []})
                continue
            if graph is None:
                graph = build_impact(self.erp.trace_forward(b["item"], lot), lot, b["item"])
                if settings.PRODUCTION:
                    visible_deliveries(self.erp, graph)
                    if graph["summary"].get("shipping_restricted"):
                        self.unavailable.add("출하")
            n, layers = route(graph, c.serial)
            shipped = (n or {}).get("shipped") or {}
            if (not n or n.get("item_code") != self.serials[c.serial][0]
                    or c.production and n.get("made_by") != c.production
                    or c.delivery and (shipped.get("delivery_note"), shipped.get("customer")) != (c.delivery, c.customer)):
                self.unavailable.add("정방향 이력 불일치")
                continue
            self.paths.append({**base, "node": n["id"], "serial": c.serial, "layers": layers,
                               "document": c.document or n.get("made_by"), "customer": shipped.get("customer"),
                               "delivery": shipped.get("delivery_note")})

    def find(self, kind, name):
        self.source(kind, name)
        for lot, candidates in self.candidates.items():
            self.optional("LOT 대조", lambda: self.verify(lot, candidates))
        return {"kind": kind, "name": name, "paths": self.paths,
                "limited": self.limited, "unavailable": sorted(self.unavailable)}
