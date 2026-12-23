import uuid
from django.conf import settings
from django.db import models


class Activity(models.Model):
    """Personal consultation history. Do not retain uploads or ERP fields."""
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    action = models.CharField(max_length=40)
    outcome = models.CharField(max_length=40)
    target = models.CharField(max_length=180, blank=True)
    actor_name = models.CharField(max_length=180, blank=True)
    detail = models.JSONField(default=dict)
    at = models.DateTimeField(auto_now_add=True)


class ChangeRequest(models.Model):
    """A single proposed LOT action. The original file and customer list are never stored."""
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    teams = models.JSONField()
    run_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    lot = models.CharField(max_length=140)
    document = models.CharField(max_length=140)
    item = models.CharField(max_length=140)
    evidence = models.JSONField()
    snapshot = models.JSONField()
    actions = models.JSONField()
    erp_result = models.JSONField(default=list)
    status = models.CharField(max_length=24, default="pending")
    version = models.PositiveIntegerField(default=1)
    decision = models.CharField(max_length=300, blank=True)
    updated = models.DateTimeField(auto_now=True)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["lot"], name="one_open_lot",
                condition=models.Q(status__in=["pending", "applying", "recovering", "uncertain"])),
            models.UniqueConstraint(fields=["lot", "document"], name="one_applied_document",
                condition=models.Q(status__in=["pending", "applying", "recovering", "uncertain", "applied"])),
        ]

    @property
    def target(self):
        return "Batch/" + self.lot

    kind = "lot_block"


class FailureRequest(models.Model):
    """Local handoff only. No ERP action payload or ERP change request identifier."""
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    measurement = models.ForeignKey("quality.InspectionMeasurement", null=True, on_delete=models.PROTECT)
    drawing_run = models.CharField(max_length=60, blank=True, default="")
    run_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    kind = models.CharField(max_length=16, choices=[("reinspect", "재검사"), ("hold", "출하 보류")])
    department = models.CharField(max_length=40)
    requester = models.CharField(max_length=180)
    note = models.CharField(max_length=300)
    evidence = models.JSONField()
    status = models.CharField(max_length=16, default="pending")
    version = models.PositiveIntegerField(default=1)
    decision = models.CharField(max_length=300, blank=True)
    reviewer = models.CharField(max_length=180, blank=True)
    recipient = models.CharField(max_length=180, blank=True)
    created = models.DateTimeField(auto_now_add=True)
    updated = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["measurement", "kind"],
                condition=models.Q(status__in=["pending", "approved", "received"]),
                name="one_active_failure_request"),
            models.UniqueConstraint(fields=["drawing_run", "kind"],
                condition=models.Q(measurement__isnull=True, status__in=["pending", "approved", "received"]),
                name="one_active_drawing_request"),
            models.CheckConstraint(name="one_handoff_source", condition=(
                models.Q(measurement__isnull=False, drawing_run="") |
                (models.Q(measurement__isnull=True) & ~models.Q(drawing_run="")))),
        ]


class InspectionDraft(models.Model):
    """Approved import of a single inspection. Uploaded bytes never enter the portal DB."""
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    run_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    version = models.PositiveIntegerField(default=1)
    document = models.CharField(max_length=140)
    receipt = models.CharField(max_length=140)
    report = models.JSONField()
    fingerprint = models.CharField(max_length=64)
    status = models.CharField(max_length=24, default="pending")
    erp_name = models.CharField(max_length=140, blank=True)
    updated = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=[key], condition=~models.Q(status="rejected"),
                                    name="inspection_once_" + key)
            for key in ("document", "receipt")
        ]
