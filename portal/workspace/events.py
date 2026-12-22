from .models import Activity


def record(request, action, outcome, row=None, **detail):
    employee = getattr(request, "employee", {})
    if row:
        detail.update(version=row.version, run_id=str(row.run_id))
    return Activity.objects.create(actor=request.user, action=action, outcome=outcome,
        actor_name=employee.get("usr", request.user.username), target=f"요청 #{row.pk}" if row else "",
        detail=detail)
