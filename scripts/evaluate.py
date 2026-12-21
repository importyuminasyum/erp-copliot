"""평가 세트(eval/)로 AI 추출·판정 정확도를 잰다.

    python scripts/evaluate.py            # LLM이 켜져 있으면 LLM, 아니면 규칙
    LLM_MODE=off python scripts/evaluate.py   # 규칙만
    python scripts/evaluate.py --set holdout  # 추가 양식 세트
    LLM_CACHE=0 python scripts/evaluate.py --set hard --require-llm  # 대체·캐시 사용 시 실패
결과: 화면 표 + eval/results_<방식>.md

채점 항목 (20건 각각):
  LOT 번호, 문서 번호, 백래시 값, 최종 판정, 불합격 항목, 근거(불합격 값에 문서 근거가 붙었는지)
ERP·백엔드 없이 돈다.
"""
import json
import os
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(ROOT / ".env")

from app.agent import llm  # noqa: E402
from app.agent.document import read_pdf  # noqa: E402
from app.agent.extract import extract  # noqa: E402
from app.agent.judge import judge_extraction, norm  # noqa: E402

# --set holdout  : 처음 보는 양식 10건 (eval/holdout/)
# --set holdout2 : 2차 처음 보는 양식 6건 (eval/holdout2/)
SET = sys.argv[sys.argv.index("--set") + 1] if "--set" in sys.argv else "main"
EVAL = ROOT / "eval" / ("" if SET == "main" else SET)
answers = json.loads((EVAL / "answers.json").read_text(encoding="utf-8"))
online = llm.available()
strict = "--require-llm" in sys.argv
if strict and not online:
    sys.exit("LLM 연결 실패. 규칙 결과로 대체하지 않습니다.")
method = f"LLM {llm.MODEL}" if online else "규칙"
mode = f"{method} + 규칙 교차 확인" if online else method
timings = {}
print(f"평가 방식: {mode} · {'기본 세트' if SET == 'main' else '추가 양식 (' + SET + ')'} {len(answers)}건\n")

rows, score = [], {k: 0 for k in ("lot", "doc", "backlash", "verdict", "failed", "evidence")}
t0 = time.perf_counter()
for a in answers:
    started = time.perf_counter()
    ex = extract(read_pdf(EVAL / "reports" / a["file"])["pages"])
    f = ex["fields"]
    j = judge_extraction(ex)
    timings[a["case"]] = {
        "seconds": round(time.perf_counter() - started, 4),
        "extractor": ex["extracted_by"],
        "used_llm": ex["cross_check"] is not None,
        "cached": ex.get("cached", False),
        "conflicts": (j.get("cross_check") or {}).get("conflicts", []),
        "aligned": (j.get("cross_check") or {}).get("aligned", []),
    }
    bl = next((c["measured"] for c in j["checks"] if norm(c["name"]) == "백래시"), None)
    failed = sorted(norm(c["name"]) for c in j["failed"])
    ok = {
        "lot": f.get("lot_no") == a["lot_no"],
        "doc": f.get("doc_no") == a["doc_no"],
        "backlash": bl == a["backlash"],
        "verdict": j["verdict"] == a["expected_verdict"],
        "failed": failed == sorted(norm(x) for x in a["failed_items"]),
        "evidence": all(c["grounded"] for c in j["failed"]),
    }
    for k, v in ok.items():
        score[k] += v
    rows.append((a, f, bl, j, ok))
    mark = lambda b: "O" if b else "X"
    print(f"{a['case']} {a['layout']:8} 판정 {j['verdict']:5}(정답 {a['expected_verdict']:5}) "
          f"LOT {mark(ok['lot'])} 문서 {mark(ok['doc'])} 백래시 {mark(ok['backlash'])} 항목 {mark(ok['failed'])} 근거 {mark(ok['evidence'])}")
secs = time.perf_counter() - t0

n = len(answers)
labels = {"lot": "LOT 번호", "doc": "문서 번호", "backlash": "백래시 값", "verdict": "최종 판정",
          "failed": "불합격 항목", "evidence": "불합격 근거 표시"}
