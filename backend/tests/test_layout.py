"""표 머리글과 최종값의 근거 보존 및 모호한 경우의 보류 검사."""
import json
from pathlib import Path

import pytest

from app.agent import extract, rules
from app.agent.document import read_pdf
from app.agent.judge import judge_extraction, norm

ROOT = Path(__file__).resolve().parents[2] / "eval"


def run(monkeypatch, text, model):
    monkeypatch.setattr(extract.llm, "available", lambda: True)
    monkeypatch.setattr(extract, "_cached_llm", lambda _: ({"measurements":model}, False))
    result = extract.extract([text])
    return result, judge_extraction(result)


def test_fixed_format_rules():
    for case in json.loads((ROOT/"formats/answers.json").read_text(encoding="utf-8")):
        pages = read_pdf(ROOT/"formats/reports"/case["file"])["pages"]
        raw = rules.extract(pages)
        j = judge_extraction({"fields":raw, "evidence":extract._ground(raw,pages)})
        assert j["verdict"] == case["expected_verdict"], case["case"]
        assert [norm(r["name"]) for r in j["failed"]] == list(map(norm,case["failed_items"]))
        assert next((r["measured"] for r in j["checks"] if norm(r["name"])=="백래시"),None) == case["backlash"]


def test_header_reconciles_model_numbers_but_keeps_quote(monkeypatch):
    text = "항목 하한 상한 측정값\n백래시 - 1.0 0.8"
    row = {"name":"백래시","unit":"","spec":"- 1.0","measured":"0.8"}
    ex,j = run(monkeypatch, text, [row])
    assert j["verdict"]=="합격" and j["cross_check"]["aligned"]
    assert j["checks"][0]["evidence"]["quote"]==text
    assert ex["fields"]["measurements"][0]["model_rows"]==[row]
    for change in [{"spec":"1.0 이상"},{"spec":"- 0.9"},{"measured":"0.75"},{"spec":""}]:
        _,j = run(monkeypatch, text, [dict(row,**change)])
        assert not j["cross_check"]["agree"] and j["verdict"]!="합격"


@pytest.mark.parametrize("line", ["0.8 1.2", "0.9 0.7 0.8", "- - 0.5", "- 1.0 미측정"])
def test_ambiguous_bounds_are_held(line):
    raw = rules.extract(["항목 하한 상한 측정값\n백래시 " + line])
    assert raw["measurements"][0]["review"]


def test_final_retest_does_not_replace_a_different_model_value(monkeypatch):
    text = "초회 백래시 1.4 (기준 1.0 이하)\n최종 재측정 백래시 0.92"
    old = {"name":"백래시 (초회 측정)", "measured":"1.4","spec":"1.0 이하"}
    new = {"name":"백래시 (조정 후 최종 재측정)", "measured":"0.92","spec":""}
    _,j = run(monkeypatch,text,[old,new])
    assert j["cross_check"]["agree"] and j["checks"][0]["measured"]==0.92
    _,j = run(monkeypatch,text,[old,dict(new, measured="0.90")])
    assert not j["cross_check"]["agree"]
    assert rules.extract([text.replace("최종 ", "")])["measurements"][0]["review"]


@pytest.mark.parametrize("spec,ok", [("- 이하 1.0",True), ("- 이상 1.0",False),
                                    ("- 미만 1.0",False), ("- 이하 1.2",False)])
def test_prefix_must_match_source(monkeypatch, spec, ok):
    row = {"name":"백래시", "unit":"arcmin", "spec":spec, "measured":"0.8"}
    _,j = run(monkeypatch,"단위 arcmin\n항목 하한 상한 실측\n백래시 - 1.0 0.8",[row])
    assert j["cross_check"]["agree"] is ok
    assert (j["verdict"] == "합격") is ok


def test_retest_prefix_keeps_final_failure(monkeypatch):
    text = "최초 백래시 0.97 arcmin (기준 0.95 arcmin 이하)\n세척 후 최종 재측정 백래시 0.96"
    old = {"name":"최초 백래시", "measured":"0.97","spec":"0.95 arcmin 이하"}
    new = {"name":"세척 후 최종 재측정 백래시","measured":"0.96","spec":""}
    _,j = run(monkeypatch,text,[old,new])
    assert j["cross_check"]["agree"] and j["failed"][0]["measured"]==0.96


def test_first_actual_is_labeled_and_empty_boundary_is_not_a_sign():
    from app.agent.layout import label_columns
    assert label_columns("항목 실측 상한 하한\n백래시 0.73 0.85 -").splitlines()[-1] == "백래시 | 상한: 0.85 이하 | 실측: 0.73"
    assert label_columns("항목 실측 하한 상한\n백래시 - -0.8 -").splitlines()[-1] == "백래시 | 하한: -0.8 이상 | 실측: -"


def test_lower_limit_retest_needs_final_marker():
    text = "초회 백래시 0.3 (기준 0.5 이상)\n재측정 백래시 0.6"
    assert rules.extract([text])["measurements"][0]["review"]


def test_mismatching_limits_cannot_agree_on_pass(monkeypatch):
    text = "백래시 0.6 (기준 1.0 이하)"
    row = {"name":"백래시", "spec":"1.2 이하", "measured":"0.6"}
    _,j = run(monkeypatch,text,[row])
    assert j["verdict"] != "합격"


@pytest.mark.parametrize("header,values,expected", [
    ("상한 실측 하한", "0.68 0.68 -", "상한: 0.68 이하 | 실측: 0.68"),
    ("하한 실측 상한", "0.50 0.51 0.60", "하한: 0.50 이상 | 상한: 0.60 이하 | 실측: 0.51"),
    ("하한 측정값 상한", "- 미측정 0.60", "상한: 0.60 이하 | 측정값: 미측정"),
])
def test_middle_measurement_column(header, values, expected):
    from app.agent.layout import label_columns
    assert label_columns("항목 "+header+"\n백래시 "+values).splitlines()[-1] == "백래시 | "+expected
