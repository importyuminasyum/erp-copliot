"""DRF boundary for the existing read-only ERPNext and document services."""
from functools import wraps
from io import BytesIO

from django.conf import settings
from rest_framework.decorators import api_view, parser_classes
from rest_framework.exceptions import APIException, NotFound, PermissionDenied, ValidationError
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response
from pypdf import PdfReader
from pypdf.errors import PyPdfError

from app import auth, home
from app.agent import inbox_chat, workcase_chat
from app.agent.business_document import MAX_BYTES, DocumentError
from app.agent.compare import compare_document
from app.agent.document import page_text
from app.agent.extract import extract
from app.agent.judge import judge_extraction
from app.agent.recommend import recommend
from app.erp import active_client
from app.flow import erpnext, workcases
from app.flow.builder import build_flow
from app.flow.case_print import OriginalRef, read_print
from app.flow.workcase_model import valid_number
from app.flow_progress import with_progress
from app.trace import summarize
from . import drawings
from .events import record
from .models import Activity, ChangeRequest


def progress(erp, case):
    result = with_progress(erp, case)
    if settings.MODE == "showcase":
        for task in result["progress"]["tasks"]:
            for field in ("from_team", "to_team"):
                if task.get(field):
                    task[field] = task[field].removeprefix("시연 ")
    return result


def employee_view(func):
    @wraps(func)
    def scoped(request, *args, **kwargs):
        if settings.MODE == "local" or not hasattr(request, "erp"):
            raise PermissionDenied("현재는 제조 실측 전용 모드입니다.")
        who = auth.identity.set(request.employee)
        client = active_client.set(request.erp)
        try:
            return func(request, *args, **kwargs)
        except KeyError:
            raise NotFound("현재 계정으로 확인 가능한 ERP 문서가 없습니다.")
        finally:
            active_client.reset(client)
            auth.identity.reset(who)
    return scoped


@api_view(["GET"])
@employee_view
def inbox(request):
    if request.query_params:
        page = home.InboxPage(**request.query_params.dict())
        return Response(home.inbox_page(request.erp, page))
    return Response(home.inbox(request.erp))


@api_view(["GET"])
@employee_view
def flow(request):
    case = workcases.CaseRef(**request.query_params.dict())
    data = progress(request.erp, workcases.workflow(request.erp, case))
    from . import release_demo
    if case.team == "설계" and release_demo.enabled(case.number):
        if any(step.get("kind") == "drawing" and step.get("number") == release_demo.SCENARIO["file"]
               for step in data.get("steps", [])):
            data["drawing_demo_item"] = case.number
    record(request, "부서 흐름 조회", "확인")
    return Response(data)


@api_view(["GET"])
@employee_view
def original(request):
    ref = OriginalRef(**request.query_params.dict())
    printed = read_print(request.erp, ref)
    record(request, "ERP 인쇄본 열람", "확인")
    return Response({"print": printed})


@api_view(["GET"])
@employee_view
def batch(request):
    from .product_erp import Access
    from .shipments import component
    data = batch_data(request)
    outputs = {row["id"] for row in data.get("outputs", []) if row.get("shipping_status") == "none"}
    if outputs:
        access = Access(request)
        products = {}
        for node in data.get("trace", {}).get("nodes", []):
            if node["id"] not in outputs or node.get("shipped") or node.get("shipping_status") != "none":
                continue
            code = node.get("item_code")
            if code not in products:
                products[code] = component(access, code, finished=True)
            for path in products[code]:
                if (path["serial"] == node.get("label") and path["entry"] == node.get("made_by")
                        and path.get("progress")):
                    node["shipment_progress"] = path["progress"]
    record(request, "LOT 추적", "확인")
    return Response(data)


def batch_data(request):
    lot = request.query_params.get("lot")
    if not valid_number(lot):
        raise ValidationError("LOT 번호를 확인하세요.")
    facts = erpnext.collect(request.erp, lot)
    actions = []
    if any(q.get("result") == "불합격" for q in facts["inspections"]):
        supplier = next((r["supplier"] for r in facts["receipts"] if r.get("supplier")), "")
        actions = recommend(lot, facts["lot"]["item_code"], facts["lot"].get("qty"),
                            supplier, summarize(facts["impact"]), [])
    # Use only portal requests for the currently readable LOT, item and team.
    from .approvals import visible
    statuses = {"pending":"대기", "applying":"반영 중", "applied":"승인·반영", "rejected":"거절",
                "uncertain":"반영 확인 필요", "recovering":"재확인 중", "failed":"미반영", "stale":"재검사 필요"}
    requests = [
        dict(id=row.pk, status=statuses[row.status], target=row.target, kind=row.kind,
             evidence=row.evidence, created_at=row.created.isoformat(), title="LOT 사용 중지 및 이력")
        for row in ChangeRequest.objects.filter(lot=lot, item=facts["lot"]["item_code"]).order_by("-pk")
        if visible(request, row)
    ]
    return progress(request.erp, build_flow(facts, requests, actions))


