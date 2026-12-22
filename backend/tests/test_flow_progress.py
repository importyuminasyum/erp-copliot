from datetime import datetime, timezone

import pytest

from app import auth, settings
from app.erp import ERPError, ERPPermissionError, ERPSessionExpired
from app.flow_progress import with_progress, request_day, LIMIT


class Personal:
    def __init__(self):
        self.task = dict(doctype="ToDo", name="T", status="Open", reference_type="Purchase Order",
                         reference_name="PO", allocated_to="self", assigned_by="other", date="2026-12-21")
        self.deny = None
        self.rows = [{"name": "T"}]
        self.names = []

    def get_list(self, doctype, *, filters, fields, limit):
        if doctype == "ToDo":
            assert ["allocated_to", "=", "self"] in filters and ["status", "=", "Open"] in filters
            assert fields == ["name"]
            self.names = next((v for k, op, v in filters if k == "reference_name"), [])
            return self.rows
        if self.deny == "list":
            return []
        return [{"name": filters[0][-1]}]

    def get_doc(self, doctype, name):
        if self.deny == doctype:
            raise ERPPermissionError("restricted")
        if doctype == "ToDo":
            return self.task
        if doctype == "User":
            return {"name": name, "roles": [{"role": "생산"}]}
        return {"name": name, "doctype": doctype}


@pytest.fixture
def erp(monkeypatch):
    monkeypatch.setattr(settings, "PRODUCTION", True)
    monkeypatch.setattr(settings, "TEAMS", {"생산", "구매"})
    monkeypatch.setattr(auth, "current", lambda: {"usr": "self", "teams": ["구매"]})
    return Personal()


def state(erp):
    return with_progress(erp, {"docs": [{"kind":"purchase_order","numbers":["PO"]}]})["progress"]


def test_scoped_minimal_task(erp):
    erp.rows *= 2
    progress = state(erp)
    assert erp.names == ["PO"]
    assert progress["tasks"] == [dict(kind="purchase_order", number="PO", from_team="생산", to_team="구매",
                                      handoff=True, due="2026-12-21")]
    assert "other" not in str(progress)
    assert with_progress(erp, {"team":"구매", "number":"PO", "steps":[]})["progress"] == progress


@pytest.mark.parametrize("change", [
    {"allocated_to":"another"}, {"reference_type":"Work Order"}, {"reference_name":"other"},
    {"status":"Closed"}, {"doctype":"User"}, {"name":"not-this-task"},
])
def test_cannot_mix_users_states_or_same_number(erp, change):
    erp.task.update(change)
    assert state(erp)["tasks"] == []


@pytest.mark.parametrize("deny", ["ToDo", "Purchase Order", "list"])
def test_recheck_both_permissions(erp, deny):
    erp.deny = deny
    result = state(erp)
    assert result["limited"] and not result["tasks"]


def test_unverified_sender_and_due_date(erp):
    erp.deny = "User"
    erp.task["date"] = "2026-02-30"
    row, = state(erp)["tasks"]
    assert row["handoff"] and row["from_team"] is None and row["due"] is None
    erp.task["assigned_by"] = "self"
    assert not state(erp)["tasks"][0]["handoff"]


def test_partial_lookup_and_expired_session(erp, monkeypatch):
    erp.rows *= LIMIT + 1
    assert state(erp)["limited"]
    def fail(*args, **kwargs):
        raise error
    monkeypatch.setattr(erp, "get_list", fail)
    error = ERPError()
    assert state(erp)["error"]
    error = ERPSessionExpired()
    with pytest.raises(ERPSessionExpired):
        state(erp)


def test_shared_mode_uses_no_account_tasks(erp, monkeypatch):
    monkeypatch.setattr(settings, "PRODUCTION", False)
    assert state(erp)["scope"] == "documents" and not erp.names


def test_item_assignment_is_separate_from_design_file(erp):
    erp.task.update(reference_name="JM", reference_type="Item")
    p = with_progress(erp, {"docs": [{"kind":"drawing","item_code":"JM","numbers":["file.pdf"]}]})
    assert erp.names == ["JM"] and p["progress"]["tasks"][0]["kind"] == "item"


def test_approval_uses_same_local_day_for_sqlite_and_aware_dates():
    instant = datetime(2026,12,18,23,45,tzinfo=timezone.utc)
    assert request_day(instant.replace(tzinfo=None)) == request_day(instant) == instant.astimezone().date().isoformat()
    assert request_day(None) is None
