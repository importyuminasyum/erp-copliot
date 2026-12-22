"""등록자·승인자 분리는 실제 ERP 대신 동일한 표시 이름을 가진 모의 계정과 임시 DB로 확인한다."""
from pathlib import Path
import os
import runpy
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import sessionmaker

from app import access, auth, main, settings
from app.db import Base, ChangeRequest, RunAccess, now


def headers(uid):
    return {"Authorization": "Bearer " + uid}


@pytest.fixture
def pilot(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'requests.db'}")
    Base.metadata.create_all(engine)
    sessions = sessionmaker(engine, expire_on_commit=False)
    for module in (main, access, auth):
        monkeypatch.setattr(module, "SessionLocal", sessions)
    monkeypatch.setattr(settings, "PRODUCTION", True)
    monkeypatch.setattr(settings, "ENV", "production")
    monkeypatch.setattr(settings, "SEPARATE_APPROVAL", True)
    monkeypatch.setattr(auth, "MODE", "erpnext")
    snapshots, calls = {}, []
    with sessions.begin() as db:
        for i, state in enumerate(["대기", "부분 반영", "반영 확인 필요", "대기", "승인·반영", "대기"], 1):
            run = f"check-{i}"
            db.add(ChangeRequest(id=i, run_id=run, target=f"Batch/L-{i}", title=f"검토 {i}",
                                 status=state, kind="lot_block", summary="", actions=[],
                                 evidence={"impact": {"shipments": []}}))
            if i != 6:
                db.add(RunAccess(run_id=run, owner="peer" if i == 4 else "registrar", teams=["품질"],
                                 filename="숨은 경로.pdf", expires_at=now()))
            snapshots[run] = {"change_request_id": i, "waiting_for_approval": state == "대기"}

    class Reader:
        def get_list(self, doctype, *, filters, **kw):
            assert doctype == "Batch"
            return [{"name": value} for value in filters[0][2]]

    def resolve(uid):
        if uid not in {"registrar", "peer", "sales", "auditor"}:
            raise auth.AuthError(401, "로그인이 필요합니다.")
        return Reader(), {"usr": uid, "name": "동명이인", "teams": ["영업" if uid == "sales" else "품질"],
                          "can_approve": True, "can_audit": uid == "auditor"}

    def decide(run_id, approved, by, reason):
        calls.append(("approve" if approved else "reject", run_id, by))
        with sessions.begin() as db:
            db.query(ChangeRequest).filter_by(run_id=run_id).one().status = "승인·반영" if approved else "거절"

    def recover(erp, cr):
        calls.append(("recover", cr.run_id, auth.current()["usr"]))
        return [{"ok": True}]

    monkeypatch.setattr(auth, "resolve", resolve)
    monkeypatch.setattr(main.graph, "snapshot", snapshots.get)
    monkeypatch.setattr(main.graph, "decide", decide)
    monkeypatch.setattr(main.changes, "recover", recover)
    yield SimpleNamespace(client=TestClient(main.app, headers=headers("registrar")), sessions=sessions, calls=calls)
    engine.dispose()


def audit(client, number):
    return client.get("/audit-logs", params={"request_id": number}, headers=headers("auditor")).json()


def test_same_scope_distinct_decision_flags_on_list_single_and_run(pilot):
    c = pilot.client
    assert c.get("/auth/mode").json()["separate_approval"] is True
    assert c.get("/auth/me").json()["can_approve"] is True
    assert c.get("/change-requests/summary").json() == {"pending": 2, "recovery": 2, "applied": 1}
    for account, restricted in [("registrar", {1, 2, 3}), ("peer", {4})]:
        h = headers(account)
        rows = c.get("/change-requests", headers=h).json()
        assert {r["id"] for r in rows} == {1, 2, 3, 4, 5}
        for row in rows:
            n = row["id"]
            assert row == c.get(f"/change-requests/{n}", headers=h).json()
            result = c.get("/agent/runs/" + row["run_id"], headers=h).json()
            for data in (result, row):
                assert data.get("decision_restricted") is (True if n in restricted else None)
                assert all(text not in str(data) for text in ["registrar", "peer", "숨은 경로"])
    assert not audit(c, 1)


@pytest.mark.parametrize("index,path,operation", [
    (1, "approve", "승인"), (1, "reject", "거절"), (2, "recover", "재반영"), (3, "recover", "재반영"),
])
def test_self_decision_blocked_and_audited_before_any_operation(pilot, index, path, operation):
    c = pilot.client
    url = f"/change-requests/{index}"
    before = c.get(url).json()
    r = c.post(url + "/" + path, json={"by": "peer", "reason": "입력한 문구"})
    assert r.status_code == 403 and "등록자와 다른 승인자" in r.json()["detail"]
    assert not pilot.calls and c.get(url).json() == before
    row, = audit(c, index)
    assert row["actor"] == "registrar" and row["action"] == "변경 요청 결재 차단"
    assert row["detail"] == {"change_request_id": index, "operation": operation, "reason": "등록자와 승인자 동일"}
    assert "입력한 문구" not in str(row) and "peer" not in str(row)


