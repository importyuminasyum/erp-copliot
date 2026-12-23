"""Incoming quality inspection drafts only. No submit, stock changes or automatic retries."""
from decimal import Decimal
import hashlib

import httpx
from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import F
from django.utils import timezone
from rest_framework.decorators import api_view, parser_classes
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response

from app.erp import ERPError, ERPPermissionError
from app.flow.workcase_model import valid_number
from .approvals import Conflict, writable
from .events import record
from .inspection_source import extract_report, require
from .models import InspectionDraft
from .views import employee_view, upload

QI = "Quality Inspection"
PR = "Purchase Receipt"
SPEC = "백래시 (arcmin)"


def enabled(request):
    if settings.MODE == "recording":
        from .recording import participant
        return participant(request)
    return writable(request) and settings.INSPECTION_TEAM in request.employee["teams"]


def check_batch(erp, report):
    batch = erp.get_doc("Batch", report["lot"])
    require(batch.get("name") == report["lot"] and batch.get("item") == report["item"],
            "ERP LOT의 품번과 성적서 품번이 일치하지 않습니다.")
    return batch.get("modified")


def check_receipt(erp, report):
    stamp = check_batch(erp, report)
    ref = report["receipt"]
    receipt = erp.get_doc(PR, ref)
    lines = [r for r in receipt["items"] if r.get("item_code") == report["item"]]
    require(receipt["name"] == ref and receipt.get("docstatus") == 0 and not receipt.get("is_return")
            and len(lines) == 1 and lines[0].get("batch_no") == report["lot"]
            and not lines[0].get("quality_inspection") and report["size"] <= float(lines[0]["qty"]),
            "해당 품번·LOT가 한 행에 있는 미검사 입고 초안과 표본 수를 확인하세요.")
    return [stamp, receipt["modified"]]


def check_duplicate(erp, report):
    filters = [["reference_type", "=", PR], ["reference_name", "=", report["receipt"]],
               ["item_code", "=", report["item"]], ["docstatus", "<", 2]]
    if erp.get_list(QI, filters=filters, fields=["name"], limit=1):
        raise Conflict("이미 같은 입고 건에 품질검사가 있습니다.")


@api_view(["POST"])
@parser_classes([MultiPartParser])
@employee_view
def prepare(request):
    send = request.data.get("action") == "request"
    if send and not enabled(request):
        raise PermissionDenied("품질 부서의 쓰기 허용 계정으로 요청하세요.")
    report, digest = extract_report(upload(request))
    if settings.MODE == "recording":
        from .recording import check_source
        check_source(request, report, digest)
    if not send:
        check_batch(request.erp, report)
        record(request, "품질검사 등록 미리보기", "품번·LOT 대조")
        return Response(dict(report=report, writable=enabled(request), demo=settings.MODE == "showcase"))
    ref, size = request.data.get("receipt", ""), request.data.get("size", "")
    require(request.data.get("confirmed") == "1" and valid_number(ref)
            and size.isascii() and size.isdigit() and 0 < len(size) <= 6 and int(size) > 0,
            "원본 대조, 입고 초안 번호와 검사 표본 수를 확인하세요.")
    if settings.MODE == "recording" and (ref != settings.TAKE["receipt"] or size != "1"):
        raise PermissionDenied("이번 촬영의 입고 초안과 표본 수만 사용할 수 있습니다.")
    report.update(receipt=ref, size=int(size))
    report["stamps"] = check_receipt(request.erp, report)
    check_duplicate(request.erp, report)
    try:
        with transaction.atomic():
            row = InspectionDraft.objects.create(owner=request.user, document=report["document"],
                    receipt=ref, report=report, fingerprint=digest)
            record(request, "품질검사 등록 요청", "pending", row)
    except IntegrityError:
        raise Conflict("같은 성적서 또는 입고 건의 요청이 있습니다. 요청·승인을 확인하세요.")
    return Response(dict(id=row.pk, status=row.status), status=201)


def can_decide(request, row):
    return request.employee.get("can_approve") and row.owner_id != request.user.pk


@api_view(["GET"])
@employee_view
def queue(request):
    result = []
    if enabled(request):
        rows = InspectionDraft.objects.order_by("-updated")
        if settings.MODE == "recording":
            rows = rows.filter(receipt=settings.TAKE["receipt"], fingerprint=settings.TAKE["digest"])
        if not request.employee.get("can_approve"):
            rows = rows.filter(owner=request.user)
        for row in rows[:30]:
            try:
                check_batch(request.erp, row.report)
                request.erp.get_doc(PR, row.receipt)
                if row.erp_name:
                    request.erp.get_doc(QI, row.erp_name)
            except (KeyError, ERPPermissionError):
                continue
            result.append(dict(id=row.pk, report=row.report, status=row.status, name=row.erp_name,
                               decide=row.status == "pending" and can_decide(request, row)))
    return Response(result)


