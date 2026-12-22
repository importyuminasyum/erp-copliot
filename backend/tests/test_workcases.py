"""같은 ERP 세션의 문서 목록, 흐름도, 대화가 일치하는지 HTTP 경로로 확인."""
import json

import pytest
from fastapi.testclient import TestClient

from app import main
from app.agent import workcase_chat
from app.erp import ERPError, ERPPermissionError, ERPSessionExpired
from app.flow.workcase_model import step
from app.flow.workcases import HANDOFF, PAGE_SIZE

DN = "MAT-DN-2026-00003"
SO = "SAL-ORD-2026-00001"
REF = {"team": "영업", "number": DN}


class Documents:
    def __init__(self):
        self.blocked = set()
        self.failure = None
        self.events = []
        self.rows = {
            "Delivery Note": {DN: dict(name=DN, docstatus=1, customer="가상 고객",
                items=[dict(item_code="A", qty=1, uom="Nos", stock_qty=1,
                            serial_no="S-1", against_sales_order=SO)])},
            "Sales Order": {SO: dict(name=SO, docstatus=1, customer="가상 고객", items=[dict(item_code="A")])},
            "Quality Inspection": {"Q1": dict(name="Q1", docstatus=1, status="Accepted", item_code="A",
                readings=[dict(specification="외관", numeric=0, reading_value="양호", status="Accepted")])},
        }

    def get_list(self, kind, filters, fields, limit, start=0):
        self.events.append(("list", kind))
        result = sorted(self.rows[kind])
        for field, op, value in filters:
            assert field == "name"
            result = [n for n in result if (n == value if op == "=" else value.strip("%") in n)]
        return [{"name": n} for n in result[start:start+limit]]

    def get_doc(self, kind, number):
        self.events.append(("read", kind))
        if self.failure:
            raise self.failure
        if number in self.blocked:
            raise ERPPermissionError()
        return self.rows[kind][number]


@pytest.fixture
def scoped(monkeypatch):
    erp = Documents()
    monkeypatch.setattr(main, "get_erp", lambda: erp)
    return TestClient(main.app), erp


def ask(client, question, **scope):
    result = client.post("/agent/chat", json={"mode": "erp", "question": question, **scope})
    assert result.status_code == 200
    return json.loads(result.text.splitlines()[0])


@pytest.mark.parametrize("status,docstatus,pending", [
    ("Pending Approval", 1, True), ("승인 대기", 0, True), ("승인 대기", 2, False), ("Approved", 1, False),
])
def test_approval_is_only_shown_for_explicit_open_workflow(scoped, status, docstatus, pending):
    client, erp = scoped
    erp.rows["Delivery Note"][DN].update(workflow_state=status, docstatus=docstatus)
    data = client.get("/workcases/flow", params=REF).json()
    assert bool(data["steps"][0].get("approval_pending")) is pending


def test_lists_hide_details_that_erp_only_allows_in_search(scoped):
    client, erp = scoped
    erp.rows["Delivery Note"]["HIDDEN"] = {"name": "HIDDEN"}
    erp.blocked.add("HIDDEN")
    response = client.get("/workcases/documents", params={"team":"영업"})
    assert response.json()["numbers"] == [DN]
    assert response.json()["limited"] is True
    assert "HIDDEN" not in response.text
    erp.blocked.add(DN)
    assert client.get("/workcases/documents", params={"team":"영업"}).status_code == 403


def test_paging_and_literal_number(scoped):
    client, erp = scoped
    erp.rows["Delivery Note"] = {f"T-{n:02}": {"name":f"T-{n:02}"} for n in range(PAGE_SIZE+1)}
    url = "/workcases/documents"
    first = client.get(url, params={"team":"영업"}).json()
    assert first["more"] and len(first["numbers"]) == PAGE_SIZE
    last = client.get(url, params={"team":"영업", "offset":PAGE_SIZE}).json()
    assert not last["more"] and len(last["numbers"]) == 1
    assert not set(first["numbers"]) & set(last["numbers"])
    assert client.get(url, params={"team":"영업","q":"T-01"}).json()["numbers"] == ["T-01"]


