"""읽기 전용 채팅 및 모델 연결 경계의 회귀 테스트."""
import json

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app import main
from app.agent import chat


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(chat, "classify", lambda _: None)
    monkeypatch.setattr(main, "get_erp", lambda: pytest.fail("예상하지 않은 ERP 접근"))
    return TestClient(main.app)


def ask(client, question, **kwargs):
    r = client.post("/agent/chat", json=dict(question=question, **kwargs))
    assert r.status_code == 200 and r.headers["content-type"].startswith("application/x-ndjson")
    assert r.headers["cache-control"] == "no-store"
    events = [json.loads(line) for line in r.iter_lines()]
    assert events.pop() == {"done": True}
    return events


def test_real_value_from_api(client, monkeypatch):
    monkeypatch.setattr(chat, "classify", lambda _: "stock")
    monkeypatch.setattr(main, "get_batch", lambda lot: {"qty": 17.5, "item_code": "P1", "disabled": True})
    route, reply = ask(client, "r-2301-54 남은 거 있어?", lot="R-2411-07")
    assert route["router"] == "ERP LoRA" and reply["lot"] == "R-2301-54"
    assert "17.5개" in reply["text"] and "사용 중지" in reply["text"]


@pytest.mark.parametrize("q", ["R-2411-07, R-2412-03 재고", "QC-2412-03 판정", "R-12 재고", "QC-2401-001 QC-2402-002"])
def test_ambiguous_identifiers(client, q):
    assert ask(client, q, lot="R-2411-07")[-1]["source"] == "입력 확인"


@pytest.mark.parametrize("q", ["승인해줘", "이 LOT를 중지해", "수량을 30으로 바꿔줘", "ERP에 반영해 줘"])
def test_no_writes(client, q):
    assert ask(client, q)[-1]["source"] == "읽기 전용"


def test_no_guessed_data(client, monkeypatch):
    monkeypatch.setattr(chat, "classify", lambda _: "impact")
    assert ask(client, "이번 달 매출은?", lot="R-2411-07")[-1]["source"] == "조회 범위"
    def missing(_):
        raise HTTPException(status_code=404, detail="internal only")
    monkeypatch.setattr(main, "get_batch", missing)
    err = ask(client, "재고", lot="R-0101-00")[-1]["error"]
    assert "LOT" in err and "internal" not in err


def test_referenced_document(client, monkeypatch):
    run_id = "abcdef123456"
    def snapshot(key):
        assert key == run_id
        return {"run_id": key, "extraction": {"fields": {"doc_no": "QC-2310-234", "lot_no": "R-2302-07"}},
                "judgment": {"verdict": "합격", "checks": [
                    {"grounded": True, "reason": "측정 결과", "evidence": {"page": 2, "quote": "원문"}},
                    {"grounded": False, "reason": "근거 없음"}]}}
    monkeypatch.setattr(main.graph, "snapshot", snapshot)
    reply = ask(client, "이 성적서 판정 근거", run_id=run_id)[-1]
    assert reply["document"] == run_id and reply["lot"] == "R-2302-07"
    assert "2쪽" in reply["text"] and "원문" in reply["text"] and "근거 없음" not in reply["text"]


def test_stream_and_history(client, monkeypatch):
    def tokens(body):
        assert body.history[0].content == "안녕"
        yield "다시 "
        yield "안녕하세요"
    monkeypatch.setattr(chat, "local_tokens", tokens)
    monkeypatch.setattr(chat, "classify", lambda _: pytest.fail("일반 대화 분류 금지"))
    events = ask(client, "안녕", mode="general", history=[{"role": "user", "content": "안녕"}])
    assert [e["text"] for e in events if "text" in e] == ["다시 ", "안녕하세요"]


def test_erp_mode_and_offline(client, monkeypatch):
    monkeypatch.setattr(chat.llm, "MODE", "off")
    assert ask(client, "안녕", mode="erp")[-1]["source"] == "Copilot 사용 안내"
    assert "Ollama" in ask(client, "안녕", mode="general")[-1]["error"]


