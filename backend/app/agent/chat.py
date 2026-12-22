"""읽기 전용 ERP 채팅. 모델은 질문을 분류하고 업무 데이터는 조회 결과로만 구성한다."""
import json
import os
import re
import subprocess
from pathlib import Path
from threading import Lock
from typing import Literal
from urllib.parse import urlparse

import httpx
from fastapi import HTTPException
from pydantic import BaseModel, Field, field_validator

from .. import access, settings
from ..db import ChangeRequest, SessionLocal
from ..erp import ERPError
from . import flow_focus, guidance, llm, purchase, quality_chat
from .department import Scope, explain
from ..flow.workcases import CaseRef
from . import inbox_chat, workcase_chat

TRAINING = Path(__file__).resolve().parents[3] / "training"
LOT = re.compile(r"(?<![A-Z0-9-])([A-Z]{1,3}-\d{4}-\d{2,3})(?![A-Z0-9-])", re.I)
DOC = re.compile(r"(?<![A-Z0-9-])(?:QC|QA|IR|RPT)-\d{4}-\d{3}(?![A-Z0-9-])", re.I)
SERIAL = re.compile(r"(?<![A-Z0-9-])[A-Z]+\d+[A-Z0-9]*-\d+(?:-\d+)+(?![A-Z0-9-])", re.I)
INFERENCE = Lock()
RULES = {
    "guide": r"사용법|뜻|무엇|뭐야|차이|절차|방법|어떻게|설명|어디서|어디에서|의미|안내",
    "pending": r"(?:승인|결재)\s*대기|미결재|결재함|미승인|변경\s*요청",
    "quality": r"품질\s*(이력|추이)|입고\s*검사|공급사|불량률",
    "impact": r"영향|출하|출고|고객|납품|로봇|모듈",
    "flow": r"문서|서류|누락|흐름|연결|도면|발주서",
    "inspection": r"성적서|재검사|판정|백래시|근거|측정값|불합격",
    "stock": r"재고|가용|수량|남았|남은|사용 가능|상태|로트|LOT",
}

# 대기 건수의 필터는 전체 또는 LOT 하나만 지원한다. 모르는 조건을 버리고 전체를 세지 않는다.
PENDING_TARGET = re.compile(r"(?:이|해당|선택한|현재선택한|현재)(?:LOT|로트|자재)", re.I)
PENDING_WORDS = re.compile(
    r"승인|미승인|미결재|결재함|결재|변경요청|대기|중인|중|요청|목록|리스트|문서|내역|현황|건수|개수|"
    r"전체|모든|지금|현재|남은|아직|몇|건|개|상태|조회|확인|요약|짧게|알려|보여|찾아|부탁해|"
    r"있나요|있어|인가요|입니까|이야|인지|주세요|해줘|줘|좀|은|는|을|를|의|에대한|에|이|가|만|요"
)


def pending_target(question, lots, selected):
    """명시한 LOT와 화면에서 선택한 LOT를 구분하고, 미지원 조건은 조회 전에 보류한다."""
    text = re.sub(r"\s+", "", LOT.sub("", question)).rstrip("?.!？")
    contextual = PENDING_TARGET.search(text)
    if contextual and not selected and not lots:
        return None, "승인 대기를 확인할 LOT를 선택하거나 번호를 입력해 주세요."
    text = PENDING_TARGET.sub("", text)
    if lots:
        text = re.sub("LOT|로트", "", text, flags=re.I)
    if contextual and lots and selected and lots[0] != selected:
        return None, "선택한 LOT와 입력한 번호가 다릅니다. 확인할 LOT 번호 하나만 지정해 주세요."
    if PENDING_WORDS.sub("", text):
        return None, "승인 대기는 전체 또는 LOT별로만 조회할 수 있습니다. ‘전체 승인 대기’ 또는 ‘LOT 번호 + 승인 대기’로 질문해 주세요."
    if lots:
        return lots[0], None
    return (selected if contextual else None), None


