"""업무 홈은 로그인한 ERP 세션의 배정과 본인이 작성한 전표만 묶는다."""
from datetime import date
from typing import Literal

import httpx
from pydantic import BaseModel, ConfigDict, Field, model_validator

from . import auth, settings
from .erp import ERPError, ERPPermissionError, ERPSessionExpired
from .home_assignments import assignments
from .home_pending import DRAFT_ACTIONS, pending


class InboxPage(BaseModel):
    """현재 조회 영역의 위치만 담는다. 계정·문서 번호·권한은 매 요청 ERP에서 확인한다."""
    model_config = ConfigDict(extra="forbid")
    section: Literal["assignments", "pending"]
    team: Literal["생산", "구매", "품질", "영업"] | None = None
    cursor: str | None = Field(default=None, max_length=120)

    @property
    def prefix(self):
        return f"v1.{self.section}.{self.team or 'all'}."

    @model_validator(mode="after")
    def validate_page(self):
        if self.section == "assignments" and self.team:
            raise ValueError("미처리 문서에서만 부서를 지정할 수 있습니다.")
        if self.cursor is not None:
            # 미처리는 각 유형의 미제출·진행 중 목록을 서로 다른 위치에서 이어 읽는다.
            count = 1 if self.section == "assignments" else 2 * (1 if self.team else len(DRAFT_ACTIONS))
            parts = self.cursor.removeprefix(self.prefix).split(".")
            if (not self.cursor.startswith(self.prefix) or len(parts) != count
                    or any(not s.isascii() or not s.isdecimal() or int(s) > 2**31 - 1 for s in parts)):
                raise ValueError("페이지 위치가 맞지 않습니다. 첫 페이지부터 다시 조회하세요.")
        return self


def _section(query, erp, user):
    loader = assignments if query.section == "assignments" else pending
    options = {"team": query.team} if query.team else {}
    if query.cursor:
        options["offsets"] = tuple(map(int, query.cursor.removeprefix(query.prefix).split(".")))
    try:
        page = loader(erp, user, **options)
        offsets = page.pop("offsets", None)
        if offsets:
            page["next"] = query.prefix + ".".join(map(str, offsets))
        return {"error": False, **page}
    except ERPSessionExpired:
        raise
    except ERPPermissionError:
        return {"items": [], "limited": True, "error": False, "more": False}
    except (KeyError, ERPError, httpx.HTTPError):
        # 한쪽 응답이 중단돼도 다른 쪽의 처리할 업무는 유지한다.
        return {"items": [], "limited": False, "error": True, "more": False}


def _account(erp):
    if settings.PRODUCTION:
        user = auth.current()
        scope = "personal"
    else:
        # 시연 모드에서 로그인한 승인자는 ERP 조회 세션의 소유자와 다를 수 있다.
        uid = erp._request("GET", "/api/method/frappe.auth.get_logged_user").get("message")
        if not isinstance(uid, str) or not uid.strip() or uid == "Guest":
            raise ERPSessionExpired()
        user = {"usr": uid}
        scope = "shared"
    return user, {
        "scope": scope,
        "today": date.today().isoformat(),
        "can_review": bool(user.get("can_approve")),
        "teams": user.get("teams", []),
    }


def inbox(erp):
    user, account = _account(erp)
    return {**account, "sections": {
        "assignments": _section(InboxPage(section="assignments"), erp, user),
        "pending": _section(InboxPage(section="pending"), erp, user),
    }}


def inbox_page(erp, query: InboxPage):
    user, account = _account(erp)
    return {**account, "section": query.section, "team": query.team, "next": None,
            **_section(query, erp, user)}
