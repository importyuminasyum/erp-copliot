"""Local document review. The client edits a bounded copy. No ERP changes or stored originals."""
import csv
import io
import re
import unicodedata
from datetime import date, datetime

from django.conf import settings
from django.http import HttpResponse
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from rest_framework.decorators import api_view, parser_classes
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response

from app.agent import scans
from app.agent.business_document import DocumentError
from . import sheets, views
from .events import record

MAX_TABLES, MAX_ROWS, MAX_COLS = 24, 500, 64


def validate(tables):
    if not isinstance(tables, list) or not 1 <= len(tables) <= MAX_TABLES:
        raise ValidationError("인식 가능한 표가 없거나 표가 24개를 넘습니다. 파일을 나누어 다시 시도하세요.")
    cells = chars = 0
    for group in tables:
        if not isinstance(group, dict) or not isinstance(group.get("name"), str):
            raise ValidationError("표 이름을 확인하세요.")
        title = group["name"]
        if not title.strip() or len(title) > 80 or re.search(r"[\x00-\x1f]", title):
            raise ValidationError("표 이름은 1~80자로 입력하세요.")
        rows = group.get("rows")
        if not isinstance(rows, list) or not 1 <= len(rows) <= MAX_ROWS:
            raise ValidationError("표 하나는 1~500행까지 지원합니다.")
        for row in rows:
            if not isinstance(row, list) or not 1 <= len(row) <= MAX_COLS or len(row) != len(rows[0]):
                raise ValidationError("각 행의 열 수가 같은 표를 사용하세요. 최대 64열입니다.")
            cells += len(row)
            for value in row:
                chars += len(sheets.text(value))
        if chars > 140000 or cells > 32000:
            raise ValidationError("한 번에 14만 자, 32,000셀까지 처리합니다. 표를 나누어 주세요.")


def clean(value):
    raw = sheets.display(value).replace("\r\n","\n").replace("\r","\n")
    return sheets.ILLEGAL_CHARACTERS_RE.sub(" ", raw)


def excel_value(cell):
    value = cell.value
    if cell.data_type in ("f", "e"):
        raise ValidationError(f"{cell.coordinate} 셀이 수식 또는 오류입니다. 선택한 시트를 값으로 붙여넣은 뒤 다시 시도하세요.")
    if isinstance(value, datetime):
        return value.isoformat(sep=" ", timespec="seconds") if value.time() != datetime.min.time() else value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, int) and re.fullmatch("0{2,32}", cell.number_format or ""):
        return str(value).zfill(len(cell.number_format))
    return clean(value)


def read_excel(file, selection, notes):
    book, visible, _ = sheets.workbook(file)
    try:
        candidates = [sheets.sheet(visible, selection)] if selection else visible
        for candidate in candidates:
            page = sheets.sheet(visible, candidate.title)
            hidden = {n for col in page.column_dimensions.values() if col.hidden
                      for n in range(col.min or 1, min(col.max or 1, MAX_COLS)+1)}
            rows = []
            for i, row in enumerate(page.iter_rows(), 1):
                if page.row_dimensions[i].hidden:
                    continue
                cells = [excel_value(c) for n, c in enumerate(row, 1) if n not in hidden]
                if any(c.strip() for c in cells):
                    rows.append(cells)
            if rows:
                break
        else:
            raise ValidationError("선택한 시트에 표시할 데이터가 없습니다.")
        if not selection and page is not visible[0]:
            notes.append(f"앞 시트에 표시할 값이 없어 ‘{page.title}’ 시트를 열었습니다.")
        used = max(i for row in rows for i,v in enumerate(row,1) if v.strip())
        rows = [row[:used] for row in rows]
        if hidden or any(r.hidden for r in page.row_dimensions.values()):
            notes.append("숨긴 행과 열은 제외했습니다.")
        if page.merged_cells:
            notes.append("병합 영역은 첫 셀에만 값을 표시했습니다.")
        notes.append("보이는 셀의 값 기준입니다. 통화·백분율 등 표시 서식은 원본과 다를 수 있습니다.")
        return [{"name":page.title, "rows":rows}], [s.title for s in visible]
    finally:
        book.close()


