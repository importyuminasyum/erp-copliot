"""모의 ERP의 REST 요청과 임시 감사 DB로 배정 1건의 완료·재확인을 검증한다."""
from concurrent.futures import ThreadPoolExecutor
import json

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import sessionmaker

from app import assignment_actions as actions, auth, home, main, settings
from app.db import AuditLog, Base
from app.erp import ERPClient

COMPLETE = "/home/assignments/complete"
CHECK = "/home/assignments/check"
MODIFIED = "2026-12-17 09:03:01.123456"
SENDER = "sender@example.test"


class Records:
    def __init__(self):
        base = dict(doctype="ToDo", status="Open", allocated_to="worker", modified=MODIFIED,
                    reference_type="Purchase Order", reference_name="PO-1", description="비공개 메모")
        self.docs = {
            "ToDo": {
                "T-1": dict(base, name="T-1", assigned_by=SENDER, priority="High", date="2026-12-21"),
                "T-2": dict(base, name="T-2", assigned_by="worker"),
            },
            "Purchase Order": {"PO-1": dict(name="PO-1", docstatus=1, status="To Receive")},
            "User": {SENDER: dict(name=SENDER, roles=[{"role": "영업부"}])},
        }
        self.puts = []
        self.block = None
        self.behaviour = "ok"
        self.after_failure = None

    def serve(self, request):
        _, api, resource, kind, *keys = request.url.path.split("/")
        assert (api, resource) == ("api", "resource")
        if request.method == "PUT":
            assert kind == "ToDo" and len(keys) == 1
            task = self.docs[kind][keys[0]]
            body = json.loads(request.content)
            self.puts.append((keys[0], body))
            assert task["status"] == "Open" and body == {"status": "Closed", "modified": task["modified"]}
            if self.behaviour == "denied":
                return httpx.Response(403)
            if self.behaviour == "stale":
                task["modified"] = "2026-12-18 10:00:01"
                return httpx.Response(409, text="변경 충돌")
            if self.behaviour not in ("no_change", "timeout_before"):
                task.update(status="Closed", modified="2026-12-22 10:00:01")
            if self.behaviour == "reassigned":
                task.update(allocated_to="peer")
            if self.behaviour.startswith("timeout"):
                raise httpx.ReadTimeout("응답 유실")
            # ERP 응답만 신뢰하면 미반영인 경우에도 완료로 오인한다.
            return httpx.Response(200, json={"data": {**task, "status": "Closed"}})
        assert request.method == "GET"
        if self.puts and self.after_failure:
            return httpx.Response(self.after_failure)
        if self.block == (kind, "doc" if keys else "list"):
            return httpx.Response(403)
        if keys:
            row = self.docs[kind].get(keys[0])
            return httpx.Response(200, json={"data": row}) if row else httpx.Response(404)
        rows = list(self.docs[kind].values())
        for field, op, value in json.loads(request.url.params["filters"]):
            assert op == "="
            rows = [r for r in rows if r.get(field) == value]
        return httpx.Response(200, json={"data": [{"name": r["name"]} for r in rows]})


@pytest.fixture
def scoped(monkeypatch, tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'assignments.db'}")
    Base.metadata.create_all(engine)
    sessions = sessionmaker(engine)
    monkeypatch.setattr(actions, "SessionLocal", sessions)
    monkeypatch.setattr(auth, "SessionLocal", sessions)
    monkeypatch.setattr(main, "SessionLocal", sessions)
    monkeypatch.setattr(settings, "PRODUCTION", True)
    monkeypatch.setattr(settings, "ENV", "production")
    monkeypatch.setattr(settings, "TEAMS", {"영업부", "구매부"})
    monkeypatch.setattr(home, "pending", lambda *_: {"items": [], "limited": False, "more": False})
    records = Records()
    erp = ERPClient("http://erp.test", "worker", "")
    erp.http.close()
    erp.http = httpx.Client(base_url=erp.url, transport=httpx.MockTransport(records.serve))
    erp._logged_in = True

    def resolve(token):
        if token not in ("worker", "peer", "auditor"):
            raise auth.AuthError(401, "로그인이 필요합니다.")
        return erp, {"usr": token, "teams": ["구매부"], "can_audit": token == "auditor"}

    monkeypatch.setattr(auth, "resolve", resolve)
    client = TestClient(main.app, headers={"Authorization": "Bearer worker"})

    def audits():
        with sessions() as db:
            return db.query(AuditLog).order_by(AuditLog.id).all()

    yield client, records, audits
    client.close()
    erp.http.close()
    engine.dispose()


