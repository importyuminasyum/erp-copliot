from django.urls import path
from . import views, engineering, assistant

urlpatterns = [
    path("engineering/", engineering.engineering),
    path("home/inbox/", views.inbox),
    path("workcases/documents/", views.documents),
    path("workcases/flow/", views.flow),
    path("workcases/original/", views.original),
    path("batch/original/", views.batch_original),
    path("batch/", views.batch),
    path("agent/chat/", assistant.chat),
    path("agent/scan/", assistant.scan),
    path("agent/scan/review/", assistant.review),
    path("agent/ask/", views.ask),
    path("agent/compare/", views.compare),
    path("agent/pdf/", views.inspect_pdf),
    path("history/", views.history),
]
