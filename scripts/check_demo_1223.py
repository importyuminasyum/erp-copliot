"""12월 23일 시연용 읽기 점검. ERP 반영, 요청 생성, 기록 초기화를 하지 않는다."""
import json
import os
import sys
from time import monotonic
from urllib.request import Request, urlopen

API = os.getenv("COPILOT_URL", "http://localhost:8001").rstrip("/")
LOT = "R-2411-07"
QUESTIONS = [
    ("이 LOT의 공급사와 출하 고객을 알려줘", "supplier:한빛정밀(가상)", ["한빛정밀", "세종오토부품"]),
    ("출하 기록이 없는 완제품은?", "unit:RA6-26-0279", ["RA6-26-0279"]),
    ("RA6-26-0278에 들어간 모듈과 출하 고객은?", "unit:RA6-26-0278",
     ["JM3-2428-2", "JM3-2428-3", "JM3-2428-4", "세종오토부품", "MAT-DN-2026-00001"]),
]


def get(path):
    with urlopen(API + path, timeout=15) as response:
        return json.load(response)


def require(ok, message):
    if not ok:
        raise ValueError(message)


def main():
    require(get("/health")["status"] == "ok", "백엔드 상태 확인 필요")
    status = get("/agent/status")
    print("추출 방식", status["extractor"])
    samples = get("/agent/samples")
    for doc in ("QC-2412-003", "QC-2411-009"):
        require(any(s.startswith(doc) for s in samples), f"{doc} 예시 파일 없음")
    pending = [r["id"] for r in get("/change-requests")
               if r["target"] == f"Batch/{LOT}" and r["status"] == "대기"]
    print("기존 승인 대기", pending or "없음", "· 승인 시연은 재생 모드에서 진행")
    for lot in (LOT, "R-2412-03"):
        flow = get(f"/batches/{lot}/flow")
        require(flow["lot"] == lot and flow["docs"] and flow["trace"]["nodes"], f"{lot} 흐름도 누락")
        print(lot, "문서", len(flow["docs"]), "노드", len(flow["trace"]["nodes"]))
        if lot == LOT:
            require(flow["lot_blocked"] is False, "시연 LOT가 사용 중지 상태입니다")
            nodes = {n["id"] for n in flow["trace"]["nodes"]}
            # 화면은 공급사 노드를 입고 단계에서 추가한다.
            for stage in flow["stages"]:
                if stage["id"] == "supplier":
                    nodes.update("supplier:" + name for name in stage["items"])
    for question, target, terms in QUESTIONS:
        start = monotonic()
        data = json.dumps({"question": question, "lot": LOT}).encode()
        req = Request(API + "/agent/chat", data, {"Content-Type": "application/json"})
        with urlopen(req, timeout=30) as response:
            events = [json.loads(line) for line in response if line.strip()]
        require(len(events) >= 2 and events[-1].get("done"), f"답변 미완료 · {question}")
        reply = events[-2]
        require(reply.get("lot") == LOT and reply.get("node") == target and target in nodes
                and reply.get("source", "").startswith("ERPNext")
                and all(term in reply.get("text", "") for term in terms), f"답변 또는 경로 불일치 · {question}")
        print(f"{monotonic() - start:.2f}초 · {question} → {target}")
    require(status["llm"], "로컬 LLM 연결을 확인하세요. 규칙 기반 조회는 정상입니다.")
    print("시연용 데이터와 채팅 경로 점검 통과")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, TypeError) as exc:
        sys.exit(f"점검 중단 · {exc}")
