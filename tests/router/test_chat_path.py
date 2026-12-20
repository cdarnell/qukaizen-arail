"""ModelRouter.chat and the two backend chat() methods (software-factory S1, step 1).

R-D7-1: the chat() request body carries messages, tools, temperature and num_predict
        (OllamaNativeBackend.complete drops temperature; BACKLOG D7).
R-tokens-1: input tokens are the server-reported count, with the source recorded.
F11: the deadline is a parameter, not a fixed 120 s.
F27: the hold gate refuses an agent-kind call.
"""
from __future__ import annotations

import pytest

from arail import agent_context
from arail.router import backends as be
from arail.router.backends import ChatTurn, OllamaNativeBackend, OpenAICompatBackend
from arail.router.core import CloudBackendBlocked, ModelRouter


class _Resp:
    def __init__(self, payload, status=200):
        self._p, self.status_code = payload, status

    def json(self):
        return self._p

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")


class _Session:
    def __init__(self, payload, tags=None):
        self.payload, self.tags, self.calls = payload, tags, []

    def post(self, url, headers=None, json=None, timeout=None):
        self.calls.append({"url": url, "json": json, "timeout": timeout})
        return _Resp(self.payload)

    def get(self, url, timeout=None):
        self.calls.append({"url": url, "json": None, "timeout": timeout})
        return _Resp(self.tags if self.tags is not None else {})


def _ollama(payload, tags=None):
    b = OllamaNativeBackend.__new__(OllamaNativeBackend)
    b._session = _Session(payload, tags)
    b.base_url = "http://127.0.0.1:11434/v1"
    b.model_name = "m1"
    b.api_key = "not-needed"
    b.backend_name = "ollama:native"
    b._num_ctx = 8192
    return b


def _openai(payload, tags=None):
    b = OpenAICompatBackend.__new__(OpenAICompatBackend)
    b._session = _Session(payload, tags)
    b.base_url = "http://127.0.0.1:8081/v1"
    b.model_name = "m2"
    b.api_key = "not-needed"
    return b


TOOLS = [{"type": "function", "function": {"name": "read_file", "description": "d",
          "parameters": {"type": "object", "properties": {"path": {"type": "string"}}}}}]
MSGS = [
    {"role": "system", "content": "sys"},
    {"role": "user", "content": "go"},
    {"role": "assistant", "content": "", "tool_calls": [{"id": "c1", "name": "read_file", "arguments": {"path": "a"}}]},
    {"role": "tool", "tool_call_id": "c1", "name": "read_file", "content": "1: x"},
]
OLLAMA_REPLY = {"model": "m1", "done": True, "done_reason": "stop", "prompt_eval_count": 321, "eval_count": 7,
                "message": {"role": "assistant", "content": "",
                            "tool_calls": [{"function": {"name": "read_file", "arguments": {"path": "b.txt"}}}]}}


def test_ollama_chat_body_carries_messages_tools_temperature():
    b = _ollama(OLLAMA_REPLY)
    b.chat(MSGS, TOOLS, max_tokens=300, temperature=0.0, think=False, deadline_s=33, tool_mode="native")
    call = b._session.calls[0]
    body = call["json"]
    assert call["url"].endswith("/api/chat") and "/v1/" not in call["url"]
    assert len(body["messages"]) == 4 and body["messages"][0]["role"] == "system"
    assert body["tools"] == TOOLS
    assert body["options"]["temperature"] == 0.0
    assert body["options"]["num_predict"] == 300
    assert body["options"]["num_ctx"] == 8192
    assert body["think"] is False and body["stream"] is False
    assert call["timeout"] == 33


def test_ollama_chat_translates_tool_messages():
    b = _ollama(OLLAMA_REPLY)
    b.chat(MSGS, TOOLS)
    sent = b._session.calls[0]["json"]["messages"]
    assert sent[2]["tool_calls"] == [{"function": {"name": "read_file", "arguments": {"path": "a"}}}]
    assert sent[3] == {"role": "tool", "tool_name": "read_file", "content": "1: x"}


def test_ollama_text_mode_sends_no_tools():
    b = _ollama(OLLAMA_REPLY)
    b.chat(MSGS, TOOLS, tool_mode="text")
    assert "tools" not in b._session.calls[0]["json"]


def test_ollama_chat_parses_turn_and_reports_tokens():
    b = _ollama(OLLAMA_REPLY, tags={"models": [{"name": "m1:latest", "model": "m1:latest", "digest": "abc123"}]})
    t = b.chat(MSGS, TOOLS)
    assert isinstance(t, ChatTurn)
    assert t.tool_calls == [{"id": "call_0", "name": "read_file", "arguments": {"path": "b.txt"}}]
    assert t.finish_reason == "tool_calls"
    assert t.usage == {"input": 321, "output": 7, "input_source": "reported"}
    assert t.model_digest == "abc123"


