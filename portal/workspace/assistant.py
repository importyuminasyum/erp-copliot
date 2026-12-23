"""Route questions and uploads before considering a general model response."""
import re
from io import BytesIO
from pypdf import PdfReader
from pypdf.errors import PyPdfError
from app.agent.document import page_text
import httpx
from django.conf import settings
from rest_framework import serializers
from rest_framework.decorators import api_view, parser_classes
from rest_framework.exceptions import PermissionDenied
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response
from app.agent import guidance, inbox_chat, scans
from app.agent.business_document import DocumentError
from app.agent.compare import compare_document
from .events import record
from . import delivery, design_chat, drawings, product_chat, query_plan, query_records
from .overview import overview
from .portal_help import portal_help
from .progress import explain as explain_progress
from .views import compare_upload, employee_view, inspect_pages, inspection_result, pdf_pages, upload

HAN = re.compile(r"[\u3400-\u9fff\uf900-\ufaff\U00020000-\U000323af]")


# The migration has different page names and retention rules from the demo.
GUIDE = {
    "home": "업무 흐름에서 담당 부서의 문서 번호를 선택하세요. LOT를 알고 있다면 LOT 추적으로 공급사, 제품, 출하 고객을 확인할 수 있습니다. 확인 범위는 ERP 권한에 따라 다릅니다.",
    "compare": "구매 문서 대조는 파일 첨부에서 PDF, XLSX, CSV 또는 TSV를 선택하고 보내기를 누르세요. 발주서는 ERP 발주서와, 거래명세서는 입고 전표와 대조합니다. 자동 인식이 어려우면 문서 종류와 전표 번호를 입력하세요.",
    "chat": "업무 흐름에서 구매 부서 발주서를 선택하세요. 입고 전표와 발주 정보를 확인하고 연결된 업무에 질문할 수 있습니다.",
    "agent": "파일 첨부에서 글자가 포함된 성적서 PDF를 선택하고 보내기를 누르세요. 불합격 근거와 LOT가 확인되면 권한 설정에 따라 변경 요청을 따로 만들 수 있습니다. 스캔 인식은 검토 전용입니다.",
    "requests": "변경 요청에서 품목, LOT와 영향 범위를 확인하세요. 작성자와 다른 승인자가 검토해야 합니다. 반영 확인이 필요한 경우 사유와 함께 ERP를 다시 확인하면 누락된 이력만 보완합니다.",
    "scan": "파일 첨부에서 사진을 선택하거나 PDF 처리 방식을 스캔 인식으로 지정한 뒤 원본과 인식한 문서 번호, 수치, 단위를 모두 대조하세요. 내용을 수정하면 다시 확인해야 합니다.",
    "bom": "BOM은 제품을 만드는 데 필요한 부품과 수량을 정리한 자재명세서입니다. ‘ERP BOM 목록’으로 열람 가능한 문서를 찾고, 품번 뒤에 ‘BOM’을 붙여 구성을 확인하세요. 실제 투입은 생산 이력에서 확인합니다.",
    "quality": "업무 흐름에서 품질 문서 또는 LOT를 선택해 검사 기록을 확인하세요.",
}


def guide(text):
    answer = guidance.answer(text)
    if (answer.get("guide") or {}).get("title") == "원본 보관과 삭제 확인하기":
        answer["text"] = "이 화면은 업로드 원본을 보관하지 않습니다. 검사 이력과 변경 요청에 사용된 근거는 남습니다."
    elif answer.get("page") in GUIDE:
        answer["text"] = GUIDE[answer["page"]]
    return answer


class Message(serializers.Serializer):
    role = serializers.ChoiceField(choices=["user", "assistant"])
    content = serializers.CharField(max_length=2400)


