"""Full portal. The NIST workspace uses only the shared URL configuration."""
from django.urls import include, path
from .shared_urls import urlpatterns as shared

urlpatterns = [*shared, path("api/", include("workspace.erp_urls"))]
