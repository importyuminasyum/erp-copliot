"""수치와 원문 판정의 충돌은 ERP를 조회하기 전에 원문과 함께 보류한다."""
import pytest

from app.agent import extract, graph, rules
from app.agent.judge import judge_extraction

HEADER = "품질 검사 성적서\n문서번호 QC-2412-003\nLOT R-2411-07\n품번 RD-80"
OK = "백래시 0.8 arcmin (기준 1.0 이하)"
BAD = "백래시 1.4 arcmin (기준 1.0 이하)"


def inspect(monkeypatch, text, use_model):
    pages = [HEADER, text]
    monkeypatch.setattr(extract.llm, "available", lambda: use_model)
    if use_model:
        # 모델이 수치만 읽고 항목 판정을 빠뜨려도 원문 근거가 사라지면 안 된다.
        model = rules.extract(pages)
        for row in model["measurements"]:
            row["doc_verdict"] = None
        monkeypatch.setattr(extract, "_cached_llm", lambda _: (model, False))
    ex = extract.extract(pages)
    assert bool(ex["cross_check"]) == use_model
    return {"extraction": ex, "judgment": judge_extraction(ex)}


@pytest.mark.parametrize("use_model", [False, True])
@pytest.mark.parametrize("text,expected", [
    (OK + " 불합격", "백래시 항목"),
    (OK + " NG", "백래시 항목"),
    (OK + " 불합격 종합 판정 합격", "백래시 항목"),
    (OK + " 합격\n외관 검사 불합격", "외관 검사 불합격"),
    (OK + " 합격 / 외관 검사 불합격", "외관 검사 불합격"),
    (OK + " 합격 외관 검사 NG", "외관 검사 NG"),
    (OK + "\n외관 검사 NG", "외관 검사 NG"),
    (OK + " 합격 / 외관 검사 불합격 / 포장 합격", "외관 검사 불합격"),
    (OK + " 합격 / 도장 검사 FAIL / 포장 합격", "도장 검사 FAIL"),
    ("외관 검사 불합격 / " + OK + " 합격", "외관 검사 불합격"),
    ("초회 백래시 1.4 (기준 1.0 이하)\n최종 재측정 백래시 0.8 불합격", "백래시 항목"),
    (OK + "\n로스트 모션 미측정 부적합", "로스트 모션"),
    (OK + " 합격\n종합 판정 불합격", "종합 판정"),
    (OK.replace("1.0 이하", "1.0 mm 이하"), "단위"),
    ("백래시 미측정\n로스트 모션 0.6 (기준 1.0 이하)", "필수 검사"),
    (BAD + " 합격", "백래시 항목"),
    (BAD + " 불합격\n종합 판정 합격", "종합 판정"),
])
def test_review_before_erp(monkeypatch, text, expected, use_model):
    monkeypatch.setattr(graph, "get_erp", lambda: pytest.fail("검토 전에 ERP를 조회했습니다."))
    state = inspect(monkeypatch, text, use_model)
    assert state["judgment"]["verdict"] != "합격"
    detail = graph.judge_doc(state)["steps"][-1]["detail"]
    assert expected in detail and "2쪽" in detail
    held = graph.look_up_erp(state)
    assert held["outcome"] == "사람 확인 필요"
    assert graph.after_lookup(held) == graph.END


@pytest.mark.parametrize("use_model", [False, True])
@pytest.mark.parametrize("text,expected", [
    (OK + " 합격\n외관 검사 합격", "합격"),
    (OK + " 합격\n비고: 불합격 항목 없음", "합격"),
    (OK + " 합격 / 외관 검사 불합격이 아님", "합격"),
    (OK + " 합격 / 외관 검사 NG 없음", "합격"),
    (OK + " 합격 / 불합격 항목은 없습니다", "합격"),
    (BAD + " 불합격\n종합 판정 불합격", "불합격"),
    (BAD + " 불합격\n로스트 모션 0.5 (기준 1.0 이하). 판정: 불합격", "불합격"),
])
def test_matching_report_keeps_normal_path(monkeypatch, text, expected, use_model):
    state = inspect(monkeypatch, text, use_model)
    assert state["judgment"]["verdict"] == expected
    assert not graph._review_reason(state)


def test_model_only_unsupported_item_cannot_create_a_numeric_failure(monkeypatch):
    monkeypatch.setattr(extract.llm, "available", lambda: True)
    pages = [HEADER, OK + "\n외관 검사"]
    model = rules.extract(pages)
    model["measurements"].append({"name": "외관 검사", "spec": "", "measured": "", "doc_verdict": "FAIL"})
    monkeypatch.setattr(extract, "_cached_llm", lambda _: (model, False))
    result = judge_extraction(extract.extract(pages))
    assert result["verdict"] == "확인 필요" and result["failed"] == []
    assert "외관 검사" in str(result["review_reasons"])


def model_report(monkeypatch, summary, transcribed, value="0.76"):
    pages = [HEADER, f"Backlash max 1.0 {value} arcmin\n{summary}"]
    fields = {
        "doc_no": "QC-2412-003", "item_code": "RD-80", "lot_no": "R-2411-07",
        "doc_overall": transcribed,
        "measurements": [{"name": "Backlash", "unit": "arcmin", "spec": "max 1.0",
                          "measured": value, "doc_verdict": ""}],
    }
    monkeypatch.setattr(extract.llm, "available", lambda: True)
    monkeypatch.setattr(extract, "_cached_llm", lambda _: (fields, False))
    ex = extract.extract(pages)
    return {"extraction": ex, "judgment": judge_extraction(ex)}


@pytest.mark.parametrize("summary,transcribed,value,verdict", [
    ("Overall: PASS", "PASS", "0.76", "합격"),
    ("Conclusion: OK", "ok", "0.79", "합격"),
    ("최종 판정: 적합", "적합", "0.79", "합격"),
    ("Overall result: FAIL", "FAIL", "1.21", "불합격"),
    ("종합 판정: NG", "NG", "1.34", "불합격"),
])
def test_verified_equivalent_summary_preserves_raw_text(monkeypatch, summary, transcribed, value, verdict):
    state = model_report(monkeypatch, summary, transcribed, value)
    result = state["judgment"]
    assert result["verdict"] == verdict and result["cross_check"]["agree"]
    assert result["agrees_with_doc"] is True and not result["review_reasons"]
    assert result["doc_overall"] == transcribed
    assert state["extraction"]["evidence"]["doc_overall"] == {"page": 2, "quote": summary}
    assert graph._review_reason(state) is None


@pytest.mark.parametrize("summary,transcribed", [
    ("", "PASS"), ("Overall: OK", "PASS"), ("Overall: PASS", "FAIL"),
    ("Overall: PASS", "PASS / HOLD"), ("Overall: PASS (conditional)", "PASS"),
    ("Overall: PASS\nConclusion: FAIL", "PASS"), ("종합 판정: 조건부 합격", "합격"),
    ("Overall: FAIL", "FAIL"), ("Overall: PASS\n외관 검사 NG", "PASS"),
])
def test_unverified_or_conflicting_summary_still_requires_review(monkeypatch, summary, transcribed):
    state = model_report(monkeypatch, summary, transcribed)
    assert state["judgment"]["verdict"] == "확인 필요"
    assert graph._review_reason(state)


def test_verified_pass_cannot_override_numeric_failure(monkeypatch):
    state = model_report(monkeypatch, "Overall: PASS", "PASS", "1.26")
    assert state["judgment"]["verdict"] == "불합격" and state["judgment"]["agrees_with_doc"] is False
    assert graph._review_reason(state)
