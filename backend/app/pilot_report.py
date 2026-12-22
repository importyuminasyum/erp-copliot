"""감사 이벤트 발생 횟수만 집계한다. 고유 문서 수나 현재 미처리 상태를 추론하지 않는다."""
from datetime import timedelta
from typing import Literal

from fastapi import APIRouter, HTTPException
from sqlalchemy import case, func, select
from sqlalchemy.exc import SQLAlchemyError

from . import auth, settings
from .db import AuditLog, SessionLocal, now

router = APIRouter()

# (이벤트 이름, 필요한 경우 detail.status). 최초 처리와 재확인을 서로 다른 열에 둔다.
METRICS = {
    "changes": {
        "created": ("변경 요청 생성",),
        "approved": ("변경 요청 승인",),
        "rejected": ("변경 요청 거절",),
        "blocked": ("변경 요청 결재 차단",),
        "review_requested": ("영향 변경 재확인 요청",),
        "applied": ("ERP 반영",),
        "partial": ("ERP 부분 반영",),
        "unverified": ("ERP 반영 확인 필요",),
        "failed": ("ERP 반영 실패",),
    },
    "recovery": {
        "requested": ("ERP 재확인 요청",),
        "held": ("ERP 재확인 보류",),
        "applied": ("ERP 재확인 결과", "승인·반영"),
        "partial": ("ERP 재확인 결과", "부분 반영"),
        "unverified": ("ERP 재확인 결과", "반영 확인 필요"),
        "failed": ("ERP 재확인 결과", "반영 실패"),
    },
    "assignments": {
        "requested": ("배정 업무 완료 요청", "requested"),
        "completed": ("배정 업무 완료 결과", "completed"),
        "unverified": ("배정 업무 완료 결과", "unverified"),
        "open": ("배정 업무 완료 결과", "open"),
        "denied": ("배정 업무 완료 결과", "denied"),
        "changed": ("배정 업무 완료 결과", "changed"),
        "blocked": ("배정 업무 완료 차단",),
        "rechecked_closed": ("배정 업무 재확인", "already_closed"),
        "rechecked_open": ("배정 업무 재확인", "open"),
        "recheck_failed": ("배정 업무 재확인 실패",),
    },
}


def _count(action, status=None):
    matches = AuditLog.action == action
    if status is not None:
        matches &= AuditLog.detail["status"].as_string() == status
    return func.count(case((matches, 1)))


@router.get("/audit-logs/pilot-report")
def pilot_report(days: Literal["7", "30"] = "7") -> dict:
    if not settings.PRODUCTION:
        raise HTTPException(404, "사내 운영에서만 사용할 수 있습니다.")
    if not auth.current().get("can_audit"):
        raise HTTPException(403, "감사 기록 관리자만 열람할 수 있습니다.")

    until = now()
    since = until - timedelta(days=int(days))
    # 원본 상세·대상·작성자 없이 기간 내 전체 기록에서 숫자 한 행만 반환한다.
    columns = [_count("원본 등록").label("originals")]
    for group, metrics in METRICS.items():
        columns.extend(_count(*event).label(f"{group}_{key}") for key, event in metrics.items())
    statement = select(*columns).where(AuditLog.at >= since, AuditLog.at < until)
    try:
        with SessionLocal() as db:
            counts = db.execute(statement).mappings().one()
    except SQLAlchemyError:
        raise HTTPException(503, "감사 기록을 집계할 수 없습니다. 잠시 후 다시 시도하세요.") from None

    return {
        "days": int(days), "since": since, "until": until,
        "events": sum(counts.values()), "originals": counts["originals"],
        **{group: {key: counts[f"{group}_{key}"] for key in metrics} for group, metrics in METRICS.items()},
    }
