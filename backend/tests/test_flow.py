"""업무 흐름: 가짜 ERPNext(실제 추적 리포트 결과 사용)로 어댑터 → 조립 → API까지."""
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import main
from app.flow import erpnext as adapter
from app.flow.builder import build_flow

ROWS = json.loads((Path(__file__).parent / "trace_rows_R-2411-07.json").read_text(encoding="utf-8"))
LOT = "R-2411-07"
SEED_FILES = Path(__file__).resolve().parents[2] / "erp" / "seed" / "files"


class FakeERP:
    """지금 가상 데이터와 같은 모양. extra=True면 --docs 시드(성적서 첨부·부적합·클레임)가 들어간 상태."""
    url = "http://localhost:8080"

    def __init__(self, extra=False, no_nc=False, full=False):
        self.extra, self.no_nc, self.full = extra or full, no_nc, full

    def get_doc(self, doctype, name):
        assert doctype == "Batch" and name == LOT
        return {"name": LOT, "item": "RD-80", "disabled": 0, "batch_qty": 54.0}

    def trace_forward(self, item, lot):
        return ROWS

    def get_file(self, file_url):
        if "ECN-2612-007" in file_url:  # 실제 시드용 가상 PDF (본문에 수주·클레임 번호)
            return (SEED_FILES / "ECN-2612-007_설계변경.pdf").read_bytes()
        raise KeyError(file_url)

    def get_list(self, doctype, filters=None, fields=None, limit=500, parent=None):
        if doctype == "Quality Inspection":
            return [{"name": "MAT-QA-2026-00001", "report_date": "2026-11-14", "status": "Accepted",
                     "reference_type": "Purchase Receipt", "reference_name": "MAT-PRE-2026-00001",
                     "quality_inspection_template": "RD-80 입고 검사 기준(가상)" if self.full else None}]
        if doctype == "File":
            to = filters[0][2]
            if to == "Item":
                return [{"file_name": "DWG-JM3-RevB.pdf", "file_url": "/private/files/DWG.pdf", "attached_to_name": "JM-3"}] if self.full else []
            if to == "BOM":
                return [{"file_name": "ECN-2611-004.pdf", "file_url": "/private/files/ECN.pdf", "attached_to_name": "BOM-JM-3-001"},
                        {"file_name": "ECN-2612-007_설계변경.pdf", "file_url": "/private/files/ECN-2612-007.pdf",
                         "attached_to_name": "BOM-JM-3-001"}] if self.full else []
            if to == "Sales Order":
                return [{"file_name": "SPEC-HG-RA6-2612.pdf", "file_url": "/private/files/SPEC.pdf",
                         "attached_to_name": "SAL-ORD-2026-00001"}] if self.full else []
            return [{"file_name": "QC-2411-009_합격.pdf", "file_url": "/private/files/QC-2411-009.pdf",
                     "attached_to_name": "MAT-QA-2026-00001"}] if self.extra else []
        if doctype == "Material Request Item":
            return [{"parent": "MAT-MR-2026-00001", "qty": 60.0}]
        if doctype == "Sales Order":
            return [{"name": "SAL-ORD-2026-00001", "transaction_date": "2026-11-20"}]
        if doctype == "Quality Inspection Reading":
            return [{"parent": "MAT-QA-2026-00001", "specification": "백래시 (arcmin)", "reading_1": "0.8", "max_value": 1.0}]
        if doctype == "Sales Order Item":
            return [{"parent": "SAL-ORD-2026-00001", "item_code": "RA-6", "qty": 1.0}]
        if doctype == "BOM":
            return [{"name": "BOM-JM-3-001", "item": "JM-3"}, {"name": "BOM-RA-6-001", "item": "RA-6"}]
        if doctype == "Purchase Order Item":
            return [{"parent": "PUR-ORD-2026-00001", "material_request": "MAT-MR-2026-00001", "qty": 60.0}]
        if doctype == "Purchase Order":
            return [{"name": "PUR-ORD-2026-00001", "transaction_date": "2026-11-07"}]
        if doctype == "Material Request":
            return [{"name": "MAT-MR-2026-00001", "transaction_date": "2026-11-05"}]
        if doctype == "Work Order":
            return [{"name": n, "planned_start_date": "2026-11-16",
                     "sales_order": "SAL-ORD-2026-00001" if self.full and n == "MFG-WO-2" else None} for n in filters[0][2]]
        if doctype == "Maintenance Visit Purpose":
            return [{"parent": "MAT-MVS-2026-00001", "serial_no": "RA6-26-0278", "prevdoc_doctype": "Warranty Claim",
                     "prevdoc_docname": "SER-WRN-2026-00002"}] if self.full else []
        if doctype == "Maintenance Visit":
            return [{"name": "MAT-MVS-2026-00001", "mntc_date": "2026-12-06", "completion_status": "Fully Completed"}]
        if doctype == "Quality Action Resolution":
            return [{"parent": "QA-ACT-00001", "problem": "NC-0001 감속기 백래시"}] if self.full and "NC-0001" in filters[0][2] else []
        if doctype == "Quality Action":
            return [{"name": "QA-ACT-00001", "date": "2026-12-04", "status": "Open"}]
        if doctype == "Purchase Receipt Item":
            return [{"parent": "MAT-PRE-2026-00001", "purchase_order": "PUR-ORD-2026-00001" if self.full else None, "qty": 60.0}]
        if doctype == "Purchase Receipt":
            return [{"name": "MAT-PRE-2026-00001", "posting_date": "2026-11-14", "supplier": "한빛정밀(가상)",
                     "docstatus": 1}]
        if doctype == "Stock Entry":
            names = filters[0][2]
            return [{"name": n, "posting_date": "2026-11-17", "work_order": ("MFG-WO-1" if n <= "MAT-STE-2026-00006" else "MFG-WO-2")
                     if self.full else None} for n in names]
        if doctype == "Delivery Note":
            return [{"name": "MAT-DN-2026-00001", "posting_date": "2026-11-28", "customer": "세종오토부품(가상)"}]
        if doctype == "Delivery Note Item":
            return [{"parent": "MAT-DN-2026-00001", "against_sales_order": "SAL-ORD-2026-00001" if self.full else None}]
        if doctype == "Warranty Claim":
            return [{"name": "SER-WRN-2026-00002" if self.full else "SER-WRN-2026-00001", "complaint_date": "2026-12-05",
                     "serial_no": "RA6-26-0278",
                     "customer": "세종오토부품(가상)", "status": "Open"}] if self.extra else []
        if doctype == "Non Conformance":
            if self.no_nc:
                raise KeyError(doctype)  # 이 ERP·사이트에 없는 서류 종류
            key = filters[0][2].strip("%")
            return [{"name": "NC-0001", "creation": "2026-12-03", "status": "Open",
                     "subject": f"{LOT} 감속기 백래시 재검사 불합격"}] if self.extra and key == LOT else []
        raise AssertionError(f"예상 못 한 조회: {doctype}")


