"""The agent loop: PLAN -> ACT -> ACCEPT -> DIAGNOSE, ended only by an independent rerun.

    PREPARE: env.prepare, baseline acceptance (must fail at base, else ALREADY_PASSING)
    PLAN (one turn, no tools) -> ACT -> ACCEPT -all 0-> COMMIT -> VERIFY -ok-> PASS
                  ^                       |                          \\-disagree-> FLAKY
                  +------- DIAGNOSE <-----+     trigger -> ESCALATION_NEEDED; cap -> STOPPED_CAP

Nothing the model says ends a task. The acceptance commands run by this loop, then by a separate
verifier process on a fresh worktree, do. In S1 a trigger (T1..T8) ends the task as
ESCALATION_NEEDED with the branch kept; S2 will move it up a tier instead.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Optional

from arail import agent_context
from arail.dev import accept, codec, ledger, policy, worktree
from arail.dev.ledger import LedgerError
from arail.dev.provider import DEFAULT_CHARS_PER_TOKEN, estimate_tokens
from arail.dev.sandbox import TaskSandbox
from arail.dev.shadow import ShadowGuard
from arail.dev.spec import TaskSpec
from arail.dev.tools import TOOLS, ToolContext, ToolRunner, edit_fail_code
from arail.nucleus.evals.hash import canonical_json

PASS, FLAKY, FAIL = "PASS", "FLAKY", "FAIL"
ALREADY_PASSING, ESCALATION_NEEDED, STOPPED_CAP = "ALREADY_PASSING", "ESCALATION_NEEDED", "STOPPED_CAP"
REFUSED, NOT_RUN, INTERRUPTED, ERROR, REFUSED_HALTED = "REFUSED", "NOT_RUN", "INTERRUPTED", "ERROR", "REFUSED_HALTED"
EXIT = {PASS: 0, NOT_RUN: 5, INTERRUPTED: 130}

T1_CONSECUTIVE_FAILS = 3
T2_NO_PROGRESS_ITERATIONS = 2
T4_CONTEXT_FRACTION = 0.75
TRUNCATION_RATIO = 0.6          # a reported prompt count under this share of our estimate means the server cut the prompt
T5_EDIT_STREAK = 3
T7_PROVIDER_FAILS = 2
MAX_CALLS_PER_TURN = 6

TRIGGERS = {
    "T1": "3 consecutive failed iterations", "T2": "no progress for 2 iterations, or the diff did not change",
    "T3": "tag planning or architecture", "T4": "prompt over the T4 line (min of 75% of the declared window and the probe-measured window) after compaction",
    "T5": "3 failed edits in a row on one file", "T6": "2 empty replies after the re-prompt",
    "T7": "2 consecutive provider timeouts or errors", "T8": "the model asked for architect feedback",
}

SYSTEM_PROMPT = (
    "You are a software engineer fixing one issue in a git repository, working only through the tools. "
    "Plan first, then make the smallest change that fixes the issue. Read the failing test and the code it "
    "exercises before editing. Prefer replace_lines, using the version that read_file returned. Never edit test "
    "files or test configuration. After editing, call run_check with an acceptance id. Only the acceptance checks "
    "decide whether you are done; do not claim to be done. If the plan is wrong or the task cannot be done as "
    "specified, reply with 'Architect feedback required:' and the reason, and stop."
)
PLAN_PROMPT = ("Before touching any tool, write a short plan (at most 10 lines): which files you expect to read and change, "
               "and what the change is. Do not call a tool in this reply.")
DIAGNOSE_PROMPT = ("Iteration {n} ended and the acceptance checks still fail. Read the failure, work out why your change did not "
                   "fix it, and continue with a tool call.\n\n{tail}")
REPROMPT = ("You replied without a tool call, but the acceptance checks still fail. Continue with a tool call: read the code, "
            "edit it, then run_check.\n\n{tail}{errors}")


def t4_line(declared: int, measured: Optional[int]) -> tuple[int, str]:
    """The prompt size at which trigger T4 fires, and how it was derived (printed by the bench, review feedback item 1).

    The probe's long-context call already sits at 75% of the declared window, which is the headroom for output and the next
    tool result, so a measurement is not discounted a second time: ``min(0.75 x declared, measured)``. Without a measurement
    (the probe did not find its fact, or none was run) the line is 75% of the declared window."""
    cap = int(T4_CONTEXT_FRACTION * int(declared))
    if measured:
        line = min(cap, int(measured))
        return line, f"min(0.75 x declared window {int(declared)} = {cap}, probe-measured {int(measured)}) = {line}"
    return cap, f"0.75 x declared window {int(declared)} = {cap} (no probe measurement of the window)"


def chars_per_token(probe: Optional[dict]) -> float:
    """The density the probe measured on this server's tokenizer; the default guess when it measured none."""
    lc = (probe or {}).get("long_context") or {}
    if lc.get("found") and not lc.get("truncated") and lc.get("chars") and lc.get("prompt_tokens"):
        return min(6.0, max(1.5, lc["chars"] / lc["prompt_tokens"]))
    return DEFAULT_CHARS_PER_TOKEN