class Question(serializers.Serializer):
    question = serializers.CharField(max_length=600)

    def validate_question(self, value):
        # Pasted chat headings may include Markdown emphasis and invisible separators.
        value = re.sub(r"[\u200b\ufeff]", "", value).strip()
        if value.startswith("**") and value.endswith("**"):
            value = value[2:-2].strip()
        if not value:
            raise serializers.ValidationError("질문을 입력하세요.")
        return value

    query_context = serializers.CharField(max_length=8192, required=False)
    drawing_context = serializers.BooleanField(required=False, default=False)
    drawing_name = serializers.CharField(max_length=255, required=False)
    previous_drawing = serializers.CharField(max_length=255, required=False)
    previous_item = serializers.CharField(max_length=140, required=False, allow_blank=True)
    history = Message(many=True, required=False, max_length=6)
    mode = serializers.ChoiceField(choices=["auto", "general", "guide"], default="auto")


def general(text, history):
    if not settings.NIST_AI:
        return None
    prompt = ("한국어로 짧고 명확하게 대화하세요. 한자나 중국어를 쓰지 마세요. "
              "실시간 ERP 데이터 조회와 변경을 할 수 없습니다. 회사 수치나 업무 처리 결과를 지어내지 마세요.")
    try:
        with httpx.Client(trust_env=False, timeout=24) as client:
            for retry in range(2):
                messages = [{"role":"system","content":prompt}, *history, {"role":"user","content":text}]
                raw = client.post("http://127.0.0.1:11486/api/chat", json={
                    "model":"qwen3.5:4b", "stream":False, "think":False, "messages":messages,
                    "options":{"temperature":0.25 if not retry else 0, "num_predict":360},
                }).raise_for_status().json()["message"]["content"]
                reply = re.sub(r"<think>.*?</think>", "", raw, flags=re.S).strip()
                if reply and not HAN.search(reply) and re.search("[가-힣]", reply):
                    return reply[:2400]
                prompt += " 답변을 자연스러운 한글로만 다시 작성하세요."
    except (httpx.HTTPError, KeyError, ValueError, TypeError):
        pass
    return None


@employee_view
def employee_answer(request, text, scope, previous_item='', drawing_name='', previous_drawing=''):
    if scope in ("release", "drawings", "design", "ecn"):
        return Response(design_chat.answer(request, text, scope, previous_item, drawing_name, previous_drawing))
    if scope == "bom_list":
        return Response(query_records.answer(request, query_plan.Plan('BOM', limit=10)))
    if scope in product_chat.LABELS:
        return Response(product_chat.answer(request, scope, previous_item))
    if scope == "delivery":
        return Response(delivery.answer(request, text, previous_item))
    if scope == "overview":
        data = overview(request)
        return message("ERPNext · 전체 업무 흐름",
                       explain_progress(data, text),
                       overview=data)
    if scope == "requests":
        from .approvals import accessible_requests
        from . import handoffs, nist_case
        demo = nist_case.enabled()
        compact = re.sub(r"\s+", "", text)
        specific = re.search("재검사|출하보류", compact)
        changes = [] if specific or "접수" in compact else accessible_requests(request)
        rows = handoffs.flow_items(request) if demo else []
        if specific and not ("재검사" in compact and "출하보류" in compact):
            kind = "hold" if "출하보류" in compact else "reinspect"
            rows = [r for r in rows if r["kind"] == kind]
        for label, state in [("반려","rejected"),("승인대기","pending"),("접수대기","approved"),
                             ("접수완료","received"),("취소","cancelled")]:
            if label in compact:
                rows = [r for r in rows if r["status"] == state]
                changes = [r for r in changes if r["status"] == state]
                break
        pending = sum(r["status"] == "pending" for r in changes)
        lines = []
        if not specific and "접수" not in compact:
            lines.append(f"열람 가능한 최근 ERP 변경 요청 {len(changes)}건 중 승인 대기 {pending}건입니다.")
        if demo:
            lines.append(f"시연 인계 {len(rows)}건 · 실제 ERP 미반영")
        if not lines and not specific:
            lines.append("이 모드에는 시연 인계 내역이 없습니다.")
        if specific:
            lines.append("불합격 항목 또는 도면 미적용 생산 건을 선택하고 근거와 담당 부서를 확인한 뒤 인계하세요." if demo else
                         "사내 모드의 ERP 변경은 성적서 원본과 승인 권한을 확인한 뒤 진행합니다.")
        record(request, "처리 현황 질문", "조회")
        return message("승인·인계 현황", "\n".join(lines), handoffs=rows,
                       changes=[{k:r[k] for k in ("id","document","lot","status")} for r in changes[:5]],
                       request_mode=True)
    if scope:
        result = inbox_chat.answer(request.erp, scope)
        if "error" in result:
            raise PermissionDenied(result["error"])
        record(request, "업무 질문", "답변")
        return Response(result)
    return Response(drawings.recent(request, text))


