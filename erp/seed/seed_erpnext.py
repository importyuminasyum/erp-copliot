"""ERPNext에 가상 회사(ETA 로보틱스) 시연 데이터를 넣는다.

실행 전: ERPNext 설치 마법사 완료, .env에 ERP_URL / ERP_USER / ERP_PASSWORD 설정.
    python erp/seed/seed_erpnext.py            # 기본 시연 데이터
    python erp/seed/seed_erpnext.py --extra    # (선택) 비교용 정상 LOT R-2411-08 추가
    python erp/seed/seed_erpnext.py --history  # (선택) 6개월 입고 검사 이력 (품질 이력 화면용)
    python erp/seed/seed_erpnext.py --docs     # (선택) 업무 흐름 화면용: 성적서 첨부·부적합 보고·고객 클레임
    python erp/seed/seed_erpnext.py --full     # (선택) 모든 부서 서류가 링크로 이어진 새 LOT R-2412-03
    python erp/seed/seed_erpnext.py --fix      # --full 첫 버전(생산 한 번에 3개)을 1개씩으로 다시 기록

이미 있는 항목은 건너뛰므로 여러 번 실행해도 됩니다.
모든 회사·공급사·고객·수치는 가상입니다.
"""
import os
import sys

import requests

try:
    from dotenv import load_dotenv

    if os.getenv("PYTHON_DOTENV_DISABLED") != "1":
        load_dotenv()
except ImportError:
    pass

ERP_URL = os.environ.get("ERP_URL", "http://localhost:8080").rstrip("/")
ERP_USER = os.environ.get("ERP_USER", "Administrator")
ERP_PASSWORD = os.environ.get("ERP_PASSWORD")
if not ERP_PASSWORD:
    sys.exit("ERP_PASSWORD 환경 변수를 설정하세요 (.env)")

COMPANY_ABBR = "ETA"
STORES = f"Stores - {COMPANY_ABBR}"
FINISHED = f"Finished Goods - {COMPANY_ABBR}"

s = requests.Session()
s.trust_env = False  # localhost 접속에 프록시를 쓰지 않음


def login() -> None:
    r = s.post(f"{ERP_URL}/api/method/login", data={"usr": ERP_USER, "pwd": ERP_PASSWORD})
    r.raise_for_status()


def exists(doctype: str, name: str) -> bool:
    return s.get(f"{ERP_URL}/api/resource/{doctype}/{name}").status_code == 200


def insert(doctype: str, data: dict, submit: bool = False, name: str | None = None) -> str | None:
    """문서를 만든다. name을 주면 이미 있을 때 건너뛴다."""
    if name and exists(doctype, name):
        print(f"skip {doctype} {name}")
        return name
    r = s.post(f"{ERP_URL}/api/resource/{doctype}", json=data)
    if r.status_code != 200:
        print(f"ERROR {doctype}: {r.json().get('exception', r.text)[:300]}")
        return None
    doc_name = r.json()["data"]["name"]
    if submit:
        r = s.put(f"{ERP_URL}/api/resource/{doctype}/{doc_name}", json={"docstatus": 1})
        if r.status_code != 200:
            print(f"ERROR submit {doctype} {doc_name}: {r.json().get('exception', r.text)[:300]}")
            return None
    print(f"ok   {doctype} {doc_name}")
    return doc_name


def settings() -> None:
    # LOT·시리얼 추적 켜기 (기본값은 꺼짐)
    s.put(
        f"{ERP_URL}/api/resource/Stock Settings/Stock Settings",
        json={"enable_serial_and_batch_no_for_item": 1},
    ).raise_for_status()


def masters() -> None:
    insert("Supplier", {"supplier_name": "한빛정밀(가상)", "supplier_group": "Raw Material"}, name="한빛정밀(가상)")
    insert("Supplier", {"supplier_name": "서진모션(가상)", "supplier_group": "Raw Material"}, name="서진모션(가상)")
    insert("Customer", {"customer_name": "세종오토부품(가상)", "customer_type": "Company"}, name="세종오토부품(가상)")

    items = [
        ("RD-80", "RD-80 감속기", "Raw Material", 412000, {"has_batch_no": 1, "inspection_required_before_purchase": 1}),
        ("RD-80B", "RD-80B 감속기 (대체품)", "Raw Material", 438000, {"has_batch_no": 1}),
        ("SV-400", "SV-400 서보모터", "Raw Material", 640000, {"has_serial_no": 1}),
        ("EN-17", "EN-17 엔코더", "Raw Material", 58000, {}),
        ("JM-3", "JM-3 관절 모듈", "Sub Assemblies", 0, {"has_serial_no": 1}),
        ("RA-6", "RA-6 6축 로봇암", "Products", 0, {"has_serial_no": 1}),
    ]
    for code, name, group, rate, extra in items:
        insert(
            "Item",
            {"item_code": code, "item_name": name, "item_group": group, "stock_uom": "Nos",
             "is_stock_item": 1, "valuation_rate": rate, **extra},
            name=code,
        )

    if not exists("BOM", "BOM-JM-3-001"):
        insert("BOM", {"item": "JM-3", "quantity": 1, "items": [
            {"item_code": "RD-80", "qty": 1}, {"item_code": "SV-400", "qty": 1}, {"item_code": "EN-17", "qty": 1}]},
            submit=True)
    if not exists("BOM", "BOM-RA-6-001"):
        insert("BOM", {"item": "RA-6", "quantity": 1, "items": [{"item_code": "JM-3", "qty": 3}]}, submit=True)

    insert("Batch", {"batch_id": "R-2411-07", "item": "RD-80"}, name="R-2411-07")
    insert("Quality Inspection Parameter", {"parameter": "백래시 (arcmin)"}, name="백래시 (arcmin)")