def prompts_digest() -> str:
    import hashlib
    blob = "\n".join([SYSTEM_PROMPT, PLAN_PROMPT, DIAGNOSE_PROMPT, REPROMPT])
    return "sha256:" + hashlib.sha256(blob.encode()).hexdigest()


@dataclass
class Job:
    spec: TaskSpec
    repo: policy.RepoEntry
    provider: Any
    tool_mode: str
    slot: Any
    probe: dict
    sandbox: TaskSandbox
    wt: worktree.Worktree
    state_dir: Path
    workspace: Path
    allowed_repos: list
    ledger_path: Optional[Path] = None
    clock: Callable[[], float] = time.monotonic
    verify_fn: Optional[Callable[[dict, Path], dict]] = None
    emit: Callable[[str], None] = lambda s: None


@dataclass
class Outcome:
    verdict: str = ERROR
    reason: str = ""
    escalation: Optional[dict] = None
    iterations: list = field(default_factory=list)       # ledger lines, each with "ledger_line_digest"
    baseline: list = field(default_factory=list)         # AcceptanceResult
    final: list = field(default_factory=list)            # AcceptanceResult of the last ACCEPT
    verifier: Optional[dict] = None
    head: Optional[str] = None
    protected: list = field(default_factory=list)
    protected_digest_base: Optional[str] = None
    protected_digest_head: Optional[str] = None
    plan: str = ""
    turns: int = 0
    wall_ms: int = 0
    redactions: int = 0
    failure_tail: str = ""
    tool_errors: int = 0
    repairs: int = 0
    t4_line: int = 0
    t4_basis: str = ""
    swept: int = 0                     # ignored files model-run code left in the task worktree, removed at hand-back (QA3-L2)


class _End(Exception):
    """Internal: the task ends with this verdict."""

    def __init__(self, verdict: str, reason: str, escalation: Optional[dict] = None) -> None:
        super().__init__(reason)
        self.verdict, self.reason, self.escalation = verdict, reason, escalation


def default_verify(req: dict, state_dir: Path) -> dict:
    """Run the verifier as its own process; any failure to get a verdict is FLAKY (doubt is never PASS)."""
    path = state_dir / "verify_request.json"
    path.write_text(json.dumps(req, sort_keys=True))
    src = str(Path(__file__).resolve().parents[2])
    env = {**os.environ, "PYTHONPATH": src + os.pathsep + os.environ.get("PYTHONPATH", "")}
    try:
        r = subprocess.run([sys.executable, "-m", "arail.dev.verify", str(path)], capture_output=True, text=True,
                           timeout=3600, env=env, cwd=str(req["repo_path"]))
        return json.loads(r.stdout.strip().splitlines()[-1])
    except Exception as exc:  # noqa: BLE001
        return {"verdict": FLAKY, "reason": f"verifier gave no verdict: {type(exc).__name__}", "exits": {}}


def _stub(msg: dict) -> dict:
    if msg.get("role") == "tool":
        return {**msg, "content": f"[{msg.get('name')} result elided, {len(msg.get('content') or '')} chars]"}
    return msg


