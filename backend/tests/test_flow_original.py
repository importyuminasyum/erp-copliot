"""흐름도에 포함된 전표와 첨부파일의 원본 조회."""
import pytest
from fastapi.testclient import TestClient

from app import main
from app.erp import ERPError


class PrintERP:
    url = "http://localhost:8080"

    def print_view(self, doctype, name):
        assert doctype == "Stock Entry"
        return (f'<div>머리말</div><div class="print-format"><h2>{name}</h2>'
                '<table><tr><td colspan="2">조립 &amp; 검사</td></tr></table>'
                '<script>ignored</script><a href="/">출하</a></div><div>끝</div>')

    def get_file(self, path):
        assert path == "/private/files/성적서.pdf"
        return b"%PDF-1.7"


@pytest.fixture
def original(monkeypatch):
    erp = PrintERP()
    docs = [
        {"id": "production:A", "kind": "production", "where": "erp", "numbers": ["A", "B"]},
        {"id": "supplier_cert:Q", "kind": "supplier_cert", "where": "erp_file", "numbers": ["Q"],
         "url": erp.url + "/private/files/성적서.pdf"},
    ]
    monkeypatch.setattr(main, "get_erp", lambda: erp)
    monkeypatch.setattr(main, "get_batch_flow", lambda batch: {"docs": docs if batch == "T" else []})
    client = TestClient(main.app)

    def view(doc_id, number, lot="T"):
        return client.get(f"/batches/{lot}/flow/original", params={"doc_id": doc_id, "number": number})

    return view, erp


def test_original_print_keeps_selected_record_and_table(original):
    view, _ = original
    response = view("production:A", "B")
    assert response.status_code == 200
    assert response.json()["print"] == (
        '<div><h2>B</h2><table><tr><td colspan="2">조립 &amp; 검사</td></tr></table>출하</div>')
    assert "no-store" in response.headers["cache-control"]


def test_original_requires_linked_document_and_number(original):
    view, _ = original
    assert view("production:A", "A", "unknown").status_code == 404
    assert view("production:A", "C").status_code == 404
    assert view("missing", "A").status_code == 404


def test_original_attachment_and_unavailable_data(original, monkeypatch):
    view, erp = original
    response = view("supplier_cert:Q", "Q")
    assert response.status_code == 200 and response.content == b"%PDF-1.7"
    assert response.headers["content-type"] == "application/pdf"
    monkeypatch.setattr(erp, "get_file", lambda _: b"unknown")
    assert view("supplier_cert:Q", "Q").status_code == 415

    def unavailable(_):
        raise ERPError("ERP 연결 실패")

    monkeypatch.setattr(erp, "get_file", unavailable)
    assert view("supplier_cert:Q", "Q").status_code == 502
