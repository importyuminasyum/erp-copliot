"""변경 요청의 검색·페이지·단건 권한과 요청별 감사 범위를 임시 DB로 검증한다."""
import datetime as dt

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import access, auth, main, settings
from app.db import Base, ChangeRequest, RunAccess, log, now


@pytest.fixture
def sessions(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'history.db'}")
    Base.metadata.create_all(engine)
    factory = sessionmaker(engine)
    monkeypatch.setattr(main, "SessionLocal", factory)
    monkeypatch.setattr(access, "SessionLocal", factory)
    yield factory
    engine.dispose()


def request_row(number, status="대기", lot="R-2411-07", title=None):
    return ChangeRequest(id=number, run_id=f"{number:012x}", title=title or f"검토 {number}",
                         target="Batch/" + lot, status=status, summary="", kind="lot_block", actions=[],
                         evidence={"document": {"doc_no": f"QC-2412-{number:03}"}})


@pytest.fixture
def client(sessions):
    with sessions.begin() as db:
        db.add_all([request_row(1), request_row(2, "반영 확인 필요"), request_row(3, "승인·반영"),
                    request_row(4, "부분 반영"), request_row(5, "거절"), request_row(6, "반영 실패"),
                    request_row(10, "대기", "R-2412-03", "공차 10% / RD_80")])
    return TestClient(main.app)


def ids(client, **params):
    response = client.get("/change-requests", params=params)
    assert response.status_code == 200
    return [row["id"] for row in response.json()]


def test_active_first_and_status_filters(client):
    assert ids(client) == [10, 4, 2, 1, 6, 5, 3]
    assert ids(client, filter="pending") == [10, 1]
    assert ids(client, filter="applied") == [3]
    assert ids(client, filter="recovery") == [4, 2]
    assert ids(client, filter="recovery", q="qc-2412-002") == [2]
    assert ids(client, q="  r-2411-07 ", offset=2, limit=2) == [1, 6]
    assert ids(client, offset=90) == []


def test_exact_target_with_state_and_search(client):
    assert ids(client, filter="pending", target="Batch/R-2411-07") == [1]
    assert ids(client, target="Batch/R-2411-07", q="QC-2412-004") == [4]
    for target in ("Batch/R-2411", "R-2411-07", "Batch/R-2411-%", "", "Batch/r-2411-07"):
        assert ids(client, target=target) == []


@pytest.mark.parametrize("number", [2**63, -(2**63) - 1])
def test_request_id_outside_database_range(client, number):
    assert client.get(f"/change-requests/{number}").status_code == 404
    assert client.get("/audit-logs", params={"request_id": number}).json() == []


@pytest.mark.parametrize("query, expected", [
    ("#1", [1]), ("#11", []), (" 제목 없음 ", []), ("공차", [10]), ("QC-2412-010", [10]),
    ("%", [10]), ("_", [10]), ("10% / rd_80", [10]), ("QC%010", []), ("r-241_-03", []),
])
def test_literal_search(client, query, expected):
    assert ids(client, q=query) == expected


@pytest.mark.parametrize("params", [{"filter": "oops"}, {"offset": -1}, {"limit": 0}, {"limit": 102}])
def test_invalid_filters_and_paging(client, params):
    assert client.get("/change-requests", params=params).status_code == 422


def test_filter_search_and_detail_beyond_first_page(client, sessions):
    with sessions.begin() as db:
        db.add_all(request_row(i) for i in range(11, 121))
    first = ids(client)
    assert len(first) == 100 and first == list(range(120, 20, -1))
    assert len(ids(client, limit=101)) == 101
    assert client.get("/change-requests/summary").json() == {"pending": 112, "recovery": 2, "applied": 1}
    assert ids(client, offset=100, limit=3) == [20, 19, 18]
    assert ids(client, filter="applied") == [3]
    assert ids(client, q="QC-2412-001") == [1]
    assert client.get("/change-requests/1").json() == client.get("/change-requests", params={"q": "#1"}).json()[0]
    assert client.get("/change-requests/999").status_code == 404


