"""홈 요약에서 영역별로 이어 읽을 때 ERP 정렬·조회 범위·원본 대조를 함께 검증한다."""
from collections import defaultdict
import json

import pytest
from fastapi.testclient import TestClient

from app import auth, main, settings
from app.erp import ERPClient, ERPError, ERPPermissionError, ERPSessionExpired

PAGE = "/home/inbox/page"


class Pages(ERPClient):
    """실제 ERPClient.get_list가 보내는 조건으로 메모리상의 행만 조회한다."""
    def __init__(self):
        self.docs = defaultdict(dict)
        self.overrides = {}
        self.lists = []
        self.reads = []
        self.account = "worker"

    def add_tasks(self, count, user="worker", *, same_item=False):
        for i in reversed(range(count)):
            name = f"{user}-T{i:02}"
            item = f"{user}-I{0 if same_item else i:02}"
            self.docs["Item"][item] = dict(name=item)
            self.docs["ToDo"][name] = dict(name=name, status="Open", allocated_to=user, modified="v1",
                                          reference_type="Item", reference_name=item)

    def add_documents(self, kind, prefix, drafts, active=0):
        for state, count in enumerate((drafts, active)):
            for i in reversed(range(count)):
                number = f"{prefix}-{state}-{i:02}"
                row = dict(name=number, docstatus=state, owner="worker", status="Draft")
                if state and kind == "Work Order":
                    row.update(status="In Process", qty=5, produced_qty=3)
                elif state and kind == "Purchase Order":
                    row.update(status="To Receive", per_received=10)
                self.docs[kind][number] = row

    def _request(self, method, path, **kwargs):
        assert method == "GET"
        if path.endswith("get_logged_user"):
            return {"message": self.account}
        kind = path.split("/")[-1]
        params = kwargs["params"]
        assert json.loads(params["fields"]) == ["name"]
        filters = json.loads(params["filters"])
        start, limit = params.get("limit_start", 0), params["limit_page_length"]
        if limit > 1:
            assert "limit_start" in params and params["order_by"] == "name asc"
            assert limit == (13 if kind == "ToDo" else 5)
            self.lists.append((kind, start))
        rows = sorted(self.docs[kind].values(), key=lambda row: row["name"])
        for key, op, value in filters:
            if op == "=":
                rows = [r for r in rows if r.get(key) == value]
            elif op == "in":
                rows = [r for r in rows if r.get(key) in value]
            elif op == ">":
                rows = [r for r in rows if r[key] > value]
            elif op == "<":
                rows = [r for r in rows if r[key] < value]
            else:
                raise AssertionError(op)
        return {"data": [{"name": r["name"]} for r in rows[start:start + limit]]}

    def get_doc(self, kind, name):
        self.reads.append((kind, name))
        change = self.overrides.get(name, {})
        if isinstance(change, Exception):
            raise change
        return {**self.docs[kind][name], **change}


@pytest.fixture
def feed(monkeypatch):
    erp = Pages()
    monkeypatch.setattr(settings, "PRODUCTION", True)
    monkeypatch.setattr(settings, "ENV", "production")

    def resolve(token):
        if token not in ("worker", "other"):
            raise auth.AuthError(401, "로그인이 필요합니다.")
        return erp, {"usr": token, "teams": ["부서"], "can_approve": token == "worker"}

    monkeypatch.setattr(auth, "resolve", resolve)
    return TestClient(main.app, headers={"Authorization": "Bearer worker"}), erp


def load(client, section, **params):
    response = client.get(PAGE, params={"section": section, **params})
    assert response.status_code == 200, response.text
    assert "no-store" in response.headers["cache-control"]
    page = response.json()
    assert page["section"] == section and page["team"] == params.get("team")
    assert page["more"] == bool(page["next"])
    return page


def test_assignment_summary_and_paging_count_raw_tasks_not_grouped_items(feed):
    client, erp = feed
    erp.add_tasks(26, same_item=True)
    first = client.get("/home/inbox").json()["sections"]["assignments"]
    assert first["next"] and len(first["items"]) == 1
    erp.lists.clear()
    first_page = load(client, "assignments")
    assert first_page["items"] == first["items"] and first_page["next"] == first["next"]
    second = load(client, "assignments", cursor=first["next"])
    last = load(client, "assignments", cursor=second["next"])
    assert erp.lists == [("ToDo", 0), ("ToDo", 12), ("ToDo", 24)]
    assert not last["more"]
    ids = [t["todo_id"] for page in [first, second, last] for t in page["items"][0]["todos"]]
    assert ids == list(sorted(erp.docs["ToDo"]))
    assert load(client, "assignments", cursor=first["next"]) == second


