"""성적서에서 정해진 칸을 뽑고, 각 값이 문서 어디에 있는지(근거)를 붙인다.

- LLM이 켜져 있으면 LLM이 JSON 스키마에 맞춰 뽑는다.
- 규칙(사전 기반, rules.py)은 항상 돌린다. LLM이 켜져 있으면 두 결과를 비교해서
  판정이 다르면 '확인 필요'로 사람에게 넘긴다 (judge.cross_check).
- 어느 쪽이든 마지막에 '값이 실제로 문서에 있는지'를 코드로 확인한다.
  문서에 없는 값(지어낸 값)은 근거 없음으로 표시되고 판정에 쓰이지 않는다.
"""
import hashlib
import json
import os
import re
from pathlib import Path

from . import llm, rules
from .measurement import TOKEN, UNITS, interval, measurement, number

CACHE_DIR = Path(os.environ.get("COPILOT_DATA_DIR") or Path(__file__).resolve().parents[2] / "data") / "llm_cache"

SCHEMA = {
    "type": "object",
    "properties": {
        "doc_no": {"type": "string", "description": "문서 번호 (Report No.). 예: QC-2412-003"},
        "doc_title": {"type": "string", "description": "문서 제목. 예: 재검사 성적서"},
        "inspected_at": {"type": "string", "description": "검사일 YYYY-MM-DD"},
        "supplier": {"type": "string", "description": "성적서를 발행한 회사"},
        "item_code": {"type": "string", "description": "품목 코드 (Part No.). 예: RD-80"},
        "lot_no": {"type": "string", "description": "LOT 번호 (Lot No.). 예: R-2411-07"},
        "lot_qty": {"type": "string", "description": "LOT 수량 (Lot Qty)"},
        "measurements": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "name": {"type": "string", "description": "검사 항목 이름"},
                    "unit": {"type": "string"},
                    "spec": {"type": "string", "description": "기준. 예: 1.0 이하"},
                    "measured": {"type": "string", "description": "측정값 숫자만. 예: 1.4. 값이 없거나 '측정 불가'면 빈 문자열"},
                    "doc_verdict": {"type": "string", "description": "문서에 적힌 판정"},
                },
                "required": ["name", "unit", "spec", "measured", "doc_verdict"],
            },
        },
        "doc_overall": {"type": "string", "description": "문서에 적힌 종합 판정"},
        "note": {"type": "string", "description": "비고"},
    },
    "required": ["doc_no", "item_code", "lot_no", "measurements", "doc_overall"],
}

SYSTEM = """너는 제조 품질 문서(검사 성적서)에서 값을 옮겨 적는 도우미다.
규칙:
- 문서에 적힌 글자를 그대로 옮긴다. 문서에 없는 값은 빈 문자열로 둔다. 추측하지 않는다.
- 계산하거나 합격/불합격을 직접 판단하지 않는다. 문서에 적힌 판정만 옮긴다.
- 표가 아니라 문장으로 적힌 문서도 있다. 문장 안의 값도 옮긴다.
- 영어 문서면 항목 이름은 문서 그대로(예: Backlash) 둔다.
- 측정 항목은 숫자 측정값이 있는 항목(예: 백래시, 로스트 모션)을 모두 넣는다.
예시 — 문장: "백래시는 평균 1.35 arcmin이었고 기준은 1.0 arcmin 이하입니다."
→ {"name": "백래시", "unit": "arcmin", "spec": "1.0 arcmin 이하", "measured": "1.35", "doc_verdict": ""}"""


