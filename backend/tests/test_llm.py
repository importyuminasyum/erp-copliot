"""LLM 클라이언트: Ollama/OpenAI 호환 서버의 여러 답 모양을 가짜 서버로 재현해 확인한다."""
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from app.agent import llm

GOOD = {"lot_no": "R-2411-07", "measurements": []}


def serve(handler_fn, ollama=True):
    """handler_fn(path, body) -> (status, dict). 반환: (base_url, 받은 요청 목록)"""
    seen = []

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, status, obj):
            b = json.dumps(obj, ensure_ascii=False).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b)

        def do_GET(self):
            if self.path == "/api/version":
                return self._send(200, {"version": "0.17.6"}) if ollama else self._send(404, {})
            if self.path == "/v1/models":
                return self._send(200, {"data": [{"id": "m"}]})
            self._send(404, {})

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            seen.append((self.path, body))
            self._send(*handler_fn(self.path, body))

    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{srv.server_port}/v1", seen, srv


@pytest.fixture
def use(monkeypatch):
    servers = []

    def _use(handler_fn, ollama=True):
        base, seen, srv = serve(handler_fn, ollama)
        servers.append(srv)
        monkeypatch.setattr(llm, "BASE_URL", base)
        monkeypatch.setattr(llm, "ROOT", base[:-3])
        monkeypatch.setattr(llm, "MODE", "auto")
        monkeypatch.setattr(llm, "_kind", None)
        return seen

    yield _use
    for s in servers:
        s.shutdown()


def test_ollama_native_with_thinking_off(use):
    seen = use(lambda p, b: (200, {"message": {"content": json.dumps(GOOD)}}))
    assert llm.available() and llm.kind() == "ollama"
    assert llm.chat_json("s", "u", {"type": "object"}) == GOOD
    path, body = seen[0]
    assert path == "/api/chat" and body["think"] is False and body["format"] == {"type": "object"}


def test_ollama_falls_back_to_thinking_when_format_ignored(use):
    """Qwen3.5 + think=false 에서 형식이 무시되고 글로 답하는 경우 → think=true로 다시."""
    seen = use(lambda p, b: (200, {"message": {"content": "백래시는 1.4입니다." if not b["think"] else json.dumps(GOOD)}}))
    assert llm.chat_json("s", "u", {"type": "object"}) == GOOD
    assert [b["think"] for _, b in seen] == [False, True]


def test_think_tags_and_surrounding_text_are_removed(use):
    use(lambda p, b: (200, {"message": {"content": "<think>음… 값을 찾자 {틀린}</think>\n결과:\n```json\n" + json.dumps(GOOD) + "\n```"}}))
    assert llm.chat_json("s", "u", {}) == GOOD


def test_openai_compatible_server(use):
    seen = use(lambda p, b: (200, {"choices": [{"message": {"content": "답: " + json.dumps(GOOD) + " 끝"}}]}), ollama=False)
    assert llm.kind() == "openai"
    assert llm.chat_json("s", "u", {"type": "object"}) == GOOD
    assert seen[0][0] == "/v1/chat/completions" and seen[0][1]["response_format"]["type"] == "json_schema"


def test_no_json_raises(use):
    use(lambda p, b: (200, {"message": {"content": "모르겠습니다"}}))
    with pytest.raises(llm.LLMError):
        llm.chat_json("s", "u", {})


def test_off_mode(monkeypatch):
    monkeypatch.setattr(llm, "MODE", "off")
    monkeypatch.setattr(llm, "_kind", None)
    assert llm.available() is False


def test_ollama_without_structured_output(use):
    def chat(path, body):
        if "format" in body:
            return 501, {"error": "structured output is unavailable"}
        return 200, {"message": {"content": json.dumps(GOOD)}}

    seen = use(chat)
    assert llm.chat_json("s", "u", {"type": "object"}) == GOOD
    assert len(seen) == 2 and "format" not in seen[1][1]
    assert seen[0][1]["messages"] == seen[1][1]["messages"]


def test_cache_hit_is_distinct_from_inference(use, monkeypatch, tmp_path):
    from app.agent import extract
    monkeypatch.setattr(extract, "CACHE_DIR", tmp_path)
    monkeypatch.setenv("LLM_CACHE", "1")
    fields = {**GOOD, "doc_no": "QC-2412-003", "item_code": "RD-80", "doc_overall": ""}
    seen = use(lambda p, b: (200, {"message": {"content": json.dumps(fields)}}))
    assert extract.extract(["LOT R-2411-07"])["cached"] is False
    assert extract.extract(["LOT R-2411-07"])["cached"] is True
    assert len(seen) == 1


def test_invalid_llm_output_falls_back_to_rules(use, monkeypatch):
    from app.agent.extract import extract
    monkeypatch.setenv("LLM_CACHE", "0")
    use(lambda p, b: (200, {"message": {"content": '{"measurements":[null]}'}}))
    result = extract(["품목 코드 RD-80 LOT 번호 R-2411-07"])
    assert result["cross_check"] is None and "LLM 오류" in result["extracted_by"]
    assert result["fields"]["lot_no"] == "R-2411-07"
