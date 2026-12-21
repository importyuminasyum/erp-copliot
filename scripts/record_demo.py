"""시연 재생용 녹화: 실제 백엔드로 예시 문서 2건을 돌리고, 승인까지 한 결과를 JSON으로 저장한다.

    bash scripts/dev.sh            # (또는 백엔드만) 켠 상태에서, 깨끗한 데모 상태로
    python erp/seed/reset_demo.py  # LOT를 승인 전 상태로
    python scripts/record_demo.py  # → frontend/src/mock/demo_replay.json

시연 중 ERPNext·백엔드·LLM 중 하나라도 멈추면, 화면 왼쪽 아래 '시연 재생'을 켜면
녹화한 실제 결과를 같은 화면 흐름으로 다시 보여 준다 (ERP는 바뀌지 않음).
녹화에는 토큰·비밀번호가 들어가지 않는다 (승인은 AUTH_MODE=off 로 녹화).
"""
import json
import os
import shutil
import sys
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
API = os.getenv("COPILOT_URL", "http://localhost:8001").rstrip("/")
OUT = ROOT / "frontend" / "src" / "mock" / "demo_replay.json"
PDF_DIR = ROOT / "frontend" / "public" / "demo"
APPROVER = "품질팀장(가상)"


def record_run(c: httpx.Client, sample: str) -> dict:
    t0 = time.monotonic()
    r = c.post(f"{API}/agent/runs", files={"sample": (None, sample)}).json()  # multipart (업로드와 같은 형식)
    if "run_id" not in r:
        sys.exit(f"실행 시작 실패: {r}")
    frames, last = [], None
    while True:
        snap = json.dumps(r, ensure_ascii=False, sort_keys=True)
        if snap != last:  # 바뀐 화면만 저장
            frames.append({"t": int((time.monotonic() - t0) * 1000), "run": r})
            last = snap
        if r.get("status") != "running":
            break
        time.sleep(0.25)
        r = c.get(f"{API}/agent/runs/{r['run_id']}").json()
    if r.get("status") == "error":
        sys.exit(f"실행 오류: {sample}: {r.get('error')}")
    out = {"sample": sample, "frames": frames, "change_request": None, "approved": None}
    cr_id = r.get("change_request_id")
    if cr_id:
        out["change_request"] = next(x for x in c.get(f"{API}/change-requests").json() if x["id"] == cr_id)
        d = c.post(f"{API}/change-requests/{cr_id}/approve", json={"by": APPROVER, "reason": "시연: 영향 범위 확인 후 승인"})
        if d.status_code != 200:
            sys.exit(f"승인 실패 ({d.status_code}) — AUTH_MODE=off 로 백엔드를 켜고 녹화하세요: {d.text[:200]}")
        out["approved"] = {"change_request": d.json(), "run": c.get(f"{API}/agent/runs/{r['run_id']}").json()}
    return out


def main():
    with httpx.Client(timeout=300, trust_env=False) as c:
        status = c.get(f"{API}/agent/status").json()
        if c.get(f"{API}/auth/mode").json().get("mode") != "off":
            sys.exit("AUTH_MODE=off 로 백엔드를 켜고 녹화하세요 (녹화 파일에 로그인 정보가 남지 않게).")
        samples = c.get(f"{API}/agent/samples").json()
        lot = "R-2411-07"
        before = c.get(f"{API}/batches/{lot}/impact").json()
        if before.get("batch", {}).get("disabled"):
            sys.exit(f"{lot}가 이미 사용 중지 상태예요. python erp/seed/reset_demo.py 로 되돌린 뒤 녹화하세요.")
        runs = [record_run(c, s) for s in sorted(samples)]  # 합격 → 불합격(승인) 순
        cr_ids = {r["change_request"]["id"] for r in runs if r["change_request"]}
        data = {
            "recorded_at": time.strftime("%Y-%m-%d %H:%M"),
            "status": status,
            "samples": samples,
            "runs": runs,
            "impact_before": before,
            "impact_after": c.get(f"{API}/batches/{lot}/impact").json(),
            "audit_logs": [a for a in c.get(f"{API}/audit-logs").json()  # 이번 녹화의 변경 요청 것만
                           if (a.get("detail") or {}).get("change_request_id") in cr_ids],
            "eval_results": c.get(f"{API}/eval/results").json(),
            "eval_history": c.get(f"{API}/eval/history").json(),
            "quality": c.get(f"{API}/quality/inspections").json(),  # 승인 후 상태 (재생에서 승인 전으로 되돌려 보여 줌)
        }
    text = json.dumps(data, ensure_ascii=False, indent=1)
    for bad in ("token", "password", "pwd", "api_secret", "Authorization"):
        if f'"{bad}"' in text:
            sys.exit(f"녹화에 '{bad}' 키가 있어 저장하지 않았어요.")
    OUT.write_text(text, encoding="utf-8")
    PDF_DIR.mkdir(parents=True, exist_ok=True)
    for s in data["samples"]:  # 재생 때 원본 문서 보기용
        shutil.copy(ROOT / "backend" / "samples" / s, PDF_DIR / s)
    n = sum(len(r["frames"]) for r in runs)
    print(f"녹화 완료: 문서 {len(runs)}건, 화면 {n}장 → {OUT.relative_to(ROOT)}")
    print("ERP의 LOT가 사용 중지됐어요. 시연 전에 python erp/seed/reset_demo.py 로 되돌리세요.")


if __name__ == "__main__":
    main()
