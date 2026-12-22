"""Read employee-visible drawing attachments. A search result is not a production release."""
import re
from urllib.parse import urljoin

from django.core import signing
from django.http import HttpResponse
from rest_framework.decorators import api_view
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.response import Response

from app.erp import ERPPermissionError
from app.flow.engineering_cases import is_drawing
from app.flow.original import read_original
from app.flow.workcase_model import read, valid_number
from .events import record

PARENTS = {"Item": "품목", "BOM": "BOM", "Work Order": "작업 지시"}
SCAN_LIMIT = 100
RESULT_LIMIT = 5
SALT = "workspace.drawing"
TERM = re.compile(r"도\s*면|작업도(?!구)|\bdrawings?\b|\bdwg\b", re.I)
CODE = re.compile(r"(?<![A-Z0-9])(?:[A-Z0-9]+[-_])+[A-Z0-9]+(?![A-Z0-9])", re.I)


def lookup(text):
    return bool(TERM.search(text) and not re.search(
        r"삭제|수정해|바꿔|지워|발송|배포해|승인해|등록해|그려|만들어|그리는|사용법|방법|뜻|이란", re.sub(r"\s+", "", text)))


def resolve(erp, file_id):
    file, denied = read(erp, "File", file_id)
    if not file or file.get("is_folder") or not is_drawing(file.get("file_name") or ""):
        return None, denied
    kind, name = file.get("attached_to_doctype"), file.get("attached_to_name")
    if kind not in PARENTS:
        return None, True
    parent, denied = read(erp, kind, name)
    if not parent:
        return None, denied
    code = name if kind == "Item" else parent.get("item" if kind == "BOM" else "production_item")
    if not valid_number(code):
        return None, True
    item = parent
    if kind != "Item":
        item, denied = read(erp, "Item", code)
        if not item:
            return None, denied
    return (file, code, item.get("item_name") or ""), False


def describe(request, file, part, title):
    kind, parent = file["attached_to_doctype"], file["attached_to_name"]
    filename = file["file_name"]
    stamp = file.get("modified") or ""
    preview = None
    if file.get("file_url") and filename.lower().endswith((".pdf", ".png", ".jpg", ".jpeg")):
        preview = signing.dumps([request.user.pk, file["name"], stamp], salt=SALT)
    return {"title": filename, "item": part, "description": title,
                  "parent": f"{PARENTS[kind]} {parent}", "modified": stamp,
                  "preview": preview, "team": "생산" if kind == "Work Order" else "설계",
                  "number": parent if kind == "Work Order" else part}

def content(erp, file):
    key = file["name"]
    doc = {"numbers": [key], "where": "erp_file", "url": urljoin(erp.url, file.get("file_url") or "")}
    return read_original(erp, doc, key)


def recent(request, text):
    mine = bool(re.search(r"내가|제가|본인|(?:^|\s)(?:내|제)\s", text))
    filters = [["attached_to_doctype", "in", list(PARENTS)]]
    if mine:
        filters.append(["modified_by", "=", request.employee["usr"]])
    try:
        candidates = request.erp.get_list("File", filters=filters, fields=["name", "file_name", "modified"],
                                          limit=SCAN_LIMIT + 1, recent=True)
    except ERPPermissionError:
        raise PermissionDenied("ERP에서 도면 첨부 목록을 열 수 없습니다. 파일 열람 권한을 확인하세요.")
    code = CODE.search(text)
    query = code[0].casefold() if code else ""
    limited = len(candidates) > SCAN_LIMIT
    items = []
    checked = 0
    for candidate in candidates[:SCAN_LIMIT]:
        if not is_drawing(candidate.get("file_name") or ""):
            continue
        if checked >= 20:
            limited = True
            break
        checked += 1
        result, denied = resolve(request.erp, candidate.get("name"))
        limited |= denied
        if not result:
            continue
        file, part, title = result
        if mine and file.get("modified_by") != request.employee["usr"]:
            continue
        parent, filename = file["attached_to_name"], file["file_name"]
        if query and query not in (part.casefold(), parent.casefold()) and query not in filename.casefold():
            continue
        items.append(describe(request, file, part, title))
        if len(items) == RESULT_LIMIT:
            break
    items.sort(key=lambda row: row["modified"], reverse=True)
    subject = "내가 마지막으로 수정한 도면" if mine else "열람 가능한 도면"
    msg = (f"{subject} 중 최근 {len(items)}건입니다. 첨부 파일 수정일 기준이며 생산 적용 여부는 ECN에서 확인하세요."
           if items else "현재 조회 범위에서 조건에 맞는 도면을 찾지 못했습니다. 품번이나 설계 문서의 첨부를 확인하세요.")
    if limited:
        msg += "\n최근 첨부 100건과 열람 권한 범위에서 확인한 결과입니다. 일부 자료는 제외됐을 수 있습니다."
    record(request, "도면 조회", f"{len(items)}건")
    return {"source": "ERPNext · 도면 조회", "text": msg, "drawings": items}


@api_view(["GET"])
def original(request):
    if not hasattr(request, "erp"):
        raise PermissionDenied("ERP 로그인이 필요합니다.")
    unavailable = "도면을 다시 검색하고 현재 열람 권한을 확인하세요."
    try:
        uid, key, modified = signing.loads(request.query_params.get("ref", ""), salt=SALT, max_age=1800)
    except signing.BadSignature:
        raise NotFound(unavailable)
    if uid != request.user.pk:
        raise NotFound(unavailable)
    try:
        result, _ = resolve(request.erp, key)
        if not result or (result[0].get("modified") or "") != modified:
            raise NotFound(unavailable)
        file = result[0]
        mime, raw = content(request.erp, file)
    except KeyError:
        raise NotFound(unavailable)
    except ValueError:
        return Response({"detail": "PDF, PNG, JPG 도면만 미리 볼 수 있습니다."}, status=415)
    record(request, "도면 원본 열람", "확인")
    return HttpResponse(raw, content_type=mime)
