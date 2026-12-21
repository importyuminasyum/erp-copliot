"""ERP의 열람 가능 문서와 승인 후 배포된 품번별 변경만 사용한다."""
import json
from datetime import datetime, timezone

import pytest
from app import settings
from app.erp import ERPError
from app.flow import erpnext
from app.flow.builder import build_flow
from app.flow.engineering import released
from test_flow import FakeERP, LOT

NOW = datetime(2026, 12, 30, tzinfo=timezone.utc)
CONFIG = dict(doctype="Drawing Dispatch", item="part", ecn="notice", approval="approval",
              approved_value="Approved", approved_at="approved_at", mail_status="mail_status",
              sent_value="Sent", sent_at="sent_at", work_order_ecn="applied_notice")


def entry(number, day, **extra):
    return dict(dict(ecn=number, approved=True, sent=True, approved_at="2026-12-01 09:00:00",
                     sent_at=f"2026-12-{day:02} 10:00:00"), **extra)


def test_sent_after_approval_and_resend_does_not_change_revision():
    rows = [entry("ECN-90",2),entry("ECN-10",6),entry("ECN-90",8),
            entry("ECN-30",9,approved=False),entry("ECN-40",10,sent=False)]
    latest, state = released(rows, NOW)
    assert latest["number"] == "ECN-10" and state == "배포 확인"
    assert not released([entry("ECN-11",6),entry("ECN-12",6)],NOW)[0]


@pytest.mark.parametrize("details", [
    {"approved":False},{"sent":False},{"sent_at":""},{"approved_at":None},
    {"sent_at":"2026-11-30 10:00:00"},{"sent_at":"2026-12-01 09:00:00"},
    {"sent_at":"2027-01-01 10:00:00"},{"sent_at":"2026-12-10"},
])
def test_no_release_without_evidence(details):
    assert released([entry("ECN-1",7,**details)],NOW)[0] is None


class Records(FakeERP):
    def __init__(self, denied=()):
        super().__init__(full=True)
        self.denied=set(denied)
        self.opened=[]

    def get_file(self, url):
        self.opened.append(url)
        return super().get_file(url)

    def get_list(self, doctype, **kwargs):
        if doctype in self.denied:
            raise ERPError("조회 제한")
        if doctype == "Drawing Dispatch":
            assert set(kwargs["fields"]) == {"part","notice","approval","approved_at","mail_status","sent_at"}
            return [dict(part="JM-3", notice="ECN-005", approval="Approved", approved_at="2025-01-02 10:00:00",
                         mail_status="Sent", sent_at="2025-01-03 11:00:00"),
                    dict(part="RA-6", notice="ECN-006", approval="Approved", approved_at="2025-01-02 10:00:00",
                         mail_status="Queued", sent_at="2025-01-03 11:00:00")]
        if doctype in ("Item","Quality Inspection Template"):
            return [{"name":n} for n in kwargs["filters"][0][2]]
        rows = super().get_list(doctype, **kwargs)
        if doctype == "Work Order":
            for row in rows:
                row.update(production_item="JM-3" if row["name"]=="MFG-WO-1" else "RA-6",applied_notice="ECN-004")
        if doctype == "File" and kwargs["filters"][0][2]=="Item":
            rows += [dict(file_name=code+".pdf",file_url="/private/files/"+code+".pdf",
                          attached_to_name="JM-3") for code in ("ECR-123","WI-123")]
        return rows


def test_source_permissions_and_earlier_work_order(monkeypatch):
    monkeypatch.setattr(settings,"PRODUCTION",True)
    monkeypatch.setenv("COPILOT_ECN_SOURCE",json.dumps(CONFIG))
    erp = Records()
    facts = erpnext.collect(erp,LOT)
    next(f for f in facts["design_files"] if f["name"]=="ECN-2611-004.pdf")["mentions"]=["ECR-123"]
    flow = build_flow(facts)
    rows = {r["item"]:r for r in flow["engineering"]}
    assert rows["JM-3"]["latest"]["number"]=="ECN-005"
    assert rows["JM-3"]["orders"]==[{"number":"MFG-WO-1","ecn":"ECN-004"}]
    assert rows["RA-6"]["latest"] is None
    assert any(d["dept"]=="생산기술" and d["number"]=="WI-123.pdf" for d in flow["docs"])
    assert any(l["source"]=="engineering_request:ECR-123.pdf" and l["target"].startswith("design_change:")
               and l["strength"]=="weak" for l in flow["links"])
    restricted = Records(["Item","BOM","Work Order","Sales Order","Purchase Order","Drawing Dispatch"])
    result = build_flow(erpnext.collect(restricted,LOT))
    assert not restricted.opened
    for term in ("ECN-","MFG-WO-","DWG-","ECR-","SAL-ORD-","PUR-ORD-","WI-123"):
        assert term not in str(result)
    assert all(r["latest"] is None for r in result["engineering"])
    assert not any(m["kind"] in ("work_order","drawing","sales_order","purchase_order") for m in result["missing"])


def test_without_log_never_uses_filename_as_proof(monkeypatch):
    monkeypatch.delenv("COPILOT_ECN_SOURCE",raising=False)
    rows = build_flow(erpnext.collect(Records(),LOT))["engineering"]
    assert all(r["latest"] is None and r["state"]=="배포 이력 미연결" for r in rows)


def test_chat_separates_reference_and_current_issue():
    from app.agent.chat import Question,reply
    shown = build_flow(erpnext.collect(Records(),LOT))
    def ask(q):
        return list(reply(Question(question=q,lot=LOT,mode="erp"),batch=None,impact=None,
                          flow=lambda lot: shown,quality=None,snapshot=None))[-1]
    text = ask("JM-3 최신 ECN은?")["text"]
    assert "ECN-2611-004" in text and "배포 이력 미연결" in text and "RA-6" not in text
    assert "JM-3" not in ask("RA-6 최신 ECN은?")["text"]
    assert "JM-3" not in ask("ECN-2612-999 이력")["text"]
    assert ask("ECN 메일 보내줘")["source"] == "읽기 전용"
