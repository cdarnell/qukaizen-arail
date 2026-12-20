"""Tool-call codec: validating native calls and parsing text-mode calls.

Native mode: the server returns ``tool_calls``; the codec checks each against the tool
list. Text mode: the tools are described in the system prompt and the model replies with
one fenced JSON block per call, ``{"tool": "<name>", "arguments": {...}}``; the parse is
strict. The only repair is a unique case-insensitive match of the tool name (one local model
called ``read_File``), and it is counted. The repair is text-mode only: in native mode a
wrong name is an error the model is told about, so the probe measures the model, not the codec.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Optional

_FENCE = re.compile(r"```(?:json|JSON)?[ \t]*\n(.*?)\n?```", re.S)


@dataclass
class Decoded:
    """What the loop acts on: valid calls, errors to tell the model, repairs counted."""
    calls: list = field(default_factory=list)       # [{id, name, arguments}]
    errors: list = field(default_factory=list)      # [str]
    repairs: int = 0


def tool_names(tools: list) -> list[str]:
    return [t["function"]["name"] for t in tools]


def _check_args(tools: list, name: str, args: object) -> Optional[str]:
    if not isinstance(args, dict):
        return f"arguments for {name} must be a JSON object"
    if "__malformed__" in args:
        return f"arguments for {name} were not valid JSON"
    spec = next(t["function"] for t in tools if t["function"]["name"] == name)
    schema = spec.get("parameters") or {}
    props = schema.get("properties") or {}
    missing = [r for r in schema.get("required") or [] if r not in args]
    if missing:
        return f"{name} is missing required argument(s): {', '.join(missing)}"
    unknown = [k for k in args if k not in props]
    if unknown:
        return f"{name} has unknown argument(s): {', '.join(unknown)}"
    return None


def decode_native(raw_calls: list, tools: list) -> Decoded:
    out = Decoded()
    names = set(tool_names(tools))
    for c in raw_calls:
        name = c.get("name") or ""
        if name not in names:
            out.errors.append(f"unknown tool {name!r}; the tools are: {', '.join(sorted(names))}")
            continue
        err = _check_args(tools, name, c.get("arguments"))
        if err:
            out.errors.append(err)
            continue
        out.calls.append({"id": c.get("id") or f"call_{len(out.calls)}", "name": name, "arguments": c["arguments"]})
    return out


def _resolve_name(name: str, names: list[str]) -> tuple[Optional[str], bool]:
    """Exact match, else a unique case-insensitive match (repaired=True), else None."""
    if name in names:
        return name, False
    hits = [n for n in names if n.lower() == name.lower()]
    if len(hits) == 1:
        return hits[0], True
    return None, False


def decode_text(text: str, tools: list) -> Decoded:
    """Strict text-mode parse. No fenced block means no call (the loop treats that as an empty reply)."""
    out = Decoded()
    names = tool_names(tools)
    for block in _FENCE.findall(text or ""):
        try:
            obj = json.loads(block)
        except Exception:  # noqa: BLE001
            out.errors.append("a fenced block was not valid JSON")
            continue
        if not isinstance(obj, dict) or not isinstance(obj.get("tool"), str) or "arguments" not in obj:
            out.errors.append('each block must be {"tool": "<name>", "arguments": {...}}')
            continue
        name, repaired = _resolve_name(obj["tool"], names)
        if name is None:
            out.errors.append(f"unknown tool {obj['tool']!r}; the tools are: {', '.join(sorted(names))}")
            continue
        err = _check_args(tools, name, obj["arguments"])
        if err:
            out.errors.append(err)
            continue
        out.repairs += int(repaired)
        out.calls.append({"id": f"call_{len(out.calls)}", "name": name, "arguments": obj["arguments"]})
    return out


def text_mode_system_prompt(tools: list) -> str:
    lines = ["You can use these tools. To call one, reply with a fenced JSON block and nothing else needs to follow it:",
             "```json", '{"tool": "<name>", "arguments": {...}}', "```",
             "Use one block per call. Tools:"]
    for t in tools:
        f = t["function"]
        props = (f.get("parameters") or {}).get("properties") or {}
        req = set((f.get("parameters") or {}).get("required") or [])
        args = ", ".join(f"{k}{'' if k in req else '?'}: {v.get('type', 'any')}" for k, v in props.items())
        lines.append(f"- {f['name']}({args}): {f.get('description', '')}")
    return "\n".join(lines)


def to_text_messages(messages: list, tools: list) -> list:
    """Neutral loop messages -> messages for a text-mode server: tool schemas appended to the
    system prompt, tool calls rendered as fenced blocks, tool results as user messages."""
    out: list = []
    for m in messages:
        role = m.get("role")
        if role == "system":
            out.append({"role": "system", "content": f"{m.get('content', '')}\n\n{text_mode_system_prompt(tools)}"})
        elif role == "assistant" and m.get("tool_calls"):
            blocks = "\n".join("```json\n" + json.dumps({"tool": c["name"], "arguments": c.get("arguments") or {}}) + "\n```"
                               for c in m["tool_calls"])
            body = m.get("content") or ""
            out.append({"role": "assistant", "content": body if "```" in body else (body + "\n" + blocks).strip()})
        elif role == "tool":
            out.append({"role": "user", "content": f"Tool result ({m.get('name', '')}):\n{m.get('content', '')}"})
        else:
            out.append({"role": role, "content": m.get("content") or ""})
    return out
