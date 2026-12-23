"""Internal measurement and drawing follow-ups. Synthetic identities never enter the ERP write pipeline."""
from django.db import IntegrityError, transaction
from django.db.models import F, Max, Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.decorators import api_view
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.response import Response

from quality.failure_agent import briefing
from quality.models import InspectionMeasurement
from .approvals import Conflict
from . import drawing_impact
from .events import record
from .models import FailureRequest
from .nist_case import enabled, failure_path
from .views import employee_view

ROUTES = {"reinspect": "품질", "hold": "영업"}
STATES = {"pending": "승인 대기", "approved": "승인 · 인계 확인 대기", "received": "인계 확인 완료",
          "cancelled": "요청 취소", "rejected": "반려"}


class Proposal(serializers.Serializer):
    measurement = serializers.IntegerField(min_value=1, max_value=2**63-1)
    kind = serializers.ChoiceField(choices=list(ROUTES))
    note = serializers.CharField(max_length=300)


class DrawingProposal(serializers.Serializer):
    drawing_run = serializers.CharField(max_length=60)
    ticket = serializers.CharField()
    kind = serializers.ChoiceField(choices=list(ROUTES))
    note = serializers.CharField(max_length=300)


class Decision(serializers.Serializer):
    version = serializers.IntegerField(min_value=1, max_value=2**31-1)
    action = serializers.ChoiceField(choices=["approve", "reject", "cancel", "receive"])
    reason = serializers.CharField(max_length=300, required=False)


def parse(request, schema):
    if not isinstance(request.data, dict) or set(request.data) - set(schema().fields):
        raise ValidationError("요청 항목을 확인하세요.")
    body = schema(data=request.data)
    body.is_valid(raise_exception=True)
    return body.validated_data


def teams(request):
    return {t.removeprefix("시연 ") for t in request.employee["teams"]}


def visible(request):
    if not enabled():
        raise NotFound()
    rows = FailureRequest.objects.order_by("-updated", "-pk")
    if request.employee.get("can_approve"):
        return rows
    return rows.filter(Q(owner=request.user) | Q(department__in=teams(request)))


def actions(request, row):
    if row.status == "pending":
        if request.user.pk == row.owner_id:
            return ["cancel"]
        if request.employee.get("can_approve"):
            return ["approve", "reject"]
    if row.status == "approved" and row.department in teams(request):
        return ["receive"]
    return []


def entry(request, row):
    return dict(id=row.run_id, number=row.pk, kind=row.kind, title=row.get_kind_display()+" 요청",
                measurement=row.measurement_id, drawing_run=row.drawing_run, department=row.department, note=row.note,
                evidence=row.evidence, status=row.status, label=STATES[row.status], version=row.version,
                updated=row.updated, mine=request.user.pk == row.owner_id, requester=row.requester,
                reviewer=row.reviewer, decision=row.decision, recipient=row.recipient,
                actions=actions(request, row))


def latest(rows):
    # One state per failure and request type, even after rejection and resubmission.
    ids = rows.order_by().values("measurement_id", "drawing_run", "kind").annotate(last=Max("pk")).values("last")
    return rows.filter(pk__in=ids)


def related(request, measurement):
    return [entry(request, row) for row in latest(visible(request).filter(measurement=measurement))]


def flow_entry(row):
    # Keep notes and ERP-related evidence out of the overview.
    if row.drawing_run:
        part, group, characteristic = row.evidence["part"], row.drawing_run, "도면 미적용"
    else:
        part, group = row.measurement.part, row.measurement.group.inspection_group_id
        characteristic = row.measurement.characteristic_name or row.measurement.characteristic_type
    return dict(id=row.run_id, number=row.pk, measurement=row.measurement_id, drawing_run=row.drawing_run,
                kind=row.kind, title=row.get_kind_display()+" 요청", department=row.department,
                status=row.status, label=STATES[row.status], version=row.version,
                requester=row.requester, reviewer=row.reviewer, recipient=row.recipient,
                decision=row.decision if row.status == "rejected" else "",
                part=part, group=group, characteristic=characteristic,
                updated=row.updated)