CR = {"id": 1, "run_id": "abc", "target": f"Batch/{LOT}", "status": "대기", "title": f"LOT {LOT} 사용 중지",
      "created_at": "2026-12-16T07:34:54",
      "evidence": {"document": {"file": "QC-2412-003_재검사_불합격.pdf", "doc_no": "QC-2412-003",
                                "inspected_at": "2026-12-02"}}}


def kinds(flow):
    return {d["kind"]: d for d in flow["docs"]}


def test_flow_without_receipts_or_production():
    flow = build_flow({"lot": {"id": LOT}})
    assert flow["received_qty"] is None and flow["stock_qty"] is None
    assert flow["outputs"] == []


def test_recheck_evidence_and_serial_trace():
    facts = adapter.collect(FakeERP(extra=True), LOT)
    check = {"grounded": True, "pass": False, "reason": "백래시 1.4 arcmin — 기준 1 이하 → 불합격"}
    ev = {**CR["evidence"], "failed_checks": [check]}
    request = {**CR, "kind": "lot_block", "evidence": ev}
    flow = build_flow(facts, [request, {**request, "id": 2}])
    report = kinds(flow)["recheck_report"]
    assert report["status"] == "불합격" and report["value"] == check["reason"]
    assert kinds(flow)["incoming_inspection"]["status"] == "합격"
    assert kinds(flow)["customer_claim"]["serial"] == "RA6-26-0278"
    assert flow["trace"]["edges"] == facts["impact"]["edges"]
    assert {n["id"] for n in flow["trace"]["nodes"]} >= {row["id"] for row in flow["outputs"]}
    for changes in ({"status": "거절"}, {"target": "Batch/other"},
                    {"evidence": {**ev, "document": {"item_code": "other"}}},
                    {"evidence": {**ev, "cross_check": {"agree": False}}},
                    {"evidence": {**ev, "failed_checks": [{**check, "grounded": False}]}}):
        report = kinds(build_flow(facts, [{**request, **changes}]))["recheck_report"]
        assert report["status"] is None and report["value"] is None


