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
    monkeypatch.setattr(main, "get_batch_flow", lambda _: json.loads(path.read_text(encoding="utf-8")))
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


@pytest.mark.parametrize("output,expected", [
    ({"intent":"shipment", "customer":"모델이 만든 고객"}, "shipment"),
    ({"intent":"production"}, "production"),
    ({"intent":"change"}, "change"),
    ({"intent":"anything"}, "unknown"),
    ([], "unknown"),
])
def test_engineering_intent_only(client, monkeypatch, output, expected):
    monkeypatch.setattr(main.llm, "ROOT", "http://localhost:11434")
    monkeypatch.setattr(main.llm, "MODE", "auto")
    monkeypatch.setattr(main.llm, "kind", lambda: "ollama")
    monkeypatch.setattr(main.llm, "chat_json", lambda *a: output)
    response = client.post("/agent/engineering/intent", json={"question":"납품처는?"})
    assert response.json() == {"intent":expected}
    assert response.headers["cache-control"] == "no-store"


def test_engineering_intent_scope(client, monkeypatch):
    route = "/agent/engineering/intent"
    monkeypatch.setattr(main.llm, "kind", lambda: pytest.fail("모델 호출 금지"))
    for body in ({"question":"   "},{"question":"x"*301},{"question":"판정","lot":"LOT-X"}):
        assert client.post(route, json=body).status_code == 422
    for mode, root in [("off","http://localhost:11434"), ("auto","https://example.org")]:
        monkeypatch.setattr(main.llm, "ROOT", root)
        monkeypatch.setattr(main.llm, "MODE", mode)
        assert client.post(route, json={"question":"납품처는?"}).json() == {"intent":"unknown"}


@pytest.fixture
def focused_flow(client, monkeypatch):
    graph = {
        "lot": "R-2411-07", "lot_blocked": False, "stock_qty": 0,
        "docs": [
            {"id":"group", "label":"생산 실적", "number":"STE-01 외 1건", "numbers":["STE-01","STE-02"],
             "note":"묶음 참고값", "count":2},
            {"id":"delivery", "kind":"delivery", "label":"출하 전표", "number":"DN-01", "numbers":["DN-01"]},
            {"id":"report", "label":"재검사 성적서", "number":"QC-01", "numbers":["QC-01"],
             "kind":"recheck_report", "status":"불합격", "value":"백래시 1.4 / 기준 1 이하"},
        ],
        "links":[{"source":"report","target":"stage:material","strength":"weak","via_label":"본문 언급"}],
        "trace":{
            "nodes":[
                {"id":"root","kind":"lot","label":"R-2411-07"},
                {"id":"module","kind":"unit","label":"JM-03"},
                {"id":"a","kind":"unit","label":"RA-01","made_by":"STE-01",
                 "shipped":{"customer":"출하 고객 A","delivery_note":"DN-01","date":"2026-12-01"}},
                {"id":"b","kind":"unit","label":"RA-02","made_by":"STE-02","warehouse":"공장 창고"},
                {"id":"customer","kind":"customer","label":"출하 고객 A"},
            ],
            "edges":[{"source":s,"target":t} for s,t in [
                ("root","module"),("root","b"),("module","a"),("a","customer")]],
        },
        "unavailable":[{"label":"설계 변경"}],
    }
    def load(lot):
        assert lot == graph["lot"]
        return graph
    monkeypatch.setattr(main,"get_batch_flow",load)
    def query(focus,question,number=None):
        return ask(client,question,lot=graph["lot"],mode="erp",focus_id=focus,focus_number=number)[0]
    return query


def test_focus_follows_only_downstream_shipments(focused_flow):
    for key in ["a","module","customer","root"]:
        event = focused_flow(key,"어느 고객에게 출하됐어?")
        assert "출하 고객 A" in event["text"] and "조회 제한 · 설계 변경" in event["text"]
        assert event["references"] == [{"id":"delivery","number":"DN-01"}]
    assert focused_flow("root","출하 내역은?")["answer_nodes"] == ["a","customer","module","root"]
    assert focused_flow("module","출하 내역은?")["answer_nodes"] == ["a","customer","module"]
    assert focused_flow("a","출하 내역은?")["answer_nodes"] == ["a","customer"]
    assert focused_flow("b","출하 내역은?")["answer_nodes"] == ["b"]
    assert focused_flow("delivery","문서 요약")["answer_nodes"] == ["a","customer"]
    unknown = focused_flow("b","출하 내역은?")["text"]
    assert "출하 기록 미확인" in unknown and "고객 A" not in unknown and "DN-01" not in unknown
    assert "공장 창고" in focused_flow("b","기록 창고는?")["text"]
    assert "재고 · 0개" in focused_flow("root","사용 상태 및 재고")["text"]


