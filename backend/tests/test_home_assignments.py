"""홈 배정 목록은 현재 직원의 열린 ToDo와 열람 가능한 업무 원본만 근거로 삼는다."""
import httpx
import pytest

from app import settings
from app.erp import ERPError, ERPPermissionError, ERPSessionExpired
from app.flow.workcases import ROOTS
from app.home_assignments import assignments

USER = {"usr": "staff@example.test", "teams": ["생산부"]}
SENDER = "sender@example.test"


class ERP:
    def __init__(self):
        self.docs = {}
        self.todos = []
        self.errors = {}
        self.calls = []
        self.unlisted = set()

    def add(self, number="PO-1", doctype="Purchase Order", **fields):
        name = f"TODO-{len(self.todos)}"
        self.todos.append({"name": name})
        data = dict(name=name, allocated_to=USER["usr"], status="Open", reference_type=doctype,
                    reference_name=number, owner=SENDER, assigned_by_full_name="가상 배정자",
                    description="공유 금지 메모", priority="Medium")
        self.docs["ToDo", name] = {**data, **fields}
        self.docs[doctype, number] = {"name": number, "doctype": doctype, "customer": "비공개 고객"}
        return name

    def check(self, method, kind, number):
        self.calls.append((method, kind, number))
        if (method, kind) in self.errors:
            raise self.errors[method, kind]

    def get_list(self, kind, *, fields, filters, limit, start=0):
        assert fields == ["name"]
        if kind == "ToDo":
            assert filters == [["allocated_to", "=", USER["usr"]], ["status", "=", "Open"]]
            assert limit == 13
            self.check("list", kind, None)
            return self.todos[start:start + limit]
        number = filters[0][2]
        assert filters == [["name", "=", number]] and limit == 1
        self.check("list", kind, number)
        return [] if number in self.unlisted else [{"name": number}]

    def get_doc(self, kind, name):
        self.check("read", kind, name)
        return self.docs[kind, name]


@pytest.fixture
def erp(monkeypatch):
    monkeypatch.setattr(settings, "TEAMS", {"생산부", "영업부", "품질부"})
    session = ERP()
    session.docs["User", SENDER] = dict(name=SENDER, full_name="가상 배정자",
                                        roles=[{"role": "영업부"}, {"role": "Sales User"}])
    return session


def test_handoff_is_based_on_sender_not_document_type_or_owners(erp):
    erp.add(assigned_by=SENDER, priority="High", date="2026-12-23")
    erp.add("WO-1", "Work Order", assigned_by=USER["usr"])
    erp.add("DN-1", "Delivery Note")
    response = assignments(erp, USER)
    assert not response["limited"] and not response["more"]
    first, *others = response["items"]
    assert first["team"] == "구매" and first["from_team"] == "영업부"
    assert first["kind"] == "handoff" and first["title"] == "발주서" and first["number"] == "PO-1"
    assert first["priority"] == "high" and first["due"] == "2026-12-23"
    assert all(row["kind"] == "assigned" and not row["from_team"] for row in others)
    assert all(row["reason"] and row["action"] for row in response["items"])
    assert set(first) == {"team", "number", "kind", "title", "reason", "action", "due", "priority", "from_team"}
    for value in (SENDER, USER["usr"], "TODO-", "가상 배정자", "공유 금지 메모", "비공개 고객"):
        assert value not in str(response)


def test_all_workflows_have_specific_guidance(erp):
    for team, doctype in ROOTS.items():
        erp.add(team + "-1", doctype)
    rows = assignments(erp, USER)["items"]
    assert {r["team"] for r in rows} == set(ROOTS)
    assert len({r["action"] for r in rows}) == len(ROOTS)
    for row in rows:
        kind, number = ROOTS[row["team"]], row["number"]
        assert ("list", kind, number) in erp.calls and ("read", kind, number) in erp.calls


def test_completed_reassigned_and_unsupported_are_not_followed(erp):
    erp.add("CLOSED", status="Closed", assigned_by=SENDER)
    erp.add("OTHER", allocated_to=SENDER)
    erp.add("UNSUPPORTED", "Sales Invoice")
    erp.add("BAD/NUMBER")
    assert assignments(erp, USER) == {"items": [], "limited": True, "more": False}
    assert all(kind == "ToDo" for _, kind, _ in erp.calls)


