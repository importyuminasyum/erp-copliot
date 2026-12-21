"""외부 발주서·거래명세서를 읽어 원문 행과 구조화된 값으로 분리한다."""
import csv
import io
import re
import zipfile
from dataclasses import dataclass
from pathlib import Path

MAX_BYTES = 8 * 1024 * 1024
MAX_ROWS = 500
MAX_COLS = 32
KINDS = {"order": "발주서", "receipt": "거래명세서"}
ERP_NAMES = {"order": "발주서", "receipt": "입고 전표"}
FIELDS = {
    "item": ("품목코드", "품번", "제품코드", "자재코드", "item_code", "itemcode", "sku"),
    "qty": ("수량", "발주수량", "입고수량", "공급수량", "납품수량", "qty", "quantity"),
    "uom": ("단위", "수량단위", "uom", "unit"),
    "rate": ("단가", "공급단가", "발주단가", "rate", "unitprice"),
    "amount": ("금액", "공급가액", "공급금액", "amount"),
    "lot": ("lot", "lot번호", "로트", "로트번호", "batch_no", "batchno"),
}
LABELS = {v: k for k, variants in FIELDS.items() for v in variants}
META = {
    "order": r"(?:ERP\s*)?(?:발주(?:서)?\s*(?:번호|No\.?)|구매오더번호|P\.?O\.?\s*(?:No\.?|번호))",
    "receipt": r"(?:ERP\s*)?(?:입고(?:\s*전표)?\s*(?:번호|No\.?)|P\.?R\.?\s*(?:No\.?|번호))",
    "reference": r"(?:ERP\s*(?:문서|전표)\s*번호|ERP번호)",
    "supplier": r"공급사(?:명)?|공급업체(?:명)?|공급자|거래처(?:명)?|supplier",
    "currency": r"통화(?:코드)?|currency",
}


class DocumentError(ValueError):
    pass


@dataclass(frozen=True)
class Row:
    location: str
    values: list[str]

    @property
    def quote(self):
        return " | ".join(self.values).strip(" |")[:450]


def _sheet(data):
    from openpyxl import load_workbook

    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        if len(archive.infolist()) > 300 or sum(f.file_size for f in archive.infolist()) > 32 * 1024 * 1024:
            raise DocumentError("통합 문서가 너무 큽니다. 대조할 시트만 CSV로 저장하세요.")
    book = load_workbook(io.BytesIO(data), read_only=True, data_only=False, keep_links=False)
    try:
        if len(book.worksheets) != 1:
            raise DocumentError("대조할 시트 한 장만 별도 파일로 저장하세요.")
        page = book.worksheets[0]
        if (page.max_row or 0) > MAX_ROWS or (page.max_column or 0) > MAX_COLS:
            raise DocumentError("표는 500행, 32열 이내로 정리해 주세요.")
        for i, cells in enumerate(page.iter_rows(), 1):
            if any(c.data_type in ("f", "e") for c in cells):
                raise DocumentError(f"{i}행에 수식이나 오류가 있습니다. 계산 결과를 값으로 저장해 주세요.")
            yield Row(f"{page.title} · {i}행", ["" if c.value is None else str(c.value).strip() for c in cells])
    finally:
        book.close()


def _table(data, suffix):
    if suffix == ".xlsx":
        yield from _sheet(data)
        return
    if suffix == ".pdf" and data.startswith(b"%PDF-"):
        from pypdf import PdfReader
        pdf = PdfReader(io.BytesIO(data))
        if pdf.is_encrypted or len(pdf.pages) > 20:
            raise DocumentError("암호가 없는 20쪽 이하 PDF를 사용하세요.")
        for page_no, page in enumerate(pdf.pages, 1):
            text = page.extract_text(extraction_mode="layout") or ""
            if not text.strip():
                raise DocumentError(f"{page_no}쪽에서 글자를 읽지 못했습니다. 텍스트 PDF나 표 파일을 사용하세요.")
            for i, line in enumerate(text.splitlines(), 1):
                if line.strip():
                    yield Row(f"{page_no}쪽 · {i}행", [line.strip()])
        return
    if suffix not in (".csv", ".tsv"):
        raise DocumentError("텍스트 PDF, XLSX, CSV, TSV 파일을 사용하세요.")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("cp949")
    reader = csv.reader(io.StringIO(text), delimiter="\t" if suffix == ".tsv" else ",", strict=True)
    for values in reader:
        yield Row(f"{reader.line_num}행", [v.strip() for v in values])


