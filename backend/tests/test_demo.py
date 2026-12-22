"""시연 흐름의 실제 PDF·그래프·임시 DB를 사용하고 ERP 호출만 대체한다."""
import httpx
import pytest
from fastapi.testclient import TestClient

from app import main
from app.agent import graph
from app.db import ChangeRequest, SessionLocal
from app.flow import erpnext

LOT = "R-2411-07"
SAMPLE = "QC-2412-003_재검사_불합격.pdf"


class DemoERP:
    def __init__(self):
        self.item = "RD-80"
        self.events = []

    def get_doc(self, kind, name):
        assert (kind, name) == ("Batch", LOT)
        self.events.append("lookup")
        return {"name": LOT, "item": self.item, "disabled": 0, "batch_qty": 54}

    def trace_forward(self, item, lot):
        self.events.append("trace")
        return []

    def set_batch_disabled(self, lot, disabled):
        assert lot == LOT and disabled
        self.events.append("block")
        return {"disabled": True}

    def add_comment(self, kind, name, text):
        assert (kind, name) == ("Batch", LOT)
        self.events.append("comment")
        return {"name": "C1"}


@pytest.fixture
def demo(monkeypatch):
    erp = DemoERP()
    monkeypatch.setattr(main, "get_erp", lambda: erp)
    monkeypatch.setattr(graph, "get_erp", lambda: erp)
    monkeypatch.setattr(main.auth, "MODE", "off")
    monkeypatch.setattr(erpnext, "collect", lambda *_: {
        "lot": {"id": LOT, "item_code": erp.item, "qty": 54},
        "inspections": [{"number": "QA1", "result": "합격"}],
        "receipts": [], "impact": {"nodes": [], "edges": [], "summary": {}},
    })
    yield TestClient(main.app), erp
    with SessionLocal() as db:
        db.query(ChangeRequest).filter_by(target=f"Batch/{LOT}").delete()
        db.commit()


def run(client):
    r = client.post("/agent/runs", data={"sample": SAMPLE, "wait": "true"})
    assert r.status_code == 200, r.text
    return r.json()


@pytest.mark.parametrize("issue", ["품목 불일치", "lot_no", "doc_no", "item_code", "판정 충돌", "부분 일치", "추출 충돌"])
def test_hold_without_proposal(demo, monkeypatch, issue):
    client, erp = demo
    extract = graph.extract

    def altered(pages):
        ex = extract(pages)
        if issue == "품목 불일치":
            erp.item = "RD-80B"
        elif issue == "부분 일치":
            ex["evidence"]["item_code"]["quote"] = "품목 RD-80B"
        elif issue == "추출 충돌":
            ex["cross_check"] = {"rules": {**ex["fields"], "item_code": "RD-80B"},
                                 "rules_evidence": ex["evidence"]}
        elif issue == "판정 충돌":
            ex["fields"]["doc_overall"] = "합격"
        else:
            ex["evidence"][issue] = None
        return ex

    monkeypatch.setattr(graph, "extract", altered)
    result = run(client)
    assert result["outcome"] == "사람 확인 필요"
    assert not result["waiting_for_approval"] and "change_request_id" not in result
    assert "trace" not in erp.events
    with SessionLocal() as db:
        assert not db.query(ChangeRequest).filter_by(run_id=result["run_id"]).count()


@pytest.mark.parametrize("decision", ["approve", "reject"])
def test_approval_and_flow(demo, decision):
    client, erp = demo
    flow = f"/batches/{LOT}/flow"
    assert not client.get(flow).json()["actions"]
    result = run(client)
    assert result["waiting_for_approval"] and erp.events == ["lookup", "trace"]
    assert "백래시" in client.get(flow).json()["actions"][-1]["what"]
    route = f"/change-requests/{result['change_request_id']}/{decision}"
    payload = {"by": "테스트", "reason": "시연 검증"}
    response = client.post(route, json=payload)
    assert response.status_code == 200, response.text
    approved = decision == "approve"
    assert response.json()["status"] == ("승인·반영" if approved else "거절")
    assert client.post(route, json=payload).status_code == 409
    assert erp.events == ["lookup", "trace"] + (["lookup", "trace", "block", "comment"] if approved else [])
    assert bool(client.get(flow).json()["actions"]) == approved


