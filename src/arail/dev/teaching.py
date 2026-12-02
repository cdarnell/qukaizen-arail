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


def _t(keys, meaning: str, threshold: str, out_of_range: str, lives: str, label: str = "") -> None:
    for key in ([keys] if isinstance(keys, str) else keys):
        TEACHING[key] = {"label": label or key, "meaning": meaning, "threshold": threshold,
                         "out_of_range": out_of_range, "failure_lives_in": lives}


# ---- dev probe -------------------------------------------------------------
_t(["probe.native.valid_calls", "probe.text.valid_calls"],
   "tool calls that named a real file, with valid arguments, one per turn, out of 20 in one session",
   "20 of 20: at 95% per call a 30-call task completes 21% of the time, so one miss in twenty loses most tasks",
   "19 or fewer: the mode fails this model. Native failing and text passing means the server's tool parsing, not the model",
   "the mode named on the line; read the failure reason beside it", "valid tool calls")
_t(["probe.native.distinct_files", "probe.text.distinct_files"], "different files read", "20, one per file",
   "fewer than the valid calls: the model re-read a file", "the model", "distinct files read")
_t(["probe.native.turns", "probe.text.turns"], "model turns the session took", "20 calls plus one answer turn; a hard stop at 26",
   "more than 21: the model re-read files or wandered", "the model", "turns")
_t(["probe.native.repairs", "probe.text.repairs"], "text-mode calls whose tool name was fixed by a unique case-insensitive match",
   "0 is clean; any count is reported, never hidden; native mode never repairs",
   "above 0: the model mis-cases tool names; the repair is the only one allowed", "the model's tool-name habits", "name repairs")
_t(["probe.native.wall_s", "probe.text.wall_s"], "wall seconds for the whole session, including model load", "none; a screen, not a ranking",
   "very long: the model was loading or swapping", "the runtime", "session seconds")
_t("probe.bar", "the pass mark for valid calls", "20: see valid tool calls", "n/a: a constant", "the probe", "bar")
_t("probe.usable_context_declared", "the window the slot file declares", "none: declared windows are not evidence (A7)",
   "far above the measured window: the declaration is wrong", "config/dev-slots.yaml or lab/data/dev/slots.yaml", "declared window")
_t("probe.long_context.target_tokens", "prompt tokens the long-context call aimed for (75% of the slot's usable_context)",
   "75% leaves room for output and the next tool result (an estimate, trigger T4)",
   "if the model cannot answer here, T4's 75% line is too high for this model", "the slot's usable_context", "long-context target")
_t("probe.long_context.prompt_tokens", "prompt tokens the server reported for the long-context call",
   "within 20% of the target means the size was real", "far below the target: the server truncated the prompt (num_ctx smaller than asked)",
   "the server's context setting", "long-context prompt tokens")
_t("probe.usable_context", "the largest prompt size at which the planted fact was found", "none yet: the first measurement of A7 (usable local context)",
   "absent: the fact was not found, the window is smaller than declared", "the model or its context setting", "measured usable context")

# ---- ledger line (one per iteration) -----------------------------------------
_t("iteration", "the iteration number: one ACT (model turns and tool calls) plus one ACCEPT (the acceptance commands run by the loop)",
   "at most 6 (estimate: lets each trigger fire twice)", "6 reached: no convergence; see the trigger on the last line",
   "the loop policy and the model", "iteration")
_t(["turns", "iterations[].turns", "environment.turns_total"], "model calls in the iteration (task total in the environment block), failed calls included",
   "40 per task: passing benchmark tasks took 11 to 23 turns", "near 40: the model is not converging; look for T2 or T5 on the ledger line",
   "the model, or edit mechanics when edit_failed is high", "turns")
_t("tools.read", "read_file and list_dir calls in the iteration", "none; 10 calls with no edit end the ACT (aimless reading)",
   "high with no edits: the model cannot find the code", "the model, or a goal that names no file", "reads")
_t("tools.search", "search calls in the iteration", "none", "high: the model is hunting for the code", "the goal text or the model", "searches")
_t("tools.edit_ok", "edits that applied", "at least 1 in an iteration that is meant to fix something",
   "0 in an iteration: nothing changed, the diff did not move (trigger T2)", "the model", "edits applied")
_t("tools.edit_failed", "edits refused (stale_version, no_match, ambiguous, protected, out_of_range); the file was untouched",
   "3 in a row on one file is trigger T5 (estimate; variant A had 20 failed exact-match edits in one run)",
   "high: edit mechanics, not logic; read the reasons in the tool results", "edit format or the model's line numbers", "edits refused")