def _read(data, suffix):
    if not data or len(data) > MAX_BYTES:
        raise DocumentError("내용이 있는 8MB 이하 파일을 선택하세요.")
    rows = []
    try:
        for i, r in enumerate(_table(data, suffix), 1):
            if i > MAX_ROWS or len(r.values) > MAX_COLS or any(len(v) > 2000 for v in r.values):
                raise DocumentError("500행, 32열, 칸당 2,000자 이내의 표를 사용하세요.")
            if r.quote:
                rows.append(r)
    except DocumentError:
        raise
    except Exception as e:
        raise DocumentError("문서 형식 또는 인코딩을 읽을 수 없습니다. 원본 파일을 확인하세요.") from e
    if not rows:
        raise DocumentError("대조할 텍스트가 없습니다.")
    return rows


def parse_document(name: str, data: bytes, expected="", number=""):
    suffix = Path(name).suffix.lower()
    rows = _read(data, suffix)
    meta, lines, notes, titles = {}, [], [], set()
    columns, width = None, 0
    for row in rows:
        text = " ".join(v for v in row.values if v)
        cells = re.split(r"\s+", text) if suffix == ".pdf" else row.values
        keys = [LABELS.get(re.sub(r"\s+", "", v).lower()) for v in cells]
        if "item" in keys and "qty" in keys:
            names = [k for k in keys if k]
            if len(set(names)) != len(names):
                raise DocumentError(f"{row.location}에 같은 의미의 열이 여러 개 있습니다.")
            width = len(keys)
            columns = {key: i for i, key in enumerate(keys) if key}
            continue
        compact = re.sub(r"\s+", "", text)
        if re.fullmatch(r"(거래명세서|거래명세표|납품명세서|입고전표)", compact):
            titles.add("receipt")
            continue
        if re.fullmatch(r"(구매)?발주서", compact):
            titles.add("order")
            continue
        # 품목코드가 Supplier 등 메타데이터 이름과 같은 경우에도 품목 행을 보존한다.
        metadata_row = columns is None or sum(bool(v) for v in cells) <= 2
        for key, pattern in (META.items() if metadata_row else ()):
            m = re.fullmatch(rf"(?:{pattern})(?:\s*[:：=]\s*|\s+)(.+)", text, re.I)
            if m:
                value = m.group(1).strip()
                if key in meta and value != meta[key]["value"]:
                    raise DocumentError(f"{row.location}의 문서 정보가 앞선 행과 다릅니다. 한 번에 한 문서만 대조하세요.")
                meta[key] = {"value": value, "location": row.location, "quote": row.quote}
                break
        else:
            if columns is None:
                continue
            values = {k: cells[i] if i < len(cells) else "" for k, i in columns.items()}
            if not values["item"] or re.match(r"^(?:소계|합계|총액|총계|비고|세액|부가세)", values["item"]):
                notes.append(f"{row.location}은 품목 대조에서 제외했습니다. 합계·세금은 별도 확인하세요.")
                continue
            if (suffix == ".pdf" and len(cells) != width) or any(cells[width:]):
                notes.append(f"{row.location}의 열 구분이 불명확합니다. 표 파일로 확인하세요.")
                continue
            lines.append({"fields": values, "location": row.location, "quote": row.quote})
    if len(lines) > 200:
        raise DocumentError("한 번에 대조할 수 있는 품목은 최대 200행입니다.")
    if not columns or not lines:
        raise DocumentError("품목코드와 수량 열을 포함한 품목 표를 찾을 수 없습니다. 예시 양식을 확인하세요.")
    if len(titles) > 1 or (expected and expected not in KINDS):
        raise DocumentError("발주서 또는 거래명세서 한 종류만 선택하세요.")
    detected = next(iter(titles), None)
    if not detected:
        detected = "receipt" if "receipt" in meta else "order" if "order" in meta else None
    if expected and detected and expected != detected:
        raise DocumentError("선택한 문서 종류와 파일의 종류가 다릅니다.")
    kind = detected or expected
    if not kind:
        raise DocumentError("문서 종류를 확인할 수 없습니다. 발주서 또는 거래명세서를 선택하세요.")
    ref = meta.get(kind) or meta.get("reference")
    if ref and ((number and number != ref["value"]) or meta.get("reference", ref)["value"] != ref["value"]):
        raise DocumentError("대상 ERP 번호가 파일의 번호와 다릅니다. 번호를 확인하세요.")
    number = ref["value"] if ref else number
    if not number:
        raise DocumentError(f"연결할 ERP {ERP_NAMES[kind]} 번호를 입력하세요.")
    if not re.fullmatch(r"[\w가-힣-][\w가-힣. -]{0,139}", number):
        raise DocumentError("ERP 번호 형식을 확인하세요. 한 줄에 하나의 번호만 입력하세요.")
    return {"kind": kind, "number": number, "name": KINDS[kind], "target": ERP_NAMES[kind], "reference": ref,
            "meta": meta, "lines": lines, "notes": notes}
