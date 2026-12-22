"""운영 모드에서는 ERPNext 본인 계정과 부서 역할을 항상 확인한다.
아래 선택형 승인자 로그인은 시연 모드에만 적용한다.

AUTH_MODE=erpnext 이면
  - ERPNext 계정(아이디·비밀번호)으로 로그인해야 승인·거절할 수 있다.
  - APPROVER_ROLES(기본: Quality Manager, System Manager) 역할이 있는 사람만 승인할 수 있다.
  - 승인자 이름은 입력값이 아니라 ERPNext 사용자 이름으로 남는다.
AUTH_MODE=off(기본)이면 지금처럼 승인자 이름만 적는다.

비밀번호는 ERPNext 확인에만 쓰고 저장·로그하지 않는다. 토큰은 서버 비밀값(AUTH_SECRET)으로 서명한다.
"""
import base64
import hashlib
import hmac
import json
import os
import secrets
import time

import httpx
from sqlalchemy.exc import SQLAlchemyError

from contextvars import ContextVar
from threading import Lock

from . import settings
from .db import SessionLocal, log
from .erp import ERPClient, ERPError, get_erp

MODE = "erpnext" if settings.PRODUCTION else os.environ.get("AUTH_MODE") or "off"
ROLES = [r.strip() for r in (os.environ.get("APPROVER_ROLES") or "Quality Manager,System Manager").split(",") if r.strip()]
SECRET = (os.environ.get("AUTH_SECRET") or secrets.token_hex(32)).encode()  # 없으면 서버를 켤 때마다 새로 (다시 로그인)
TTL = 8 * 3600


class AuthError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def _unb64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def make_token(user: dict) -> str:
    body = _b64(json.dumps({**user, "exp": int(time.time()) + TTL}, ensure_ascii=False).encode())
    sig = _b64(hmac.new(SECRET, body.encode(), hashlib.sha256).digest())
    return f"{body}.{sig}"


def read_token(token: str) -> dict:
    try:
        body, sig = token.split(".", 1)
    except ValueError:
        raise AuthError(401, "로그인이 필요해요")
    good = _b64(hmac.new(SECRET, body.encode(), hashlib.sha256).digest())
    if not hmac.compare_digest(sig, good):
        raise AuthError(401, "로그인이 필요해요")
    data = json.loads(_unb64(body))
    if data.get("exp", 0) < time.time():
        raise AuthError(401, "로그인이 만료됐어요. 다시 로그인해 주세요")
    return data


def check_erpnext_password(usr: str, pwd: str) -> bool:
    """사용자 본인의 아이디·비밀번호가 ERPNext에서 맞는지 (별도 세션으로 확인 후 버림)."""
    erp = get_erp()
    with httpx.Client(base_url=erp.url, timeout=20, trust_env=False) as c:
        r = c.post("/api/method/login", data={"usr": usr, "pwd": pwd})
        return r.status_code == 200


def login(usr: str, pwd: str) -> dict:
    if not usr or not pwd:
        raise AuthError(400, "아이디와 비밀번호를 적어 주세요")
    if settings.PRODUCTION:
        return production_login(usr, pwd)
    if not check_erpnext_password(usr, pwd):
        raise AuthError(401, "ERPNext 아이디 또는 비밀번호가 맞지 않아요")
    u = get_erp().get_doc("User", usr)  # 이름·역할은 서버 계정으로 조회
    roles = [r["role"] for r in u.get("roles", [])]
    if usr == "Administrator":
        roles = list({*roles, "System Manager"})
    user = {"usr": usr, "name": u.get("full_name") or usr, "roles": roles,
            "can_approve": any(r in roles for r in ROLES)}
    return {"token": make_token(user), "user": user}


def approver_from(authorization: str | None) -> dict | None:
    """AUTH_MODE=off 면 None(이름 입력 방식). 켜져 있으면 토큰을 확인하고 승인 권한까지 본다."""
    if MODE != "erpnext":
        return None
    if not authorization or not authorization.lower().startswith("bearer "):
        raise AuthError(401, "ERPNext 계정으로 로그인해야 승인할 수 있어요")
    user = current() if settings.PRODUCTION else read_token(authorization.split(" ", 1)[1].strip())
    if not user.get("can_approve"):
        raise AuthError(403, f"승인 권한이 없어요 (필요한 ERPNext 역할: {', '.join(ROLES)})")
    return user


