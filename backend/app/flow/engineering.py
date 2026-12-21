"""품번별 설계 변경 이력. 발송 근거와 실제 생산 기록을 따로 취급한다."""
import re
from datetime import datetime, timezone

REF = re.compile(r"(?<![A-Z0-9-])(?:ECN|ECR)-[A-Z0-9]+(?:-[A-Z0-9]+)*(?![A-Z0-9-])", re.I)


def identity(name):
    hit = REF.search(name)
    return hit[0].upper() if hit else None


def _time(value):
    if not isinstance(value, str) or len(value) < 16:
        raise ValueError("시각 확인 필요")
    return datetime.fromisoformat(value).astimezone(timezone.utc)


def released(rows, now):
    """동일 ECN의 재발송은 개정으로 세지 않는다. 발송 동률은 별도 확인한다."""
    sent = {}
    for row in rows:
        if not row["approved"] or not row["sent"]:
            continue
        try:
            approval, moment = _time(row["approved_at"]), _time(row["sent_at"])
        except (KeyError, TypeError, ValueError, OverflowError):
            return None, "기록 확인 필요"
        number = row["ecn"]
        if not number or moment <= approval or moment > now:
            return None, "기록 확인 필요"
        if number not in sent or sent[number][0] > moment:
            sent[number] = (moment, row["sent_at"])
    if not sent:
        return None, "승인·발송 근거 미확인"
    latest = max(moment for moment, _ in sent.values())
    numbers = [number for number, (time, _) in sent.items() if time == latest]
    if len(numbers) != 1:
        return None, "같은 시각에 여러 ECN 발송"
    return {"number":numbers[0], "sent_at":sent[numbers[0]][1]}, "배포 확인"


def compare_production(records, item, started_at, applied):
    """생산 시작 시점까지 발송된 해당 품번의 ECN만 대조한다. 미확인과 구버전을 구분한다."""
    try:
        cutoff = _time(started_at)
        visible = [r for r in records if r["item"] == item and r["approved"] and r["sent"]
                   and _time(r["sent_at"]) <= cutoff]
    except (KeyError, ValueError, TypeError, OverflowError):
        return {"status": "확인 필요", "expected": None}
    current, _ = released(visible, cutoff)
    expected = current["number"] if current else None
    status = "확인 필요"
    if expected and applied == expected:
        status = "적용"
    elif expected and applied and any(row["ecn"] == applied for row in visible):
        status = "미적용"
    return {"status": status, "expected": expected}


def build_register(facts, docs, units):
    """현재 LOT에서 실제로 보이는 품번, 설계 문서, 생산 전표만 사용한다."""
    data = facts.get("release_log", {})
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
        latest, state = released(by_code, now) if data.get("state") == "ready" else (
            None, "배포 이력 미연결" if data.get("state") != "limited" else "배포 이력 조회 제한")
        made = sorted({u["made_by"] for u in units if u.get("item_code") == code and u.get("made_by")})
        orders = {}
        for ref in made:
            order = facts.get("productions", {}).get(ref, {}).get("order")
            if order and order.get("item_code") == code:
                orders[order["number"]] = order.get("ecn")
        result.append({"item":code, "files":files, "latest":latest, "state":state,
                       "orders":[{"number":k, "ecn":v} for k,v in orders.items()],
                       "production":made})
    return sorted(result, key=lambda row: not row["files"])
