"""현재 개인 세션의 완료 내역만 확인한다. ERP 대역에는 조회 메서드만 제공한다."""
from collections import defaultdict
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import assignment_history as history, auth, main, settings
from app.db import AuditLog, Base
from app.erp import ERPError, ERPPermissionError, ERPSessionExpired

PATH = "/home/assignments/history"
NOW = datetime(2026, 12, 23, 5, tzinfo=timezone.utc)


class Records:
    def __init__(self, sessions):
        self.sessions = sessions
        self.docs = defaultdict(dict)
        self.errors = {}
        self.changed = {}
        self.calls = []

    def event(self, todo, action, status, *, actor="worker", at=None, number="P-1", **extra):
        detail = {"team": "구매", "number": number, "version": "a" * 64, "status": status, **extra}
        with self.sessions.begin() as db:
            db.add(AuditLog(actor=actor, at=at or NOW, target=todo, action=action, detail=detail))

    def add(self, todo, *, number="P-1", actor="worker", at=NOW, outcome="completed", version="a" * 64):
        self.docs["ToDo"][todo] = dict(
            name=todo, status="Closed", allocated_to=actor, reference_type="Purchase Order",
            reference_name=number, description="비공개 메모", assigned_by="sender@example.test",
        )
        self.docs["Purchase Order"][number] = dict(name=number, supplier="비공개 공급사")
        meta = dict(number=number, actor=actor, at=at, version=version)
        self.event(todo, history.REQUEST, "requested", confirmed=True, before="Open", **meta)
        if outcome:
            self.event(todo, history.RESULT, outcome, after="Closed" if outcome == "completed" else None, **meta)

    def get_list(self, kind, *, fields, filters, limit):
        assert fields == ["name"] and limit <= 10
        names = filters[0][2]
        assert filters[0][:2] == ["name", "in"] and len(names) == limit
        self.calls.append(("list", kind, tuple(names)))
        if kind in self.errors:
            raise self.errors[kind]
        rows = [self.docs[kind][name] for name in names if name in self.docs[kind]]
        if kind == "ToDo":
            assert filters[1][0:2] == ["allocated_to", "="] and filters[2] == ["status", "=", "Closed"]
            rows = [r for r in rows if r["allocated_to"] == filters[1][2] and r["status"] == "Closed"]
        return [{"name": row["name"]} for row in rows]

    def get_doc(self, kind, name):
        self.calls.append(("read", kind, name))
        if name in self.errors:
            raise self.errors[name]
        return {**self.docs[kind][name], **self.changed.get(name, {})}


@pytest.fixture
def feed(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'history.db'}")
    Base.metadata.create_all(engine)
    sessions = sessionmaker(engine)
    erp = Records(sessions)
    monkeypatch.setattr(history, "SessionLocal", sessions)
    monkeypatch.setattr(history, "now", lambda: NOW)
    monkeypatch.setattr(settings, "PRODUCTION", True)
    monkeypatch.setattr(settings, "ENV", "production")

    def resolve(token):
        if token not in {"worker", "peer"}:
            raise auth.AuthError(401, "로그인이 필요합니다.")
        return erp, {"usr": token, "can_audit": False}

    monkeypatch.setattr(auth, "resolve", resolve)
    client = TestClient(main.app, headers={"Authorization": "Bearer worker"})
    yield client, erp
    client.close()
    engine.dispose()


def test_private_receipts_only_no_audit_permission_or_other_user_information(feed):
    client, erp = feed
    erp.add("MINE")
    erp.add("OTHER", number="HIDDEN", actor="peer")
    response = client.get(PATH, params={"usr": "peer"})
    assert response.status_code == 200 and response.headers["cache-control"] == "private, no-store"
    assert response.json() == {
        "days": 30, "limit": 10, "more": False, "limited": False, "error": False,
        "items": [{"team": "구매", "number": "P-1", "title": "발주서", "todo_id": "MINE",
                   "confirmed_at": NOW.isoformat(), "method": "completed"}],
    }
    assert "OTHER" not in str(erp.calls) and "HIDDEN" not in str(erp.calls)
    assert client.get("/audit-logs").status_code == 403
    assert client.get(PATH).json() == response.json()
    with erp.sessions() as db:
        assert db.query(AuditLog).count() == 4  # 조회가 새 처리 이력을 만들지 않는다.
    client.headers["Authorization"] = "Bearer peer"
    assert [row["todo_id"] for row in client.get(PATH).json()["items"]] == ["OTHER"]


def test_unverified_then_rechecked_uses_first_confirmation_and_preserves_distinct_tasks(feed):
    client, erp = feed
    before = NOW - timedelta(hours=1)
    erp.add("A", at=before)
    erp.add("B", at=before, outcome="unverified")
    erp.event("B", history.CHECK, "already_closed", after="Closed", at=before + timedelta(minutes=20))
    for number in ("A", "B"):
        erp.event(number, history.CHECK, "already_closed", after="Closed")
    page = client.get(PATH).json()
    assert [(r["todo_id"], r["method"], r["confirmed_at"]) for r in page["items"]] == [
        ("B", "rechecked", (before + timedelta(minutes=20)).isoformat()),
        ("A", "completed", before.isoformat()),
    ]
    assert erp.calls.count(("read", "Purchase Order", "P-1")) == 1


