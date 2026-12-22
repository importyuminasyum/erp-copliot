from django.conf import settings
from django.db import models


class InspectionGroup(models.Model):
    group_key = models.TextField(unique=True)
    source_file = models.TextField()
    inspection_group_id = models.CharField(max_length=80, db_index=True)
    component_ref_ids = models.TextField(blank=True, null=True)
    serial_numbers = models.TextField(blank=True, null=True)
    inspection_status = models.CharField(max_length=30)
    characteristic_count = models.PositiveIntegerField()
    failed_characteristics = models.PositiveIntegerField()


class InspectionMeasurement(models.Model):
    measurement_key = models.TextField(unique=True)
    group = models.ForeignKey(InspectionGroup, on_delete=models.CASCADE, related_name="measurements")
    characteristic_id = models.CharField(max_length=80)
    characteristic_type = models.TextField()
    characteristic_name = models.TextField(blank=True, null=True)
    # Preserve the source representation, including trailing decimals and missing tolerances.
    target_value = models.TextField(blank=True, null=True)
    minimum = models.TextField(blank=True, null=True)
    maximum = models.TextField(blank=True, null=True)
    defined_as_limit = models.TextField(blank=True, null=True)
    measured_value = models.TextField(blank=True, null=True)
    characteristic_status = models.CharField(max_length=30, db_index=True)
    part = models.CharField(max_length=12, blank=True, db_index=True)
    needs_check = models.BooleanField(default=False, db_index=True)


class Reviewed(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    measurement = models.ForeignKey(InspectionMeasurement, on_delete=models.CASCADE)
    at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["user", "measurement"], name="per_employee_record")]


class Discussion(models.Model):
    measurement = models.ForeignKey(InspectionMeasurement, on_delete=models.PROTECT, related_name="discussions")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True)
    byline = models.CharField(max_length=180)
    title = models.CharField(max_length=120)
    body = models.TextField(max_length=2000)
    resolved = models.BooleanField(default=False)
    created = models.DateTimeField(auto_now_add=True)


class Comment(models.Model):
    discussion = models.ForeignKey(Discussion, on_delete=models.CASCADE, related_name="comments")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True)
    byline = models.CharField(max_length=180)
    body = models.TextField(max_length=2000)
    parent = models.ForeignKey("self", on_delete=models.CASCADE, null=True, blank=True)
    created = models.DateTimeField(auto_now_add=True)


class ProcessFile(models.Model):
    """Source file aggregates only. No foreign key to an unverified inspection serial."""
    source_file = models.TextField(unique=True)
    part_type = models.CharField(max_length=24)
    machine = models.CharField(max_length=48)
    file_instance_number = models.PositiveIntegerField()
    event_count = models.PositiveIntegerField()
    first_timestamp_in_file = models.CharField(max_length=48)
    last_timestamp_in_file = models.CharField(max_length=48)
    event_types = models.TextField()
    sha256 = models.CharField(max_length=64)
    inspection_join_state = models.CharField(max_length=24)
