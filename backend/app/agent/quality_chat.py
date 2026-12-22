"""입고 검사 집계. 질문에서 확인한 범위만 적용하고 나머지 조건이 있으면 집계를 보류한다."""
import re
from collections import defaultdict
from datetime import date

PERIOD = re.compile(r"(?:(\d{4})년)?(\d{1,2})월|(\d{4})년")
BY_SUPPLIER = re.compile(r"(?:공급사|거래처|공급업체|협력사|공급처)별로?")
# 조건을 제거한 뒤 남아도 되는 표현만 나열한다. 미등록 업체명, 상대 기간 등은 통과시키지 않는다.
WORDS = re.compile(
    r"전체|모든|공급사|공급업체|거래처|협력사|납품업체|공급처|수입검사|입고일기준|입고|품질|검사|검수|"
    r"불합격률|불량률|불합격비율|불합격한?|불량|비율|몇건|건수|이력|기록|추이|추세|통계|결과|내역|"
    r"현황|요약|짧게|목록|조회|확인|부탁합니다|부탁해|알려|보여|찾아|보고싶어|얼마나|얼마|어때|"
    r"해줘|해|주세요|줘|줄래|인가요|인가|이야|야|돼|있어|은|는|을|를|의|좀|요"
)
CLARIFY = "조회 조건을 확인할 수 없어 집계를 보류했습니다. 정확한 공급사명, 연도와 월 또는 LOT 번호로 다시 질문해 주세요."


def answer(question, records, lot):
    text = re.sub(r"\s+", "", question).rstrip("?.!？")
    labels = []
    if lot:
        text = re.sub(r"(?:LOT|로트)?" + re.escape(lot) + r"|이(?:LOT|로트)", "", text, flags=re.I)
        records = [row for row in records if row.get("lot") == lot]
        labels.append(lot)

    grouped = bool(BY_SUPPLIER.search(text))
    text = BY_SUPPLIER.sub("", text)
    suppliers = {row["supplier"] for row in records if row.get("supplier")}
    matches = {s: re.sub(r"\s+", "", s) for s in suppliers}
    supplier = max((s for s in suppliers if matches[s] in text), key=lambda s: len(matches[s]), default=None)
    if supplier:
        if list(matches.values()).count(matches[supplier]) > 1:
            return None
        text = text.replace(matches[supplier], "", 1)
        # 공급사가 비어 있는 기록은 기간까지 확인한 뒤 집계 가능한지 판단한다.
        records = [row for row in records if not row.get("supplier") or row["supplier"] == supplier]
        labels.append(supplier)

    periods = list(PERIOD.finditer(text))
    if len(periods) > 1 or WORDS.sub("", PERIOD.sub("", text)):
        return None
    if periods:
        year, month, year_only = periods[0].groups()
        year = year or year_only
        if month and not 1 <= int(month) <= 12:
            return None
        try:
            dated = [(date.fromisoformat(row["date"]), row) for row in records]
        except (KeyError, TypeError, ValueError):
            return None
        if month:
            dated = [(day, row) for day, row in dated if day.month == int(month)]
        if not year:
            years = {day.year for day, _ in dated}
            if len(years) != 1:
                return None
            year = str(years.pop())
        records = [row for day, row in dated if day.year == int(year)]
        labels.append(f"{year}년" + (f" {int(month)}월" if month else ""))

    scope = " · ".join(labels) or "조회 가능한 전체"
    basis = "입고일 기준 · 입고일이 없으면 검사일 사용"
    if not records:
        return f"{scope} 입고 검사 기록이 없습니다.\n{basis}"
    if supplier and any(not row.get("supplier") for row in records):
        return "해당 기간에 공급사를 확인할 수 없는 입고 검사가 있어 집계를 보류했습니다."
    if any(row.get("result") not in ("합격", "불합격") for row in records):
        return "판정이 확인되지 않은 입고 검사가 있어 집계를 보류했습니다."

    def summary(rows):
        rejected = sum(r["result"] == "불합격" for r in rows)
        count = len(rows)
        value = f"{count}건 중 불합격 {rejected}건"
        if re.search("불량률|불합격률|비율", text):
            value += f" · 불합격률 {rejected / count:.1%} ({rejected}/{count})"
        return value

    lines = [f"{scope} 입고 검사 {summary(records)}", basis]
    if grouped:
        groups = defaultdict(list)
        for row in records:
            groups[row.get("supplier") or "공급사 미상"].append(row)
        lines.extend(f"• {name} {summary(rows)}" for name, rows in sorted(groups.items()))
    else:
        failed = [r for r in records if r["result"] == "불합격"]
        if failed:
            lines.append("최근 불합격 기록")
            for row in reversed(failed[-5:]):
                ref = row.get("lot") or row.get("inspection") or "검사 번호 미상"
                lines.append(f"• {row.get('date') or '날짜 미상'}  {row.get('supplier') or '공급사 미상'} · {ref}")
    return "\n".join(lines)
