"""실제 서버·사내 계정 없이 독립된 ERP 세션 및 실행 범위를 확인한다."""
import datetime as dt
import json
import time

import httpx
import pytest
from fastapi.testclient import TestClient

from app import access, auth, main, settings
from app.db import ChangeRequest, RunAccess, SessionLocal, now
from app.erp import ERPClient, ERPError, get_erp


@pytest.fixture
def internal(monkeypatch):
    monkeypatch.setattr(settings, "PRODUCTION", True)
    monkeypatch.setattr(settings, "ENV", "production")
    monkeypatch.setattr(settings, "TEAMS", {"A", "B"})
    monkeypatch.setattr(auth, "MODE", "erpnext")
    monkeypatch.setenv("ERP_URL", "http://test.invalid")
    roles = {"owner": ["A"], "other": ["A"], "manager": ["A", "Quality Manager"],
             "sales": ["B", "Quality Manager"], "admin": ["A", "System Manager"]}
    def init(self, url, user, password):
        def responder(req):
            path = req.url.path
            if path.endswith("/login"):
                return httpx.Response(200 if password == "ok" else 401)
            if path.endswith("get_logged_user"):
                return httpx.Response(200, json={"message": user})
            if path == "/api/method/frappe.core.doctype.user.user.get_current_user_roles":
                assert req.method == "GET" and (user == "staff" or not roles[user])
                return httpx.Response(200, json={"message": roles[user]})
            if "/User/" in path:
                # ERPNext 16에서 본인 User 문서의 역할 표가 비어 있는 계정.
                visible = [] if user == "staff" else roles[user]
                data = {"enabled": 1, "name": user, "roles": [{"role": r} for r in visible]}
            elif path.endswith("/Batch"):
                data = [{"name": "R-2411-07"}]
            elif "/Batch/" in path:
                data = {"name": "R-2411-07", "item": "RD-80", "disabled": 0}
            elif path.startswith("/api/resource/Item/QC-"):
                data = {"name": path.rsplit("/", 1)[1], "doctype": "Item"}
            elif path.endswith("report.run"):
                return httpx.Response(200, json={"message": {"result": []}})
            else:
                raise AssertionError(path)
            return httpx.Response(200, json={"data": data})
        self.user, self.password, self.url = user, password, url
        self.http = httpx.Client(base_url=url, transport=httpx.MockTransport(responder))
        self._logged_in = False
    monkeypatch.setattr(ERPClient, "__init__", init)
    with TestClient(main.app) as c:
        def login(uid):
            r = c.post("/auth/login", json={"usr": uid, "pwd": "ok"})
            assert r.status_code == 200, r.text
            return {"Authorization": "Bearer "+r.json()["token"]}
        yield c, login, roles
    for key in list(auth._sessions):
        auth.expire_sessions(key)
    with SessionLocal() as db:
        db.query(ChangeRequest).filter(ChangeRequest.run_id.in_(db.query(RunAccess.run_id))).delete(synchronize_session=False)
        db.query(RunAccess).delete()
        db.commit()


def test_personal_erp_sessions(internal):
    c, login, roles = internal
    assert c.get("/auth/mode").json()["environment"] == "production"
    assert c.post("/agent/scan").status_code == c.post("/agent/scan/review").status_code == 401
    for url in ("/change-requests", "/agent/runs/abc/document", "/batches", "/agent/status", "/audit-logs"):
        assert c.get(url).status_code == 401
    with pytest.raises(ERPError):
        get_erp()
    h = login("owner")
    assert c.get("/auth/me", headers=h).json()["usr"] == "owner"
    assert c.get("/audit-logs", headers=h).status_code == 403
    assert c.get("/audit-logs", headers=login("admin")).status_code == 200
    assert c.get("/agent/samples", headers=h).json() == []
    assert c.post("/agent/runs", headers=h, data={"sample": "QC-2411-009_합격.pdf"}).status_code == 400
    assert c.get("/eval/results", headers=h).status_code == 404
    assert c.get("/eval/validation", headers=h).status_code == 404
    assert all(not client.password for _, client, _ in auth._sessions.values())
    assert c.post("/auth/logout", headers=h).status_code == 200
    assert c.get("/auth/me", headers=h).status_code == 401
    h = login("owner")
    roles["owner"] = []
    assert c.get("/auth/me", headers=h).status_code == 401


