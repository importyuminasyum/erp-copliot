from django.conf import settings
from django.db import models


class Activity(models.Model):
    """Personal consultation history. Do not retain uploads or ERP fields."""
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    action = models.CharField(max_length=40)
    outcome = models.CharField(max_length=40)
    at = models.DateTimeField(auto_now_add=True)
