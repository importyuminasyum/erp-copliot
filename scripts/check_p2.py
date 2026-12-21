"""가상 ERP에서 P2 조회 검증. 승인·거절·실행 생성·데이터 초기화 없음."""
import json
import os
from pathlib import Path
from time import monotonic

import httpx

SAMPLES = Path(__file__).resolve().parents[1] / "docs" / "p2-examples"
API = os.getenv("COPILOT_URL", "http://localhost:8001").rstrip("/")
LOT = "R-2411-07"
SECOND = "R-2412-03"
TESTS = [
    ("제품", "RA6-26-0278", LOT),
    ("고객", "세종오토부품(가상)", LOT),
    ("공급사", "한빛정밀(가상)", LOT),
    ("입고", "MAT-PRE-2026-00001", LOT),
    ("검사", "MAT-QA-2026-00001", LOT),
    ("발주서", "PUR-ORD-2026-00001", SECOND),
    ("수주", "SAL-ORD-2026-00001", SECOND),
    ("작업 지시", "MFG-WO-2026-00004", SECOND),
    ("출하", "MAT-DN-2026-00003", SECOND),
    ("재고 이동", "MAT-STE-2026-00011", SECOND),
]


def require(value, message):
    if not value:
        raise RuntimeError(message)


def snapshot(c):
    return [c.get(path).raise_for_status().json() for path in (
        "/change-requests", "/audit-logs", "/batches/" + LOT, "/batches/" + SECOND)]


def ask(c, question, mode):
    r = c.post("/agent/chat", json={"question":question, "mode":mode, "lot":SECOND})
    events = [json.loads(row) for row in r.raise_for_status().iter_lines()]
    require(events[-1].get("done") and not any(event.get("error") for event in events), question)
    return events[-2]


def check(c):
    require(c.get("/auth/mode").raise_for_status().json().get("environment") == "demo", "시연 API에서만 실행하세요.")
    before = snapshot(c)
    for kind, name, expected in TESTS:
        result = c.get("/search", params={"q":name}).raise_for_status().json()
        require(any(i["name"] == name and i["kind"] == kind and i.get("trace") for i in result["items"]), name+" 검색")
        start = monotonic()
        found = c.get("/trace/origins", params={"kind":kind, "name":name}).raise_for_status().json()
        paths = [p for p in found["paths"] if p["lot"] == expected]
        require(paths, name + " LOT 연결")
        p = paths[0]
        if kind == "고객":
            require(p["serial"] == "RA6-26-0278" and p["delivery"] == "MAT-DN-2026-00001", "고객 출하 근거")
        if kind == "제품":
            require(p["layers"] == [["JM3-2428-2","JM3-2428-3","JM3-2428-4"]], "제품 투입품")
        flow = c.get(f"/batches/{expected}/flow").raise_for_status().json()
        require(any(p["document"] in d["numbers"] for d in flow["docs"]), name+" 상세 문서")
        print(f"{kind} → {expected} · {p['document']} · 조회 및 흐름 확인 {monotonic()-start:.2f}초")
    for filename, fields in (("demo-order-difference.csv", {"수량","금액"}), ("demo-receipt-match.csv", set())):
        r = c.post("/agent/compare", files={"file":(filename,(SAMPLES/filename).read_bytes())}).raise_for_status().json()
        require({row["field"] for row in r["checks"] if row["status"] != "일치"} == fields, filename)
        require(r["checks"][-1]["location"] == "6행", "표 원문 위치")
        print(filename, r["counts"])
    po = ask(c,"PUR-ORD-2026-00001 발주 잔량은?", "erp")
    require("미입고 0 Nos" in po["text"] and "MAT-PRE-2026-00023" in po["text"] and not po["lot"], "구매 입고 근거")
    require("미발송" in ask(c, "PUR-ORD-2026-00001 검토 메모 초안", "erp")["text"], "구매 메모")
    require("R-2411-07" in ask(c, "MAT-PRE-2026-00001 입고 내역", "erp")["text"], "입고 LOT")
    require(ask(c, "스캔 문서 인식 방법", "guide")["page"] == "scan", "스캔 안내")
    serial = ask(c, "RA6-26-0278에 들어간 LOT는?", "erp")
    require(serial.get("lot") == LOT and serial.get("node") == "unit:RA6-26-0278", "채팅 역추적")
    require(ask(c, "발주서와 입고의 차이는?", "guide")["guide"]["references"], "공식 참고문서")
    require(ask(c, "거래명세서 대조 방법", "auto")["page"] == "compare", "업무 안내 이동")
    require(before == snapshot(c), "검증 중 변경 요청, 감사 이력 또는 LOT 상태가 변했습니다. 내역을 확인하세요.")
    print("채팅 및 시연 전후 상태 확인 완료")


if __name__ == "__main__":
    with httpx.Client(base_url=API, timeout=30, trust_env=False) as client:
        check(client)