def inbox(client):
    return client.get("/home/inbox").json()["sections"]["assignments"]["items"][0]


def selected(client, todo_id="T-1"):
    group = inbox(client)
    todo = next(t for t in group["todos"] if t["todo_id"] == todo_id)
    return dict(team=group["team"], number=group["number"], todo_id=todo_id, version=todo["version"])


def complete(client, ref):
    return client.post(COMPLETE, json={**ref, "confirmed": True})


def test_only_selected_assignment_changes_and_original_is_untouched(scoped):
    client, erp, audits = scoped
    group = inbox(client)
    assert len(group["todos"]) == 2
    first, second = group["todos"]
    assert first["kind"] == "handoff" and first["from_team"] == "영업부"
    assert first["priority"] == "high" and first["due"] == "2026-12-21"
    assert second["kind"] == "assigned" and second["from_team"] is None
    assert SENDER not in str(group) and "비공개 메모" not in str(group)
    ref = selected(client, "T-2")
    response = complete(client, ref)
    assert response.json()["status"] == "completed"
    assert response.headers["cache-control"] == "private, no-store"
    assert erp.puts == [("T-2", {"status": "Closed", "modified": MODIFIED})]
    assert erp.docs["Purchase Order"]["PO-1"]["status"] == "To Receive"
    assert [r["todo_id"] for r in inbox(client)["todos"]] == ["T-1"]
    requested, result = audits()
    assert requested.action == "배정 업무 완료 요청" and requested.detail["confirmed"] is True
    assert result.action == "배정 업무 완료 결과" and result.detail["status"] == "completed"
    assert result.actor == "worker" and result.target == "T-2" and result.detail["number"] == "PO-1"
    assert result.detail["after"] == "Closed" and requested.detail["before"] == "Open"
    assert SENDER not in str(result.detail) and "비공개 메모" not in str(result.detail)
    assert client.get("/audit-logs").status_code == 403
    client.headers["Authorization"] = "Bearer auditor"
    logs = client.get("/audit-logs").json()
    assert [e["detail"]["status"] for e in logs] == ["completed", "requested"]


def test_concurrent_clicks_are_single_write(scoped):
    client, erp, _ = scoped
    ref = selected(client)
    with ThreadPoolExecutor(max_workers=2) as workers:
        states = list(workers.map(lambda _: complete(client, ref).json()["status"], range(2)))
    assert sorted(states) == ["already_closed", "completed"] and len(erp.puts) == 1


def test_read_only_blocks_completion_only_and_does_not_record_input(scoped, monkeypatch):
    client, erp, audits = scoped
    monkeypatch.setattr(settings, "ERP_READ_ONLY", True)
    ref = selected(client)
    response = complete(client, ref)
    assert response.status_code == 403 and "읽기 전용" in response.json()["detail"]
    blocked, = audits()
    assert blocked.actor == "worker" and blocked.action == "ERP 변경 차단" and blocked.target == "배정 완료"
    assert blocked.detail == {"reason": "읽기 전용 모드"}
    assert client.post(CHECK, json=ref).json()["status"] == "open"
    assert erp.docs["ToDo"]["T-1"]["status"] == "Open" and not erp.puts
    monkeypatch.setattr(settings, "ERP_READ_ONLY", False)
    assert complete(client, ref).json()["status"] == "completed" and len(erp.puts) == 1


