from django.conf import settings
from django.urls import path
from . import views, assistant, sheets, products, conversion

urlpatterns = [
    path("products/", products.search),
    path("products/history/", products.history),
    path("agent/convert/read/", conversion.recognize),
    path("agent/convert/export/", conversion.export),
    path("agent/convert/sample/", conversion.sample),
    path("agent/sheets/", sheets.convert),
    path("agent/file/", assistant.attachment),
    path("agent/chat/", assistant.chat),
    path("agent/scan/", assistant.scan),
    path("agent/scan/review/", assistant.review),
    path("agent/pdf/", views.inspect_pdf),
    path("history/", views.history),
]

if not settings.NIST_ONLY:
    from . import engineering, approvals, audit, focus, drawings, overview, handoffs, drawing_impact

    urlpatterns += [
        path("products/original/", products.original),
        path("audit/", audit.audit),
        path("agent/drawing-impact/", drawing_impact.impact),
        path("handoffs/", handoffs.queue),
        path("handoffs/<uuid:run_id>/", handoffs.transition),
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
        path("agent/ask/", views.ask),
        path("agent/compare/", views.compare),
    ]
