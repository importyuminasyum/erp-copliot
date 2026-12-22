"""업무 홈에서 본인 세션과 ERP 원본을 사용하고 실패를 빈 목록과 구분한다."""
import httpx
import pytest
from fastapi.testclient import TestClient

from app import auth, home, main, settings
from app.erp import ERPError, ERPPermissionError, ERPSessionExpired


@pytest.fixture
def scoped(monkeypatch):
    monkeypatch.setattr(settings, "PRODUCTION", True)
    monkeypatch.setattr(settings, "ENV", "production")
    clients = {uid: object() for uid in ("worker", "peer")}
    def resolve(token):
        if token not in clients:
            raise auth.AuthError(401, "로그인이 필요합니다.")
        return clients[token], {"usr": token, "teams": ["생산"], "can_approve": token == "peer"}
    def tasks(erp, user):
        assert erp is clients[user["usr"]]
        return {"items": [{"number": "W-" + user["usr"]}], "limited": False, "more": False}
    monkeypatch.setattr(auth, "resolve", resolve)
    monkeypatch.setattr(home, "assignments", tasks)
    monkeypatch.setattr(home, "pending", tasks)
    return TestClient(main.app)


def get(client, who="worker"):
    return client.get("/home/inbox?usr=peer&team=영업", headers={"Authorization": "Bearer " + who})


def test_inbox_uses_only_current_session(scoped):
    assert scoped.get("/home/inbox").status_code == 401
    for uid in ["worker", "peer", "worker"]:
        response = get(scoped, uid)
        assert response.status_code == 200 and response.headers["cache-control"] == "private, no-store"
        data = response.json()
        assert data["scope"] == "personal" and data["teams"] == ["생산"]
        assert data["can_review"] == (uid == "peer")
        assert all(s["items"] == [{"number": "W-" + uid}] for s in data["sections"].values())


@pytest.mark.parametrize("failure", [ERPError("A"), httpx.ReadTimeout("B"), KeyError("C"), ERPPermissionError("D")])
def test_error_and_permission_do_not_hide_other_section(scoped, monkeypatch, failure):
    def unavailable(*args):
        raise failure
    monkeypatch.setattr(home, "pending", unavailable)
    data = get(scoped).json()["sections"]
    assert data["assignments"]["items"] and not data["assignments"]["error"]
    denied = isinstance(failure, ERPPermissionError)
    assert data["pending"] == {"items": [], "limited": denied, "error": not denied, "more": False}


def test_expired_session_discards_entire_response(scoped, monkeypatch):
    def expired(*args):
        raise ERPSessionExpired()
    monkeypatch.setattr(home, "pending", expired)
    response = get(scoped)
    assert response.status_code == 401 and "W-worker" not in response.text


def test_demo_labels_shared_account(monkeypatch):
    class Demo:
        def _request(self, method, url):
            assert method == "GET" and url.endswith("get_logged_user")
            return {"message": "shared"}
    def feed(client, user):
        assert user == {"usr": "shared"}
        return {"items": [], "limited": False, "more": False}
    monkeypatch.setattr(main, "get_erp", Demo)
    monkeypatch.setattr(home, "assignments", feed)
    monkeypatch.setattr(home, "pending", feed)
    assert get(TestClient(main.app)).json()["scope"] == "shared"