@pytest.fixture
def staff(client, sessions, monkeypatch):
    """사용자가 읽을 수 있는 LOT와 전표만 모의 ERP가 반환한다."""
    with sessions.begin() as db:
        for row in db.query(ChangeRequest):
            db.add(RunAccess(run_id=row.run_id, owner="owner" if row.id != 4 else "other",
                             teams=["quality"], filename="test.pdf", expires_at=now() + dt.timedelta(days=1)))
        hidden = db.get(ChangeRequest, 2)
        hidden.evidence = {"impact": {"shipments": [{"delivery_note": "hidden"}]}}

    class Reader:
        def get_list(self, doctype, *, filters, **kw):
            assert doctype in ("Batch", "Delivery Note")
            return [{"name": name} for name in filters[0][2] if name == "R-2411-07"]

    def resolve(key):
        if key not in {"owner", "auditor"}:
            raise auth.AuthError(401, "로그인이 필요합니다.")
        return Reader(), {"usr": key, "can_approve": False, "can_audit": key == "auditor", "teams": []}

    monkeypatch.setattr(settings, "PRODUCTION", True)
    monkeypatch.setattr(auth, "resolve", resolve)
    return client


def test_summary_and_target_use_request_visibility(staff):
    path = "/change-requests/summary"
    assert staff.get(path).status_code == 401
    staff.headers["Authorization"] = "Bearer owner"
    assert staff.get(path).json() == {"pending": 1, "recovery": 0, "applied": 1}
    assert ids(staff, target="Batch/R-2412-03") == []
    assert ids(staff, target="Batch/R-2411-07", filter="recovery") == []
    assert staff.get("/audit-logs", params={"request_id": 2**63}).status_code == 403
    staff.headers["Authorization"] = "Bearer auditor"
    assert staff.get(path).json() == {"pending": 0, "recovery": 0, "applied": 0}


def test_scope_before_paging_and_detail(staff):
    assert staff.get("/change-requests/1").status_code == 401
    staff.headers["Authorization"] = "Bearer owner"
    assert ids(staff, limit=1) == [1]
    assert ids(staff, offset=1, limit=1) == [6]
    assert ids(staff, filter="recovery") == []
    assert ids(staff, q="QC-2412-004") == []
    assert staff.get("/change-requests/1").json()["id"] == 1
    missing = staff.get("/change-requests/999")
    assert missing.status_code == 404
    for hidden_id in (2, 4, 10):  # 전표 제한, 타인 소유, LOT 제한
        assert ids(staff, q=f"#{hidden_id}") == []
        response = staff.get(f"/change-requests/{hidden_id}")
        assert response.status_code == 404 and response.json() == missing.json()


def test_auditor_sees_only_related_events_even_without_request_access(staff, sessions):
    with sessions.begin() as db:
        first, other = db.get(ChangeRequest, 1), db.get(ChangeRequest, 2)
        assert first.target == other.target
        log(db, "등록자", "원본 등록", first.run_id)
        log(db, "AI", "변경 요청 생성", first.target, change_request_id=first.id)
        log(db, "타인", "원본 등록", other.run_id)
        log(db, "기타", "별도 처리", first.run_id)
        log(db, "담당", "원본 열람 요청", first.run_id)
        log(db, "승인자", "변경 요청 승인", first.target, change_request_id=first.id)
        log(db, "AI", "ERP 반영", first.target, change_request_id=first.id)
        log(db, "등록자", "원본 PDF 삭제", first.run_id)
        for _ in range(201):
            log(db, "타인", "ERP 재확인 요청", other.target, change_request_id=other.id)
    path = "/audit-logs?request_id=1"
    assert staff.get(path).status_code == 401
    staff.headers["Authorization"] = "Bearer owner"
    assert staff.get(path).status_code == 403
    staff.headers["Authorization"] = "Bearer auditor"
    assert staff.get("/change-requests/1").status_code == 404
    assert len(staff.get("/audit-logs").json()) == 200
    assert staff.get("/audit-logs?request_id=999").json() == []
    logs = staff.get(path).json()
    assert [r["action"] for r in logs] == [
        "원본 PDF 삭제", "ERP 반영", "변경 요청 승인", "원본 열람 요청", "변경 요청 생성", "원본 등록",
    ]