def test_recheck_access_on_every_question(scoped):
    client, erp = scoped
    assert SO in client.get("/workcases/flow", params=REF).text
    event = ask(client, "출하 고객과 제품은?", workcase=REF)
    assert event["workcase"] == REF and event["case_focus"] == [0,1]
    assert "가상 고객" in event["text"] and SO in event["text"]
    erp.blocked.add(SO)
    for payload in [client.get("/workcases/flow", params=REF).text, ask(client, "수주 연결 확인", workcase=REF)["text"]]:
        assert SO not in payload and DN in payload
    erp.blocked.add(DN)
    assert client.get("/workcases/flow", params=REF).status_code == 403
    event = ask(client, "연결 확인", workcase=REF)
    assert "error" in event and "text" not in event and "가상 고객" not in str(event)
    assert not any(kind == "Batch" for _,kind in erp.events)


def test_explicit_shipment_in_normal_chat_returns_same_scope(scoped):
    client, _ = scoped
    event = ask(client, DN + " 출하 고객 알려줘")
    assert event["workcase"] == REF and SO in event["text"] and "S-1" in event["text"]


def test_dont_mix_other_documents_or_execute_changes(scoped):
    client, erp = scoped
    for q in ["이 전표를 취소해줘", "MAT-DN-2026-00004의 고객은?"]:
        reply = ask(client, q, workcase=REF)
        assert "가상 고객" not in str(reply) and "case_focus" not in reply
    assert "error" in ask(client, "흐름", workcase=REF, lot="R-2411-07")
    assert not erp.events


def test_quality_prompt_contains_actual_verdict(scoped):
    client, _ = scoped
    event = ask(client, "검사 판정과 주의할 항목을 알려줘", workcase={"team":"품질","number":"Q1"})
    assert "ERP 판정 합격" in event["text"] and 0 in event["case_focus"]


@pytest.mark.parametrize("submission, label", [(0, "임시저장"), (2, "취소"), (None, "제출 상태 미확인")])
@pytest.mark.parametrize("question", ["검사 판정과 주의할 항목을 알려줘", "입고 검사 판정은?"])
def test_quality_flow_and_chat_do_not_finalize_unsubmitted_inspections(scoped, submission, label, question):
    client, erp = scoped
    ref = {"team": "품질", "number": "Q1"}
    record = erp.rows["Quality Inspection"]["Q1"]
    record.update(docstatus=submission, status="Accepted")
    if submission == 0:
        record["readings"] = []
    inspection = client.get("/workcases/flow", params=ref).json()["steps"][0]
    answer = ask(client, question, workcase=ref)
    assert 0 in answer["case_focus"] and inspection["facts"][0] in answer["text"]
    for text in [str(inspection), answer["text"]]:
        assert label in text and "합격" not in text
        if submission == 0:
            assert "판정 미확정" in text and "측정 근거 미확인" in text
        else:
            assert "측정 양호" in text


@pytest.mark.parametrize("question, indexes", [
    ("입고 검사 판정은?", [0]), ("입고검사서의 측정값 알려줘", [0]),
    ("입고 전표의 입고 수량은?", [1]), ("자재 LOT 현재 재고는?", [2]),
    ("입고 검사 판정과 입고 수량을 알려줘", [0, 1]),
    ("입고검사 판정과 LOT 재고는?", [0, 2]), ("입고 수량과 재고를 비교해 줘", [1, 2]),
])
def test_quality_questions_use_only_requested_evidence(scoped, question, indexes):
    client, erp = scoped
    erp.rows["Quality Inspection"]["Q1"].update(
        inspection_type="Incoming", reference_type="Purchase Receipt", reference_name="PR-1", batch_no="L1")
    erp.rows["Purchase Receipt"] = {"PR-1": dict(name="PR-1", docstatus=1, items=[
        dict(quality_inspection="Q1", item_code="A", qty=10, uom="Nos", batch_no="L1")])}
    erp.rows["Batch"] = {"L1": dict(name="L1", item="A", batch_qty=8, stock_uom="Nos", disabled=0)}
    reply = ask(client, question, workcase={"team": "품질", "number": "Q1"})
    assert reply["case_focus"] == indexes
    for i, evidence in enumerate(["ERP 판정 합격", "입고 수량 10개", "현재 재고 8개"]):
        assert (evidence in reply["text"]) == (i in indexes)