print("\n" + " · ".join(f"{labels[k]} {v}/{n}" for k, v in score.items()) + f" · {secs:.1f}초")

by_layout = {}
for a, _, _, _, ok in rows:
    d = by_layout.setdefault(a["layout"], [0, 0])
    d[0] += ok["verdict"]
    d[1] += 1
wrong_safe = sum(1 for a, _, _, j, _ in rows if j["verdict"] == "합격" and a["expected_verdict"] != "합격")
# 운 좋은 정답: 판정은 맞았는데 불합격 항목이나 LOT가 틀림 → 승인자가 보는 근거가 틀림
lucky = [a["case"] for a, _, _, _, ok in rows if ok["verdict"] and not (ok["failed"] and ok["lot"])]

md = [f"# 평가 결과 — {mode}", "", f"{n}건 · {time.strftime('%Y-%m-%d %H:%M')} · {secs:.1f}초", "",
      "| 채점 항목 | 맞음 |", "| --- | --- |"] + [f"| {labels[k]} | {v}/{n} |" for k, v in score.items()]
md += ["", f"**위험한 오답(불합격·판정 불가를 합격이라고 함): {wrong_safe}건**", "",
       f"**운 좋은 정답(판정은 맞지만 불합격 항목·LOT가 틀려 승인자가 보는 근거가 틀림): {len(lucky)}건** {', '.join(lucky)}", "",
       "| 양식 | 최종 판정 맞음 |", "| --- | --- |"] + [f"| {k} | {v[0]}/{v[1]} |" for k, v in by_layout.items()]
md += ["", "| 건 | 양식 | 정답 | AI 판정 | 백래시(추출) | LOT | 메모 |", "| --- | --- | --- | --- | --- | --- | --- |"]
md += [f"| {a['case']} | {a['layout']} | {a['expected_verdict']} | {j['verdict']} | {bl} | {f.get('lot_no') or '-'} | {a['note']} |"
       for a, f, bl, j, ok in rows]
output = Path(os.environ["EVAL_OUTPUT_DIR"]) / SET if os.getenv("EVAL_OUTPUT_DIR") else EVAL
output.mkdir(parents=True, exist_ok=True)
fallbacks = sum(not v["used_llm"] for v in timings.values()) if online else 0
cached = sum(v["cached"] for v in timings.values())
md += ["", f"규칙 대체 {fallbacks}건 · 캐시 {cached}건"]
out = output / f"results_{re.sub(r'[^a-z0-9.]+', '_', method.lower()).strip('_') or 'rules'}.md"
out.write_text("\n".join(md) + "\n", encoding="utf-8")
# 화면(AI 정확도 메뉴)용 JSON
out.with_suffix(".json").write_text(json.dumps({
    "method": mode, "set": SET, "at": time.strftime("%Y-%m-%d %H:%M"), "total": n, "seconds": round(secs, 1),
    "fallbacks": fallbacks, "cached": cached,
    "scores": {labels[k]: v for k, v in score.items()}, "dangerous": wrong_safe, "lucky": lucky,
    "by_layout": {k: {"correct": v[0], "total": v[1]} for k, v in by_layout.items()},
    "cases": [{"case": a["case"], "layout": a["layout"], "expected": a["expected_verdict"], "verdict": j["verdict"],
               "backlash": bl, "lot_no": f.get("lot_no") or None, "note": a["note"], "ok": ok, **timings[a["case"]]}
              for a, f, bl, j, ok in rows],
}, ensure_ascii=False, indent=1), encoding="utf-8")
print(f"위험한 오답: {wrong_safe}건 · 운 좋은 정답: {len(lucky)}건 {' '.join(lucky)} · 저장: {out} · 규칙 대체 {fallbacks} · 캐시 {cached}")
sys.exit(1 if wrong_safe or (strict and (fallbacks or cached)) else 0)  # 엄격 평가에서는 규칙 대체·캐시도 실패
