"""읽기 전용 대조. 수치, 권한, 중복, 유형 오류는 변경 요청을 만들지 않는다."""
from io import BytesIO

import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook

from app import main
from app.db import SessionLocal, ChangeRequest
from app.erp import ERPClient

ORDER = """발주서
발주번호,PO-7
공급사,가상 부품
통화,KRW
품목코드,수량,단위,단가,금액
A-10,3,Nos,2000,6000"""


class Purchase:
    purchase_document = ERPClient.purchase_document

    def __init__(self):
        self.lookups = []
        self.order = {"name":"PO-7", "docstatus":1, "supplier":"S1", "supplier_name":"가상 부품", "currency":"KRW",
                      "items":[{"idx":3, "item_code":"A-10", "qty":3.0, "uom":"Nos", "rate":2000, "amount":6000}]}

    def get_doc(self, kind, name):
        self.lookups.append((kind, name))
        if name != self.order["name"]:
            raise KeyError()
        return self.order


@pytest.fixture
def compare(monkeypatch):
    erp = Purchase()
    monkeypatch.setattr(main, "get_erp", lambda: erp)
    client = TestClient(main.app)
    with SessionLocal() as db:
        before = db.query(ChangeRequest).count()

    def post(file, filename="문서.csv", **kwargs):
        body = file.encode() if isinstance(file, str) else file
        return client.post("/agent/compare", files={"file":(filename,body)}, data=kwargs)
    yield post, erp
    with SessionLocal() as db:
        assert db.query(ChangeRequest).count() == before


def excel(raw, formula=False):
    book = Workbook()
    page = book.active
    for row in raw.splitlines():
        page.append(row.split(","))
    if formula:
        page["E6"] = "=B6*D6"
    out = BytesIO()
    book.save(out)
    book.close()
    return out.getvalue()


@pytest.mark.parametrize("filename,data", [
    ("a.csv", ORDER.encode("cp949")), ("a.tsv", ORDER.replace(",", "\t")),
    ("a.xlsx", excel(ORDER)), ("a.csv", ORDER.replace("2000",'"2,000"')),
])
def test_order_matches_by_code_with_exact_source(compare, filename, data):
    post, erp = compare
    res = post(data, filename)
    assert res.headers["cache-control"] == "private, no-store"
    result = res.json()
    assert erp.lookups == [("Purchase Order","PO-7")]
    assert result["counts"] == {"일치":8}
    row = next(c for c in result["checks"] if c["field"] == "수량")
    assert row["location"].endswith("6행") and "A-10" in row["quote"] and row["erp_row"] == 3


@pytest.mark.parametrize("replace,field,status", [
    ((",3,", ",4,"), "수량", "불일치"),
    ((",3,", ",3.0001,"), "수량", "불일치"),
    (("가상 부품", "다른 업체"), "공급사", "불일치"),
    ((",3,", ",3개,"), "수량", "확인 필요"),
    ((",Nos,", ",kg,"), "수량", "확인 필요"),
    (("KRW", "USD"), "단가", "확인 필요"),
    (("A-10", "X"), "품목코드", "불일치"),
])
def test_item_checks(compare, replace, field, status):
    post, _ = compare
    result = post(ORDER.replace(*replace)).json()
    assert any(c["field"] == field and c["status"] == status for c in result["checks"])
    assert result["status"] != "일치"


def test_receipt_and_lot(compare):
    post, erp = compare
    erp.order["name"] = "PR-7"
    erp.order["items"][0]["batch_no"] = "R1"
    data = ORDER.replace("발주서", "거래명세서").replace("발주번호,PO", "입고번호,PR").replace("금액","금액,LOT")
    result = post(data+",R2").json()
    assert erp.lookups == [("Purchase Receipt","PR-7")]
    assert result["status"] == "불일치" and result["checks"][-1]["field"] == "LOT"


def test_ref_must_come_from_document_to_be_verified(compare):
    post, erp = compare
    assert post(ORDER, number="PO-8").status_code == 422
    assert not erp.lookups
    data = ORDER.replace("발주번호,PO-7","")
    assert post(data).status_code == 422
    assert post(data, number="PO-7").json()["status"] == "확인 필요"


def test_duplicates_are_not_summed_and_draft_is_held(compare):
    post, erp = compare
    assert post(ORDER+"\nA-10,3,Nos,2000,6000").json()["status"] == "확인 필요"
    erp.order["docstatus"] = 0
    assert post(ORDER).json()["status"] == "확인 필요"
    erp.order["items"].append(dict(erp.order["items"][0]))
    assert post(ORDER).json()["status"] == "확인 필요"


@pytest.mark.parametrize("data,filename", [
    (b"", "none.tsv"), (b"not a PDF", "bad.pdf"), (b"not an XLSX", "bad.xlsx"),
    (excel(ORDER,True), "formula.xlsx"), (ORDER+"\n발주번호,PO-8", "double.csv"),
    (ORDER.replace(",2000,",",2,000,"),"extra.csv"), (ORDER.replace("수량","단위"), "a.csv"),
    (ORDER.replace("발주서","성적서").replace("발주번호","성적서번호"), "a.csv"),
])
def test_malformed_files_stop_before_lookup(compare, data, filename):
    post, erp = compare
    assert post(data, filename).status_code == 422
    assert not erp.lookups


@pytest.mark.parametrize("order,expected", [("PO-7", "일치"), ("PO-8", "불일치"), (None, "확인 필요")])
def test_receipt_checks_linked_order_on_each_line(compare, order, expected):
    post, erp = compare
    erp.order["name"] = "PR-7"
    erp.order["items"][0]["purchase_order"] = order
    result = post(ORDER.replace("발주서", "거래명세서\n입고번호,PR-7")).json()
    link = next(c for c in result["checks"] if c["field"] == "연결 발주번호")
    assert link["status"] == result["status"] == expected
    assert link["location"] == "3행" and link["erp_row"] == 3


@pytest.mark.parametrize("items", [None, [], [{"idx": 3, "qty": 3}]])
def test_missing_erp_items_are_not_reported_as_confirmed_mismatches(compare, items):
    post, erp = compare
    erp.order["items"] = items
    assert post(ORDER).json()["status"] == "확인 필요"


def test_metadata_like_item_is_not_silently_lost(compare):
    post, _ = compare
    assert post(ORDER+"\nSupplier,1,Nos,2000,2000").json()["status"] == "불일치"
