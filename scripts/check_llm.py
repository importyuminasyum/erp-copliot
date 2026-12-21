"""로컬 LLM 빠른 점검: 성적서 3장을 LLM으로 읽혀 보고 결과와 걸린 시간을 보여 준다.

    backend/.venv/bin/python scripts/check_llm.py
    (윈도우: backend\\.venv\\Scripts\\python scripts\\check_llm.py)

1) Ollama가 켜져 있는지, 모델이 받아져 있는지
2) 표준 성적서(불합격 1.4) — 규칙으로도 읽히는 문서
3) 어려운 세트 K04·K03 — 항목 순서와 소수점 표기를 확인한다.
판정은 LLM이 읽은 값만으로 한다 (규칙과의 교차 확인 전 — LLM 자체 실력을 보려고).
ERP·백엔드 없이 돈다.
"""
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

from dotenv import load_dotenv  # noqa: E402

load_dotenv(ROOT / ".env")

import httpx  # noqa: E402

from app.agent import llm  # noqa: E402
from app.agent.document import read_pdf  # noqa: E402
from app.agent.extract import extract  # noqa: E402
from app.agent.judge import judge, judge_extraction  # noqa: E402

print(f"LLM 주소 {llm.BASE_URL} · 모델 {llm.MODEL}")
if not llm.available():
    sys.exit("✖ LLM에 연결할 수 없어요. 다른 터미널 창에서 ./scripts/ollama_16gb.sh 를 켜 두세요.")
print(f"✓ 연결됨 ({llm.kind()})")

if llm.kind() == "ollama":
    tags = httpx.get(f"{llm.ROOT}/api/tags", timeout=5).json().get("models", [])
    names = [m["name"] for m in tags]
    if llm.MODEL not in names and f"{llm.MODEL}:latest" not in names:
        sys.exit(f"✖ 모델 {llm.MODEL} 이 없어요. 받은 모델: {names or '없음'}\n  → ollama pull {llm.MODEL}")
    print(f"✓ 모델 있음 ({llm.MODEL})")

CASES = [
    ("표준 성적서", ROOT / "backend" / "samples" / "QC-2412-003_재검사_불합격.pdf", "불합격", 1.4),
    ("값이 떨어진 줄 (순서대로 대응)", ROOT / "eval" / "hard" / "reports" / "K04.pdf", "불합격", 1.2),
    ("쉼표 소수점 1,3", ROOT / "eval" / "hard" / "reports" / "K03.pdf", "불합격", 1.3),
]
ok_all = True
for title, path, want, want_bl in CASES:
    print(f"\n── {title}: {path.name}")
    t0 = time.time()
    ex = extract(read_pdf(path)["pages"])
    j = judge(ex["fields"], ex["evidence"])
    secs = time.time() - t0
    f = ex["fields"]
    bl = next((c["measured"] for c in j["checks"] if c["name"].replace(" ", "").lower() in ("백래시", "backlash")), None)
    final = judge_extraction(ex)
    agreement = (final.get("cross_check") or {}).get("agree", False)
    good = agreement and j["verdict"] == want and bl == want_bl and final["verdict"] == want
    print(f"  교차 확인 : {final['verdict']} · {'일치' if agreement else '확인 필요'}")
    ok_all &= good
    print(f"  추출 방식 : {ex['extracted_by']}")
    print(f"  걸린 시간 : {secs:.1f}초")
    print(f"  LOT·문서  : {f.get('lot_no') or '-'} · {f.get('doc_no') or '-'}")
    print(f"  백래시    : {bl} (정답 {want_bl})")
    print(f"  판정      : {j['verdict']} (정답 {want}) {'✓' if good else '✗'}")
    if ex["cross_check"] is None:
        print("  규칙으로 대체되어 LLM 실측에서 제외합니다.")
    elif not good:
        print("  추출 원본 :", json.dumps(f, ensure_ascii=False)[:400])

print("\n" + ("✔ 모두 정답 — 다음: backend/.venv/bin/python scripts/evaluate.py --set hard" if ok_all
              else "△ 확인할 문서가 있어요. 문서 근거와 추출 방식을 확인하세요."))
if not ok_all:
    sys.exit(1)