def payload(row, inspector):
    r = row.report
    backlash, motion, visual = r["checks"]
    note = (f'{r["document"]} · 로스트 모션 {motion["measured"]} arcmin · 외관 {visual["measured"]}'
            f' · Copilot {row.run_id}')
    return dict(docstatus=0, inspection_type="Incoming", reference_type=PR, reference_name=row.receipt,
                item_code=r["item"], batch_no=r["lot"], report_date=r["day"], sample_size=r["size"],
                inspected_by=inspector, remarks=note,
                readings=[dict(specification=SPEC, numeric=1, min_value=0, max_value=1,
                               reading_1=backlash["measured"])])


def write_draft(erp, row, user, file):
    doc = payload(row, user)
    created = erp._request("POST", "/api/resource/Quality Inspection", json=doc)["data"]
    if not valid_number(created.get("name")):
        raise ERPError("문서 번호 확인 필요")
    row.erp_name = created["name"]
    saved = erp.get_doc(QI, row.erp_name)
    expected = "Rejected" if row.report["verdict"] == "불합격" else "Accepted"
    lines = saved.get("readings") or []
    if (saved.get("name") != row.erp_name or saved.get("status") != expected
            or any(saved.get(k) != v for k, v in doc.items() if k != "readings")
            or len(lines) != 1 or lines[0].get("specification") != SPEC
            or Decimal(str(lines[0]["reading_1"])) != Decimal(doc["readings"][0]["reading_1"])):
        raise ERPError("등록값 확인 필요")
    file.seek(0)
    filename = row.document + "." + row.report["extension"]
    attached = erp._request("POST", "/api/method/upload_file",
            data={"doctype":QI, "docname":row.erp_name, "is_private":"1"},
            files={"file":(filename, file.read())})["message"]
    if not valid_number(attached.get("name")):
        raise ERPError("첨부 확인 필요")
    info = erp.get_doc("File", attached["name"])
    url = info.get("file_url", "")
    if (info.get("attached_to_doctype") != QI or info.get("attached_to_name") != row.erp_name
            or info.get("is_private") != 1 or not url.startswith("/private/files/")
            or hashlib.sha256(erp.get_file(url)).hexdigest() != row.fingerprint):
        raise ERPError("첨부 확인 필요")


@api_view(["POST"])
@parser_classes([MultiPartParser])
@employee_view
def decide(request, pk):
    if not enabled(request) or not request.employee.get("can_approve"):
        raise PermissionDenied("품질 승인 권한이 필요합니다.")
    row = InspectionDraft.objects.filter(pk=pk).first()
    if not row:
        raise NotFound()
    if settings.MODE == "recording":
        from .recording import check_target
        check_target(request, row)
    if not can_decide(request, row):
        raise PermissionDenied("작성자는 직접 승인할 수 없습니다.")
    if row.status != "pending":
        raise Conflict()
    action = request.data.get("action")
    reason = request.data.get("reason", "").strip()
    require(action in ("approve", "reject") and 0 < len(reason) <= 300, "처리 사유를 확인하세요.")
    check_batch(request.erp, row.report)
    request.erp.get_doc(PR, row.receipt)
    if action == "approve":
        file = upload(request)
        report, digest = extract_report(file)
        require(digest == row.fingerprint and all(row.report[k] == v for k, v in report.items()),
                "요청에 사용한 원본 파일과 일치하지 않습니다.")
        if check_receipt(request.erp, row.report) != row.report["stamps"]:
            raise Conflict("입고 또는 LOT가 변경됐습니다. 반려 후 다시 요청하세요.")
        check_duplicate(request.erp, row.report)
    row.status = "rejected" if action == "reject" else "applying"
    with transaction.atomic():
        if not InspectionDraft.objects.filter(pk=pk, status="pending").update(
                status=row.status, version=F("version")+1, updated=timezone.now()):
            raise Conflict()
        row.version += 1
        record(request, "품질검사 반려" if action == "reject" else "품질검사 승인", row.status, row, decision=reason)
    if action == "approve":
        try:
            write_draft(request.erp, row, request.employee["usr"], file)
            row.status = "applied"
        except (ERPError, httpx.HTTPError, KeyError, ValueError, TypeError, ArithmeticError):
            # A timeout can follow a committed write. Never repeat POST automatically.
            row.status = "uncertain"
        with transaction.atomic():
            row.version += 1
            row.save()
            record(request, "품질검사 초안·첨부 확인", row.status, row)
    return Response(dict(status=row.status, name=row.erp_name))
