"""앱에 포함한 검토용 업무 안내서만 검색한다. 질문과 ERP 데이터는 외부로 전송하지 않는다."""
import re
from functools import lru_cache
from pathlib import Path

# 제목, 이동할 화면, 동의어, ERPNext 공식 참고 문서
TOPICS = [
    ("스캔 문서의 글자와 수치 확인하기", "scan", "스캔|OCR|이미지인식|문자인식|사진인식", ""),
    ("발주 잔량 조회와 검토 메모 작성하기", "chat", "발주잔량|발주서잔량|미입고|구매메모|검토메모", "purchase-order purchase-receipt"),
    ("고객과 제품에서 LOT 역추적하기", "home", "역추적|거꾸로|고객부터|고객에서|고객명|통합검색|제품에서|LOT찾기|제품번호로", "serial-no delivery-note"),
    ("LOT와 시리얼 구분하기", "impact", "LOT|로트|시리얼|일련번호|배치번호|Batch|SerialNo", "batch serial-no"),
    ("BOM에서 부품 수량 확인하기", "bom", "BOM|자재명세|부품명세|소요량|부품수량", "bill-of-materials"),
    ("발주서와 입고 전표 구분하기", "home", "발주|입고|구매주문|입고전표|발주서|PurchaseOrder|PurchaseReceipt", "purchase-order purchase-receipt"),
    ("거래명세서와 발주서 대조하기", "compare", "거래명세|대조|구매문서|단가비교|엑셀|XLSX|CSV|TSV|발주서비교|발주서대조", ""),
    ("입고 검사와 공급사 이력 확인하기", "quality", "입고검사|공급사이력|공급사품질|품질이력|품질검사|QualityInspection", "quality-inspection"),
    ("성적서 검사와 근거 확인하기", "agent", "성적서|재검사|판정근거|사람확인필요|검사|PDF|업로드", ""),
    ("출하 전표에서 고객 확인하기", "home", "출하|납품서|출하전표|출고전표|출하기록|DeliveryNote", "delivery-note"),
    ("문서 연결과 누락 해석하기", "flow", "약한연결|강한연결|문서연결|점선|실선|누락|조회제한|문서흐름", ""),
    ("원본과 영향 경로 함께 보기", "flow", "원본|고정|영향경로|3D|2D|패널|영향연결", ""),
    ("변경 요청 승인과 거절하기", "requests", "변경요청|승인|결재|거절|감사기록", ""),
    ("부분 반영과 재처리 확인하기", "requests", "부분반영|재처리|반영확인필요|반영실패|누락기록", ""),
    ("원본 보관과 삭제 확인하기", "home", "보관기한|보관기간|원본삭제|파일삭제|PDF삭제|보관|원본을삭제", ""),
]
OFFICIAL = {
    "purchase-order": "Purchase Order", "purchase-receipt": "Purchase Receipt", "batch": "Batch",
    "serial-no": "Serial Number", "delivery-note": "Delivery Note",
    "quality-inspection": "Quality Inspection", "bill-of-materials": "Bill of Materials",
}
QUESTION = re.compile(r"방법|어떻게|사용법|차이|무슨|무엇|뭐야|뭔가|뭔지|의미|뜻|절차|메뉴|어디서|어디에|설명|안내|[하보찾리]는\s*법|도움말|가이드|매뉴얼|어떡")


@lru_cache(maxsize=1)
def sections():
    full = Path(__file__).with_name("handbook.md").read_text(encoding="utf-8")
    sections = {}
    for chunk in full.split("\n## ")[1:]:
        title, text = chunk.split("\n", 1)
        sections[title] = text.strip()
    return sections


def topic(q):
    compact = re.sub(r"[\s·\-]", "", q).lower()
    # 목적이 뚜렷하면 업무 동사를 LOT·시리얼 등 일반 용어보다 우선한다.
    actions = ("스캔", "ocr", "역추적", "재처리", "부분반영", "반영확인필요", "발주서비교", "단가비교", "고정", "보관", "원본삭제")
    if "대조" in compact and any(k in compact for k in ("입고", "발주", "단가", "구매", "거래명세")):
        actions += ("대조",)

    def score(record):
        matches = [len(alias) + (30 if alias in actions else 0)
                   for alias in record[2].lower().split("|") if alias in compact]
        return (max(matches, default=0), len(matches))
    result = max(TOPICS, key=score)
    return result if score(result)[0] else None


def answer(q):
    record = topic(q)
    if not record or record[0] not in sections():
        return {"text": "등록된 안내서에서 이 절차를 찾지 못했습니다. 발주와 입고, 문서 대조, LOT 역추적, 성적서 검사, 승인·재처리 방법을 물어보세요.",
                "page": None, "source": "Copilot 사용 안내"}
    title, page, _, references = record
    return {"text": sections()[title], "page": page, "source": "Copilot 사용 안내",
            "guide": {"title": title, "manual": "ERP Copilot 업무 안내서",
                      "references": [{"name": OFFICIAL[slug], "url": "https://docs.frappe.io/erpnext/" + slug}
                                     for slug in references.split()]}}
