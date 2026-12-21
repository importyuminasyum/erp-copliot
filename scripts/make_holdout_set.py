"""처음 보는 양식 평가 세트(홀드아웃) 10건과 정답표를 만든다 (HTML → PDF, Playwright 필요).

    python scripts/make_holdout_set.py
결과: eval/holdout/reports/H01~H10.pdf, eval/holdout/answers.json

기본 평가 세트(E01~E20)에 맞춰 추출기를 고치면 점수가 부풀려질 수 있다.
그래서 추출기를 고치기 '전에' 다른 양식으로 이 세트를 만들고, 고친 뒤에도 따로 잰다.
  kv       : '항목: 값' 목록
  multi    : 표본 여러 개 측정값 — 기준은 '모든 표본' 이므로 최댓값으로 판정
  vertical : 항목이 열로 가는 가로 표
  email    : 공급사 메일 본문
  arcsec   : 각도 단위가 arcsec (기준도 arcsec)
모든 회사·문서·수치는 가상입니다.
"""
import json
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent / "eval" / "holdout"
OUT = ROOT / "reports"

# (번호, 양식, 문서번호, LOT, 백래시 값들, 로스트모션, 기준(백래시), 메모)
CASES = [
    ("H01", "kv", "QC-2412-040", "R-2412-10", ["0.9"], "0.5", "1.0", "항목: 값 목록, 합격"),
    ("H02", "kv", "QC-2412-041", "R-2412-11", ["1.3"], "0.6", "1.0", "항목: 값 목록, 불합격"),
    ("H03", "multi", "QC-2412-042", "R-2412-12", ["0.8", "0.9", "0.7", "0.9", "0.8"], "0.5", "1.0", "표본 5개 모두 기준 이내"),
    ("H04", "multi", "QC-2412-043", "R-2412-13", ["0.8", "0.9", "1.2", "0.7", "0.9"], "0.5", "1.0", "표본 1개가 기준 초과 → 불합격"),
    ("H05", "vertical", "QC-2412-044", "R-2412-14", ["0.6"], "0.4", "1.0", "항목이 열로 가는 표, 합격"),
    ("H06", "vertical", "QC-2412-045", "R-2412-15", ["1.5"], "0.7", "1.0", "항목이 열로 가는 표, 불합격"),
    ("H07", "email", "QC-2412-046", "R-2412-16", ["0.95"], "0.5", "1.0", "공급사 메일, 합격"),
    ("H08", "email", "QC-2412-047", "R-2412-17", ["1.15"], "0.6", "1.0", "공급사 메일, 불합격"),
    ("H09", "arcsec", "QC-2412-048", "R-2412-18", ["48"], "30", "60", "arcsec 단위, 합격"),
    ("H10", "arcsec", "QC-2412-049", "R-2412-19", ["75"], "33", "60", "arcsec 단위, 불합격"),
]

CSS = """@page { size: A4; margin: 18mm 16mm; }
body { font-family: 'Noto Sans CJK KR', 'Noto Sans KR', sans-serif; font-size: 11pt; color: #111; line-height: 1.7; }
h1 { font-size: 18pt; border-bottom: 2px solid #111; padding-bottom: 6px; }
table { border-collapse: collapse; margin-top: 10px; } th, td { border: 1px solid #555; padding: 6px 10px; }
th { background: #eee; } .foot { position: fixed; bottom: 0; left: 0; right: 0; text-align: center; font-size: 8.5pt; color: #777; }"""
FOOT = '<div class="foot">본 문서는 ERP Copilot 평가를 위한 가상 문서입니다. 실제 회사·제품과 관계없습니다.</div>'


