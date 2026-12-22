"""General conversation has no ERP client. Scans require explicit human review."""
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
from app.agent import guidance, scans
from app.agent.business_document import DocumentError
from app.agent.compare import compare_document
from .events import record
from .views import upload

HAN = re.compile(r"[\u3400-\u9fff\uf900-\ufaff\U00020000-\U000323af]")


# The migration has different page names and retention rules from the demo.
GUIDE = {
    "home": "업무 흐름에서 담당 부서의 문서 번호를 선택하세요. LOT를 알고 있다면 LOT 추적으로 공급사, 제품, 출하 고객을 확인할 수 있습니다. 확인 범위는 ERP 권한에 따라 다릅니다.",
    "compare": "AI 에이전트 → 구매 문서 대조에서 PDF, XLSX, CSV 또는 TSV를 선택하세요. 발주서는 ERP 발주서와, 거래명세서는 입고 전표와 대조합니다. 자동 인식이 어려우면 문서 종류와 전표 번호를 입력하세요.",
    "chat": "업무 흐름에서 구매 부서 발주서를 선택하세요. 입고 전표와 발주 정보를 확인하고 연결된 업무에 질문할 수 있습니다.",
    "agent": "성적서 검사에서 글자가 포함된 PDF를 검사하세요. 불합격 근거와 LOT가 확인되면 권한 설정에 따라 변경 요청을 따로 만들 수 있습니다. 스캔 인식은 검토 전용입니다.",
    "requests": "변경 요청에서 품목, LOT와 영향 범위를 확인하세요. 작성자와 다른 승인자가 검토해야 합니다. 반영 확인이 필요한 경우 사유와 함께 ERP를 다시 확인하면 누락된 이력만 보완합니다.",
    "scan": "스캔 인식에 PDF나 사진을 올린 뒤 원본과 인식한 문서 번호, 수치, 단위를 모두 대조하세요. 내용을 수정하면 다시 확인해야 합니다.",
    "bom": "부품 소요량과 BOM 버전은 현재 ERPNext의 BOM 원본에서 확인하세요. 업무 흐름에서 LOT별 실제 연결을 추적할 수 있습니다.",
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
    history = Message(many=True, required=False, max_length=6)
    mode = serializers.ChoiceField(choices=["general", "guide"])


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


@api_view(["POST"])
def chat(request):
    data = Question(data=request.data)
    data.is_valid(raise_exception=True)
    body = data.validated_data
    text = body["question"]
    if body["mode"] == "guide":
        record(request, "업무 안내", "답변")
        return Response(guide(text))
    if re.search(r"(발주|입고|고객|LOT|재고|생산|출하|매출|승인|결재|인계|ERP|문서|미처리|할\s*일)", text, re.I):
        if re.search(r"절차|뜻|설명|기능|방법|사용법", text):
            return Response(guide(text))
        return Response({"source":"업무 안내","text":"실시간 정보는 내 업무 질문이나 업무 흐름에서 문서를 선택해 확인하세요. 일반 대화에서는 ERP를 변경하지 않습니다."})
    reply = general(text, body.get("history", []))
    record(request, "일반 대화", "답변" if reply else "응답 없음")
    if not reply:
        return Response({"detail":"로컬 모델에서 한국어 답변을 받지 못했습니다. 업무 안내와 ERP 조회는 계속 사용할 수 있습니다."}, status=503)
    return Response({"source":"로컬 Qwen3.5 4B · 일반 대화", "text":reply})


@api_view(["POST"])
@parser_classes([MultiPartParser])
def scan(request):
    try:
        raw = upload(request).read()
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