@pytest.mark.parametrize("cause", ["changed", "timeout"])
def test_approval_rechecks_current_item(demo, cause, monkeypatch):
    client, erp = demo
    result = run(client)
    if cause == "timeout":
        def timeout(*_):
            erp.events.append("lookup")
            raise httpx.ReadTimeout("ERP timeout")
        monkeypatch.setattr(erp, "get_doc", timeout)
    else:
        erp.item = "RD-80B"
        assert not client.get(f"/batches/{LOT}/flow").json()["actions"]
    cid = result["change_request_id"]
    cr = client.post(f"/change-requests/{cid}/approve", json={"by": "테스트"}).json()
    assert cr["status"] == "반영 실패"
    assert all(not r["ok"] and "승인 시점" in r["detail"] for r in cr["erp_result"])
    assert erp.events == ["lookup", "trace", "lookup"]
    assert not client.get(f"/batches/{LOT}/flow").json()["actions"]
    audit = client.get("/audit-logs").json()
    assert any(a["action"] == "ERP 반영 실패" and a["detail"]["change_request_id"] == cid for a in audit)


def test_mixed_units_conflict_stops_before_erp(demo, monkeypatch):
    from pathlib import Path
    from app.agent import llm

    client, erp = demo
    pdf = Path(__file__).resolve().parents[2] / "eval/holdout2/reports/G05.pdf"
    monkeypatch.setenv("LLM_CACHE", "0")
    monkeypatch.setattr(llm, "available", lambda: True)
    monkeypatch.setattr(llm, "chat_json", lambda *_: {
        "lot_no": "R-2412-34", "doc_no": "QC-2412-064", "item_code": "RD-80", "doc_overall": "",
        "measurements": [{"name": "백래시", "spec": "1.0 이하", "measured": "54",
                          "unit": "arcsec", "doc_verdict": ""}],
    })
    result = client.post("/agent/runs", files={"file": (pdf.name, pdf.read_bytes())},
                         data={"wait": "true"}).json()
    assert result["outcome"] == "사람 확인 필요"
    assert result["judgment"]["cross_check"]["agree"] is False
    assert not erp.events and not result["waiting_for_approval"] and "change_request_id" not in result



def test_duplicate_pending_keeps_original_approval(demo):
    client, erp = demo
    first, second = run(client), run(client)
    cid = first["change_request_id"]
    assert second["existing_request_id"] == cid
    assert not second["waiting_for_approval"] and "change_request_id" not in second
    assert "block" not in erp.events
    with SessionLocal() as db:
        assert db.query(ChangeRequest).filter_by(target=f"Batch/{LOT}", status="대기").count() == 1
    assert client.post(f"/change-requests/{cid}/reject", json={"by": "검토자", "reason": "재검사"}).is_success
    assert run(client)["waiting_for_approval"]


def test_already_blocked_lot_stops_second_write(demo, monkeypatch):
    client, erp = demo
    cid = run(client)["change_request_id"]
    monkeypatch.setattr(erp, "get_doc", lambda *_: {"name": LOT, "item": "RD-80", "disabled": 1})
    result = client.post(f"/change-requests/{cid}/approve", json={"by": "검토자"}).json()
    assert result["status"] == "반영 실패"
    assert "block" not in erp.events and "comment" not in erp.events


def test_resubmit_after_approval_and_legacy_duplicate(demo):
    client, erp = demo
    cid = run(client)["change_request_id"]
    # 기존 버전에서 중복 생성된 대기 요청을 재현한다.
    with SessionLocal() as db:
        first = db.get(ChangeRequest, cid)
        other = ChangeRequest(run_id="legacy", kind=first.kind, target=first.target, title=first.title,
                              summary=first.summary, evidence=first.evidence, actions=first.actions)
        db.add(other)
        db.commit()
        other_id = other.id
    payload = {"by": "검토자"}
    assert client.post(f"/change-requests/{cid}/approve", json=payload).json()["status"] == "승인·반영"
    assert client.post(f"/change-requests/{other_id}/approve", json=payload).status_code == 409
    again = run(client)
    assert again["existing_request_id"] == cid and not again["waiting_for_approval"]
    assert erp.events.count("block") == erp.events.count("comment") == 1