def message(source, text, **kwargs):
    return Response({"source": source, "text": text, **kwargs})


@employee_view
def document_answer(request, plan):
    if isinstance(plan, query_plan.Plan):
        return Response(query_records.answer(request, plan))
    return Response(plan)


def product_term(text):
    """Parse a single identifier only. Resolve actual matches using the flow's provider."""
    query = re.sub(r"\s*(?:전체\s*이력|제품\s*이력|제품\s*검색|이력|영향\s*경로|관련\s*문서|조회|검색|찾아|보여|알려)(?:해)?\s*(?:줘|주세요)?[?.!]*$", "", text.strip(), flags=re.I)
    query = re.sub(r"\s*(?:전체\s*이력|제품\s*이력|이력|영향\s*경로|관련\s*문서|조회|검색)$", "", query).strip()
    if not 1 <= len(query) <= 140:
        return None
    if query != text.strip() and re.search(r"제품\s*이력|제품\s*검색", text) and query != "제품":
        return query
    if re.fullmatch(r"(?:제품명|품번|품명|시리얼(?:\s*번호)?|LOT|EC[NR]|S/N|SERIAL)(?:\s*(?:NO\.?|번호))?[\s:#]+[\w가-힣][\w가-힣 ./-]*", query, re.I):
        return query
    if re.fullmatch(r"(?=[\w./-]*\d)[a-zA-Z0-9]+(?:[._/-][a-zA-Z0-9]+)+", query):
        return query


