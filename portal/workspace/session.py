import hashlib
import json
import os
import stat
from pathlib import Path

import httpx
from django.conf import settings
from django.contrib import auth as accounts
from rest_framework.authentication import SessionAuthentication
from rest_framework.exceptions import AuthenticationFailed, PermissionDenied, ValidationError
from rest_framework.response import Response
from pydantic import ValidationError as SchemaError

# app.settings sets the isolated adapter directory before app.auth loads app.db.
from app import auth
from app.erp import ERPError, ERPPermissionError, ERPSessionExpired
from app.trace import TraceConflict


def errors(exc, context):
    if isinstance(exc, auth.AuthError):
        return Response({"detail": str(exc)}, status=exc.status)
    for kind, code, message in [
        (ERPSessionExpired, 401, "ERP 세션이 만료됐습니다. 다시 로그인하세요."),
        (ERPPermissionError, 403, "이 계정의 ERP 열람 권한을 확인하세요."),
        (TraceConflict, 409, "ERP 추적 이력을 확인하세요."),
        (SchemaError, 400, "문서 번호나 조회 조건을 확인하세요."),
        ((ERPError, httpx.HTTPError), 502, "ERP에 연결하지 못했습니다. 잠시 후 다시 시도하세요."),
    ]:
        if isinstance(exc, kind):
            return Response({"detail": message}, status=code)
    from rest_framework.views import exception_handler
    return exception_handler(exc, context)


def username(uid):
    return "erp-" + hashlib.sha256((os.environ["ERP_URL"] + "\n" + uid).encode()).hexdigest()


def end_session(request):
    token = request.session.get("erp")
    if token:
        auth.expire_sessions(token)
    accounts.logout(request)


class EmployeeSession(SessionAuthentication):
    """Bind the employee and the currently validated ERP client to this request only."""
    def authenticate_header(self, request):
        return "Session"

    def authenticate(self, request):
        result = super().authenticate(request)
        if not result:
            return None
        user, _ = result
        if settings.MODE == "local":
            request.employee = {"name": user.get_full_name() or user.username, "teams": ["실측 연구"]}
        else:
            token = request.session.get("erp")
            try:
                if not token:
                    raise AuthenticationFailed("로그인이 필요합니다.")
                client, employee = auth.resolve(token)
                if username(employee["usr"]) != user.username:
                    raise AuthenticationFailed("계정이 바뀌었습니다.")
            except (auth.AuthError, AuthenticationFailed):
                end_session(request._request)
                raise AuthenticationFailed("ERP 세션 또는 권한을 다시 확인하세요.")
            request.employee = employee
            if not settings.NIST_ONLY:
                request.erp = client
                # All quality endpoints share the ERP-verified index, including
                # detail/recommendation, review, QIF and process aggregation.
                if request.path.startswith(("/api/measurements/", "/api/reviews/", "/api/processes/",
                                            "/api/summary/", "/api/inspection-flow/")):
                    from .nist_erp import snapshot
                    snapshot(request)
        return result


def local_only(request):
    return (request.META.get("REMOTE_ADDR") == "127.0.0.1"
            and request.get_host() == "127.0.0.1:18350"
            and request.headers.get("Origin") == "http://127.0.0.1:18350")


def profiles():
    file = settings.BASE_DIR.parent / "frontend" / "showcase-profiles.json"
    return [role for team in json.loads(file.read_text(encoding="utf8")) for role in team["roles"]]


def check_showcase_origin(request):
    if not local_only(request) or os.environ["ERP_URL"] != "http://127.0.0.1:18348":
        raise PermissionDenied("전용 시연 주소에서만 로그인할 수 있습니다.")


def showcase_account(request):
    check_showcase_origin(request)
    key = request.data.get("key")
    keys = {item["key"] for item in profiles()}
    if set(request.data) != {"key"} or not isinstance(key, str) or key not in keys:
        raise ValidationError("시연 부서를 선택하세요.")
    return demo_account(key)


def demo_account(key):
    keys = {item["key"] for item in profiles()}
    if key not in keys:
        raise PermissionDenied("시연 계정을 확인하세요.")
    # Use exactly the existing local showcase account store, never a request-supplied path.
    store = Path.home() / ".erp-copilot-showcase"
    path = store / "credentials-showcase.json"
    try:
        if store.is_symlink() or path.is_symlink() or not path.is_file():
            raise ValueError
        with path.open(encoding="utf8") as stream:
            info = os.fstat(stream.fileno())
            if not stat.S_ISREG(info.st_mode) or (hasattr(os, "getuid") and
                    (info.st_uid != os.getuid() or info.st_mode & 0o077)):
                raise ValueError
            data = json.load(stream)
        if not isinstance(data, dict) or set(data) != keys or not all(isinstance(p, str) and p for p in data.values()):
            raise ValueError
    except (ValueError, OSError):
        raise PermissionDenied("시연 ERP 준비 상태와 계정 파일 권한을 확인하세요.")
    return "eta-" + key + "@example.com", data[key]
