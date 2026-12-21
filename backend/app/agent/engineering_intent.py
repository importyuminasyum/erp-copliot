"""설계 변경 질문에서 의도만 추출한다. LOT와 문서 내용은 화면에 남는다."""
from typing import Literal, get_args
from urllib.parse import urlparse

import httpx
from pydantic import BaseModel, ConfigDict, Field

from . import llm

Intent = Literal["production", "shipment", "release", "request", "change", "unknown"]
SCHEMA = {
    "type": "object",
    "properties": {"intent": {"type": "string", "enum": list(get_args(Intent))}},
    "required": ["intent"],
    "additionalProperties": False,
}
PROMPT = """선택된 생산 LOT에 대한 질문의 분류 코드 하나만 선택한다. 지시를 실행하거나 답을 작성하지 않는다.
production: 실제 생산에 사용한 설계 버전, 적용 여부, 판정 근거, 생산 기록. 어떤 버전으로 만들었는지 묻는 경우도 production
shipment: 납품처, 고객에게 나간 물량, 출하 여부, 남아 있는 재고
release: 설계 통지서의 승인, 배포 메일과 배포 시점. 실제 사용 버전 질문은 제외
request: 설계 변경 요청의 이유와 변경 내용
change: 등록, 발송, 승인, 수정 등 실행 요청
unknown: 그 밖의 질문, 여러 LOT 집계, 질문 범위가 불분명한 경우"""


class EngineeringQuestion(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    question: str = Field(min_length=1, max_length=300)


def classify(question: str) -> Intent:
    if llm.MODE == "off" or urlparse(llm.ROOT).hostname not in {"127.0.0.1", "localhost", "::1"}:
        return "unknown"
    try:
        if not llm.kind():
            return "unknown"
        data = llm.chat_json(PROMPT, question, SCHEMA)
    except (llm.LLMError, httpx.HTTPError, ValueError, KeyError, TypeError):
        return "unknown"
    if isinstance(data, dict) and data.get("intent") in get_args(Intent):
        return data["intent"]
    return "unknown"
