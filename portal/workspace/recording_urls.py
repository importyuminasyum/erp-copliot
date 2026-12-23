"""Intentionally exclude general ERP, LOT changes, admin, and other portal routes."""
from django.urls import path, re_path
from config.shared_urls import shell, asset
from . import recording, inspection_drafts
from .login import Session

urlpatterns = [
    path("api/session/", Session.as_view()),
    path("api/recording/", recording.current),
    path("api/recording/source/", recording.source),
    path("api/recording/attachment/", recording.attachment),
    path("api/inspection-drafts/", inspection_drafts.queue),
    path("api/inspection-drafts/prepare/", inspection_drafts.prepare),
    path("api/inspection-drafts/<int:pk>/", inspection_drafts.decide),
    path("assets/<str:path>", asset),
    re_path(r"^(?!api(?:/|$)|assets/).*", shell),
]
