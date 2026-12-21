"""현재 LOT에 연결된 ERPNext 문서의 읽기 전용 원본."""
from html import escape
from html.parser import HTMLParser
from urllib.parse import unquote, urlsplit

from ..erp import ERPClient, ERPError


DOCTYPES = {
    "material_request": "Material Request", "purchase_order": "Purchase Order",
    "receipt": "Purchase Receipt", "incoming_inspection": "Quality Inspection",
    "inspection_standard": "Quality Inspection Template", "production": "Stock Entry",
    "work_order": "Work Order", "delivery": "Delivery Note", "sales_order": "Sales Order",
    "customer_claim": "Warranty Claim", "maintenance_visit": "Maintenance Visit",
    "nonconformance": "Non Conformance", "corrective_action": "Quality Action",
}


class PrintBody(HTMLParser):
    """인쇄 본문의 텍스트와 표만 유지한다. 스크립트, 외부 링크와 이벤트는 전달하지 않는다."""
    tags = set("div span p small strong em b i h1 h2 h3 h4 h5 h6 ul ol li table thead tbody tfoot tr th td br hr".split())
    classes = set("print-heading section-break column-break data-field value control-label text-right text-center".split())

    def __init__(self):
        super().__init__()
        self.depth = 0
        self.skip = False
        self.parts = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        classes = (attrs.get("class") or "").split()
        if not self.depth and not (tag == "div" and "print-format" in classes):
            return
        if tag == "div":
            self.depth += 1
        if tag in ("script", "style"):
            self.skip = True
        if tag not in self.tags:
            return
        attr = ""
        kept = " ".join(c for c in classes if c in self.classes)
        if kept:
            attr = f' class="{kept}"'
        for key in ("colspan", "rowspan"):
            if (attrs.get(key) or "").isdigit():
                attr += f' {key}="{attrs[key]}"'
        self.parts.append(f"<{tag}{attr}>")

    def handle_endtag(self, tag):
        if not self.depth:
            return
        if tag in ("script", "style"):
            self.skip = False
        if tag in self.tags and tag not in ("br", "hr"):
            self.parts.append(f"</{tag}>")
        if tag == "div":
            self.depth -= 1

    def handle_data(self, data):
        if self.depth and not self.skip:
            self.parts.append(escape(data))


def read_original(erp: ERPClient, doc: dict, number: str) -> tuple[str, bytes | str]:
    if number not in doc["numbers"]:
        raise KeyError(number)
    if doc["where"] == "erp_file":
        url = urlsplit(doc.get("url") or "")
        base = urlsplit(erp.url)
        path = unquote(url.path)
        folder, _, name = path.rpartition("/")
        if ((url.scheme, url.netloc) != (base.scheme, base.netloc)
                or folder not in ("/files", "/private/files") or name in ("", ".", "..")
                or any(c in name for c in ("\\", "%", "?", "#", "\0"))):
            raise KeyError(number)
        content = erp.get_file(url.path)
        for magic, mime in [(b"%PDF-", "application/pdf"), (b"\x89PNG\r\n\x1a\n", "image/png"),
                            (b"\xff\xd8\xff", "image/jpeg")]:
            if content.startswith(magic):
                return mime, content
        raise ValueError("미리보기를 지원하지 않는 첨부 형식입니다.")
    if doc["where"] != "erp" or doc["kind"] not in DOCTYPES:
        raise KeyError(number)
    parser = PrintBody()
    parser.feed(erp.print_view(DOCTYPES[doc["kind"]], number))
    parser.close()
    if not parser.parts:
        raise ERPError("ERP 인쇄본을 불러오지 못했습니다.")
    return "print", "".join(parser.parts)