def extract(pages: list[str]) -> dict:
    """LLM이 켜져 있으면 LLM과 규칙 두 방식으로 뽑고 서로 비교한다 (교차 확인)."""
    text = compact("\n".join(pages))
    by_rules = rules.extract(pages)
    if not llm.available():
        return {"fields": by_rules, "extracted_by": "규칙 (LLM 꺼짐)", "evidence": _ground(by_rules, pages), "cross_check": None}
    try:
        by_llm, cached = _cached_llm(text)
    except Exception as e:  # LLM 오류 시 규칙으로 대체
        return {"fields": by_rules, "extracted_by": f"규칙 (LLM 오류: {type(e).__name__})",
                "evidence": _ground(by_rules, pages), "cross_check": None}
    # LLM이 비운 머리 칸은 규칙 값으로 채운다 (규칙 값은 모두 문서에 그대로 있는 글자)
    for k in ("doc_no", "lot_no", "item_code", "doc_overall"):
        if not by_llm.get(k) and by_rules.get(k):
            by_llm[k] = by_rules[k]
    from .layout import bind_model
    from .judge import norm, _spec
    by_llm = bind_model(by_llm, by_rules, norm, _spec)
    ev_llm = _ground(by_llm, pages)
    return {"fields": by_llm, "cached": cached, "extracted_by": f"LLM ({llm.MODEL}{', 캐시' if cached else ''}) + 규칙 교차 확인", "evidence": ev_llm,
            "cross_check": {"rules": by_rules, "rules_evidence": _ground(by_rules, pages)}}


def _validate(fields: dict) -> None:
    """형식 강제가 없는 모델과 기존 캐시에도 같은 필수 키·자료형 검사를 적용한다."""
    rows = fields.get("measurements") if isinstance(fields, dict) else None
    if not isinstance(rows, list):
        raise llm.LLMError("측정값 목록 누락")
    for obj, spec in [(fields, SCHEMA)] + [(row, SCHEMA["properties"]["measurements"]["items"]) for row in rows]:
        if not isinstance(obj, dict) or not all(key in obj for key in spec["required"]):
            raise llm.LLMError("필수 항목 누락")
        for key, value in obj.items():
            if key in {"origin", "structure", "initial", "review", "model_rows", "unresolved", "aligned"}:
                raise llm.LLMError("모델이 원문 구조 필드를 직접 설정할 수 없습니다.")
            if key != "measurements" and not isinstance(value, str):
                raise llm.LLMError(f"{key} 값 형식 오류")


CACHE_VERSION = "1"  # 프롬프트·스키마를 바꾸면 올린다


def _cached_llm(text: str) -> tuple[dict, bool]:
    """같은 문서(같은 글)·같은 모델이면 LLM을 다시 부르지 않는다 (속도). 결과는 data/llm_cache/에 저장."""
    prompt = SYSTEM
    if re.search(r"(?:하한|상한|LSL|USL).*(?:측정값|실측|actual)|(?:측정값|실측|actual).*(?:하한|상한|LSL|USL)", text, re.I):
        from .layout import label_columns
        text = label_columns(text)
        prompt += """
표의 열 제목 순서에 맞게 각 칸을 읽는다. '-'는 빈칸이다. 측정값 또는 실측 열의 숫자 하나만 measured에 넣는다.
하한 열의 숫자는 '숫자 이상', 상한 열의 숫자는 '숫자 이하'로 spec에 쓴다. 둘 다 있으면 '하한숫자 이상 상한숫자 이하'로 쓴다.
검사 항목마다 한 행씩 출력하고 문서에 없는 수치는 절대로 채우지 않는다."""
    key = hashlib.sha256(f"{CACHE_VERSION}|{llm.MODEL}|{prompt}|{text}".encode()).hexdigest()
    path = CACHE_DIR / f"{key}.json"
    if os.getenv("LLM_CACHE", "1") == "1" and path.exists():
        try:
            fields = json.loads(path.read_text(encoding="utf-8"))
            _validate(fields)
            return fields, True
        except (ValueError, llm.LLMError):
            pass
    fields = llm.chat_json(prompt, f"다음 성적서에서 값을 뽑아라.\n\n{text}", SCHEMA)
    _validate(fields)
    if os.getenv("LLM_CACHE", "1") == "1":
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(fields, ensure_ascii=False), encoding="utf-8")
    return fields, False


