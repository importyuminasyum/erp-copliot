"""입고 검사 집계와 출하 조회 범위를 가짜 ERP 응답으로 검증한다."""
import json

import pytest
from fastapi.testclient import TestClient

from app import main
from app.agent import chat
from app.agent.recommend import recommend
from app.erp import ERPClient
from app.quality import inspections


@pytest.fixture
def ask(monkeypatch):
    monkeypatch.setattr(chat, "classify", lambda _: None)
    monkeypatch.setattr(main, "get_erp", lambda: pytest.fail("실제 ERP 조회 금지"))
    client = TestClient(main.app)

    def query(question, **kwargs):
        response = client.post("/agent/chat", json={"question": question, **kwargs})
        events = [json.loads(line) for line in response.iter_lines()]
        assert events.pop() == {"done": True}
        return events[-1]
    return query


@pytest.fixture
def history(monkeypatch):
    rows = [
        dict(inspection="QI-1", date="2026-11-20", supplier="가상B", result="불합격", lot="R-2611-01"),
        dict(inspection="QI-2", date="2026-12-20", supplier="가상A", result="합격", lot="R-2612-02"),
    ]
    monkeypatch.setattr(main, "quality_inspections", lambda: rows)
    return rows


def test_quality_scoped_rate(ask, history):
    question = "가상A의 12월 입고 검사 불합격률은?"
    answer = ask(question)["text"]
    assert "가상A" in answer and "2026년 12월" in answer and "입고일" in answer
    assert "0/1" in answer and "0.0%" in answer and "가상B" not in answer
    # 공급사와 기간을 모두 적용해야 한다.
    history.extend([dict(history[0], supplier="가상A"), dict(history[0], date="2026-12-01")])
    assert "0/1" in ask(question)["text"]
    history.append(dict(history[1], date="2025-12-01", result="불합격"))
    assert "%" not in ask(question)["text"]
    assert "1/1" in ask("가상A 2025년 12월 입고 검사 불합격률")["text"]


@pytest.mark.parametrize("question", [
    "가상C의 12월 입고 검사 불합격률은?", "가상A 제외 입고 검사 불합격률", "지난달 입고 검사 불합격률",
    "가상A의 12월 이후 입고 검사 불합격률", "13월 입고 검사 불합격률", "11월과 12월 입고 검사 불합격률",
    "RD-80 입고 검사 불합격률", "이 LOT의 입고 검사 이력을 보여줘", "이 공급사의 입고 검사 불합격률",
])
def test_quality_unknown_conditions_do_not_fall_back_to_global(ask, history, question):
    event = ask(question)
    assert event["source"] in {"입력 확인", "조회 범위"}
    assert "%" not in event["text"] and "건 중" not in event["text"]


def test_quality_existing_scopes(ask, history):
    assert "1/2" in ask("입고 검사 불합격률")["text"]
    assert "1/1" in ask("R-2611-01의 입고 검사 불합격률")["text"]
    assert "1건" in ask("이 LOT의 입고 검사 이력을 보여줘", lot="R-2612-02")["text"]
    by_supplier = ask("공급사별 입고 검사 불량률 알려줘")["text"]
    assert "가상A" in by_supplier and "가상B" in by_supplier
    assert "0/1" in by_supplier and "1/1" in by_supplier


@pytest.fixture
def paged(monkeypatch):
    records = [dict(name=f"QI-{i:04}", report_date="2026-11-01", item_code="X", status="Accepted")
               for i in range(1001)]
    records[-1].update(status="Rejected", reference_name="PR-1000")
    erp = ERPClient("http://localhost", "", "")
    pages = []

    def request(method, path, *, params):
        assert method == "GET"
        if path.endswith("/Quality Inspection"):
            pages.append(params)
            start = params.get("limit_start", 0)
            return {"data": records[start:start + params["limit_page_length"]]}
        if path.endswith("/Purchase Receipt") and params.get("limit_start", 0) == 0:
            return {"data": [dict(name="PR-1000", supplier="가상B", posting_date="2026-12-13", docstatus=1)]}
        return {"data": []}
    monkeypatch.setattr(erp, "_request", request)
    monkeypatch.setattr(main, "get_erp", lambda: erp)
    yield erp, pages, records
    erp.http.close()


def test_quality_second_page_failure(ask, paged):
    erp, pages, _ = paged
    assert "1/1001" in ask("전체 입고 검사 불합격률")["text"]
    assert [p["limit_start"] for p in pages[:2]] == [0, 1000]
    assert all(p["order_by"] == "name asc" for p in pages)
    assert inspections(erp)[-1]["supplier"] == "가상B"
    assert "1/1" in ask("가상B의 2026년 12월 입고 검사 불합격률")["text"]


def test_quality_short_server_pages(ask, paged, monkeypatch):
    erp, pages, _ = paged
    request = erp._request

    def capped(method, path, *, params):
        return request(method, path, params={**params, "limit_page_length": 300})

    monkeypatch.setattr(erp, "_request", capped)
    assert "1/1001" in ask("입고 검사 불합격률")["text"]
    assert [p["limit_start"] for p in pages] == [0, 300, 600, 900, 1001]


