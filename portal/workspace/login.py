from django.conf import settings
from django.contrib import auth as accounts
from django.middleware.csrf import get_token
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_protect
from rest_framework.exceptions import AuthenticationFailed, PermissionDenied, ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView
from app import settings as adapter_settings, auth
from .events import record
from .session import profiles, showcase_account, username, end_session


@method_decorator(csrf_protect, name="dispatch")
class Session(APIView):
    permission_classes = [AllowAny]

    def get(self, request):
        roles = profiles() if settings.MODE == "showcase" else []
        if settings.MODE == "recording":
            roles = [{"key":"quality","name":"품질 등록자","detail":"성적서 대조 및 승인 요청"},
                     {"key":"manager","name":"품질 승인자","detail":"승인 후 ERPNext 초안 등록"}]
        if settings.NIST_ONLY:
            roles = [{"name":r["name"], "key":r["key"]} for r in roles]
        return Response({"csrf": get_token(request), "mode": settings.MODE, "nist_only": settings.NIST_ONLY,
                         "nist_erp": settings.NIST_ERP, "roles": roles,
                         "user": getattr(request, "employee", None)})

    def post(self, request):
        if not isinstance(request.data, dict):
            raise ValidationError("로그인 정보를 확인하세요.")
        if request.user.is_authenticated:
            raise PermissionDenied("먼저 로그아웃하세요.")
        usr, pwd = request.data.get("username"), request.data.get("password")
        if settings.MODE == "recording":
            from .recording import login_account
            usr, pwd = login_account(request)
        elif settings.MODE == "showcase":
            usr, pwd = showcase_account(request)
        if not all(isinstance(v, str) and 0 < len(v) <= 512 for v in [usr, pwd]):
            raise ValidationError("아이디와 비밀번호를 확인하세요.")
        token = None
        if settings.MODE == "local":
            user = accounts.authenticate(request, username=usr, password=pwd)
            if not user:
                raise AuthenticationFailed("아이디와 비밀번호를 확인하세요.")
        else:
            if not adapter_settings.PRODUCTION or adapter_settings.ERP_READ_ONLY == settings.ERP_WRITE:
                raise PermissionDenied("ERP 쓰기 권한 설정을 확인하세요.")
            result = auth.production_login(usr, pwd)
            token, employee = result["token"], result["user"]
            if settings.MODE in ("showcase", "recording") and employee["usr"] != usr:
                auth.expire_sessions(token)
                raise PermissionDenied("시연 계정을 확인하세요.")
            user, _ = accounts.get_user_model().objects.get_or_create(
                username=username(employee["usr"]), defaults={"password": "!"})
            if not user.is_active:
                auth.expire_sessions(token)
                raise PermissionDenied("비활성 계정입니다.")
        accounts.login(request, user)
        if token:
            request.session["erp"] = token
        request.user = user
        if token:
            request.employee = employee
        record(request, "로그인", "성공")
        return Response({"csrf": get_token(request)})

    def delete(self, request):
        if request.user.is_authenticated:
            record(request, "로그아웃", "완료")
        end_session(request)
        return Response(status=204)
