"""사내 ERP에서 확인한 본인의 ToDo 한 건만 완료한다. 연결 문서는 읽기만 한다."""
from contextlib import contextmanager
from threading import Lock
from urllib.parse import quote

import httpx
from fastapi import APIRouter, HTTPException
from pydantic import Field, StrictBool, field_validator
from sqlalchemy.exc import SQLAlchemyError

from . import auth, settings
from .db import AuditLog, SessionLocal, log
from .erp import ERPError, ERPPermissionError, ERPSessionExpired, get_erp
from .flow.workcase_model import read, valid_number
from .flow.workcases import ROOTS, CaseRef
from .home_assignments import _visible, task_version

router = APIRouter(prefix="/home/assignments")
# 동일 업무의 조회·완료·재확인은 직렬화하고 요청 번호별로 잠금 객체가 누적되지 않게 한다.
_locks = tuple(Lock() for _ in range(64))
_UNAVAILABLE = "현재 계정에서 해당 배정 업무와 원본을 확인할 수 없습니다."
_STALE = "배정 업무가 변경되었습니다. 업무 홈을 새로고침하고 다시 확인하세요."
_MESSAGES = {
    "completed": "ERP에서 선택한 배정 1건의 완료를 확인하고 감사 기록에 남겼습니다.",
    "already_closed": "ERP에서 이미 완료된 배정입니다. 다시 처리하지 않았습니다.",
    "open": "ERP에서 아직 미완료 상태입니다. 업무 홈에서 최신 내용을 다시 확인하세요.",
    "unverified": "완료 여부를 확인하지 못했습니다. 다시 처리하지 말고 ERP 상태를 재확인하세요.",
}


class AssignmentRef(CaseRef):
    todo_id: str
    version: str = Field(pattern=r"^[a-f0-9]{64}$")

    @field_validator("todo_id")
    @classmethod
    def valid_task(cls, value):
        if not valid_number(value):
            raise ValueError("배정 번호를 확인하세요.")
        return value


class Completion(AssignmentRef):
    confirmed: StrictBool

    @field_validator("confirmed")
    @classmethod
    def explicit_confirmation(cls, value):
        if not value:
            raise ValueError("선택한 배정 한 건의 완료를 확인하세요.")
        return value


def _current(erp, uid, ref):
    """홈을 연 뒤 배정·열람 권한이 바뀔 수 있다. 완료 후에도 같은 조건으로 대조한다."""
    try:
        visible = erp.get_list("ToDo", fields=["name"], limit=1,
                               filters=[["name", "=", ref.todo_id], ["allocated_to", "=", uid]])
    except (KeyError, ERPPermissionError):
        raise HTTPException(404, _UNAVAILABLE) from None
    if not any(row.get("name") == ref.todo_id for row in visible):
        raise HTTPException(404, _UNAVAILABLE)
    task, _ = read(erp, "ToDo", ref.todo_id)
    doctype = ROOTS[ref.team]
    if (not task or task.get("allocated_to") != uid or task.get("reference_type") != doctype
            or task.get("reference_name") != ref.number or not _visible(erp, doctype, ref.number)):
        raise HTTPException(404, _UNAVAILABLE)
    return task


@contextmanager
def _audit_db():
    try:
        with SessionLocal() as db:
            yield db
    except SQLAlchemyError:
        raise HTTPException(503, "감사 기록을 확인할 수 없습니다. 재처리 전에 ERP 상태를 확인하세요.") from None


def _record(uid, ref, action, status, **detail):
    # 권한을 확인하지 못한 경우 요청 본문의 문서 식별자를 감사 기록에도 복사하지 않는다.
    target = "내 배정 업무"
    if ref:
        target = ref.todo_id
        detail.update(team=ref.team, number=ref.number, version=ref.version)
    with _audit_db() as db:
        log(db, uid, action, target, status=status, **detail)
        db.commit()


def _needs_check(uid, ref):
    """응답 유실·서버 재시작 뒤에도 확인하지 않은 버전에는 다시 쓰지 않는다."""
    with _audit_db() as db:
        latest = db.query(AuditLog).filter(
            AuditLog.actor == uid, AuditLog.target == ref.todo_id,
            AuditLog.action.in_(("배정 업무 완료 요청", "배정 업무 완료 결과", "배정 업무 재확인")),
            AuditLog.detail["version"].as_string() == ref.version,
        ).order_by(AuditLog.id.desc()).first()
        return bool(latest and latest.action != "배정 업무 재확인"
                    and latest.detail["status"] in {"requested", "unverified", "open"})