@pytest.mark.parametrize("team, question, expected", [
    ("설계", "이 품번의 ECN 배포 근거와 적용 여부를 알려줘", [2, 3, 4]),
    ("설계", "도면과 ECN 배포 근거는?", [1, 2, 3, 4]),
    ("생산", "목표 수량과 실제 생산 실적을 비교해 줘", [0, 2]),
    ("생산", "작업 지시의 생산 잔량은?", [0, 2]),
    ("생산", "BOM과 생산 실적은?", [0, 1, 2]),
    ("생산", "착수 당시 ECN과 생산 실적을 보여줘", [0, 2, 3]),
    ("구매", "이 발주서의 입고 수량과 잔량을 알려줘", [0, 1]),
    ("품질", "검사 판정과 주의할 항목을 알려줘", [0, 2]),
    ("영업", "어떤 제품이 어느 고객에게 출하됐어?", [0, 1]),
    ("품질", "누락되거나 확인이 필요한 기록은?", [2]),
    ("품질", "다음에 해야 할 일은?", [0, 1, 2]),
])
def test_department_questions_keep_flow_order_and_match_highlighted_facts(scoped, monkeypatch, team, question, expected):
    client, _ = scoped
    kinds = {
        "설계": ["item", "drawing", "engineering_request", "design_change", "design_change"],
        "생산": ["work_order", "item", "production", "design_change"],
        "구매": ["purchase_order", "receipt"],
        "품질": ["incoming_inspection", "receipt", "lot"],
        "영업": ["delivery", "sales_order"],
    }[team]
    steps = [step(kind, f"단계{i}", facts=[f"근거{i}"], action=f"조치{i}",
                  state="attention" if kind == "lot" else "confirmed") for i, kind in enumerate(kinds)]
    monkeypatch.setattr(workcase_chat, "workflow", lambda *_: {"steps": steps})
    answer = ask(client, question, workcase={"team": team, "number": "TEST1"})
    assert answer["case_focus"] == expected
    for i in range(len(steps)):
        assert (f"근거{i}" in answer["text"]) == (i in expected)
        if i not in expected:
            assert f"조치{i}" not in answer["text"]


def test_confirmed_ecn_keeps_team_handoff_but_unrelated_questions_do_not(scoped, monkeypatch):
    client, _ = scoped
    ref = {"team": "설계", "number": "ITEM1"}
    steps = [step("item", "품번", "ITEM1", action=HANDOFF["설계"]),
             step("design_change", "최신 배포 ECN", "ECN-TEST", facts=["배포 확인"])]
    monkeypatch.setattr(workcase_chat, "workflow", lambda *_: {"steps": steps})
    matched = ask(client, "승인된 ECN의 배포 근거는?", workcase=ref)
    assert matched["case_focus"] == [1] and HANDOFF["설계"] in matched["text"]
    unrelated = ask(client, "출하 고객은?", workcase=ref)
    assert not unrelated["case_focus"] and "다음 할 일" not in unrelated["text"]
    assert "배포 확인" not in unrelated["text"]


@pytest.mark.parametrize("exc,status", [(ERPSessionExpired(),401),(ERPError(),502)])
def test_session_and_erp_errors_are_not_missing_documents(scoped,exc,status):
    client, erp = scoped
    erp.failure = exc
    assert client.get("/workcases/flow", params=REF).status_code == status
    assert client.get("/workcases/documents", params={"team":"영업"}).status_code == status


def test_only_supported_roots(scoped):
    client, erp = scoped
    assert client.get("/workcases/flow", params={"team":"그 외","number":"T"}).status_code == 422
    assert client.get("/workcases/flow", params={"team":"구매","number":""}).status_code == 422
    assert not erp.events
