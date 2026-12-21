"""로컬 시연 설치 확인. Python 표준 라이브러리와 읽기 전용 요청만 사용한다."""
import json
import sys
from urllib.error import URLError
from urllib.request import ProxyHandler, build_opener

client = build_opener(ProxyHandler({}))
api = "http://localhost:8001"


def get(url):
    with client.open(url, timeout=18) as response:
        return response.read()


def verify(label, check, hint):
    try:
        if check():
            print(f"[확인] {label}")
            return True
    except (URLError, OSError, ValueError, TypeError, AttributeError, KeyError):
        pass
    print(f"[점검] {label}  {hint}")
    return False


def flow(lot):
    graph = json.loads(get(f"{api}/batches/{lot}/flow"))
    if graph.get("lot") != lot:
        return False
    kinds = {doc["kind"] for doc in graph["docs"]}
    if lot == "R-2411-07":
        return {"receipt", "supplier_cert", "incoming_inspection"} <= kinds
    return {"design_change", "purchase_order", "production", "delivery"} <= kinds


def main():
    ok = verify("화면 5173", lambda: b'id="root"' in get("http://localhost:5173"),
                "저장본은 5174입니다. 전체 실행 명령을 확인하세요.")
    if not verify("백엔드 8001", lambda: json.loads(get(api + "/health"))["status"] == "ok",
                  "백엔드 실행 로그와 포트를 확인하세요."):
        return 1
    if not verify("로컬 시연 환경", lambda: json.loads(get(api + "/auth/mode"))["environment"] == "demo",
                  "시연 환경을 확인할 수 없어 LOT 조회를 생략합니다."):
        return 1
    print("시연 계정 로그인이 필요한 환경에서는 브라우저에서 확인하세요.")
    for lot, flag in [("R-2411-07", "--docs"), ("R-2412-03", "--full")]:
        if not verify(lot, lambda: flow(lot), f"전용 ERPNext 연결과 {flag} 단계의 실행 기록을 확인하세요."):
            ok = False
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