@pytest.mark.parametrize("operation", [
    ("list", "ToDo"), ("read", "ToDo"), ("list", "Purchase Order"), ("read", "Purchase Order"),
])
def test_inaccessible_assignments_hide_document_and_sender(erp, operation):
    erp.add("HIDDEN", assigned_by=SENDER)
    erp.errors[operation] = ERPPermissionError("HIDDEN")
    assert assignments(erp, USER) == {"items": [], "limited": True, "more": False}
    assert not any(kind == "User" for _, kind, _ in erp.calls)


def test_root_must_be_listed_and_identical_to_reference(erp):
    erp.add("HIDDEN")
    erp.add("MISMATCH")
    erp.add("OK")
    erp.unlisted.add("HIDDEN")
    erp.docs["Purchase Order", "MISMATCH"]["name"] = "OTHER"
    result = assignments(erp, USER)
    assert result["limited"] and [r["number"] for r in result["items"]] == ["OK"]
    assert ("read", "Purchase Order", "HIDDEN") not in erp.calls


def test_unreadable_or_ambiguous_role_never_infers_sending_department(erp):
    erp.add(assigned_by=SENDER)
    erp.errors["read", "User"] = ERPPermissionError()
    first, = assignments(erp, USER)["items"]
    assert first["kind"] == "handoff" and first["from_team"] is None
    erp.errors.clear()
    erp.docs["User", SENDER]["roles"].append({"role": "생산부"})
    assert assignments(erp, USER)["items"][0]["from_team"] is None
    erp.docs["User", SENDER]["roles"] = [{"role": "품질부"}]
    assert assignments(erp, USER)["items"][0]["from_team"] == "품질부"


def test_duplicate_tasks_merge_handoff_earliest_due_and_urgent_flag(erp):
    erp.add(date="2026-12-10", priority="High")
    erp.add(assigned_by=SENDER, date="2026-12-17")
    erp.add(assigned_by=SENDER, date="2026-02-30")
    erp.add("PO-2", assigned_by=SENDER, date="2026-12-14", priority="High")
    erp.add("PO-3", assigned_by=SENDER, date="2026-12-04")
    erp.add("PO-4", assigned_by=SENDER, date="자유 입력")
    erp.add("PO-5", priority="High")
    rows = assignments(erp, USER)["items"]
    assert [r["number"] for r in rows] == ["PO-1", "PO-2", "PO-3", "PO-4", "PO-5"]
    assert rows[0]["kind"] == "handoff" and rows[0]["from_team"] == "영업부"
    assert rows[0]["priority"] == "high" and rows[0]["due"] == "2026-12-10"
    assert rows[3]["due"] is None and rows[3]["priority"] == "normal"
    assert erp.calls.count(("read", "Purchase Order", "PO-1")) == 1
    assert erp.calls.count(("read", "User", SENDER)) == 1


def test_handoffs_from_several_departments_have_no_single_origin(erp):
    erp.add(assigned_by=SENDER)
    erp.add(assigned_by="other")
    erp.docs["User", "other"] = {"name": "other", "roles": [{"role": "품질부"}]}
    row, = assignments(erp, USER)["items"]
    assert row["kind"] == "handoff" and row["from_team"] is None


def test_twelve_items_only_and_no_extra_detail(erp):
    for i in range(15):
        erp.add(f"PO-{i}")
    response = assignments(erp, USER)
    assert len(response["items"]) == 12 and response["more"] and not response["limited"]
    assert ("read", "ToDo", "TODO-12") not in erp.calls


def test_missing_login_does_not_query_erp(erp):
    assert assignments(erp, {}) == {"items": [], "limited": True, "more": False}
    assert assignments(erp, {"usr": "Guest"}) == {"items": [], "limited": True, "more": False}
    assert not erp.calls
    assert assignments(erp, USER) == {"items": [], "limited": False, "more": False}


@pytest.mark.parametrize("operation, error", [
    (("list", "ToDo"), ERPSessionExpired()),
    (("read", "ToDo"), ERPError()),
    (("list", "Purchase Order"), httpx.ReadTimeout("timeout")),
    (("read", "Purchase Order"), ERPSessionExpired()),
    (("read", "User"), ERPSessionExpired()),
])
def test_session_or_connection_failure_does_not_appear_as_no_tasks(erp, operation, error):
    erp.add(assigned_by=SENDER)
    erp.errors[operation] = error
    with pytest.raises(type(error)):
        assignments(erp, USER)
