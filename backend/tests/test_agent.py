"""성적서 → 값 추출(규칙) → 코드 판정. ERP·LLM 없이 돈다."""
import os
from pathlib import Path

os.environ["LLM_MODE"] = "off"

from app.agent.document import read_pdf  # noqa: E402
from app.agent.extract import extract  # noqa: E402
from app.agent.judge import judge  # noqa: E402

SAMPLES = Path(__file__).resolve().parent.parent / "samples"


def run(name):
    ex = extract(read_pdf(SAMPLES / name)["pages"])
    return ex, judge(ex["fields"], ex["evidence"])


def test_pass_report():
    ex, j = run("QC-2411-009_합격.pdf")
    assert ex["fields"]["lot_no"] == "R-2411-07" and ex["fields"]["doc_no"] == "QC-2411-009"
    assert j["verdict"] == "합격" and j["agrees_with_doc"] is True


def test_fail_report_with_evidence():
    ex, j = run("QC-2412-003_재검사_불합격.pdf")
    assert j["verdict"] == "불합격"
    [bad] = j["failed"]
    assert bad["name"] == "백래시" and bad["measured"] == 1.4 and bad["limit"] == 1.0
    assert ex["evidence"]["measurements"][0] == {"page": 1, "quote": "1 백래시 arcmin 1.0 이하 1.4 불합격"}


def test_made_up_value_is_not_used():
    """문서에 없는 값(지어낸 값)은 근거 없음 → 판정에 쓰지 않음."""
    fields = {"measurements": [{"name": "백래시", "unit": "arcmin", "spec": "1.0 이하", "measured": "2.5", "doc_verdict": ""}],
              "doc_overall": ""}
    j = judge(fields, {"measurements": [None]})
    assert j["verdict"] == "판정 불가" and j["failed"] == []


def test_evidence_stays_with_check_after_skipped_row():
    fields = {"measurements": [
        {"name": "외관", "measured": "", "spec": "정상"},
        {"name": "백래시", "measured": "1.4", "spec": "1.0 이하"},
    ]}
    quote = {"page": 2, "quote": "백래시 1.4"}
    result = judge(fields, {"measurements": [None, quote]})
    assert len(result["checks"]) == 1
    assert result["failed"][0]["evidence"] == quote


def test_uncertain_quality_inputs_stop_before_erp(monkeypatch):
    from app.agent import graph, rules
    from app.agent.extract import _ground
    from app.agent.judge import judge_extraction

    def unavailable():
        raise AssertionError("근거가 모호한 문서로 ERP 조회를 시도했습니다.")

    monkeypatch.setattr(graph, "get_erp", unavailable)
    header = "문서 번호 QC-2412-072 · 품목 코드 RD-80 · LOT 번호 R-2412-52\n"
    for line, changes, expected in [
        ("백래시 1,000 (기준 2.0 이하)", {}, "소수점"),
        ("백래시 1.4 arcmin (기준 1.0 arcmin 이하)", {"unit":"mm"}, "단위"),
        ("백래시 1.4 arcmin (기준 1.0 arcmin 이하)", {"spec":"1.1 이하"}, "기준"),
        ("항목 하한 상한 측정값\n백래시 - 1.0 0.8", {"spec":"- 1.0"}, "AI와 규칙"),
        ("백래시 1.15 (기준 1.0 이하)", {"name":"백래시 (재측정)", "spec":""}, "AI와 규칙"),
    ]:
        pages = [header + line]
        raw = rules.extract(pages)
        model = {**raw, "measurements":[{**raw["measurements"][0], **changes}]}
        ex = {"fields":model, "evidence":_ground(model, pages),
              "cross_check":{"rules":raw, "rules_evidence":_ground(raw, pages)}}
        check = graph.look_up_erp({"extraction":ex, "judgment":judge_extraction(ex)})
        assert check["outcome"] == "사람 확인 필요" and expected in str(check["steps"])