class Turn(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(max_length=2000)


class Question(BaseModel):
    question: str = Field(min_length=1, max_length=1500)
    mode: Literal["auto", "erp", "general", "guide"] = "auto"
    lot: str | None = Field(None, pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_-]{0,59}$")
    department: Scope | None = None
    workcase: CaseRef | None = None
    focus_id: str | None = Field(None, min_length=1, max_length=240)
    focus_number: str | None = Field(None, min_length=1, max_length=240)
    run_id: str | None = Field(None, pattern=r"^[a-f0-9]{12}$")
    history: list[Turn] = Field(default_factory=list, max_length=8)

    @field_validator("question")
    @classmethod
    def check_text(cls, v):
        if not v.strip():
            raise ValueError("질문을 입력해 주세요.")
        return v.strip()


def classify(q):
    python = TRAINING / ".venv/bin/python"
    if (llm.MODE == "off" or not python.exists() or not (TRAINING / ".venv/qwen4b/config.json").exists()
            or not (TRAINING / "adapter/intent.safetensors").exists()):
        return None
    try:
        # 별도 가상환경에서 실행하고 분류가 끝나면 GPU 메모리를 반환한다.
        with INFERENCE:
            p = subprocess.run([str(python), "-I", str(TRAINING / "erp_intent.py"), "predict"],
                               input=q[:400], capture_output=True, text=True, timeout=25, check=True,
                               env={**{key: os.environ[key] for key in ("PATH", "HOME", "TMPDIR") if key in os.environ}, "HF_HUB_OFFLINE": "1", "TOKENIZERS_PARALLELISM": "false"})
        label = p.stdout.strip()
        return label if label in {*RULES, "general", "change"} else None
    except (OSError, subprocess.SubprocessError):
        return None


def intent(q, mode):
    if re.search(r"(승인|결재|거절|반려|중지|해제|변경|삭제|등록|차단|반영|출고|발송|폐기|적용)\s*(해|하자|처리해|시켜|부탁)|(?:재고|LOT|수량|ERP|발주서).*(?:수정해|바꿔|지워)", q, re.I):
        return "change", "승인 정책"
    if mode == "general":
        return "general", "일반 대화"
    if mode == "guide" or (guidance.QUESTION.search(q) and guidance.topic(q)
                            and not re.search(r"이\s*(LOT|로트).*?(재고|수량|고객)", q, re.I)
                            and not (DOC.search(q) or SERIAL.search(q) or LOT.search(q))):
        return "guide", "업무 안내서"
    if re.search(r"매출|매입액|영업이익|단가|급여|원가|잔액|급여대장|재무제표", q):
        return "unsupported", "조회 범위"
    if mode == "auto":
        if re.search(r"줄여\s*줘|번역해|문장을?\s*다듬|인사말|발표.*써\s*줘", q):
            return "general", "대화 요청"
        # ‘짧게’는 업무 조회의 표현 조건일 수도 있다. ERP 질문은 원본을 조회한다.
        if "짧게" in q and not (LOT.search(q) or SERIAL.search(q) or any(
            re.search(pat, q, re.I) for name, pat in RULES.items() if name != "guide"
        )):
            return "general", "대화 요청"
    # 명시적 번호나 업무 표현과 모델이 충돌하면 근거가 있는 조회만 허용한다.
    rule = None
    if SERIAL.search(q):
        rule = "serial"
    elif DOC.search(q):
        rule = "inspection"
    elif (re.search(RULES["guide"], q)
          and re.search(r"BOM|시리얼|뜻|사용법|절차|등록|업로드|점선|차이|시작|메뉴|의미", q, re.I)
          and re.search(r"ERP|BOM|시리얼|LOT|로트|승인|결재|성적서|검사|PDF|연결|문서|점선|발주", q, re.I)):
        rule = "guide"
    elif re.search(RULES["pending"], q):
        rule = "pending"
    elif re.search(r"품질\s*(이력|추이)|입고\s*(품질|검사)|불량.*입고|공급사별|불량률|불합격률", q):
        rule = "quality"
    elif re.search(r"공급사|공급업체|납품업체|어디서\s*(입고|납품)", q):
        rule = "supplier"
    elif re.search(r"미출하|출하\s*(되지\s*않|안\s*(된|한|했)|기록[이은]?\s*없)|아직.*출하|출하하지", q):
        rule = "unshipped"
    elif re.search(r"누락|빠진\s*(문서|서류)|약한\s*연결", q):
        rule = "flow"
    elif re.search(r"성적서.*(판정|근거|결과)|백래시|로스트 모션|판정 근거", q):
        rule = "inspection"
    elif re.search(r"출하된|출하\s*고객|출하\s*경로|영향\s*범위|납품처|모듈.*로봇", q):
        rule = "impact"
    elif re.search(r"재고|가용\s*수량", q):
        rule = "stock"
    if rule:
        return rule, "규칙"
    label = classify(q)
    if label and label != "general":
        return label, "ERP LoRA"
    if not label:
        for name, pat in RULES.items():
            if name != "guide" and re.search(pat, q, re.I):
                return name, "규칙"
    if LOT.search(q):
        return "stock", "LOT 번호"
    if mode == "erp" or re.search(r"ERP|BOM|거래처|구매|시리얼|자재|검사|LOT|로트|발주|출하|문서|성적서|승인|공급사", q, re.I):
        return "guide", "업무 안내"
    return "general", "ERP LoRA" if label else "규칙"


# 일반 답변만 검사한다. ERP 원문, 고객명, 품목 코드는 바꾸지 않는다.
HAN = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\U00020000-\U000323af]")
REQUESTED_SCRIPT = re.compile(
    r"(?:중국어|일본어|한자|간체|번체)(?:로|를|을|도|문)?\s*(?:번역|답해|답변|작성|써|표기|바꿔|말해|알려|보여|적어|출력)"
    r"|(?:translate (?:it )?(?:in)?to|(?:reply|respond|write|answer) in) (?:chinese|japanese)", re.I
)