def test_never_claim_a_standalone_check_failed_request_or_matching_only_by_document(feed):
    client, erp = feed
    erp.event("T-0", history.CHECK, "already_closed", after="Closed")
    for outcome in ("denied", "open", "changed"):
        erp.add(outcome, outcome=outcome)
        erp.event(outcome, history.CHECK, "already_closed", after="Closed")
    erp.add("unresolved", outcome="unverified")
    erp.add("different-version", outcome="unverified")
    erp.event("different-version", history.CHECK, "already_closed", after="Closed", version="b" * 64)
    erp.add("different-document", outcome="unverified")
    erp.event("different-document", history.CHECK, "already_closed", after="Closed", number="P-2")
    erp.add("checked-open", outcome="unverified")
    erp.event("checked-open", history.CHECK, "open", after="Open")
    erp.event("checked-open", history.CHECK, "already_closed", after="Closed")
    assert not client.get(PATH).json()["items"] and not erp.calls


def test_old_or_future_confirmations_do_not_enter_recent_history(feed):
    client, erp = feed
    erp.add("old", at=NOW - timedelta(days=30, seconds=1))
    erp.add("boundary", at=NOW - timedelta(days=30))
    erp.add("future", at=NOW + timedelta(seconds=1))
    assert [r["todo_id"] for r in client.get(PATH).json()["items"]] == ["boundary"]
    assert "old" not in str(erp.calls) and "future" not in str(erp.calls)


@pytest.mark.parametrize("updates", [
    {"status": "Open"}, {"status": "Cancelled"}, {"allocated_to": "peer"},
    {"reference_name": "P-2"}, {"reference_type": "Work Order"}, {"name": "DIFFERENT"},
])
def test_current_assignment_must_still_match_at_detail_read(feed, updates):
    client, erp = feed
    erp.add("T-1")
    erp.changed["T-1"] = updates
    page = client.get(PATH).json()
    assert not page["items"] and page["limited"] and "T-1" not in str(page)
    assert all(kind == "ToDo" for _, kind, _ in erp.calls)


@pytest.mark.parametrize("where", ["ToDo", "T-1", "Purchase Order", "P-1"])
def test_recheck_current_permissions_on_every_open(feed, where):
    client, erp = feed
    erp.add("T-1")
    assert len(client.get(PATH).json()["items"]) == 1
    erp.errors[where] = ERPPermissionError("숨김")
    page = client.get(PATH).json()
    assert page["limited"] and not page["items"] and not page["error"]
    assert "T-1" not in str(page) and "P-1" not in str(page)


@pytest.mark.parametrize("failure", [ERPError(), httpx.ReadTimeout("지연")])
def test_transport_error_and_expired_session_are_not_an_empty_success(feed, failure):
    client, erp = feed
    erp.add("T-1")
    erp.errors["P-1"] = failure
    page = client.get(PATH).json()
    assert page["error"] and not page["items"]
    erp.errors["P-1"] = ERPSessionExpired()
    assert client.get(PATH).status_code == 401


def test_recent_ten_with_restricted_entries_and_bounded_erp_queries(feed):
    client, erp = feed
    for i in range(23):
        erp.add(f"T-{i}", number=f"P-{i}", at=NOW - timedelta(minutes=i))
    first = client.get(PATH).json()
    assert [r["todo_id"] for r in first["items"]] == [f"T-{i}" for i in range(10)]
    assert first["more"] and len(erp.calls) == 22
    for i in range(3):
        erp.docs["ToDo"][f"T-{i}"]["status"] = "Open"
    second = client.get(PATH).json()
    assert second["more"] and second["limited"]
    assert [r["todo_id"] for r in second["items"]] == [f"T-{i}" for i in range(3, 13)]
    erp.calls.clear()
    erp.errors["ToDo"] = ERPPermissionError()
    hidden = client.get(PATH).json()
    assert not hidden["items"] and hidden["limited"] and hidden["more"]
    assert len(erp.calls) == 2


def test_incomplete_or_invalid_audit_data_is_not_exposed(feed):
    client, erp = feed
    erp.event("NO-INTENT", history.RESULT, "completed", after="Closed")
    erp.event("BAD", history.RESULT, "completed", after="Closed", version=None)
    page = client.get(PATH).json()
    assert page["limited"] and not page["items"] and not erp.calls


def test_interrupted_result_requires_confirmation_of_the_same_request(feed):
    client, erp = feed
    erp.add("T-1", outcome=None)
    page = client.get(PATH).json()
    assert page["limited"] and not page["items"] and not erp.calls
    erp.event("T-1", history.CHECK, "already_closed", after="Closed")
    page = client.get(PATH).json()
    assert not page["limited"] and page["items"][0]["method"] == "rechecked"


def test_newer_open_request_supersedes_old_receipt_even_if_document_is_same(feed):
    client, erp = feed
    erp.add("T-1")
    erp.add("T-1", outcome="unverified", version="b" * 64)
    erp.event("T-1", history.CHECK, "already_closed", after="Closed", version="a" * 64)
    assert not client.get(PATH).json()["items"] and not erp.calls


def test_audit_scan_limit_and_partial_transport_failure_are_visible(feed, monkeypatch):
    client, erp = feed
    monkeypatch.setattr(history, "AUDIT_LIMIT", 4)
    erp.add("not-scanned", number="P-3")
    erp.add("bad", number="P-2")
    erp.add("ok", number="P-1")
    erp.errors["P-2"] = ERPError()
    page = client.get(PATH).json()
    assert page["more"] and page["error"]
    assert [row["todo_id"] for row in page["items"]] == ["ok"]
    assert "not-scanned" not in str(erp.calls)


def test_production_only_and_no_history_requires_no_document_reads(feed, monkeypatch):
    client, erp = feed
    page = client.get(PATH).json()
    assert not page["items"] and not page["limited"] and not page["error"]
    client.headers.clear()
    assert client.get(PATH).status_code == 401
    monkeypatch.setattr(settings, "PRODUCTION", False)
    assert client.get(PATH).status_code == 404
    assert not erp.calls
