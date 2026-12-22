"""질문에 명시한 범위와 표현 요청을 읽기 전용 채팅 API에서 확인한다."""
import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import main
from app.agent import chat
from app.db import ChangeRequest


@pytest.fixture
def ask(monkeypatch):
    monkeypatch.setattr(main, "get_erp", lambda: pytest.fail("실제 ERP 접근 금지"))
    monkeypatch.setattr(chat, "classify", lambda _: None)
    def tokens(_):
        yield "일반 대화 결과"

    monkeypatch.setattr(chat, "local_tokens", tokens)
    client = TestClient(main.app)

    def query(text, **context):
        response = client.post("/agent/chat", json={"question": text, **context})
        assert response.status_code == 200
        events = [json.loads(line) for line in response.iter_lines()]
        assert events.pop() == {"done": True}
        return events[-1]
    return query


@pytest.fixture
def requests_db(monkeypatch, tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'requests.db'}")
    ChangeRequest.__table__.create(engine)
    sessions = sessionmaker(engine)
    monkeypatch.setattr(chat, "SessionLocal", sessions)
    with sessions.begin() as db:
        for lot, status, title in [
            ("R-2411-07", "대기", "첫 번째 자재"),
            ("R-2412-03", "대기", "두 번째 자재"),
            ("R-2411-07", "승인·반영", "처리 완료"),
        ]:
            db.add(ChangeRequest(run_id=title, kind="lot_block", target="Batch/" + lot,
                                 title=title, summary="", evidence={}, actions=[], status=status))
    yield
    engine.dispose()


@pytest.mark.parametrize("question, lot", [
    ("이 LOT 승인 대기 요청이 몇 건이야?", None),
    ("선택한 자재의 미결재 목록", None),
    ("12월 승인 대기 건수", "R-2411-07"),
    ("품질팀 승인 대기 목록", None),
    ("R-2411-07 제외 승인 대기", "R-2412-03"),
    ("승인 대기 요청 #2", "R-2411-07"),
    ("이 LOT와 R-2412-03의 승인 대기", "R-2411-07"),
])
def test_pending_never_widens_missing_or_unsupported_scope(ask, requests_db, question, lot):
    reply = ask(question, lot=lot)
    assert reply["source"] == "입력 확인"
    assert "첫 번째 자재" not in reply["text"] and "두 번째 자재" not in reply["text"]
    assert "건입니다" not in reply["text"]
    assert not reply.get("lot")


def test_pending_can_use_selected_or_explicit_lot_and_visible_all(ask, requests_db):
    selected = ask("선택한 LOT의 승인 대기 요청을 보여 줘", lot="R-2411-07")
    assert selected["lot"] == "R-2411-07" and "1건" in selected["text"]
    assert "첫 번째 자재" in selected["text"] and "두 번째 자재" not in selected["text"]
    explicit = ask("r-2412-03의 결재 대기 몇 건?", lot="R-2411-07")
    assert explicit["lot"] == "R-2412-03" and "두 번째 자재" in explicit["text"]
    assert "첫 번째 자재" not in explicit["text"]
    all_rows = ask("승인 대기 중인 요청을 보여 줘", lot="R-2411-07")
    assert "2건" in all_rows["text"] and "처리 완료" not in all_rows["text"]
    assert not all_rows.get("lot")


def test_pending_counts_only_visible_requests(ask, requests_db, monkeypatch):
    monkeypatch.setattr(chat.access, "visible", lambda q: q.filter_by(target="Batch/R-2412-03"))
    overall = ask("전체 승인 대기 건수")
    assert "1건" in overall["text"] and "첫 번째 자재" not in overall["text"]
    filtered = ask("해당 자재에 대한 미결재 요청이 있나요?", lot="R-2411-07")
    assert "0건" in filtered["text"] and "첫 번째 자재" not in filtered["text"]


def test_short_stock_query_stays_on_erp_and_keeps_the_explicit_target(ask, monkeypatch):
    calls = []
    monkeypatch.setattr(main, "get_batch", lambda lot: calls.append(lot) or
                        {"item_code": "AX", "qty": 18, "disabled": False})
    reply = ask("R-2412-03 재고 짧게 알려줘", lot="R-2411-07")
    assert calls == ["R-2412-03"]
    assert reply["source"] == "ERPNext · LOT" and "18개" in reply["text"]
    assert "일반 대화" not in reply["text"]


def test_short_request_for_pending_and_quality_keeps_constraints(ask, requests_db, monkeypatch):
    monkeypatch.setattr(main, "quality_inspections", lambda: [
        dict(inspection="Q1", lot="R-2411-07", result="합격"),
        dict(inspection="Q2", lot="R-2412-03", result="불합격"),
    ])
    answer = ask("이 LOT 승인 대기 건수 짧게 알려줘", lot="R-2411-07")
    assert "1건" in answer["text"] and "두 번째 자재" not in answer["text"]
    answer = ask("이 LOT 입고 검사 불합격률 짧게 알려줘", lot="R-2411-07")
    assert "0/1" in answer["text"]
    assert "%" not in ask("지난달 입고 검사 불합격률 짧게 알려줘")["text"]


def test_short_conversation_and_explicit_general_still_work(ask):
    assert ask("조금 더 짧게 말해 줄래?")["text"] == "일반 대화 결과"
    assert ask("ERP 시연 인사말 짧게 작성해줘")["text"] == "일반 대화 결과"
    assert ask("재고를 짧게 설명해 줘", mode="general")["text"] == "일반 대화 결과"
