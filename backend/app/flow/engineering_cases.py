"""품번과 작업지시에서 시작하는 읽기 전용 설계·생산 업무 흐름."""
import re
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation

from .engineering import compare_production, identity, released
from .model import display_unit
from .release_log import read_log
from .workcase_model import read, related, step


def is_drawing(filename):
    return not identity(filename) and bool(re.search(r"^DWG-|도면|\.(dwg|dxf)$", filename, re.I))


def _attachments(erp, code):
    parents = [("Item", code)]
    boms, limited = related(erp, "BOM", [["item", "=", code], ["is_default", "=", 1],
                                          ["is_active", "=", 1], ["docstatus", "=", 1]])
    for bom in boms:
        if (bom.get("item") == code and bom.get("is_default") == 1
                and bom.get("is_active") == 1 and bom.get("docstatus") == 1):
            parents.append(("BOM", bom["name"]))
    groups = {"drawing": [], "engineering_request": [], "design_change": []}
    for kind, name in parents:
        files, partial = related(erp, "File", [["attached_to_doctype", "=", kind], ["attached_to_name", "=", name]])
        limited |= partial
        for doc in files:
            if (doc.get("attached_to_doctype"), doc.get("attached_to_name")) != (kind, name):
                continue
            filename = doc.get("file_name") or ""
            ref = identity(filename)
            if ref:
                group = "engineering_request" if ref.startswith("ECR-") else "design_change"
            elif is_drawing(filename):
                group = "drawing"
            else:
                continue
            groups[group].append((ref or filename, f"{'품목' if kind == 'Item' else kind} {name} 첨부 · {filename}"))
    for kind, label in (("drawing", "도면"), ("engineering_request", "변경 요청 ECR"), ("design_change", "변경 통지 ECN")):
        records = groups[kind]
        via = "품목 또는 기본 BOM 첨부"
        if records:
            # 같은 품번의 첨부만으로 ECR과 ECN의 직접 연결이나 최신 개정을 단정하지 않는다.
            facts = [text for _, text in records]
            if limited:
                facts.append("열람 가능한 첨부만 표시합니다.")
            yield step(kind, label, records[0][0] if len(records) == 1 else None, via=via, facts=facts)
        elif limited:
            yield step(kind, label, state="limited", via=via, action="첨부 자료의 조회 범위와 열람 권한을 확인하세요.")
        else:
            yield step(kind, label, state="unknown", via=via, action=f"품번에 연결된 {label} 자료를 확인하세요.")


def _ecn(erp, code, order=None):
    """설계는 현재, 생산은 실제 착수 시점 기준으로 배포 대장을 대조한다."""
    label = "생산 시점 ECN" if order else "최신 배포 ECN"
    via = "생산 품번 · 실제 착수 기록 · 배포 대장" if order else "품번별 승인 · 메일 발송 대장"

    def result(number=None, **kwargs):
        return step("design_change", label, number, via=via, **kwargs)

    if not code or (order and order.get("docstatus") != 1):
        return result(state="unknown", action="제출된 작업지시와 생산 품번을 확인하세요.")
    data = read_log(erp, [code], {order["name"]: dict(order)} if order else {})
    states = [data["state"]]
    if order:
        states.append(data.get("proof_state"))
    if "limited" in states:
        return result(state="limited", action="ECN 대장과 증빙 필드의 조회 권한 및 설정을 확인하세요.")
    if "unconfigured" in states or None in states:
        return result(state="unknown", action="ERP의 ECN 배포 대장과 생산 증빙 필드 연결을 확인하세요." if order
                      else "ERP의 ECN 승인 및 배포 메일 발송 대장을 연결하세요.")
    now = datetime.now(timezone.utc)
    if not order:
        latest, reason = released(data["rows"], now, zone=data["timezone"], strict=True)
        if not latest:
            return result(state="unknown", facts=[reason], action="승인 후 배포 메일이 발송된 시각을 확인하세요.")
        return result(latest["number"], facts=[f"승인 {latest['approved_at']}", f"배포 메일 발송 {latest['sent_at']}"])

    proof = data["proofs"][order["name"]]
    check = compare_production(data["rows"], code, proof["started_at"], proof["applied"],
                               zone=data["timezone"], now=now, include_release=True)
    facts = [f"실제 착수 {proof['started_at']}" if proof["started_at"] else "실제 착수 미확인",
             f"기록된 ECN {proof['applied']}" if proof["applied"] else "적용 번호 미확인"]
    if check["expected"]:
        facts.extend([f"승인 {check['approved_at']}", f"배포 메일 발송 {check['sent_at']}"])
    facts.append(f"착수 당시 최신 ECN {check['status']}")
    if check["status"] == "미적용":
        return result(check["expected"], state="attention", facts=facts, action="구버전으로 생산된 제품과 출하 대상을 확인하세요.")
    if check["status"] == "적용":
        return result(check["expected"], facts=facts)
    return result(check["expected"], state="unknown", facts=facts, action="실제 착수 시각, 적용 번호와 배포 이력을 대조하세요.")


