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