def test_read_only_preserves_profiles_analysis_and_proposals_but_blocks_decisions(internal, monkeypatch):
    client, login, _ = internal
    assert "erp_read_only" not in client.get("/auth/mode").json()
    manager = login("manager")
    before = client.get("/auth/me", headers=manager).json()
    assert "erp_read_only" not in before and before["can_approve"]
    monkeypatch.setattr(settings, "ERP_READ_ONLY", True)
    assert client.get("/auth/mode").json()["erp_read_only"] is True
    assert client.get("/auth/me", headers=manager).json() == {**before, "erp_read_only": True}
    owner, auditor = login("owner"), login("admin")
    assert client.get("/auth/me", headers=auditor).json()["can_audit"]
    assert client.get("/audit-logs", headers=owner).status_code == 403

    pdf = next(main.SAMPLES.glob("QC-2412-003*.pdf"))
    result = client.post("/agent/runs", headers=owner, data={"wait": "true"},
                         files={"file": (pdf.name, pdf.read_bytes())}).json()
    assert result["waiting_for_approval"]
    url = "/change-requests/" + str(result["change_request_id"])
    assert client.get(url, headers=manager).json()["status"] == "대기"
    assert client.get(url, headers=login("sales")).status_code == 404
    assert client.get("/agent/runs/" + result["run_id"] + "/document", headers=manager).is_success

    def no_side_effect(*args, **kwargs):
        pytest.fail("읽기 전용 상태에서 결재·재처리를 실행했습니다.")

    monkeypatch.setattr(main.graph, "decide", no_side_effect)
    monkeypatch.setattr(main.changes, "recover", no_side_effect)
    payload = {"by": "외부 입력", "reason": "기록하지 않을 메모"}
    assert client.post(url + "/approve", json=payload).status_code == 401
    for decision in ("approve", "reject", "recover"):
        res = client.post(url + "/" + decision, headers=manager, json=payload)
        assert res.status_code == 403 and "읽기 전용" in res.json()["detail"]
    unchanged = client.get(url, headers=manager).json()
    assert unchanged["status"] == "대기" and unchanged["decided_at"] is None
    records = client.get("/audit-logs", headers=auditor).json()[:3]
    assert [record["target"] for record in records] == ["ERP 반영 재처리", "변경 요청 거절", "변경 요청 승인"]
    assert all(record["actor"] == "manager" and record["action"] == "ERP 변경 차단"
               and record["detail"] == {"reason": "읽기 전용 모드"} for record in records)


def test_current_user_roles_are_rechecked_when_user_roles_are_hidden(internal):
    c, login, roles = internal
    roles["staff"] = ["A", "Quality Manager", "All", "Guest", "Desk User"]
    h = login("staff")
    profile = c.get("/auth/me", headers=h).json()
    assert profile["roles"] == ["A", "Quality Manager"]
    assert profile["teams"] == ["A"] and profile["can_approve"] and not profile["can_audit"]
    roles["staff"] = ["A"]
    assert not c.get("/auth/me", headers=h).json()["can_approve"]
    roles["staff"] = ["Quality Manager"]
    assert c.get("/auth/me", headers=h).status_code == 401
    assert c.post("/auth/login", json={"usr": "staff", "pwd": "ok"}).status_code == 403


@pytest.mark.parametrize("message", [None, "A", {"A": True}, ["A", 1]])
def test_invalid_current_user_roles_are_denied(internal, message):
    c, _, roles = internal
    roles["staff"] = message
    assert c.post("/auth/login", json={"usr": "staff", "pwd": "ok"}).status_code == 403