def test_read_only_stays_blocked_when_recording_is_unavailable(scoped, monkeypatch):
    client, erp, _ = scoped
    monkeypatch.setattr(settings, "ERP_READ_ONLY", True)

    def fail(*args, **kwargs):
        raise SQLAlchemyError()

    monkeypatch.setattr(auth, "log", fail)
    response = complete(client, selected(client))
    assert response.status_code == 403 and "읽기 전용" in response.json()["detail"] and not erp.puts


def test_no_action_without_personal_session_and_explicit_confirmation(scoped, monkeypatch):
    client, erp, _ = scoped
    ref = selected(client)
    for extra in ({}, {"confirmed": False}, {"confirmed": 1}, {"confirmed": "true"},
                  {"confirmed": True, "usr": "peer"}, {"confirmed": True, "todo_id": ["T-1", "T-2"]}):
        assert client.post(COMPLETE, json={**ref, **extra}).status_code == 422
    assert client.post(CHECK, json={**ref, "confirmed": True}).status_code == 422
    assert client.post(CHECK, json=ref).json()["status"] == "open"
    client.headers.clear()
    assert complete(client, ref).status_code == 401
    monkeypatch.setattr(settings, "PRODUCTION", False)
    assert complete(client, ref).status_code == client.post(CHECK, json=ref).status_code == 404
    assert not erp.puts


def test_missing_revision_or_shared_mode_has_no_completion_handle(scoped, monkeypatch):
    client, erp, _ = scoped
    erp.docs["ToDo"]["T-1"].pop("modified")
    assert [t["todo_id"] for t in inbox(client)["todos"]] == ["T-2"]
    monkeypatch.setattr(settings, "PRODUCTION", False)
    assert "todos" not in home.assignments(DemoReader(), {"usr": "worker"})["items"][0]


class DemoReader:
    def get_list(self, kind, **kwargs):
        return [{"name": "T-1" if kind == "ToDo" else "PO-1"}]

    def get_doc(self, kind, name):
        return {"name": name, "allocated_to": "worker", "status": "Open", "modified": MODIFIED,
                "reference_type": "Purchase Order", "reference_name": "PO-1"}


@pytest.mark.parametrize("change, code", [
    ({"modified": "2026-12-21 10:00:01"}, 409), ({"status": "Cancelled"}, 409),
    ({"assigned_by": "other"}, 409), ({"date": "2026-12-25"}, 409),
    ({"allocated_to": "peer"}, 404), ({"reference_name": "PO-2"}, 404), ({"reference_type": "Item"}, 404),
])
def test_assignment_must_be_unchanged_since_confirmation(scoped, change, code):
    client, erp, audits = scoped
    ref = selected(client)
    erp.docs["ToDo"]["T-1"].update(change)
    assert complete(client, ref).status_code == code
    assert not erp.puts and audits()[-1].action == "배정 업무 완료 차단"


def test_selected_version_is_bound_to_one_todo_even_for_same_order(scoped):
    client, erp, _ = scoped
    ref = selected(client)
    assert complete(client, {**ref, "todo_id": "T-2"}).status_code == 409
    assert not erp.puts


@pytest.mark.parametrize("kind", ["ToDo", "Purchase Order"])
@pytest.mark.parametrize("level", ["list", "doc"])
def test_current_assignment_and_original_permissions_are_both_required(scoped, kind, level):
    client, erp, audits = scoped
    ref = selected(client)
    erp.block = kind, level
    assert complete(client, ref).status_code == client.post(CHECK, json=ref).status_code == 404
    assert not erp.puts
    assert all(row.target == "내 배정 업무" and "PO-1" not in str(row.detail) for row in audits())


def test_other_person_cannot_complete_or_check(scoped):
    client, erp, _ = scoped
    ref = selected(client)
    client.headers["Authorization"] = "Bearer peer"
    assert complete(client, ref).status_code == client.post(CHECK, json=ref).status_code == 404
    assert not erp.puts