def test_quality_missing_data_in_scope(ask, history):
    history.append(dict(history[1], supplier=None))
    assert "보류" in ask("가상A의 12월 입고 검사 불합격률")["text"]
    history[-1].update(supplier="가상A", result="판정 대기")
    assert "보류" in ask("가상A의 12월 입고 검사 불합격률")["text"]


def test_quality_repeated_page_is_not_counted(ask, paged):
    _, pages, records = paged
    records[-1] = records[0]
    answer = ask("전체 입고 검사 불합격률")["text"]
    assert len(pages) == 2 and "보류" in answer and "%" not in answer


@pytest.fixture
def restricted(monkeypatch):
    unit = {"id": "u", "serial": "RA6-26-0278", "customer": None, "delivery": None, "shipping_status": "restricted"}
    graph = {"lot": "R-2411-07", "outputs": [unit], "stages": [], "docs": [],
             "unavailable": [{"kind": "delivery", "label": "출하 전표"}],
             "trace": {"nodes": [dict(id="u", kind="unit", label=unit["serial"], shipping_status="restricted")],
                       "edges": [], "summary": dict(intermediate=0, finished=1, shipped=0, shipping_restricted=1)}}
    monkeypatch.setattr(main, "get_batch_flow", lambda _: graph)
    monkeypatch.setattr(main, "get_batch_impact", lambda _: graph["trace"])
    return graph


@pytest.mark.parametrize("question", [
    "출하 기록이 없는 완제품은?", "RA6-26-0278의 출하 고객", "이 LOT의 공급사와 출하 고객을 알려줘", "출하 경로",
])
def test_restricted_shipping_is_unknown(ask, restricted, question):
    event = ask(question, lot=restricted["lot"])
    assert "조회 제한" in event["text"] and "확인 불가" in event["text"]
    assert "출하 기록이 없는 제품 1개" not in event["text"] and "출하 기록 없음" not in event["text"]
    assert "출하 0개" not in event["text"]


def test_only_known_unshipped_are_counted(ask, restricted):
    restricted["outputs"].append(dict(id="v", serial="RA6-26-0279", shipping_status="none"))
    event = ask("미출하 제품", lot=restricted["lot"])
    assert event["node"] == "v" and "출하 기록이 없는 제품 1개" in event["text"] and "조회 제한" in event["text"]


def test_focus_and_recommendations_distinguish_restricted(ask, restricted):
    text = ask("출하 고객", mode="erp", lot=restricted["lot"], focus_id="u")["text"]
    assert "확인 불가" in text and "기록 미확인" not in text
    impact = {"robots": [dict(serial="RA6-26-0278", shipped_to=None, shipping_status="restricted")]}
    why = recommend(restricted["lot"], "X", 0, "", impact)[0]["why"]
    assert "조회 제한" in why and "기록 없음" not in why


def test_known_gap_and_restricted_document_in_one_department(ask, monkeypatch):
    gap = dict(kind="purchase_order", dept="구매", label="발주서", documents=["PR-1"])
    graph = dict(lot="R-2411-07", docs=[], links=[], depts=["구매"], missing=[gap], actions=[],
                 unavailable=[dict(kind="purchase_order", label="발주서")])
    monkeypatch.setattr(main, "get_batch_flow", lambda _: graph)
    brief = ask("설명", lot=graph["lot"], mode="erp", department={"team": "구매"})["brief"]
    assert brief["missing"] == [gap] and brief["limited"] == ["발주서"]


def test_ecn_chat_compares_proof_not_current_revision_or_order(ask, monkeypatch):
    row = {"item": "JM-3", "latest": {"number": "ECN-9", "sent_at": "2026-12-12"},
           "files": [], "orders": [{"number": "WO1", "ecn": "ECN-2"}]}
    monkeypatch.setattr(main, "get_batch_flow", lambda _: {"docs": [], "engineering": [row]})

    def question():
        return ask("JM-3 품번은 최신 ECN으로 생산했어?", lot="R-2412-03")["text"]

    assert "적용 ECN 미확인" in question()
    row["proofs"] = [{"order": "WO1", "status": "미적용", "started_at": "2026-11-11", "expected": "ECN-2",
                      "applied": "ECN-1", "approved_at": "2026-11-01", "sent_at": "2026-11-02",
                      "products": [{"serial": "A", "customer": "고객A", "delivery": "DN-1", "shipping_status": "shipped"},
                                   {"serial": "B", "customer": None, "delivery": None, "shipping_status": "restricted"}]}]
    reply = question()
    assert "최신 배포 ECN ECN-9" in reply and "미적용" in reply
    assert "당시 기준 ECN-2 · 실제 적용 ECN-1" in reply
    assert "A → 고객A · DN-1" in reply and "B → 출하 조회 제한" in reply