def flow_items(request):
    current = latest(visible(request)).select_related("measurement__group")
    return [flow_entry(row) for row in current]


def evidence(measurement, request):
    path = failure_path(measurement,request)
    report = briefing(measurement, path)
    return {"key": measurement.measurement_key, "part": measurement.part,
            "group": measurement.group.inspection_group_id, "reason": report["finding"]["reason"],
            "scenario": report["impact"]["text"], "delivery": report["impact"]["delivery"],
            "origin": "nist", "impact_origin": "simulated"}


def actor(request):
    return (request.employee.get("name") or request.employee["usr"])[:180]


def log(request, row, event):
    record(request, event, row.status, row, department=row.department, measurement=row.measurement_id,
           drawing_run=row.drawing_run, decision=row.decision, simulated=True)


def reply(payload, status=200):
    return Response(payload, status=status, headers={"Cache-Control": "private, no-store"})


@api_view(["GET", "POST"])
@employee_view
def queue(request):
    rows = visible(request)
    if request.method == "GET":
        if request.query_params.get("flow") == "1":
            return reply({"items": flow_items(request)})
        if request.query_params.get("open") == "1":
            rows = rows.filter(status__in=["pending", "approved"])
        return reply({"items": [entry(request, row) for row in rows]})

    if isinstance(request.data, dict) and "drawing_run" in request.data:
        body = parse(request, DrawingProposal)
        snapshot = drawing_impact.reviewed(request, body["drawing_run"], body["ticket"])
        target = {"drawing_run":body["drawing_run"]}
    else:
        body = parse(request, Proposal)
        measurement = get_object_or_404(InspectionMeasurement.objects.select_related("group"), pk=body["measurement"])
        snapshot = evidence(measurement,request)
        target = {"measurement":measurement}
    kind = body["kind"]
    try:
        with transaction.atomic():
            row = FailureRequest.objects.create(owner=request.user, requester=actor(request),
                kind=kind, department=ROUTES[kind], note=body["note"], evidence=snapshot, **target)
            log(request, row, row.get_kind_display()+" 요청 인계")
    except IntegrityError:
        if not FailureRequest.objects.filter(**target, kind=kind,
                                             status__in=["pending", "approved", "received"]).exists():
            raise
        raise Conflict("이 항목은 이미 같은 요청이 인계되었습니다. 변경 요청에서 진행 상태를 확인하세요.")
    return reply(entry(request, row), 201)


@api_view(["POST"])
@employee_view
def transition(request, run_id):
    row = get_object_or_404(visible(request).select_related("measurement__group"), run_id=run_id)
    body = parse(request, Decision)
    action = body["action"]
    if row.version != body["version"]:
        raise Conflict()
    if action not in actions(request, row):
        record(request, "시연 인계 처리 차단", "담당 부서·승인자 또는 상태 확인 필요", row)
        raise PermissionDenied("본인 요청 승인, 승인 전 접수 또는 담당 권한 밖의 처리는 할 수 없습니다.")
    if action in ("approve", "receive"):
        current = drawing_impact.source(row.drawing_run) if row.drawing_run else evidence(row.measurement,request)
        if current != row.evidence:
            raise Conflict("시연 근거가 바뀌었습니다. 요청을 다시 검토하세요.")

    fields = {}
    if action in ("approve", "reject"):
        if not body.get("reason"):
            raise ValidationError("처리 사유를 입력하세요.")
        fields.update(reviewer=actor(request), decision=body["reason"])
    elif action == "receive":
        fields["recipient"] = actor(request)
    status, event = {"approve": ("approved", "시연 인계 승인"), "reject": ("rejected", "시연 인계 반려"),
                     "receive": ("received", "담당 부서 인계 확인"), "cancel": ("cancelled", "시연 인계 취소")}[action]
    with transaction.atomic():
        updated = FailureRequest.objects.filter(pk=row.pk, status=row.status, version=row.version).update(
            status=status, version=F("version")+1, updated=timezone.now(), **fields)
        if not updated:
            raise Conflict()
        row.refresh_from_db()
        log(request, row, event)
    return reply(entry(request, row))
