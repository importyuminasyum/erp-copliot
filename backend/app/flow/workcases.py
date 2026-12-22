"""ERP 부서 문서별 진입점. 목록과 원본은 모두 요청 중인 동일 계정으로 조회한다."""
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .. import settings
from ..erp import ERPPermissionError
from .workcase_model import read, valid_number

Team = Literal["설계", "생산", "구매", "품질", "영업"]
ROOTS = {"설계": "Item", "생산": "Work Order", "구매": "Purchase Order",
         "품질": "Quality Inspection", "영업": "Delivery Note"}
ROOT_KINDS = {"설계": "item", "생산": "work_order", "구매": "purchase_order",
              "품질": "incoming_inspection", "영업": "delivery"}
# 같은 item 단계라도 설계의 시작 문서는 품번이고 생산의 연결 문서는 작업지시의 BOM이다.
LINKED_ORIGINALS = {
    ("생산", "item"): "BOM", ("생산", "production"): "Stock Entry",
    ("구매", "receipt"): "Purchase Receipt", ("품질", "receipt"): "Purchase Receipt",
    ("품질", "lot"): "Batch", ("영업", "sales_order"): "Sales Order",
}
PAGE_SIZE = 24
HANDOFF = {
    "설계": "작업 지시에서 실제 착수 시점과 적용한 ECN 번호를 대조하세요.",
    "생산": "완제품 시리얼과 출하 기록을 영업 담당자에게 인계하세요.",
    "구매": "입고 전표의 검사 요청과 품질 확인 결과를 대조한 뒤 발주 마감 여부를 확인하세요.",
    "품질": "입고 전표와 자재 LOT의 사용 상태를 대조하세요.",
    "영업": "거래명세서의 고객·품번·출하 수량을 출하 전표와 대조하세요.",
}


class CaseRef(BaseModel):
    model_config = ConfigDict(extra="forbid")
    team: Team
    number: str = Field(min_length=1, max_length=140)

    @field_validator("number")
    @classmethod
    def validate_number(cls, v):
        if not valid_number(v):
            raise ValueError("문서 번호를 확인하세요.")
        return v


def documents(erp, team, query="", offset=0):
    filters = [["name", "like", "%" + query + "%"]] if query else []
    rows = erp.get_list(ROOTS[team], filters=filters, fields=["name"], limit=PAGE_SIZE + 1, start=offset)
    # ERPNext에서는 목록 접근과 문서 열람이 다르다. 문서를 열 수 있는 번호만 제시한다.
    numbers = []
    limited = False
    for row in rows[:PAGE_SIZE]:
        doc, denied = read(erp, ROOTS[team], row.get("name"))
        limited |= denied
        if doc is not None:
            numbers.append(doc["name"])
    more = len(rows) > PAGE_SIZE
    if limited and not numbers and not more and offset == 0 and not query:
        raise ERPPermissionError("이 계정으로 열 수 있는 문서가 없습니다.")
    return {"numbers": numbers, "more": more, "page_size": PAGE_SIZE, "limited": limited}


def original_type(team, index, node):
    """화면의 라벨이나 사용자가 입력한 문서 종류로 원본을 추측하지 않는다."""
    if node["state"] not in {"confirmed", "attention"} or not valid_number(node["number"]):
        return None
    if index == 0:
        return ROOTS[team] if node["kind"] == ROOT_KINDS[team] else None
    if node["state"] != "confirmed" and node["kind"] not in {"production", "lot"}:
        return None
    return LINKED_ORIGINALS.get((team, node["kind"]))


def workflow(erp, ref):
    team, name = ref.team, ref.number
    doctype = ROOTS[team]
    # 직접 입력 및 채팅에서도 목록 권한과 단건 열람을 매번 다시 확인한다.
    visible = erp.get_list(doctype, filters=[["name", "=", name]], fields=["name"], limit=1)
    if not any(r.get("name") == name for r in visible):
        raise KeyError("문서를 찾을 수 없습니다.")
    root, denied = read(erp, doctype, name)
    if denied:
        raise ERPPermissionError("현재 계정에서 해당 문서를 열 수 없습니다.")
    if not root:
        raise KeyError("문서를 찾을 수 없습니다.")
    if team in ("구매", "영업"):
        from .trade_cases import trade_steps
        steps = trade_steps(erp, team, root)
    elif team == "품질":
        from .quality_cases import quality_steps
        steps = quality_steps(erp, team, root)
    else:
        from .engineering_cases import engineering_steps
        steps = engineering_steps(erp, team, root)
    if steps and not any(s["action"] for s in steps) and all(s["state"] == "confirmed" for s in steps):
        steps[0]["action"] = HANDOFF[team]
    for i, node in enumerate(steps):
        kind = original_type(team, i, node)
        # 미제출·취소 검사서에는 ERP 기본값인 Accepted가 표시될 수 있다.
        if kind == "Quality Inspection" and (type(root.get("docstatus")) is not int or root["docstatus"] != 1):
            kind = None
        node["original"] = settings.PRODUCTION and kind is not None
    if steps and root.get("workflow_state") in ("Pending Approval", "Awaiting Approval", "승인 대기") and root.get("docstatus") != 2:
        steps[0]["approval_pending"] = True
    return {**ref.model_dump(), "steps": steps}
