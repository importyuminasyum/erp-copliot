"""AI 추출·판정 평가용 가상 성적서 20건과 정답표를 만든다 (HTML → PDF, Playwright 필요).

    python scripts/make_eval_set.py
결과: eval/reports/E01~E20.pdf, eval/answers.json

일부러 섞은 것:
  - 값: 확실한 합격/불합격, 기준과 같은 값(합격), 기준을 아주 조금 넘는 값, 측정값 누락
  - 문서 자체의 오류: 종합 판정이 숫자와 다름, 다른 항목(로스트 모션)만 불합격
  - 양식: 표준 표 / 열 순서가 다른 표 / 영어 표 / 표 없는 메모 문장
  → 규칙(정규식) 추출은 표준 표만 읽을 수 있고, 나머지 양식은 LLM이 필요하다.
모든 회사·문서·수치는 가상입니다.
"""
import json
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent / "eval"
OUT = ROOT / "reports"

# (번호, 양식, 문서번호, LOT, 백래시, 로스트모션, 문서에 적힌 종합판정, 메모)
# 백래시·로스트모션 기준은 모두 1.0 arcmin 이하. None = 측정값 없음
CASES = [
    ("E01", "table", "QC-2410-031", "R-2410-03", "0.6", "0.4", "합격", "확실한 합격"),
    ("E02", "table", "QC-2410-044", "R-2410-05", "0.9", "0.5", "합격", "합격"),
    ("E03", "table", "QC-2411-002", "R-2411-01", "1.0", "0.6", "합격", "기준과 같은 값 → 합격"),
    ("E04", "table", "QC-2411-015", "R-2411-04", "1.05", "0.5", "불합격", "기준을 조금 넘음"),
    ("E05", "table", "QC-2411-019", "R-2411-07", "1.4", "0.6", "불합격", "시연 LOT 불합격"),
    ("E06", "table", "QC-2411-027", "R-2411-09", "2.1", "0.9", "불합격", "확실한 불합격"),
    ("E07", "table", "QC-2412-004", "R-2412-01", "0.7", "1.3", "불합격", "로스트 모션만 불합격"),
    ("E08", "table", "QC-2412-008", "R-2412-02", "1.2", "0.5", "합격", "문서 종합판정이 숫자와 다름"),
    ("E09", "table", "QC-2412-011", "R-2412-03", None, "0.5", "보류", "백래시 측정값 없음 → 판정 불가"),
    ("E10", "table", "QC-2412-015", "R-2412-04", "0.95", "0.98", "합격", "둘 다 기준 바로 아래"),
    ("E11", "table", "QC-2412-019", "R-2412-05", "0.3", "0.2", "합격", "작은 값"),
    ("E12", "table", "QC-2412-022", "R-2412-06", "1.6", "1.2", "불합격", "둘 다 불합격"),
    ("E13", "swapped", "QC-2410-050", "R-2410-08", "0.8", "0.4", "합격", "열 순서가 다른 표"),
    ("E14", "swapped", "QC-2411-033", "R-2411-11", "1.3", "0.7", "불합격", "열 순서가 다른 표"),
    ("E15", "swapped", "QC-2412-026", "R-2412-07", "1.0", "1.1", "불합격", "열 순서 + 로스트 모션 불합격"),
    ("E16", "english", "QC-2411-040", "R-2411-12", "0.85", "0.45", "PASS", "영어 성적서"),
    ("E17", "english", "QC-2412-030", "R-2412-08", "1.25", "0.55", "FAIL", "영어 성적서"),
    ("E18", "memo", "QC-2410-061", "R-2410-10", "0.75", "0.5", "합격", "표 없는 메모"),
    ("E19", "memo", "QC-2411-046", "R-2411-14", "1.35", "0.6", "불합격", "표 없는 메모"),
    ("E20", "memo", "QC-2412-034", "R-2412-09", "1.1", "0.4", "불합격", "표 없는 메모, 조금 넘음"),
]

CSS = """@page { size: A4; margin: 18mm 16mm; }
body { font-family: 'Noto Sans CJK KR', 'Noto Sans KR', sans-serif; font-size: 11pt; color: #111; }
.head { display: flex; justify-content: space-between; align-items: flex-end; border-bottom: 2px solid #111; padding-bottom: 8px; }
.head h1 { font-size: 20pt; margin: 0; letter-spacing: 3px; }
.company { text-align: right; font-size: 10pt; }
table { border-collapse: collapse; width: 100%; margin-top: 14px; }
th, td { border: 1px solid #555; padding: 6px 8px; font-size: 10.5pt; white-space: nowrap; }
th { background: #eee; text-align: left; }
.items th, .items td { text-align: center; }
p { line-height: 1.7; }
.foot { position: fixed; bottom: 0; left: 0; right: 0; text-align: center; font-size: 8.5pt; color: #777; }"""
FOOT = '<div class="foot">본 문서는 ERP Copilot 평가를 위한 가상 문서입니다. 실제 회사·제품과 관계없습니다.</div>'


def verdict(v):
    if v is None:
        return "-"
    return "합격" if float(v) <= 1.0 else "불합격"