def transactions() -> None:
    """입고 → 관절 모듈 생산 → 로봇 생산 → 출하. 여러 번 실행하면 중복으로 쌓이므로 한 번만."""
    already = s.get(f"{ERP_URL}/api/resource/Purchase Receipt",
                    params={"filters": '[["docstatus","=",1]]', "limit_page_length": 1}).json()["data"]
    if already:
        print("skip transactions (이미 입고 기록이 있음. 새로 넣으려면 새 사이트에서 실행)")
        return

    # 감속기 LOT 입고 (11/14) + 입고 품질검사 합격 (공급사 출하 성적서 QC-2411-009 기준)
    # 불합격은 시드에 넣지 않는다: 시연에서 AI가 재검사 성적서를 읽고, 사람이 승인하면 그때 기록된다.
    # RD-80은 "입고 전 검사 필요"라서 순서가 중요: 입고 초안 → 품질검사 제출 → 입고 제출
    pr = insert("Purchase Receipt", {
        "supplier": "한빛정밀(가상)", "posting_date": "2026-11-14", "set_posting_time": 1,
        "items": [{"item_code": "RD-80", "qty": 60, "rate": 412000, "warehouse": STORES,
                   "use_serial_batch_fields": 1, "batch_no": "R-2411-07"}]})
    if pr:
        qi = insert("Quality Inspection", {
            "inspection_type": "Incoming", "reference_type": "Purchase Receipt", "reference_name": pr,
            "item_code": "RD-80", "batch_no": "R-2411-07", "sample_size": 5, "inspected_by": ERP_USER,
            "manual_inspection": 1, "status": "Accepted",
            "remarks": "공급사 출하 성적서 QC-2411-009: 백래시 0.8 arcmin (기준 1.0 이하). 가상 데이터",
            "readings": [{"specification": "백래시 (arcmin)", "numeric": 1, "max_value": 1.0,
                          "reading_1": "0.8", "manual_inspection": 1, "status": "Accepted"}]}, submit=True)
        r = s.put(f"{ERP_URL}/api/resource/Purchase Receipt/{pr}", json={"docstatus": 1})
        if r.status_code == 200:
            print(f"ok   submit Purchase Receipt {pr} (품질검사 {qi})")
        else:
            print(f"ERROR submit Purchase Receipt {pr}: {r.json().get('exception', r.text)[:300]}")

    # 서보모터·엔코더 입고
    servos = [f"SV-26-{i:04d}" for i in range(1, 7)]
    insert("Purchase Receipt", {
        "supplier": "서진모션(가상)", "posting_date": "2026-11-14", "set_posting_time": 1,
        "items": [
            {"item_code": "SV-400", "qty": 6, "rate": 640000, "warehouse": STORES,
             "use_serial_batch_fields": 1, "serial_no": "\n".join(servos)},
            {"item_code": "EN-17", "qty": 6, "rate": 58000, "warehouse": STORES}]}, submit=True)

    # 관절 모듈 6개 생산: 각각 감속기 LOT R-2411-07에서 1개 사용
    modules = []
    for i in range(6):
        module = f"JM3-24{28 + i // 3}-{i % 3 + 2}"
        modules.append(module)
        insert("Stock Entry", {
            "stock_entry_type": "Manufacture", "posting_date": "2026-11-17", "set_posting_time": 1,
            "from_bom": 0, "fg_completed_qty": 1, "items": [
                {"item_code": "RD-80", "qty": 1, "s_warehouse": STORES, "use_serial_batch_fields": 1, "batch_no": "R-2411-07"},
                {"item_code": "SV-400", "qty": 1, "s_warehouse": STORES, "use_serial_batch_fields": 1, "serial_no": servos[i]},
                {"item_code": "EN-17", "qty": 1, "s_warehouse": STORES},
                {"item_code": "JM-3", "qty": 1, "t_warehouse": STORES, "is_finished_item": 1,
                 "use_serial_batch_fields": 1, "serial_no": module}]}, submit=True)

    # 로봇 2대 생산: 각각 관절 모듈 3개
    for k, robot in enumerate(["RA6-26-0278", "RA6-26-0279"]):
        insert("Stock Entry", {
            "stock_entry_type": "Manufacture", "posting_date": "2026-11-25", "set_posting_time": 1,
            "from_bom": 0, "fg_completed_qty": 1, "items": [
                {"item_code": "JM-3", "qty": 3, "s_warehouse": STORES, "use_serial_batch_fields": 1,
                 "serial_no": "\n".join(modules[k * 3:k * 3 + 3])},
                {"item_code": "RA-6", "qty": 1, "t_warehouse": FINISHED, "is_finished_item": 1,
                 "use_serial_batch_fields": 1, "serial_no": robot}]}, submit=True)

    # 로봇 1대 출하
    insert("Delivery Note", {
        "customer": "세종오토부품(가상)", "posting_date": "2026-11-28", "set_posting_time": 1,
        "items": [{"item_code": "RA-6", "qty": 1, "rate": 25000000, "warehouse": FINISHED,
                   "use_serial_batch_fields": 1, "serial_no": "RA6-26-0278"}]}, submit=True)