def compact(text: str) -> str:
    """LLM에 보낼 글을 줄인다: 빈 줄·반복 공백·평가용 꼬리말 제거 (속도)."""
    lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in text.splitlines()]
    return "\n".join(ln for ln in lines if ln and not ln.startswith("본 문서는 ERP Copilot"))


def _sample_evidence(row, pages):
    """모든 표본에 기준을 적용한다고 명시한 경우에만 한 줄 전체를 대조한다."""
    parts = re.split(r"[,;]\s+", row.get("measured", "").strip())
    name = row.get("name", "").strip()
    if not name or not 2 <= len(parts) <= 100 or any(number(v) is None for v in parts):
        return None
    for pno, page in enumerate(pages, 1):
        if not any(name in line and re.search(r"모든\s*표본|표본\s*각각|each sample", line, re.I)
                   for line in page.splitlines()):
            continue
        for line in page.splitlines():
            if not line.strip().startswith(name):
                continue
            tail = line.strip()[len(name):].strip()
            tail = re.sub(rf"^\((?:{UNITS})\)\s*", "", tail, flags=re.I)
            tokens = re.split(r"[,;]?\s+", tail)
            if len(parts) != len(tokens) or any(not re.fullmatch(TOKEN, t) for t in tokens):
                continue
            if all(number(a) == number(b) for a, b in zip(tokens, parts)):
                return {"page": pno, "quote": line.strip(), "samples": tokens}
    return None


def _ground(fields: dict, pages: list[str]) -> dict:
    """값마다 문서에서 그 값이 들어 있는 곳을 찾아 근거로 붙인다.

    먼저 한 줄 안에서 찾고, 없으면 줄바꿈을 무시하고 값 주변 80자 안에서 찾는다.
    """

    def locate(*needles: str, value=None) -> dict | None:
        needles = [n for n in needles if n]
        if not needles:
            return None
        if value is not None:
            def literal(raw):
                escaped = re.escape(raw).replace(",", "[.,]")
                if "." in raw and len(raw.split(".")[1]) <= 2:
                    escaped = escaped.replace(r"\.", "[.,]")
                return escaped

            numeric = r"\s*[~～∼]\s*".join(map(literal, value)) if isinstance(value, tuple) else literal(value)
            anchor = re.compile(rf"(?<![\d.,+-]){numeric}(?!\d|[.,]\d)")
        else:
            anchor = re.compile(re.escape(needles[-1]))
        for pno, page in enumerate(pages, start=1):
            for line in page.splitlines():
                if anchor.search(line) and all(n in line for n in needles):
                    return {"page": pno, "quote": line.strip()}
        for pno, page in enumerate(pages, start=1):
            flat = re.sub(r"\s+", " ", page)
            for m in anchor.finditer(flat):
                lo, hi = max(0, m.start() - 80), min(len(flat), m.end() + 80)
                if all(n in flat[lo:hi] for n in needles):
                    return {"page": pno, "quote": "…" + flat[lo:hi].strip() + "…"}
        return None

    ev = {k: locate(fields.get(k, "")) for k in ("doc_no", "inspected_at", "item_code", "lot_no")}
    ev.update(rules.verdict_evidence(pages))
    ev["measurements"] = []
    ev["unverified_rows"] = {}
    for row in fields.get("measurements", []):
        value = measurement(row.get("measured")) or interval(row.get("measured"))
        evidence = locate(row.get("name", ""), value=value) if value else _sample_evidence(row, pages)
        origin = row.get("origin")
        if isinstance(origin, dict) and value:
            evidence = origin
        if not evidence and row.get("name"):
            # 항목 위치는 검토용이다. 숫자가 문서에 있다는 근거로 사용하지 않는다.
            ev["unverified_rows"][row["name"]] = locate(row["name"])
        ev["measurements"].append(evidence)
    return ev