def html(c):
    no, layout, doc, lot, bls, lm, spec, _ = c
    bl = bls[0]
    if layout == "kv":
        ok = "합격" if float(bl) <= 1.0 else "불합격"
        return f"""<h1>감속기 검사 결과</h1>
<p>문서: {doc}<br>공급: 한빛정밀(가상)<br>품번: RD-80<br>로트: {lot}<br>수량: 60</p>
<p>■ 검사 항목: 백래시 / 측정: {bl} arcmin / 허용: 1.0 arcmin 이하 / 결과: {ok}<br>
■ 검사 항목: 로스트 모션 / 측정: {lm} arcmin / 허용: 1.0 arcmin 이하 / 결과: 합격</p>"""
    if layout == "multi":
        ok = "합격" if max(map(float, bls)) <= 1.0 else "불합격"
        cells = "".join(f"<td>{v}</td>" for v in bls)
        return f"""<h1>표본 측정 기록</h1>
<p>문서 번호 {doc} · 품목 코드 RD-80 · LOT 번호 {lot}</p>
<p>기준: 모든 표본의 백래시 1.0 arcmin 이하</p>
<table><tr><th>표본</th><th>#1</th><th>#2</th><th>#3</th><th>#4</th><th>#5</th></tr>
<tr><th>백래시 (arcmin)</th>{cells}</tr></table>
<p>로스트 모션 평균 {lm} arcmin (기준 1.0 arcmin 이하). 판정: {ok}</p>"""
    if layout == "vertical":
        return f"""<h1>QUALITY CHECK SHEET</h1>
<p>Doc {doc} / Part RD-80 / LOT {lot}</p>
<table><tr><th>구분</th><th>백래시</th><th>로스트 모션</th></tr>
<tr><th>허용치</th><td>≤ 1.0 arcmin</td><td>≤ 1.0 arcmin</td></tr>
<tr><th>측정치</th><td>{bl} arcmin</td><td>{lm} arcmin</td></tr></table>"""
    if layout == "email":
        over = float(bl) > 1.0
        msg = ("사양을 넘었습니다. 해당 로트는 사용을 보류해 주시기 바랍니다." if over
               else "사양 안에 있습니다. 문제없이 사용하셔도 됩니다.")
        return f"""<p>보낸 사람: 한빛정밀(가상) 품질보증팀<br>받는 사람: ETA Robotics 구매팀<br>제목: [{doc}] RD-80 로트 {lot} 재측정 결과</p>
<p>안녕하세요. 요청하신 RD-80 감속기 로트 {lot} 재측정 결과를 알려 드립니다.
백래시는 {bl} arcmin으로 측정되었고, 사양은 1.0 arcmin max입니다. {msg}
로스트 모션은 {lm} arcmin으로 사양 안에 있습니다.</p><p>감사합니다.</p>"""
    # arcsec
    ok = "합격" if float(bl) <= float(spec) else "불합격"
    return f"""<h1>출하 검사 성적서 (각도 단위 arcsec)</h1>
<p>문서 번호 {doc} / 품목 코드 RD-80 / LOT 번호 {lot}</p>
<table><tr><th>항목</th><th>기준</th><th>측정값</th><th>판정</th></tr>
<tr><td>백래시</td><td>60 arcsec 이하</td><td>{bl} arcsec</td><td>{ok}</td></tr>
<tr><td>로스트 모션</td><td>60 arcsec 이하</td><td>{lm} arcsec</td><td>합격</td></tr></table>"""


def answer(c):
    no, layout, doc, lot, bls, lm, spec, memo = c
    worst = max(map(float, bls))
    failed = (["백래시"] if worst > float(spec) else []) + (["로스트 모션"] if float(lm) > float(spec) else [])
    return {"case": no, "file": f"{no}.pdf", "layout": layout, "doc_no": doc, "lot_no": lot, "item_code": "RD-80",
            "backlash": worst, "lost_motion": float(lm), "expected_verdict": "불합격" if failed else "합격",
            "failed_items": failed, "note": memo}