def test_ollama_input_tokens_estimated_when_server_omits_count():
    reply = dict(OLLAMA_REPLY)
    reply.pop("prompt_eval_count")
    t = _ollama(reply).chat(MSGS, TOOLS)
    assert t.usage["input_source"] == "estimated" and t.usage["input"] >= 1


def test_openai_chat_body_and_parse():
    reply = {"model": "m2", "choices": [{"finish_reason": "tool_calls", "message": {
        "content": None, "tool_calls": [{"id": "x9", "type": "function",
                                          "function": {"name": "read_file", "arguments": "{\"path\": \"z\"}"}}]}}],
             "usage": {"prompt_tokens": 77, "completion_tokens": 5}}
    b = _openai(reply, tags={"data": [{"id": "m2", "meta": {"n_params": 1}}]})
    t = b.chat(MSGS, TOOLS, max_tokens=64, temperature=0.0, deadline_s=9)
    call = b._session.calls[0]
    body = call["json"]
    assert call["url"].endswith("/chat/completions") and call["timeout"] == 9
    assert body["temperature"] == 0.0 and body["max_tokens"] == 64 and body["tools"] == TOOLS
    assert body["messages"][2]["tool_calls"][0]["function"]["arguments"] == "{\"path\": \"a\"}"
    assert body["messages"][3] == {"role": "tool", "tool_call_id": "c1", "content": "1: x"}
    assert t.tool_calls == [{"id": "x9", "name": "read_file", "arguments": {"path": "z"}}]
    assert t.usage == {"input": 77, "output": 5, "input_source": "reported"}
    assert t.model_digest.startswith("derived:")


def test_openai_malformed_arguments_are_kept_visible():
    reply = {"model": "m2", "choices": [{"finish_reason": "tool_calls", "message": {
        "content": "", "tool_calls": [{"id": "x", "function": {"name": "read_file", "arguments": "{oops"}}]}}],
             "usage": {"prompt_tokens": 1, "completion_tokens": 1}}
    t = _openai(reply).chat(MSGS, TOOLS)
    assert t.tool_calls[0]["arguments"] == {"__malformed__": "{oops"}


def test_base_backend_chat_is_not_implemented():
    class B(be.BaseBackend):
        def complete(self, *a, **k): ...
        def health_check(self): return True
    with pytest.raises(NotImplementedError):
        B().chat([], None)


# ---- router chokepoint ----------------------------------------------------

@pytest.fixture
def traced(monkeypatch):
    recs, costs = [], []
    monkeypatch.setattr("arail.agent_trace.record", lambda **f: recs.append(f))
    monkeypatch.setattr("arail.costs.cost_tracker.track", lambda **k: costs.append(k) or None)
    monkeypatch.setattr("arail.router.core.cost_tracker.track", lambda **k: costs.append(k) or None)
    return recs, costs


def test_router_chat_records_one_trace_with_reported_tokens(traced):
    recs, costs = traced
    r = ModelRouter.from_backend(_ollama(OLLAMA_REPLY), "ollama_native")
    with agent_context.agent_call("dev"):
        t = r.chat(MSGS, TOOLS)
    assert len(recs) == 1
    rec = recs[0]
    assert rec["outcome"] == "ok" and rec["agent_id"] == "dev" and rec["kind"] == "agent"
    assert rec["tokens_in"] == 321 and rec["tokens_out"] == 7          # R-tokens-1
    assert rec["attrs"]["input_source"] == "reported" and rec["attrs"]["tool_mode"] == "native"
    assert costs[0]["tokens_in"] == 321
    assert t.usage["input"] == 321


def test_router_chat_error_is_traced_and_raised(traced):
    recs, _ = traced
    b = _ollama(OLLAMA_REPLY)
    b._session.post = lambda *a, **k: (_ for _ in ()).throw(TimeoutError("slow"))
    r = ModelRouter.from_backend(b, "ollama_native")
    with pytest.raises(TimeoutError):
        r.chat(MSGS, TOOLS, deadline_s=1)
    assert len(recs) == 1 and recs[0]["outcome"] == "error" and recs[0]["error_class"] == "TimeoutError"


def test_router_chat_refused_when_agents_held(traced, monkeypatch):
    recs, _ = traced
    monkeypatch.setattr("arail.scheduler.jobs_halted", lambda: True)
    b = _ollama(OLLAMA_REPLY)
    r = ModelRouter.from_backend(b, "ollama_native")
    with agent_context.agent_call("dev"):
        with pytest.raises(agent_context.AgentHeldError):
            r.chat(MSGS, TOOLS)
    assert b._session.calls == []                                       # nothing left the process
    assert recs[0]["outcome"] == "refused_halted"


def test_router_chat_refuses_cloud_backend_while_airgapped(traced, monkeypatch):
    monkeypatch.setenv("LAB_MODE", "airgapped")
    r = ModelRouter.from_backend(_openai({}), "claude")                 # from_backend skips __init__'s check
    with pytest.raises(CloudBackendBlocked):
        r.chat(MSGS, TOOLS)
