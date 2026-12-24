from django.conf import settings
from django.http import FileResponse, JsonResponse
from django.urls import include, path, re_path
from django.views.static import serve
from django.views.decorators.http import require_safe
from workspace.login import Installer, PasswordSession, Session


@require_safe
def shell(request, *, page="index.html"):
    index = settings.DIST / page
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


def asset(request, path):
    response = serve(request, path, document_root=settings.DIST / "assets")
    # Windows registry associations can map module scripts to text/plain.
    if response.status_code == 200:
        if path.endswith((".js", ".mjs")):
            response["Content-Type"] = "application/javascript"
        elif path.endswith(".css"):
            response["Content-Type"] = "text/css"
    return response


urlpatterns = [
    path("ready/", ready),
    path("welcome/", shell, {"page": "welcome/index.html"}, name="portal-welcome"),
    path("api/session/", Session.as_view()),
    path("api/session/password/", PasswordSession.as_view()),
    path("api/downloads/installer/", Installer.as_view(), name="installer"),
    path("ERP-Copilot.zip", Installer.as_view()),  # Legacy bookmark, same checks.
    path("api/", include("quality.urls")),
    path("api/", include("workspace.urls")),
    path("assets/<str:path>", asset),
    re_path(r"^(?!api(?:/|$)|assets/).*", shell),
]
