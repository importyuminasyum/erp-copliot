"""성적서 전용 수치 규칙. 금액·수량의 천 단위 구분과 섞지 않는다."""
import math
import re

# 1,000 / 1.234,56 등을 근거 없이 잘라서 판정하지 않도록 한 덩어리로 읽는다.
TOKEN = r"[+-]?\d+(?:[.,]\d+)*"
UNITS = r"arc-?min|arc-?sec|mm|μm|um|N·m|′|″|'"


def number(text):
    raw = str(text or "").strip()
    if not re.fullmatch(r"[+-]?\d+(?:\.\d+|,\d{1,2})?", raw):
        return None
    value = float(raw.replace(",", "."))
    return value if math.isfinite(value) else None


def measurement(text):
    match = re.fullmatch(rf"({TOKEN})\s*(?:{UNITS})?", str(text or "").strip(), re.I)
    if match and number(match[1]) is not None:
        return match[1]
    return None


def interval(text):
    """명시적 양 끝값만 사용한다. 범위 표시가 없는 열거·재측정은 자동으로 합치지 않는다."""
    match = re.fullmatch(rf"({TOKEN})\s*[~～∼]\s*({TOKEN})\s*(?:{UNITS})?", str(text or "").strip(), re.I)
    if match:
        low, high = number(match[1]), number(match[2])
        if low is not None and high is not None and low <= high:
            return match[1], match[2]
    return None


def unit(raw):
    code = (raw or "").strip().lower().replace("-", "")
    return {"′": "arcmin", "'": "arcmin", "″": "arcsec", "μm": "um"}.get(code, code)


def units_in(text):
    return {unit(m[0]) for m in re.finditer(rf"(?<![A-Za-z])(?:{UNITS})(?![A-Za-z])", text or "", re.I)}