@pytest.mark.parametrize("body", [{"question": "  "}, {"question": "a"*1501}, {"question": "hi", "run_id": "x"},
                                  {"question": "hi", "history": [{"role": "system", "content": "a"}]}])
def test_bad_input(client, body):
    assert client.post("/agent/chat", json=body).status_code == 422


def test_unrequested_script_retry(client, monkeypatch):
    def tokens(body, retry=False):
        if not retry:
            yield "이전 문장"
            yield "\u4e2d"
        else:
            yield "ERP 재고를 확인하세요."
    monkeypatch.setattr(chat, "local_tokens", tokens)
    events = ask(client, "자꾸 중국어나와", mode="general")
    assert events[-2:] == [{"reset": True}, {"text": "ERP 재고를 확인하세요."}]
    assert not any(chat.HAN.search(e.get("text", "")) for e in events)


def test_language_retry_limit_and_explicit_translation(client, monkeypatch):
    def tokens(body, retry=False):
        yield "\u4e2d"
    monkeypatch.setattr(chat, "local_tokens", tokens)
    events = ask(client, "인사말 작성", mode="general")
    assert events.count({"reset": True}) == 2 and "error" in events[-1]
    assert ask(client, "중국어로 번역해 줘", mode="general")[-1] == {"text": "\u4e2d"}


@pytest.mark.parametrize("question, wanted, unwanted, node", [
    ("이 LOT의 공급사와 출하 고객을 알려줘", "한빛정밀", "출하 기록 없음", "supplier:한빛정밀(가상)"),
    ("출하 기록이 없는 완제품은?", "RA6-26-0279", "RA6-26-0278", "unit:RA6-26-0279"),
    ("RA6-26-0278의 출하 고객", "세종오토부품", "JM3-2429-2", "unit:RA6-26-0278"),
    ("jm3-2429-4는 어디에 들어갔어?", "RA6-26-0279", "세종오토부품", "unit:JM3-2429-4"),
    ("RA6-26-0999 출하", "찾지 못했습니다", "세종오토부품", None),
])
def test_trace_queries(client, monkeypatch, question, wanted, unwanted, node):
    from pathlib import Path
    path = Path(__file__).resolve().parents[2] / "frontend/src/mock/flow_R-2411-07.json"
    monkeypatch.setattr(main, "get_batch_flow", lambda _: json.loads(path.read_text()))
    monkeypatch.setattr(chat, "classify", lambda _: pytest.fail("명시적 조회에 모델 호출"))
    answer = ask(client, question, lot="R-2411-07")[-1]
    assert wanted in answer["text"] and unwanted not in answer["text"]
    assert answer.get("node") == node


def test_no_cross_serial_guess(client):
    assert ask(client, "RA6-26-0278과 RA6-26-0279 비교", lot="R-2411-07")[-1]["source"] == "입력 확인"
    assert ask(client, "RA6-26-0279 출고해줘")[-1]["source"] == "읽기 전용"


def test_inspector_explains_verified_links_only(client, monkeypatch):
    graph = {"lot":"X", "docs":[{"id":"a", "label":"발주서", "number":"A1"},
                               {"id":"b", "label":"입고", "number":"B2"}],
             "links":[{"source":"a", "target":"b", "strength":"weak", "via_label":"본문 글자"}],
             "trace":{"nodes":[{"id":"u","label":"P1","kind":"unit"},{"id":"c","kind":"customer","label":"C1"},
                               {"id":"z","kind":"customer","label":"다른 고객"}],
                      "edges":[{"source":"u","target":"c"}]}}
    monkeypatch.setattr(main, "get_batch_flow", lambda _: graph)
    def query(key):
        return ask(client, "선택한 항목의 연결 근거는?", lot="X", mode="erp", focus_id=key)[0]
    assert "약한 연결" in query("a")["text"] and "B2" in query("a")["text"]
    assert "C1" in query("u")["text"] and "다른 고객" not in query("u")["text"]
    assert "error" in query("absent")