def extra() -> None:
    """(선택) 비교용 정상 LOT: R-2411-08 → 관절 모듈 3개 → 로봇 RA6-26-0280 → 한강정밀기계(가상).

    화면에서 '영향 있는 LOT'와 '영향 없는 LOT'를 나란히 보여 주기 위한 데이터. 기본 시연 데이터가 먼저 있어야 함.
    """
    if exists("Serial No", "RA6-26-0280"):
        print("skip extra (이미 R-2411-08 데이터가 있음)")
        return
    if not exists("Serial No", "RA6-26-0279"):
        sys.exit("기본 시연 데이터를 먼저 넣으세요 (--extra 없이 실행)")
    insert("Customer", {"customer_name": "한강정밀기계(가상)", "customer_type": "Company"}, name="한강정밀기계(가상)")
    insert("Batch", {"batch_id": "R-2411-08", "item": "RD-80"}, name="R-2411-08")

    pr = insert("Purchase Receipt", {
        "supplier": "한빛정밀(가상)", "posting_date": "2026-11-20", "set_posting_time": 1,
        "items": [{"item_code": "RD-80", "qty": 60, "rate": 412000, "warehouse": STORES,
                   "use_serial_batch_fields": 1, "batch_no": "R-2411-08"}]})
    if pr:
        insert("Quality Inspection", {
            "inspection_type": "Incoming", "reference_type": "Purchase Receipt", "reference_name": pr,
            "item_code": "RD-80", "batch_no": "R-2411-08", "sample_size": 5, "inspected_by": ERP_USER,
            "manual_inspection": 1, "status": "Accepted",
            "remarks": "공급사 출하 성적서 QC-2411-014: 백래시 0.7 arcmin (기준 1.0 이하). 가상 데이터",
            "readings": [{"specification": "백래시 (arcmin)", "numeric": 1, "max_value": 1.0,
                          "reading_1": "0.7", "manual_inspection": 1, "status": "Accepted"}]}, submit=True)
        s.put(f"{ERP_URL}/api/resource/Purchase Receipt/{pr}", json={"docstatus": 1}).raise_for_status()
        print(f"ok   submit Purchase Receipt {pr}")

    servos = [f"SV-26-{i:04d}" for i in range(7, 10)]
    insert("Purchase Receipt", {
        "supplier": "서진모션(가상)", "posting_date": "2026-11-20", "set_posting_time": 1,
        "items": [
            {"item_code": "SV-400", "qty": 3, "rate": 640000, "warehouse": STORES,
             "use_serial_batch_fields": 1, "serial_no": "\n".join(servos)},
            {"item_code": "EN-17", "qty": 3, "rate": 58000, "warehouse": STORES}]}, submit=True)

    modules = [f"JM3-2448-{i}" for i in range(1, 4)]
    for module, servo in zip(modules, servos):
        insert("Stock Entry", {
            "stock_entry_type": "Manufacture", "posting_date": "2026-11-22", "set_posting_time": 1,
            "from_bom": 0, "fg_completed_qty": 1, "items": [
                {"item_code": "RD-80", "qty": 1, "s_warehouse": STORES, "use_serial_batch_fields": 1, "batch_no": "R-2411-08"},
                {"item_code": "SV-400", "qty": 1, "s_warehouse": STORES, "use_serial_batch_fields": 1, "serial_no": servo},
                {"item_code": "EN-17", "qty": 1, "s_warehouse": STORES},
                {"item_code": "JM-3", "qty": 1, "t_warehouse": STORES, "is_finished_item": 1,
                 "use_serial_batch_fields": 1, "serial_no": module}]}, submit=True)

    insert("Stock Entry", {
        "stock_entry_type": "Manufacture", "posting_date": "2026-11-26", "set_posting_time": 1,
        "from_bom": 0, "fg_completed_qty": 1, "items": [
            {"item_code": "JM-3", "qty": 3, "s_warehouse": STORES, "use_serial_batch_fields": 1,
             "serial_no": "\n".join(modules)},
            {"item_code": "RA-6", "qty": 1, "t_warehouse": FINISHED, "is_finished_item": 1,
             "use_serial_batch_fields": 1, "serial_no": "RA6-26-0280"}]}, submit=True)
    insert("Delivery Note", {
        "customer": "한강정밀기계(가상)", "posting_date": "2026-11-29", "set_posting_time": 1,
        "items": [{"item_code": "RA-6", "qty": 1, "rate": 25000000, "warehouse": FINISHED,
                   "use_serial_batch_fields": 1, "serial_no": "RA6-26-0280"}]}, submit=True)