@pytest.mark.parametrize("committed", [True, False])
def test_partial_recovery_checks_comment_first(demo, monkeypatch, committed):
    client, erp = demo
    first = run(client)
    cid = first["change_request_id"]
    endpoint = f"/change-requests/{cid}"
    payload = {"by": "승인자", "reason": "상태 확인"}
    added = []
    def timeout(kind, name, text):
        if committed:
            added.append({"name": "C2", "content": text})
        raise httpx.ReadTimeout("ERP timeout")
    original = erp.add_comment
    monkeypatch.setattr(erp, "add_comment", timeout)
    cr = client.post(endpoint+"/approve", json=payload).json()
    assert cr["status"] == "부분 반영" and [r["ok"] for r in cr["erp_result"]] == [True, False]
    assert run(client)["existing_request_id"] == cid
    assert client.post(endpoint+"/recover", json=payload).status_code == 409
    monkeypatch.setattr(erp, "get_doc", lambda *_: {"name": LOT, "item": "RD-80", "disabled": 1})
    monkeypatch.setattr(erp, "batch_comments", lambda *a: added, raising=False)
    monkeypatch.setattr(erp, "add_comment", original)
    cr = client.post(endpoint+"/recover", json={**payload, "by": "담당자"}).json()
    assert cr["status"] == "승인·반영" and cr["decided_by"] == "승인자"
    assert client.get("/agent/runs/"+first["run_id"]).json()["outcome"] == "승인·반영"
    assert client.post(endpoint+"/recover", json=payload).status_code == 409
    assert erp.events.count("block") == 1 and erp.events.count("comment") == int(not committed)
    assert client.get("/audit-logs").json()[0]["action"] == "ERP 재확인 결과"


def test_uncertain_block_stops_comment(demo, monkeypatch):
    client, erp = demo
    cid = run(client)["change_request_id"]
    monkeypatch.setattr(erp, "set_batch_disabled", lambda *_: {"disabled": 0})
    cr = client.post(f"/change-requests/{cid}/approve", json={"by": "검토자"}).json()
    assert cr["status"] == "반영 확인 필요" and "comment" not in erp.events
    assert "보류" in cr["erp_result"][-1]["detail"]


def test_unconfirmed_shipment_is_not_inventory():
    from app.agent.recommend import recommend
    r = recommend(LOT, "RD-80", 0, "", {"robots": [{"serial": "R", "shipped_to": None}]})[0]
    assert "실물 위치" in r["what"] and "미확인" in r["why"]


def test_absent_block_reconciles_without_automatic_reapproval(demo, monkeypatch):
    client, erp = demo
    cid = run(client)["change_request_id"]
    payload = {"by": "검토자", "reason": "상태 확인"}
    monkeypatch.setattr(erp, "set_batch_disabled", lambda *_: {"disabled": 0})
    monkeypatch.setattr(erp, "batch_comments", lambda *a: [], raising=False)
    endpoint = f"/change-requests/{cid}"
    assert client.post(endpoint+"/approve", json=payload).json()["status"] == "반영 확인 필요"
    assert client.post(endpoint+"/recover", json=payload).json()["status"] == "반영 실패"
    assert run(client)["change_request_id"] != cid
    assert "comment" not in erp.events


def _new_shipment(customer, note="DN-1"):
    return [
        {"reference_doctype": "Stock Entry", "reference_name": "SE-A", "item_code": "RD-80",
         "batch_no": LOT, "qty": -1},
        {"reference_doctype": "Stock Entry", "reference_name": "SE-A", "item_code": "JM-3",
         "serial_no": "A", "qty": 1},
        {"reference_doctype": "Delivery Note", "reference_name": note, "item_code": "JM-3",
         "serial_no": "A", "qty": -1, "customer": customer},
    ]


@pytest.mark.parametrize("version, reason", [
    (0, "  불합격 성적서와 해당 LOT를 대조했습니다.  "),
    (1, "\t출하 고객과 변경된 영향 범위를 재확인했습니다. \n"),
], ids=["initial", "after-shipment-change"])
def test_approval_audit_preserves_reason_and_review_version(demo, monkeypatch, version, reason):
    client, erp = demo
    cid = run(client)["change_request_id"]
    base = f"/change-requests/{cid}"
    # 데모 픽스처는 요청만 삭제하므로 이전 테스트의 요청 번호가 재사용될 수 있다.
    audit = f"/audit-logs?request_id={cid}"
    before = {event["id"] for event in client.get(audit).json()}
    if version:
        monkeypatch.setattr(erp, "trace_forward", lambda *_: _new_shipment("고객1"))
        pending = client.post(base + "/approve", json={"by": "검토자"}).json()
        assert pending["status"] == "대기" and pending["evidence"]["review"]["version"] == version

    payload = {"by": "검토자", "reason": reason, "review_version": version}
    approved = client.post(base + "/approve", json=payload)
    assert approved.status_code == 200 and approved.json()["status"] == "승인·반영"
    saved = client.get(base).json()
    assert saved["decision_reason"] == reason.strip()
    logs = client.get(audit).json()
    approvals = [
        event["detail"] for event in logs if event["id"] not in before and event["action"] == "변경 요청 승인"
    ]
    assert len(approvals) == 1
    assert approvals[0]["change_request_id"] == cid
    assert approvals[0]["review_version"] == version
    assert approvals[0]["reason"] == saved["decision_reason"]