def general_answer(body):
    check = not REQUESTED_SCRIPT.search(body.question)
    for retry in (False, True):
        tokens = local_tokens(body, retry=True) if retry else local_tokens(body)
        try:
            for token in tokens:
                if check and HAN.search(token):
                    break
                yield {"text": token}
            else:
                return
        finally:
            tokens.close()
        # 이미 보낸 문장 앞부분까지 지워 불완전한 답이 다음 대화에 남지 않게 한다.
        yield {"reset": True}
    yield {"error": "한국어 답변을 완성하지 못했습니다. 다시 시도해 주세요."}


def local_tokens(body, *, retry=False):
    if llm.MODE == "off" or urlparse(llm.ROOT).hostname not in {"127.0.0.1", "localhost", "::1"}:
        raise RuntimeError("일반 대화에는 로컬 Ollama 연결이 필요합니다.")
    system = ("한국어로 명료하게 대화하는 ERP Copilot입니다. 일반 대화 모드에는 실시간 ERP 조회 및 변경 권한이 없습니다. "
              "회사 수치나 조회 결과를 지어내지 말고 실시간 정보는 ERP 조회 모드로 안내하세요. "
              "어떠한 업무도 실행했다고 말하지 마세요. 사용자가 요청하지 않으면 짧게 답하세요.")
    system += (" 명시적인 번역이나 외국어 표기 요청이 없으면 제목, 목록, 본문은 모두 자연스러운 한국어로 작성하세요. "
               "한국어 문장에 중국어나 한자를 섞지 마세요. ERP, LOT, BOM 같은 영문 약어는 유지하세요.")
    if retry:
        system += " 직전 출력의 문자 오류를 수정하세요. 한글과 영문, 숫자, 문장부호만 사용하세요."
    messages = [{"role": "system", "content": system}]
    messages.extend(m.model_dump() for m in body.history[-6:])
    messages.append({"role": "user", "content": body.question})
    payload = {"model": llm.MODEL, "stream": True, "think": False, "messages": messages,
               "options": {"num_predict": 700, "temperature": 0.1 if retry else 0.45}}
    with httpx.stream("POST", llm.ROOT + "/api/chat", json=payload, timeout=90, trust_env=False) as r:
        r.raise_for_status()
        for line in r.iter_lines():
            if not line:
                continue
            obj = json.loads(line)
            if obj.get("error"):
                raise RuntimeError("모델 응답이 중단됐습니다. 다시 질문해 주세요.")
            token = obj.get("message", {}).get("content")
            if token:
                yield token
            if obj.get("done"):
                if obj.get("done_reason") == "length":
                    yield "\n\n(응답 길이 제한에 도달했습니다.)"
                return
        raise RuntimeError("모델 응답이 중단됐습니다.")


