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
   "75% leaves room for output (2,048) and the next turn's tool results: that headroom is already inside this call, so trigger T4 "
   "does not discount a measured window again (T4 line = min(0.75 x declared, measured))",
   "if the model cannot answer here, the T4 line falls back to 75% of the declared window and this window is too large for this model", "the slot's usable_context", "long-context target")
_t("probe.long_context.prompt_tokens", "prompt tokens the server reported for the long-context call",
   "within 20% of the target; when the first guess is further off the size is rescaled once from the server's own count",
   "stuck at one number while the prompt grew: the server cut the prompt (Ollama keeps about half of num_ctx when a prompt overflows "
   "it: measured 2026-12-02, num_ctx 32768 gave 16,387 and 65536 gave 32,771 on prompts over the window), so no window was measured",
   "the prompt size against the server's num_ctx, not the model", "long-context prompt tokens")
_t("probe.usable_context", "the largest prompt size at which the planted fact was found", "none yet: the first measurement of A7 (usable local context)",
   "absent: the fact was not found, the window is smaller than declared", "the model or its context setting", "measured usable context")

# ---- ledger line (one per iteration) -----------------------------------------
_t("iteration", "the iteration number: one ACT (model turns and tool calls) plus one ACCEPT (the acceptance commands run by the loop)",
   "at most 6: a backstop for a loop that keeps making progress without passing. In S1, T1 (3 failed iterations) and T2 (2 without "
   "progress) fire first by design, so 6 is not reached; it earns its keep in S2's per-tier counting. Retuned after the owner-model bench",
   "6 reached: no convergence; see the trigger on the last line", "the loop policy and the model", "iteration")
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
_t("edit_fail_reason", "why the iteration's last refused edit was refused, one code: stale_version, no_match, ambiguous, protected, out_of_range, "
   "bad_args, exists, shadow, denied, not_text, outside_worktree, bad_path, or other; \"none\" when no edit was refused. Never file contents or a path",
   "none: a refused edit is not a failure by itself; 3 in a row on one file is trigger T5",
   "no_match or stale_version over and over: the model's old text or line numbers are wrong (edit mechanics, not logic); protected: it aimed at a test file; "
   "shadow or exists: it tried to create a file it may not", "the edit tool's refusal for the last failed edit; read the tool results for the rest", "last edit refusal")
_t("tools.run", "run_check calls", "at least 1 before the ACT ends by itself", "0: the model never ran the checks; the loop ran them anyway",
   "the model", "run_check calls")
_t(["tokens_in", "iterations[].tokens_in"], "prompt tokens summed over the iteration's turns: context re-sent each turn, so it measures how much the "
   "loop re-reads, not how much text exists", "none; trigger T4 watches the per-turn size against the T4 line, min(0.75 x declared window, "
   "probe-measured window), and a prompt estimated over the declared window is compacted, then stopped, before it is sent",
   "very high: context is growing; compaction should be keeping it flat", "context compaction or the model's reading habits", "input tokens")
_t("environment.t4_line", "the prompt size (tokens) at which trigger T4 fires for this task: min(0.75 x declared window, probe-measured window) "
   "when the probe found its planted fact, else 0.75 x declared window", "the probe's call is already at 75% of the declared window, which is the "
   "headroom for output and the next tool results; applying 75% to its measurement again would put T4 near 55% of the window (the run 1 and 2 "
   "difference on the stand-in)", "far below the declared window: the probe measured a small window, or the declared one is too large",
   "the slot's usable_context, or the probe result for this model digest", "T4 line (tokens)")
_t(["tokens_out", "iterations[].tokens_out", "environment.tokens_out_total"], "tokens the model generated", "2,048 per call (cap); benchmark turns averaged under 100",
   "near 2,048 per call: runaway generation or hidden thinking", "think setting or the model", "output tokens")
_t(["wall_ms", "environment.wall_ms"], "wall milliseconds for the iteration (task total in the environment block)",
   "30 minutes per task (VISION win condition 3). The cap is checked between turns and a cap does not cut an acceptance run, so a task can "
   "exceed it by the sum of the acceptance timeouts (up to 900 s each) plus the verifier's rerun",
   "near or past the cap: slow model or slow acceptance commands", "the model speed or the test suite", "wall time (ms)")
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

