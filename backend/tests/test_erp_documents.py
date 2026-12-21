"""ERPNext 문서별 댓글 처리와 권한 거절을 모의 HTTP 응답으로 검증한다."""
import json
from unittest.mock import Mock, patch

import httpx
import pytest
from fastapi.testclient import TestClient

from app import main
from app.erp import ERPClient, ERPError, ERPPermissionError


LOT = "T-2612-001"
TAG = "[Copilot-test-run]"
USER = "reviewer@example.invalid"


@pytest.fixture
def erp():
    respond = Mock()
    url = "https://erp.invalid"
    with httpx.Client(base_url=url, transport=httpx.MockTransport(respond)) as http:
        with patch("app.erp.httpx.Client", return_value=http):
            client = ERPClient(url, USER, "test-only")
        client._logged_in = True
        yield client, respond


@pytest.mark.parametrize("count", [0, 1, 2])
def test_batch_comments_match_only_the_run_on_the_requested_lot(erp, count):
    client, respond = erp
    matches = [{"name": f"C{i}", "content": f"<p>불합격 {TAG}</p>"} for i in range(count)]
    other = {"name": "OTHER", "content": "[Copilot-test-run-2]"}
    info = {"doctype": "Batch", "name": LOT, "comments": [other, *matches]}
    respond.return_value = httpx.Response(200, json={"docinfo": info})
    assert client.batch_comments(LOT, TAG) == matches
    respond.assert_called_once()
    req = respond.call_args.args[0]
    assert req.method == "GET" and req.url.path == "/api/method/frappe.desk.form.load.get_docinfo"
    assert dict(req.url.params) == {"doctype": "Batch", "name": LOT}


@pytest.mark.parametrize("invalid", [
    {"doctype": "Item"}, {"name": "OTHER"}, {"comments": None}, {"comments": {}},
    {"comments": [{"content": TAG}]}, {"comments": [{"name": "C1", "content": None}]},
    {"comments": [{"name": "C1", "content": TAG}, "invalid"]},
])
def test_invalid_docinfo_cannot_be_treated_as_no_matching_comments(erp, invalid):
    client, respond = erp
    info = {"doctype": "Batch", "name": LOT, "comments": [], **invalid}
    respond.return_value = httpx.Response(200, json={"docinfo": info})
    with pytest.raises(ERPError):
        client.batch_comments(LOT, TAG)
    respond.assert_called_once()


def test_add_comment_uses_the_current_user_and_document(erp):
    client, respond = erp
    row = {"name": "C1", "reference_doctype": "Batch", "reference_name": LOT}
    respond.return_value = httpx.Response(200, json={"message": row})
    assert client.add_comment("Batch", LOT, TAG) == row
    respond.assert_called_once()
    req = respond.call_args.args[0]
    assert req.method == "POST" and req.url.path == "/api/method/frappe.desk.form.utils.add_comment"
    assert json.loads(req.content) == {
        "reference_doctype": "Batch", "reference_name": LOT, "content": TAG,
        "comment_email": USER, "comment_by": USER,
    }


@pytest.mark.parametrize("doctype,name", [("Item", LOT), ("Batch", "OTHER")])
def test_add_comment_rejects_mismatched_document(erp, doctype, name):
    client, respond = erp
    row = {"name": "C1", "reference_doctype": doctype, "reference_name": name}
    respond.return_value = httpx.Response(200, json={"message": row})
    with pytest.raises(ERPError):
        client.add_comment("Batch", LOT, TAG)


@pytest.mark.parametrize("method,args", [
    ("batch_comments", (LOT, TAG)), ("add_comment", ("Batch", LOT, TAG)),
    ("set_batch_disabled", (LOT, True)), ("get_file", ("/private/files/sample.pdf",)),
])
def test_forbidden_does_not_retry_or_log_in_again(erp, method, args):
    client, respond = erp
    respond.return_value = httpx.Response(403)
    with pytest.raises(ERPPermissionError):
        getattr(client, method)(*args)
    respond.assert_called_once()


@pytest.mark.parametrize("closed", [True, False])
def test_expired_erp_session_during_lookup_returns_401(erp, monkeypatch, closed):
    client, respond = erp
    client.password = ""
    if closed:
        client.http.close()
    else:
        respond.return_value = httpx.Response(401)
    monkeypatch.setattr(main, "get_erp", lambda: client)
    with TestClient(main.app) as api:
        response = api.get("/batches/R-2411-07")
    assert response.status_code == 401
    assert respond.call_count == (0 if closed else 1)


@pytest.mark.parametrize("erp_status,expected", [(403, 403), (500, 502)])
def test_batches_distinguishes_permission_denial_from_erp_failure(erp, monkeypatch, erp_status, expected):
    client, respond = erp
    respond.return_value = httpx.Response(erp_status, text="ERP internal details")
    monkeypatch.setattr(main, "get_erp", lambda: client)
    with TestClient(main.app) as api:
        result = api.get("/batches")
    assert result.status_code == expected
    if expected == 403:
        assert "권한" in result.json()["detail"] and "ERP internal details" not in result.text
    respond.assert_called_once()