def _result(status):
    return {"status": status, "message": _MESSAGES[status]}


def _close(erp, uid, ref, task):
    if _needs_check(uid, ref):
        return _result("unverified")
    _record(uid, ref, "배정 업무 완료 요청", "requested", before="Open", confirmed=True)
    responded = False
    try:
        # ERPNext의 수정 시각 검사를 위해 방금 대조한 원본 ToDo의 modified만 함께 보낸다.
        erp._request("PUT", f"/api/resource/ToDo/{quote(ref.todo_id, safe='')}",
                     json={"status": "Closed", "modified": task["modified"]})
        responded = True
    except ERPPermissionError:
        _record(uid, ref, "배정 업무 완료 결과", "denied", reason="ERP 완료 권한 없음", erp_response=False)
        raise HTTPException(403, "현재 ERP 계정에 배정 완료 권한이 없습니다.") from None
    except ERPSessionExpired:
        _record(uid, ref, "배정 업무 완료 결과", "unverified", reason="ERP 세션 만료", erp_response=False)
        raise
    except (ERPError, httpx.HTTPError, KeyError, ValueError):
        # 응답이 끊겨도 ERP 트랜잭션은 끝났을 수 있다. 재전송 없이 아래에서 조회한다.
        pass
    try:
        current = _current(erp, uid, ref)
    except ERPSessionExpired:
        _record(uid, ref, "배정 업무 완료 결과", "unverified", reason="ERP 세션 만료", erp_response=responded)
        raise
    except (HTTPException, ERPError, httpx.HTTPError, KeyError, ValueError):
        _record(uid, ref, "배정 업무 완료 결과", "unverified", reason="완료 후 상태 조회 불가", erp_response=responded)
        return _result("unverified")

    if current.get("status") == "Closed":
        status = "completed"
    elif current.get("status") == "Open" and task_version(current) == ref.version:
        status = "open" if responded else "unverified"
    else:
        _record(uid, ref, "배정 업무 완료 결과", "changed", reason="배정 정보 변경", erp_response=responded)
        raise HTTPException(409, _STALE)
    _record(uid, ref, "배정 업무 완료 결과", status, after=current["status"], erp_response=responded)
    if status == "open":
        return {"status": status, "message": "ERP에서 완료가 확인되지 않았습니다. 먼저 상태를 재확인하세요."}
    return _result(status)


def _process(ref, *, write):
    if not settings.PRODUCTION:
        raise HTTPException(404, "사내 업무에서만 사용할 수 있습니다.")
    uid = auth.current().get("usr")
    if not uid or uid == "Guest":
        raise HTTPException(401, "로그인이 필요합니다.")
    if write:
        try:
            auth.require_erp_write("배정 완료")
        except auth.AuthError as exc:
            raise HTTPException(exc.status, str(exc))
    erp = get_erp()
    failure = "배정 업무 완료 차단" if write else "배정 업무 재확인 실패"
    with _locks[hash(ref.todo_id) % len(_locks)]:
        try:
            task = _current(erp, uid, ref)
        except HTTPException:
            _record(uid, None, failure, "denied", reason="배정 또는 문서 조회 불가")
            raise
        except ValueError:
            _record(uid, None, failure, "unavailable", reason="ERP 응답 확인 불가")
            raise HTTPException(502, "ERP 응답을 확인할 수 없습니다.") from None
        except (ERPError, httpx.HTTPError):
            _record(uid, None, failure, "unavailable", reason="ERP 조회 오류")
            raise
        if task.get("status") == "Closed":
            status = "already_closed"
        elif task.get("status") != "Open" or task_version(task) != ref.version:
            _record(uid, ref, failure, "changed", reason="배정 정보 변경")
            raise HTTPException(409, _STALE)
        elif write:
            return _close(erp, uid, ref, task)
        else:
            status = "open"
        _record(uid, ref, "배정 업무 재확인", status, after=task["status"])
        return _result(status)


@router.post("/complete")
def complete(ref: Completion):
    return _process(ref, write=True)


@router.post("/check")
def check(ref: AssignmentRef):
    return _process(ref, write=False)
