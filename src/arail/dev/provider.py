"""Providers for the dev loop: the real one (through ``ModelRouter.chat``) and a scripted fake."""
from __future__ import annotations

import dataclasses
import json
from typing import Any, Callable, Optional

from arail import agent_context
from arail.dev.slots import Slot, build_router
from arail.router.backends import ChatTurn

AGENT_ID = "dev"
DEFAULT_CHARS_PER_TOKEN = 2.5


def estimate_tokens(messages: list, tools: Optional[list] = None, chars_per_token: float = DEFAULT_CHARS_PER_TOKEN) -> int:
    """Prompt tokens estimated from characters: message text, tool-call arguments and the tool schemas, over a density
    the probe measured on this server (``chars_per_token``). Used before a call to avoid sending a prompt the server would
    cut, and after it to notice a count that says the server did (review S6)."""
    chars = sum(len(m.get("content") or "") + (len(json.dumps(m["tool_calls"])) if m.get("tool_calls") else 0) for m in messages)
    chars += len(json.dumps(tools)) if tools else 0
    return int(chars / max(chars_per_token, 0.5)) + 4 * len(messages)


class ProviderError(RuntimeError):
    """A provider call failed (timeout, connection, HTTP error). The loop counts it as a failed turn."""


class RouterProvider:
    """One slot, called through the router chokepoint inside ``agent_call("dev")``.

    The hold gate, trace record and cost tracking all happen in ``ModelRouter.chat``.
    A router can be injected (tests wrap a fake backend); otherwise one is built from the slot.
    """

    def __init__(self, slot: Slot, router: Any = None) -> None:
        self.slot = slot
        self.router = router if router is not None else build_router(slot)
        self.model_digest: Optional[str] = None

    @property
    def model(self) -> str:
        return self.slot.model

    def chat(self, messages: list, tools: Optional[list] = None, *, tool_mode: str = "native",
             max_tokens: Optional[int] = None, think: Optional[bool] = None,
             deadline_s: Optional[float] = None, temperature: Optional[float] = None) -> ChatTurn:
        s = self.slot
        with agent_context.agent_call(AGENT_ID):
            turn = self.router.chat(
                messages, tools,
                max_tokens=max_tokens if max_tokens is not None else s.max_output_tokens,
                temperature=temperature if temperature is not None else s.temperature,
                think=think if think is not None else s.think,
                deadline_s=deadline_s if deadline_s is not None else s.deadline_s,
                tool_mode=tool_mode)
        if turn.model_digest:
            self.model_digest = turn.model_digest
        return turn

    def current_digest(self) -> Optional[str]:
        """The model digest without spending a generation (for preflight). None if the server will not say."""
        be = getattr(self.router, "_backend", None)
        fn = getattr(be, "_models_digest", None)
        try:
            self.model_digest = fn() if fn else None
        except Exception:  # noqa: BLE001
            self.model_digest = None
        return self.model_digest

    def healthy(self) -> bool:
        try:
            return bool(self.router._backend.health_check())
        except Exception:  # noqa: BLE001
            return False


def turn(text: str = "", calls: Optional[list] = None, *, tokens_in: Optional[int] = None, tokens_out: int = 20,
         finish: Optional[str] = None, input_source: str = "reported") -> ChatTurn:
    """Build a scripted ``ChatTurn``. ``calls`` is ``[(name, arguments), ...]``. ``tokens_in=None`` means "what a faithful
    server would report for the prompt it was given": ``FakeProvider`` fills it in from the messages."""
    tc = [{"id": f"call_{i}", "name": n, "arguments": a} for i, (n, a) in enumerate(calls or [])]
    return ChatTurn(text=text, tool_calls=tc, finish_reason=finish or ("tool_calls" if tc else "stop"),
                    usage={"input": tokens_in, "output": tokens_out, "input_source": input_source},
                    latency_ms=1.0, model="fake", model_digest="fake-digest", backend="fake")


class FakeProvider:
    """Replays scripted turns, so loop tests need no model.

    ``script`` items are a ``ChatTurn``, an exception instance (raised), or a callable
    ``(messages, tools) -> ChatTurn`` evaluated when reached. When the script runs out the
    last item repeats (a model that keeps doing the same thing), unless ``strict`` is set.
    Every call is kept in ``.calls``.
    """

    def __init__(self, script: list, *, model: str = "fake", digest: Optional[str] = "fake-digest",
                 strict: bool = False, on_call: Optional[Callable[[int], None]] = None) -> None:
        self.script = list(script)
        self.model = model
        self.model_digest = digest
        self.strict = strict
        self.on_call = on_call
        self.calls: list[dict] = []
        self.slot = Slot(tier="local-small", backend="ollama_native", endpoint="http://127.0.0.1:11434/v1",
                         model=model)

    def chat(self, messages: list, tools: Optional[list] = None, *, tool_mode: str = "native",
             max_tokens: Optional[int] = None, think: Optional[bool] = None,
             deadline_s: Optional[float] = None, temperature: Optional[float] = None) -> ChatTurn:
        n = len(self.calls)
        self.calls.append({"messages": [dict(m) for m in messages], "tools": tools, "tool_mode": tool_mode,
                           "max_tokens": max_tokens, "deadline_s": deadline_s})
        if self.on_call:
            self.on_call(n)
        if not self.script:
            raise ProviderError("FakeProvider has no script")
        if n >= len(self.script) and self.strict:
            raise AssertionError(f"FakeProvider script exhausted at call {n}")
        item = self.script[min(n, len(self.script) - 1)]
        if isinstance(item, BaseException):
            raise item
        if callable(item):
            item = item(messages, tools)
        if isinstance(item, ChatTurn) and item.usage.get("input") is None:
            item = dataclasses.replace(item, usage={**item.usage, "input": estimate_tokens(messages, tools if tool_mode == "native" else None)})
        return item

    def current_digest(self) -> Optional[str]:
        return self.model_digest

    def healthy(self) -> bool:
        return True
