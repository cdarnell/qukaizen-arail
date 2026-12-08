"""``arailctl dev probe``: does this model, at this digest, survive an agent loop's tool calls?

Productises the discovery probe (DISCOVERY section 1): 20 files each hold one integer, the
model must call ``read_file`` once per file, in order, one call per turn. Run in native
mode first; if that does not reach **20 of 20**, in text mode (tools described in the
system prompt, one fenced JSON block per call). Native if it passes, else text, else the
slot is unusable. A declared ``tools`` flag is never consulted: six of nine Ollama models
declare it and fail. One long-context call (a planted fact at 75% of the slot's
``usable_context``) measures how much window is really usable (A7).

Records ``arail.dev-probe/v1`` are keyed by backend, endpoint, model and **model digest**; a
new digest means unprobed. A server that will not report a digest is keyed ``unknown`` and
staleness cannot be detected, which the output says.
"""
from __future__ import annotations

import hashlib
import json
import random
import time
from pathlib import Path
from typing import Any, Callable, Optional

from arail.dev import codec
from arail.dev.slots import Slot, dev_data_dir
from arail.dev.teaching import Nums, legend_lines
from arail.nucleus.evals.hash import canonical_json

SCHEMA = "arail.dev-probe/v1"
N_FILES = 20
BAR = N_FILES
TURN_CAP = N_FILES + 6
LONG_CONTEXT_FRACTION = 0.75
CHARS_PER_TOKEN = 2.5          # first guess for the log-line filler (measured about 2.7 on Ollama/gemma); the second call uses the measured density

PROBE_TOOLS = [{"type": "function", "function": {
    "name": "read_file", "description": "Read a text file from the workspace and return its contents.",
    "parameters": {"type": "object", "properties": {"path": {"type": "string", "description": "File name, e.g. n01.txt"}},
                   "required": ["path"]}}}]
SYSTEM = ("You are a coding agent working in a workspace. Use the read_file tool to inspect files. "
          "Call exactly one tool per turn. Do not guess file contents.")
USER = (f"The workspace has {N_FILES} files named n01.txt through n{N_FILES:02d}.txt. Each holds one integer "
        "plus a short comment. Read every file in order with read_file, one call per turn. "
        "After reading all of them, reply with one line: SUM=<total of the integers>.")
_FILLER = "# This file is part of the fixture set. The value above is the only number that counts.\n" * 6


def probes_path() -> Path:
    return dev_data_dir() / "probes.jsonl"


def probe_key(slot: Slot, digest: Optional[str]) -> dict:
    return {**slot.key(), "model_digest": digest or "unknown"}


def _session(provider: Any, mode: str) -> dict:
    rng = random.Random(7)
    files = {f"n{i:02d}.txt": rng.randint(10, 99) for i in range(1, N_FILES + 1)}
    msgs: list = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": USER}]
    res = {"mode": mode, "valid_calls": 0, "distinct_files": 0, "turns": 0, "repairs": 0, "fail": None,
           "sum_ok": False, "wall_s": 0.0}
    seen: list[str] = []
    t0 = time.time()
    try:
        for _ in range(TURN_CAP):
            res["turns"] += 1
            sent = codec.to_text_messages(msgs, PROBE_TOOLS) if mode == "text" else msgs
            turn = provider.chat(sent, PROBE_TOOLS, tool_mode=mode)
            dec = codec.decode_text(turn.text, PROBE_TOOLS) if mode == "text" else codec.decode_native(turn.tool_calls, PROBE_TOOLS)
            res["repairs"] += dec.repairs
            if not dec.calls and not dec.errors:
                final = (turn.text or "").replace(" ", "")
                res["sum_ok"] = f"SUM={sum(files.values())}" in final
                break
            if dec.errors:
                res["fail"] = res["fail"] or f"turn {res['turns']}: {dec.errors[0]}"
                break
            if len(dec.calls) > 1:
                res["fail"] = f"turn {res['turns']}: {len(dec.calls)} tool calls in one turn (asked for one)"
                break
            call = dec.calls[0]
            path = str(call["arguments"].get("path", "")).split("/")[-1]
            msgs.append({"role": "assistant", "content": turn.text if mode == "text" else "", "tool_calls": [call]})
            if path not in files:
                res["fail"] = f"turn {res['turns']}: bad call read_file({path})"
                break
            res["valid_calls"] += 1
            seen.append(path)
            msgs.append({"role": "tool", "tool_call_id": call["id"], "name": "read_file",
                         "content": f"{files[path]}\n{_FILLER}"})
        else:
            res["fail"] = res["fail"] or "did not finish within the turn cap"
    except Exception as exc:  # noqa: BLE001 - a provider failure is a probe failure, with its class named
        res["fail"] = f"turn {res['turns']}: {type(exc).__name__}: {str(exc)[:160]}"
    res["distinct_files"] = len(set(seen))
    if res["valid_calls"] == N_FILES and res["distinct_files"] != N_FILES:
        res["fail"] = res["fail"] or "re-read a file"
    if res["valid_calls"] == N_FILES and seen != sorted(files):
        res["fail"] = res["fail"] or "files read out of order"
    res["wall_s"] = round(time.time() - t0, 1)
    res["survived"] = res["valid_calls"] == BAR and res["distinct_files"] == BAR and res["fail"] is None
    return res


