"""에이전트 실행 API: 뒤에서 실행 → 상태 확인, 오류 표시, 입력 검사. ERP·LLM 없이 가짜 그래프로."""
import os
import time

os.environ.setdefault("LLM_MODE", "off")

from fastapi.testclient import TestClient  # noqa: E402

from app import main  # noqa: E402
from app.erp import ERPError  # noqa: E402

client = TestClient(main.app)
STORE: dict[str, dict] = {}


def fake_snapshot(run_id):
    return STORE.get(run_id)


def wait_until_done(run_id, timeout=5):
    end = time.time() + timeout
    while time.time() < end:
        r = client.get(f"/agent/runs/{run_id}").json()
        if r["status"] != "running":
            return r
        time.sleep(0.05)
    raise AssertionError("끝나지 않음")


def test_runs_in_background_then_done(monkeypatch):
    def fake_start(run_id, name, path):
        time.sleep(0.3)
        STORE[run_id] = {"run_id": run_id, "file_name": name, "steps": [{"name": "문서 읽기"}],
                         "waiting_for_approval": True}

    monkeypatch.setattr(main.graph, "start", fake_start)
    monkeypatch.setattr(main.graph, "snapshot", fake_snapshot)
    r = client.post("/agent/runs", data={"sample": "QC-2412-003_재검사_불합격.pdf"}).json()
    assert r["status"] == "running" and r["steps"] == []  # 바로 돌아옴
    done = wait_until_done(r["run_id"])
    assert done["status"] == "done" and done["waiting_for_approval"] is True


def test_error_is_reported(monkeypatch):
    def boom(*a):
        raise ERPError("ERPNext 로그인 실패 (401)")

    monkeypatch.setattr(main.graph, "start", boom)
    monkeypatch.setattr(main.graph, "snapshot", fake_snapshot)
    r = client.post("/agent/runs", data={"sample": "QC-2411-009_합격.pdf"}).json()
    done = wait_until_done(r["run_id"])
    assert done["status"] == "error" and "로그인 실패" in done["error"]
    r = client.post("/agent/runs", data={"sample": "QC-2411-009_합격.pdf", "wait": "true"})
    assert r.status_code == 502


def test_input_validation():
    assert client.post("/agent/runs", data={}).status_code == 400
    assert client.post("/agent/runs", data={"sample": "없는파일.pdf"}).status_code == 404
    r = client.post("/agent/runs", files={"file": ("memo.txt", b"hello", "text/plain")})
    assert r.status_code == 400
    assert client.get("/agent/runs/nope").status_code == 404


# ---------------- 승인자 로그인 (AUTH_MODE=erpnext) ----------------

def _cr(monkeypatch):
    """대기 중인 변경 요청 하나를 만들고, 그래프 재개는 가짜로."""
    from app.db import ChangeRequest, SessionLocal
    with SessionLocal() as db:
        cr = ChangeRequest(run_id="t-auth", kind="lot_block", target="Batch/X", title="t", summary="s",
                           evidence={}, actions=[])
        db.add(cr)
        db.commit()
        cid = cr.id
    decided = {}

    def fake_decide(run_id, approved, by, reason):
        decided.update(by=by)
        with SessionLocal() as db:
            db.get(ChangeRequest, cid).status = "승인·반영"
            db.commit()

    monkeypatch.setattr(main.graph, "decide", fake_decide)
    return cid, decided


def test_auth_off_uses_typed_name(monkeypatch):
    monkeypatch.setattr(main.auth, "MODE", "off")
    cid, decided = _cr(monkeypatch)
    assert client.post(f"/change-requests/{cid}/approve", json={"by": "품질팀 홍길동"}).status_code == 200
    assert decided["by"] == "품질팀 홍길동"


def test_auth_on_requires_login_and_role(monkeypatch):
    monkeypatch.setattr(main.auth, "MODE", "erpnext")
    cid, decided = _cr(monkeypatch)
    # 로그인 없이 → 401
    assert client.post(f"/change-requests/{cid}/approve", json={"by": "아무나"}).status_code == 401
    # 권한 없는 사용자 → 403
    viewer = main.auth.make_token({"usr": "op@eta", "name": "작업자", "roles": ["Stock User"], "can_approve": False})
    r = client.post(f"/change-requests/{cid}/approve", json={}, headers={"Authorization": f"Bearer {viewer}"})
    assert r.status_code == 403 and "Quality Manager" in r.json()["detail"]
    # 위조 토큰 → 401
    r = client.post(f"/change-requests/{cid}/approve", json={}, headers={"Authorization": f"Bearer {viewer[:-3]}abc"})
    assert r.status_code == 401
    # 품질 관리자 → 승인, 이름은 입력값이 아니라 ERPNext 이름
    qm = main.auth.make_token({"usr": "qm@eta", "name": "김현태", "roles": ["Quality Manager"], "can_approve": True})
    r = client.post(f"/change-requests/{cid}/approve", json={"by": "다른 이름"}, headers={"Authorization": f"Bearer {qm}"})
    assert r.status_code == 200 and decided["by"] == "김현태 (qm@eta)"


def test_login_checks_erpnext(monkeypatch):
    monkeypatch.setattr(main.auth, "MODE", "erpnext")
    monkeypatch.setattr(main.auth, "check_erpnext_password", lambda u, p: p == "맞는비번")

    class FakeERP:
        def get_doc(self, doctype, name):
            return {"full_name": "김현태", "roles": [{"role": "Quality Manager"}, {"role": "Stock User"}]}

    monkeypatch.setattr(main.auth, "get_erp", lambda: FakeERP())
    assert client.post("/auth/login", json={"usr": "qm@eta", "pwd": "틀림"}).status_code == 401
    r = client.post("/auth/login", json={"usr": "qm@eta", "pwd": "맞는비번"}).json()
    assert r["user"]["can_approve"] is True and r["user"]["name"] == "김현태"
    assert main.auth.read_token(r["token"])["usr"] == "qm@eta"


def test_run_response_always_has_run_id(monkeypatch):
    # 그래프가 막 시작돼 스냅숏에 run_id가 아직 없을 때도 응답에는 run_id가 있어야 함
    from app import main
    main.RUNS["abc123"] = {"status": "running", "error": None, "file_name": "x.pdf"}
    monkeypatch.setattr(main.graph, "snapshot", lambda rid: {"steps": [], "waiting_for_approval": False})
    r = main.agent_run_get("abc123")
    assert r["run_id"] == "abc123" and r["file_name"] == "x.pdf"
