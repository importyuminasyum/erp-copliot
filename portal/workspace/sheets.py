"""Map tabular inputs into a copy of a user's Excel template without saving files or calling a model."""
import csv
import hashlib
import io
import json
import re
import unicodedata
import zipfile
from xml.etree.ElementTree import ParseError

from django.core import signing
from django.http import HttpResponse
from openpyxl import load_workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.utils import get_column_letter
from openpyxl.utils.exceptions import InvalidFileException
from rest_framework.decorators import api_view, parser_classes
from rest_framework.exceptions import ValidationError
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response

from app.agent.business_document import FIELDS, MAX_BYTES
from .events import record

MAX_ROWS, MAX_COLS = 500, 64
MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
SALT = "workspace.excel"
EXTRA = {
    "name": ("품명","품목명","제품명","itemname"),
    "supplier": ("공급사","공급사명","공급업체","거래처","supplier"),
    "note": ("메모","비고","remarks","note"),
    "ecn": ("ecn","ecn번호","ecnno"),
}


def normalize(s):
    return re.sub(r"[\s._\-()]", "", unicodedata.normalize("NFKC", s).casefold())


ALIASES = {normalize(s):key for key, labels in {**FIELDS, **EXTRA}.items() for s in labels}


def suggest(name, columns):
    key = normalize(name)
    exact = [c["id"] for c in columns if key and normalize(c["name"]) == key]
    if exact:
        return exact[0] if len(exact) == 1 else ""
    alias = ALIASES.get(key)
    matches = [c["id"] for c in columns if alias and ALIASES.get(normalize(c["name"])) == alias]
    return matches[0] if len(matches) == 1 else ""


def integer(value, low, high):
    if type(value) is not int or not low <= value <= high:
        raise ValidationError(f"{low}~{high} 사이의 행 번호를 확인하세요.")
    return value


def text(value):
    if not isinstance(value, str) or len(value) > 4000 or ILLEGAL_CHARACTERS_RE.search(value):
        raise ValidationError("셀 값은 제어 문자 없이 4,000자까지 입력하세요.")
    return value


def display(value):
    return "" if value is None else str(value)


def workbook(file):
    if not file or not file.name.lower().endswith(".xlsx") or not 0 < file.size <= MAX_BYTES:
        raise ValidationError("8MB 이하의 XLSX 파일을 선택하세요.")
    raw = file.read(MAX_BYTES+1)
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            entries = archive.infolist()
            if len(entries) > 300 or sum(e.file_size for e in entries) > 32*1024**2:
                raise ValidationError("압축 해제한 파일이 큽니다. 필요한 시트만 남기세요.")
            if any(e.filename.lower().startswith(("xl/externallinks/", "xl/embeddings/", "xl/vbaproject",
                                                  "xl/drawings/", "xl/pivottables/", "xl/activex/"))
                   for e in entries):
                raise ValidationError("도형·피벗·매크로·외부 통합 문서 연결이 없는 표 형식의 양식을 사용하세요.")
        book = load_workbook(io.BytesIO(raw), keep_links=False)
    except (zipfile.BadZipFile, InvalidFileException, ParseError, ValueError, TypeError, IndexError,
            KeyError, OSError, EOFError, RuntimeError, OverflowError) as exc:
        raise ValidationError("암호가 없는 정상 XLSX 파일을 선택하세요.") from exc
    sheets = [s for s in book.worksheets if s.sheet_state == "visible"]
    if not sheets:
        raise ValidationError("표시 가능한 시트가 없습니다.")
    return book, sheets, hashlib.sha256(raw).hexdigest()


def sheet(sheets, name):
    selected = next((s for s in sheets if s.title == name), None) if name else sheets[0]
    if selected is None or selected.max_column > MAX_COLS or selected.max_row > MAX_ROWS:
        raise ValidationError("시트를 확인하세요. 선택한 표는 500행, 64열까지 지원합니다.")
    return selected


