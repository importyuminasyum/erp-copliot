"""Shared ERP print authorization and extraction for the original API and Django."""
from pydantic import Field, field_validator

from ..erp import ERPError
from . import workcases
from .original import PrintBody


class OriginalRef(workcases.CaseRef):
    index: int = Field(ge=0, le=100)
    kind: str = Field(min_length=1, max_length=48, pattern="^[a-z_]+$")
    step_number: str = Field(min_length=1, max_length=140)

    @field_validator("step_number")
    @classmethod
    def validate_step_number(cls, value):
        return cls.validate_number(value)


class _Print(PrintBody):
    """표 안의 다른 전표 번호 대신 ERP 표준 인쇄 머리글의 문서 번호를 대조한다."""

    def __init__(self):
        super().__init__()
        self.formats = 0
        self.heading = 0
        self.number = None
        self.numbers = []

    def handle_starttag(self, tag, attrs):
        super().handle_starttag(tag, attrs)
        if not self.depth or self.skip:
            return
        classes = (dict(attrs).get("class") or "").split()
        if tag == "div" and "print-format" in classes:
            self.formats += 1
        if tag == "div" and "print-heading" in classes:
            self.heading = self.depth
        elif self.heading and tag == "small" and "sub-heading" in classes:
            self.number = []

    def handle_data(self, data):
        if self.number is not None and not self.skip:
            self.number.append(data)
        super().handle_data(data)

    def handle_endtag(self, tag):
        if tag == "small" and self.number is not None:
            self.numbers.append("".join(self.number).strip())
            self.number = None
        if tag == "div" and self.depth == self.heading:
            self.heading = 0
            self.number = None
        super().handle_endtag(tag)


def read_print(erp, ref):
    case = workcases.CaseRef(team=ref.team, number=ref.number)
    steps = workcases.workflow(erp, case)["steps"]
    if ref.index >= len(steps):
        raise KeyError
    node = steps[ref.index]
    if (not node["original"] or node["kind"] != ref.kind or node["number"] != ref.step_number
            or (ref.index == 0 and ref.number != ref.step_number)):
        raise KeyError
    doctype = workcases.original_type(case.team, ref.index, node)
    if not doctype:
        raise KeyError
    # 단건으로 연결된 문서도 현재 계정의 목록·원본·인쇄 권한을 각각 확인한다.
    number = node["number"]
    rows = erp.get_list(doctype, filters=[["name", "=", number]], fields=["name"], limit=1)
    if len(rows) != 1 or rows[0].get("name") != number:
        raise KeyError
    doc = erp.get_doc(doctype, number)
    if not isinstance(doc, dict) or doc.get("name") != number or doc.get("doctype") != doctype:
        raise KeyError
    if doctype == "Quality Inspection" and (type(doc.get("docstatus")) is not int or doc["docstatus"] != 1):
        raise KeyError
    return checked_print(erp, doctype, number)


def checked_print(erp, doctype, number):
    """Only after a successful list and document check under the current ERP user."""
    parser = _Print()
    parser.feed(erp.print_view(doctype, number))
    parser.close()
    if parser.formats != 1 or set(parser.numbers) != {number}:
        raise ERPError("ERP 인쇄본의 문서 번호를 확인할 수 없습니다.")
    return "".join(parser.parts)