@pytest.mark.parametrize("behaviour, code", [("denied", 403), ("stale", 409)])
def test_erp_rejects_write_and_failure_is_audited(scoped, behaviour, code):
    client, erp, audits = scoped
    erp.behaviour = behaviour
    assert complete(client, selected(client)).status_code == code
    assert erp.docs["ToDo"]["T-1"]["status"] == "Open"
    assert audits()[-1].detail["status"] in ("denied", "changed")


def test_commit_with_lost_response_is_reconciled_without_second_write(scoped):
    client, erp, audits = scoped
    ref = selected(client)
    erp.behaviour = "timeout_after"
    assert complete(client, ref).json()["status"] == "completed"
    assert audits()[-1].detail["erp_response"] is False
    assert client.post(CHECK, json=ref).json()["status"] == "already_closed"
    assert len(erp.puts) == 1


@pytest.mark.parametrize("failure", [401, 403, 500])
def test_post_write_read_failure_does_not_claim_completion(scoped, failure):
    client, erp, audits = scoped
    ref = selected(client)
    erp.after_failure = failure
    response = complete(client, ref)
    if failure == 401:
        assert response.status_code == 401
    else:
        assert response.json()["status"] == "unverified"
    assert audits()[-1].detail["status"] == "unverified"
    erp.after_failure = None
    assert client.post(CHECK, json=ref).json()["status"] == "already_closed"
    assert len(erp.puts) == 1


def test_post_write_reassignment_cannot_be_reported_as_success(scoped):
    client, erp, audits = scoped
    ref = selected(client)
    erp.behaviour = "reassigned"
    assert complete(client, ref).json()["status"] == "unverified"
    assert audits()[-1].detail["status"] == "unverified"
    assert client.post(CHECK, json=ref).status_code == 404
    assert len(erp.puts) == 1


@pytest.mark.parametrize("behaviour, status", [("no_change", "open"), ("timeout_before", "unverified")])
def test_failed_or_uncertain_write_requires_read_only_check_before_retry(scoped, behaviour, status):
    client, erp, _ = scoped
    ref = selected(client)
    erp.behaviour = behaviour
    assert complete(client, ref).json()["status"] == status
    assert complete(client, ref).json()["status"] == "unverified"
    assert client.post(CHECK, json=ref).json()["status"] == "open"
    assert len(erp.puts) == 1
    erp.behaviour = "ok"
    assert complete(client, ref).json()["status"] == "completed"
    assert len(erp.puts) == 2


@pytest.mark.parametrize("failed_step", ["SessionLocal", "log"])
def test_cannot_write_without_durable_audit(scoped, monkeypatch, failed_step):
    client, erp, _ = scoped
    ref = selected(client)

    def unavailable(*args, **kwargs):
        raise SQLAlchemyError()

    monkeypatch.setattr(actions, failed_step, unavailable)
    assert complete(client, ref).status_code == 503
    assert not erp.puts


@pytest.mark.parametrize("behaviour, expected", [("ok", "already_closed"), ("timeout_before", "open")])
def test_only_durable_request_survives_interruption_check_before_repeating(scoped, monkeypatch, behaviour, expected):
    client, erp, audits = scoped
    ref = selected(client)
    erp.behaviour = behaviour
    record = actions.log

    def result_unavailable(db, uid, action, target, **detail):
        if action == "배정 업무 완료 결과":
            raise SQLAlchemyError()
        record(db, uid, action, target, **detail)

    with monkeypatch.context() as patch:
        patch.setattr(actions, "log", result_unavailable)
        assert complete(client, ref).status_code == 503
    assert [event.detail["status"] for event in audits()] == ["requested"]
    if expected == "open":
        assert complete(client, ref).json()["status"] == "unverified"
    assert client.post(CHECK, json=ref).json()["status"] == expected
    assert audits()[-1].detail["status"] == expected
    assert len(erp.puts) == 1
