"""실제 ERP 접속 없이 사내 감사 권한과 기간·결과별 DB 집계를 검증한다."""
from datetime import datetime, timedelta, timezone

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import sessionmaker

from app import access, auth, pilot_report as report, settings
from app.db import AuditLog

PATH = "/audit-logs/pilot-report"
END = datetime(2026, 12, 21, 16, 30, tzinfo=timezone.utc)
HEADERS = {"Authorization": "Bearer auditor"}


@pytest.fixture
def scoped(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'pilot.db'}")
    # 집계 시 감사 테이블 외에 다른 업무 테이블을 필요로 하지 않아야 한다.
    AuditLog.__table__.create(engine)
    sessions = sessionmaker(engine)
    monkeypatch.setattr(report, "SessionLocal", sessions)
    monkeypatch.setattr(report, "now", lambda: END)
    monkeypatch.setattr(settings, "PRODUCTION", True)
    monkeypatch.setattr(settings, "ENV", "production")

    def resolve(token):
        if token not in {"approver", "auditor"}:
            raise auth.AuthError(401, "로그인이 필요합니다.")
        return object(), {"usr": token, "can_approve": token == "approver", "can_audit": token == "auditor"}

    monkeypatch.setattr(auth, "resolve", resolve)
    app = FastAPI()
    app.middleware("http")(access.protect)
    app.include_router(report.router)
    with TestClient(app) as client:
        yield client, sessions, engine
    engine.dispose()


def row(action, status=None, at=None):
    return AuditLog(actor="비공개 이름", target="PRIVATE-LOT-123", action=action,
                    at=at or END - timedelta(hours=1),
                    detail={"status": status, "reason": "비공개 사유", "number": "PRIVATE-ITEM-123"})


def test_permissions_before_query(scoped, monkeypatch):
    client, _, _ = scoped
    monkeypatch.setattr(report, "SessionLocal", lambda: pytest.fail("권한 확인 전 집계 금지"))
    assert client.get(PATH).status_code == 401
    assert client.get(PATH, headers={"Authorization": "Bearer approver"}).status_code == 403
    monkeypatch.setattr(settings, "PRODUCTION", False)
    assert client.get(PATH, headers=HEADERS).status_code == 404


def test_empty_interval_and_period_validation(scoped):
    client, _, _ = scoped
    for days in ("0", "1", "7.5", "31", "all"):
        assert client.get(PATH, params={"days": days}, headers=HEADERS).status_code == 422
    response = client.get(PATH, headers=HEADERS)
    assert response.status_code == 200 and response.headers["cache-control"] == "private, no-store"
    data = response.json()
    assert data["days"] == 7 and data["events"] == data["originals"] == 0
    for group in ("changes", "recovery", "assignments"):
        assert set(data[group].values()) == {0}


def test_utc_window_inclusive_start_exclusive_end_and_full_database(scoped):
    client, sessions, engine = scoped
    with sessions() as db:
        db.add_all(row("원본 등록") for _ in range(251))
        for delta in (timedelta(0), timedelta(days=7), timedelta(days=30),
                      timedelta(days=30, microseconds=1), timedelta(days=-1)):
            db.add(row("원본 등록", at=END - delta))
        db.commit()
    statements = []
    event.listen(engine, "before_cursor_execute", lambda _, __, sql, *args: statements.append(sql))
    for days, expected in ((7, 252), (30, 253)):
        data = client.get(PATH, params={"days": days}, headers=HEADERS).json()
        assert data["events"] == data["originals"] == expected
        assert data["days"] == days
        assert datetime.fromisoformat(data["since"]) == END - timedelta(days=days)
        assert datetime.fromisoformat(data["until"]) == END
    assert len(statements) == 2
    assert all("count(" in sql.lower() and "limit" not in sql.lower() for sql in statements)


def test_only_whitelisted_events_separate_initial_and_recheck_results(scoped):
    client, sessions, _ = scoped
    with sessions() as db:
        db.add_all(row(action) for action in (
            "원본 등록", "원본 열람 요청", "원본 PDF 삭제", "비공개 이벤트", "변경 요청 생성",
            "변경 요청 승인", "변경 요청 거절", "영향 변경 재확인 요청", "ERP 반영", "ERP 부분 반영",
            "ERP 반영 확인 필요", "ERP 반영 실패", "ERP 재확인 요청", "ERP 재확인 보류",
        ))
        db.add_all(row("ERP 재확인 결과", status) for status in
                   ("승인·반영", "부분 반영", "반영 확인 필요", "반영 실패", "비공개 상태", None))
        db.add_all(row("배정 업무 완료 결과", status) for status in
                   ("completed", "open", "unverified", "changed", "denied", "already_closed", "비공개 상태"))
        db.add_all([row("배정 업무 완료 요청", "requested"), row("배정 업무 완료 차단", "denied"),
                    row("배정 업무 재확인", "already_closed"), row("배정 업무 재확인", "open"),
                    row("배정 업무 재확인 실패", "unavailable"), row("배정 업무 재확인", "already_closed"),
                    row("배정 업무 완료 결과", "unverified"), row("ERP 재확인 결과", "승인·반영")])
        db.commit()

    response = client.get(PATH, headers=HEADERS)
    assert not any(value in response.text for value in ("비공개", "PRIVATE", "reason", "number", "actor", "target"))
    data = response.json()
    assert data["changes"] == dict(created=1, approved=1, rejected=1, blocked=0, review_requested=1,
                                   applied=1, partial=1, unverified=1, failed=1)
    assert data["recovery"] == dict(requested=1, held=1, applied=2, partial=1, unverified=1, failed=1)
    assert data["assignments"] == dict(requested=1, completed=1, unverified=2, open=1, denied=1, changed=1,
                                       blocked=1, rechecked_closed=2, rechecked_open=1, recheck_failed=1)
    assert data["events"] == 28 and data["originals"] == 1


def test_blocked_decisions_are_separate_from_assignment_blocks(scoped):
    client, sessions, _ = scoped
    with sessions.begin() as db:
        for operation in ("승인", "거절", "재반영"):
            entry = row("변경 요청 결재 차단")
            entry.detail = {"operation": operation, "reason": "등록자와 승인자 동일", "change_request_id": 92}
            db.add(entry)
        db.add(row("변경 요청 결재 차단", at=END - timedelta(days=8)))
        db.add(row("배정 업무 완료 차단", "denied"))
    for days, count in ((7, 3), (30, 4)):
        response = client.get(PATH, params={"days": days}, headers=HEADERS)
        assert not any(key in response.text for key in ("PRIVATE", "비공개", "등록자", "operation", "reason", "change_request_id"))
        data = response.json()
        assert data["changes"]["blocked"] == count
        assert data["assignments"]["blocked"] == 1
        assert data["events"] == count + 1
        assert data["changes"]["approved"] == data["changes"]["rejected"] == data["recovery"]["requested"] == 0


def test_failed_read_is_not_an_empty_report(scoped, monkeypatch):
    client, _, _ = scoped
    def unavailable():
        raise SQLAlchemyError("비공개 DB 오류")
    monkeypatch.setattr(report, "SessionLocal", unavailable)
    response = client.get(PATH, headers=HEADERS)
    assert response.status_code == 503 and "비공개" not in response.text and "events" not in response.text