@api_view(["POST"])
def chat(request):
    data = Question(data=request.data)
    data.is_valid(raise_exception=True)
    body = data.validated_data
    text = body["question"]
    compact = re.sub(r"\s+", "", text)
    help_text = portal_help(compact)
    if help_text:
        record(request, "업무 안내", "답변")
        return message("AI 에이전트 · 사용 안내", help_text)
    field, explicit = product_chat.intent(text, body.get("previous_item", ""))
    if settings.NIST_ONLY and field:
        return message("NIST · 조회 범위", "실측 전용 모드에서는 ERP 제품 이력을 확인할 수 없습니다.")
    if settings.NIST_ONLY and design_chat.intent(compact):
        return message("NIST · 조회 범위", "실측 전용 모드에서는 설계 문서와 출도 기록을 확인할 수 없습니다.")
    if settings.NIST_ONLY and delivery.TERM.search(compact):
        return message("NIST · 조회 범위", "실측 전용 모드에서는 납품 여부를 확인할 수 없습니다. ERP 출하 전표와 고객 인수증이 필요합니다.")
    if settings.NIST_ONLY:
        return nist_chat(request, text, compact, body.get("history", []))
    topic = guidance.topic(text)
    explaining = re.search(r"절차|사용법|방법|어떻게|기능|메뉴|가이드|뜻|차이|뭐야|설명|이란", compact)
    if drawings.TERM.search(text) and re.search(r"찾는법|조회방법|여는법|보는법|사용법", compact):
        return message("업무 안내", "‘최근 작업 도면’ 또는 ‘JM-3 도면’처럼 입력하세요. 결과에서 원본 보기와 업무 흐름을 열 수 있습니다.")
    progress_query = re.search(r"(?:부서|설계|구매|품질|생산|영업).*(?:지연|진행률|완료율|미처리|인계|진행상황)|승인지연|부서별진행률", compact)
    whole = progress_query or re.search(r"(?:전체|전사|모든부서|타부서|다른부서|부서별|부서간|각부서).*(?:흐름|진행|현황|업무|상황|문서|지연|인계)|(?:업무흐름|진행상황|업무현황|인계지연|전체흐름)", compact)
    if re.search(r"엑셀|xlsx", compact, re.I) and re.search(r"입력|양식|옮기|전처리|채우|채워|복사|변환|매핑|붙여", compact):
        return message("엑셀 전처리", "채울 양식을 먼저 선택하고 원본 표나 텍스트를 연결하세요.", sheet=True)
    design_scope = design_chat.intent(compact)
    if not design_scope and body["drawing_context"] and design_chat.FOLLOW_RELEASE.search(compact):
        design_scope = "release"
    shipment_progress = delivery.asks_progress(compact, body.get("previous_item"))
    if body["mode"] == "guide" or (topic and explaining and not drawings.lookup(text) and not whole and not shipment_progress and not design_scope and not field
                                 and not (delivery.RECENT.search(text) and delivery.TERM.search(text))
                                 and not delivery.ASSEMBLY.search(compact)):
        record(request, "업무 안내", "답변")
        return Response(guide(text))
    if re.search(r"(?:승인|반려|삭제|중지|차단|변경|수정|적용|발송|등록|배포|출도)(?:을|를)?(?:해|시켜|하자|부탁)|바꿔|지워줘", compact):
        return message("업무 안내", "채팅으로 변경을 실행하지 않습니다. 성적서 파일을 첨부해 검사한 뒤 변경 요청에서 승인 절차를 진행하세요.")
    from . import nist_case, nist_erp
    if nist_erp.active():
        # Explicit NIST questions precede ERP's generic inspection and item routers.
        live_case = re.search(r"SIM-CASE|SIM-(?:BOX|PLATE|COVER)|정밀제어함|(?:ECR|ECN|SN)-SIM-001",compact,re.I)
        linked = re.search(r"연결|영향|고객|출하|업무흐름|가상|제품이력",compact)
        if live_case or (linked and re.search(r"NIST|실측|QIF|MTConnect",compact,re.I)):
            summary = nist_case.answer(text if live_case else nist_case.CODE+" "+text, request)
            if summary:
                record(request,"NIST 통합 시연","ERPNext 자료 확인")
                return message("ERPNext · NIST 실측 · 가상 제품 이력", summary,
                               related={"path":"/flow","query":{"productSearch":nist_case.CODE}})
        if re.search(r"NIST|실측|QIF|MTConnect|(?:Box|Cover|Plate).*(?:검사|측정|불합격|FAIL|가공)",compact,re.I):
            from quality.insights import answer
            nist_erp.snapshot(request)
            result = answer(re.sub(r"ERP(?:Next)?","",text,flags=re.I))
            if result:
                value,path,query=result
                record(request,"실측 질문","ERPNext 자료 확인")
                return message("ERPNext · NIST 제조 실측",value,related={"path":path,"query":query})
    if design_scope and field != "ecr" and not delivery.TERM.search(compact) and (not whole or design_scope == "release"):
        if not hasattr(request, "erp"):
            return message("ERP 연결 필요", "설계 자료와 도면 출도 확인은 ERP 로그인 후 이용하세요.")
        return employee_answer(request, text, design_scope, body.get("previous_item", ""),
                               body.get("drawing_name", ""), body.get("previous_drawing", ""))
    list_query = bool(re.search("목록|리스트|명단|전체",compact))
    document_query = query_plan.dated_event(compact) or not field or (field=="production" and "지시" in compact) or (
        field in ("customer","lot") and list_query and not explicit and not delivery.TERM.search(compact)
        and (not body.get("previous_item") or "전체" in compact or "고객사" in compact))
    if (hasattr(request, "erp") and document_query and not design_scope and not drawings.lookup(text)
            and not inbox_chat.intent(text) and not delivery.ASSEMBLY.search(compact)
            and not re.search("출하보류|재검사|변경요청|전체업무흐름|도면|가상제품|SIM-CASE", compact, re.I)):
        plan = query_plan.parse(request,body)
        if plan:
            return document_answer(request,plan)
    request_query = re.search(r"재검사|출하보류요청|변경요청|요청현황|반려된요청|승인대기|접수대기|접수완료|인계요청", compact)
    if hasattr(request, "erp") and not progress_query and (request_query or ("출하보류" in compact and not shipment_progress)):
        return employee_answer(request, text, "requests")
    summary = nist_case.answer(text,request)
    if summary:
        record(request, "NIST 통합 시연", "제품 이력 확인")
        return message("NIST 실측 · 가상 제품 이력", summary,
                       related={"path": "/flow", "query": {"productSearch": nist_case.CODE}})
    if field:
        if not hasattr(request, "erp"):
            return message("ERP 연결 필요", "제품 이력은 ERP 로그인 후 확인할 수 있습니다.")
        return employee_answer(request, text, field, explicit or body.get("previous_item", ""))
    if (not whole or shipment_progress or delivery.ASSEMBLY.search(compact)) and delivery.match(compact, body.get("previous_item")):
        if not hasattr(request, "erp"):
            return message("ERP 연결 필요", "납품 여부는 ERP 로그인 후 출하 전표와 고객 인수증을 확인하세요.")
        return employee_answer(request, text, "delivery", body.get("previous_item", ""))
    if hasattr(request, "erp") and not whole and not drawings.lookup(text):
        term = product_term(text)
        if term:
            from .products import candidates
            from .product_keys import Query
            result = candidates(request, Query({"q": term}))
            choices = result["candidates"]
            summary = f"‘{term}’과 일치하는 제품 {len(choices)}건입니다." if choices else f"현재 열람 범위에서 ‘{term}’에 연결된 제품을 찾지 못했습니다."
            return message("제품 통합 검색", summary + " " + (result["warning"] or ""),
                           products=choices[:8], term=term)
    scope = "overview" if whole else inbox_chat.intent(text)
    if scope or drawings.lookup(text):
        if not hasattr(request, "erp"):
            return message("ERP 연결 필요", "로컬 실습에서는 사내 자료를 조회할 수 없습니다. 부서별 시연 또는 사내 ERP 계정으로 로그인한 뒤 다시 질문하세요.")
        return employee_answer(request, text, scope)
    if topic and (guidance.QUESTION.search(text) or re.search(r"역추적|사용안내|검사절차", compact)):
        record(request, "업무 안내", "답변")
        return Response(guide(text))
    if re.search(r"성적서|스캔|문서대조|발주서대조|거래명세|OCR|PDF|엑셀", compact, re.I):
        return message("파일 첨부", "아래 파일 첨부에서 문서를 선택하세요. 성적서는 규칙으로 검사하고 구매 문서는 ERP 전표와 대조합니다.")
    if hasattr(request, "erp") and not delivery.FOLLOW.fullmatch(compact):
        plan = query_plan.fallback(request,body)
        if plan:
            return document_answer(request,plan)
    if re.search(r"발주|입고|고객|LOT|재고|생산|출하|매출|승인|결재|인계|ERP|문서|미처리|할일|도면|품번|설계|ECN|ECR|BOM|작업지시|원본", compact, re.I):
        return message("업무 안내", "‘전체 업무 흐름’을 조회하거나 내 업무 질문은 ‘오늘 할 일’, ‘미처리 문서’, ‘최근 작업 도면’처럼 입력하세요. 특정 문서나 LOT는 업무 흐름에서 선택해 질문할 수 있습니다.")
    if delivery.FOLLOW.fullmatch(compact) or delivery.TERM.search(compact):
        return message("조회 대상 확인", "확인할 품번이나 문서 번호를 알려주세요. 예를 들어 ‘JM-3 납품 확인’으로 질문하세요.")
    return conversation(request,text,body.get("history", []))