def pasted(raw):
    if not isinstance(raw, str) or len(raw) > 160000:
        raise ValidationError("텍스트는 16만 자까지 입력하세요.")
    if not raw.strip():
        return []
    lines = [line for line in raw.splitlines() if line.strip()]
    pairs = [re.fullmatch(r"([^:：\t,]{1,100})[:：]\s*(.*)", line) for line in lines]
    if all(pairs):
        rows = [[m[1].strip() for m in pairs], [m[2] for m in pairs]]
    else:
        try:
            rows = [row for row in csv.reader(io.StringIO(raw), delimiter="\t" if "\t" in raw else ",",
                                               strict=True) if any(v.strip() for v in row)]
        except csv.Error as exc:
            raise ValidationError("텍스트의 구분자와 따옴표를 확인하세요.") from exc
    if not 2 <= len(rows) <= MAX_ROWS or not 1 <= len(rows[0]) <= MAX_COLS or any(len(r)!=len(rows[0]) for r in rows):
        raise ValidationError("첫 행에 항목명, 다음 행에 같은 열 수의 값을 붙여 넣으세요. 또는 한 줄에 ‘품번: JM-3’처럼 입력하세요.")
    return rows


def table(rows, header):
    if not rows:
        return {"header":1, "columns":[]}, []
    if header is None:
        # Prefer a textual header to a report title or the first populated data row.
        header = max(range(1, min(20,len(rows))+1),
                     key=lambda n:sum(1 for v in rows[n-1] if isinstance(v,str) and v.strip()))
    integer(header, 1, len(rows))
    columns = [{"id":get_column_letter(i),"name":display(v).strip()[:120],"index":i-1}
               for i,v in enumerate(rows[header-1],1) if display(v).strip()]
    return {"header":header,"columns":columns}, rows[header:]


def describe(files, options):
    book, pages, fingerprint = workbook(files.get("template"))
    dest = sheet(pages, options.get("targetSheet"))
    if dest.protection.sheet:
        raise ValidationError("수정이 허용된 양식 시트를 선택하세요.")
    target, _ = table(list(dest.values),options.get("targetHeader"))
    target.update(sheet=dest.title,sheets=[s.title for s in pages])
    text_input = options.get("paste","")
    if files.get("source"):
        if text_input:
            raise ValidationError("원본 파일과 붙여 넣은 표 중 하나만 선택하세요.")
        src_book, sheets, other = workbook(files.get("source"))
        src = sheet(sheets, options.get("sourceSheet"))
        source, rows = table(list(src.values), options.get("sourceHeader"))
        source.update(sheet=src.title,sheets=[s.title for s in sheets])
        for row in src.iter_rows(min_row=source["header"]+1):
            for cell in row:
                if cell.data_type in ("f","e"):
                    raise ValidationError(f"원본 {cell.coordinate}에 수식이나 오류가 있습니다. 원본을 값으로 복사해 사용하세요.")
        fingerprint += other
        src_book.close()
    else:
        source, rows = table(pasted(text_input),1)
    rows = [row for row in rows if any(display(v).strip() for v in row)]
    if (files.get("source") or text_input) and not rows:
        raise ValidationError("원본 항목명 아래에 데이터가 없습니다.")
    for col in target["columns"]:
        col["suggested"] = suggest(col["name"], source["columns"])
    return book, dest, rows, fingerprint, {"target":target, "source":source, "rows":len(rows)}