# 6개월(2026-06~10) 입고 검사 이력. 공급사 3곳, 품목 3개. 모든 수치는 가상.
# 한빛정밀 RD-80: 백래시가 조금씩 오르다 9·10월에 입고 불합격 → 11월 R-2411-07 재검사 불합격(시연)으로 이어지는 흐름.
# 대한감속 RD-80B: 안정적. 서진모션 EN-17: 8월 1건 불합격.
# 입고 검사 불합격 LOT는 입고하지 않는다(입고 문서는 초안으로 보류, LOT는 사용 중지).
HISTORY = [  # (날짜, 공급사, 품목, LOT, 검사 항목, 측정값, 상한)
    ("2026-06-05", "한빛정밀(가상)", "RD-80", "R-2606-01", "백래시 (arcmin)", 0.62, 1.0),
    ("2026-06-12", "대한감속(가상)", "RD-80B", "B-2606-01", "백래시 (arcmin)", 0.55, 1.0),
    ("2026-06-19", "한빛정밀(가상)", "RD-80", "R-2606-02", "백래시 (arcmin)", 0.66, 1.0),
    ("2026-06-24", "서진모션(가상)", "EN-17", "E-2606-01", "신호 오차 (%)", 0.31, 0.5),
    ("2026-07-03", "한빛정밀(가상)", "RD-80", "R-2607-01", "백래시 (arcmin)", 0.68, 1.0),
    ("2026-07-10", "대한감속(가상)", "RD-80B", "B-2607-01", "백래시 (arcmin)", 0.58, 1.0),
    ("2026-07-17", "한빛정밀(가상)", "RD-80", "R-2607-02", "백래시 (arcmin)", 0.74, 1.0),
    ("2026-07-24", "서진모션(가상)", "EN-17", "E-2607-01", "신호 오차 (%)", 0.28, 0.5),
    ("2026-08-04", "한빛정밀(가상)", "RD-80", "R-2608-01", "백래시 (arcmin)", 0.79, 1.0),
    ("2026-08-11", "대한감속(가상)", "RD-80B", "B-2608-01", "백래시 (arcmin)", 0.57, 1.0),
    ("2026-08-18", "한빛정밀(가상)", "RD-80", "R-2608-02", "백래시 (arcmin)", 0.83, 1.0),
    ("2026-08-25", "서진모션(가상)", "EN-17", "E-2608-01", "신호 오차 (%)", 0.62, 0.5),
    ("2026-09-02", "한빛정밀(가상)", "RD-80", "R-2609-01", "백래시 (arcmin)", 0.88, 1.0),
    ("2026-09-09", "대한감속(가상)", "RD-80B", "B-2609-01", "백래시 (arcmin)", 0.6, 1.0),
    ("2026-09-16", "한빛정밀(가상)", "RD-80", "R-2609-02", "백래시 (arcmin)", 1.08, 1.0),
    ("2026-09-23", "서진모션(가상)", "EN-17", "E-2609-01", "신호 오차 (%)", 0.33, 0.5),
    ("2026-10-06", "한빛정밀(가상)", "RD-80", "R-2610-01", "백래시 (arcmin)", 0.91, 1.0),
    ("2026-10-13", "대한감속(가상)", "RD-80B", "B-2610-01", "백래시 (arcmin)", 0.56, 1.0),
    ("2026-10-20", "한빛정밀(가상)", "RD-80", "R-2610-02", "백래시 (arcmin)", 1.12, 1.0),
    ("2026-10-27", "서진모션(가상)", "EN-17", "E-2610-01", "신호 오차 (%)", 0.29, 0.5),
]


def history() -> None:
    """(선택) 품질 이력 화면용 6개월 입고 검사 기록. 여러 번 실행해도 한 번만 들어감."""
    insert("Supplier", {"supplier_name": "대한감속(가상)", "supplier_group": "Raw Material"}, name="대한감속(가상)")
    insert("Quality Inspection Parameter", {"parameter": "신호 오차 (%)"}, name="신호 오차 (%)")
    for code in ("RD-80B", "EN-17"):  # 입고 전 검사 필요 (RD-80은 기본 시드에서 이미 켜짐)
        s.put(f"{ERP_URL}/api/resource/Item/{code}", json={"inspection_required_before_purchase": 1}).raise_for_status()
    rates = {"RD-80": 412000, "RD-80B": 438000, "EN-17": 58000}
    # 다시 실행해도 한 번만: 검사 기록의 메모('입고 검사 <LOT>:')로 이미 넣은 줄을 찾는다
    done = {(q.get("remarks") or "").split(":")[0].replace("입고 검사 ", "") for q in s.get(
        f"{ERP_URL}/api/resource/Quality Inspection", params={
            "fields": '["remarks"]', "filters": '[["docstatus","=",1]]', "limit_page_length": 1000}).json()["data"]}
    for date, supplier, item, lot, spec, value, limit in HISTORY:
        if lot in done:
            print(f"skip {lot} (입고 검사 있음)")
            continue
        use_batch = item != "EN-17"  # EN-17은 기존 입고가 있어 LOT 관리를 켤 수 없음 → 메모에만 LOT 표기
        if use_batch:
            insert("Batch", {"batch_id": lot, "item": item, "manufacturing_date": date}, name=lot)
        row = {"item_code": item, "qty": 60 if item.startswith("RD") else 30, "rate": rates[item], "warehouse": STORES}
        if use_batch:
            row.update({"use_serial_batch_fields": 1, "batch_no": lot})
        pr = insert("Purchase Receipt", {"supplier": supplier, "posting_date": date, "set_posting_time": 1, "items": [row]})
        if not pr:
            continue
        ok = value <= limit
        st = "Accepted" if ok else "Rejected"
        insert("Quality Inspection", {
            "inspection_type": "Incoming", "reference_type": "Purchase Receipt", "reference_name": pr,
            "item_code": item, **({"batch_no": lot} if use_batch else {}), "sample_size": 5,
            "report_date": date, "inspected_by": ERP_USER, "manual_inspection": 1, "status": st,
            "remarks": f"입고 검사 {lot}: {spec} {value} (상한 {limit}) → {'합격' if ok else '불합격, 입고 보류·반품'}. 가상 데이터",
            "readings": [{"specification": spec, "numeric": 1, "max_value": limit, "reading_1": str(value),
                          "manual_inspection": 1, "status": st}]}, submit=True)
        if ok:
            r = s.put(f"{ERP_URL}/api/resource/Purchase Receipt/{pr}", json={"docstatus": 1})
            print(("ok   submit" if r.status_code == 200 else "ERROR submit") + f" Purchase Receipt {pr}")
        elif use_batch:  # 불합격: 입고하지 않고 초안으로 보류, LOT는 사용 중지
            s.put(f"{ERP_URL}/api/resource/Batch/{lot}", json={"disabled": 1})
            print(f"ok   {lot} 입고 불합격 → 입고 보류, LOT 사용 중지")