def test_current_virtual_data():
    flow = build_flow(adapter.collect(FakeERP(), LOT), [CR])
    k = kinds(flow)
    # 물건 흐름: 공급사 → LOT → 관절 모듈 6 → 로봇 2 → 고객
    assert [s["id"] for s in flow["stages"]] == ["supplier", "material", "level1", "level2", "customer"]
    assert len(flow["stages"][2]["items"]) == 6 and len(flow["stages"][3]["items"]) == 2
    assert flow["stages"][4]["items"] == ["세종오토부품(가상)"]
    assert flow["received_qty"] == 60 and flow["stock_qty"] == 54
    outputs = {row["serial"]: row for row in flow["outputs"]}
    assert set(outputs) == {"RA6-26-0278", "RA6-26-0279"}
    assert outputs["RA6-26-0278"]["delivery"] == "MAT-DN-2026-00001"
    assert outputs["RA6-26-0278"]["customer"] == "세종오토부품(가상)"
    assert outputs["RA6-26-0279"]["delivery"] is None
    assert outputs["RA6-26-0279"]["customer"] is None
    # 서류: 생산은 단계마다 한 장으로 묶음 (모듈 6건, 로봇 2건)
    prods = [d for d in flow["docs"] if d["kind"] == "production"]
    assert sorted(d["count"] for d in prods) == [2, 6]
    assert k["delivery"]["number"] == "MAT-DN-2026-00001" and "RA6-26-0278" in k["delivery"]["note"]
    assert k["recheck_report"]["where"] == "outside" and k["change_request"]["status"] == "대기"
    # 빠진 서류: 위쪽 서류(발주·작업 지시·수주) 링크 칸이 비어 있고, 성적서 첨부가 없음
    assert [m["kind"] for m in flow["missing"]] == ["drawing", "material_request", "purchase_order", "supplier_cert",
                                                   "inspection_standard", "work_order", "sales_order"]
    assert "발주서 칸이 비어" in next(m["why"] for m in flow["missing"] if m["kind"] == "purchase_order")
    # 연결: 입고 → 검사(링크), 입고 → 모듈 생산(LOT), 모듈 → 로봇 생산(시리얼), 로봇 → 출하(시리얼), 재검사 → LOT(AI)
    vias = {(l["source"].split(":")[0], l["target"].split(":")[0], l["via"]) for l in flow["links"]}
    assert ("receipt", "incoming_inspection", "link") in vias
    assert ("receipt", "production", "lot") in vias
    assert ("production", "production", "serial") in vias
    assert ("production", "delivery", "serial") in vias
    assert ("recheck_report", "stage", "ai") in vias
    assert flow["summary"]["weak"] == 1
    # 핵심 값·ERP 위치·단계 날짜와 수량 흐름
    assert k["receipt"]["value"] == "RD-80 60개 입고" and k["receipt"]["place"] == "재고 › 입고"
    assert k["incoming_inspection"]["value"] == "백래시 (arcmin) 0.8 / 기준 1 이하"
    assert k["incoming_inspection"]["date"] == "2026-11-14"  # 검사 서류 날짜가 아니라 입고일
    st = {s["id"]: s for s in flow["stages"]}
    assert st["material"]["detail"] == "RD-80 · 입고 60개 → 재고 54개"
    assert st["material"]["date"] == "2026-11-14" and st["level1"]["gap_days"] == 3 and st["customer"]["gap_days"] == 11
    # 원본 주소는 어댑터가 ERP 주소로 만든다
    assert k["receipt"]["url"] == "http://localhost:8080/app/purchase-receipt/MAT-PRE-2026-00001"


def test_with_docs_seed():
    flow = build_flow(adapter.collect(FakeERP(extra=True), LOT), [CR])
    k = kinds(flow)
    assert k["supplier_cert"]["where"] == "erp_file"
    assert k["customer_claim"]["note"].startswith("RA6-26-0278")
    assert [m["kind"] for m in flow["missing"]] == ["drawing", "material_request", "purchase_order",
                                                   "inspection_standard", "work_order", "sales_order"]
    vias = {(l["source"].split(":")[0], l["target"].split(":")[0], l["via"]) for l in flow["links"]}
    assert ("supplier_cert", "incoming_inspection", "attachment") in vias
    assert ("delivery", "customer_claim", "serial") in vias
    assert ("stage", "nonconformance", "text") in vias
    assert flow["summary"]["weak"] == 2 and flow["summary"]["depts"] == 6  # 설계 서류는 아직 없음


def test_missing_doctype_is_reported_not_crashing():
    facts = adapter.collect(FakeERP(no_nc=True), LOT)
    assert facts["unsupported"] == ["nonconformance"] and facts["nonconformances"] == []


