"""BOM 트리: 품목 → 기본 BOM → 하위 품목을 끝까지 펼친다.

각 품목에 추적 방식(LOT/시리얼), 현재 재고, LOT 품목이면 LOT 목록(사용 중지 여부 포함)을 붙인다.
"""
from .erp import ERPClient

MAX_DEPTH = 6


def _default_bom(erp: ERPClient, item_code: str) -> str | None:
    rows = erp.get_list("BOM", [["item", "=", item_code], ["is_default", "=", 1], ["docstatus", "=", 1]], ["name"], 1)
    return rows[0]["name"] if rows else None


def _stock(erp: ERPClient, item_code: str) -> float:
    rows = erp.get_list("Bin", [["item_code", "=", item_code]], ["actual_qty"])
    return float(sum(r.get("actual_qty") or 0 for r in rows))


def _batches(erp: ERPClient, item_code: str) -> list[dict]:
    rows = erp.get_list("Batch", [["item", "=", item_code]], ["name", "disabled", "batch_qty", "manufacturing_date"])
    return [
        {"batch_no": r["name"], "disabled": bool(r.get("disabled")), "qty": r.get("batch_qty"),
         "date": r.get("manufacturing_date")}
        for r in rows
    ]


def build_bom_tree(erp: ERPClient, item_code: str, qty: float = 1, depth: int = 0) -> dict:
    item = erp.get_doc("Item", item_code)
    node = {
        "item_code": item_code,
        "item_name": item.get("item_name"),
        "qty": qty,
        "tracking": "LOT" if item.get("has_batch_no") else "시리얼" if item.get("has_serial_no") else "없음",
        "stock": _stock(erp, item_code),
        "bom": None,
        "children": [],
    }
    if item.get("has_batch_no"):
        node["batches"] = _batches(erp, item_code)
    bom_name = _default_bom(erp, item_code) if depth < MAX_DEPTH else None
    if bom_name:
        node["bom"] = bom_name
        bom = erp.get_doc("BOM", bom_name)
        for line in bom.get("items", []):
            node["children"].append(build_bom_tree(erp, line["item_code"], line.get("qty", 1), depth + 1))
    return node