def docs() -> None:
    """(선택) 업무 흐름 화면용 서류. 이미 제출된 서류는 건드리지 않고 더하기만 한다.

    먼저 check_doctypes.py로 서류 종류가 있는지 확인. 여러 번 실행해도 중복으로 만들지 않는다.
    """
    from pathlib import Path

    lot = "R-2411-07"
    qis = s.get(f"{ERP_URL}/api/resource/Quality Inspection", params={
        "filters": f'[["batch_no","=","{lot}"],["docstatus","=",1]]', "fields": '["name"]'}).json()["data"]
    if not qis:
        print(f"ERROR {lot} 입고 검사가 없어요 — 기본 시드를 먼저 실행하세요")
        return
    qi = qis[0]["name"]

    # 1) 공급사 출하 성적서 PDF → 입고 검사에 첨부 (ERP 첨부 파일)
    pdf = Path(__file__).resolve().parents[2] / "backend" / "samples" / "QC-2411-009_합격.pdf"
    attached = s.get(f"{ERP_URL}/api/resource/File", params={
        "filters": f'[["attached_to_doctype","=","Quality Inspection"],["attached_to_name","=","{qi}"]]',
        "fields": '["name"]'}).json()["data"]
    if attached:
        print(f"skip 첨부 {qi}")
    else:
        r = s.post(f"{ERP_URL}/api/method/upload_file", data={
            "doctype": "Quality Inspection", "docname": qi, "is_private": 1},
            files={"file": (pdf.name, pdf.read_bytes(), "application/pdf")})
        print(f"ok   첨부 {pdf.name} → {qi}" if r.status_code == 200 else f"ERROR 첨부: {r.text[:300]}")

    # 2) 부적합 보고 — ERPNext 부적합 서류에는 LOT 칸이 없어 제목·본문에만 적힌다 (약한 연결)
    proc = "입고 검사 절차(가상)"
    insert("Quality Procedure", {"quality_procedure_name": proc}, name=proc)
    ncs = s.get(f"{ERP_URL}/api/resource/Non Conformance", params={
        "filters": f'[["subject","like","%{lot}%"]]', "fields": '["name"]'}).json().get("data", [])
    if ncs:
        print(f"skip Non Conformance {ncs[0]['name']}")
    else:
        insert("Non Conformance", {
            "subject": f"{lot} 감속기 백래시 재검사 불합격 (가상)", "procedure": proc, "status": "Open",
            "details": "공급사 재검사 성적서 QC-2412-003: 백래시 1.4 arcmin (기준 1.0 이하). 가상 데이터"})

    # 3) 고객 클레임 — 이미 출하된 로봇 시리얼로 이어진다 (강한 연결)
    robot = "RA6-26-0278"
    wcs = s.get(f"{ERP_URL}/api/resource/Warranty Claim", params={
        "filters": f'[["serial_no","=","{robot}"]]', "fields": '["name"]'}).json().get("data", [])
    if wcs:
        print(f"skip Warranty Claim {wcs[0]['name']}")
    else:
        company = s.get(f"{ERP_URL}/api/resource/Company", params={"fields": '["name"]'}).json()["data"][0]["name"]
        insert("Warranty Claim", {
            "company": company, "customer": "세종오토부품(가상)", "serial_no": robot, "item_code": "RA-6", "status": "Open",
            "complaint_date": "2026-12-05", "complaint": "3축 관절 진동·소음 (가상)"})


FULL_LOT = "R-2412-03"
FILES = __import__("pathlib").Path(__file__).resolve().parent / "files"


def _get(doctype: str, filters: list, fields: list[str]) -> list[dict]:
    import json
    r = s.get(f"{ERP_URL}/api/resource/{doctype}", params={"filters": json.dumps(filters), "fields": json.dumps(fields)})
    return r.json().get("data", []) if r.status_code == 200 else []


def _child(doctype: str, name: str, table: str = "items") -> str:
    """제출한 서류의 첫 번째 줄 id (다음 서류의 '어느 줄에서 왔나' 링크용)."""
    return s.get(f"{ERP_URL}/api/resource/{doctype}/{name}").json()["data"][table][0]["name"]


def _attach(doctype: str, name: str, file: str) -> None:
    if _get("File", [["attached_to_doctype", "=", doctype], ["attached_to_name", "=", name], ["file_name", "=", file]], ["name"]):
        print(f"skip 첨부 {file}")
        return
    pdf = FILES / file
    r = s.post(f"{ERP_URL}/api/method/upload_file", data={"doctype": doctype, "docname": name, "is_private": 1},
               files={"file": (pdf.name, pdf.read_bytes(), "application/pdf")})
    print(f"ok   첨부 {file} → {doctype} {name}" if r.status_code == 200 else f"ERROR 첨부 {file}: {r.text[:300]}")


