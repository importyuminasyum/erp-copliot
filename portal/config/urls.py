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


urlpatterns = [
    path("api/session/", Session.as_view()),
    path("api/", include("quality.urls")),
    path("api/", include("workspace.urls")),
    path("assets/<str:path>", serve, {"document_root": settings.DIST / "assets"}),
    re_path(r"^(?!api(?:/|$)|assets/).*", shell),
]