def read_delimited(file, suffix, notes):
    data = file.read()
    try:
        raw = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        try:
            raw = data.decode("cp949")
        except UnicodeDecodeError as exc:
            raise ValidationError("UTF-8 또는 CP949 파일로 다시 저장하세요.") from exc
        notes.append("한글 CP949 문서를 인식했습니다.")
    try:
        rows = []
        for row in csv.reader(io.StringIO(raw), delimiter="\t" if suffix == "tsv" else ",", strict=True):
            if any(x.strip() for x in row):
                rows.append([sheets.text(c) for c in row])
            if len(rows) > MAX_ROWS:
                raise ValidationError("500행까지 변환할 수 있습니다.")
    except csv.Error as exc:
        raise ValidationError("구분 기호와 따옴표를 확인하세요.") from exc
    return [{"name":"원본 표", "rows":rows}]


def read_pdf(file, image, notes):
    raw = file.read()
    file.seek(0)
    pages = [] if image else views.pdf_pages(file)
    tables, lines = [], []
    if not image:
        import pdfplumber
        try:
            with pdfplumber.open(io.BytesIO(raw)) as pdf:
                for n, page in enumerate(pdf.pages, 1):
                    if len(page.edges) > 3500:
                        notes.append(f"{n}쪽은 도형이 많아 원문만 표시합니다.")
                        continue
                    for i, table in enumerate(page.extract_tables(), 1):
                        if len(table) < 2 or len(table[0]) < 2:
                            continue
                        tables.append({"name":f"{n}쪽 표 {i}", "rows":[[clean(v) for v in r] for r in table]})
        except Exception:
            # The text layer is independently available via pypdf.
            tables.clear()
            notes.append("표 경계를 읽지 못해 쪽별 텍스트만 제공합니다.")
    ocr = image or not all(p.strip() for p in pages)
    if image:
        from PIL import Image, UnidentifiedImageError
        try:
            with Image.open(io.BytesIO(raw)) as photo:
                if max(photo.size) < 1300:
                    notes.append("해상도가 낮습니다. 날짜·품번·소수점을 원본과 확인하거나 더 큰 이미지를 사용하세요.")
        except (UnidentifiedImageError, OSError):
            pass  # The installed OCR reader validates the actual input.
        except Image.DecompressionBombError as exc:
            raise ValidationError("이미지 해상도가 너무 큽니다.") from exc
    if ocr:
        try:
            scanned = scans.recognize(raw, engine=settings.BASE_DIR / ".state" / "copilot-ocr")["pages"]
        except (DocumentError, RuntimeError) as exc:
            raise ValidationError(str(exc)) from exc
        if not image and len(scanned) != len(pages):
            raise ValidationError("스캔 결과 쪽 수가 원본과 다릅니다.")
        if image:
            pages = [""] * len(scanned)
        notes.append("스캔 인식은 행 단위입니다. 숫자와 문서 번호를 원본과 대조하세요.")
    for n, page in enumerate(pages, 1):
        values = page.splitlines() if page.strip() else [line["text"] for line in scanned[n-1]["lines"]]
        content = [[str(n), str(i), clean(v)] for i, v in enumerate(values, 1) if v.strip()]
        if not content:
            raise ValidationError(f"{n}쪽에서 내용을 읽지 못했습니다. 더 선명한 원본을 선택하세요.")
        if len(content) > MAX_ROWS-1:
            raise ValidationError(f"{n}쪽의 행이 너무 많습니다. 페이지를 나눠 주세요.")
        group = {"name":f"{n}쪽 " + ("원문" if page.strip() else "OCR"),
                 "rows":[["쪽","행","인식 내용"], *content]}
        if not page.strip():
            group["review"] = []
            for j, (_, index, value) in enumerate(content, 1):
                line = scanned[n-1]["lines"][int(index)-1]
                if line.get("uncertain") or line.get("alternatives") or re.search(
                        r"번호|품번|일자|검사일|판정|수량|LOT|[0-9][.,][0-9]", value, re.I):
                    group["review"].append({"index":j, "codes":line.get("alternatives", [])})
        lines.append(group)
    if tables:
        notes.append("표 경계를 기준으로 분리했습니다. 병합 셀은 원문과 대조하세요.")
    elif not ocr:
        notes.append("뚜렷한 표 경계가 없어 원문을 쪽과 행으로 구분했습니다.")
    return tables + lines, ocr


