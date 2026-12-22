"""ERP에서 로그인 사용자가 볼 수 있는 목록과 코파일럿 검사 기록을 검색한다."""
import httpx

from . import access, settings
from .db import ChangeRequest, SessionLocal
from .erp import ERPError, ERPSessionExpired
from .flow.origins import TYPES
from .flow.workcase_model import read
from .flow.workcases import ROOTS, Team

INDEX = (
    ("Batch", "LOT", "item"), ("Item", "품목", "item_name"), ("Serial No", "제품", "item_code"),
    ("Customer", "고객", "customer_name"), ("Supplier", "공급사", "supplier_name"),
    ("Purchase Order", "발주서", "supplier"), ("Purchase Receipt", "입고", "supplier"),
    ("Quality Inspection", "검사", "item_code"), ("Work Order", "작업 지시", "production_item"),
    ("Stock Entry", "재고 이동", "work_order"),
    ("Sales Order", "수주", "customer"), ("Delivery Note", "출하", "customer"),
)
WORKCASE_TEAMS = {doctype: team for team, doctype in ROOTS.items()}


def find(erp, query, team: Team | None = None):
    items, unavailable = [], []
    limited = False
    for doctype, label, field in INDEX:
        department = WORKCASE_TEAMS.get(doctype)
        if team is not None and department != team:
            continue
        found = {}
        partial = False
        try:
            for key in ("name", field):
                rows = erp.get_list(doctype, fields=["name", field], filters=[[key, "like", f"%{query}%"]], limit=6)
                for r in rows:
                    found[r["name"]] = r.get(field)
        except ERPSessionExpired:
            raise
        except (ERPError, KeyError, httpx.HTTPError):
            partial = True
        limited |= len(found) > 5
        count = 0
        for name, detail in found.items():
            item = {"kind": label, "name": name, "detail": detail}
            if settings.PRODUCTION and department:
                # 부서는 문서 종류를 고르는 필터다. 실제 열람 가능 여부는 같은 ERP 계정으로 대조한다.
                try:
                    doc, _ = read(erp, doctype, name)
                except ERPSessionExpired:
                    raise
                except (ERPError, httpx.HTTPError):
                    doc = None
                if not doc or doc.get("doctype") != doctype or doc.get(field) != detail:
                    partial = True
                    continue
                item["team"] = department
            if label in TYPES:
                item["trace"] = True
            if doctype == "Batch":
                item["lot"] = name
            if doctype in ("Item", "Serial No"):
                item["item"] = name if doctype == "Item" else detail
            items.append(item)
            count += 1
            if count == 5:
                break
        if partial:
            unavailable.append(label)
    if team is not None:
        return {"items": items, "unavailable": unavailable, "limited": limited}
    with SessionLocal() as db:
        q = db.query(ChangeRequest).filter(
            ChangeRequest.evidence["document"]["doc_no"].as_string().icontains(query, autoescape=True))
        records = access.visible(q).order_by(ChangeRequest.id.desc()).limit(6).all()
        limited |= len(records) > 5
        items.extend({"kind": "성적서", "name": r.evidence["document"]["doc_no"], "detail": r.status,
                      "lot": r.target[6:], "run": r.run_id} for r in records[:5])
    return {"items": items, "unavailable": unavailable, "limited": limited}