@api_view(["GET"])
@employee_view
def batch_original(request):
    from django.http import HttpResponse
    from app.flow.original import read_original
    query = request.query_params
    doc = next((row for row in batch_data(request)["docs"] if row["id"] == query.get("id")), None)
    if not doc or not query.get("number"):
        raise NotFound("현재 LOT의 연결 문서를 확인하세요.")
    try:
        mime, content = read_original(request.erp, doc, query["number"])
    except ValueError:
        return Response({"detail": "표시할 수 없는 첨부 형식입니다."}, status=415)
    record(request, "LOT 원본 열람", "확인")
    if mime == "print":
        return Response({"print": content})
    return HttpResponse(content, content_type=mime)


@api_view(["POST"])
@employee_view
def ask(request):
    data = request.data
    if not isinstance(data, dict) or not isinstance(data.get("question"), str) or not 0 < len(data["question"].strip()) <= 500:
        raise ValidationError("질문을 500자 이내로 입력하세요.")
    question = data["question"].strip()
    if "team" in data or "number" in data:
        ref = workcases.CaseRef(team=data.get("team"), number=data.get("number"))
        result = workcase_chat.answer(request.erp, ref, question)
        if ref.team == "설계" and "case_focus" in result:
            from . import design_chat, release_demo
            if release_demo.enabled(ref.number) and design_chat.intent("".join(question.split())) == "release":
                response = design_chat.answer(request, ref.number + " 도면 출도 확인", "release", ref.number)
                if any(row.get("drawing_demo") for row in response["drawings"]):
                    result = response
    elif drawings.lookup(question):
        return Response(drawings.recent(request, question))
    else:
        scope = inbox_chat.intent(question)
        if not scope:
            raise ValidationError("최근 작업 도면, 내 할 일, 인계받은 업무, 미처리 문서 또는 기한이 지난 업무를 질문하세요.")
        result = inbox_chat.answer(request.erp, scope)
    if "error" in result:
        raise PermissionDenied(result["error"])
    record(request, "업무 질문", "답변")
    return Response(result)


def upload(request):
    file = request.FILES.get("file")
    if not file or file.size > MAX_BYTES:
        raise ValidationError("8MB 이하 파일을 한 개 선택하세요.")
    return file


@api_view(["POST"])
@parser_classes([MultiPartParser])
def compare(request):
    return compare_upload(request, upload(request))


@employee_view
def compare_upload(request, file):
    try:
        result = compare_document(request.erp, file.name, file.read(MAX_BYTES + 1),
                                  request.data.get("kind", ""), request.data.get("number", ""))
    except DocumentError as exc:
        return Response({"detail": str(exc)}, status=422)
    record(request, "구매 문서 대조", result["status"])
    return Response(result)


class Unreadable(APIException):
    status_code = 422


def pdf_pages(file):
    try:
        doc = PdfReader(BytesIO(file.read(MAX_BYTES + 1)))
        if doc.is_encrypted or not 1 <= len(doc.pages) <= 5:
            raise ValidationError("암호가 없는 5쪽 이내의 성적서를 사용하세요.")
        pages = page_text(doc)
    except (PyPdfError, ValueError, OSError, IndexError, KeyError):
        raise Unreadable("PDF를 읽을 수 없습니다.")
    return pages


def parse_pdf(file):
    return inspect_pages(pdf_pages(file))


def inspect_pages(pages):
    if not all(p.strip() for p in pages):
        raise Unreadable("텍스트가 없는 페이지가 있어 원본 검토가 필요합니다.")
    parsed = extract(pages)
    return parsed, judge_extraction(parsed)


@api_view(["POST"])
@parser_classes([MultiPartParser])
def inspect_pdf(request):
    parsed, judged = parse_pdf(upload(request))
    return inspection_result(request, parsed, judged)


def inspection_result(request, parsed, judged):
    record(request, "성적서 규칙 검사", judged["verdict"])
    return Response({"fields": parsed["fields"], "judgment": judged})


@api_view(["GET"])
def history(request):
    return Response(list(Activity.objects.filter(actor=request.user, action__in=[
        "문서 표 인식", "표 변환", "ERP 인쇄본 열람", "LOT 원본 열람", "전체 흐름 조회", "엑셀 양식 채우기", "도면 조회", "도면 원본 열람", "구매 문서 대조", "성적서 규칙 검사", "스캔 인식", "스캔 문서 검토",
        "변경 요청 미리보기", "변경 요청 생성", "재검사 요청 인계", "출하 보류 요청 인계"
    ]).order_by("-pk").values(
        "action", "outcome", "at")[:30]))
