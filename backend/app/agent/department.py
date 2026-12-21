"""부서별 흐름 설명. 조회 결과가 사실을 결정하고 모델은 검토 순서만 선택한다."""
from urllib.parse import urlparse
from typing import Literal

import httpx
from pydantic import BaseModel, ConfigDict, Field, model_validator

from ..flow.model import DEPTS, KINDS
from . import llm


class Scope(BaseModel):
    model_config = ConfigDict(extra="forbid")
    team: str = Field(max_length=30)
    to: str | None = Field(None, max_length=30)
    strength: Literal["strong", "weak"] | None = None

    @model_validator(mode="after")
    def valid(self):
        if self.team not in DEPTS or (self.to is None) != (self.strength is None):
            raise ValueError("부서와 연결 구분을 확인하세요.")
        if self.to is not None and (self.to not in DEPTS or self.to == self.team):
            raise ValueError("연결 대상 부서를 확인하세요.")
        return self


CHECKS = {
    "purchase_order": "입고 전표에서 발주 번호를 먼저 찾아 구매 담당자와 대조하세요.",
    "material_request": "발주서에서 구매 요청 번호를 확인하세요.",
    "work_order": "생산 실적의 작업 지시 번호를 생산 담당자에게 확인하세요.",
    "inspection_standard": "입고 검사에 사용한 기준서와 개정 번호를 품질 담당자에게 확인하세요.",
    "sales_order": "출하 전표에서 수주 번호를 찾아 영업 담당자와 대조하세요.",
}

TIPS = {
    "serial": "생산 실적과 출하 전표에서 같은 시리얼의 출하처를 확인하세요.",
    "lot": "두 문서의 자재 LOT와 투입 기록을 대조하세요.",
    "attachment": "첨부 성적서의 LOT와 입고 검사 대상이 같은지 확인하세요.",
    "item": "품번별로 승인 후 배포 메일을 보낸 최신 ECN과 생산 기록을 대조하세요.",
    "link": "뒤 문서의 참조 번호가 앞 문서의 번호와 일치하는지 확인하세요.",
    "weak": "양쪽 원본에서 문서 번호가 서로 일치하는지 먼저 확인하세요.",
}


HANDOFF = {
    ("supplier_cert", "incoming_inspection"): "품질 담당자는 구매 부서가 받은 공급사 성적서를 입고 검사와 대조합니다.",
    ("purchase_order", "receipt"): "자재 담당자는 입고 전표가 참조하는 발주서에서 주문 내역을 확인합니다.",
    ("receipt", "incoming_inspection"): "품질 담당자는 입고 전표를 기준으로 검사 대상을 확인합니다.",
    ("receipt", "production"): "입고한 자재가 어느 생산 실적에 쓰였는지 LOT로 추적합니다.",
    ("production", "delivery"): "생산한 제품이 어디로 출하됐는지 시리얼로 추적합니다.",
    ("sales_order", "work_order"): "고객 주문을 어떤 작업 지시로 생산하는지 확인합니다.",
    ("delivery", "customer_claim"): "출하 전표를 통해 고객 클레임 대상 제품을 확인합니다.",
    ("design_change", "production"): "생산 품번과 일치하는 설계 변경 통지를 찾았습니다.",
}


def choose(team, choices):
    """로컬 Ollama에 정해진 문서 종류와 점검 후보만 전달한다."""
    if len(choices) < 2 or llm.MODE == "off" or urlparse(llm.ROOT).hostname not in {
        "localhost", "127.0.0.1", "::1"
    }:
        return None
    options = "\n".join(f"{i}. {text}" for i, text in enumerate(choices))
    try:
        schema = {"type": "object", "properties": {"pick": {
            "type": "integer", "enum": list(range(len(choices)))}}, "required": ["pick"]}
        prompt = (f"{team} 담당자가 부서 간 인계 오류 예방을 위해 먼저 볼 항목을 고르세요. "
                  '설명 없이 {"pick":0} 형식의 JSON으로 번호 하나만 답하세요.\n' + options)
        raw = llm._ollama([{"role": "user", "content": prompt}], schema, False, 0, timeout=5)
        pick = llm.parse_json(raw)["pick"]
        if type(pick) is int and 0 <= pick < len(choices):
            return pick
    except (ValueError, TypeError, KeyError, AttributeError, httpx.HTTPError, llm.LLMError):
        pass
    return None