def _ensure(doctype: str, filters: list, data: dict, submit: bool = True) -> str | None:
    """이미 있으면 재사용(초안이면 제출만), 없으면 새로 만든다 → 중간에 실패해도 다시 실행하면 이어서 진행."""
    rows = _get(doctype, filters + [["docstatus", "!=", 2]], ["name", "docstatus"])
    if not rows:
        return insert(doctype, data, submit=submit)
    name = rows[0]["name"]
    if submit and rows[0]["docstatus"] == 0:
        r = s.put(f"{ERP_URL}/api/resource/{doctype}/{name}", json={"docstatus": 1})
        if r.status_code != 200:
            print(f"ERROR submit {doctype} {name}: {r.json().get('exception', r.text)[:300]}")
            return None
        print(f"ok   submit {doctype} {name} (초안이던 것)")
    else:
        print(f"skip {doctype} {name}")
    return name


def full() -> None:
    """(선택) 모든 부서 서류가 링크 칸으로 이어진 새 LOT. 기존 시연 데이터(R-2411-07)는 건드리지 않는다.

    설계(도면·설계 변경) → 구매 요청 → 발주 → 입고 + 검사 기준·입고 검사·공급사 성적서 → 작업 지시 → 생산
    → 수주 → 출하 → 고객 클레임 → 현장 점검 → 부적합 보고 → 시정 조치. 모든 회사·수치는 가상.
    단계마다 이미 만든 서류를 찾아 재사용하므로 여러 번 실행해도 된다.
    """
    company = _get("Company", [], ["name"])[0]["name"]
    proc = "입고 검사 절차(가상)"
    tmpl = "RD-80 입고 검사 기준(가상)"
    customer = "한강정밀기계(가상)"
    engineer = "서비스엔지니어(가상)"
    hanbit, seojin = "한빛정밀(가상)", "서진모션(가상)"
    insert("Customer", {"customer_name": customer, "customer_type": "Company"}, name=customer)
    insert("Sales Person", {"sales_person_name": engineer, "parent_sales_person": "Sales Team", "is_group": 0}, name=engineer)
    insert("Quality Procedure", {"quality_procedure_name": proc}, name=proc)
    insert("Quality Inspection Template", {"quality_inspection_template_name": tmpl, "item_quality_inspection_parameter": [
        {"specification": "백래시 (arcmin)", "numeric": 1, "max_value": 1.0}]}, name=tmpl)

    # 설계·생산기술: 품목·BOM 첨부
    _attach("Item", "JM-3", "DWG-JM3-RevB_관절모듈_도면.pdf")
    _attach("BOM", "BOM-JM-3-001", "ECN-2611-004_설계변경.pdf")

    # 구매·자재: 구매 요청 → 발주
    mr = _ensure("Material Request", [["material_request_type", "=", "Purchase"], ["transaction_date", "=", "2026-12-01"]], {
        "material_request_type": "Purchase", "company": company, "transaction_date": "2026-12-01", "schedule_date": "2026-12-04",
        "items": [{"item_code": "RD-80", "qty": 30, "schedule_date": "2026-12-04", "warehouse": STORES}]})
    if not mr:
        return
    po = _ensure("Purchase Order", [["supplier", "=", hanbit], ["transaction_date", "=", "2026-12-02"]], {
        "supplier": hanbit, "company": company, "transaction_date": "2026-12-02", "schedule_date": "2026-12-04",
        "items": [{"item_code": "RD-80", "qty": 30, "rate": 412000, "schedule_date": "2026-12-04", "warehouse": STORES,
                   "material_request": mr, "material_request_item": _child("Material Request", mr)}]})
    if not po:
        return
    insert("Batch", {"batch_id": FULL_LOT, "item": "RD-80"}, name=FULL_LOT)

    # 입고 초안 → 입고 검사(검사 기준) 제출 + 공급사 성적서 첨부 → 입고 제출
    pr = _ensure("Purchase Receipt", [["supplier", "=", hanbit], ["posting_date", "=", "2026-12-04"]], {
        "supplier": hanbit, "posting_date": "2026-12-04", "set_posting_time": 1,
        "items": [{"item_code": "RD-80", "qty": 30, "rate": 412000, "warehouse": STORES, "use_serial_batch_fields": 1,
                   "batch_no": FULL_LOT, "purchase_order": po, "purchase_order_item": _child("Purchase Order", po)}]},
        submit=False)
    if not pr:
        return
    qi = _ensure("Quality Inspection", [["batch_no", "=", FULL_LOT]], {
        "inspection_type": "Incoming", "reference_type": "Purchase Receipt", "reference_name": pr, "item_code": "RD-80",
        "batch_no": FULL_LOT, "sample_size": 5, "inspected_by": ERP_USER, "manual_inspection": 1, "status": "Accepted",
        "quality_inspection_template": tmpl,
        "remarks": "공급사 출하 성적서 QC-2412-011: 백래시 0.7 arcmin (기준 1.0 이하). 가상 데이터",
        "readings": [{"specification": "백래시 (arcmin)", "numeric": 1, "max_value": 1.0, "reading_1": "0.7",
                      "manual_inspection": 1, "status": "Accepted"}]})
    if qi:
        _attach("Quality Inspection", qi, "QC-2412-011_합격.pdf")
    if not _ensure("Purchase Receipt", [["name", "=", pr]], {}):
        return
    servos = [f"SV-26-{i:04d}" for i in range(101, 104)]
    # 서보모터·엔코더 입고: EN-17은 --history 이후 '입고 전 검사 필수' → 초안 → 엔코더 입고 검사 → 제출
    pr2 = _ensure("Purchase Receipt", [["supplier", "=", seojin], ["posting_date", "=", "2026-12-04"]], {
        "supplier": seojin, "posting_date": "2026-12-04", "set_posting_time": 1, "items": [
            {"item_code": "SV-400", "qty": 3, "rate": 640000, "warehouse": STORES, "use_serial_batch_fields": 1,
             "serial_no": "\n".join(servos)},
            {"item_code": "EN-17", "qty": 3, "rate": 58000, "warehouse": STORES}]}, submit=False)
    if not pr2:
        return
    insert("Quality Inspection Parameter", {"parameter": "신호 오차 (%)"}, name="신호 오차 (%)")
    for code, spec, value, limit in (("EN-17", "신호 오차 (%)", "0.3", 0.5),):
        _ensure("Quality Inspection", [["reference_name", "=", pr2], ["item_code", "=", code]], {
            "inspection_type": "Incoming", "reference_type": "Purchase Receipt", "reference_name": pr2,
            "item_code": code, "sample_size": 3, "inspected_by": ERP_USER, "manual_inspection": 1, "status": "Accepted",
            "remarks": f"엔코더 입고 검사(가상): {spec} {value} (기준 {limit} 이하)",
            "readings": [{"specification": spec, "numeric": 1, "max_value": limit, "reading_1": value,
                          "manual_inspection": 1, "status": "Accepted"}]})
    if not _ensure("Purchase Receipt", [["name", "=", pr2]], {}):
        return

    # 영업: 수주 (+ 고객 요구 사양서) — 주문 생산이라 작업 지시보다 먼저
    so = _ensure("Sales Order", [["customer", "=", customer], ["transaction_date", "=", "2026-12-05"]], {
        "customer": customer, "company": company, "order_type": "Sales", "transaction_date": "2026-12-05",
        "delivery_date": "2026-12-12", "items": [{"item_code": "RA-6", "qty": 1, "rate": 25000000,
                                                  "delivery_date": "2026-12-12", "warehouse": FINISHED}]})
    if not so:
        return
    _attach("Sales Order", so, "SPEC-HG-RA6-2612_고객요구사양서.pdf")

    # 생산: 작업 지시 → 생산 실적 (로봇 작업 지시에만 수주 번호). 추적 리포트가 시리얼을 따라가도록 1개씩 기록
    modules = [f"JM3-2450-{i}" for i in range(1, 4)]
    robot = "RA6-26-0301"
    wo1 = _ensure("Work Order", [["production_item", "=", "JM-3"], ["planned_start_date", "=", "2026-12-07 09:00:00"]], {
        "company": company, "production_item": "JM-3", "bom_no": "BOM-JM-3-001", "qty": 3,  # 수주엔 로봇만 → 모듈엔 수주 칸 불가
        "planned_start_date": "2026-12-07 09:00:00", "source_warehouse": STORES, "wip_warehouse": STORES,
        "fg_warehouse": STORES, "skip_transfer": 1})
    if not wo1:
        return
    done = _get("Stock Entry", [["work_order", "=", wo1], ["docstatus", "=", 1]], ["name"])
    for i, (module, servo) in enumerate(zip(modules, servos)):
        if i < len(done):
            print(f"skip Stock Entry {done[i]['name']} ({module})")
            continue
        if not insert("Stock Entry", {
                "stock_entry_type": "Manufacture", "work_order": wo1, "posting_date": "2026-12-08", "set_posting_time": 1,
                "from_bom": 0, "fg_completed_qty": 1, "items": [
                    {"item_code": "RD-80", "qty": 1, "s_warehouse": STORES, "use_serial_batch_fields": 1, "batch_no": FULL_LOT},
                    {"item_code": "SV-400", "qty": 1, "s_warehouse": STORES, "use_serial_batch_fields": 1, "serial_no": servo},
                    {"item_code": "EN-17", "qty": 1, "s_warehouse": STORES},
                    {"item_code": "JM-3", "qty": 1, "t_warehouse": STORES, "is_finished_item": 1,
                     "use_serial_batch_fields": 1, "serial_no": module}]}, submit=True):
            return
    wo2 = _ensure("Work Order", [["production_item", "=", "RA-6"], ["planned_start_date", "=", "2026-12-09 09:00:00"]], {
        "company": company, "production_item": "RA-6", "bom_no": "BOM-RA-6-001", "qty": 1, "sales_order": so,
        "planned_start_date": "2026-12-09 09:00:00", "source_warehouse": STORES, "wip_warehouse": STORES,
        "fg_warehouse": FINISHED, "skip_transfer": 1})
    if not wo2:
        return
    if not _ensure("Stock Entry", [["work_order", "=", wo2]], {
            "stock_entry_type": "Manufacture", "work_order": wo2, "posting_date": "2026-12-10", "set_posting_time": 1,
            "from_bom": 0, "fg_completed_qty": 1, "items": [
                {"item_code": "JM-3", "qty": 3, "s_warehouse": STORES, "use_serial_batch_fields": 1,
                 "serial_no": "\n".join(modules)},
                {"item_code": "RA-6", "qty": 1, "t_warehouse": FINISHED, "is_finished_item": 1, "use_serial_batch_fields": 1,
                 "serial_no": robot}]}):
        return

    # 영업·서비스: 출하 → 고객 클레임 → 현장 점검
    if not _ensure("Delivery Note", [["customer", "=", customer], ["posting_date", "=", "2026-12-12"]], {
            "customer": customer, "posting_date": "2026-12-12", "set_posting_time": 1, "items": [
                {"item_code": "RA-6", "qty": 1, "rate": 25000000, "warehouse": FINISHED, "use_serial_batch_fields": 1,
                 "serial_no": robot, "against_sales_order": so, "so_detail": _child("Sales Order", so)}]}):
        return
    claim = _ensure("Warranty Claim", [["serial_no", "=", robot]], {
        "company": company, "customer": customer, "serial_no": robot, "item_code": "RA-6", "status": "Open",
        "complaint_date": "2026-12-15", "complaint": "운전 중 3축 관절 소음 (가상)"}, submit=False)
    if claim:
        _ensure("Maintenance Visit", [["customer", "=", customer], ["mntc_date", "=", "2026-12-16"]], {
            "company": company, "customer": customer, "mntc_date": "2026-12-16", "maintenance_type": "Breakdown",
            "completion_status": "Fully Completed", "purposes": [
                {"item_code": "RA-6", "serial_no": robot, "service_person": engineer,
                 "work_done": "3축 감속기 그리스 보충, 소음 해소 확인 (가상)",
                 "prevdoc_doctype": "Warranty Claim", "prevdoc_docname": claim}]})

    # 품질: 부적합 보고 → 시정 조치 (ERPNext 시정 조치엔 부적합 칸이 없어 해결 내용에 번호를 적는다)
    nc = _ensure("Non Conformance", [["subject", "like", f"%{FULL_LOT}%"]], {
        "subject": f"{FULL_LOT} 감속기 그리스 도포 부족 ({robot} 현장 점검, 가상)", "procedure": proc, "status": "Open",
        "details": "현장 점검에서 3축 감속기 그리스 부족 확인. 가상 데이터"}, submit=False)
    if nc:
        _ensure("Quality Action", [["procedure", "=", proc], ["date", "=", "2026-12-17"]], {
            "corrective_preventive": "Corrective", "procedure": proc, "status": "Open", "date": "2026-12-17",
            "resolutions": [{"problem": f"{nc} 감속기 그리스 도포 부족",
                             "resolution": "공급사 도포 공정 점검 요청, 입고 검사에 그리스량 확인 추가 (가상)"}]},
            submit=False)
    # 설계: 클레임 → 설계 변경 (설계 쪽엔 연결 칸이 없어 통지서 본문에 수주·클레임 번호를 적는다)
    _attach("BOM", "BOM-JM-3-001", "ECN-2612-007_설계변경.pdf")
    check_trace(FULL_LOT)


