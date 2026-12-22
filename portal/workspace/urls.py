from django.urls import path
from . import views, engineering, assistant, approvals, audit, focus, drawings, overview, sheets

urlpatterns = [
    path("audit/", audit.audit),
    path("changes/", approvals.queue),
    path("changes/propose/", approvals.propose),
    path("changes/<int:pk>/", approvals.decide),
    path("engineering/", engineering.engineering),
    path("workcases/overview/", overview.summary),
    path("home/inbox/", views.inbox),
    path("workcases/documents/", overview.documents),
    path("workcases/flow/", views.flow),
    path("workcases/original/", views.original),
    path("batch/original/", views.batch_original),
    path("batch/ask/", focus.ask),
    path("batch/explain/", focus.explain),
    path("batch/", views.batch),
    path("agent/drawings/original/", drawings.original),
    path("agent/sheets/", sheets.convert),
    path("agent/file/", assistant.attachment),
    path("agent/chat/", assistant.chat),
    path("agent/scan/", assistant.scan),
    path("agent/scan/review/", assistant.review),
    path("agent/ask/", views.ask),
    path("agent/compare/", views.compare),
    path("agent/pdf/", views.inspect_pdf),
    path("history/", views.history),
]
