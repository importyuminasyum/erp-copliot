"""공통 모델: ERP 이름을 모르는 서류 종류·부서·연결 세기."""

DESIGN = "설계"
PROCESS = "생산기술"
PURCHASE = "구매"
MATERIAL = "자재"
QUALITY = "품질"
PRODUCTION = "생산"
SALES = "영업"
SERVICE = "서비스"
DEPTS = [SALES, DESIGN, PROCESS, PURCHASE, MATERIAL, QUALITY, PRODUCTION, SERVICE]

# 공통 서류 종류 → (쉬운 이름, 부서)
KINDS: dict[str, tuple[str, str]] = {
    "drawing": ("도면", DESIGN),
    "design_change": ("설계 변경 통지", DESIGN),
    "engineering_request": ("설계 변경 요청", SALES),
    "work_standard": ("작업 표준서", PROCESS),
    "material_request": ("구매 요청", PURCHASE),
    "purchase_order": ("발주서", PURCHASE),
    "receipt": ("입고", MATERIAL),
    "inspection_attachment": ("검사 첨부", QUALITY),
    "supplier_cert": ("공급사 성적서", PURCHASE),
    "inspection_standard": ("검사 기준", QUALITY),
    "incoming_inspection": ("입고 검사", QUALITY),
    "recheck_report": ("재검사 성적서", QUALITY),
    "nonconformance": ("부적합 보고", QUALITY),
    "corrective_action": ("시정 조치", QUALITY),
    "change_request": ("변경 요청", QUALITY),
    "work_order": ("작업 지시", PRODUCTION),
    "production": ("생산 실적", PRODUCTION),
    "sales_order": ("수주", SALES),
    "customer_spec": ("고객 요구 사양서", SALES),
    "delivery": ("출하", SALES),
    "customer_claim": ("고객 클레임", SERVICE),
    "maintenance_visit": ("현장 점검", SERVICE),
}

# 단계와 전표별 적용 여부를 확인한 뒤 빠진 연결을 보여 주는 순서
EXPECTED = ["drawing", "material_request", "purchase_order", "receipt", "supplier_cert", "inspection_standard",
            "incoming_inspection", "work_order", "production", "sales_order", "delivery"]

# 연결 방식 → 세기. 강함: ERP가 기록으로 이어 줌. 약함: 사람·AI가 글자를 보고 이어야 함.
VIA = {
    "link": ("링크 칸", "strong"),
    "lot": ("LOT", "strong"),
    "serial": ("시리얼", "strong"),
    "attachment": ("첨부", "strong"),
    "item": ("품목", "strong"),
    "ai": ("AI가 문서에서 읽음", "weak"),
    "text": ("본문 글자", "weak"),
}

# 서류가 어디에 있나
WHERE = {"erp": "ERP 서류", "erp_file": "ERP 첨부 파일", "outside": "ERP 밖 파일", "copilot": "Copilot 기록"}


def doc(kind: str, stage: str, number: str, *, date=None, status=None, where="erp", url=None,
        numbers: list[str] | None = None, note: str | None = None, value: str | None = None) -> dict:
    label, dept = KINDS[kind]
    numbers = numbers or [number]
    return {
        "id": f"{kind}:{numbers[0]}", "kind": kind, "label": label, "dept": dept, "stage": stage,
        "number": number, "numbers": numbers, "count": len(numbers), "date": date, "status": status,
        "where": where, "where_label": WHERE[where], "url": url, "note": note,
        "value": value,  # 핵심 값 (수량·측정값·내용) — 서류를 열지 않아도 보이게
        "place": None,  # ERP 어디에 올라가나 (어댑터가 채움)
    }


def link(source: str, target: str, via: str) -> dict:
    label, strength = VIA[via]
    return {"source": source, "target": target, "via": via, "via_label": label, "strength": strength}


def quantity(rows: list[dict]) -> tuple[float | None, str | None]:
    """같은 단위로 수량을 모두 확인한 행만 합산한다."""
    units = {r.get("uom") for r in rows}
    if len(units) != 1 or any(r.get("qty") is None for r in rows):
        return None, None
    return sum(r["qty"] for r in rows), units.pop()


def display_unit(unit: str | None) -> str:
    return "개" if not unit or unit == "Nos" else unit
