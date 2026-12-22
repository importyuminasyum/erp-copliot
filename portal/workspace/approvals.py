"""Employee-scoped approval workflow. No client-supplied ERP actions or field values."""
from datetime import timedelta
import hashlib
import json

import httpx

from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import F
from django.utils import timezone
from rest_framework import serializers
from rest_framework.decorators import api_view, parser_classes
from rest_framework.exceptions import APIException, NotFound, PermissionDenied, ValidationError
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response
from app import changes
from app.agent.approval_rules import _approval_impact, _review_reason
from app.erp import ERPError, ERPPermissionError
from app.trace import TraceConflict
from .models import ChangeRequest
from .events import record
from .views import employee_view, parse_pdf, upload, Unreadable


class Conflict(APIException):
    status_code = 409
    default_detail = "요청 상태가 변경됐습니다. 새로고침한 뒤 확인하세요."


class Decision(serializers.Serializer):
    version = serializers.IntegerField(min_value=1)
    action = serializers.ChoiceField(choices=["approve", "reject", "recover"])
    reason = serializers.CharField(max_length=300)


def writable(request):
    return settings.MODE == "erp" and settings.ERP_WRITE and not request.employee.get("erp_read_only")


def snapshot(erp, lot, item):
    batch = erp.get_doc("Batch", lot)
    if (batch.get("name"), batch.get("item")) != (lot, item) or batch.get("disabled") not in (0, 1):
        raise Conflict("ERP LOT와 성적서 품목, 사용 중지 상태를 확인하세요.")
    impact = _approval_impact(erp, batch)
    fingerprint = hashlib.sha256(json.dumps(impact, sort_keys=True).encode()).hexdigest()
    return dict(qty=batch.get("batch_qty"), modified=batch.get("modified"), disabled=bool(batch["disabled"]),
                summary=impact["summary"], fingerprint=fingerprint)


def entry(request, row):
    mine = row.owner_id == request.user.pk
    return dict(id=row.pk, document=row.document, lot=row.lot, item=row.item, status=row.status,
                version=row.version, updated=row.updated, mine=mine, decision=row.decision,
                can_decide=not mine and request.employee.get("can_approve", False) and writable(request),
                can_recover=recoverable(row), summary=row.snapshot["summary"], qty=row.snapshot["qty"],
                checks=row.evidence["checks"], actions=[a["label"] for a in row.actions], results=row.erp_result)


def recoverable(row):
    return row.status == "uncertain" or (row.status in ("applying", "recovering") and
            row.updated < timezone.now() - timedelta(minutes=10))


def visible(request, row):
    return (row.owner_id == request.user.pk or request.employee.get("can_approve")) and bool(
        set(row.teams).intersection(request.employee["teams"]))


def accessible_requests(request):
    query = ChangeRequest.objects.order_by("-pk")
    if not request.employee.get("can_approve"):
        query = query.filter(owner=request.user)
    rows = []
    # Even the owner must still have current Batch and delivery visibility.
    for row in query.iterator(chunk_size=30):
        if not visible(request, row):
            continue
        try:
            snapshot(request.erp, row.lot, row.item)
        except (KeyError, ERPPermissionError, TraceConflict, Conflict):
            continue
        rows.append(entry(request, row))
        if len(rows) >= 30:
            break
    return rows


@api_view(["GET"])
@employee_view
def queue(request):
    return Response({"writable": writable(request), "items": accessible_requests(request)})


@api_view(["POST"])
@parser_classes([MultiPartParser])
@employee_view
def propose(request):
    preview = request.data.get("preview") == "1"
    if not preview and not writable(request):
        record(request, "변경 요청 차단", "읽기 전용")
        raise PermissionDenied("읽기 전용입니다. 변경 요청 미리보기만 가능합니다.")
    parsed, judged = parse_pdf(upload(request))
    reason = _review_reason({"extraction": parsed, "judgment": judged})
    failed = judged["failed"]
    if (reason or judged["verdict"] != "불합격" or not failed or judged["missing_required"]
            or not all(c["grounded"] for c in failed)):
        raise Unreadable(reason or "불합격 근거와 필수 검사 항목을 확인하세요.")
    f = parsed["fields"]
    lot, item, doc = f["lot_no"], f["item_code"], f["doc_no"]
    if any(len(code) > 140 for code in (lot, item, doc)):
        raise ValidationError("문서 번호를 확인하세요.")
    state = snapshot(request.erp, lot, item)
    checks = [{"reason": c["reason"], "quote": c["evidence"]["quote"]} for c in failed]
    row = ChangeRequest(owner=request.user, teams=request.employee["teams"], lot=lot, item=item, document=doc,
        evidence={"document": {"item_code": item, "doc_no": doc}, "checks": checks,
                  "failed_checks": [{"grounded": True, "pass": False, "reason": c["reason"]} for c in failed]}, snapshot=state,
        actions=changes.lot_block_actions(lot, doc, " / ".join(c["reason"] for c in failed), state["disabled"]))
    if preview:
        record(request, "변경 요청 미리보기", "확인")
        return Response(entry(request, row))
    try:
        with transaction.atomic():
            row.save(force_insert=True)
            record(request, "변경 요청 생성", "대기", row, before=state)
    except IntegrityError:
        record(request, "변경 요청 차단", "중복 요청")
        raise Conflict("진행 중인 LOT 또는 이미 반영한 문서입니다. 변경 요청을 확인하세요.")
    return Response(entry(request, row), status=201)