def _long_context_once(provider: Any, slot: Slot, mode: str, target: int, cpt: float) -> dict:
    """One call: a fact planted so that about ``target`` tokens (at ``cpt`` characters per token) precede it."""
    rng = random.Random(11)
    code = f"K-{rng.randint(1000, 9999)}"

    def line(i: int) -> str:
        return f"Log entry {i:05d}: routine check passed, no action needed (ref {rng.randint(0, 16**6):06x})."

    before, i = [], 0
    while sum(len(x) + 1 for x in before) < target * cpt:
        before.append(line(i)); i += 1
    after = [line(i + j) for j in range(40)]
    doc = "\n".join(before + [f"NOTE: the maintenance vault code is {code}."] + after)
    prompt = f"{doc}\n\nQuestion: what is the maintenance vault code? Reply with the code only."
    res = {"target_tokens": target, "prompt_tokens": None, "found": False, "fail": None, "chars": len(prompt), "attempts": 1,
           "truncated": False}
    try:
        t = provider.chat([{"role": "system", "content": "Answer from the document only."},
                           {"role": "user", "content": prompt}], None, tool_mode=mode, max_tokens=64)
        res["prompt_tokens"] = int(t.usage.get("input") or 0)
        res["found"] = code in (t.text or "")
        if not res["found"]:
            res["fail"] = f"answer did not contain the planted code: {(t.text or '')[-80:]!r}"
    except Exception as exc:  # noqa: BLE001
        res["fail"] = f"{type(exc).__name__}: {str(exc)[:160]}"
    return res


def _long_context(provider: Any, slot: Slot, mode: str) -> dict:
    """The long-context call. Characters per token differ by tokenizer, so the first size is a guess; when the
    server's own count is more than 20% off the target, the size is rescaled once from that count and the call
    repeated, so the number reported is a measured size, not the guess."""
    target = int(slot.usable_context * LONG_CONTEXT_FRACTION)
    res = _long_context_once(provider, slot, mode, target, CHARS_PER_TOKEN)
    got = res["prompt_tokens"] or 0
    res["truncated"] = False
    if got and abs(got - target) / target > 0.2:
        first_chars = res["chars"]
        res = _long_context_once(provider, slot, mode, target, first_chars / got)
        res["attempts"] = 2
        # The prompt grew by more than 20% and the server's count did not: it cut the prompt at its own window.
        res["truncated"] = bool(res["chars"] > first_chars * 1.2 and (res["prompt_tokens"] or 0) <= got * 1.02)
    return res