def test_focus_grouped_slip_and_scope(focused_flow):
    event = focused_flow("a","생산 이력은?")
    assert event["references"] == [{"id":"group","number":"STE-01"}]
    text = focused_flow("group","선택 전표의 생산 내역","STE-02")["text"]
    assert "RA-02" in text and "RA-01" not in text and "묶음 참고값" not in text
    assert focused_flow("group","생산 내역","STE-02")["answer_nodes"] == ["b"]
    assert "answer_nodes" not in focused_flow("a","승인해줘")
    assert "answer_nodes" not in focused_flow("a","매출은?")
    assert "error" in focused_flow("group","생산 내역","DN-01")
    assert "error" in focused_flow("a","출하 고객","STE-01")
    assert "error" in focused_flow("missing","출하 고객")
    assert focused_flow("b","RA-01의 출하처는?")["source"] == "선택 범위 확인"
    assert focused_flow("b","출하해 줘")["source"] == "읽기 전용"
    assert focused_flow("a","매출 얼마야?")["source"] == "조회 범위"


def test_focus_does_not_infer_individual_defect(focused_flow):
    text = focused_flow("report","왜 불합격인가요?")["text"]
    assert "백래시 1.4" in text and "기준 1 이하" in text
    assert "약한 연결" in focused_flow("report","연결 근거는?")["text"]
    assert "출하 고객 A" not in focused_flow("report","어떤 고객에게 출하됐어?")["text"]
    event = focused_flow("a","이 제품의 검사 결과는?")
    assert event["answer_nodes"] == ["a","module","root"]
    assert "개별 제품의 불량 판정은 별도 확인" in event["text"]
    assert event["references"] == [{"id":"report","number":"QC-01"}]


def department_flow():
    def doc(kind, team, label):
        return dict(id=kind, number="TEST-" + kind, dept=team, label=label, kind=kind)

    def link(a, b, via, weak=False):
        return dict(source=a, target=b, strength="weak" if weak else "strong", via=via, via_label=via)

    return dict(lot="LOT-1", depts=["구매", "자재", "생산", "영업"],
                docs=[doc("purchase_order", "구매", "발주서"), doc("receipt", "자재", "입고"),
                      doc("production", "생산", "생산 실적"), doc("delivery", "영업", "출하")],
                links=[link("receipt", "production", "lot"), link("production", "delivery", "serial"),
                       link("production", "delivery", "text", True), link("hidden", "receipt", "link")],
                actions=[dict(owner="품질·구매", what="발주 내역 확인", priority=1)],
                missing=[dict(dept="구매", kind="material_request", label="구매 요청", why="참조 없음")],
                unavailable=[dict(kind="work_order", label="작업 지시")])


def test_department_grounding(client, monkeypatch):
    monkeypatch.setattr(main, "get_batch_flow", lambda lot: department_flow())
    monkeypatch.setattr(chat.llm, "MODE", "off")
    event, = ask(client, "설명", lot="LOT-1", mode="erp", department={"team": "구매"})
    assert event["brief"]["tasks"][0] == "품질·구매 · 발주 내역 확인"
    assert [g["kind"] for g in event["brief"]["missing"]] == ["material_request"]
    assert event["brief"]["limited"] == []
    assert [r["id"] for r in event["references"]] == ["purchase_order"]
    pair = dict(team="생산", to="영업", strength="strong")
    a, b = ask(client, "설명", lot="LOT-1", mode="erp", department=pair)
    assert "시리얼" in a["text"] and "추정" not in a["text"]
    assert a["brief"] == dict(missing=[], limited=["작업 지시"], tasks=[])
    assert {r["id"] for r in a["references"]} == {"production", "delivery"}
    assert b["router"] == "업무 규칙"
    weak, = ask(client, "설명", lot="LOT-1", mode="erp", department={**pair, "strength": "weak"})
    assert "추정 연결" in weak["text"] and "시리얼" not in weak["text"] and "원본" in weak["brief"]["tasks"][0]
    reverse, = ask(client, "설명", lot="LOT-1", mode="erp", department={**pair, "team": "영업", "to": "생산"})
    assert set(reverse) == {"error"}


def test_department_validation(client):
    for scope in [{"team": "생산", "to": "영업"}, {"team": "기타"}, {"team": "생산", "docs": []}]:
        assert client.post("/agent/chat", json=dict(question="설명", department=scope)).status_code == 422
    for args in [dict(mode="general"), dict(mode="erp", focus_id="bad")]:
        assert "error" in ask(client, "설명", department={"team": "구매"}, lot="LOT-1", **args)[0]


def test_department_local_ranking(client, monkeypatch):
    monkeypatch.setattr(main, "get_batch_flow", lambda lot: department_flow())
    monkeypatch.setattr(chat.llm, "MODE", "auto")
    monkeypatch.setattr(chat.llm, "ROOT", "http://localhost:11434")
    def pick(messages, *args, **kwargs):
        assert "TEST-" not in str(messages) and "LOT-1" not in str(messages)
        return '{"pick":1}'
    monkeypatch.setattr(chat.llm, "_ollama", pick)
    def rank():
        return ask(client, "설명", lot="LOT-1", mode="erp", department={"team": "생산"})[1]
    assert "시리얼" in rank()["check"] and rank()["router"] == "로컬 AI 추천"
    monkeypatch.setattr(chat.llm, "_ollama", lambda *a, **k: '{"pick":999}')
    assert rank()["router"] == "업무 규칙"
    monkeypatch.setattr(chat.llm, "ROOT", "https://example.org")
    monkeypatch.setattr(chat.llm, "_ollama", lambda *a, **k: pytest.fail("외부 호출"))
    assert rank()["router"] == "업무 규칙"
