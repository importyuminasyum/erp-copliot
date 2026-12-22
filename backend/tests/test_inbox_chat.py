"""개인 업무 질문은 로그인 세션에 속한 홈의 현재 근거만 사용한다."""
import json
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from app import auth, home, main, settings
from app.agent import chat, inbox_chat
from app.erp import ERPError, ERPPermissionError, ERPSessionExpired

TODAY = date.today()
YESTERDAY = (TODAY - timedelta(days=1)).isoformat()


def item(number, kind="assigned", due=None, **kwargs):
    return dict(team="생산", number=number, title="작업 지시서", reason=kind + " 근거", action=kind + " 대조",
                priority="normal", kind=kind, due=due) | kwargs


def section(*items, **flags):
    return {"items": list(items), "limited": False, "more": False, **flags}


@pytest.fixture
def scoped(monkeypatch):
    monkeypatch.setattr(settings, "PRODUCTION", True)
    monkeypatch.setattr(settings, "ENV", "production")
    sessions = {uid: object() for uid in ("worker", "peer")}
    def resolve(token):
        if token not in sessions:
            raise auth.AuthError(401, "로그인이 필요합니다.")
        return sessions[token], {"usr": token, "teams": ["생산"]}
    def tasks(erp, user):
        assert erp is sessions[user["usr"]]
        return section(item("WO-" + user["usr"], "handoff", from_team="설계"),
                       item("WO-URGENT", priority="high"), item("WO-TODAY", due=TODAY.isoformat()))
    def drafts(erp, user):
        assert erp is sessions[user["usr"]]
        return section(item("WO-" + user["usr"], "pending", due=YESTERDAY), item("WO-OPEN", "pending"))
    monkeypatch.setattr(auth, "resolve", resolve)
    monkeypatch.setattr(home, "assignments", tasks)
    monkeypatch.setattr(home, "pending", drafts)
    monkeypatch.setattr(chat, "classify", lambda q: None)
    return TestClient(main.app)


def ask(client, text, uid="worker", **kwargs):
    response = client.post("/agent/chat", json={"question": text, **kwargs},
                           headers={"Authorization": "Bearer " + uid})
    assert response.status_code == 200 and "no-store" in response.headers["cache-control"]
    *events, end = map(json.loads, response.text.splitlines())
    assert end == {"done": True}
    return events[-1]


def test_priority_deduplication_and_fresh_session(scoped, monkeypatch):
    assert scoped.post("/agent/chat", json={"question": "오늘 내가 할 일"}).status_code == 401
    for uid in ("worker", "peer", "worker"):
        result = ask(scoped, "오늘 내가 할 일 알려줘", uid)
        assert result["page"] == "home"
        assert [r["number"] for r in result["inbox_refs"]] == [
            "WO-" + uid, "WO-URGENT", "WO-TODAY", "WO-OPEN"]
        assert all(s in result["text"] for s in ("기한 지남", "설계에서 인계", "handoff 근거", "pending 근거",
                                               "pending 대조", "긴급", "오늘까지"))
        assert result["text"].count("WO-" + uid) == 1
    monkeypatch.setattr(home, "assignments", lambda *a: section())
    assert ask(scoped, "내가 인계받은 업무를 보여줘")["inbox_refs"] == []


@pytest.mark.parametrize("q,numbers", [
    ("내 인계 업무", ["WO-worker"]),
    ("나에게 배정된 업무 목록", ["WO-URGENT", "WO-TODAY", "WO-worker"]),
    ("내 미처리 문서를 알려줘", ["WO-worker", "WO-OPEN"]),
    ("미처리 문서", ["WO-worker", "WO-OPEN"]),
    ("기한이 지난 업무를 보여줘", ["WO-worker"]),
    ("기한 지난 업무", ["WO-worker"]),
])
def test_filters(scoped, q, numbers):
    assert [r["number"] for r in ask(scoped, q, mode="erp")["inbox_refs"]] == numbers


def test_restricted_and_partial_results_are_not_reported_as_zero(scoped, monkeypatch):
    def denied(*args):
        raise ERPPermissionError("ERP 내부 정보")
    def failed(*args):
        raise ERPError("서버 원문")
    monkeypatch.setattr(home, "pending", failed)
    result = ask(scoped, "오늘 할 일")
    assert "실패" in result["text"] and result["inbox_refs"]
    assert "실패" not in ask(scoped, "내 인계 업무")["text"]
    monkeypatch.setattr(home, "assignments", denied)
    result = ask(scoped, "내 할 일")
    assert not result["inbox_refs"]
    assert all(s in result["text"] for s in ["제한", "실패", "판단할 수 없습니다"])
    assert all(s not in result["text"] for s in ["0건", "서버 원문", "내부 정보", "해당하는 문서가 없습니다"])
    monkeypatch.setattr(home, "pending", lambda *a: section(more=True))
    assert "일부만" in ask(scoped, "미처리 문서")["text"]


def test_expiry_discards_other_sections(scoped, monkeypatch):
    def expired(*args):
        raise ERPSessionExpired()
    monkeypatch.setattr(home, "pending", expired)
    result = ask(scoped, "오늘 내 업무")
    assert "다시 로그인" in result["error"] and "WO-" not in str(result)


@pytest.mark.parametrize("q", [
    "이 LOT의 미처리 문서는?", "R-2411-07 미처리 문서", "이 문서의 다음 할 일", "내 인계 업무 처리 방법은?",
    "내 미처리 문서 삭제해", "오늘 내가 할 일 영어로 번역해", "전체 승인 대기", "오늘 내가 할 일 승인해줘",
])
def test_does_not_capture_other_questions(q):
    assert inbox_chat.intent(q) is None


def test_only_production_erp_modes(scoped, monkeypatch):
    def unexpected(*args):
        pytest.fail("업무 조회 범위가 아닌 질문입니다.")
    monkeypatch.setattr(home, "inbox", unexpected)
    monkeypatch.setattr(chat, "general_answer", lambda body: iter([{"text": "일반"}]))
    for mode in ("guide", "general"):
        assert "inbox_refs" not in ask(scoped, "내 미처리 문서", mode=mode)
    monkeypatch.setattr(settings, "PRODUCTION", False)
    assert "inbox_refs" not in ask(scoped, "오늘 내가 할 일")
