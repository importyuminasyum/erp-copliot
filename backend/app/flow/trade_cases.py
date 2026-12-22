"""LOT 조회 없이 발주·입고, 출하·수주 원본의 명시적인 연결만 따라간다."""
from collections import Counter, defaultdict
from decimal import Decimal, InvalidOperation

from .model import PURCHASE, SALES, display_unit
from .workcase_model import read, related, step

MAX_LINKS = 6


def _qty(value):
    try:
        n = Decimal(str(value))
    except InvalidOperation:
        return None
    return n if n.is_finite() and n >= 0 else None


def _amount(value, unit):
    s = format(value, ",f")
    return (s.rstrip("0").rstrip(".") if "." in s else s) + display_unit(unit)


def _item(row):
    name = row.get("item_code") or "품번 미확인"
    n = _qty(row.get("qty"))
    return f"{name} · {_amount(n, row['uom'])}" if n is not None and row.get("uom") else name


def _balance(row, lines):
    """발주 행의 입고 누계와 제출된 전표 합계가 일치할 때만 같은 단위로 잔량을 계산한다."""
    qty, received = _qty(row.get("qty")), _qty(row.get("received_qty"))
    item, unit = row.get("item_code"), row.get("uom")
    if (not item or not unit or not qty or received is None or unit != row.get("stock_uom")
            or _qty(row.get("conversion_factor")) != 1):
        return None
    total = Decimal(0)
    for line in lines:
        amount = _qty(line.get("qty"))
        if (line.get("uom") != unit or amount is None or _qty(line.get("rejected_qty")) != 0
                or line.get("stock_uom", unit) != unit or _qty(line.get("conversion_factor", 1)) != 1):
            return None
        total += amount
    if received != total:
        return None
    return received, qty - received


def _purchase(erp, order):
    rows = order["items"]
    supplier = order.get("supplier")
    facts = ["공급사 " + (order.get("supplier_name") or supplier or "미확인")]
    docs, limited = related(erp, "Purchase Receipt", [
        ["Purchase Receipt Item", "purchase_order", "=", order["name"]],
        ["Purchase Receipt", "docstatus", "=", 1],
    ])
    identities = Counter(r.get("name") for r in rows)
    ordered = {r["name"]: r["item_code"] for r in rows if r.get("item_code") and r.get("name")
               and identities[r["name"]] == 1}
    entries = defaultdict(list)
    receipts = []
    incomplete = False
    via = "입고 전표의 발주 번호와 발주 행"
    for doc in docs:
        lines = [r for r in doc.get("items") or [] if r.get("purchase_order") == order["name"]]
        linked = all(r.get("item_code") and ordered.get(r.get("purchase_order_item")) == r["item_code"]
                     and r.get("parent", doc["name"]) == doc["name"] for r in lines)
        if (not lines or not linked or not supplier or doc.get("supplier") != supplier
                or doc.get("docstatus") != 1 or doc.get("is_return")):
            incomplete = True
            continue
        for line in lines:
            entries[line["purchase_order_item"]].append(line)
        receipts.append(step("receipt", "입고 전표", doc["name"], facts=[_item(r) for r in lines], via=via))
    if limited:
        receipts.append(step("receipt", "입고 조회 제한", state="limited", via=via,
                             action="입고 전표 열람 권한과 조회 범위를 확인하세요."))
    if incomplete:
        receipts.append(step("receipt", "입고 연결 확인", state="unknown", via=via,
                             action="입고 전표의 공급사·발주 행·반품 여부를 확인하세요."))
    if not receipts:
        receipts.append(step("receipt", "입고 전표 미확인", state="attention", via=via,
                             action="조회된 입고 전표가 없습니다. 공급사 납기와 입고 등록 여부를 확인하세요."))

    pending = unresolved = False
    for row in rows:
        key = row.get("name")
        verified = None
        if not limited and not incomplete and key in ordered:
            verified = _balance(row, entries[key])
        if verified is None:
            facts.append(f"발주 {_item(row)} · 잔량 확인 필요")
            unresolved = True
        else:
            received, balance = verified
            label = "초과 입고" if balance < 0 else "잔량"
            unit = row["uom"]
            facts.append(f"발주 {_item(row)} · 입고 {_amount(received, unit)} · {label} {_amount(abs(balance), unit)}")
            pending |= balance != 0
    action = ""
    if unresolved:
        action = "입고 전표와 발주 행의 품번·단위·입고 누계를 대조하세요."
    elif pending:
        action = "입고 차이와 발주 마감 여부를 확인하고 필요하면 공급사와 납기를 조율하세요."
    return [step("purchase_order", "발주·잔량", order["name"], facts=facts,
                 state="attention" if action else "confirmed", action=action), *receipts]


