from django.conf import settings
from django.http import FileResponse, JsonResponse
from django.urls import include, path, re_path
from django.views.static import serve
from django.views.decorators.http import require_safe
from workspace.login import Session


@require_safe
def shell(request):
    index = settings.DIST / "index.html"
    if not index.is_file():
        return JsonResponse({"detail": "web 폴더에서 npm run build를 먼저 실행하세요."}, status=503)
    return FileResponse(index.open("rb"), content_type="text/html")


@require_safe
def ready(request):
    from django.db import DatabaseError, connection
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1 FROM workspace_activity LIMIT 1")
            cursor.execute("SELECT 1 FROM workspace_failurerequest LIMIT 1")
        ok = (settings.DIST / "index.html").is_file() and any((settings.DIST / "assets").glob("index-*.js"))
    except (DatabaseError, OSError):
        ok = False
    return JsonResponse({"ready": ok}, status=200 if ok else 503)


urlpatterns = [
    path("ready/", ready),
    path("api/session/", Session.as_view()),
    path("api/", include("quality.urls")),
    path("api/", include("workspace.urls")),
    path("assets/<str:path>", serve, {"document_root": settings.DIST / "assets"}),
    re_path(r"^(?!api(?:/|$)|assets/).*", shell),
]
