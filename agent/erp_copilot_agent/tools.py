"""에이전트가 쓸 도구 목록 (초안).

도구는 모두 백엔드 API를 호출합니다. ERP를 직접 바꾸는 도구는 없고,
쓰기는 create_change_request 하나뿐입니다.
"""


def read_document(document_id: str) -> dict:
    """올라온 성적서(PDF)의 텍스트와 표를 돌려준다."""
    raise NotImplementedError


def find_item(text: str) -> list[dict]:
    """품번·품명 표기로 ERP 품목 후보를 찾는다 (예: 'RD-80 rev A')."""
    raise NotImplementedError


def get_batch(batch_no: str) -> dict:
    """LOT(Batch) 정보: 품목, 공급사, 입고일, 수량, 품질검사 상태."""
    raise NotImplementedError


def trace_batch_forward(batch_no: str) -> dict:
    """LOT가 들어간 관절 모듈·로봇 시리얼·출하 고객을 중복 없이 정리해 돌려준다.

    ERPNext 'Serial No and Batch Traceability' 리포트(Forward)를 백엔드가 정리한 결과.
    """
    raise NotImplementedError


def create_change_request(target: str, changes: dict, evidence: list[dict], confidence: float) -> dict:
    """변경 요청을 만든다. 사람이 승인해야 ERP에 반영된다."""
    raise NotImplementedError
