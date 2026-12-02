"""Runs must teach: the legend for every number ``arailctl dev`` prints or records.

``arail.dev-teaching/v1``. Keys are normalised JSON paths (list indices become ``[]``) of
the numeric fields in the ledger line, the task record, the probe record and the bench
record. Each entry has four non-empty parts: what the number means, the bar and why that
bar, what out of range means, and where the failure lives. The legend's digest is pinned
in every task record. A test fails if any numeric field of those records has no entry
here, and the printers reach numbers only through :class:`Nums`, which refuses a key with
no entry (the pattern of ``arail.deep_probe``).

Bars marked "estimate" are initial values the owner accepted (ARCHITECTURE decision 13);
they are retuned after the first bench on the owner's own model.
"""
from __future__ import annotations

import hashlib
from typing import Any

from arail.nucleus.evals.hash import canonical_json

SCHEMA = "arail.dev-teaching/v1"
TEACHING: dict[str, dict[str, str]] = {}


def _t(key: str, meaning: str, threshold: str, out_of_range: str, lives: str, label: str = "") -> None:
    TEACHING[key] = {"label": label or key, "meaning": meaning, "threshold": threshold,
                     "out_of_range": out_of_range, "failure_lives_in": lives}


# ---- dev probe -------------------------------------------------------------
_t("probe.valid_calls",
   "tool calls that named a real file, with valid arguments, one per turn, out of 20 in one session",
   "20 of 20: at 95% per call a 30-call task completes 21% of the time, so one miss in twenty loses most tasks",
   "19 or fewer: the mode fails this model. Native failing and text passing means the server's tool parsing, not the model",
   "the mode named on the line; read the failure reason beside it", "valid tool calls")
_t("probe.turns", "model turns the session took", "20 calls plus one answer turn; a hard stop at 26",
   "more than 21: the model re-read files or wandered", "the model", "turns")
_t("probe.repairs", "text-mode calls whose tool name was fixed by a unique case-insensitive match",
   "0 is clean; any count is reported, never hidden", "above 0: the model mis-cases tool names; the repair is the only one allowed",
   "the model's tool-name habits", "name repairs")
_t("probe.wall_s", "wall seconds for the whole session, including model load", "none; a screen, not a ranking",
   "very long: the model was loading or swapping", "the runtime", "session seconds")
_t("probe.long_context.target_tokens", "prompt tokens the long-context call aimed for (75% of the slot's usable_context)",
   "75% leaves room for output and the next tool result (an estimate, trigger T4)",
   "if the model cannot answer here, T4's 75% line is too high for this model", "the slot's usable_context", "long-context target")
_t("probe.long_context.prompt_tokens", "prompt tokens the server reported for the long-context call",
   "within 20% of the target means the size was real", "far below the target: the server truncated the prompt (num_ctx smaller than asked)",
   "the server's context setting", "long-context prompt tokens")
_t("probe.usable_context", "the largest prompt size at which the planted fact was found", "none yet: the first measurement of A7 (usable local context)",
   "absent: the fact was not found, the window is smaller than declared", "the model or its context setting", "measured usable context")


class Nums:
    """Every number a surface prints goes through here, so its key is recorded."""

    def __init__(self) -> None:
        self.used: list[str] = []

    def __call__(self, key: str, text: Any) -> str:
        if key not in TEACHING:
            raise KeyError(f"no teaching for {key!r}")
        if key not in self.used:
            self.used.append(key)
        return str(text)


def legend_lines(keys: list[str]) -> list[str]:
    out = ["", "What the numbers mean"]
    for key in keys:
        t = TEACHING[key]
        out += [f"  {t['label']}",
                f"      meaning: {t['meaning']}",
                f"      bar and why: {t['threshold']}",
                f"      out of range: {t['out_of_range']}",
                f"      the fault lives in: {t['failure_lives_in']}"]
    return out


def teaching_digest() -> str:
    return "sha256:" + hashlib.sha256(canonical_json({"schema": SCHEMA, "entries": TEACHING})).hexdigest()


def numeric_paths(obj: Any, prefix: str = "") -> set[str]:
    """Normalised paths of every int or float leaf (bools are flags, not numbers)."""
    out: set[str] = set()
    if isinstance(obj, bool):
        return out
    if isinstance(obj, (int, float)):
        return {prefix}
    if isinstance(obj, dict):
        for k, v in obj.items():
            out |= numeric_paths(v, f"{prefix}.{k}" if prefix else str(k))
    elif isinstance(obj, list):
        for v in obj:
            out |= numeric_paths(v, f"{prefix}[]")
    return out