def _bom(erp, order):
    bom, limited = read(erp, "BOM", order.get("bom_no"))
    kwargs = {"kind": "item", "label": "자재 명세서(BOM)", "via": "작업지시의 BOM 번호"}
    if limited:
        return step(**kwargs, state="limited", action="BOM 열람 권한을 확인하세요.")
    if not bom:
        return step(**kwargs, state="unknown", action="작업지시에 연결된 BOM을 확인하세요.")
    if not order.get("production_item") or bom.get("item") != order["production_item"] or bom.get("docstatus") != 1:
        return step(**kwargs, state="attention", action="BOM의 제출 상태와 생산 품번 일치 여부를 확인하세요.")
    return step(**kwargs, number=bom["name"], facts=[f"생산 품번 {bom['item']}"])


def _qty(value):
    try:
        qty = Decimal(str(value))
    except InvalidOperation:
        return None
    return qty if qty.is_finite() and qty >= 0 else None


def _amount(qty, unit):
    text = format(qty, ",f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text + (display_unit(unit) if unit else "")


def _production(erp, order):
    kwargs = {"kind": "production", "label": "생산 실적", "via": "작업지시 번호가 같은 제출된 제조 전표"}
    if order.get("docstatus") != 1 or not order.get("production_item"):
        return step(**kwargs, state="unknown", action="제출된 작업지시와 생산 품번을 확인하세요.")
    entries, limited = related(erp, "Stock Entry", [["work_order", "=", order["name"]],
                                                   ["docstatus", "=", 1], ["purpose", "=", "Manufacture"]])
    if limited:
        return step(**kwargs, state="limited", action="제조 전표 조회 범위와 열람 권한을 확인하세요.")
    total = Decimal(0)
    unit = order.get("stock_uom")
    names = []
    for entry in entries:
        if (entry.get("work_order") != order["name"] or entry.get("docstatus") != 1
                or entry.get("purpose") != "Manufacture"):
            continue
        outputs = [row for row in entry.get("items") or [] if row.get("is_finished_item") == 1]
        if not outputs or any(row.get("item_code") != order["production_item"] for row in outputs):
            return step(**kwargs, state="unknown", action="제조 전표의 완제품 품번과 작업지시를 대조하세요.")
        qty = _qty(entry.get("fg_completed_qty"))
        transfers = [_qty(row.get("transfer_qty")) for row in outputs]
        if (not qty or not unit or any(row.get("stock_uom") != unit for row in outputs)
                or None in transfers or sum(transfers) != qty):
            return step(**kwargs, state="unknown", action="제조 전표의 완성 수량과 재고 단위를 확인하세요.")
        total += qty
        names.append(entry["name"])
    if not names:
        return step(**kwargs, state="unknown", action="작업지시에 연결된 제출 제조 전표를 확인하세요.")
    target, produced = _qty(order.get("qty")), _qty(order.get("produced_qty"))
    facts = [f"제조 전표 {', '.join(names)}", f"전표 완성 수량 {_amount(total, unit)}"]
    kwargs.update(number=names[0] if len(names) == 1 else None, facts=facts)
    if not target or produced is None:
        return step(**kwargs, state="unknown", action="작업지시의 목표와 생산 수량을 확인하세요.")
    if total != produced:
        return step(**kwargs, state="attention", action="전표 합계와 작업지시의 생산 수량이 달라 조회 범위와 반영 내역을 확인하세요.")
    if total != target:
        facts.append(f"목표 대비 {_amount(abs(target - total), unit)} {'부족' if total < target else '초과'}")
        return step(**kwargs, state="attention", action="목표 수량과 생산 실적 차이를 확인하세요.")
    return step(**kwargs)


def engineering_steps(erp, team, root):
    if team == "설계":
        code = root["name"]
        return [step("item", "품번", code, facts=[root.get("item_name")]),
                *_attachments(erp, code), _ecn(erp, code)]
    if team != "생산":
        raise ValueError("설계 또는 생산 부서만 지원합니다.")
    code = root.get("production_item")
    facts = [f"생산 품번 {code}" if code else "생산 품번 미확인"]
    for field, title in (("qty", "목표"), ("produced_qty", "작업지시 실적")):
        qty = _qty(root.get(field))
        if qty is not None:
            facts.append(f"{title} {_amount(qty, root.get('stock_uom'))}")
    submitted = root.get("docstatus") == 1
    return [step("work_order", "작업지시", root["name"], facts=facts, state="confirmed" if submitted else "attention",
                 action="" if submitted else "제출 상태의 작업지시를 선택하세요."),
            _bom(erp, root), _production(erp, root), _ecn(erp, code, root)]