def fill(dest, schema, rows, options):
    mapping = options.get("mapping")
    if not isinstance(mapping,dict) or not mapping:
        raise ValidationError("한 항목 이상 연결하거나 직접 입력하세요.")
    columns = {c["id"]:c for c in schema["target"]["columns"]}
    source = {c["id"]:c["index"] for c in schema["source"]["columns"]}
    start = integer(options.get("start"),schema["target"]["header"]+1,MAX_ROWS)
    end = start + max(1,len(rows)) - 1
    if end > MAX_ROWS:
        raise ValidationError("입력 결과가 500행을 넘습니다. 행 수를 줄이세요.")
    changes, skipped, protected, conflicts = [], 0, 0, 0
    for key, rule in mapping.items():
        if key not in columns or not isinstance(rule,dict):
            raise ValidationError("대상 항목을 다시 선택하세요.")
        origin = rule.get("from")
        if not isinstance(origin,str) or (origin!="manual" and origin not in source):
            raise ValidationError("연결한 원본 열을 확인하세요.")
        clean = rule.get("clean","keep")
        if clean not in ("keep","trim","squash","upper","lower"):
            raise ValidationError("텍스트 처리 방식을 확인하세요.")
        if origin == "manual":
            fixed = text(rule.get("value"))
        elif not rows:
            raise ValidationError("연결한 원본에 데이터 행이 없습니다.")
        for i, row in enumerate(rows or [[]],start):
            value = fixed if origin=="manual" else row[source[origin]]
            if isinstance(value,str):
                value = text(value)
                if clean=="trim":
                    value = value.strip()
                elif clean=="squash":
                    value = " ".join(value.split())
                elif clean=="upper":
                    value = value.upper()
                elif clean=="lower":
                    value = value.lower()
            if value is None or (isinstance(value,str) and not value.strip()):
                skipped += 1
                continue
            cell = dest[f"{key}{i}"]
            if cell.coordinate in dest.merged_cells or cell.data_type=="f" or cell.hyperlink:
                protected += 1
                continue
            if type(cell.value) is type(value) and cell.value==value:
                skipped += 1
                continue
            if cell.value is not None:
                conflicts += 1
            changes.append({"cell":cell.coordinate,"field":columns[key]["name"],
                            "before":display(cell.value),"after":display(value),
                            "origin":"직접 입력" if origin=="manual" else origin+"열"})
            cell.value = value
            # Text remains literal, including a leading '=' or a value such as '#N/A'.
            if isinstance(value,str):
                cell.data_type = "s"
    if not changes:
        raise ValidationError("변경할 값이 없습니다. 빈 값, 동일한 값, 수식, 링크, 병합 셀은 건너뜁니다.")
    changes.sort(key=lambda c:(dest[c["cell"]].row, dest[c["cell"]].column))
    return {"changes":changes,"skipped":skipped,"protected":protected,"conflicts":conflicts}


@api_view(["POST"])
@parser_classes([MultiPartParser])
def convert(request):
    action = request.data.get("action")
    raw = request.data.get("options","")
    try:
        options = json.loads(raw)
    except (TypeError,ValueError,RecursionError):
        raise ValidationError("양식 설정을 확인하세요.")
    if action not in ("inspect","preview","export") or not isinstance(options,dict):
        raise ValidationError("처리 단계를 확인하세요.")
    book, dest, rows, fingerprint, schema = describe(request.FILES,options)
    try:
        if action=="inspect":
            return Response(schema)
        result = fill(dest,schema,rows,options)
        digest = hashlib.sha256((fingerprint+raw).encode()).hexdigest()
        check = [request.user.pk,digest]
        if action=="preview":
            return Response({**result, "token":signing.dumps(check,salt=SALT)})
        try:
            valid = signing.loads(request.data.get("token",""),salt=SALT,max_age=1800)==check
        except signing.BadSignature:
            valid = False
        if not valid:
            raise ValidationError("양식이나 입력이 변경되었습니다. 미리보기를 다시 확인하세요.")
        if result["conflicts"] and request.data.get("overwrite")!="yes":
            raise ValidationError("기존 값을 바꿀 셀을 확인하세요.")
        out = io.BytesIO()
        book.save(out)
        record(request,"엑셀 양식 채우기",f"{len(result['changes'])}셀")
        response = HttpResponse(out.getvalue(),content_type=MIME)
        response["Content-Disposition"] = 'attachment; filename="copilot-filled.xlsx"'
        response["Cache-Control"] = "no-store"
        return response
    finally:
        book.close()
