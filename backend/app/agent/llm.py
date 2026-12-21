"""로컬 LLM 클라이언트.

- Ollama가 감지되면 Ollama 자체 API(/api/chat)를 쓴다. OpenAI 호환 API로는 생각(thinking) 모드를 끌 수 없어서
  작은 모델이 느려지기 때문이다.
  · 먼저 생각 모드를 끄고 요청 → 답이 JSON이 아니면 생각 모드를 켜고 다시 요청.
    (Qwen3.5는 생각 모드를 끄면 출력 형식 강제가 무시되는 문제가 보고돼 있음: ollama/ollama#14645)
- 그 밖의 서버(vLLM, LM Studio 등)는 OpenAI 호환 API(/v1/chat/completions)를 쓴다.
- 어느 쪽이든 답에서 <think>…</think>를 지우고, 앞뒤 글이 붙어 있어도 JSON 부분만 꺼낸다.
- LLM이 꺼져 있으면 available()이 False → 에이전트는 규칙 기반으로 대신 동작한다.

환경 변수: LLM_BASE_URL(기본 http://localhost:11434/v1), LLM_MODEL(기본 qwen3.5:4b), LLM_API_KEY, LLM_MODE(auto/off)
"""
import json
import os
import re

import httpx

BASE_URL = (os.environ.get("LLM_BASE_URL") or "http://localhost:11434/v1").rstrip("/")  # 빈 값이면 기본값
MODEL = os.environ.get("LLM_MODEL") or "qwen3.5:4b"
API_KEY = os.environ.get("LLM_API_KEY") or "ollama"  # Ollama는 아무 값이나 받음
MODE = os.environ.get("LLM_MODE") or "auto"  # auto / off
TIMEOUT = float(os.environ.get("LLM_TIMEOUT") or 180)

ROOT = re.sub(r"/v1$", "", BASE_URL)  # Ollama 자체 API 주소
_http = httpx.Client(timeout=TIMEOUT, trust_env=False)
_kind: str | None = None  # "ollama" / "openai" / None(꺼짐)


class LLMError(RuntimeError):
    pass


def _detect() -> str | None:
    global _kind
    if MODE == "off":
        return None
    try:
        r = _http.get(f"{ROOT}/api/version", timeout=2)
        if r.status_code == 200 and "version" in r.json():
            _kind = "ollama"
            return _kind
    except (httpx.HTTPError, ValueError):
        pass
    try:
        r = _http.get(f"{BASE_URL}/models", headers={"Authorization": f"Bearer {API_KEY}"}, timeout=2)
        _kind = "openai" if r.status_code == 200 else None
    except httpx.HTTPError:
        _kind = None
    return _kind


def available() -> bool:
    return _detect() is not None


def kind() -> str | None:
    return _kind if _kind is not None else _detect()


def clean(text: str) -> str:
    """<think>…</think> 지우기."""
    return re.sub(r"<think>.*?</think>", "", text or "", flags=re.S).strip()


def parse_json(text: str) -> dict:
    """답 전체가 JSON이 아니어도 ```json 블록이나 첫 { … } 덩어리를 꺼낸다."""
    t = clean(text)
    for candidate in (t, *re.findall(r"```(?:json)?\s*(\{.*?\})\s*```", t, re.S)):
        try:
            v = json.loads(candidate)
            if isinstance(v, dict):
                return v
        except ValueError:
            pass
    start = t.find("{")
    while start != -1:  # 괄호 짝이 맞는 가장 앞의 덩어리
        depth = 0
        for i in range(start, len(t)):
            depth += {"{": 1, "}": -1}.get(t[i], 0)
            if depth == 0:
                try:
                    v = json.loads(t[start:i + 1])
                    if isinstance(v, dict):
                        return v
                except ValueError:
                    break
                break
        start = t.find("{", start + 1)
    raise LLMError("LLM 답에서 JSON을 찾지 못함")


def _ollama(messages: list[dict], schema: dict | None, think: bool, temperature: float,
            *, timeout: float | None = None) -> str:
    body = {"model": MODEL, "messages": messages, "stream": False, "think": think,
            "options": {"temperature": temperature}}
    if schema is not None:
        body["format"] = schema
    r = _http.post(f"{ROOT}/api/chat", json=body, **({"timeout": timeout} if timeout else {}))
    # 일부 MLX 배포판에는 구조화 출력 라이브러리가 없다. 스키마는 이미 메시지에 있다.
    if schema is not None and r.status_code == 501 and "structured output is unavailable" in r.text.lower():
        body.pop("format")
        r = _http.post(f"{ROOT}/api/chat", json=body, **({"timeout": timeout} if timeout else {}))
    if r.status_code != 200:
        raise LLMError(f"Ollama 오류 {r.status_code}: {r.text[:200]}")
    return r.json()["message"]["content"]


def _openai(messages: list[dict], schema: dict | None, temperature: float) -> str:
    body = {"model": MODEL, "temperature": temperature, "messages": messages}
    if schema is not None:
        body["response_format"] = {"type": "json_schema", "json_schema": {"name": "result", "schema": schema}}
    r = _http.post(f"{BASE_URL}/chat/completions", headers={"Authorization": f"Bearer {API_KEY}"}, json=body)
    if r.status_code != 200:
        raise LLMError(f"LLM 오류 {r.status_code}: {r.text[:200]}")
    return r.json()["choices"][0]["message"]["content"] or ""


def chat_json(system: str, user: str, schema: dict) -> dict:
    """JSON 스키마에 맞춘 답을 받는다. 스키마는 프롬프트에도 넣어 형식 강제가 무시돼도 따르게 한다."""
    messages = [
        {"role": "system", "content": f"{system}\n\n반드시 아래 JSON 스키마에 맞는 JSON 하나만 출력하라.\n{json.dumps(schema, ensure_ascii=False)}"},
        {"role": "user", "content": user},
    ]
    if kind() == "ollama":
        try:
            return parse_json(_ollama(messages, schema, think=False, temperature=0))
        except LLMError:
            return parse_json(_ollama(messages, schema, think=True, temperature=0))  # 형식 강제가 확실히 걸리는 쪽
    return parse_json(_openai(messages, schema, temperature=0))


def chat_text(system: str, user: str) -> str:
    messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
    if kind() == "ollama":
        return clean(_ollama(messages, None, think=False, temperature=0.2))
    return clean(_openai(messages, None, temperature=0.2))