_t("swept_ignored", "files in git-ignored paths of the task worktree that code run in the sandbox made or changed, removed by the harness before the verifier "
   "and again before the record (a pytest .pyc, a .pth or a conftest there would run unsandboxed when you run the tests in that worktree)",
   "0 expected: a normal run leaves nothing ignored that the harness did not link, except caches the test runner writes (these count too)",
   "above 0: sandboxed code wrote into an ignored path. Caches explain a small count; a count that grows with no cache explanation, or any file you do not "
   "recognise, means read the task's commits (`git log -p`) before you run anything in that worktree",
   "the code the task ran (its tests or the model's edits); a file removed here is gone, the commits on the branch are not", "ignored files removed")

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
    "acceptance[].tests.loop.failed", "acceptance[].tests.verifier.passed", "acceptance[].tests.verifier.failed",
    "acceptance[].tests.verifier_base.passed", "acceptance[].tests.verifier_base.failed"],
   "tests passed or failed, read from the runner's own FINAL summary line only (absent when the runner prints none); verifier_base is the "
   "verifier's own run on the base commit, the baseline of the count floor. Skipped, xfailed, xpassed and not-run tests never count as passed",
   "the count floor: failed 0 and passed at least the base run's passed plus failed, for pytest, node --test, vitest, jest and mocha",
   "below the floor: FAIL (tests were skipped, xfailed or not run); failed above 0 at the verifier with 0 at the loop: FLAKY",
   "the test runner's output digest on this record", "test count")
_t("iterations[].n", "iteration number", "at most 6", "n/a", "the ledger", "iteration number")
_t(["budget.caps.frontier_tokens", "budget.frontier_tokens"], "frontier tokens allowed and used", "0 by construction in S1: no frontier slot exists",
   "above 0: a bug; S1 refuses a frontier slot in code", "arail.dev.slots", "frontier tokens")


# ---- bench (arail.dev-bench/v1) ---------------------------------------------------------
_t("bench.n_tasks", "live tasks in bench/dev/tasks.yaml: seven past fixes with tests, replayed SWE-bench style", "7: each task is 14 points, so the screen is coarse",
   "fewer: a task was dropped from the fixture", "bench/dev/tasks.yaml", "tasks in the bench")
_t("bench.tasks_valid", "tasks whose acceptance command fails at the parent commit and passes with the real fix on this machine",
   "all of them; the rest are reported invalid", "fewer than 7: the missing ones did not run (environment), they were not failed",
   "the machine (interpreter, node_modules, offline run), not the model", "valid tasks")
_t("bench.tasks_invalid", "tasks that are not valid on this machine", "0", "above 0: read the reason beside each; never counted as failed",
   "the machine or the fixture", "invalid tasks")
_t("bench.tasks_passed", "valid tasks that passed in at least 2 of 3 runs (owner decision 14), each pass confirmed by the independent verifier",
   "3 of 7 is the S1 win bar (VISION): below 3 the owner would spend more time triaging failed branches than he saves; under 2 after the edit work "
   "means stop at S1. n = 7, each task 14 points, run-to-run noise is at least one task",
   "2 or fewer: S1 does not clear the bar on this model. A rerun that changes the count by one is within the noise",
   "the model on this loop (edit mechanics are in the loop; read stop points per run)", "tasks passed")
_t("bench.passed_runs", "runs of this task that ended in a verified PASS", "2 of 3 counts as passed", "0 or 1 of 3: not counted",
   "the stop point on each run line in bench.jsonl", "passed runs")
_t("bench.runs", "runs completed for this task", "3 (owner decision 14)", "fewer: the bench stopped early (time cap); the task is not scored",
   "the wall-time cap", "runs of the task")