class Loop:
    def __init__(self, job: Job) -> None:
        self.j = job
        self.spec = job.spec
        self.L = job.spec.limits
        self.acc = [a.as_dict() for a in job.spec.acceptance]
        self.acc_ids = {a["id"] for a in self.acc}
        self.out = Outcome()
        self.base_tests: dict = {}                       # acceptance id -> the baseline run's counts, for the count floor
        self.t0 = job.clock()
        self.turns = 0
        self.head_msgs: list = []
        self.segments: list[dict] = []
        self.aggressive = False
        self.provider_fails = 0
        self.tools: Optional[ToolRunner] = None
        self.tool_modes = job.tool_mode
        self.crossed = False                       # the last turn was over the T4 line (compaction is already on)
        self._diagnose_msg: dict = {}
        self.t4, self.t4_basis = t4_line(int(job.slot.usable_context), (job.probe or {}).get("usable_context"))
        self.out.t4_line, self.out.t4_basis = self.t4, self.t4_basis
        self.density = chars_per_token(job.probe)
        self.window = int(job.slot.usable_context)

    # ---- small helpers ------------------------------------------------------
    def _estimate(self, msgs: list) -> int:
        return estimate_tokens(self._wire(msgs), TOOLS if self.tool_modes == "native" else None, self.density)

    def elapsed_s(self) -> float:
        return self.j.clock() - self.t0

    def say(self, line: str) -> None:
        self.j.emit(line)

    def _set_state(self, status: str) -> None:
        (self.j.state_dir / "state.json").write_text(json.dumps({"task_id": self.spec.id, "status": status, "pid": os.getpid()}))

    def _run_acceptance(self) -> list:
        """Every acceptance command, with the count floor (review R4-B1) judged against the baseline's own counts."""
        results = accept.run_all(self.j.sandbox, self.acc, self.j.wt.path)
        accept.apply_floor(self.acc, self.base_tests, results)
        return results

    def _results_exit(self, results: list) -> dict:
        return {r.id: r.exit_code for r in results}

    # ---- messages -----------------------------------------------------------
    def _build_messages(self) -> list:
        msgs = list(self.head_msgs)
        cur = self.segments[-1]["n"] if self.segments else 0
        for seg in self.segments:
            age = cur - seg["n"]
            if age == 0:
                msgs += self._current(seg) if self.aggressive else seg["msgs"]
            elif age == 1 and not self.aggressive:
                msgs += seg["msgs"]
            elif self.aggressive:
                msgs.append({"role": "user", "content": seg["summary"] or f"Iteration {seg['n']}: (summarised)"})
            else:
                msgs += [_stub(m) for m in seg["msgs"]]
        return msgs

    @staticmethod
    def _current(seg: dict) -> list:
        """The current iteration with compaction on: every tool result becomes a one-line stub except the last two and the
        most recent read of each file edited in this iteration (the text the next edit has to match)."""
        msgs, meta = seg["msgs"], seg.get("meta", {})
        tool_at = [i for i, m in enumerate(msgs) if m.get("role") == "tool"]
        keep = set(tool_at[-2:])
        for path in {v["path"] for v in meta.values() if v["kind"] == "edit_ok" and v["path"]}:
            for i in reversed(tool_at):
                if meta.get(i, {}).get("name") == "read_file" and meta[i]["path"] == path:
                    keep.add(i)
                    break
        return [m if (m.get("role") != "tool" or i in keep) else _stub(m) for i, m in enumerate(msgs)]

    def _wire(self, msgs: list) -> list:
        return codec.to_text_messages(msgs, TOOLS) if self.tool_modes == "text" else msgs

    # ---- one model call -----------------------------------------------------
    def _call(self, msgs: list, tools: Optional[list], it: dict) -> Optional[Any]:
        """One model call. Returns the ChatTurn, or None for a failed turn. Raises ``_End`` on T7."""
        self.turns += 1
        it["turns"] += 1
        try:
            turn = self.j.provider.chat(self._wire(msgs), tools if tools is not None else None, tool_mode=self.tool_modes,
                                        max_tokens=int(min(self.L["max_output_tokens"], self.j.slot.max_output_tokens)),
                                        deadline_s=float(min(self.L["deadline_s"], self.j.slot.deadline_s)))
        except agent_context.AgentHeldError:
            raise
        except Exception as exc:  # noqa: BLE001 - a timeout or error is a failed turn, not a failed task (T7 after two)
            self.provider_fails += 1
            self.say(f"  turn {it['turns']}: provider {type(exc).__name__}")
            if self.provider_fails >= T7_PROVIDER_FAILS:
                it["pending"] = it.get("pending") or self._esc("T7", T7_PROVIDER_FAILS, self.provider_fails)
            return None
        self.provider_fails = 0
        it["tokens_in"] += int(turn.usage.get("input") or 0)
        it["tokens_out"] += int(turn.usage.get("output") or 0)
        it["sources"].add(turn.usage.get("input_source", "reported"))
        it["last_input"] = int(turn.usage.get("input") or 0)
        return turn

    def _esc(self, trig: str, threshold: Any, observed: Any, detail: str = "") -> dict:
        d = {"trigger": trig, "rule": TRIGGERS[trig], "threshold": threshold, "observed": observed, "action": "escalation_needed"}
        if detail:
            d["detail"] = detail
        return d

    # ---- ACT ----------------------------------------------------------------
    def _act(self, it: dict) -> Optional[list]:
        """Run model turns until an ACT end condition. Returns acceptance results if they were just computed."""
        seg = self.segments[-1]
        empty_streak, since_edit, act_turns = 0, 0, 0
        while True:
            if it.get("pending") and it["pending"]["trigger"] == "T7":
                it["end"] = "T7"; return None
            if self.elapsed_s() >= self.L["wall_s"]:
                it["end"] = "cap:wall_s"; return None
            if self.turns >= self.L["turns"]:
                it["end"] = "cap:turns"; return None
            if act_turns >= self.L["act_turns"]:
                it["end"] = "act_turns"; return None
            act_turns += 1
            msgs = self._build_messages()
            est = self._estimate(msgs)
            if est > self.window and not self.aggressive:                 # would overflow the declared window: compact first
                self.aggressive = True
                msgs = self._build_messages()
                est = self._estimate(msgs)
            if est > self.window:
                it["pending"] = it.get("pending") or self._esc(
                    "T4", self.window, est, "the prompt would overflow the declared window (estimated before sending); "
                    "the server would cut it silently, so it was not sent")
                it["end"] = "T4"; self.say(f"  turn {it['turns'] + 1}: prompt estimated at {est} tokens, over the {self.window} window; not sent"); return None
            turn = self._call(msgs, TOOLS, it)
            if turn is None:
                continue
            if turn.usage.get("input_source", "reported") == "reported" and it["last_input"] < TRUNCATION_RATIO * est:
                it["pending"] = it.get("pending") or self._esc(
                    "T4", int(TRUNCATION_RATIO * est), it["last_input"], f"server truncated: it counted {it['last_input']} tokens for a "
                    f"prompt estimated at {est}, so the prompt was cut and the reply came from a partial context")
                it["end"] = "T4"; self.say(f"  turn {it['turns']}: server counted {it['last_input']} tokens for an estimated {est}: prompt cut"); return None
            if it["last_input"] > self.t4:
                if self.crossed:                                           # still over the line after compaction
                    it["pending"] = it.get("pending") or self._esc("T4", self.t4, it["last_input"], f"over the T4 line after compaction: {self.t4_basis}")
                    it["end"] = "T4"; return None
                self.crossed = True
                self.aggressive = True
            else:
                self.crossed = False
            dec = codec.decode_text(turn.text, TOOLS) if self.tool_modes == "text" else codec.decode_native(turn.tool_calls, TOOLS)
            self.out.repairs += dec.repairs
            if "architect feedback required" in (turn.text or "").lower():
                seg["msgs"].append({"role": "assistant", "content": turn.text})
                it["pending"] = it.get("pending") or self._esc("T8", 1, 1)
                it["end"] = "T8"; self.say("  model asked for architect feedback"); return None
            calls = dec.calls[:MAX_CALLS_PER_TURN]
            if not calls:
                seg["msgs"].append({"role": "assistant", "content": turn.text or ""})
                self.out.tool_errors += len(dec.errors)
                if empty_streak == 0:
                    results = self._run_acceptance()
                    self.say(f"  turn {it['turns']}: reply with no tool call; acceptance " +
                             ("passes" if accept.all_accepted(results) else "still fails"))
                    if accept.all_accepted(results):
                        it["end"] = "acceptance_passed"; return results
                    errs = ("\n\nYour last call was rejected: " + "; ".join(dec.errors)) if dec.errors else ""
                    seg["msgs"].append({"role": "user", "content": REPROMPT.format(tail=accept.failure_tail(results, 25), errors=errs)})
                    empty_streak = 1
                    continue
                it["pending"] = it.get("pending") or self._esc("T6", 2, 2)
                it["end"] = "T6"; self.say("  second empty reply: ending the iteration"); return None
            empty_streak = 0
            seg["msgs"].append({"role": "assistant", "content": turn.text or "", "tool_calls": calls})
            ended = None
            for c in calls:
                res = self.tools.call(c["name"], c["arguments"])
                seg["msgs"].append({"role": "tool", "tool_call_id": c["id"], "name": c["name"], "content": res.text})
                seg.setdefault("meta", {})[len(seg["msgs"]) - 1] = {"name": c["name"], "path": res.path, "kind": res.kind}
                self._count(it, res)
                self.say(f"  turn {it['turns']}: {c['name']} {self._brief(c['arguments'])} -> " +
                         (res.reason or ("ok" if res.ok else "failed")))
                since_edit = 0 if res.kind == "edit_ok" else since_edit + 1
                if res.kind == "run" and res.check_id in self.acc_ids:
                    ended = ended or "accept_call"
            if dec.errors:
                self.out.tool_errors += len(dec.errors)
                seg["msgs"].append({"role": "user", "content": "Some of your tool calls were rejected: " + "; ".join(dec.errors)})
            if self.tools.ctx.edit_fail_streak >= T5_EDIT_STREAK:
                it["pending"] = it.get("pending") or self._esc("T5", T5_EDIT_STREAK, self.tools.ctx.edit_fail_streak)
                it["end"] = "T5"; return None
            if ended:
                it["end"] = ended; return None
            if since_edit >= self.L["aimless_calls"]:
                it["end"] = "aimless"; return None

    @staticmethod
    def _brief(args: dict) -> str:
        v = args.get("path") or args.get("pattern") or args.get("id") or args.get("verb") or ""
        return str(v)[:60]

    @staticmethod
    def _count(it: dict, res: Any) -> None:
        k = {"read": "read", "list": "read", "search": "search", "edit_ok": "edit_ok", "edit_failed": "edit_failed",
             "run": "run"}.get(res.kind)
        if k:
            it["tools"][k] += 1
        if k == "edit_failed":
            it["edit_fail_reason"] = edit_fail_code(res.reason)

    # ---- iteration bookkeeping ------------------------------------------------
    def _new_iter(self, n: int) -> dict:
        return {"n": n, "turns": 0, "tokens_in": 0, "tokens_out": 0, "sources": set(), "last_input": 0, "pending": None,
                "end": "", "edit_fail_reason": "none", "tools": {"read": 0, "search": 0, "edit_ok": 0, "edit_failed": 0, "run": 0}, "t0": self.j.clock(),
                "red0": self.tools.ctx.redactions}

    def _ledger_line(self, it: dict, results: list, before: int, after: int, metric: str, result: str,
                     esc: Optional[dict]) -> dict:
        ctx = agent_context.current()
        src = it["sources"]
        line = {
            "task_id": self.spec.id, "iteration": it["n"], "tier": self.j.slot.tier, "slot": self.j.slot.tier,
            "backend": self.j.slot.backend, "model": self.j.slot.model,
            "model_digest": self.j.provider.model_digest or "unknown", "tool_mode": self.tool_modes,
            "turns": it["turns"], "tools": it["tools"], "edit_fail_reason": it["edit_fail_reason"], "tokens_in": it["tokens_in"],
            "tokens_in_source": next(iter(src)) if len(src) == 1 else ("mixed" if src else "none"),
            "tokens_out": it["tokens_out"], "wall_ms": int((self.j.clock() - it["t0"]) * 1000),
            "acceptance": [{"id": r.id, "exit_code": r.exit_code} for r in results],
            "progress": {"metric": metric, "before": before, "after": after}, "result": result, "escalation": esc,
            "redactions": self.tools.ctx.redactions - it["red0"] + sum(r.redactions for r in results),
            "trace_ids": [ctx.trace_id] if ctx is not None else [], "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        }
        d = ledger.append(line, self.j.ledger_path)
        self.out.iterations.append({**line, "ledger_line_digest": d})
        return line

    # ---- the task -------------------------------------------------------------
    def run(self) -> Outcome:
        o = self.out
        j = self.j
        try:
            with agent_context.agent_call("dev"):
                self._run()
        except _End as e:
            o.verdict, o.reason, o.escalation = e.verdict, e.reason, e.escalation
        except KeyboardInterrupt:
            o.verdict, o.reason = INTERRUPTED, "interrupted; the branch is kept"
        except agent_context.AgentHeldError as e:
            o.verdict, o.reason = REFUSED_HALTED, str(e)
        except LedgerError as e:
            o.verdict, o.reason = ERROR, f"the ledger line could not be written, so the task stopped: {e}"
        status = "interrupted" if o.verdict == INTERRUPTED else "done"
        try:
            self._set_state(status)
        except OSError:
            pass
        try:
            o.swept += worktree.sweep_foreign(j.wt.path, j.wt.links)      # QA3-L2: again at hand-back, after the verifier and every late run
        except OSError:
            pass
        o.turns = self.turns
        o.wall_ms = int(self.elapsed_s() * 1000)
        o.redactions = (self.tools.ctx.redactions if self.tools else 0) + j.spec.goal_redactions
        try:
            o.head = worktree.head_sha(j.wt.path)
        except Exception:  # noqa: BLE001
            o.head = None
        return o

    def _run(self) -> None:
        o, j = self.out, self.j
        tags = set(self.spec.tags)
        if tags & {"planning", "architecture"}:
            raise _End(NOT_RUN, "tag planning/architecture needs a frontier plan step (T3); S1 has no frontier slot")
        self._set_state("running")
        for argv in self.spec.prepare:
            r = j.sandbox.run(argv, cwd=j.wt.path, timeout_s=600)
            if r.rc != 0:
                raise _End(NOT_RUN, f"env.prepare failed (exit {r.rc}): {r.output.strip()[-200:]}")
        o.protected = list(self.spec.protected)                # defaults, the spec's, and the test targets named in the argv
        o.protected_digest_base = worktree.protected_digest(j.wt.path, j.wt.base, o.protected)
        self.tools = ToolRunner(ToolContext(worktree=j.wt.path, acceptance=self.acc, protected=o.protected, runner=j.sandbox.run,
                                            baseline_tests=self.base_tests, shadow=ShadowGuard(self.acc, o.protected, j.sandbox.tools, base=j.wt.base)))
        o.baseline = accept.run_all(j.sandbox, self.acc, j.wt.path)
        self.base_tests.update({r.id: r.tests for r in o.baseline})
        self.say("baseline: " + ", ".join(f"{r.id} exit {r.exit_code}" for r in o.baseline))
        if all(r.exit_code == 0 for r in o.baseline):
            raise _End(ALREADY_PASSING, "every acceptance command already passes at the base commit; nothing to do")
        problem = accept.toolchain_problem(j.sandbox, self.acc, j.wt.path)       # before any model turn (QA-M3)
        if problem:
            raise _End(NOT_RUN, problem)
        metric, before = accept.failing_metric(o.baseline)
        goal = (f"Task:\n{self.spec.goal}\n\nAcceptance checks (run_check takes the id): " +
                ", ".join(f"{a['id']} = {' '.join(a['argv'])}" for a in self.acc) +
                f"\n\nThey currently fail:\n{accept.failure_tail(o.baseline, 30)}")
        self.head_msgs = [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": goal}]
        plan_it = self._new_iter(1)
        plan = self._call(self.head_msgs + [{"role": "user", "content": PLAN_PROMPT}], None, plan_it)
        if plan is not None and plan.text:
            o.plan = plan.text[:3000]
            self.head_msgs.append({"role": "assistant", "content": plan.text})
            self.say("plan: " + plan.text.strip().splitlines()[0][:100])
        carry = plan_it
        prev_diff: Optional[str] = None            # "diff unchanged" compares an iteration with the one before it, so from iteration 2
        failed_iters = no_progress = 0
        prev_after = before
        for n in range(1, self.L["iterations"] + 1):
            it = self._new_iter(n)
            if n == 1:                                         # the plan turn belongs to iteration 1's line
                for k in ("turns", "tokens_in", "tokens_out"):
                    it[k] += carry[k]
                it["sources"] |= carry["sources"]
                it["pending"] = carry.get("pending")
            self.segments.append({"n": n, "msgs": [] if n == 1 else [self._diagnose_msg], "summary": ""})
            self.say(f"iteration {n}")
            results = self._act(it)
            if results is None:
                results = self._run_acceptance()
            o.final = results
            self.say("  acceptance: " + ", ".join(f"{r.id} exit {r.exit_code}" + (" (count floor failed)" if r.count_floor == "failed" else "")
                                                   for r in results))
            commit = worktree.commit_changes(j.wt, f"dev({self.spec.id}): iteration {n}")
            metric, after = accept.failing_metric(results)
            summ = worktree.diff_summary(j.wt.path, j.wt.base)
            passed = accept.all_accepted(results)
            self.segments[-1]["summary"] = (f"Iteration {n}: changed {', '.join(f['path'] for f in summ['files']) or 'nothing'}; "
                                            f"acceptance exit codes {self._results_exit(results)}.")
            esc = None
            if not passed:
                failed_iters += 1
                no_progress = no_progress + 1 if after >= prev_after else 0
                esc = it["pending"]
                capped = it["end"].startswith("cap:")          # a cap that ended the ACT is the reason, not T1/T2
                if not esc and not capped and prev_diff is not None and summ["diff_digest"] == prev_diff:
                    esc = self._esc("T2", "diff unchanged", 0)
                if not esc and not capped and no_progress >= T2_NO_PROGRESS_ITERATIONS:
                    esc = self._esc("T2", T2_NO_PROGRESS_ITERATIONS, no_progress)
                if not esc and not capped and failed_iters >= T1_CONSECUTIVE_FAILS:
                    esc = self._esc("T1", T1_CONSECUTIVE_FAILS, failed_iters)
            result = "acceptance_passed" if passed else ("trigger:" + esc["trigger"] if esc else
                      ("cap:" + it["end"].split(":", 1)[1] if it["end"].startswith("cap:") else "acceptance_failed"))
            self._ledger_line(it, results, prev_after, after, metric, result, esc)
            prev_after, prev_diff = after, summ["diff_digest"]
            if passed:
                return self._verify(commit.sha)
            o.failure_tail = accept.failure_tail(results, 20)
            if esc:
                raise _End(ESCALATION_NEEDED, f"{esc['trigger']}: {esc['rule']} (observed {esc['observed']})", esc)
            if it["end"].startswith("cap:"):
                raise _End(STOPPED_CAP, f"cap reached: {it['end'][4:]} (limit {self.L[it['end'][4:]]})")
            self._diagnose_msg = {"role": "user", "content": DIAGNOSE_PROMPT.format(n=n, tail=accept.failure_tail(results, 40))}
        raise _End(STOPPED_CAP, f"cap reached: iterations (limit {self.L['iterations']})")

    # ---- verification ---------------------------------------------------------
    def _verify(self, head_hint: Optional[str]) -> None:
        o, j = self.out, self.j
        head = worktree.head_sha(j.wt.path)
        o.head = head
        o.protected_digest_head = worktree.protected_digest(j.wt.path, head, o.protected)
        if head == j.wt.base:
            raise _End(FLAKY, "acceptance passed but the branch has no change from base; the baseline failed, so the result is doubted")
        req = {"repo_path": str(j.wt.repo_path), "task_worktree": str(j.wt.path), "branch": j.wt.branch, "base": j.wt.base,
               "head": head, "state_dir": str(j.state_dir), "spec_digest": self.spec.digest(),
               "workspace": str(j.workspace), "allowed_repos": [str(p) for p in j.allowed_repos], "tools": j.sandbox.tools,
               "links": j.wt.links, "loop_exits": {r.id: r.exit_code for r in o.final}}
        self.say("verifying on a fresh worktree ...")
        o.swept += worktree.sweep_foreign(j.wt.path, j.wt.links)  # QA3-L2: nothing ignored the model's code left may reach the verifier or the owner
        j.sandbox.reset_tmp()                                    # QA2-M8: the verifier must not be able to read what the task left in its temp dir
        v = (j.verify_fn or default_verify)(req, j.state_dir)
        o.verifier = v
        o.protected_digest_head = v.get("protected_digest_head") or o.protected_digest_head
        verdict = v.get("verdict")
        if verdict == "PASS" and accept.all_accepted(o.final):
            raise _End(PASS, v.get("reason", ""))
        raise _End(FAIL if verdict == "FAIL" else FLAKY, v.get("reason") or "the verifier did not confirm the pass")