def _serials(erp, delivery, line, bundles):
    """출하 행에 직접 기록된 시리얼이 없을 때만 해당 행의 묶음을 확인한다."""
    values = [(line.get("serial_no") or "").strip()]
    ref = line.get("serial_and_batch_bundle")
    if ref and not values[0]:
        if ref not in bundles:
            if len(bundles) >= MAX_LINKS:
                return [], True
            bundles[ref] = read(erp, "Serial and Batch Bundle", ref)
        doc, limited = bundles[ref]
        if not doc:
            return [], limited
        fields = {"voucher_type": "Delivery Note", "voucher_no": delivery["name"],
                  "voucher_detail_no": line.get("name"), "item_code": line.get("item_code")}
        if doc.get("docstatus") != 1 or any(doc.get(k) and doc[k] != v for k, v in fields.items()):
            return [], False
        values = [entry.get("serial_no") for entry in doc.get("entries") or []]
    return list(dict.fromkeys(s.strip() for v in values for s in (v or "").splitlines() if s.strip())), False


def _matches_order(order, customer, lines):
    if not order or order.get("docstatus") != 1 or not customer or order.get("customer") != customer:
        return False
    for line in lines:
        item, key = line.get("item_code"), line.get("so_detail")
        if not item or not any(row.get("item_code") == item and (not key or row.get("name") == key)
                               for row in order.get("items") or []):
            return False
    return True


def _sales(erp, delivery):
    customer = delivery.get("customer")
    facts = ["출하 고객 " + (delivery.get("customer_name") or customer or "미확인")]
    orders = defaultdict(list)
    bundles = {}
    missing = restricted = mismatch = False
    for line in delivery["items"]:
        orders[line.get("against_sales_order") or None].append(line)
        serials, limited = _serials(erp, delivery, line, bundles)
        restricted |= limited
        missing |= not line.get("item_code") or (not serials and not limited)
        stock = _qty(line.get("stock_qty"))
        if serials and stock is not None and len(serials) != stock:
            mismatch = True
        serial = ", ".join(serials) or ("조회 제한" if limited else "미확인")
        facts.append(f"{_item(line)} · 시리얼 {serial}")
    action = "고객과 품번, 시리얼 관리 대상 여부를 확인하세요." if missing or not customer else ""
    if mismatch:
        action = "출하 행의 재고 단위 수량과 시리얼 개수가 다릅니다. 원본을 대조하세요."
    steps = [step("delivery", "출하 전표", delivery["name"], facts=facts,
                  state="attention" if action else "confirmed", action=action)]
    if restricted:
        steps.append(step("delivery", "시리얼 조회 제한", state="limited", via="출하 행의 시리얼 묶음",
                          action="시리얼 묶음의 열람 권한과 조회 범위를 확인하세요."))
    via = "출하 행의 수주 번호"
    if orders.pop(None, None):
        steps.append(step("sales_order", "수주 연결 미확인", state="attention", via=via,
                          action="수주 번호가 없는 출하 행의 원주문을 확인하세요."))
    for index, (ref, lines) in enumerate(orders.items()):
        if index >= MAX_LINKS:
            steps.append(step("sales_order", "수주 조회 범위", state="limited", via=via,
                              action=f"수주 {MAX_LINKS}건까지 조회했습니다. 나머지는 ERP에서 확인하세요."))
            break
        order, limited = read(erp, "Sales Order", ref)
        if limited:
            steps.append(step("sales_order", "수주 조회 제한", state="limited", via=via,
                              action="수주 전표 열람 권한을 확인하세요."))
            continue
        if not _matches_order(order, customer, lines):
            steps.append(step("sales_order", "수주 대조 필요", state="unknown", via=via,
                              action="수주 전표의 제출 상태와 고객·품번·수주 행을 대조하세요."))
            continue
        items = ", ".join(dict.fromkeys(line["item_code"] for line in lines))
        steps.append(step("sales_order", "수주 전표", order["name"], via=via,
                          facts=["수주 고객 " + customer, "출하 품번 " + items]))
    return steps


def trade_steps(erp, team, root):
    kind, label, build = {PURCHASE: ("purchase_order", "발주서", _purchase),
                          SALES: ("delivery", "출하 전표", _sales)}[team]
    if root.get("docstatus") != 1 or root.get("is_return") or not root.get("items"):
        return [step(kind, label, root["name"], state="attention",
                     action="전표의 제출 상태·반품 여부·품목 행을 확인하세요.")]
    return build(erp, root)
