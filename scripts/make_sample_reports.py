"""시연용 가상 성적서 PDF를 만든다 (HTML → PDF, Playwright 필요).

    python scripts/make_sample_reports.py
결과: backend/samples/QC-2411-009_합격.pdf, QC-2412-003_재검사_불합격.pdf
모든 회사·문서·수치는 가상입니다.
"""
from pathlib import Path

from playwright.sync_api import sync_playwright

OUT = Path(__file__).resolve().parent.parent / "backend" / "samples"

REPORTS = [
    {
        "file": "QC-2411-009_합격.pdf",
        "title": "출하 검사 성적서",
        "doc_no": "QC-2411-009",
        "date": "2026-11-13",
        "reason": "정기 출하 검사",
        "backlash": "0.8", "lost_motion": "0.5", "backlash_ok": True,
        "result": "합격",
        "note": "전 항목 기준 이내.",
    },
    {
        "file": "QC-2412-003_재검사_불합격.pdf",
        "title": "재검사 성적서",
        "doc_no": "QC-2412-003",
        "date": "2026-12-02",
        "reason": "고객 진동 클레임에 따른 동일 LOT 표본 재검사 (원 성적서 QC-2411-009)",
        "backlash": "1.4", "lost_motion": "0.6", "backlash_ok": False,
        "result": "불합격",
        "note": "백래시가 기준(1.0 arcmin 이하)을 초과함. 동일 LOT 사용 중지를 권고함.",
    },
]

HTML = """<!doctype html><html lang="ko"><head><meta charset="utf-8"><style>
@page {{ size: A4; margin: 18mm 16mm; }}
body {{ font-family: 'Noto Sans CJK KR', 'Noto Sans KR', sans-serif; font-size: 11pt; color: #111; }}
.head {{ display: flex; justify-content: space-between; align-items: flex-end; border-bottom: 2px solid #111; padding-bottom: 8px; }}
.head h1 {{ font-size: 20pt; margin: 0; letter-spacing: 4px; }}
.company {{ text-align: right; font-size: 10pt; }}
table {{ border-collapse: collapse; width: 100%; margin-top: 14px; }}
th, td {{ border: 1px solid #555; padding: 6px 8px; font-size: 10.5pt; }}
th {{ background: #eee; font-weight: 600; text-align: left; width: 20%; }}
th, .info td:nth-child(2), .info td:nth-child(4) {{ white-space: nowrap; }}
.info td:nth-child(4) {{ white-space: normal; }}
.items th {{ text-align: center; width: auto; }}
.items td {{ text-align: center; }}
.ng {{ color: #b00; font-weight: 700; }}
.result {{ margin-top: 16px; font-size: 13pt; }}
.sign {{ margin-top: 28px; display: flex; justify-content: flex-end; gap: 32px; font-size: 10.5pt; }}
.foot {{ position: fixed; bottom: 0; left: 0; right: 0; text-align: center; font-size: 8.5pt; color: #777; }}
</style></head><body>
<div class="head"><h1>{title}</h1><div class="company"><b>한빛정밀(가상)</b><br>품질보증팀</div></div>
<table class="info">
<tr><th>문서 번호</th><td>{doc_no}</td><th>검사일</th><td>{date}</td></tr>
<tr><th>납품처</th><td>ETA Robotics</td><th>검사 사유</th><td>{reason}</td></tr>
<tr><th>품목 코드</th><td>RD-80</td><th>품목명</th><td>정밀 감속기</td></tr>
<tr><th>LOT 번호</th><td>R-2411-07</td><th>LOT 수량</th><td>60 EA</td></tr>
</table>
<table class="items">
<tr><th>No</th><th>검사 항목</th><th>단위</th><th>기준</th><th>측정값</th><th>판정</th></tr>
<tr><td>1</td><td>백래시</td><td>arcmin</td><td>1.0 이하</td><td class="{bl_cls}">{backlash}</td><td class="{bl_cls}">{bl_res}</td></tr>
<tr><td>2</td><td>로스트 모션</td><td>arcmin</td><td>1.0 이하</td><td>{lost_motion}</td><td>합격</td></tr>
<tr><td>3</td><td>외관</td><td>-</td><td>손상·녹 없음</td><td>이상 없음</td><td>합격</td></tr>
</table>
<p class="result">종합 판정: <b class="{res_cls}">{result}</b></p>
<p>비고: {note}</p>
<div class="sign"><span>검사자: 김정밀(가상)</span><span>승인: 박품질(가상)</span></div>
<div class="foot">본 문서는 ERP Copilot 시연을 위한 가상 문서입니다. 실제 회사·제품과 관계없습니다.</div>
</body></html>"""


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page()
        for r in REPORTS:
            ok = r["backlash_ok"]
            page.set_content(HTML.format(
                **r, bl_cls="" if ok else "ng", bl_res="합격" if ok else "불합격",
                res_cls="" if r["result"] == "합격" else "ng"))
            page.pdf(path=str(OUT / r["file"]), format="A4", print_background=True)
            print("만듦:", OUT / r["file"])
        browser.close()


if __name__ == "__main__":
    main()
