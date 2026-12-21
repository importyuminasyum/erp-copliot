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

    def _response(self, method: str, path: str, **kw) -> httpx.Response:
        if not self._logged_in:
            self._login()
        r = self.http.request(method, path, **kw)
        if r.status_code in (401, 403):  # 세션 만료 시 한 번 재로그인
            self._login()
            r = self.http.request(method, path, **kw)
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
        if not self._logged_in:
            self._login()
        r = self.http.get(file_url)
        if r.status_code in (401, 403):
            self._login()
            r = self.http.get(file_url)
        if r.status_code != 200:
            raise ERPError(f"첨부 파일을 받을 수 없어요 ({r.status_code})")
        return r.content

    def get_doc(self, doctype: str, name: str) -> dict:
        return self._request("GET", f"/api/resource/{doctype}/{name}")["data"]

    def get_list(self, doctype: str, filters: list | None = None, fields: list | None = None, limit: int = 500,
                 parent: str | None = None) -> list[dict]:
        params = {"limit_page_length": limit}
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

    # ---- 쓰기: 사람이 승인한 변경 요청을 반영할 때만 호출 (app/changes.py) ----

    def set_batch_disabled(self, batch_no: str, disabled: bool) -> dict:
        return self._request("PUT", f"/api/resource/Batch/{batch_no}", json={"disabled": 1 if disabled else 0})["data"]

    def add_comment(self, doctype: str, name: str, text: str) -> dict:
        return self._request("POST", "/api/resource/Comment", json={
            "comment_type": "Comment", "reference_doctype": doctype, "reference_name": name, "content": text,
        })["data"]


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
