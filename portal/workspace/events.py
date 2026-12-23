from .models import Activity, FailureRequest, InspectionDraft


def record(request, action, outcome, row=None, **detail):
    employee = getattr(request, "employee", {})
    if row:
        detail.update(version=row.version, run_id=str(row.run_id))
    target = f"요청 #{row.pk}" if row else ""
    if isinstance(row, InspectionDraft):
        target = f"품질검사 초안 #{row.pk}"
    if isinstance(row, FailureRequest):
        target = f"시연 인계 #{row.pk} · {row.get_kind_display()} → {row.department}"
    return Activity.objects.create(actor=request.user, action=action, outcome=outcome,
        actor_name=employee.get("usr", request.user.username), target=target,
        detail=detail)
