"""사전 기반 규칙 추출기와 교차 확인 테스트 (양식별 짧은 예시 글)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.agent.extract import _ground  # noqa: E402
from app.agent.judge import cross_check, judge  # noqa: E402
from app.agent.rules import extract  # noqa: E402


def run(text: str):
    f = extract([text])
    return f, judge(f, _ground(f, [text]))


def bl(f):
    return next(m for m in f["measurements"] if m["name"].lower() in ("백래시", "backlash"))


def test_table():
    f, j = run("문서 번호 QC-2411-019\n품목 코드 RD-80\nLOT 번호 R-2411-07\n"
               "No 검사 항목 단위 기준 측정값 판정\n1 백래시 arcmin 1.0 이하 1.4 불합격\n2 로스트 모션 arcmin 1.0 이하 0.6 합격\n종합 판정: 불합격")
    assert (f["doc_no"], f["lot_no"], f["item_code"]) == ("QC-2411-019", "R-2411-07", "RD-80")
    assert bl(f)["measured"] == "1.4" and j["verdict"] == "불합격"


def test_unmeasured_is_not_filled_from_row_number():
    # '측정 불가'인데 줄 맨 앞 순번 1을 측정값으로 잡으면 안 됨 → 판정 불가
    f, j = run("품목 코드 RD-80\nLOT 번호 R-2412-03\n1 백래시 arcmin 1.0 이하 측정 불가 -\n2 로스트 모션 arcmin 1.0 이하 0.5 합격")
    assert bl(f)["measured"] == "" and j["verdict"] == "판정 불가"


def test_english_prose_limit():
    f, j = run("Report QC-2412-061. Part RD-80, lot R-2412-31.\nBacklash was measured at 1.3 arcmin against a limit of 1.0 arcmin.")
    assert f["lot_no"] == "R-2412-31" and f["doc_no"] == "QC-2412-061" and j["verdict"] == "불합격"


def test_samples_worst_value():
    f, j = run("품목 코드 RD-80 · LOT 번호 R-2412-13\n기준: 모든 표본의 백래시 1.0 arcmin 이하\n백래시 (arcmin) 0.8 0.9 1.2 0.7 0.9")
    assert bl(f)["measured"] == "1.2" and len(bl(f)["samples"]) == 5 and j["verdict"] == "불합격"


def test_column_table():
    f, j = run("품목 코드 RD-80 LOT R-2412-14\n구분 백래시 로스트 모션\n허용치 ≤ 1.0 arcmin ≤ 1.0 arcmin\n측정치 0.6 arcmin 0.4 arcmin")
    assert bl(f)["measured"] == "0.6" and j["verdict"] == "합격"


def test_mixed_units_converted_in_judge():
    f, j = run("품목 코드 RD-80 / LOT 번호 R-2412-34\n백래시 측정값 75 arcsec (기준 1.0 arcmin 이하)")
    c = j["checks"][0]
    assert bl(f)["measured"] == "75" and c["measured"] == 1.25 and c["grounded"] and j["verdict"] == "불합격"


def test_cross_check():
    f, j = run("품목 코드 RD-80\nLOT 번호 R-2411-07\n1 백래시 arcmin 1.0 이하 1.4 불합격")
    ai = {**f, "measurements": [{**f["measurements"][0], "measured": "0.4"}]}  # AI가 잘못 읽었다고 가정 (0.4)
    j_ai = judge(ai, {"measurements": [{"page": 1, "quote": "x"}]})
    out = cross_check(j_ai, ai, j, f)
    assert out["verdict"] == "불합격" and not out["cross_check"]["agree"]  # 한쪽이 불합격 → 불합격 + 경고
    out = cross_check(j, {**f, "lot_no": "R-2411-08"}, j, f)
    assert out["verdict"] == "확인 필요"  # LOT가 다르면 사람 확인
    assert cross_check(j, f, j, f)["cross_check"]["agree"]


def test_arcmin_is_not_read_as_min():
    # 'arcmin' 끝의 'min'을 '최소 기준'으로 읽으면 안 됨 (H06에서 발견)
    f, j = run("품목 코드 RD-80 LOT R-2412-15\n구분 백래시 로스트 모션\n허용치 ≤ 1.0 arcmin ≤ 1.0 arcmin\n측정치 1.5 arcmin 0.7 arcmin")
    lm = next(m for m in f["measurements"] if m["name"] == "로스트 모션")
    assert lm["measured"] == "0.7" and [c["name"] for c in j["failed"]] == ["백래시"]


def test_decimal_comma_matches_original_and_compares_limits():
    text = "품목 코드 RD-80\nBacklash ≤ 1,05 arcmin 1,3 arcmin\nLost motion ≤ 1,0 arcmin 0,6 arcmin"
    f, j = run(text)
    assert [c["measured"] for c in j["checks"]] == [1.3, 0.6]
    assert j["failed"][0]["limit"] == 1.05 and bl(f)["measured"] == "1,3"
    ai = {**f, "measurements": [{**bl(f), "spec": "≤ 1,05 arcmin", "measured": "1.3"}]}
    check = judge(ai, _ground(ai, [text]))
    assert check["verdict"] == "불합격" and check["checks"][0]["grounded"]
    assert cross_check(check, ai, j, f)["cross_check"]["agree"]
    ai["measurements"][0]["spec"] = "1,1 arcmin 이하"
    altered = judge(ai, _ground(ai, [text]))
    assert not cross_check(altered, ai, j, f)["cross_check"]["agree"]


def test_incomplete_digits_do_not_ground_or_pass():
    text = "품목 코드 RD-80\n백래시 측정값 11,38 (기준 2,5 이하)"
    for raw in ["1", "1,3", "11.3", "11,38 / 0,2", "11,380", "1,234.5"]:
        ai = {"measurements": [{"name":"백래시", "spec":"2,5 이하", "measured":raw}]}
        assert _ground(ai, [text])["measurements"] == [None]
    for raw in ["1,000", "1,234.5", "1.2.3"]:
        f, j = run(f"품목 코드 RD-80\n백래시 측정 {raw} arcmin (기준 2,0 이하)\n로스트모션 0.6 기준 1.0 이하")
        assert bl(f)["ambiguous_number"]
        assert j["verdict"] == "판정 불가"


def test_common_limit_requires_order_and_count():
    header = "품목 코드 RD-80\n검사 항목 백래시, 로스트 모션 (공통 기준 1,0 arcmin 이하)\n"
    f, j = run(header + "측정 결과 (위 순서대로) 0,7 / 1,2")
    assert bl(f)["measured"] == "0,7"
    assert [c["name"] for c in j["failed"]] == ["로스트 모션"]
    for row in ("측정 결과 0,7 / 1,2", "위 순서대로 0,7", "위 순서대로 0,7 / 1,2 / 1,3"):
        assert run(header + row)[1]["verdict"] == "판정 불가"


def test_decimal_threshold_boundaries_and_names():
    assert run("품목 코드 RD-80\n백래쉬 0,8′ (0,8′ 이내)")[1]["verdict"] == "합격"
    assert run("품목 코드 RD-80\nBacklash 0,8' (under 0,8')")[1]["verdict"] == "불합격"


def test_interval_uses_least_favourable_value_only_with_full_evidence():
    page = "백래시 0,8 ~ 1,2 arcmin"
    for spec, expected in [("1,0 이하", 1.2), ("1.0 이상", 0.8)]:
        data = {"item_code":"RD-80", "measurements":[{"name":"백래시", "unit":"arcmin", "measured":"0.8~1.2", "spec":spec}]}
        result = judge(data, _ground(data, [page]))
        assert result["failed"][0]["measured"] == expected
        assert "0.8~1.2" in result["failed"][0]["reason"]
        for text in ("백래시 0.8~1.3", "백래시 1.2~0.8", "백래시 0.8, 1.2", "백래시 0.8"):
            assert judge(data, _ground(data, [text]))["verdict"] == "판정 불가"


def test_model_units_read_from_limit_and_measurement_separately():
    row = {"name":"백래시", "spec":"1.0 arcmin 이하", "unit":"arcsec", "measured":"54"}
    def compare(**changes):
        return judge({"measurements":[dict(row, **changes)]}, {"measurements":[{"quote":"백래시 54 arcsec"}]})
    result = compare()
    assert result["verdict"] == "합격" and result["checks"][0]["measured"] == 0.9
    assert compare(spec="1.0 arcmin max")["checks"][0]["measured"] == 0.9
    assert compare(spec="60 arcsec 이하")["checks"][0]["measured"] == 54
    assert compare(unit="mm")["unit_conflicts"] == ["백래시"]
    assert compare(measured="54 arcmin")["verdict"] == "판정 불가"
    assert compare(spec_unit="arcsec")["verdict"] == "판정 불가"


def test_all_samples_require_complete_ordered_source():
    row = {"name":"백래시", "unit":"arcmin", "spec":"1.0 이하", "measured":"0.6, 1.1, 0.7"}
    fields = {"item_code":"RD-80", "measurements":[row]}
    header = "모든 표본의 백래시 기준 1.0 이하"
    data = "백래시 (arcmin) 0.6 1.1 0.7"
    def check(text):
        return judge(fields, _ground(fields, [text]))
    result = check(header + "\n" + data)
    assert result["failed"][0]["measured"] == 1.1 and "표본 3개" in result["failed"][0]["reason"]
    assert check(data)["verdict"] == "판정 불가"
    assert check(header + "\n" + data + " 1.6")["verdict"] == "판정 불가"
    assert check(header + "\n" + data.replace("1.1 0.7", "0.7 1.1"))["verdict"] == "판정 불가"