# 운영 전용. ERP 쿠키는 서버의 사용자별 클라이언트에만 두고 암호를 보관하지 않는다.
identity: ContextVar[dict | None] = ContextVar("identity", default=None)
_sessions: dict[str, tuple[float, ERPClient, str]] = {}
_lock = Lock()


def current() -> dict:
    user = identity.get()
    if not user:
        raise AuthError(401, "로그인이 필요합니다.")
    return user


def require_erp_write(operation: str):
    """읽기 전용 시범 운영에서는 문서를 열거나 결정을 저장하기 전에 변경을 차단한다."""
    if not settings.ERP_READ_ONLY:
        return
    # 열람 권한을 대조하기 전이므로 요청 번호·문서 번호·입력 문구는 기록하지 않는다.
    message = f"ERP 읽기 전용 모드입니다. {operation} 작업을 진행할 수 없습니다."
    try:
        with SessionLocal() as db:
            log(db, current()["usr"], "ERP 변경 차단", operation, reason="읽기 전용 모드")
            db.commit()
    except SQLAlchemyError:
        message += " 차단 기록을 저장하지 못했습니다."
    raise AuthError(403, message)


def profile(client: ERPClient, expected: str | None = None) -> dict:
    uid = client._request("GET", "/api/method/frappe.auth.get_logged_user").get("message")
    if not uid or uid == "Guest" or (expected and uid != expected):
        raise AuthError(401, "ERP 계정을 확인할 수 없습니다.")
    u = client.get_doc("User", uid)
    if u.get("name") != uid or not u.get("enabled"):
        raise AuthError(403, "사용할 수 없는 ERP 계정입니다.")
    roles = {r["role"] for r in (u.get("roles") or [])}
    if not roles:
        # Frappe 16은 일반 사용자의 User.roles를 숨긴다. 같은 ERP 세션의 본인 역할만 조회한다.
        current_roles = client._request(
            "GET", "/api/method/frappe.core.doctype.user.user.get_current_user_roles"
        ).get("message")
        if not isinstance(current_roles, list) or not all(isinstance(r, str) for r in current_roles):
            raise AuthError(403, "ERP 역할을 확인할 수 없습니다.")
        roles = set(current_roles) - {"All", "Guest", "Desk User"}
    teams = sorted(roles & settings.TEAMS)
    if not teams:
        raise AuthError(403, "사내 사용 부서 역할이 필요합니다.")
    user = {"usr": uid, "name": u.get("full_name") or uid, "roles": sorted(roles),
            "teams": teams, "can_approve": bool(roles.intersection(ROLES)),
            "can_audit": "System Manager" in roles}
    if settings.ERP_READ_ONLY:
        user["erp_read_only"] = True
    return user


def expire_sessions(token: str | None = None):
    with _lock:
        for key, (expiry, client, _) in list(_sessions.items()):
            if expiry <= time.monotonic() or key == token:
                del _sessions[key]
                client.http.close()


def production_login(usr: str, pwd: str) -> dict:
    client = ERPClient(os.environ["ERP_URL"], usr, pwd)
    try:
        client._login()
        user = profile(client)
    except AuthError:
        client.http.close()
        raise
    except (ERPError, httpx.HTTPError, KeyError, ValueError):
        client.http.close()
        raise AuthError(401, "ERP 로그인 또는 사용자 역할 조회에 실패했습니다.")
    finally:
        client.password = ""
    expire_sessions()
    token = secrets.token_urlsafe(32)
    with _lock:
        _sessions[token] = (time.monotonic() + TTL, client, user["usr"])
    return {"token": token, "user": user}


def resolve(token: str):
    expire_sessions()
    with _lock:
        session = _sessions.get(token)
    if not session:
        raise AuthError(401, "다시 로그인해 주세요.")
    _, client, uid = session
    try:
        return client, profile(client, uid)
    except (ERPError, httpx.HTTPError, AuthError, KeyError, ValueError):
        expire_sessions(token)
        raise AuthError(401, "ERP 세션 또는 권한을 확인해 주세요.")
