import pytest
from fastapi.testclient import TestClient
from app import main
from app.agent import purchase, scans
from app.db import ChangeRequest, SessionLocal
from app.erp import ERPClient, ERPError


class Documents:
    purchase_document = ERPClient.purchase_document

    def __init__(self):
        self.order = dict(name="PUR-ORD-2026-00001", docstatus=1, supplier="부품사",
                          items=[dict(name="a", item_code="A", uom="Nos", stock_uom="Nos",
                                      conversion_factor=1, qty=8, received_qty=5)])
        self.receipt = dict(name="MAT-PRE-2026-00001", docstatus=1, supplier="부품사",
                            items=[dict(item_code="A", uom="Nos", qty=5, rejected_qty=0,
                                        purchase_order=self.order["name"], purchase_order_item="a")])

    def get_doc(self, kind, name):
        doc = self.order if kind == "Purchase Order" else self.receipt
        assert doc["name"] == name
        return doc

    def get_list(self, kind, **kw):
        assert kind == "Purchase Receipt Item"
        return [{"parent":self.receipt["name"]}] * 2


def test_order_and_receipt():
    erp = Documents()
    assert "발주 8 / 입고 5 / 미입고 3 Nos" in purchase.brief(erp,erp.order["name"])["text"]
    assert "구매 검토 메모 초안" in purchase.brief(erp,erp.receipt["name"],True)["text"]
    erp.receipt["items"][0]["qty"] = 10
    erp.order["items"][0]["received_qty"] = 10
    assert "초과 입고 2" in purchase.brief(erp,erp.order["name"])["text"]


@pytest.mark.parametrize("changes", [{"uom":"kg"},{"qty":3},{"purchase_order_item":"x"},
                                    {"purchase_order":"OTHER"},{"rejected_qty":2},{"item_code":"B"}])
def test_inconsistent_receipt_is_not_summed(changes):
    erp = Documents()
    erp.receipt["items"][0].update(changes)
    result = purchase.brief(erp,erp.order["name"])["text"]
    assert "확인 필요" in result and "미입고" not in result


def test_unreadable_or_returned_receipts():
    erp = Documents()
    erp.receipt["is_return"] = True
    assert "확인 필요" in purchase.brief(erp,erp.order["name"])["text"]
    def denied(*a, **kw):
        raise ERPError("권한 없음")
    erp.get_list = denied
    assert "확인 필요" in purchase.brief(erp,erp.order["name"])["text"]


def test_boxes_and_uncertain_words():
    data = [{"rect":[0.6,0.12,.15,.1], "text":"3", "confidence":.68},
            {"rect":[0.3,0.10,.15,.1], "text":"A", "confidence":.96},
            {"rect":[0.3,0.44,.15,.1], "text":"B", "confidence":1}]
    first,second = scans.group_lines(data)
    assert first["text"]=="A 3" and first["uncertain"] and len(first["boxes"])==2
    assert second["text"]=="B" and not second["uncertain"]


def test_review_is_explicit_stateless_and_read_only(monkeypatch):
    c = TestClient(main.app)
    with SessionLocal() as db:
        count = db.query(ChangeRequest).count()
    def forbidden():
        raise AssertionError("확인 전 또는 참고용 성적서로 ERP 조회")
    monkeypatch.setattr(main,"get_erp",forbidden)
    assert c.post("/agent/scan", files={"file": ("wrong.pdf",b"something")}).status_code == 422
    body = {"kind":"inspection","pages":["품목 코드 RD-80\n백래시 1.3 arcmin (기준 1.0 이하)"]}
    assert c.post("/agent/scan/review",json=body).status_code == 422
    body["confirmed"] = True
    r = c.post("/agent/scan/review",json=body)
    assert "no-store" in r.headers["cache-control"] and r.json()["checks"][0]["pass"] is False
    body.update(kind="order",pages=["발주서\n발주번호 PUR-ORD-2026-00001\n공급사 부품사\n품목코드 수량 단위\nA 8 Nos"])
    monkeypatch.setattr(main,"get_erp", Documents)
    checked = c.post("/agent/scan/review",json=body).json()["comparison"]
    assert checked["status"]=="일치" and checked["checks"][-1]["location"]=="5행"
    with SessionLocal() as db:
        assert db.query(ChangeRequest).count() == count


def test_code_candidates_do_not_edit_source_or_cross_rows():
    items = [{"text":"RU-80", "rect":[0,.1,.5,.06], "confidence":1},
             {"text":"QC-2412-003", "rect":[0,.5,.5,.06], "confidence":1}]
    lines = scans.group_lines(items)
    scans.flag_code_differences(lines,[dict(items[0],text="RD-80"),items[1],
                                       dict(items[0],text="XX-90",rect=[.7,.1,.2,.06])])
    assert lines[0]["text"] == "RU-80" and lines[0]["alternatives"] == ["RD-80"]
    assert lines[0]["uncertain"] and "alternatives" not in lines[1]


@pytest.mark.parametrize("extra", [" 승인해줘", " 메모를 보내줘", " RA6-26-0278", " R-2411-07", " MAT-PRE-2026-00001"])
def test_purchase_guard_before_erp(monkeypatch, extra):
    def forbidden():
        pytest.fail("여러 번호 또는 실행 요청에 ERP를 호출했습니다.")
    monkeypatch.setattr(main,"get_erp",forbidden)
    question = "발주서PUR-ORD-2026-00001" + extra
    r = TestClient(main.app).post("/agent/chat",json={"mode":"erp","question":question})
    assert "읽기 전용" in r.text or "입력 확인" in r.text


def test_reviewed_scan_reports_conflict_alongside_numeric_result():
    review = scans.Review(kind="inspection", confirmed=True, pages=[
        "품목 코드 RD-80\n백래시 0.8 arcmin (기준 1.0 이하) 불합격"
    ])
    result = scans.inspect(review)
    assert result["checks"][0]["pass"]
    assert "백래시 항목" in str(result["warnings"]) and "1쪽" in str(result["warnings"])