def test_pending_uses_separate_offsets_for_drafts_and_active_orders(feed):
    client, erp = feed
    erp.add_documents("Work Order", "WO", 9, 1)
    erp.add_documents("Purchase Order", "PO", 1, 9)
    erp.add_documents("Quality Inspection", "QI", 5)
    erp.add_documents("Delivery Note", "DN", 8)
    first = client.get("/home/inbox").json()["sections"]["pending"]
    assert len(first["items"]) == 16
    erp.lists.clear()
    second = load(client, "pending", cursor=first["next"])
    assert erp.lists == [("Work Order", 3), ("Work Order", 1), ("Purchase Order", 1),
                         ("Purchase Order", 3), ("Quality Inspection", 4), ("Delivery Note", 4)]
    last = load(client, "pending", cursor=second["next"])
    numbers = [r["number"] for page in [first, second, last] for r in page["items"]]
    assert len(numbers) == len(set(numbers)) == 33 and not last["more"]
    assert load(client, "pending")["items"] == first["items"]


def test_empty_restricted_page_can_continue_and_each_type_reads_only_its_documents(feed):
    client, erp = feed
    erp.add_documents("Quality Inspection", "QI", 6)
    erp.add_tasks(2)
    erp.overrides.update({f"QI-0-{i:02}": ERPPermissionError() for i in range(4)})
    first = load(client, "pending", team="품질")
    assert not first["items"] and first["limited"] and first["more"]
    erp.overrides["QI-0-04"] = {"owner": "other"}
    second = load(client, "pending", team="품질", cursor=first["next"])
    assert [r["number"] for r in second["items"]] == ["QI-0-05"]
    assert erp.lists == [("Quality Inspection", 0), ("Quality Inspection", 4)]
    assert len(erp.reads) == 6


def test_next_page_is_scoped_again_and_completed_items_are_not_returned(feed):
    client, erp = feed
    erp.add_tasks(15)
    erp.add_tasks(13, "other")
    first = load(client, "assignments")
    assert first["can_review"] and first["teams"] == ["부서"] and first["scope"] == "personal"
    erp.overrides["worker-T12"] = {"status": "Closed"}
    erp.overrides["worker-T13"] = {"allocated_to": "other"}
    erp.overrides["worker-I14"] = ERPPermissionError()
    second = load(client, "assignments", cursor=first["next"])
    assert not second["items"] and second["limited"]
    client.headers["Authorization"] = "Bearer other"
    other = load(client, "assignments", cursor=first["next"])
    assert not other["can_review"] and [r["number"] for r in other["items"]] == ["other-I12"]
    client.headers.clear()
    assert client.get(PAGE, params={"section": "assignments", "cursor": first["next"]}).status_code == 401


def test_repeated_page_rechecks_status_and_reports_session_and_connection_errors(feed):
    client, erp = feed
    erp.add_documents("Purchase Order", "PO", 0, 5)
    query = dict(team="구매", cursor=load(client, "pending", team="구매")["next"])
    erp.overrides["PO-1-04"] = {"per_received": 100}
    assert not load(client, "pending", **query)["items"]
    erp.overrides["PO-1-04"] = ERPError("일시 오류")
    assert load(client, "pending", **query)["error"]
    erp.overrides["PO-1-04"] = ERPSessionExpired()
    assert client.get(PAGE, params={"section": "pending", **query}).status_code == 401
    erp.overrides.clear()
    assert len(load(client, "pending", **query)["items"]) == 1


@pytest.mark.parametrize("params", [
    {"section": "pending", "team": "설계"}, {"section": "assignments", "team": "구매"},
    {"section": "other"}, {"section": "assignments", "cursor": "v1.assignments.all.-1"},
    {"section": "assignments", "cursor": "v1.assignments.all.2147483648"},
    {"section": "pending", "team": "생산", "cursor": "v1.pending.구매.2.2"},
    {"section": "pending", "cursor": "v1.assignments.all.12"},
    {"section": "pending", "cursor": "v1.pending.all.2.2"},
])
def test_invalid_page_parameters_do_not_trigger_erp_queries(feed, params):
    client, erp = feed
    assert client.get(PAGE, params=params).status_code == 422
    assert not erp.lists and not erp.reads


def test_demo_uses_current_shared_account_on_each_page(feed, monkeypatch):
    client, erp = feed
    monkeypatch.setattr(settings, "PRODUCTION", False)
    monkeypatch.setattr(main, "get_erp", lambda: erp)
    erp.add_tasks(13)
    erp.add_tasks(13, "other")
    page = load(client, "assignments")
    assert page["scope"] == "shared" and "todos" not in page["items"][0]
    erp.account = "other"
    assert load(client, "assignments", cursor=page["next"])["items"][0]["number"] == "other-I12"