@api_view(["POST"])
@parser_classes([MultiPartParser])
def recognize(request):
    file = views.upload(request)
    suffix = file.name.lower().rsplit(".", 1)[-1]
    notes, options, ocr = [], [], False
    if suffix == "xlsx":
        tables, options = read_excel(file, request.data.get("sheet"), notes)
    elif suffix in ("pdf", "png", "jpeg", "jpg"):
        tables, ocr = read_pdf(file, suffix != "pdf", notes)
    elif suffix in ("csv", "tsv"):
        tables = read_delimited(file, suffix, notes)
    else:
        raise ValidationError("PDF, XLSX, CSV, TSV, JPG, PNG 파일을 선택하세요.")
    validate(tables)
    record(request, "문서 표 인식", f"{suffix.upper()} · {len(tables)}개")
    return Response({"tables":tables, "sheets":options, "notes":notes, "ocr":ocr},
                    headers={"Cache-Control":"private, no-store"})


def width(s):
    return sum(2 if unicodedata.east_asian_width(c) in ("W","F") else 1 for c in s)


def spreadsheet(tables):
    book = Workbook()
    book.remove(book.active)
    for group in tables:
        name = re.sub(r'[\\/*?:\[\]]', "_", group["name"]).strip(" '")[:28] or "표"
        page = book.create_sheet(name)
        page.freeze_panes = "A2"
        page.sheet_view.showGridLines = False
        page.sheet_properties.pageSetUpPr.fitToPage = True
        page.page_setup.orientation = "landscape"
        page.page_setup.fitToWidth, page.page_setup.fitToHeight = 1, 0
        rows = group["rows"]
        widths = [min(62, max(13, max(width(v) for v in col)+4)) for col in zip(*rows)]
        for n, w in enumerate(widths, 1):
            page.column_dimensions[get_column_letter(n)].width = w
        for i, row in enumerate(rows, 1):
            height = 1
            for j, value in enumerate(row, 1):
                cell = page.cell(i, j, value)
                cell.data_type = "s"  # Identifiers and formula-like text stay literal.
                cell.font = Font(name="Malgun Gothic", size=11, bold=i==1, color="FFFFFF" if i==1 else "15344B")
                cell.fill = PatternFill("solid", fgColor="114A59" if i==1 else "EDF6F5" if i%2==0 else "FFFFFF")
                cell.alignment = Alignment(vertical="center", wrap_text=True, indent=1)
                height = max(height, sum(1 + width(line)//(widths[j-1]-3) for line in value.split("\n")))
            page.row_dimensions[i].height = min(400, max(30, 20*height+8))
    file = io.BytesIO()
    book.save(file)
    return file.getvalue()


def download(content, mime, name):
    return HttpResponse(content, content_type=mime, headers={"Content-Disposition":f'attachment; filename="{name}"',
                                                            "Cache-Control":"private, no-store"})


@api_view(["GET"])
def sample(request):
    if settings.MODE != "showcase" or settings.NIST_ONLY:
        raise NotFound()
    path = settings.BASE_DIR.parent / "backend" / "samples" / "QC-2412-003_재검사_불합격.pdf"
    if not path.is_file():
        raise NotFound()
    return download(path.read_bytes(), "application/pdf", "QC-2412-003.pdf")


@api_view(["POST"])
def export(request):
    from .table_pdf import render
    data = request.data
    if not isinstance(data, dict) or data.get("format") not in ("pdf", "xlsx"):
        raise ValidationError("내보내기 형식을 선택하세요.")
    tables = data.get("tables")
    validate(tables)
    pdf = data["format"] == "pdf"
    body = render(tables) if pdf else spreadsheet(tables)
    record(request, "표 변환", f"{data['format'].upper()} · {len(tables)}개")
    return download(body, "application/pdf" if pdf else sheets.MIME, "copilot-table." + data["format"])