def test_team_scope_pdf_and_chat(internal):
    c, login, _ = internal
    owner, manager = login("owner"), login("manager")
    pdf = next(main.SAMPLES.glob("QC-2412-003*.pdf"))
    result = c.post("/agent/runs", headers=owner, files={"file": (pdf.name, pdf.read_bytes())}).json()
    rid = result["run_id"]
    url = "/agent/runs/" + rid
    for _ in range(100):
        result = c.get(url, headers=owner).json()
        if result["status"] != "running":
            break
        time.sleep(0.05)
    assert result.get("waiting_for_approval"), result
    cid = result["change_request_id"]
    for h in (owner, manager):
        assert c.get(url+"/document", headers=h).content == pdf.read_bytes()
        assert [r["id"] for r in c.get("/change-requests", headers=h).json()] == [cid]
    for h in (login("other"), login("sales")):
        assert c.get("/change-requests", headers=h).json() == []
        assert c.get(url, headers=h).status_code == c.get(url+"/document", headers=h).status_code == 404
        assert c.post("/agent/chat", headers=h, json={"question": "판정", "run_id": rid}).status_code == 404
        stream = c.post("/agent/chat", headers=h, json={"question": "승인 대기 요청", "mode": "erp"})
        assert "0건" in "".join(json.loads(line).get("text", "") for line in stream.text.splitlines())
        assert c.post(f"/change-requests/{cid}/approve", headers=h, json={}).status_code in (403, 404)
    assert c.delete(url+"/document", headers=owner).status_code == 409
    assert c.delete(url+"/document", headers=manager).status_code == 404
    with SessionLocal() as db:
        db.get(RunAccess, rid).expires_at = now() - dt.timedelta(days=1)
        db.commit()
    access.purge()
    assert c.get(url+"/document", headers=manager).status_code == 200
    res = c.post(f"/change-requests/{cid}/reject", headers=manager, json={"by":"입력 이름", "reason":"재검"})
    assert res.json()["decided_by"] == "manager (manager)"
    access.purge()
    assert not (access.UPLOADS / (rid + ".pdf")).exists()
    assert c.get(url+"/document", headers=owner).status_code == 410
    assert c.get(url, headers=owner).status_code == 200


def test_owner_deletes_only_finished_upload(internal):
    c, login, _ = internal
    h = login("owner")
    pdf = next(main.SAMPLES.glob("QC-2411-009*.pdf"))
    res = c.post("/agent/runs", headers=h, files={"file": (pdf.name, pdf.read_bytes())}, data={"wait": True})
    assert res.status_code == 200
    rid = res.json()["run_id"]
    url = f"/agent/runs/{rid}/document"
    assert c.get("/agent/recent", headers=login("other")).json() == []
    assert c.delete(url, headers=login("manager")).status_code == 404
    assert c.delete(url, headers=h).status_code == 200
    assert c.get(url, headers=h).status_code == 410
    assert c.get("/agent/recent", headers=h).json()[0]["deleted"]
    assert c.get("/agent/runs/"+rid, headers=h).status_code == 200
    assert not (access.UPLOADS / (rid+".pdf")).exists()


def test_search_limits_and_current_batch_permission(internal, monkeypatch):
    c, login, _ = internal
    with SessionLocal() as db:
        db.add(RunAccess(run_id="search-record", owner="owner", teams=["A"], filename="f", expires_at=now()))
        db.add(ChangeRequest(run_id="search-record", target="Batch/R-2411-07", kind="lot_block", title="t",
                             summary="s", evidence={"document":{"doc_no":"QC-7777-001"}}, actions=[]))
        db.commit()
    def rows(self, kind, filters, fields, limit):
        if kind == "Batch" and filters[0][1] == "in":
            return [{"name":"R-2411-07"}] if self.user != "owner" else []
        if kind == "Supplier":
            raise ERPError("접근 제한")
        if kind == "Item":
            return [{"name": f"QC-{i}"} for i in range(limit)]
        return []
    monkeypatch.setattr(ERPClient, "get_list", rows)
    for uid in ("owner", "manager", "sales"):
        h = login(uid)
        result = c.get("/search?q=QC-77", headers=h).json()
        assert result["limited"] and result["unavailable"] == ["공급사"]
        assert sum(r["kind"] == "품목" for r in result["items"]) == 5
        assert any(r.get("run") == "search-record" for r in result["items"]) == (uid == "manager")
        assert bool(c.get("/change-requests", headers=h).json()) == (uid == "manager")



def test_internal_build_refuses_demo_api():
    with TestClient(main.app) as c:
        headers = {"X-Copilot-Environment": "production"}
        assert c.get("/auth/mode", headers=headers).status_code == 409
        assert c.post("/change-requests/1/approve", headers=headers, json={"by":"test"}).status_code == 409


