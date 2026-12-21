"""업무 흐름 예시 데이터 저장: 백엔드(실제 ERPNext)에서 받은 결과를 화면의 예시 데이터로 저장한다.

    backend/.venv/bin/python scripts/save_flow_mock.py

발표 중 백엔드가 멈춰도 업무 흐름 화면의 두 버튼(끊긴 경우 / 모두 이어진 경우)이 나오게 하기 위함.
dev.sh가 켜져 있어야 한다. 모든 회사·문서·수치는 가상.
"""
import json
import sys
import urllib.request
from pathlib import Path

API = "http://localhost:8001"
LOTS = ["R-2411-07", "R-2412-03"]
OUT = Path(__file__).resolve().parent.parent / "frontend" / "src" / "mock"

for lot in LOTS:
    try:
        with urllib.request.urlopen(f"{API}/batches/{lot}/flow", timeout=60) as r:
            flow = json.load(r)
    except Exception as e:  # noqa: BLE001
        sys.exit(f"{lot}: 백엔드에서 받지 못했어요 ({e}). ./scripts/dev.sh 가 켜져 있나요?")
    flow["_note"] = f"예시 데이터: 백엔드가 없을 때 보여 줌. scripts/save_flow_mock.py 로 실제 ERPNext 결과를 저장"
    path = OUT / f"flow_{lot}.json"
    path.write_text(json.dumps(flow, ensure_ascii=False, indent=1), encoding="utf-8")
    s = flow["summary"]
    print(f"저장 {path.name}: 서류 {s['docs']}건 · 부서 {s['depts']} · 빠진 서류 {s['missing']}")
