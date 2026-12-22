"""PDF의 한글 판정 열이 벌어지거나 판정이 중복된 경우에 대한 회귀 검사."""
import pytest

from app.agent import extract, graph
from app.agent.judge import judge_extraction

HEADER = "가상 검사 성적서\n문서번호 QC-2612-121\nLOT R-2612-21\n품번 RD-80"
OK = "백래시 0.8 arcmin (기준 1.0 이하) 합격"
BAD = "백래시 1.4 arcmin (기준 1.0 이하) 불합격"


@pytest.fixture(params=[False, True], ids=["rules", "model-omits-warning"])
def inspect(request, monkeypatch):
    monkeypatch.setattr(extract.llm, "available", lambda: request.param)
    monkeypatch.setattr(graph, "get_erp", lambda: pytest.fail("판정 검토 전 ERP 조회"))

    def run(*pages):
        # 모의 모델은 수치만 읽고 외관·종합 판정 등의 문구를 모두 빠뜨린다.
        row = {"name": "백래시", "unit": "arcmin", "spec": "1.0 이하",
               "measured": "1.4" if "1.4" in pages[0] else "0.8", "doc_verdict": ""}
        monkeypatch.setattr(extract, "_cached_llm", lambda _: ({"measurements": [row]}, False))
        ex = extract.extract([HEADER, *pages])
        assert bool(ex["cross_check"]) == request.param
        return {"extraction": ex, "judgment": judge_extraction(ex)}

    return run


@pytest.mark.parametrize("note", [
    "외관 검사 불 합 격", "외관 검사 부 적 합", "외관 검사 불량", "외관 검사 보류",
    "외관 검사 미판정", "외관 검사 미실시", "외관 검사 합격 아님", "부적합 건수 1건",
    "최종 판정: 보 류", "종합 판정: 조건부 합격", "최 종 판 정：불 합 격",
])
def test_pending_or_adverse_marks_require_review_before_erp(inspect, note):
    state = inspect(OK + "\n" + note)
    j = state["judgment"]
    assert j["verdict"] == "확인 필요" and not j["failed"]
    assert "2쪽" in j["review_reasons"][0] and note in j["review_reasons"][0]
    assert graph.look_up_erp(state)["outcome"] == "사람 확인 필요"


@pytest.mark.parametrize("previous,last", [
    ("종합 판정: 합격", "최종 판정: 불합격"),
    ("종합 판정: 불합격", "최종 판정:\n합격"),
    ("종합 판정: 적합", "결론: 판정 보류"),
])
def test_disagreeing_summaries_preserve_both_sources(inspect, previous, last):
    state = inspect(OK + "\n" + previous, last)
    j = state["judgment"]
    assert j["verdict"] == "확인 필요" and j["agrees_with_doc"] is None
    detail = graph.judge_doc(state)["steps"][-1]["detail"]
    assert "2쪽 · " + previous in detail and "3쪽 · " + last in detail
    assert graph.look_up_erp(state)["outcome"] == "사람 확인 필요"


@pytest.mark.parametrize("note", [
    "불합격 건수: 0건", "외관 검사 부적합 사유 없음", "외관 검사 불 합 격 이 아님",
    "외관 보류 항목 없음", "종합 판정: 합격\n최종 판정: 적 합",
])
def test_zero_or_negated_marks_and_agreeing_summaries(inspect, note):
    state = inspect(OK + "\n" + note)
    assert state["judgment"]["verdict"] == "합격"
    assert graph._review_reason(state) is None


def test_conflicting_summary_does_not_erase_numeric_failure(inspect):
    state = inspect(BAD + "\n종합 판정: 불합격", "최종 판정: 합격")
    j = state["judgment"]
    assert j["verdict"] == "불합격" and j["failed"][0]["measured"] == 1.4
    assert graph.look_up_erp(state)["outcome"] == "사람 확인 필요"


def test_hold_instruction_is_distinct_from_a_pending_inspection(inspect):
    # H08처럼 수치 불합격 뒤에 붙는 사용 중지 안내는 기존 변경 제안을 막지 않는다.
    instruction = "해당 로트는 사용을 보류해 주시기 바랍니다."
    assert graph._review_reason(inspect(BAD + "\n" + instruction)) is None
    for text in (OK + "\n" + instruction, BAD + "\n외관 검사 보류. " + instruction):
        state = inspect(text)
        assert state["judgment"]["verdict"] != "합격"
        assert graph.look_up_erp(state)["outcome"] == "사람 확인 필요"