def test_trace_and_compare_follow_active_erp_and_keep_only_counts(internal, monkeypatch):
    c, login, _ = internal
    params = {"kind":"검사", "name":"QA1"}
    payload = {"file":("statement.csv", "거래명세서\n입고번호,PR-7\n공급사,테스트상호\n품목코드,수량,단위\nA,2,Nos".encode())}
    assert c.get("/trace/origins", params=params).status_code == 401
    assert c.post("/agent/compare", files=payload).status_code == 401
    allowed, denied = login("owner"), login("sales")
    get_doc = ERPClient.get_doc

    def doc(self, kind, number):
        if kind in ("User", "Batch"):
            return get_doc(self, kind, number)
        if self.user != "owner":
            raise ERPError("권한 제한")
        if kind == "Purchase Receipt":
            return {"name":"PR-7", "supplier":"테스트상호", "docstatus":1,
                    "items":[{"item_code":"A", "qty":1, "uom":"Nos"}]}
        assert kind == "Quality Inspection"
        return {"name":"QA1", "batch_no":"R-2411-07", "docstatus":1}

    monkeypatch.setattr(ERPClient, "get_doc", doc)
    assert not c.get("/trace/origins", params=params, headers=denied).json()["paths"]
    assert c.get("/trace/origins", params=params, headers=allowed).json()["paths"][0]["lot"] == "R-2411-07"
    before = set(access.UPLOADS.iterdir())
    assert c.post("/agent/compare", headers=denied, files=payload).status_code == 502
    r = c.post("/agent/compare", headers=allowed, files=payload)
    assert r.json()["counts"]["불일치"] == 1 and r.headers["cache-control"] == "private, no-store"
    assert set(access.UPLOADS.iterdir()) == before
    entry = c.get("/audit-logs", headers=login("admin")).json()[0]
    assert entry["actor"] == "owner" and entry["action"] == "구매 문서 대조"
    assert entry["detail"] == {"status":"불일치","counts":{"일치":4,"불일치":1}}
    assert "테스트상호" not in str(entry)


def test_scan_and_purchase_use_only_the_active_user(internal, monkeypatch):
    c, login, _ = internal
    owner, other, admin = login("owner"), login("other"), login("admin")
    prior = set(access.UPLOADS.iterdir())
    old = ERPClient.get_doc

    def document(self, kind, number):
        if kind != "Purchase Receipt":
            return old(self, kind, number)
        if self.user != "owner":
            raise ERPError("권한 제한")
        return {"name":number, "docstatus":1, "supplier":"시험상호",
                "items":[{"item_code":"A", "qty":3, "uom":"Nos"}]}

    monkeypatch.setattr(ERPClient, "get_doc", document)
    question = {"question":"MAT-PRE-2026-00001 입고량", "mode":"erp"}
    assert "시험상호" in c.post("/agent/chat",json=question,headers=owner).text
    denied = c.post("/agent/chat",json=question,headers=other).text
    assert "시험상호" not in denied and '"error"' in denied
    monkeypatch.setattr(main.scans, "recognize", lambda data: {"pages":[{"lines":[], "preview":"시험원본"}]})
    response = c.post("/agent/scan",headers=owner,files={"file":("검토.png",b"png")})
    assert response.status_code == 200 and "no-store" in response.headers["cache-control"]
    body = {"kind":"receipt","confirmed":True,"number":"MAT-PRE-2026-00001",
            "pages":["거래명세서\n공급사 시험상호\n품목코드 수량 단위\nA 3 Nos"]}
    assert c.post("/agent/scan/review",headers=other,json=body).status_code == 502
    checked = c.post("/agent/scan/review",headers=owner,json=body)
    assert "comparison" in checked.json() and "no-store" in checked.headers["cache-control"]
    audit = c.get("/audit-logs",headers=admin).json()
    entries = [r for r in audit if r["action"].startswith("스캔 문서")][:2]
    assert len(entries) == 2 and all(r["actor"]=="owner" for r in entries)
    assert all(set(r["detail"]) <= {"pages","counts"} for r in entries)
    assert "시험원본" not in str(entries) and "시험상호" not in str(entries)
    assert set(access.UPLOADS.iterdir()) == prior