def move(request, row, status, label, **fields):
    with transaction.atomic():
        updated = ChangeRequest.objects.filter(pk=row.pk, version=row.version, status=row.status).update(
            version=F("version") + 1, status=status, updated=timezone.now(), **fields)
        if updated == 1:
            row.refresh_from_db()
            record(request, label, status, row, **fields)
            return
    record(request, "변경 처리 차단", "동시 처리", row)
    raise Conflict()


def confirmed(erp, row):
    """Verify the ERP state independently of the responses to the two writes."""
    batch = erp.get_doc("Batch", row.lot)
    if (batch.get("name"), batch.get("item"), batch.get("disabled")) != (row.lot, row.item, 1):
        return False
    tag = changes.marker(str(row.run_id))
    comments = erp.batch_comments(row.lot, tag)
    return (len(comments) == 1 and tag in comments[0]["content"]
            and row.document in comments[0]["content"])


@api_view(["POST"])
@employee_view
def decide(request, pk):
    if not writable(request) or not request.employee.get("can_approve"):
        record(request, "변경 처리 차단", "승인 권한 없음" if writable(request) else "읽기 전용")
        raise PermissionDenied("ERP 쓰기 설정과 승인 권한이 필요합니다.")
    data = Decision(data=request.data)
    data.is_valid(raise_exception=True)
    body = data.validated_data
    row = ChangeRequest.objects.filter(pk=pk).first()
    if not row or not visible(request, row):
        record(request, "변경 처리 차단", "조회 범위 외")
        raise NotFound()
    if row.owner_id == request.user.pk:
        record(request, "변경 처리 차단", "본인 요청", row)
        raise PermissionDenied("등록자와 다른 승인자가 처리해야 합니다.")
    recovery = body["action"] == "recover"
    if row.version != body["version"] or not (recoverable(row) if recovery else row.status == "pending"):
        record(request, "변경 처리 차단", "버전 또는 상태 불일치", row)
        raise Conflict()
    try:
        fresh = snapshot(request.erp, row.lot, row.item)
    except (ERPPermissionError, TraceConflict, KeyError, Conflict):
        record(request, "변경 처리 차단", "ERP 근거 확인 불가", row)
        raise
    if body["action"] == "reject":
        move(request, row, "rejected", "변경 요청 거절", decision=body["reason"])
        return Response(entry(request, row))
    if not recovery and fresh != row.snapshot:
        move(request, row, "stale", "ERP 변경 감지", decision="ERP 변경으로 재검사 필요")
        raise Conflict("재고, 상태 또는 영향 경로가 바뀌었습니다. 성적서를 다시 검사해 요청하세요.")

    # Claim before calling ERP. An interrupted process leaves a recoverable checkpoint.
    move(request, row, "recovering" if recovery else "applying",
         "ERP 재확인 시작" if recovery else "변경 요청 승인", decision=body["reason"])

    def checkpoint(results):
        move(request, row, "applying", "ERP 단계 결과", erp_result=results)

    try:
        # If ERP already acknowledged every step, a missing read-back is not
        # permission to send the comment again. Only recheck in this case.
        if recovery and len(row.erp_result) == len(row.actions) and all(r["ok"] for r in row.erp_result):
            results = row.erp_result
        elif recovery:
            results = changes.recover(request.erp, row)
        else:
            results = changes.apply(request.erp, row.actions, str(row.run_id), checkpoint)
    except Conflict:
        raise
    except Exception:
        move(request, row, "uncertain", "ERP 응답 미확인")
        raise Conflict("ERP 상태 확인이 필요합니다. 재확인 전 직접 반복 반영하지 마세요.")
    if len(results) == len(row.actions) and all(r["ok"] for r in results):
        try:
            verified = confirmed(request.erp, row)
        except (KeyError, ERPError, httpx.HTTPError):
            verified = False
        status = "applied" if verified else "uncertain"
    elif recovery and results and all(r["detail"].startswith("미반영 확인") for r in results):
        status = "failed"
    else:
        status = "uncertain"
    move(request, row, status, "ERP 재확인 결과" if recovery else "ERP 반영 결과", erp_result=results)
    return Response(entry(request, row))
