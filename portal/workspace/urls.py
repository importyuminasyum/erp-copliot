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