@pytest.mark.parametrize("hidden", ["parent", "specification", "reading_1"])
def test_partial_inspection_reading_keeps_flow(monkeypatch, hidden):
    class LimitedERP(FakeERP):
        def get_list(self, doctype, **kwargs):
            rows = super().get_list(doctype, **kwargs)
            if doctype == "Quality Inspection Reading":
                rows[0].pop(hidden)
            return rows

    monkeypatch.setattr(main, "get_erp", lambda: LimitedERP(extra=True))
    response = TestClient(main.app).get(f"/batches/{LOT}/flow")
    assert response.status_code == 200
    flow = response.json()
    docs = kinds(flow)
    assert docs["incoming_inspection"]["status"] == "합격"
    assert docs["incoming_inspection"]["value"] is None
    assert {"receipt", "supplier_cert", "delivery"} <= docs.keys()
    assert "incoming_inspection" in {r["kind"] for r in flow["unavailable"]}
    assert "incoming_inspection" not in {r["kind"] for r in flow["missing"]}


def test_unavailable_is_not_missing():
    facts = adapter.collect(FakeERP(), LOT)
    facts["unsupported"] = ["supplier_cert"]
    flow = build_flow(facts)
    assert flow["unavailable"] == [{"kind": "supplier_cert", "label": "공급사 성적서"}]
    assert "supplier_cert" not in [m["kind"] for m in flow["missing"]]
    assert flow["summary"]["missing"] == 6


def test_api(monkeypatch):
    monkeypatch.setattr(main, "get_erp", lambda: FakeERP(extra=True))
    r = TestClient(main.app).get(f"/batches/{LOT}/flow")
    assert r.status_code == 200
    body = r.json()
    assert body["erp"] == "ERPNext" and body["lot"] == LOT
    # 본문 언급은 약한 연결이므로 확정된 검사 결과와 구분한다.
    assert body["actions"] == []


def test_rejected_inspection_actions(monkeypatch):
    erp = FakeERP()
    facts = adapter.collect(erp, LOT)
    facts["inspections"][0]["result"] = "불합격"
    monkeypatch.setattr(main, "get_erp", lambda: erp)
    monkeypatch.setattr(adapter, "collect", lambda *_: facts)
    body = TestClient(main.app).get(f"/batches/{LOT}/flow").json()
    assert [a["owner"] for a in body["actions"]] == ["자재·품질", "영업·서비스", "생산", "품질"]
    assert "백래시" not in body["actions"][-1]["what"]  # 검사 항목은 아직 모름


def test_fully_linked_lot():
    """모든 부서 서류가 링크로 이어진 LOT: 빠진 서류 없음, 7개 부서, 약한 연결은 ERP에 칸이 없는 곳뿐."""
    facts = adapter.collect(FakeERP(full=True), LOT)
    ecn = next(f for f in facts["design_files"] if f["name"].startswith("ECN-2612-007"))
    assert ecn["lots"] == ["R-2412-03"]  # 실제 PDF 본문에서 읽은 LOT
    # 다른 LOT 전용 문서는 빠진다
    assert not any(d["number"].startswith("ECN-2612-007") for d in build_flow(facts, [CR])["docs"])
    ecn["lots"] = [LOT]  # 이 테스트의 가짜 LOT 전용 문서였다고 치고 연결을 확인
    flow = build_flow(facts, [CR])
    k = kinds(flow)
    assert flow["missing"] == []
    assert flow["summary"]["depts"] == 7
    assert {d["dept"] for d in flow["docs"]} == {"설계","생산","영업","서비스","구매","자재","품질"}
    assert {"material_request", "purchase_order", "inspection_standard", "work_order", "sales_order",
            "maintenance_visit", "corrective_action", "drawing", "design_change"} <= set(k)
    vias = {(l["source"].split(":")[0], l["target"].split(":")[0], l["via"]) for l in flow["links"]}
    assert ("material_request", "purchase_order", "link") in vias
    assert k["material_request"]["value"] == "RD-80 60개 요청" and k["sales_order"]["date"] == "2026-11-20"
    assert ("purchase_order", "receipt", "link") in vias
    assert ("inspection_standard", "incoming_inspection", "link") in vias
    assert ("work_order", "production", "link") in vias
    assert ("sales_order", "delivery", "link") in vias
    assert ("customer_claim", "maintenance_visit", "link") in vias
    assert ("nonconformance", "corrective_action", "text") in vias  # ERPNext 시정 조치엔 부적합 칸이 없음
    assert ("drawing", "production", "item") in vias and k["drawing"]["stage"] == "level1"
    # 영업 → 생산: 작업 지시의 수주 칸 (강함) / 영업 → 설계: 사양서는 수주 첨부(강함), 설계 변경은 본문 글자(약함)
    assert ("sales_order", "work_order", "link") in vias
    assert ("customer_spec", "sales_order", "attachment") in vias
    assert ("sales_order", "design_change", "text") in vias
    assert ("customer_claim", "design_change", "text") in vias
    weak = sorted(l["via"] for l in flow["links"] if l["strength"] == "weak")
    assert weak == ["ai", "text", "text", "text", "text"]
