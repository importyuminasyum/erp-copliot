import json

import pytest
from fastapi.testclient import TestClient

from app import main
from app.agent import chat, guidance


@pytest.fixture
def ask(monkeypatch):
    def unavailable(*_):
        pytest.fail("안내서는 ERP 조회와 추론 서버 없이 동작해야 합니다.")
    monkeypatch.setattr(chat, "classify", unavailable)
    monkeypatch.setattr(main, "get_erp", unavailable)
    c = TestClient(main.app)

    def run(question, **kwargs):
        res = c.post("/agent/chat", json={"question":question, **kwargs})
        events = [json.loads(line) for line in res.iter_lines()]
        assert events[-1] == {"done":True}
        return events[-2]
    return run


@pytest.mark.parametrize("question,page,expected", [
    ("스캔 문서 인식 방법은?", "scan", "스캔"),
    ("발주 잔량을 확인하는 방법은?", "chat", "잔량"),
    ("시리얼로 LOT 역추적하는 법","home","역추적"),
    ("LOT와 시리얼의 차이","impact","구분"),
    ("BOM 사용법","bom","부품"),
    ("발주서와 입고 전표의 차이는?", "home", "입고 전표"),
    ("발주서 단가는 어떻게 대조해?", "compare","거래명세서"),
    ("공급사 품질 이력은 어디서 확인해?", "quality","입고 검사"),
    ("성적서 올리는 법","agent","성적서"),
    ("출하 전표가 뭐야?", "home", "출하 전표"),
    ("문서의 점선 의미는?", "flow", "누락"),
    ("3D에서 영향 경로 고정하는 방법","flow","원본"),
    ("변경 요청 승인 절차를 설명해줘", "requests", "승인"),
    ("부분 반영된 변경 요청 재처리 방법은?", "requests", "재처리"),
    ("성적서 PDF 삭제 방법은?", "home", "삭제"),
])
def test_handbook_answer_is_directly_grounded(ask, question, page, expected):
    response = ask(question)
    assert response["page"] == page
    assert expected in response["guide"]["title"]
    assert guidance.sections()[response["guide"]["title"]] == response["text"]
    for ref in response["guide"]["references"]:
        assert ref["url"].startswith("https://docs.frappe.io/erpnext/")


def test_no_unrelated_instructions_or_writes(ask):
    assert "찾지 못했습니다" in ask("출장 정산", mode="guide")["text"]
    assert ask("승인해줘", mode="guide")["source"] == "읽기 전용"
    assert "연결" in ask("문서 연결", mode="guide")["guide"]["title"]


def test_serial_uses_verified_lot_instead_of_active_selection(ask, monkeypatch):
    def lookup(kind, name):
        assert (kind,name) == ("제품","RA6-26-0278")
        return {"paths":[{"serial":name, "lot":"R-2411-07", "node":"unit:"+name, "layers":[["JM1"]]}],
                "unavailable":[], "limited":False}
    monkeypatch.setattr(main, "trace_origins", lookup)
    reply = ask("RA6-26-0278에 들어간 LOT는?", lot="R-2412-03")
    assert reply["lot"] == "R-2411-07" and reply["page"] == "flow" and reply["node"] == "unit:RA6-26-0278"


def test_multiple_lots_require_a_choice_and_never_reuse_the_active_lot(ask, monkeypatch):
    def lookup(kind, name):
        return {"paths":[{"serial":name, "lot":lot, "node":"unit:"+name, "layers":[["JM1"]]}
                         for lot in ["R-2411-07", "R-2411-08"]], "unavailable":[], "limited":False}
    monkeypatch.setattr(main, "trace_origins", lookup)
    reply = ask("RA6-26-0278에 들어간 LOT는?", lot="R-2412-03")
    assert reply["lot"] is None and reply["node"] is None
    assert [p["lot"] for p in reply["trace"]["paths"]] == ["R-2411-07", "R-2411-08"]
    assert "선택하세요" in reply["trace"]["summary"]