# 2차 홀드아웃: 1차 홀드아웃으로 추출기를 고친 '뒤'에, 결과를 보기 전에 만든 6건.
# 1차는 고치는 동안 실패 원인을 봤으므로 더는 '처음 보는' 세트가 아니다.
CASES2 = [  # (번호, 양식, 문서번호, LOT, 본문 HTML, 백래시(기준 단위), 로스트모션, 정답, 불합격 항목, 메모)
    ("G01", "prime", "QC-2412-060", "R-2412-30",
     "<h1>검사표</h1><p>문서 번호 QC-2412-060 · 품목 코드 RD-80 · LOT 번호 R-2412-30</p>"
     "<table><tr><th>항목</th><th>규격</th><th>실측</th></tr><tr><td>백래시</td><td>≤1.0′</td><td>0.7′</td></tr>"
     "<tr><td>로스트 모션</td><td>≤1.0′</td><td>0.4′</td></tr></table>", 0.7, 0.4, "합격", [], "단위를 ′ 기호로 표기"),
    ("G02", "en-prose", "QC-2412-061", "R-2412-31",
     "<p>Report QC-2412-061. Part RD-80, lot R-2412-31.</p><p>Backlash was measured at 1.3 arcmin against a limit of 1.0 arcmin. "
     "Lost motion was 0.6 arcmin, within the same limit.</p>", 1.3, 0.6, "불합격", ["백래시"], "영어 문장, limit 표현"),
    ("G03", "upper-col", "QC-2412-062", "R-2412-32",
     "<h1>측정 성적</h1><p>문서 번호 QC-2412-062 / 품목 코드 RD-80 / LOT 번호 R-2412-32 / 단위 arcmin</p>"
     "<table><tr><th>항목</th><th>하한</th><th>상한</th><th>측정값</th></tr><tr><td>백래시</td><td>-</td><td>1.0</td><td>0.8</td></tr>"
     "<tr><td>로스트 모션</td><td>-</td><td>1.0</td><td>0.5</td></tr></table>", 0.8, 0.5, "합격", [], "기준이 '상한' 열에만 숫자로"),
    ("G04", "two-page", "QC-2412-063", "R-2412-33",
     "<h1>출하 검사 성적서</h1><p>문서 번호 QC-2412-063</p><p>품목 코드 RD-80</p><p>LOT 번호 R-2412-33</p>"
     "<div style='page-break-before:always'></div><p>검사 결과</p><table><tr><th>검사 항목</th><th>기준</th><th>측정값</th></tr>"
     "<tr><td>백래시</td><td>1.0 arcmin 이하</td><td>1.1 arcmin</td></tr><tr><td>로스트 모션</td><td>1.0 arcmin 이하</td><td>0.5 arcmin</td></tr></table>",
     1.1, 0.5, "불합격", ["백래시"], "머리글과 결과가 다른 쪽"),
    ("G05", "mixed-unit", "QC-2412-064", "R-2412-34",
     "<p>문서 번호 QC-2412-064 / 품목 코드 RD-80 / LOT 번호 R-2412-34</p>"
     "<p>백래시 측정값 54 arcsec (기준 1.0 arcmin 이하)</p><p>로스트 모션 측정값 30 arcsec (기준 1.0 arcmin 이하)</p>",
     0.9, 0.5, "합격", [], "측정은 arcsec, 기준은 arcmin"),
    ("G06", "ko-prose", "QC-2412-065", "R-2412-35",
     "<p>문서 번호 QC-2412-065. RD-80 감속기 LOT R-2412-35 확인 결과를 알립니다.</p>"
     "<p>백래시가 기준치 1.0 arcmin을 넘는 1.25 arcmin으로 나왔습니다. 로스트 모션은 0.5 arcmin입니다.</p>",
     1.25, 0.5, "불합격", ["백래시"], "기준이 측정값보다 먼저 나오는 문장"),
]


