"""An explicitly started recording server can act on just its own incoming inspection."""
import hashlib
import os

from django.conf import settings
from django.http import HttpResponse, HttpResponseForbidden
from rest_framework.decorators import api_view
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response

from .models import InspectionDraft
from .session import demo_account
from .views import employee_view

ADDRESS = "127.0.0.1:18351"
ERP = "http://127.0.0.1:18348"
AUTHOR = "eta-quality@example.com"
MANAGER = "eta-manager@example.com"


class LoopbackOnly:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if (settings.MODE != "recording" or not settings.TAKE
                or request.META.get("REMOTE_ADDR") != "127.0.0.1"
                or request.get_host() != ADDRESS or os.getenv("ERP_URL") != ERP
                or (request.method not in ("GET", "HEAD") and
                    request.headers.get("Origin") != "http://" + ADDRESS)):
            return HttpResponseForbidden("전용 녹화 서버에서만 사용할 수 있습니다.")
        return self.get_response(request)


def login_account(request):
    key = request.data.get("key")
    if set(request.data) != {"key"} or key not in ("quality", "manager"):
        raise PermissionDenied("품질 등록자 또는 승인자를 선택하세요.")
    return demo_account(key)


def participant(request):
    return (settings.MODE == "recording" and bool(settings.TAKE) and settings.ERP_WRITE
            and os.getenv("ERP_URL") == ERP and request.erp.url == ERP
            and request.employee["usr"] in (AUTHOR, MANAGER)
            and "시연 품질" in request.employee["teams"] and not request.employee.get("erp_read_only"))


def check_source(request, report, digest):
    take = settings.TAKE
    if (not participant(request) or request.employee["usr"] != AUTHOR
            or digest != take["digest"] or report != take["report"]):
        raise PermissionDenied("품질 등록자가 이번 촬영용 PDF로만 요청할 수 있습니다.")


def check_target(request, row):
    take = settings.TAKE
    if (not participant(request) or request.employee["usr"] != MANAGER
            or row.fingerprint != take["digest"] or row.receipt != take["receipt"]
            or row.report["size"] != 1 or row.report["receipt"] != take["receipt"]
            or any(row.report[k] != v for k, v in take["report"].items())):
        raise PermissionDenied("이번 촬영용 승인 건만 처리할 수 있습니다.")


def pdf(raw):
    name = settings.TAKE["report"]["document"]
    return HttpResponse(raw, content_type="application/pdf",
                        headers={"Content-Disposition":f'inline; filename="{name}.pdf"'})


@api_view(["GET"])
@employee_view
def source(request):
    if not participant(request):
        raise PermissionDenied()
    return pdf(settings.TAKE["pdf"])


def verified(request):
    take = settings.TAKE
    row = InspectionDraft.objects.filter(receipt=take["receipt"], fingerprint=take["digest"], status="applied").first()
    if not row:
        raise PermissionDenied("승인 후 저장된 첨부가 없습니다.")
    check_target(request, row)
    erp = request.erp
    doc = erp.get_doc("Quality Inspection", row.erp_name)
    if (doc.get("name") != row.erp_name or doc.get("docstatus") != 0
            or doc.get("reference_name") != row.receipt or doc.get("reference_type") != "Purchase Receipt"
            or doc.get("batch_no") != row.report["lot"] or doc.get("item_code") != row.report["item"]
            or str(row.run_id) not in doc.get("remarks", "")):
        raise PermissionDenied("ERP 초안이 변경됐습니다. 원본 전표를 확인하세요.")
    files = erp.get_list("File", filters=[["attached_to_doctype","=","Quality Inspection"],
            ["attached_to_name","=",row.erp_name], ["file_name","=",row.document+".pdf"]],
            fields=["file_name","is_private","file_url"], limit=2)
    if len(files) != 1 or files[0]["is_private"] != 1 or not files[0]["file_url"].startswith("/private/files/"):
        raise PermissionDenied("비공개 첨부를 확인하세요.")
    raw = erp.get_file(files[0]["file_url"])
    if hashlib.sha256(raw).hexdigest() != row.fingerprint:
        raise PermissionDenied("첨부와 원본이 다릅니다.")
    return doc, raw


@api_view(["GET"])
@employee_view
def current(request):
    if not participant(request):
        raise PermissionDenied()
    t = settings.TAKE
    manager = request.employee["usr"] == MANAGER
    row = InspectionDraft.objects.filter(receipt=t["receipt"], fingerprint=t["digest"]).order_by("-pk").first()
    response = dict(manager=manager, receipt=t["receipt"], report=t["report"],
                    status=row.status if row else "", saved=None)
    if row and manager and row.status == "applied":
        doc, _ = verified(request)
        response["saved"] = dict(name=doc["name"], reading=doc["readings"][0]["reading_1"],
                                 verdict=doc["status"], samples=doc["sample_size"])
    return Response(response)


@api_view(["GET"])
@employee_view
def attachment(request):
    if not participant(request) or request.employee["usr"] != MANAGER:
        raise PermissionDenied()
    return pdf(verified(request)[1])