def test_changed_shipments_require_fresh_approval(demo, monkeypatch):
    client, erp = demo
    result = run(client)
    cid = result["change_request_id"]
    path, body = f"/change-requests/{cid}/approve", {"by": "검토자"}
    monkeypatch.setattr(erp, "trace_forward", lambda *_: _new_shipment("고객1"))
    pending = client.post(path, json=body).json()
    assert pending["status"] == "대기" and pending["decided_at"] is None
    assert pending["evidence"]["review"]["before"]["summary"]["shipped"] == 0
    assert pending["evidence"]["impact"]["robots"][0]["shipped_to"] == "고객1"
    assert client.get("/agent/runs/" + result["run_id"]).json()["waiting_for_approval"]
    assert client.post(path, json=body).status_code == 409
    # 출하 수량은 그대로지만 고객 또는 전표가 달라진 경우도 새로 확인한다.
    for version, customer, note in [(1, "고객2", "DN-1"), (2, "고객2", "DN-2")]:
        monkeypatch.setattr(erp, "trace_forward", lambda *_: _new_shipment(customer, note))
        body["review_version"] = version
        pending = client.post(path, json=body).json()
        assert pending["status"] == "대기" and pending["evidence"]["review"]["version"] == version+1
        assert client.post(path, json=body).status_code == 409
    assert not {"block", "comment"}.intersection(erp.events)
    assert "고객2" in str(pending["evidence"]["recommendations"])
    assert "고객1" not in pending["summary"]
    logs = [e for e in client.get("/audit-logs").json() if e["detail"].get("change_request_id") == cid]
    assert [e["action"] for e in logs[:3]] == ["영향 변경 재확인 요청"]*3
    saved = client.post(path, json={**body, "review_version": 3}).json()
    assert saved["status"] == "승인·반영"
    assert erp.events.count("block") == erp.events.count("comment") == 1
    assert client.post(path, json=body).status_code == 409


def test_stock_change_can_be_rejected_without_writes(demo, monkeypatch):
    client, erp = demo
    cid = run(client)["change_request_id"]
    base = f"/change-requests/{cid}"
    monkeypatch.setattr(erp, "get_doc", lambda *_: {"name": LOT, "item": "RD-80", "disabled": 0, "batch_qty": 0})
    pending = client.post(base+"/approve", json={"by": "담당"}).json()
    assert pending["status"] == "대기"
    assert pending["evidence"]["review"]["previous_qty"] == 54
    assert pending["evidence"]["stock_qty"] == 0
    assert client.post(base+"/reject", json={"by": "담당", "reason": "재고 변동"}).json()["status"] == "거절"
    assert not {"block", "comment"}.intersection(erp.events)


def test_trace_failure_never_writes(demo, monkeypatch):
    client, erp = demo
    cid = run(client)["change_request_id"]

    def timeout(*_):
        raise httpx.ReadTimeout("ERP timeout")

    monkeypatch.setattr(erp, "trace_forward", timeout)
    result = client.post(f"/change-requests/{cid}/approve", json={"by": "담당"}).json()
    assert result["status"] == "반영 실패" and "영향" in result["erp_result"][0]["detail"]
    assert not {"block", "comment"}.intersection(erp.events)


def test_approval_checks_path_when_counts_do_not_change(demo, monkeypatch):
    client, erp = demo
    rows = _new_shipment("고객1")
    rows[0] = {"reference_doctype": "Stock Entry", "reference_name": "SE-A",
               "item_code": "M", "serial_no": "M1", "qty": -1}
    rows += [{"reference_doctype": "Stock Entry", "reference_name": "SE-M", "item_code": "RD-80",
              "batch_no": LOT, "qty": -1},
             {"reference_doctype": "Stock Entry", "reference_name": "SE-M", "item_code": "M",
              "serial_no": "M1", "qty": 1}]
    monkeypatch.setattr(erp, "trace_forward", lambda *_: rows)
    cid = run(client)["change_request_id"]
    rows[0]["serial_no"] = rows[-1]["serial_no"] = "M2"
    cr = client.post(f"/change-requests/{cid}/approve", json={"by": "검토자"}).json()
    assert cr["status"] == "대기"
    review = cr["evidence"]["review"]
    assert review["before"]["summary"] == cr["evidence"]["impact"]["summary"]
    assert "M1 → A" in review["removed_paths"] and "M2 → A" in review["added_paths"]
    assert not {"block", "comment"}.intersection(erp.events)