def explain(flow, scope):
    team, to = scope.team, scope.to
    selected = {team, to} if to else {team}
    docs = {d["id"]: d for d in flow["docs"]}
    related = {k: d for k, d in docs.items() if not to and d["dept"] == team}
    lines, tips, descriptions = [], [], []
    for link in flow["links"]:
        a, b = docs.get(link["source"]), docs.get(link["target"])
        if not a or not b or a["dept"] == b["dept"]:
            continue
        if to:
            if (a["dept"], b["dept"], link["strength"]) != (team, to, scope.strength):
                continue
        elif team not in (a["dept"], b["dept"]):
            continue
        related.update({a["id"]: a, b["id"]: b})
        start, end = (d["label"] if d["label"].startswith(d["dept"]) else
                      f"{d['dept']} {d['label']}" for d in (a, b))
        via = "weak" if link["strength"] == "weak" else link["via"]
        reason = {"item": "같은 품번", "link": "전표 참조", "weak": "추정 연결"}.get(via, link["via_label"])
        lines.append(f"{start} → {end} ({reason})")
        purpose = HANDOFF.get((a["kind"], b["kind"]))
        if purpose and via != "weak":
            descriptions.append(purpose)
        if via in TIPS and a["kind"] in KINDS and b["kind"] in KINDS:
            tip = TIPS[via]
            if via == "item" and a["kind"] == "drawing":
                tip = "생산 기록의 품번과 도면의 개정 번호를 대조하세요."
            tips.append(f"{KINDS[a['kind']][0]} → {KINDS[b['kind']][0]} · {tip}")
    if (to and not lines) or team not in flow["depts"]:
        yield {"error": "현재 조회 범위에서 연결을 찾지 못했습니다. 흐름도를 새로고침하세요."}
        return
    limited = {u["kind"]: u["label"] for u in flow.get("unavailable", [])
               if u["kind"] in KINDS and KINDS[u["kind"]][1] in selected}
    # 한 전표의 조회 제한이 다른 전표에서 확인된 참조 누락을 가리지 않는다.
    gaps = [g for g in flow["missing"] if g["dept"] in selected
            and (g["kind"] not in limited or g.get("documents"))]
    tasks = [f"{a['owner']} · {a['what']}" for a in sorted(flow["actions"], key=lambda a: a["priority"])
             if selected.intersection(owner.strip() for owner in a["owner"].split("·"))]
    for g in sorted(gaps, key=lambda g: g["kind"] != "purchase_order"):
        tasks.append(CHECKS.get(g["kind"], f"{g['dept']} 담당자와 {g['label']} 등록 내역을 확인하세요."))
    if scope.strength == "weak":
        tasks.insert(0, TIPS["weak"])
    overview = list(dict.fromkeys(lines))
    if descriptions:
        overview.insert(0, descriptions[0])
    if not overview:
        overview = ["이 부서와 다른 부서를 잇는 문서를 확인할 수 없습니다."]
    yield {"lot": flow["lot"], "source": "ERPNext", "text": "\n".join(overview),
           "references": [{"id": d["id"], "number": d["number"]} for d in related.values()],
           "brief": {"missing": gaps, "limited": list(limited.values()), "tasks": tasks}}
    if not tasks:
        choices = list(dict.fromkeys(tips))[:8]
        pick = choose(team, choices)
        yield {"lot": flow["lot"], "check": choices[pick or 0] if choices else
               "부서 담당자와 이 LOT에 연결할 원본 문서 번호를 확인하세요.",
               "router": "로컬 AI 추천" if pick is not None else "업무 규칙"}
