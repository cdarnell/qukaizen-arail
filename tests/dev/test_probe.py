"""dev probe: native, then text, digest-keyed (U-probe-1, U-probe-2)."""
from __future__ import annotations

import json

from arail.dev import probe
from arail.dev.provider import FakeProvider, turn
from arail.dev.slots import Slot
from arail.dev.teaching import TEACHING

SLOT = Slot(tier="local-small", backend="ollama_native", endpoint="http://127.0.0.1:11434/v1", model="m",
            usable_context=2048)


def _native_model(break_at=None, wrong_name=False):
    def f(messages, tools):
        done = sum(1 for m in messages if m["role"] == "tool")
        if any(m["role"] == "user" and "Question: what is the maintenance" in m["content"] for m in messages):
            code = [w for m in messages for w in m["content"].split() if w.startswith("K-")]
            return turn(code[0].rstrip(".") if code else "?", tokens_in=1600)
        if done >= 20:
            return turn("SUM=0")
        if break_at is not None and done == break_at:
            return turn(calls=[("read_File" if wrong_name else "read_file", {"path": f"n{done + 2:02d}.txt"})])
        return turn(calls=[("read_file", {"path": f"n{done + 1:02d}.txt"})])
    return f


def _text_model(messages, tools):
    done = sum(1 for m in messages if m["role"] == "user" and m["content"].startswith("Tool result"))
    if any("Question: what is the maintenance" in m["content"] for m in messages if m["role"] == "user"):
        return turn("nope", tokens_in=1600)
    if done >= 20:
        return turn("SUM=0")
    return turn("```json\n" + json.dumps({"tool": "read_file", "arguments": {"path": f"n{done + 1:02d}.txt"}}) + "\n```")


def test_native_pass_chooses_native_and_skips_text(tmp_path, monkeypatch):
    monkeypatch.setenv("ARAIL_DEV_DATA_DIR", str(tmp_path))
    fp = FakeProvider([_native_model()])
    rec = probe.run_probe(fp, SLOT)
    assert rec["native"]["survived"] and rec["native"]["valid_calls"] == 20
    assert rec["tool_mode"] == "native" and rec["text"] is None and rec["usable"]
    assert rec["long_context"]["found"] and rec["usable_context"] == 1600
    assert probe.latest_probe(SLOT, "fake-digest")["probe_digest"] == rec["probe_digest"]


def test_native_failure_falls_back_to_text(tmp_path, monkeypatch):
    monkeypatch.setenv("ARAIL_DEV_DATA_DIR", str(tmp_path))
    # Native is broken (every call names an unknown tool) but the model can follow the text protocol.
    def mixed(messages, tools):
        sys_text = messages[0]["content"]
        if "To call one, reply with a fenced JSON block" in sys_text:
            return _text_model(messages, tools)
        return turn(calls=[("read_File", {"path": "n01.txt"})])
    rec = probe.run_probe(FakeProvider([mixed]), SLOT)
    assert not rec["native"]["survived"] and "unknown tool" in rec["native"]["fail"]
    assert rec["text"]["survived"] and rec["tool_mode"] == "text"
    assert rec["long_context"]["found"] is False and rec["usable_context"] is None


def test_both_modes_failing_marks_slot_unusable(tmp_path, monkeypatch):
    monkeypatch.setenv("ARAIL_DEV_DATA_DIR", str(tmp_path))
    rec = probe.run_probe(FakeProvider([turn("I will just answer SUM=1")]), SLOT)
    assert rec["tool_mode"] == "none" and not rec["usable"] and rec["long_context"] is None
    assert rec["native"]["valid_calls"] == 0


def test_nineteen_of_twenty_fails_the_bar(tmp_path, monkeypatch):
    monkeypatch.setenv("ARAIL_DEV_DATA_DIR", str(tmp_path))
    rec = probe.run_probe(FakeProvider([_native_model(break_at=19)]), SLOT, long_context=False)
    assert rec["native"]["valid_calls"] == 19 and not rec["native"]["survived"]


def test_new_model_digest_means_unprobed(tmp_path, monkeypatch):
    monkeypatch.setenv("ARAIL_DEV_DATA_DIR", str(tmp_path))
    probe.run_probe(FakeProvider([_native_model()], digest="d1"), SLOT, long_context=False)
    assert probe.latest_probe(SLOT, "d1") is not None
    assert probe.latest_probe(SLOT, "d2") is None                                   # U-probe-2
    other = Slot(tier="local-small", backend="ollama_native", endpoint=SLOT.endpoint, model="other")
    assert probe.latest_probe(other, "d1") is None


def test_every_printed_number_has_a_legend_entry(tmp_path, monkeypatch):
    monkeypatch.setenv("ARAIL_DEV_DATA_DIR", str(tmp_path))
    rec = probe.run_probe(FakeProvider([_native_model()]), SLOT)
    text = "\n".join(probe.format_probe(rec))
    assert "What the numbers mean" in text and "bar and why" in text and "the fault lives in" in text
    for key in ("probe.native.valid_calls", "probe.long_context.target_tokens"):
        assert TEACHING[key]["label"] in text


def test_a_server_that_truncates_the_long_prompt_is_named(tmp_path, monkeypatch):
    monkeypatch.setenv("ARAIL_DEV_DATA_DIR", str(tmp_path))
    inner = _native_model()

    def f(messages, tools):
        t = inner(messages, tools)
        if any(m["role"] == "user" and "Question: what is the maintenance" in m["content"] for m in messages):
            return turn(t.text, tokens_in=700)                   # the server cuts every long prompt at 700 tokens
        return t
    rec = probe.run_probe(FakeProvider([f]), SLOT)
    assert rec["long_context"]["attempts"] == 2 and rec["long_context"]["truncated"] is True
    assert rec["usable_context"] is None                              # a cut prompt measures nothing
    assert any("did not grow with the prompt" in ln for ln in probe.format_probe(rec))
