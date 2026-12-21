"""구매 전표 기준의 조회와 검토 메모. 수량은 제출된 ERP 행에서만 읽는다."""
import re
from collections import Counter
from decimal import Decimal

from ..erp import ERPError
from .compare import decimal

REFERENCE = re.compile(r"(?<![A-Z0-9_-])(?:PUR-ORD|MAT-PRE)-\d{4}-\d{4,10}(?![A-Z0-9-])", re.I)


def fmt(n):
    return format(n, ",f").rstrip("0").rstrip(".") if "." in format(n,"f") else format(n, ",f")


def receipts(erp, order):
    """발주 행별로 연결한 입고 전표와 발주서 입고 누계를 대조한다."""
    try:
        refs = erp.get_list("Purchase Receipt Item", parent="Purchase Receipt", fields=["parent"],
                            filters=[["purchase_order", "=", order["name"]], ["docstatus","=",1]], limit=21)
        if len(refs) > 20:
            return None
        out = []
        for ref in dict.fromkeys(row["parent"] for row in refs):
            doc = erp.get_doc("Purchase Receipt", ref)
            if (doc["name"] != ref or doc.get("docstatus") != 1 or doc.get("is_return")
                    or not order.get("supplier") or doc.get("supplier") != order["supplier"]):
                return None
            for item in doc["items"]:
                if item.get("purchase_order") == order["name"]:
                    if not item.get("purchase_order_item"):
                        return None
                    out.append((ref, item))
        return out
    except (KeyError, ERPError):
        return None


def order_line(row, links):
    wanted, cumulative = decimal(row.get("qty")), decimal(row.get("received_qty"))
    label = row.get("item_code") or "품목 미확인"
    unit = row.get("uom")
    unresolved = f"{label} · 발주 잔량 확인 필요"
    if (links is None or not unit or not row.get("name") or not row.get("item_code")
            or wanted is None or wanted <= 0 or cumulative is None or cumulative < 0
            or unit != row.get("stock_uom") or decimal(row.get("conversion_factor")) != 1):
        return unresolved
    qty = Decimal(0)
    receipts_seen = []
    for ref, item in links:
        if item["purchase_order_item"] != row["name"]:
            continue
        n = decimal(item.get("qty"))
        if (n is None or n < 0 or item.get("item_code") != label or item.get("uom") != unit
                or decimal(item.get("rejected_qty")) != 0):
            return unresolved
        qty += n
        receipts_seen.append(ref)
    if cumulative != qty:
        return unresolved + " · ERP 누계와 조회한 입고 전표가 다릅니다."
    balance = wanted - qty
    result = "초과 입고 " + fmt(-balance) if balance < 0 else "미입고 " + fmt(balance)
    evidence = " · " + ", ".join(dict.fromkeys(receipts_seen)) if receipts_seen else ""
    return f"{label} · 발주 {fmt(wanted)} / 입고 {fmt(qty)} / {result} {unit}{evidence}"


def brief(erp, name, draft=False):
    order = name.startswith("PUR-ORD-")
    doc = erp.get_doc("Purchase Order" if order else "Purchase Receipt", name)
    if doc["name"] != name:
        raise KeyError(name)
    lines = [("발주서 " if order else "입고 전표 ") + name + " · " + (doc.get("supplier_name") or doc.get("supplier") or "공급사 미확인")]
    rows = doc.get("items") or []
    if doc.get("docstatus") != 1 or doc.get("is_return") or not rows:
        lines.append("제출상태·반품 여부·품목을 확인하세요. 수량 집계를 보류했습니다.")
    elif order:
        links = receipts(erp, doc)
        identities = Counter(r.get("name") for r in rows)
        if links and any(identities[r["purchase_order_item"]] != 1 for _,r in links):
            links = None
        for row in rows[:30]:
            lines.append(order_line(row, links if identities[row.get("name")] == 1 else None))
    else:
        for row in rows[:30]:
            qty = decimal(row.get("qty"))
            actual = f"{fmt(qty)} {row['uom']}" if qty is not None and row.get("uom") else "수량 확인 필요"
            lines.append(f"{row.get('item_code') or '품목 미확인'} · 입고 {actual} · "
                         f"LOT {row.get('batch_no') or '미확인'} · 발주 {row.get('purchase_order') or '참조 미확인'}")
    if len(rows)>30:
        lines.append("앞 30개 행만 표시했습니다. 전체 전표를 확인하세요.")
    if draft:
        lines.insert(0,"구매 검토 메모 초안 · 미발송")
        lines.append("담당자 확인 요청 · 위 전표의 입고 내역과 미확인 항목을 점검해 주세요.")
    return {"text":"\n".join(lines), "source":"ERPNext · 구매 전표", "page":"compare", "lot":None,
            "purchase":{"name":name, "kind":"order" if order else "receipt"}}
