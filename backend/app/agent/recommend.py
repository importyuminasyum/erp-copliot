"""조치안: 영향 분석 결과에서 '사람이 할 일'을 코드로 만든다.

ERP를 바꾸는 일(LOT 사용 중지)은 변경 요청으로 따로 승인받고,
여기 목록은 담당자에게 알려 주는 권장 조치다. 숫자·대상은 모두 ERP 조회 결과에서 온다.
"""


def recommend(lot: str, item: str, stock_qty, supplier: str, impact: dict,
              failed: list[dict] | None = None) -> list[dict]:
    recs = []
    if stock_qty:
        recs.append({
            "priority": 1, "owner": "자재·품질",
            "what": f"LOT {lot} 남은 재고 {stock_qty:g}개 격리, {supplier or '공급사'}에 교환·반품 요청",
            "why": "사용 중지만으로는 실물이 섞일 수 있음",
        })
    shipped = [r for r in impact["robots"] if r["shipped_to"]]
    unconfirmed = [r for r in impact["robots"] if not r["shipped_to"]]
    for r in shipped:
        recs.append({
            "priority": 1, "owner": "영업·서비스",
            "what": f"{r['shipped_to']}에 제품 {r['serial']} 품질 문제 통보, 현장 점검 일정 협의",
            "why": f"관련 중간품 {', '.join(r['modules'])}에 {item} 사용" if r.get("modules") else f"관련 자재 {item} 사용",
        })
    for r in unconfirmed:
        recs.append({
            "priority": 2, "owner": "생산",
            "what": f"{r['serial']} 출하 전표와 실물 위치 확인 후 필요 시 출하 보류·재검사",
            "why": ("출하 조회 제한 · 출하 여부 확인 불가" if r.get("shipping_status") == "restricted"
                    else "조회된 출하 기록 없음 · 실제 재고 여부 미확인"),
        })
    for m in impact.get("loose_modules", []):
        recs.append({
            "priority": 2, "owner": "생산",
            "what": f"중간품 {m} 사용 보류 (후속 조립 기록 미확인)", "why": f"불합격 자재 {item} 사용",
        })
    checks = ", ".join(dict.fromkeys(c["name"] for c in (failed or []) if c.get("name"))) or "불합격 항목"
    recs.append({
        "priority": 3, "owner": "품질",
        "what": f"{item} 다음 입고부터 {checks} 전수 검사로 강화, 공급사 시정조치 요구",
        "why": "같은 원인의 재발 방지",
    })
    return sorted(recs, key=lambda r: r["priority"])