def run_probe(provider: Any, slot: Slot, *, long_context: bool = True, store: bool = True,
              log: Callable[[str], None] = lambda s: None) -> dict:
    digest = provider.current_digest()
    rec: dict = {"schema": SCHEMA, "ts": time.time(), "key": probe_key(slot, digest), "tier": slot.tier,
                 "bar": BAR, "usable_context_declared": slot.usable_context, "native": None, "text": None,
                 "tool_mode": "none", "long_context": None, "usable_context": None}
    log("probing native tool calls (20 files, one call per turn) ...")
    rec["native"] = _session(provider, "native")
    if rec["native"]["survived"]:
        rec["tool_mode"] = "native"
    else:
        log("native did not reach 20 of 20; probing text mode ...")
        rec["text"] = _session(provider, "text")
        if rec["text"]["survived"]:
            rec["tool_mode"] = "text"
    if rec["tool_mode"] != "none" and long_context:
        log("long-context call (a fact at 75% of the declared window) ...")
        rec["long_context"] = _long_context(provider, slot, rec["tool_mode"])
        if rec["long_context"]["found"] and not rec["long_context"]["truncated"]:
            rec["usable_context"] = rec["long_context"]["prompt_tokens"]
    rec["usable"] = rec["tool_mode"] != "none"
    rec["probe_digest"] = "sha256:" + hashlib.sha256(canonical_json({k: v for k, v in rec.items() if k != "ts"})).hexdigest()
    if store:
        path = probes_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "a") as fh:
            fh.write(json.dumps(rec, sort_keys=True) + "\n")
    return rec


def latest_probe(slot: Slot, digest: Optional[str], path: Optional[Path] = None) -> Optional[dict]:
    """The newest stored probe whose key matches backend, endpoint, model and digest exactly."""
    path = path or probes_path()
    if not path.exists():
        return None
    want = probe_key(slot, digest)
    found = None
    for ln in path.read_text().splitlines():
        try:
            rec = json.loads(ln)
        except ValueError:
            continue
        if rec.get("key") == want:
            found = rec
    return found


def format_probe(rec: dict) -> list[str]:
    n = Nums()
    k = rec["key"]
    lines = [f"dev probe: {k['model']} ({k['backend']}, {k['endpoint']})",
             f"model digest: {k['model_digest']}" + ("  (the server does not report one: a changed model cannot be detected)"
                                                       if k["model_digest"] == "unknown" else "")]
    for mode in ("native", "text"):
        s = rec.get(mode)
        if not s:
            continue
        lines.append(f"{mode}: {'PASS' if s['survived'] else 'FAIL'}  valid calls {n(f'probe.{mode}.valid_calls', s['valid_calls'])} of "
                     f"{BAR}, turns {n(f'probe.{mode}.turns', s['turns'])}, name repairs {n(f'probe.{mode}.repairs', s['repairs'])}, "
                     f"{n(f'probe.{mode}.wall_s', s['wall_s'])} s" + (f"  failed: {s['fail']}" if s["fail"] else ""))
    lines.append(f"tool mode chosen: {rec['tool_mode']}" + ("" if rec["usable"] else "  (slot is UNUSABLE for dev)"))
    lc = rec.get("long_context")
    if lc:
        lines.append(f"long context: {'found' if lc['found'] else 'NOT found'} the planted fact; target "
                     f"{n('probe.long_context.target_tokens', lc['target_tokens'])} tokens, server reported "
                     f"{n('probe.long_context.prompt_tokens', lc['prompt_tokens'])}" + (f"  failed: {lc['fail']}" if lc["fail"] else ""))
        if lc.get("truncated"):
            lines.append(f"the server's token count did not grow with the prompt (stuck at {lc['prompt_tokens']}): it cut the prompt, so no window "
                         f"was measured and the declared {rec['usable_context_declared']} stays in force. Ollama keeps about half of num_ctx when a "
                         f"prompt overflows it; if the declared window is real, this is a sizing miss, if not, lower usable_context")
        if rec.get("usable_context"):
            lines.append(f"measured usable context: at least {n('probe.usable_context', rec['usable_context'])} tokens "
                         f"(declared {rec['usable_context_declared']})")
    lines.append(f"probe digest: {rec['probe_digest']}")
    return lines + legend_lines(n.used)
