from django.urls import path
from . import approvals, inspection_drafts, audit, drawing_impact, drawings, engineering, focus, handoffs, overview, products, views

urlpatterns = [
    path("products/original/", products.original),
    path("audit/", audit.audit),
    path("agent/drawing-impact/", drawing_impact.impact),
    path("handoffs/", handoffs.queue),
    path("handoffs/<uuid:run_id>/", handoffs.transition),
    path("inspection-drafts/", inspection_drafts.queue),
    path("inspection-drafts/prepare/", inspection_drafts.prepare),
    path("inspection-drafts/<int:pk>/", inspection_drafts.decide),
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