_t("tools.run", "run_check calls", "at least 1 before the ACT ends by itself", "0: the model never ran the checks; the loop ran them anyway",
   "the model", "run_check calls")
_t(["tokens_in", "iterations[].tokens_in"], "prompt tokens summed over the iteration's turns: context re-sent each turn, so it measures how much the "
   "loop re-reads, not how much text exists", "none; trigger T4 watches the per-turn size against 75% of the usable context",
   "very high: context is growing; compaction should be keeping it flat", "context compaction or the model's reading habits", "input tokens")
_t(["tokens_out", "iterations[].tokens_out", "environment.tokens_out_total"], "tokens the model generated", "2,048 per call (cap); benchmark turns averaged under 100",
   "near 2,048 per call: runaway generation or hidden thinking", "think setting or the model", "output tokens")
_t(["wall_ms", "environment.wall_ms"], "wall milliseconds for the iteration (task total in the environment block)",
   "30 minutes per task (VISION win condition 3)", "near the cap: slow model or slow acceptance commands", "the model speed or the test suite", "wall time (ms)")
_t("acceptance[].exit_code", "exit code of one acceptance command run by the loop", "0 is a pass: the gold is exit 0",
   "non-zero: failing; 124 is a timeout", "the code under test, or the command itself", "acceptance exit code")
_t(["progress.before", "progress.after"], "failing tests (or failing commands when the runner reports no count) before and after the iteration",
   "after must be lower than before: T2 fires after two iterations without a fall", "after not lower: the change did not help",
   "the model's diagnosis; the 'metric' field says what is counted", "failing count")
_t(["escalation.threshold", "iterations[].escalation.threshold"], "the trigger's threshold (an estimate until retuned on the owner's model)",
   "see the trigger rule beside it", "n/a", "ARCHITECTURE section 6", "trigger threshold")
_t(["escalation.observed", "iterations[].escalation.observed"], "the value the trigger saw", "compare with the threshold",
   "at or above the threshold: the trigger fired and ended the task", "the trigger rule beside it", "trigger observed")
_t(["redactions", "environment.redactions"], "secret-shaped strings masked in tool output, acceptance output and the goal",
   "0 expected", "above 0: a secret-shaped string reached a tool result; it was masked before the model saw it",
   "the file or command output named in the ledger", "redactions")

_t("environment.name_repairs", "text-mode tool names repaired by a unique case-insensitive match during the task", "0 is clean",
   "above 0: the model mis-cases tool names", "the model", "name repairs")
_t("environment.rejected_tool_calls", "tool calls the codec rejected (unknown tool, missing or unknown argument, bad JSON)", "0 is clean",
   "high: the model cannot follow the tool schema; the probe should have caught it", "the model or the tool mode", "rejected tool calls")

# ---- task record (pinned) -------------------------------------------------------
_t(["limits.iterations", "limits.turns", "limits.wall_s", "limits.max_output_tokens", "limits.deadline_s",
    "limits.acceptance_timeout_s", "limits.act_turns", "limits.aimless_calls"],
   "a cap in force for this task (a spec may only lower the global caps)", "iterations 6, turns 40, wall 1800 s, output 2048 tokens, "
   "call deadline 120 s, acceptance 300 s, ACT 15 turns, 10 reads without an edit; initial estimates (owner decision 13)",
   "a task that stops at a cap did not converge inside it", "the loop policy; retune after the first bench on the owner's model", "cap")
_t(["acceptance[].baseline_exit", "acceptance[].loop_exit", "acceptance[].verifier_exit"],
   "exit code of the acceptance command at the base commit, in the loop's final run, and in the verifier's rerun on a fresh worktree",
   "baseline must be non-zero; loop and verifier must both be 0 for PASS", "loop 0 and verifier not 0: FLAKY, never PASS",
   "the environment of the fresh worktree (ignored files, network, time), not the model", "acceptance exit code")
_t(["acceptance[].tests.baseline.passed", "acceptance[].tests.baseline.failed", "acceptance[].tests.loop.passed",
    "acceptance[].tests.loop.failed", "acceptance[].tests.verifier.passed", "acceptance[].tests.verifier.failed"],
   "tests passed or failed, read from the runner's own summary line (absent when the runner prints none)",
   "failed 0 at loop and verifier", "failed above 0 at the verifier with 0 at the loop: FLAKY",
   "the test runner's output digest on this record", "test count")
_t("iterations[].n", "iteration number", "at most 6", "n/a", "the ledger", "iteration number")
_t(["budget.caps.frontier_tokens", "budget.frontier_tokens"], "frontier tokens allowed and used", "0 by construction in S1: no frontier slot exists",
   "above 0: a bug; S1 refuses a frontier slot in code", "arail.dev.slots", "frontier tokens")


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
