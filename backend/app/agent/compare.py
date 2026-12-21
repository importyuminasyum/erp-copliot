"""검사·승인 그래프와 분리된 읽기 전용 구매 문서 대조."""
import re
from collections import Counter
from decimal import Decimal

from .business_document import DocumentError, parse_document
from ..erp import ERPClient

LABELS = {"item": "품목코드", "qty": "수량", "uom": "단위", "rate": "단가", "amount": "금액", "lot": "LOT"}


def decimal(value):
    text = str(value).strip()
    if not re.fullmatch(r"[+-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?", text):
        return None
    return Decimal(text.replace(",", ""))


def normalized(key, value):
    if value is None or not str(value).strip():
        return None
    if key in ("qty", "rate", "amount"):
        return decimal(value)
    return str(value).strip()


def compare_document(erp: ERPClient, name, data, kind="", number=""):
    source = parse_document(name, data, kind, number.strip())
    doc = erp.purchase_document(source["kind"], source["number"])
    if doc["number"] != source["number"]:
        raise DocumentError("ERP 조회 결과와 문서 번호가 일치하지 않습니다.")
    results = []

    def add(label, left, right, evidence=None, status=None, detail=None, key="", item="", idx=None):
        a, b = normalized(key, left), normalized(key, right)
        if not status:
            status = "확인 필요" if a is None or b is None else "일치" if a == b else "불일치"
        results.append({"field": label, "item": item, "status": status, "detail": detail,
                        "source": str(left) if left is not None else None,
                        "erp": str(right) if right is not None else None, "erp_row": idx,
                        "location": (evidence or {}).get("location"), "quote": (evidence or {}).get("quote")})

    ref, meta = source["reference"], source["meta"]
    add("ERP 문서 번호", ref["value"] if ref else None, doc["number"], ref,
        detail=None if ref else "직접 지정한 ERP 번호입니다. 파일에서 번호를 확인하지 못했습니다.")
    if doc["status"] != 1:
        add("ERP 문서 상태", None, {0:"초안", 2:"취소"}.get(doc["status"], "제출 미확인"),
            status="확인 필요", detail="제출되지 않은 전표입니다.")
    if doc["returned"]:
        add("반품 전표", None, "반품", status="확인 필요", detail="반품 내역은 별도 확인하세요.")
    supplier = meta.get("supplier", {})
    left = supplier.get("value")
    right = doc["supplier_name"] if left == doc["supplier_name"] and left else doc["supplier"]
    add("공급사", left, right, supplier)
    currency = meta.get("currency", {})
    if currency or any(line["fields"].get(k) for line in source["lines"] for k in ("rate", "amount")):
        add("통화", currency.get("value"), doc["currency"], currency)

    # 같은 품목이 두 번 이상 나오면 수량을 더하거나 행 순서로 대응시키지 않는다.
    source_counts = Counter(line["fields"]["item"] for line in source["lines"])
    matches = {}
    for r in doc["lines"]:
        matches.setdefault(r["item"], []).append(r)
    missing_codes = not doc["lines"] or any(not row["item"] for row in doc["lines"])
    for line in source["lines"]:
        fields = line["fields"]
        item = fields["item"]
        rows = matches.get(item, [])
        if not rows:
            if missing_codes:
                add("품목코드", item, None, line, "확인 필요", "ERP에서 품목 목록을 전부 확인할 수 없습니다.", item=item)
            else:
                add("품목코드", item, None, line, "불일치", "ERP에 없는 품목입니다.", item=item)
            continue
        if len(rows) != 1 or source_counts[item] > 1:
            add("품목코드", item, item, line, "확인 필요", "동일 품목이 여러 행에 있어 자동으로 짝짓지 않았습니다.", item=item)
            continue
        row = rows[0]
        # 입고 전표는 품목 행마다 서로 다른 발주서를 참조할 수 있다.
        if source["kind"] == "receipt" and "order" in meta:
            add("연결 발주번호", meta["order"]["value"], row["order"], meta["order"], item=item, idx=row["idx"])
        for key, label in LABELS.items():
            if key not in ("item", "qty", "uom") and key not in fields:
                continue
            reason = None
            if key == "qty" and (not fields.get("uom") or fields["uom"] != row["uom"]):
                reason = "단위가 같은지 먼저 확인하세요."
            if key in ("amount", "rate") and (not currency.get("value") or currency["value"] != doc["currency"]):
                reason = "통화를 확인하세요. 환산하지 않았습니다."
            if key == "rate" and (not fields.get("uom") or fields["uom"] != row["uom"]):
                reason = "단위가 달라 단가를 비교할 수 없습니다."
            add(label, fields.get(key), row[key], line, "확인 필요" if reason else None, reason,
                key=key, item=item, idx=row["idx"])
    for row in doc["lines"]:
        if not row["item"]:
            add("품목코드", None, None, status="확인 필요", detail="ERP 품목코드를 확인할 수 없습니다.", idx=row["idx"])
        elif row["item"] not in source_counts:
            add("품목코드", None, row["item"], status="불일치", detail="파일에서 찾지 못한 ERP 품목입니다.",
                item=row["item"], idx=row["idx"])
    if source["notes"]:
        add("제외한 행", len(source["notes"]), None, status="확인 필요", detail="추출하지 못한 행을 확인하세요.")
    counts = Counter(r["status"] for r in results)
    status = "불일치" if counts["불일치"] else "확인 필요" if counts["확인 필요"] else "일치"
    return {"kind": source["kind"], "name": source["name"], "target": source["target"], "number": doc["number"],
            "status": status, "notes": source["notes"], "counts": counts, "checks": results,
            "lines": len(source["lines"]), "erp_lines": len(doc["lines"])}