def nist_chat(request, text, compact, history):
    from quality.insights import answer
    if re.search(r"엑셀|xlsx", compact, re.I):
        return message("엑셀 전처리", "양식과 입력값을 선택하세요. 작성본은 실측 DB에 저장되지 않습니다.", sheet=True)
    if re.search(r"성적서|스캔|OCR|PDF", compact, re.I):
        return message("파일 첨부", "첨부한 파일만 따로 검사합니다. NIST 검사 기록에는 추가되지 않습니다.")
    result = answer(text)
    if result:
        value, path, query = result
        record(request, "실측 질문", "답변")
        return message("NIST · 제조 실측", value, related={"path":path,"query":query})
    return conversation(request,text,history)


def conversation(request,text,history):
    reply = general(text, history)
    record(request, "일반 대화", "답변" if reply else "응답 없음")
    if not reply:
        return Response({"detail":"로컬 모델에서 한국어 답변을 받지 못했습니다. 데이터 조회는 계속 사용할 수 있습니다."}, status=503)
    return message("로컬 Qwen3.5 4B", reply, conversational=True)


@api_view(["POST"])
@parser_classes([MultiPartParser])
def attachment(request):
    file = upload(request)
    mode = request.data.get("mode", "auto")
    if mode not in ("auto", "inspection", "compare", "scan"):
        return Response({"detail": "첨부 처리 방식을 확인하세요."}, status=400)
    suffix = file.name.lower().rsplit(".", 1)[-1]
    if mode == "scan" or (mode == "auto" and suffix in ("jpg", "jpeg", "png")):
        return read_scan(request, file.read())
    if mode == "compare":
        return compare_upload(request, file)
    if mode == "auto" and suffix in ("xlsx", "csv", "tsv"):
        if not hasattr(request, "erp"):
            return Response({"table_preview":True})
        compared = compare_upload(request, file)
        # Unknown layouts still have useful rows. Keep permission and ERP failures visible.
        if compared.status_code == 422:
            return Response({"table_preview":True, "notice":"구매 대조 미완료 · " + compared.data["detail"]})
        return compared
    if suffix != "pdf":
        return Response({"detail": "지원하는 문서 형식인지 확인하세요."}, status=422)
    pages = pdf_pages(file)
    if mode == "auto":
        file.seek(0)
        if not all(page.strip() for page in pages):
            return read_scan(request, file.read())
        header = re.sub(r"\s+", "", pages[0][:1600])
        if not re.search(r"성적서|검사표|검사결과|inspectionreport", header, re.I):
            if re.search(r"발주서|발주번호|거래명세|입고전표|납품명세|구매오더|PUR-(?:ORD|PRE)|purchaseorder", header, re.I):
                return compare_upload(request, file)
            if not re.search(r"백래시|backlash|판정|검사항목", header, re.I):
                return Response({"table_preview":True, "notice":"성적서나 구매 문서로 분류되지 않아 표와 원문을 표시합니다."})
    return inspection_result(request, *inspect_pages(pages))