def test_delivery_visibility_is_rechecked_for_saved_requests(internal, monkeypatch):
    c, login, _ = internal
    owner, manager, other = login("owner"), login("manager"), login("sales")
    with SessionLocal() as db:
        db.add(RunAccess(run_id="shipment-scope", owner="owner", teams=["A"], filename="f", expires_at=now()))
        request = ChangeRequest(run_id="shipment-scope", target="Batch/R-2411-07", kind="lot_block",
                                title="t", summary="고객A", actions=[],
                                evidence={"impact": {"shipments": [{"delivery_note": "DN-B", "customer": "고객B"}]},
                                          "review": {"before": {"shipments": [{"delivery_note": "DN-A",
                                                                                "customer": "고객A"}]}}})
        db.add(request)
        db.commit()
        cid = request.id

    permissions = {"owner": ["DN-A", "DN-B"], "manager": ["DN-B"], "sales": ["DN-A", "DN-B"]}
    get_list = ERPClient.get_list

    def rows(self, doctype, **kwargs):
        if doctype == "Delivery Note":
            return [{"name": n} for n in permissions[self.user]]
        return get_list(self, doctype, **kwargs)

    monkeypatch.setattr(ERPClient, "get_list", rows)
    assert [r["id"] for r in c.get("/change-requests", headers=owner).json()] == [cid]
    for h in (manager, other):
        assert c.get("/change-requests", headers=h).json() == []
        assert c.get("/agent/runs/shipment-scope/document", headers=h).status_code == 404
        assert c.post(f"/change-requests/{cid}/approve", json={}, headers=h).status_code == 404
    permissions["manager"].append("DN-A")
    assert len(c.get("/change-requests", headers=manager).json()) == 1
    permissions["owner"] = []
    assert c.get("/change-requests", headers=owner).json() == []


def test_restricted_shipment_stops_approval_and_hides_customer(internal, monkeypatch):
    c, login, _ = internal
    owner = login("owner")
    lot = "R-2411-07"
    rows = [{"item_code": "RD-80", "reference_name": "SE", "batch_no": lot, "qty": -1,
             "reference_doctype": "Stock Entry"},
            {"item_code": "A", "reference_name": "SE", "serial_no": "S", "qty": 1,
             "reference_doctype": "Stock Entry"},
            {"item_code": "A", "reference_name": "DN-HIDDEN", "serial_no": "S", "qty": -1,
             "reference_doctype": "Delivery Note", "customer": "고객정보"}]
    monkeypatch.setattr(ERPClient, "trace_forward", lambda *_: rows)
    monkeypatch.setattr(ERPClient, "get_list", lambda *a, **kw: [])
    impact = c.get(f"/batches/{lot}/impact", headers=owner).json()
    assert impact["summary"]["shipping_restricted"] == 1
    assert "DN-HIDDEN" not in str(impact) and "고객정보" not in str(impact)
    pdf = next(main.SAMPLES.glob("QC-2412-003*.pdf"))
    result = c.post("/agent/runs", headers=owner, files={"file": (pdf.name, pdf.read_bytes())},
                    data={"wait": True}).json()
    assert result["outcome"] == "사람 확인 필요" and "change_request_id" not in result
    assert "고객정보" not in str(result) and "DN-HIDDEN" not in str(result)


def test_cached_shipments_follow_current_visibility_for_duplicate_and_legacy_runs(internal, monkeypatch):
    c, login, _ = internal
    h = login("owner")
    impact = {"robots": [{"serial": "S", "shipped_to": "고객1"}]}
    with SessionLocal() as db:
        for run in ("duplicate", "legacy"):
            db.add(RunAccess(run_id=run, owner="owner", teams=["A"], filename="f", expires_at=now()))
        db.add(ChangeRequest(run_id="legacy", target="Batch/R-2411-07", kind="lot_block", title="t",
                             summary="s", evidence={"document":{"item_code":"RD-80"},"impact":impact}, actions=[]))
        db.commit()
    monkeypatch.setattr(main.graph, "snapshot", lambda _: {
        "impact": impact, "erp": {"batch_no":"R-2411-07", "item_code":"RD-80"}})
    for run in ("duplicate", "legacy"):
        assert c.get("/agent/runs/"+run, headers=h).status_code == 404
    assert c.get("/change-requests", headers=h).json() == []
