"""ERPNext REST API 클라이언트.

읽기 전용 함수만 둡니다. ERP 쓰기는 승인된 변경 요청 처리 쪽에서만 합니다.
"""
import json
import os
from contextvars import ContextVar
from functools import lru_cache

from . import settings

import httpx


class ERPError(RuntimeError):
    pass


class ERPPermissionError(ERPError):
    """ERP가 현재 사용자의 요청을 명시적으로 거절했다."""


class ERPSessionExpired(ERPError):
    """ERP 세션이 만료되었거나 사용자가 로그아웃했다."""


class ERPClient:
    def __init__(self, url: str, user: str, password: str):
        self.url = url.rstrip("/")
        self.user = user
        self.password = password
        # localhost ERPNext에 회사 프록시를 거치지 않도록 trust_env=False
        self.http = httpx.Client(base_url=self.url, timeout=30, trust_env=False)
        self._logged_in = False

    def _login(self) -> None:
        if not self.password:
            raise ERPError("ERP 로그인 세션이 만료되었습니다.")
        r = self.http.post("/api/method/login", data={"usr": self.user, "pwd": self.password})
        if r.status_code != 200:
            raise ERPError(f"ERPNext 로그인 실패 ({r.status_code})")
        self._logged_in = True

    def _send(self, method: str, path: str, **kw) -> httpx.Response:
        if not self._logged_in:
            self._login()
        try:
            r = self.http.request(method, path, **kw)
            if r.status_code == 401 and self.password and method == "GET":
                self._login()
                r = self.http.request(method, path, **kw)
        except (RuntimeError, httpx.HTTPError) as exc:
            # 로그아웃이 다른 화면의 조회보다 먼저 끝날 수 있다.
            if self.http.is_closed:
                raise ERPSessionExpired("ERP 세션이 종료되었습니다.") from exc
            raise
        if r.status_code == 401 and not self.password:
            raise ERPSessionExpired("ERP 세션이 종료되었습니다.")
        if r.status_code == 403:
            raise ERPPermissionError("현재 ERP 계정에 이 작업의 권한이 없습니다.")
        return r

    def _response(self, method: str, path: str, **kw) -> httpx.Response:
        r = self._send(method, path, **kw)
        if r.status_code == 404:
            raise KeyError(path)
        if r.status_code != 200:
            raise ERPError(f"ERPNext 오류 {r.status_code}: {r.text[:200]}")
        return r

    def _request(self, method: str, path: str, **kw) -> dict:
        return self._response(method, path, **kw).json()

    def print_view(self, doctype: str, name: str) -> str:
        return self._response("GET", "/printview", params={
            "doctype": doctype, "name": name, "format": "Standard", "no_letterhead": 1,
        }).text

    def get_file(self, file_url: str) -> bytes:
        """첨부 파일 내용 (비공개 파일은 로그인 세션 필요). 업무 흐름에서 문서 본문의 서류 번호를 찾을 때."""
        r = self._send("GET", file_url)
        if r.status_code != 200:
            raise ERPError(f"첨부 파일을 받을 수 없어요 ({r.status_code})")
        return r.content

    def get_doc(self, doctype: str, name: str) -> dict:
        return self._request("GET", f"/api/resource/{doctype}/{name}")["data"]

    def get_list(self, doctype: str, filters: list | None = None, fields: list | None = None, limit: int = 500,
                 parent: str | None = None, *, start: int | None = None, recent: bool = False,
                 posted: bool = False) -> list[dict]:
        params = {"limit_page_length": limit}
        if start is not None:  # 페이지 경계에서 같은 수정 시각의 문서가 섞이지 않도록 고유 키로 정렬
            params.update(limit_start=start, order_by="name asc")
        if recent:
            params["order_by"] = "modified desc, name asc"
        if posted and doctype == "Delivery Note":
            params["order_by"] = "posting_date desc, posting_time desc, name desc"
        if parent:  # 하위 표(예: Quality Inspection Reading)를 읽을 때 상위 문서 종류
            params["parent"] = parent
        if filters:
            params["filters"] = json.dumps(filters)
        if fields:
            params["fields"] = json.dumps(fields)
        return self._request("GET", f"/api/resource/{doctype}", params=params)["data"]

    def run_report(self, report_name: str, filters: dict) -> list[dict]:
        data = self._request(
            "POST", "/api/method/frappe.desk.query_report.run",
            json={"report_name": report_name, "filters": filters},
        )
        return data["message"]["result"]

    def purchase_document(self, kind: str, number: str) -> dict:
        """외부 문서와 대조할 항목만 공통 필드로 변환한다."""
        doctype = {"order": "Purchase Order", "receipt": "Purchase Receipt"}[kind]
        doc = self.get_doc(doctype, number)
        return {
            "number": doc["name"], "status": doc.get("docstatus"), "returned": bool(doc.get("is_return")),
            "supplier": doc.get("supplier"), "supplier_name": doc.get("supplier_name"), "currency": doc.get("currency"),
            "lines": [
                {"idx": r.get("idx"), "item": r.get("item_code"), "qty": r.get("qty"), "uom": r.get("uom"),
                 "rate": r.get("rate"), "amount": r.get("amount"), "lot": r.get("batch_no"),
                 "order": r.get("purchase_order")}
                for r in (doc.get("items") or [])
            ],
        }

    def trace_backward(self, item_code: str, serial: str) -> list[dict]:
        return self.run_report(
            "Serial No and Batch Traceability",
            {"item_code": item_code, "serial_nos": [serial], "traceability_direction": "Backward"},
        )

    def trace_forward(self, item_code: str, batch_no: str) -> list[dict]:
        return self.run_report(
            "Serial No and Batch Traceability",
            {"item_code": item_code, "batches": [batch_no], "traceability_direction": "Forward"},
        )

    def batch_comments(self, lot: str, marker: str) -> list[dict]:
        """ERP 문서 화면에서 해당 LOT의 댓글만 확인한다. 확인 실패 시 재등록하지 않는다."""
        info = self._request("GET", "/api/method/frappe.desk.form.load.get_docinfo",
                             params={"doctype": "Batch", "name": lot}).get("docinfo")
        if not isinstance(info, dict) or info.get("doctype") != "Batch" or info.get("name") != lot:
            raise ERPError("ERP 댓글의 대상 LOT를 확인할 수 없습니다.")
        comments = info.get("comments")
        if not isinstance(comments, list) or not all(
            isinstance(row, dict) and row.get("name") and isinstance(row.get("content"), str)
            for row in comments
        ):
            raise ERPError("ERP 댓글 목록을 확인할 수 없습니다.")
        return [row for row in comments if marker in row["content"]]

    # ---- 쓰기: 사람이 승인한 변경 요청을 반영할 때만 호출 (app/changes.py) ----

    def set_batch_disabled(self, batch_no: str, disabled: bool) -> dict:
        return self._request("PUT", f"/api/resource/Batch/{batch_no}", json={"disabled": 1 if disabled else 0})["data"]

    def add_comment(self, doctype: str, name: str, text: str) -> dict:
        # ERPNext 문서 화면과 동일한 API가 현재 세션의 문서 권한과 작성자를 확인한다.
        row = self._request("POST", "/api/method/frappe.desk.form.utils.add_comment", json={
            "reference_doctype": doctype, "reference_name": name, "content": text,
            "comment_email": self.user, "comment_by": self.user,
        })["message"]
        if row.get("reference_doctype") != doctype or row.get("reference_name") != name:
            raise ERPError("ERP 댓글의 대상 문서가 일치하지 않습니다.")
        return row


active_client: ContextVar[ERPClient | None] = ContextVar("erp_client", default=None)


def get_erp() -> ERPClient:
    if settings.PRODUCTION:
        client = active_client.get()
        if client is None:
            raise ERPError("ERP 로그인이 필요합니다.")
        return client
    return _demo_client()


@lru_cache
def _demo_client() -> ERPClient:
    password = os.environ.get("ERP_PASSWORD")
    if not password:
        raise ERPError("ERP_PASSWORD 환경 변수가 없습니다 (.env 확인)")
    return ERPClient(
        os.environ.get("ERP_URL", "http://localhost:8080"),
        os.environ.get("ERP_USER", "Administrator"),
        password,
    )
