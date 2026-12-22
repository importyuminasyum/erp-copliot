"""Use the original QIF status, with a separate reproducible tolerance comparison."""
from decimal import Decimal, DecimalException


def compare(row):
    if row.needs_check:
        return "review", "원문 판정과 단순 공차 계산이 다릅니다. 원문을 다시 검토하세요."
    missing = "비교 가능한 상·하한이 없습니다. 원본 판정을 확인하세요."
    if row.defined_as_limit not in ("true", "false"):
        return "missing", missing
    try:
        offset = Decimal(row.target_value) if row.defined_as_limit == "false" else Decimal(0)
        low, high = Decimal(row.minimum) + offset, Decimal(row.maximum) + offset
        value = Decimal(row.measured_value)
        if not all(n.is_finite() for n in (low, high, value)) or low > high:
            return "missing", missing
        if value < low:
            return "below", f"하한 {low}보다 {low - value} 낮습니다."
        if value > high:
            return "above", f"상한 {high}보다 {value - high} 높습니다."
        return "within", f"허용 범위 {low} ~ {high} 안에 있습니다."
    except (DecimalException, TypeError, ValueError):
        return "missing", missing


def evidence(row):
    return compare(row)[1]
