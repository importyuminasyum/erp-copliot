"""부서 검색은 ERP 권한을 부여하지 않고, 현재 계정으로 원본이 확인된 업무에만 연결한다."""
import pytest
from fastapi.testclient import TestClient

from app import auth, main, search, settings
from app.erp import ERPError, ERPPermissionError, ERPSessionExpired

CASES = [
    ("설계", "Item", "품목", "item_name"),
    ("생산", "Work Order", "작업 지시", "production_item"),
    ("구매", "Purchase Order", "발주서", "supplier"),
    ("품질", "Quality Inspection", "검사", "item_code"),
    ("영업", "Delivery Note", "출하", "customer"),
]


class Records:
    def __init__(self):
        self.lists, self.reads = [], []
        self.list_error = None
        self.changed = {}
        self.rows = {
            dt: {"AX-1": {field: "일반"}, "AX-2": {field: "AX-거래"}, "NO-3": {field: "AX-상세"}}
            for dt, _, field in search.INDEX
        }

    def get_list(self, doctype, *, fields, filters, limit):
        (key, op, value), = filters
        if op == "in":
            return []
        assert op == "like" and limit == 6
        self.lists.append((doctype, fields, key, value))
        if self.list_error and self.list_error[0] == key:
            raise self.list_error[1]
        return [{"name": n, **row} for n, row in self.rows[doctype].items()
                if value.strip("%") in (n if key == "name" else row[key])][:limit]

    def get_doc(self, doctype, number):
        self.reads.append((doctype, number))
        change = self.changed.get(number, {})
        if isinstance(change, Exception):
            raise change
        return {"name": number, "doctype": doctype, **self.rows[doctype][number], **change}


@pytest.fixture
def scoped(monkeypatch):
    erp = Records()

    def resolve(token):
        if token != "personal":
            raise auth.AuthError(401, "로그인 필요")
        return erp, {"usr": "직원", "teams": ["실제 ERP의 역할"], "can_approve": False}

    monkeypatch.setattr(settings, "PRODUCTION", True)
    monkeypatch.setattr(auth, "resolve", resolve)
    return TestClient(main.app, headers={"authorization": "Bearer personal"}), erp


@pytest.mark.parametrize("team,doctype,label,field", CASES)
def test_team_queries_only_number_and_matching_field(scoped, monkeypatch, team, doctype, label, field):
    client, erp = scoped
    monkeypatch.setattr(search, "SessionLocal", lambda: pytest.fail("부서 검색에서 성적서를 조회했습니다."))
    result = client.get("/search", params={"q": " AX ", "team": team})
    assert result.status_code == 200 and "no-store" in result.headers["cache-control"]
    data = result.json()
    assert not data["unavailable"] and not data["limited"]
    assert erp.lists == [(doctype, ["name", field], key, "%AX%") for key in ("name", field)]
    assert erp.reads == [(doctype, n) for n in ["AX-1", "AX-2", "NO-3"]]
    assert [r["detail"] for r in data["items"]] == ["일반", "AX-거래", "AX-상세"]
    for r in data["items"]:
        assert r["team"] == team and r["kind"] == label
        assert r["item"] == r["name"] if team == "설계" else r["trace"] is True


def test_unfiltered_search_keeps_all_types_and_only_five_workflow_links(scoped):
    client, erp = scoped
    rows = client.get("/search?q=AX").json()["items"]
    assert {r["kind"] for r in rows} == {label for _, label, _ in search.INDEX}
    assert {r["kind"]: r["team"] for r in rows if "team" in r} == {label: team for team, _, label, _ in CASES}
    assert {dt for dt, _ in erp.reads} == {dt for _, dt, _, _ in CASES}
    assert next(r for r in rows if r["kind"] == "LOT")["lot"] == "AX-1"
    assert next(r for r in rows if r["kind"] == "제품")["item"] == "일반"


@pytest.mark.parametrize("change", [
    ERPPermissionError("열람 제한"), KeyError("삭제됨"), ERPError("원본 조회 실패"),
    {"name": "다른 번호"}, {"doctype": "Sales Order"}, {"doctype": None}, {"supplier": "바뀐 공급사"},
])
def test_unverified_root_never_shows_list_value(scoped, change):
    client, erp = scoped
    url = "/search?q=AX&team=구매"
    assert "AX-거래" in client.get(url).text
    erp.changed["AX-2"] = change
    r = client.get(url)
    assert r.status_code == 200 and "AX-2" not in r.text and "AX-거래" not in r.text
    assert r.json()["unavailable"] == ["발주서"] and not r.json()["limited"]
    assert [i["name"] for i in r.json()["items"]] == ["AX-1", "NO-3"]


def test_list_permission_and_actual_zero_are_distinct(scoped):
    client, erp = scoped
    url = "/search?q=없음&team=영업"
    assert client.get(url).json() == {"items": [], "unavailable": [], "limited": False}
    erp.list_error = ("name", ERPPermissionError())
    assert client.get(url).json() == {"items": [], "unavailable": ["출하"], "limited": False}
    assert not erp.reads


def test_limited_results_fill_from_visible_records_and_deduplicate_errors(scoped):
    client, erp = scoped
    erp.rows["Work Order"] = {f"AX-{i}": {"production_item": "품번"} for i in range(8)}
    erp.changed["AX-0"] = ERPPermissionError()
    erp.list_error = ("production_item", ERPError("제한"))
    result = client.get("/search?q=AX&team=생산").json()
    assert result["limited"] and result["unavailable"] == ["작업 지시"]
    assert [r["name"] for r in result["items"]] == [f"AX-{i}" for i in range(1, 6)]


@pytest.mark.parametrize("where", ["name", "item_code", "doc"])
def test_expired_session_is_not_a_partial_result(scoped, where):
    client, erp = scoped
    if where == "doc":
        erp.changed["AX-2"] = ERPSessionExpired()
    else:
        erp.list_error = (where, ERPSessionExpired())
    response = client.get("/search?q=AX&team=품질")
    assert response.status_code == 401 and "items" not in response.json()


@pytest.mark.parametrize("q,team,status", [("A", "설계", 400), ("AB%", "생산", 400),
                                          ("A" * 81, "품질", 400), ("AX", "공급사", 422)])
def test_invalid_parameters_do_not_start_search(scoped, q, team, status):
    client, erp = scoped
    assert client.get("/search", params={"team": team, "q": q}).status_code == status and not erp.lists


def test_shared_mode_keeps_list_only_contract(scoped, monkeypatch):
    client, erp = scoped
    monkeypatch.setattr(settings, "PRODUCTION", False)
    monkeypatch.setattr(main, "get_erp", lambda: erp)
    result = client.get("/search?q=AX").json()
    assert result["items"] and all("team" not in row for row in result["items"]) and not erp.reads
