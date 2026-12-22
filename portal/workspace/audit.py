"""Supervisor-only operations report over the current portal database."""
import csv
from datetime import timedelta
from django.db.models import Count
from django.http import HttpResponse
from django.utils import timezone
from rest_framework.decorators import api_view
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response
from .events import record
from .models import Activity, ChangeRequest
from .views import employee_view

STATES = {"approved":"시연 승인", "received":"인계 확인", "cancelled":"요청 취소", "pending":"승인 대기", "applied":"반영 완료", "applying":"반영 중", "recovering":"재확인 중",
          "uncertain":"반영 확인 필요", "rejected":"거절", "failed":"미반영", "stale":"재검사 필요"}


def cell(value):
    value = str(value)
    return "'" + value if value.lstrip().startswith(("=", "+", "-", "@")) or value.startswith(("\t","\r","\n")) else value


def step_summary(event):
    # Keep business fields out of the export. Stage results must be
    # distinguishable even when both events have the "applying" status.
    if event.action != "ERP 단계 결과":
        return ""
    rows = event.detail.get("erp_result", [])
    if not rows:
        return ""
    status = "응답 확인" if rows[-1]["ok"] else "응답 미확인"
    return f"{len(rows)}단계 · {status}"


def entries(events):
    for event in events.iterator():
        yield {"at": timezone.localtime(event.at).isoformat(timespec="seconds"),
               "actor": event.actor_name or f"직원 #{event.actor_id}", "id": event.pk,
               "action": event.action, "target": event.target,
               "outcome": STATES.get(event.outcome, event.outcome),
               "reason": event.detail.get("decision", ""),
               "run_id": event.detail.get("run_id", ""),
               "version": event.detail.get("version", ""),
               "step": step_summary(event)}


@api_view(["GET"])
@employee_view
def audit(request):
    if not request.employee.get("can_audit"):
        raise PermissionDenied("ERP 시스템 관리자 권한이 필요합니다.")
    days = request.query_params.get("days", "7")
    page = request.query_params.get("page", "1")
    action = request.query_params.get("action", "")
    if days not in ("7", "30", "all") or not page.isdecimal() or len(page) > 7 or int(page) < 1 or len(action) > 40:
        raise ValidationError("조회 기간과 위치를 확인하세요.")
    events = Activity.objects.all()
    if days != "all":
        events = events.filter(at__gte=timezone.now() - timedelta(days=int(days)))
    counts = list(events.values("action").annotate(count=Count("pk")).order_by("-count", "action"))
    if action:
        events = events.filter(action=action)
    events = events.order_by("-pk")
    if request.query_params.get("download") == "csv":
        response = HttpResponse(content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = 'attachment; filename="portal-audit.csv"'
        response.write("\ufeff")
        writer = csv.writer(response)
        writer.writerow(["번호", "시각", "계정", "업무", "대상", "결과", "처리 사유", "실행 번호", "버전", "단계"])
        for row in entries(events):
            writer.writerow([cell(row[key]) for key in ("id", "at", "actor", "action", "target", "outcome", "reason",
                                         "run_id", "version", "step")])
        record(request, "감사 기록 내보내기", "완료", days=days)
        return response
    start = (int(page) - 1) * 30
    active = ChangeRequest.objects
    return Response({"items":list(entries(events[start:start + 30])), "total":events.count(), "counts":counts,
        "pending":active.filter(status="pending").count(), "uncertain":active.filter(status="uncertain").count(),
        "people":events.values("actor_id").order_by().distinct().count()})