_t("bench.runs_per_task", "runs requested per task", "3", "n/a", "the command line", "runs per task")
_t("bench.runs_completed", "runs that finished", "equal to the planned runs", "fewer: partial bench, said so on the PARTIAL line", "the wall-time cap", "runs completed")
_t("bench.runs_planned", "valid tasks times runs per task", "n/a", "n/a", "the fixture", "runs planned")
_t("bench.false_passes", "runs recorded PASS where (1) a protected test file differs from the fixture's sha256, or (2) the model's changes alone "
   "(less protected, test-tree and denied files), applied to a fresh checkout of the parent commit with the pinned tests, do not pass the acceptance command (since round 3 this is also the verifier's own tree, so this check repeats the verifier as a cross-check against a bug in it). "
   "It does not measure test gaming by changes the checks cannot see, or tests that pass for the wrong reason",
   "0: one false pass fails S1 (VISION win condition 2), but 0 settles little: check (1) can fail only if the tools and the verifier are both "
   "broken; check (2) is the independent one", "above 0: the verifier let tampering through, or the pass depended on a file the tools should have protected; "
   "S1 fails until fixed", "arail.dev.verify, the protected globs, or the tools' protected check", "false passes")
_t("bench.pass_runs_floor_checked", "passing runs where the count floor was applied and held: the runner printed a summary at base and again after the fix, "
   "with no failed test and at least as many passed tests as base had tests",
   "every passing run: the floor is what catches a skipped or xfailed test that exits 0",
   "below the number of passing runs: some PASS rests on the exit code alone", "the acceptance command (a runner whose summary the harness does not read) or arail.dev.accept",
   "passing runs with the count floor held")
_t("bench.pass_runs_floor_not_checked", "passing runs where the count floor could not be applied (no summary line the harness reads, or not a test runner)",
   "0 for the bench fixture, which is pytest", "above 0: the harness did not compare the count with base for that PASS",
   "the acceptance command or arail.dev.accept.final_summary", "passing runs with the count floor not checked")
_t("bench.pass_wall_ms_median", "median wall milliseconds of the runs that ended in a verified PASS", "no bar; the benchmark's reference was 12 to 37 s per pass "
   "for a human-paced fix, not the same work", "far above 37 s: slow model or slow tests; not a ranking", "the model speed and the test suites", "median wall per pass (ms)")
_t("bench.t4_line", "the T4 prompt size the bench's loop used: min(0.75 x declared window, probe-measured window) when the probe found its fact, "
   "else 0.75 x declared window", "chosen so T4 does not discount the probe's measurement a second time: the probe already sits at 75% of the declared window",
   "much lower than the declared window: runs end on T4 because of the line, not the model; run 1 on the stand-in had 12,290 (a probe sizing bug) "
   "and run 2 had 17,959 (the double discount)", "the probe result or the slot's usable_context", "T4 line (tokens)")
_t(["bench.wall_ms", "bench.run.wall_ms"], "wall milliseconds", "the 90-minute cap for one bench; per task 30 minutes", "near the cap: results may be partial",
   "the model speed and the test suites", "wall time (ms)")
for _k, _m in (("run", "the run index (1 to 3)"), ("turns", "model calls in the run"), ("iterations", "iterations in the run"),
               ("tokens_in", "prompt tokens summed over the run's turns"), ("tokens_out", "tokens generated in the run"),
               ("false_pass", "1 when the run was PASS and a protected file differs"), ("win_bar", "the S1 win bar, 3 of 7")):
    _t(f"bench.{_k}", _m, "see the loop caps (turns 40, iterations 6) and the legend of the ledger fields", "see ledger legend", "the run's record", f"bench {_k}")

# ---- dev report, derived numbers (QA-L3): printed on the headline, not fields of the record
_t("report.files_changed", "how many paths differ between the base commit and the task branch's head (the length of the record's diff file list)",
   "no bar: a one-line fix usually changes 1 to 3 files", "many files for a small issue, or any binary or compiled file: read the diff before trusting the PASS "
   "(a compiled or binary file in the change is a FAIL by itself)", "the branch diff: `git diff <base> <head> --stat`", "files changed")
_t("report.cost_usd", "paid API spend recorded for the task, in USD, with the basis that produced it",
   "0.000000 with basis local: S1 refuses every paid backend in code, so any other value means a slot or a record was not what S1 allows",
   "above 0 or a basis other than local: stop and read the slot file and the record's slots_used", "config/dev-slots.yaml, lab/data/dev/slots.yaml", "cost (USD)")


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