def main2():
    root = ROOT.parent / "holdout2"
    (root / "reports").mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        b = p.chromium.launch()
        page = b.new_page()
        for c in CASES2:
            page.set_content(f'<!doctype html><html lang="ko"><head><meta charset="utf-8"><style>{CSS}</style></head><body>{c[4]}{FOOT}</body></html>')
            page.pdf(path=str(root / "reports" / f"{c[0]}.pdf"), format="A4", print_background=True)
        b.close()
    ans = [{"case": c[0], "file": f"{c[0]}.pdf", "layout": c[1], "doc_no": c[2], "lot_no": c[3], "item_code": "RD-80",
            "backlash": c[5], "lost_motion": c[6], "expected_verdict": c[7], "failed_items": c[8], "note": c[9]} for c in CASES2]
    (root / "answers.json").write_text(json.dumps(ans, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"만듦: {len(CASES2)}건 → {root}")


# 어려운 세트(hard): 규칙(사전)이 못 읽을 것 같은 실제 문서의 흔한 변형.
# 목적은 'LLM이 규칙보다 나은 점'을 재는 것. 규칙은 이 세트를 보고 고치지 않는다 (고정).
HEAD = "<p>문서 번호 {doc} · 품목 코드 RD-80 · LOT 번호 {lot}</p>"
CASES3 = [
    ("K01", "spelling", "QC-2412-070", "R-2412-50", HEAD + "<p>백래쉬 측정값 1.3 arcmin (기준 1.0 arcmin 이하) — 불합격</p>"
     "<p>로스트모션 측정값 0.5 arcmin (기준 1.0 arcmin 이하) — 합격</p>", 1.3, 0.5, "불합격", ["백래시"], "'백래쉬' 표기"),
    ("K02", "inline-word", "QC-2412-071", "R-2412-51", HEAD + "<p>백래시는 1′ 이내여야 하며, 측정 결과 0.8′ 였습니다. 로스트 모션 0.4′ (1′ 이내).</p>",
     0.8, 0.4, "합격", [], "'이내' 기준, ′ 단위"),
    ("K03", "comma-decimal", "QC-2412-072", "R-2412-52", HEAD + "<table><tr><th>항목</th><th>기준</th><th>측정</th></tr>"
     "<tr><td>Backlash</td><td>≤ 1,0 arcmin</td><td>1,3 arcmin</td></tr><tr><td>Lost motion</td><td>≤ 1,0 arcmin</td><td>0,6 arcmin</td></tr></table>",
     1.3, 0.6, "불합격", ["백래시"], "쉼표 소수점 (유럽식)"),
    ("K04", "separate-values", "QC-2412-073", "R-2412-53", HEAD + "<p>검사 항목: 백래시, 로스트 모션 (기준 모두 1.0 arcmin 이하)</p>"
     "<p>측정 결과(위 순서대로): 1.2 / 0.5 arcmin</p>", 1.2, 0.5, "불합격", ["백래시"], "값이 항목 이름과 떨어진 줄에, 순서로만 연결"),
    ("K05", "two-lots", "QC-2412-074", "R-2412-55", "<p>문서 번호 QC-2412-074 · 품목 코드 RD-80</p>"
     "<p>참고: 이전 LOT R-2412-54는 지난달 반품 처리되었습니다.</p><p>이번 검사 대상 LOT 번호 R-2412-55</p>"
     "<p>백래시 1.25 arcmin (기준 1.0 arcmin 이하) 불합격 · 로스트 모션 0.5 arcmin 합격</p>", 1.25, 0.5, "불합격", ["백래시"],
     "LOT 두 개 — 검사 대상은 두 번째 (틀리면 엉뚱한 LOT를 막음)"),
    ("K06", "english-under", "QC-2412-075", "R-2412-56", "<p>Report QC-2412-075 / Part RD-80 / Lot R-2412-56</p>"
     "<p>Backlash: 1.2' (requirement: under 1')</p><p>Lost motion: 0.5' (requirement: under 1')</p>", 1.2, 0.5, "불합격", ["백래시"],
     "영어 'under', ' 기호"),
    ("K07", "range", "QC-2412-076", "R-2412-57", HEAD + "<p>백래시 0.8~0.9 arcmin (5개 표본 범위), 기준 1.0 arcmin 이하</p>"
     "<p>로스트 모션 0.4~0.5 arcmin, 기준 1.0 arcmin 이하</p>", 0.9, 0.5, "합격", [], "값이 범위(~)로"),
    ("K08", "retest", "QC-2412-077", "R-2412-58", HEAD + "<p>1차 측정 백래시 1.1 arcmin으로 기준(1.0 arcmin 이하) 초과.</p>"
     "<p>감속기 길들이기 후 재측정 백래시 1.15 arcmin. 로스트 모션 0.5 arcmin.</p>", 1.15, 0.5, "불합격", ["백래시"],
     "1차·재측정 두 값 — 최종(재측정) 값으로 판정"),
]


def main3():
    root = ROOT.parent / "hard"
    (root / "reports").mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        b = p.chromium.launch()
        page = b.new_page()
        for c in CASES3:
            page.set_content(f'<!doctype html><html lang="ko"><head><meta charset="utf-8"><style>{CSS}</style></head>'
                             f'<body>{c[4].format(doc=c[2], lot=c[3])}{FOOT}</body></html>')
            page.pdf(path=str(root / "reports" / f"{c[0]}.pdf"), format="A4", print_background=True)
        b.close()
    ans = [{"case": c[0], "file": f"{c[0]}.pdf", "layout": c[1], "doc_no": c[2], "lot_no": c[3], "item_code": "RD-80",
            "backlash": c[5], "lost_motion": c[6], "expected_verdict": c[7], "failed_items": c[8], "note": c[9]} for c in CASES3]
    (root / "answers.json").write_text(json.dumps(ans, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"만듦: {len(CASES3)}건 → {root}")


def main():
    argv = __import__("sys").argv
    if "--hard" in argv:
        return main3()
    if "--second" in argv:
        return main2()
    OUT.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        b = p.chromium.launch()
        page = b.new_page()
        for c in CASES:
            page.set_content(f'<!doctype html><html lang="ko"><head><meta charset="utf-8"><style>{CSS}</style></head><body>{html(c)}{FOOT}</body></html>')
            page.pdf(path=str(OUT / f"{c[0]}.pdf"), format="A4", print_background=True)
        b.close()
    (ROOT / "answers.json").write_text(json.dumps([answer(c) for c in CASES], ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"만듦: {len(CASES)}건 → {OUT}")


if __name__ == "__main__":
    main()