@pytest.mark.parametrize("owner", ["", "  ", "Guest", " registrar", "REGISTRAR"])
def test_unresolved_owner_and_equivalent_account_cannot_decide(pilot, owner):
    with pilot.sessions.begin() as db:
        db.get(RunAccess, "check-1").owner = owner
    c = pilot.client
    assert c.get("/change-requests/1").json()["decision_restricted"]
    assert c.post("/change-requests/1/approve", json={}).status_code == 403 and not pilot.calls
    reason = audit(c, 1)[0]["detail"]["reason"]
    assert reason == ("등록자와 승인자 동일" if owner == "REGISTRAR" else "등록자 확인 불가")


@pytest.mark.parametrize("index,path", [(1, "approve"), (1, "reject"), (2, "recover"), (3, "recover")])
def test_other_approver_in_same_team_can_decide(pilot, index, path):
    r = pilot.client.post(f"/change-requests/{index}/{path}", headers=headers("peer"),
                          json={"by": "등록자", "reason": "재검토"})
    assert r.status_code == 200 and "decision_restricted" not in r.json()
    assert pilot.calls == [(path, f"check-{index}", "peer" if path == "recover" else "동명이인 (peer)")]
    assert "결재 차단" not in str(audit(pilot.client, index))


def test_visibility_and_existing_state_checks_take_priority(pilot):
    c = pilot.client
    h = headers("sales")
    assert not c.get("/change-requests", headers=h).json()
    assert c.get("/agent/runs/check-1", headers=h).status_code == 404
    assert c.get("/change-requests/1", headers=h).status_code == 404
    assert c.post("/change-requests/1/approve", headers=h, json={}).status_code == 404
    assert c.post("/change-requests/2/recover", headers=h, json={"reason": "검토"}).status_code == 409
    assert c.post("/change-requests/5/approve", json={}).status_code == 409
    assert c.post("/change-requests/6/approve", json={}).status_code == 404
    assert not c.get("/audit-logs", headers=headers("auditor")).json() and not pilot.calls


def test_read_only_takes_priority(pilot, monkeypatch):
    monkeypatch.setattr(settings, "ERP_READ_ONLY", True)
    c = pilot.client
    r = c.post("/change-requests/1/approve", json={})
    assert r.status_code == 403 and "읽기 전용" in r.json()["detail"]
    assert not audit(c, 1) and not pilot.calls
    assert c.get("/audit-logs", headers=headers("auditor")).json()[0]["action"] == "ERP 변경 차단"


def test_audit_failure_still_refuses_self_decision(pilot, monkeypatch):
    def failed(*args, **kwargs):
        raise SQLAlchemyError()

    monkeypatch.setattr(access, "log", failed)
    response = pilot.client.post("/change-requests/1/approve", json={})
    assert response.status_code == 403 and "기록을 저장하지 못했습니다" in response.json()["detail"]
    assert not pilot.calls


def test_default_policy_preserves_previous_contract(pilot, monkeypatch):
    monkeypatch.setattr(settings, "SEPARATE_APPROVAL", False)
    c = pilot.client
    assert "separate_approval" not in c.get("/auth/mode").json()
    for url in ("/change-requests", "/change-requests/1", "/agent/runs/check-1"):
        assert "decision_restricted" not in c.get(url).text
    assert c.post("/change-requests/1/approve", json={}).status_code == 200
    assert pilot.calls == [("approve", "check-1", "동명이인 (registrar)")]


def test_setting_is_explicit_and_production_only(tmp_path, monkeypatch):
    flag = "COPILOT_SEPARATE_APPROVAL"
    config = Path(settings.__file__)
    monkeypatch.setattr(os, "environ", {})
    assert not runpy.run_path(str(config))["SEPARATE_APPROVAL"]
    os.environ[flag] = "1"
    with pytest.raises(RuntimeError, match=flag):
        runpy.run_path(str(config))
    os.environ.update(COPILOT_ENV="production", COPILOT_TEAM_ROLES="품질", ERP_URL="https://erp.invalid",
                      COPILOT_PRODUCTION_DIR=str(tmp_path / "pilot"))
    assert runpy.run_path(str(config))["SEPARATE_APPROVAL"]
    os.environ[flag] = "0"
    assert not runpy.run_path(str(config))["SEPARATE_APPROVAL"]
    for invalid in ("", " 1", "yes", "true", "01", "2"):
        os.environ[flag] = invalid
        with pytest.raises(RuntimeError, match=flag):
            runpy.run_path(str(config))