@api_view(["POST"])
@parser_classes([MultiPartParser])
def scan(request):
    return read_scan(request, upload(request).read())


def read_scan(request, raw):
    try:
        result = scans.recognize(raw, engine=settings.BASE_DIR / ".state" / "copilot-ocr")
    except DocumentError as exc:
        return Response({"detail":str(exc)}, status=422)
    except RuntimeError as exc:
        return Response({"detail":str(exc)}, status=503)
    if raw.startswith(b"%PDF-"):
        # Offer embedded text separately. Never silently merge potentially conflicting readings.
        try:
            pages = page_text(PdfReader(BytesIO(raw)))
        except (PyPdfError, ValueError, OSError, IndexError, KeyError):
            pages = []
        if len(pages) == len(result["pages"]):
            for page, text in zip(result["pages"], pages):
                if text.strip() and len(text) <= 50000:
                    page["embedded"] = text
    record(request, "스캔 인식", f"{len(result['pages'])}쪽")
    return Response(result)


@api_view(["POST"])
def review(request):
    form = scans.Review.model_validate(request.data)
    try:
        data = scans.inspect(form)
        if data is None:
            if not hasattr(request, "erp"):
                raise PermissionDenied("구매 문서 대조는 ERP 로그인이 필요합니다.")
            data = {"comparison":compare_document(request.erp, "검토.csv", scans.to_table(form.pages),
                                                  form.kind, form.number)}
    except DocumentError as exc:
        return Response({"detail":str(exc)}, status=422)
    except KeyError:
        return Response({"detail":"해당 ERP 문서를 확인할 수 없습니다."}, status=404)
    record(request, "스캔 문서 검토", f"{len(form.pages)}쪽")
    return Response(data)
