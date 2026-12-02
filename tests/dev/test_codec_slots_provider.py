"""Slots, providers and the tool-call codec (S1 step 2 and 3a): U-slots, U-codec-1..3, U-provider-2."""
from __future__ import annotations

import pytest

from arail.dev import codec
from arail.dev.provider import FakeProvider, ProviderError, RouterProvider, turn
from arail.dev.slots import Slot, SlotError, load_slots, pick_slot

TOOLS = [
    {"type": "function", "function": {"name": "read_file", "description": "read",
     "parameters": {"type": "object", "properties": {"path": {"type": "string"}, "start": {"type": "integer"}},
                    "required": ["path"]}}},
    {"type": "function", "function": {"name": "search", "description": "s",
     "parameters": {"type": "object", "properties": {"pattern": {"type": "string"}}, "required": ["pattern"]}}},
]


def _write(path, text):
    path.write_text(text)
    return path


GOOD = """schema: arail.dev-slots/v1
slots:
  local-small:
    backend: ollama_native
    endpoint: http://127.0.0.1:11434/v1
    model: gemma-4-26b-a4b
    usable_context: 32768
"""


def test_slot_loads_and_local_overlays_committed(tmp_path):
    base = _write(tmp_path / "a.yaml", "schema: arail.dev-slots/v1\nslots: {}\n")
    local = _write(tmp_path / "b.yaml", GOOD)
    slots = load_slots(base, local)
    assert slots["local-small"].model == "gemma-4-26b-a4b" and slots["local-small"].think is False
    assert pick_slot(slots).tier == "local-small"


@pytest.mark.parametrize("bad,why", [
    (GOOD.replace("local-small:", "frontier:"), "frontier"),
    (GOOD.replace("ollama_native", "claude"), "backend"),
    (GOOD.replace("127.0.0.1", "10.0.0.5"), "loopback"),
    (GOOD.replace("127.0.0.1", "api.anthropic.com"), "loopback"),
    (GOOD.replace("schema: arail.dev-slots/v1", "schema: nope"), "schema"),
])
def test_slot_loader_refuses_frontier_cloud_and_remote(tmp_path, bad, why):
    base = _write(tmp_path / "a.yaml", "schema: arail.dev-slots/v1\nslots: {}\n")
    with pytest.raises(SlotError) as e:
        load_slots(base, _write(tmp_path / "b.yaml", bad))
    assert why in str(e.value)


def test_no_slot_is_a_named_error():
    with pytest.raises(SlotError, match="no enabled slot"):
        pick_slot({})


def test_committed_slots_file_is_empty_and_valid():
    from pathlib import Path
    root = Path(__file__).resolve().parents[2]
    assert load_slots(root / "config" / "dev-slots.yaml", root / "nonexistent.yaml") == {}


# ---- codec ----------------------------------------------------------------

def test_codec_native_valid_and_errors():
    d = codec.decode_native([{"id": "a", "name": "read_file", "arguments": {"path": "x"}},
                             {"id": "b", "name": "read_File", "arguments": {"path": "x"}},       # U-codec-2: no repair natively
                             {"id": "c", "name": "search", "arguments": {}},                     # missing required
                             {"id": "d", "name": "search", "arguments": {"__malformed__": "{"}}], TOOLS)
    assert [c["id"] for c in d.calls] == ["a"]
    assert len(d.errors) == 3 and d.repairs == 0
    assert "unknown tool 'read_File'" in d.errors[0]


def test_codec_text_strict_parse_and_unique_case_repair():
    text = 'ok\n```json\n{"tool": "read_File", "arguments": {"path": "a.py"}}\n```'
    d = codec.decode_text(text, TOOLS)
    assert d.calls[0]["name"] == "read_file" and d.repairs == 1 and not d.errors     # U-codec-1


def test_codec_text_rejects_ambiguous_malformed_and_unknown():
    tools2 = TOOLS + [{"type": "function", "function": {"name": "Search", "description": "",
                       "parameters": {"type": "object", "properties": {}}}}]
    amb = codec.decode_text('```json\n{"tool": "SEARCH", "arguments": {"pattern": "x"}}\n```', tools2)
    assert amb.calls == [] and amb.errors                                                  # two names differ only by case
    assert codec.decode_text("```json\n{not json}\n```", TOOLS).errors
    assert codec.decode_text('```json\n{"tool": "rm", "arguments": {}}\n```', TOOLS).errors
    assert codec.decode_text("I think we are done.", TOOLS) == codec.Decoded()             # U-codec-3: prose is no call


def test_codec_text_messages_render_tools_and_results():
    msgs = [{"role": "system", "content": "S"}, {"role": "user", "content": "go"},
            {"role": "assistant", "content": "", "tool_calls": [{"id": "1", "name": "read_file", "arguments": {"path": "a"}}]},
            {"role": "tool", "tool_call_id": "1", "name": "read_file", "content": "1: x"}]
    out = codec.to_text_messages(msgs, TOOLS)
    assert "read_file(path: string" in out[0]["content"]
    assert out[2]["content"].startswith("```json") and out[3] == {"role": "user", "content": "Tool result (read_file):\n1: x"}


# ---- providers ------------------------------------------------------------

def test_fake_provider_replays_and_repeats_last():
    fp = FakeProvider([turn(calls=[("read_file", {"path": "a"})]), turn("done")])
    assert fp.chat([], TOOLS).tool_calls and fp.chat([], TOOLS).text == "done" and fp.chat([], TOOLS).text == "done"
    assert len(fp.calls) == 3


def test_fake_provider_raises_scripted_errors():
    fp = FakeProvider([ProviderError("timeout")])
    with pytest.raises(ProviderError):
        fp.chat([], TOOLS)


def test_router_provider_runs_inside_dev_agent_call_and_passes_slot_limits():
    seen = {}

    class R:
        def chat(self, messages, tools, **kw):
            from arail import agent_context
            seen["ctx"] = agent_context.current()
            seen["kw"] = kw
            return turn("hi")

    slot = Slot(tier="local-small", backend="ollama_native", endpoint="http://127.0.0.1:11434/v1", model="m",
                max_output_tokens=777, deadline_s=12.0)
    out = RouterProvider(slot, router=R()).chat([], TOOLS, tool_mode="text")
    assert out.text == "hi"
    assert seen["ctx"].agent_id == "dev" and seen["ctx"].kind == "agent"
    assert seen["kw"] == {"max_tokens": 777, "temperature": 0.0, "think": False, "deadline_s": 12.0, "tool_mode": "text"}