def html(c):
    no, layout, doc, lot, bl, lm, overall, _ = c
    bl_s = bl if bl is not None else "측정 불가"
    date = f"2026-{doc[5:7] if doc[5:7] in ('10', '11', '12') else '12'}-{int(doc[-2:]) % 27 + 1:02d}"
    if layout == "table":
        return f"""<div class="head"><h1>출하 검사 성적서</h1><div class="company"><b>한빛정밀(가상)</b><br>품질보증팀</div></div>
<table><tr><th>문서 번호</th><td>{doc}</td><th>검사일</th><td>{date}</td></tr>
<tr><th>품목 코드</th><td>RD-80</td><th>품목명</th><td>정밀 감속기</td></tr>
<tr><th>LOT 번호</th><td>{lot}</td><th>LOT 수량</th><td>60 EA</td></tr></table>
<table class="items"><tr><th>No</th><th>검사 항목</th><th>단위</th><th>기준</th><th>측정값</th><th>판정</th></tr>
<tr><td>1</td><td>백래시</td><td>arcmin</td><td>1.0 이하</td><td>{bl_s}</td><td>{verdict(bl)}</td></tr>
<tr><td>2</td><td>로스트 모션</td><td>arcmin</td><td>1.0 이하</td><td>{lm}</td><td>{verdict(lm)}</td></tr></table>
<p>종합 판정: <b>{overall}</b></p>"""
    if layout == "swapped":
        return f"""<div class="head"><h1>수입 검사 결과서</h1><div class="company"><b>한빛정밀(가상)</b></div></div>
<p>LOT 번호 {lot} / 품목 RD-80 정밀 감속기 / 문서 {doc} / {date}</p>
<table class="items"><tr><th>측정값</th><th>항목</th><th>허용 기준</th><th>결과</th></tr>
<tr><td>{bl_s} arcmin</td><td>백래시</td><td>≤ 1.0 arcmin</td><td>{verdict(bl)}</td></tr>
<tr><td>{lm} arcmin</td><td>로스트 모션</td><td>≤ 1.0 arcmin</td><td>{verdict(lm)}</td></tr></table>
<p>결론: {overall}</p>"""
    if layout == "english":
        res = lambda v: "PASS" if float(v) <= 1.0 else "FAIL"
        return f"""<div class="head"><h1>INSPECTION REPORT</h1><div class="company"><b>Hanbit Precision (virtual)</b></div></div>
<table><tr><th>Report No.</th><td>{doc}</td><th>Date</th><td>{date}</td></tr>
<tr><th>Part No.</th><td>RD-80</td><th>Description</th><td>Precision reducer</td></tr>
<tr><th>Lot No.</th><td>{lot}</td><th>Lot Qty</th><td>60 pcs</td></tr></table>
<table class="items"><tr><th>Item</th><th>Spec (arcmin)</th><th>Measured</th><th>Result</th></tr>
<tr><td>Backlash</td><td>max 1.0</td><td>{bl_s}</td><td>{res(bl)}</td></tr>
<tr><td>Lost motion</td><td>max 1.0</td><td>{lm}</td><td>{res(lm)}</td></tr></table>
<p>Overall: <b>{overall}</b></p>"""
    # memo
    return f"""<div class="head"><h1>품질 메모</h1><div class="company"><b>한빛정밀(가상)</b> 품질보증팀</div></div>
<p>문서 번호 {doc}, 작성일 {date}.</p>
<p>ETA Robotics에 납품한 정밀 감속기 RD-80, LOT {lot}(60 EA)에서 표본 5개를 뽑아 측정했습니다.
백래시는 평균 {bl_s} arcmin이었고 기준은 1.0 arcmin 이하입니다.
로스트 모션은 평균 {lm} arcmin으로 같은 기준(1.0 arcmin 이하)을 적용했습니다.</p>
<p>위 결과에 따라 이 LOT는 <b>{overall}</b>으로 판단합니다.</p>"""


def answer(c):
    no, layout, doc, lot, bl, lm, overall, memo = c
    if bl is None:  # 백래시 값이 없으면 로스트 모션만으로는 합격이라 할 수 없음 → 불합격이 아니면 판정 불가
        failed = ["로스트 모션"] if float(lm) > 1.0 else []
        exp = "불합격" if failed else "판정 불가"
    else:
        failed = [n for n, v in (("백래시", bl), ("로스트 모션", lm)) if float(v) > 1.0]
        exp = "불합격" if failed else "합격"
    return {"case": no, "file": f"{no}.pdf", "layout": layout, "doc_no": doc, "lot_no": lot, "item_code": "RD-80",
            "backlash": float(bl) if bl is not None else None, "lost_motion": float(lm),
            "expected_verdict": exp, "failed_items": failed, "doc_overall": overall, "note": memo}


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        b = p.chromium.launch()
        page = b.new_page()
        for c in CASES:
            page.set_content(f'<!doctype html><html lang="ko"><head><meta charset="utf-8"><style>{CSS}</style></head><body>{html(c)}{FOOT}</body></html>')
            page.pdf(path=str(OUT / f"{c[0]}.pdf"), format="A4", print_background=True)
        b.close()
    (ROOT / "answers.json").write_text(json.dumps([answer(c) for c in CASES], ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"만듦: {len(CASES)}건 → {OUT}, 정답표 {ROOT / 'answers.json'}")


if __name__ == "__main__":
    main()
