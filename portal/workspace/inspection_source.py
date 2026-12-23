"""Supported P0 report layout: RD-80, two numeric checks and visual inspection."""
from datetime import date
from decimal import Decimal
import hashlib
import re

from rest_framework.exceptions import ValidationError

from . import conversion, sheets


def require(condition, message):
    if not condition:
        raise ValidationError(message)


def source_tables(file):
    if file.name.lower().endswith(".pdf"):
        tables, ocr = conversion.read_pdf(file, False, [])
        require(not ocr, "스캔본은 원본 대조만 지원합니다. 텍스트 PDF 또는 XLSX를 선택하세요.")
        return [t["rows"] for t in tables if "쪽 표 " in t["name"]]
    require(file.name.lower().endswith(".xlsx"), "PDF 또는 XLSX 성적서를 선택하세요.")
    book, visible, _ = sheets.workbook(file)
    try:
        require(1 <= len(visible) == len(book.worksheets) <= 3, "한 건의 성적서와 원문 시트만 지원합니다.")
        result = []
        for sheet in visible:
            require(sheet.max_row <= 500 and sheet.max_column <= 64, "시트 범위를 확인하세요.")
            require(not any(r.hidden for r in sheet.row_dimensions.values())
                    and not any(c.hidden for c in sheet.column_dimensions.values()), "숨은 행이나 열을 확인하세요.")
            require(not any(c.data_type == "f" for row in sheet for c in row), "수식 대신 확인한 값을 사용하세요.")
            if sheet.title.endswith("쪽 원문"):
                continue
            # Accept the two exported tables as tabs, or stacked on one sheet.
            rows = [[conversion.excel_value(c).strip() for c in row] for row in sheet]
            rows = [r for r in rows if any(r)]
            for i, row in enumerate(rows):
                if i and row[0] == "No":
                    require(all(not any(r[4:]) for r in rows[:i]), "추가 열을 확인하세요.")
                    result.extend([[r[:4] for r in rows[:i]], rows[i:]])
                    break
            else:
                result.append(rows)
        return result
    finally:
        book.close()


def extract_report(file):
    digest = hashlib.sha256(file.read()).hexdigest()
    file.seek(0)
    tables = source_tables(file)
    file.seek(0)
    layout = "RD-80 성적서 원본의 기본 정보 표와 검사 결과 표가 모두 필요합니다."
    require(len(tables) == 2, layout)
    meta, body = tables
    require(len(meta) == 4 and all(len(r) == 4 for r in meta) and
            [[r[0], r[2]] for r in meta] == [["문서 번호", "검사일"], ["납품처", "검사 사유"],
                                             ["품목 코드", "품목명"], ["LOT 번호", "LOT 수량"]], layout)
    require(len(body) == 4 and body[0] == ["No", "검사 항목", "단위", "기준", "측정값", "판정"]
            and all(len(r) == 6 for r in body), layout)
    doc, day, item, lot = meta[0][1], meta[0][3], meta[2][1], meta[3][1]
    require(item == "RD-80", "이 등록 양식은 RD-80 전용입니다.")
    require(all(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,139}", code) for code in (doc, lot)),
            "성적서 번호와 LOT 번호를 확인하세요.")
    try:
        day = date.fromisoformat(day).isoformat()
    except ValueError:
        raise ValidationError("검사일을 확인하세요.")
    checks = []
    for index, name in enumerate(("백래시", "로스트 모션", "외관"), 1):
        no, label, unit, standard, measured, verdict = body[index]
        require(no == str(index) and label == name, layout)
        if name == "외관":
            require([unit, standard, measured, verdict] == ["-", "손상·녹 없음", "이상 없음", "합격"],
                    "외관 결과를 별도로 검토하세요.")
        else:
            require(unit == "arcmin" and standard == "1.0 이하" and
                    re.fullmatch(r"\d{1,4}(?:\.\d{1,4})?", measured), name + " 단위·기준·측정값을 확인하세요.")
            expected = "합격" if Decimal(measured) <= Decimal("1.0") else "불합격"
            require(verdict == expected, name + " 원본 판정과 계산 결과가 다릅니다.")
        checks.append(dict(name=name, unit=unit, standard=standard, measured=measured, verdict=verdict))
    require(checks[1]["verdict"] == "합격", "로스트 모션 불합격 건은 별도 검사 양식을 사용하세요.")
    return dict(document=doc, day=day, item=item, lot=lot, checks=checks,
                verdict=checks[0]["verdict"], extension=file.name.rsplit(".", 1)[-1].lower()), digest