def reply(body, *, batch, impact, flow, quality, snapshot, origins=None, buyer=None, case_erp=None):
    q = body.question
    if body.workcase:
        if (body.mode not in ("erp", "auto") or body.run_id or body.focus_id or body.focus_number
                or body.department or body.lot or not case_erp):
            yield {"error": "질문할 업무 문서 한 건을 선택하세요."}
            return
        yield workcase_chat.answer(case_erp(), body.workcase, q)
        return
    if (case_erp and body.mode in ("erp", "auto") and not (body.run_id or body.department or
            body.focus_id or body.focus_number or LOT.search(q) or DOC.search(q) or SERIAL.search(q))):
        ref = workcase_chat.referenced(q)
        if ref:
            yield workcase_chat.answer(case_erp(), ref, q)
            return
        if settings.PRODUCTION and (scope := inbox_chat.intent(q)):
            yield inbox_chat.answer(case_erp(), scope)
            return
    if body.department:
        if (body.mode != "erp" or not body.lot or body.history or body.run_id
                or body.focus_id or body.focus_number):
            yield {"error": "업무 흐름도에서 LOT와 부서 또는 연결선을 선택하세요."}
            return
        yield from explain(flow(body.lot), body.department)
        return
    if body.focus_id or body.focus_number:
        if not body.lot or not body.focus_id or body.mode != "erp" or body.run_id:
            yield {"error": "흐름도에서 질문할 항목을 선택하세요."}
            return
        yield flow_focus.answer(flow(body.lot), body.focus_id, body.focus_number, q, classify)
        return
    if body.mode in ("erp","auto") and re.search(r"ECN|ECR|설계\s*변경", q, re.I):
        if re.search(r"보내|발송해|배포해|승인해|변경해|삭제해|수정해|등록해|적용해|반영해",q):
            yield {"text":"설계 변경은 조회만 가능합니다. 메일 발송이나 ERP 변경을 실행하지 않았습니다.", "source":"읽기 전용"}
            return
        lots = {n for n in LOT.findall(q.upper()) if not n.startswith(("ECR-", "ECN-"))}
        target = next(iter(lots),body.lot)
        if not target or len(lots)>1 or DOC.search(q) or purchase.REFERENCE.search(q):
            yield {"text":"설계 변경을 확인할 LOT 하나를 선택하세요.", "source":"입력 확인"}
            return
        data = flow(target)
        visible = {d["id"]:d.get("reference") for d in data["docs"] if d.get("reference")}
        keys = set(re.findall(r"(?<![A-Z0-9-])[A-Z][A-Z0-9]*(?:-[A-Z0-9]+)+(?![A-Z0-9-])", q.upper()))
        keys.discard(target.upper())
        lines = []
        for row in data.get("engineering",[]):
            numbers = [visible[k] for k in row["files"] if k in visible]
            latest = row["latest"]
            proofs = {p["order"]:p for p in row.get("proofs", [])}
            known = {row["item"].upper(), *numbers}
            for proof in proofs.values():
                known.update(x.upper() for x in (proof["applied"], proof["expected"]) if x)
            if latest:
                known.add(latest["number"].upper())
            if keys - known:
                continue
            state = (latest["number"]+" · 승인 후 메일 발송 "+latest["sent_at"]) if latest else row["state"]
            lines.append(row["item"]+" · "+("최신 배포 ECN " if latest else "")+state)
            if numbers:
                lines.append("  연결 문서 "+", ".join(numbers[:8]))
            for order in row["orders"][:5]:
                number = order["number"]
                lines.append("  작업지시 "+number+" · 기재 ECN "+(order["ecn"] or "미확인"))
                proof = proofs.get(number)
                if not proof:
                    lines.append("  적용 ECN 미확인 · " + ("생산 실적 조회 제한" if row.get("proof_state") == "limited"
                                                     else "실제 시작 시각과 적용 증빙 필요"))
                    continue
                lines.append(f"  {proof['status']} · 생산 시작 {proof['started_at'] or '미확인'} · "
                             f"당시 기준 {proof['expected'] or '미확인'} · 실제 적용 {proof['applied'] or '미확인'}")
                if proof.get("sent_at"):
                    lines.append(f"  기준 근거 · 승인 {proof['approved_at']} → 메일 발송 {proof['sent_at']}")
                for product in proof["products"][:5]:
                    shipment = "출하 기록 없음"
                    if product["shipping_status"] == "restricted":
                        shipment = "출하 조회 제한"
                    elif product["delivery"]:
                        shipment = (product["customer"] or "고객 미확인") + " · " + product["delivery"]
                    lines.append(f"  {product['serial']} → {shipment}")
                if len(proof["products"]) > 5:
                    lines.append("  연결 제품 중 5건만 표시했습니다.")
            if len(row["orders"]) > 5:
                lines.append("  작업지시 중 5건만 표시했습니다.")
            if len(lines)>=24:
                lines.append("일부 결과만 표시했습니다. 전체 목록은 품번·설계 변경에서 확인하세요.")
                break
        yield {"source":"ERPNext · 조회 가능한 설계 변경", "lot":target,"page":"flow","engineering":True,
               "text":"\n".join(lines) or "이 LOT의 조회 범위에서 해당 품번과 변경 기록을 확인할 수 없습니다."}
        return
    refs = list(dict.fromkeys(purchase.REFERENCE.findall(q.upper())))
    if body.mode in ("auto", "erp") and (refs or re.search(r"PUR-ORD-|MAT-PRE-", q, re.I)):
        other_ids = purchase.REFERENCE.sub("", q.upper())
        if re.search(r"삭제|변경|수정|반영|승인|발송|전송|보내|등록|취소|생성해|발주해|처리해|입고해", q):
            yield {"text":"채팅은 조회와 메모 초안만 지원합니다. 실행된 작업은 없습니다.", "source":"읽기 전용"}
        elif (len(refs) != 1 or SERIAL.search(other_ids)
              or re.search(r"PUR-ORD-|MAT-PRE-|(?:[A-Z]+-)+\d{4}-\d+", other_ids)):
            yield {"text":"발주서 또는 입고 전표의 정확한 번호를 하나만 입력하세요.", "source":"입력 확인"}
        elif re.search(r"단가|원가|매출|금액|지급|청구|결제|세금", q):
            yield {"text":"구매 채팅에서는 입고 수량과 연결 전표만 조회합니다. 금액은 구매 문서 대조에서 확인하세요.", "source":"조회 범위"}
        elif buyer:
            yield buyer(refs[0], bool(re.search("메모|초안|검토서|보고서", q)))
        else:
            yield {"text":"구매 전표 조회를 사용할 수 없습니다.", "source":"조회 범위"}
        return
    docs = DOC.findall(q.upper()) if body.mode != "general" else []
    remainder = DOC.sub("", q.upper()) if body.mode != "general" else ""
    serials = list(dict.fromkeys(SERIAL.findall(remainder)))
    remainder = SERIAL.sub("", remainder)
    lots = list(dict.fromkeys(LOT.findall(remainder)))
    lot = lots[0] if lots else body.lot
    def result(text, source, page=None, document=None):
        selected = lot if source not in {"입력 확인", "조회 범위", "읽기 전용", "검사 기록"} else None
        return dict(text=text, source=source, page=page, lot=selected, document=document)

    unknown = LOT.sub("", remainder)
    if re.search(r"(?<![A-Z0-9])(?:QC|QA|RPT|IR|R|LOT|[A-Z]{1,3})-\d|(?:LOT|로트)\s*[:#]?\s*\d", unknown) or any(
        n.split("-")[0] in {"QC", "QA", "RPT", "IR"} for n in lots
    ):
        yield result("번호를 확인해 주세요. LOT는 R-2411-07, 성적서는 QC-2412-003 형식으로 입력해 주세요.", "입력 확인")
        return
    if len(lots) > 1 or len(set(docs)) > 1:
        yield result("한 번에 한 LOT 또는 한 문서 번호를 지정해 주세요.", "입력 확인")
        return
    if len(serials) > 1 or (serials and docs):
        yield result("한 번에 제품 시리얼 하나를 지정해 주세요.", "입력 확인")
        return
    kind, route = intent(q, body.mode)
    yield {"router": route}
    if kind == "general":
        yield {"source": "로컬 대화 · " + llm.MODEL, "lot": lot}
        yield from general_answer(body)
        return
    if kind == "unsupported":
        yield result("현재 채팅에서 해당 항목은 조회할 수 없습니다. 재고, 출하 경로, 문서 연결, 성적서, 입고 검사, 승인 대기 요청을 확인할 수 있어요.", "조회 범위")
        return
    if kind == "change":
        yield result("채팅에서는 변경하거나 승인할 수 없어요. 변경 요청에서 대상과 근거를 직접 확인해 주세요. 실행된 작업은 없습니다.", "읽기 전용", "requests")
        return
    if kind == "guide":
        yield {**guidance.answer(q), "lot": lot}
        return
    if kind == "serial" and serials and not lots and origins and (
        not lot or re.search(r"역추적|LOT|로트|어떤 자재|어느 자재", q, re.I)
    ):
        data = origins("제품", serials[0])
        paths = data["paths"]
        lines = [f"{serials[0]} · 정방향으로 대조한 LOT {len(paths)}건"]
        for path in paths:
            via = [" · ".join(items) for items in path["layers"]]
            lines.append(" ← ".join([path["serial"], *via, path["lot"]]))
        if not paths:
            lines.append("현재 조회 범위에서 연결 근거를 찾지 못했습니다.")
        if data["limited"]:
            lines.append("조회 한도로 일부 결과만 표시했습니다.")
        if data["unavailable"]:
            lines.append("확인 제한 · " + ", ".join(data["unavailable"]))
        lot = paths[0]["lot"] if len(paths) == 1 else None
        if len(paths) > 1:
            lines.append("여러 LOT가 연결돼 있습니다. 확인할 경로를 선택하세요.")
        yield {**result("\n".join(lines), "ERPNext · 제품 역추적", "flow" if lot else "home"),
               "node": paths[0]["node"] if lot else None,
               "trace": {"paths": paths, "summary": "\n".join([lines[0], *lines[1 + len(paths):]])}}
        return
    if kind == "pending":
        lot, message = pending_target(q, lots, body.lot)
        if message:
            yield result(message, "입력 확인", "requests")
            return
        with SessionLocal() as db:
            pending = db.query(ChangeRequest).filter_by(status="대기")
            if lot:
                pending = pending.filter_by(target=f"Batch/{lot}")
            pending = access.visible(pending)
            count = pending.count()
            lines = [f"• #{r.id}  {r.title}" for r in pending.order_by(ChangeRequest.id.desc()).limit(5)]
        yield result(f"{lot or '조회 가능한 전체'} 승인 대기 요청은 {count}건입니다." + (("\n최근 5건" if count>5 else "") + "\n" + "\n".join(lines) if lines else ""), "변경 요청 DB", "requests")
        return
    if kind == "inspection":
        run = None
        if not (body.run_id or docs or lot):
            yield result("성적서 번호를 입력하거나 성적서 검사에서 결과를 선택해 주세요.", "입력 확인", "agent")
            return
        if body.run_id and not docs and not lots:
            run = snapshot(body.run_id)
        else:
            with SessionLocal() as db:
                records = db.query(ChangeRequest).filter_by(kind="lot_block")
                if lot and (lots or not docs):
                    records = records.filter_by(target=f"Batch/{lot}")
                if docs:
                    records = records.filter(ChangeRequest.evidence["document"]["doc_no"].as_string() == docs[0])
                cr = access.visible(records).order_by(ChangeRequest.id.desc()).first()
                if cr:
                    run = snapshot(cr.run_id)
        if not run or not run.get("judgment"):
            yield result("해당 검사 기록을 찾지 못했어요. 성적서 검사에서 PDF를 처리한 뒤 ‘이 결과 질문하기’를 눌러 주세요.", "검사 기록", "agent")
            return
        f, j = run["extraction"]["fields"], run["judgment"]
        lot = f.get("lot_no")
        if docs and lots and lot != lots[0]:
            yield result("해당 문서와 LOT가 일치하지 않습니다.", "입력 확인", "agent")
            return
        label = "확인 필요" if run.get("outcome") == "사람 확인 필요" else j["verdict"]
        lines = [f"{f.get('doc_no') or run['file_name']} · {lot or 'LOT 미확인'} · {label}"]
        for i, c in enumerate(j["checks"]):
            if not c["grounded"]:
                continue
            reason = c["reason"]
            if label == "확인 필요" and c.get("pass"):
                reason = reason.replace("→ 합격", "→ 수치 기준 이내")
            lines.append("• " + reason)
            quote = c.get("evidence") or (run["extraction"]["evidence"]["measurements"][i] if len(j["checks"]) == len(run["extraction"]["evidence"]["measurements"]) else None)
            if quote:
                lines.append(f"  {quote['page']}쪽  “{quote['quote'][:180]}”")
        if run.get("outcome") == "사람 확인 필요":
            lines.append(run["steps"][-1]["detail"])
        yield {**result("\n".join(lines), "성적서 검사 기록", "agent", run["run_id"]),
               "flow_scope": "inspection", "flow_doc": f.get("doc_no")}
        return
    if kind == "quality":
        scoped = lots or re.search(r"이\s*(LOT|로트)", q, re.I)
        if scoped and not lot:
            yield result("입고 검사를 조회할 LOT 번호를 알려 주세요.", "입력 확인")
            return
        try:
            records = quality()
        except (HTTPException, httpx.HTTPError, ERPError):
            yield result("입고 검사 이력을 끝까지 확인할 수 없어 집계를 보류했습니다. ERP 조회 권한과 연결 상태를 확인하세요.", "조회 범위")
            return
        answer = quality_chat.answer(q, records, lot if scoped else None)
        if answer is None:
            yield result(quality_chat.CLARIFY, "입력 확인")
        else:
            yield result(answer, "ERPNext · 입고 검사", "quality")
        return
    if not lot:
        yield result("조회할 LOT 번호를 알려 주세요.", "입력 확인")
        return
    if kind in {"serial", "supplier", "unshipped"}:
        g = flow(lot)
        suppliers = next((s["items"] for s in g["stages"] if s["id"] == "supplier"), [])
        products = g["outputs"]
        restricted = {o["id"] for o in products if o.get("shipping_status") == "restricted"}
        node = None
        if kind == "supplier":
            lines = [f"{lot} 공급사 · " + (", ".join(suppliers) or "입고 기록에서 확인되지 않습니다.")]
            if len(suppliers) == 1:
                node = "supplier:" + suppliers[0]
            elif len(suppliers) > 1:
                lines.append("같은 LOT에 여러 공급사가 있어 제품별 공급사는 구분할 수 없습니다.")
            lines.extend(f"• {d['number']} · {d.get('note') or '공급사 미확인'}" for d in g["docs"] if d["kind"] == "receipt")
            lines.extend(f"• {o['serial']} → {o['customer']}" for o in products if o.get("customer") and o["id"] not in restricted)
        elif kind == "unshipped":
            rows = [o for o in products if o["id"] not in restricted and not o.get("delivery") and not o.get("customer")]
            lines = [f"{lot} · 완제품 {len(products)}개 중 출하 기록이 없는 제품 {len(rows)}개" if products
                     else f"{lot} · 완제품 기록을 확인할 수 없습니다."]
            lines.extend("• " + o["serial"] for o in rows)
            if restricted and not rows:
                lines = [f"{lot} · 조회 범위에서 미출하 여부를 확정할 수 없습니다."]
            if len(rows) == 1:
                node = rows[0]["id"]
        else:
            trace = g["trace"]
            item = next((n for n in trace["nodes"] if n["kind"] == "unit" and n["label"].upper() == serials[0]), None)
            if not item:
                yield result(f"{lot}에서 {serials[0]} 시리얼을 찾지 못했습니다. LOT와 번호를 확인해 주세요.", "ERPNext · 시리얼 추적", "flow")
                return
            node = item["id"]
            lines = [f"{lot} · {item['label']}"]
            related = {node}
            for direction in ("source", "target"):
                dest = "target" if direction == "source" else "source"
                queue = [node]
                seen = {node}
                for current in queue:
                    for edge in trace["edges"]:
                        if edge[direction] == current and edge[dest] not in seen:
                            seen.add(edge[dest])
                            queue.append(edge[dest])
                related.update(seen)
            linked = [n["label"] for n in trace["nodes"] if n["kind"] == "unit" and n["id"] in related and n["id"] != node]
            if linked:
                lines.append("연결된 시리얼 · " + ", ".join(linked))
            for o in products:
                if o["id"] in related and o["id"] not in restricted:
                    lines.append(f"• {o['serial']} → " + (" · ".join(v for v in (o.get("customer"), o.get("delivery")) if v) or "출하 기록 없음"))
            restricted &= related
        if restricted:
            lines.append(f"조회 제한 · 완제품 {len(restricted)}개는 출하 여부 확인 불가")
        yield {**result("\n".join(lines), "ERPNext · 입고 및 출하 기록", "flow"), "node": node, "flow_scope": kind}
        return
    if kind == "stock":
        b = batch(lot)
        qty = f"{float(b['qty']):g}개" if b["qty"] is not None else "수량 미확인"
        state = "사용 중지" if b["disabled"] else "중지 설정 없음"
        yield {**result(f"{lot} · {b['item_code']}\n재고 {qty} · ERP 등록 상태 {state}\n품질 판정은 흐름도의 검사 문서에서 확인하세요.", "ERPNext · LOT", "flow"), "flow_scope": "stock"}
    elif kind == "impact":
        g = impact(lot)
        sm = g["summary"]
        status = f"출하 {sm['shipped']}개"
        if sm.get("shipping_restricted"):
            status = f"출하 확인 {sm['shipped']}개 · 조회 제한으로 확인 불가 {sm['shipping_restricted']}개"
        lines = [f"{lot} → 중간품 {sm['intermediate']}개 · 완제품 {sm['finished']}개 · {status}"]
        lines.extend(f"• {n['label']} → {n['shipped']['customer']} ({n['shipped']['delivery_note']})"
                     for n in g["nodes"] if n.get("shipped") and n.get("shipping_status") != "restricted")
        yield {**result("\n".join(lines), "ERPNext · 시리얼 추적", "impact"), "flow_scope": "shipped"}
    elif kind == "flow":
        g = flow(lot)
        s = g["summary"]
        lines = [f"{lot} · 문서 {s['docs']}건 · 부서 {s['depts']}개",
                 f"강한 연결 {s['strong']}개, 약한 연결 {s['weak']}개입니다.",
                 "빠진 연결 " + (", ".join(m["label"] for m in g["missing"]) or "없음")]
        if g.get("unavailable"):
            lines.append("조회 제한 " + ", ".join(m["label"] for m in g["unavailable"]))
        yield result("\n".join(lines), "ERPNext · 업무 흐름", "flow")


def stream(body, **tools):
    def encode(event):
        return json.dumps(event, ensure_ascii=False) + "\n"
    try:
        for event in reply(body, **tools):
            yield encode(event)
    except HTTPException as e:
        yield encode({"error": "LOT 또는 기록을 찾지 못했습니다." if e.status_code == 404 else "ERPNext 조회에 실패했습니다. 번호와 연결 상태를 확인해 주세요."})
    except KeyError:
        yield encode({"error": "대상이나 기록을 찾을 수 없습니다. LOT 번호를 확인해 주세요."})
    except (httpx.HTTPError, ERPError, ValueError):
        yield encode({"error": "조회에 실패했습니다. ERPNext 또는 로컬 모델 연결을 확인해 주세요."})
    except RuntimeError as e:
        yield encode({"error": str(e)})
    except (TypeError, AttributeError, IndexError):
        yield encode({"error": "조회 결과의 필수 정보가 누락됐습니다. 원본 기록을 확인해 주세요."})
    yield encode({"done": True})