def fix() -> None:
    """--full 첫 버전이 관절 모듈 3개를 생산 서류 하나에 기록 → ERPNext 추적 리포트가 시리얼을 못 따라감.
    그 출하·생산·작업 지시(수주 번호 없는 것)만 취소하고 full()로 1개씩 다시 기록한다. 취소는 삭제가 아님."""
    wos = _get("Work Order", [["production_item", "in", ["JM-3", "RA-6"]], ["docstatus", "=", 1], ["sales_order", "is", "not set"],
                              ["planned_start_date", "in", ["2026-12-07 09:00:00", "2026-12-09 09:00:00"]]],
               ["name", "production_item"])
    by_item = {w["production_item"]: w["name"] for w in wos}
    bad = _get("Stock Entry", [["work_order", "=", by_item.get("JM-3", "-")], ["docstatus", "=", 1],
                               ["fg_completed_qty", "=", 3]], ["name"])
    if not bad:
        print("skip 고칠 것 없음 (이미 1개씩 기록됨)")
        return full()
    order = [("Delivery Note", d["name"]) for d in _get("Delivery Note", [
        ["customer", "=", "한강정밀기계(가상)"], ["posting_date", "=", "2026-12-12"], ["docstatus", "=", 1]], ["name"])]
    for item in ("RA-6", "JM-3"):
        if item in by_item:
            order += [("Stock Entry", e["name"]) for e in _get("Stock Entry", [
                ["work_order", "=", by_item[item]], ["docstatus", "=", 1]], ["name"])]
    order += [("Work Order", by_item[i]) for i in ("RA-6", "JM-3") if i in by_item]
    for doctype, name in order:
        r = s.post(f"{ERP_URL}/api/method/frappe.client.cancel", json={"doctype": doctype, "name": name})
        if r.status_code != 200:
            print(f"ERROR 취소 {doctype} {name}: {r.text[:300]}")
            return
        print(f"ok   취소 {doctype} {name}")
    full()


def check_trace(batch: str = "R-2411-07") -> None:
    """LOT 정방향 추적 결과 요약."""
    r = s.post(f"{ERP_URL}/api/method/frappe.desk.query_report.run", json={
        "report_name": "Serial No and Batch Traceability",
        "filters": {"item_code": "RD-80", "batches": [batch], "traceability_direction": "Forward"}})
    rows = [x for x in r.json()["message"]["result"] if isinstance(x, dict) and x.get("item_code")]
    modules = {x["serial_no"] for x in rows if x["item_code"] == "JM-3"}
    robots = {x["serial_no"] for x in rows if x["item_code"] == "RA-6"}
    customers = {x["customer"] for x in rows if x.get("customer")}
    print(f"추적 {batch}: 관절 모듈 {len(modules)}개, 로봇 {sorted(robots)}, 출하 고객 {sorted(customers)}")


if __name__ == "__main__":
    login()
    if "--fix" in sys.argv:
        fix()
    elif "--full" in sys.argv:
        full()
    elif "--docs" in sys.argv:
        docs()
    elif "--history" in sys.argv:
        history()
    elif "--extra" in sys.argv:
        extra()
        check_trace("R-2411-08")
    else:
        settings()
        masters()
        transactions()
        check_trace()
