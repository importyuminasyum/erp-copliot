"""품번별 설계 변경 이력. 발송 근거와 실제 생산 기록을 따로 취급한다."""
import re
from collections import defaultdict
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

REF = re.compile(r"(?<![A-Z0-9-])(?:ECN|ECR)-[A-Z0-9]+(?:-[A-Z0-9]+)*(?![A-Z0-9-])", re.I)


def identity(name):
    hit = REF.search(name)
    return hit[0].upper() if hit else None


def _time(value, zone=None, *, strict=False):
    if not isinstance(value, str) or len(value) < 16:
        raise ValueError("시각 확인 필요")
    moment = datetime.fromisoformat(value)
    if moment.tzinfo is None:
        if zone:
            moment = moment.replace(tzinfo=ZoneInfo(zone))
            if moment.utcoffset() != moment.replace(fold=1).utcoffset():
                raise ValueError("일광 절약 시간 전환 구간의 시각 확인 필요")
        elif strict:
            raise ValueError("ERP 시간대 확인 필요")
    return moment.astimezone(timezone.utc)


def released(rows, now, *, zone=None, strict=False):
    """동일 ECN의 재발송은 개정으로 세지 않는다. 발송 동률은 별도 확인한다."""
    sent = {}
    for row in rows:
        if not row["approved"] or not row["sent"]:
            continue
        try:
            approval = _time(row["approved_at"], zone, strict=strict)
            moment = _time(row["sent_at"], zone, strict=strict)
        except (KeyError, TypeError, ValueError, OverflowError):
            return None, "기록 확인 필요"
        number = row["ecn"]
        if not number or moment <= approval or moment > now:
            return None, "기록 확인 필요"
        if number not in sent or sent[number][0] > moment:
            sent[number] = (moment, row)
    if not sent:
        return None, "승인·발송 근거 미확인"
    latest = max(moment for moment, _ in sent.values())
    numbers = [number for number, (time, _) in sent.items() if time == latest]
    if len(numbers) != 1:
        return None, "같은 시각에 여러 ECN 발송"
    row = sent[numbers[0]][1]
    return {"number":numbers[0], "sent_at":row["sent_at"], "approved_at":row["approved_at"]}, "배포 확인"


def compare_production(records, item, started_at, applied, *, zone=None, now=None, include_release=False):
    """생산 시작 시점까지 발송된 해당 품번의 ECN만 대조한다. 미확인과 구버전을 구분한다."""
    result = {"status": "확인 필요", "expected": None}
    if include_release:
        result.update(approved_at=None, sent_at=None)
    try:
        cutoff = _time(started_at, zone, strict=True)
        if now and cutoff > now:
            return result
        visible = [r for r in records if r["item"] == item and r["approved"] and r["sent"]
                   and _time(r["sent_at"], zone, strict=True) <= cutoff]
    except (KeyError, ValueError, TypeError, OverflowError):
        return result
    current, _ = released(visible, cutoff, zone=zone, strict=True)
    if current:
        result["expected"] = current["number"]
        if include_release:
            result.update(approved_at=current["approved_at"], sent_at=current["sent_at"])
        if applied == current["number"]:
            result["status"] = "적용"
        elif applied and any(row["ecn"] == applied for row in visible):
            result["status"] = "미적용"
    return result


def _products(starts, children, units):
    """이 작업지시의 시리얼에서 이어지는 생산·출하 경로만 따라간다."""
    seen, pending, products = set(), list(starts), []
    while pending:
        key = pending.pop()
        if key in seen:
            continue
        seen.add(key)
        pending.extend(children[key])
        unit = units[key]
        shipped = unit.get("shipped") or {}
        status = unit.get("shipping_status") or ("shipped" if shipped else "none")
        if not children[key] or status in ("shipped", "restricted"):
            products.append({"serial":unit["label"], "item":unit["item_code"], "shipping_status":status,
                             "customer":shipped.get("customer"), "delivery":shipped.get("delivery_note")})
    return sorted(products, key=lambda p: (p["item"], p["serial"]))


def build_register(facts, docs, units):
    """현재 LOT에서 실제로 보이는 품번, 설계 문서, 생산 전표만 사용한다."""
    data = facts.get("release_log", {})
    zone = data.get("timezone")
    proof_state = data.get("proof_state", "limited" if data.get("state") == "limited" else "unconfigured")
    by_id = {u["id"]:u for u in units}
    children = defaultdict(set)
    for edge in facts.get("impact", {}).get("edges", []):
        if edge["source"] in by_id and edge["target"] in by_id:
            children[edge["source"]].add(edge["target"])
    items = sorted({u["item_code"] for u in units if u.get("item_code")})
    material = facts["lot"].get("item_code")
    if material and material not in items:
        items.append(material)
    result = []
    now = datetime.now(timezone.utc)
    for code in items:
        related = [d for d in docs if d.get("item_code") == code]
        if code == material and not related and not any(u.get("item_code") == code for u in units):
            continue
        files = [d["id"] for d in related]
        by_code = [r for r in data.get("rows", []) if r["item"] == code]
        latest, state = released(by_code, now, zone=zone) if data.get("state") == "ready" else (
            None, "배포 이력 미연결" if data.get("state") != "limited" else "배포 이력 조회 제한")
        made = sorted({u["made_by"] for u in units if u.get("item_code") == code and u.get("made_by")})
        orders = {}
        source_orders = {}
        for ref in made:
            order = facts.get("productions", {}).get(ref, {}).get("order")
            if order and order.get("item_code") == code:
                orders[order["number"]] = order.get("ecn")
                source_orders[ref] = order["number"]
        proofs = []
        if proof_state == "ready":
            starts = defaultdict(list)
            for unit in units:
                ref = unit.get("made_by")
                if unit.get("item_code") == code and ref in source_orders:
                    starts[source_orders[ref]].append(unit["id"])
            for number in orders:
                record = data["proofs"][number]
                check = compare_production(by_code, code, record["started_at"], record["applied"],
                                           zone=zone, now=now, include_release=True)
                proofs.append({"order":number, **record, **check,
                               "products":_products(starts[number], children, by_id)})
        result.append({"item":code, "files":files, "latest":latest, "state":state,
                       "orders":[{"number":k, "ecn":v} for k,v in orders.items()],
                       "proof_state":proof_state, "proofs":proofs,
                       "production":made})
    return sorted(result, key=lambda row: not row["files"])
