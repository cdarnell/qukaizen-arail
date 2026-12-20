"""The loop with a scripted provider and real temporary git repos (U-loop-1..6, I-loop-3, I-verify-2, U-ledger-2, I-hold-1, I-crash-1)."""
from __future__ import annotations

import dataclasses
import json
import re

import pytest

from arail import agent_context
from arail.dev import ledger, loop, worktree
from arail.dev.provider import FakeProvider, ProviderError, RouterProvider, turn
from tests.dev import helpers as H

pytestmark = pytest.mark.skipif(not __import__("arail.dev.sandbox", fromlist=["x"]).available(), reason="needs sandbox-exec")


def last_version(messages, rel):
    for m in reversed(messages):
        if m["role"] == "tool" and m["content"].startswith(rel + " lines"):
            return re.search(r"version=([0-9a-f]+)", m["content"]).group(1)
    raise AssertionError("no read of " + rel)


def fix_add_script():
    """A model that reads the source, fixes `a - b` to `a + b`, then runs the acceptance check."""
    def edit(messages, tools):
        return turn(calls=[("replace_lines", {"path": "src/calc.py", "start": 2, "end": 2, "version": last_version(messages, "src/calc.py"),
                                              "new_text": "    return a + b"})])
    return [turn("1. read calc.py\n2. change the operator"), turn(calls=[("read_file", {"path": "src/calc.py"})]), edit,
            turn(calls=[("run_check", {"id": "unit"})])]


def run(e, provider, **kw):
    j = H.make_job(e, provider, **kw)
    out = loop.Loop(j).run()
    return j, out


def test_pass_end_to_end_with_independent_verifier(tmp_path):
    e = H.make_env(tmp_path)
    j, out = run(e, FakeProvider(fix_add_script()))
    assert out.verdict == loop.PASS, out.reason
    assert out.verifier["verdict"] == "PASS" and out.verifier["exits"] == {"unit": 0}
    assert out.baseline[0].exit_code != 0 and out.final[0].exit_code == 0
    assert out.head != j.wt.base and worktree.current_branch(j.wt.path) == "qukaizen/arail-fix-calc"
    assert "a + b" in (j.wt.path / "src" / "calc.py").read_text()
    lines = ledger.read_task(j.spec.id, e.ledger)
    assert len(lines) == len(out.iterations) == 1 and lines[0]["result"] == "acceptance_passed"
    assert lines[0]["tools"] == {"read": 1, "search": 0, "edit_ok": 1, "edit_failed": 0, "run": 1}
    assert lines[0]["turns"] == 4 and lines[0]["tokens_in_source"] == "reported"
    assert json.loads((e.state / "state.json").read_text())["status"] == "done"
    assert H.git(e.repo, "rev-parse", "main") == e.base                    # main untouched


def test_already_passing_at_base_changes_nothing(tmp_path):                  # I-loop-3
    e = H.make_env(tmp_path, src="def add(a, b):\n    return a + b\n")
    j, out = run(e, FakeProvider([turn("x")]))
    assert out.verdict == loop.ALREADY_PASSING and out.iterations == [] and j.provider.calls == []


def test_empty_reply_gets_one_reprompt_then_a_tool_call_is_fine(tmp_path):   # U-loop-1, T6 one below
    e = H.make_env(tmp_path)
    script = [turn("plan"), turn("I think I am done."), *fix_add_script()[1:]]
    j, out = run(e, FakeProvider(script))
    assert out.verdict == loop.PASS
    reprompt = [m for m in j.provider.calls[2]["messages"] if m["role"] == "user" and "without a tool call" in m["content"]]
    assert reprompt and "exit code" in reprompt[0]["content"]


def test_two_empty_replies_is_trigger_t6(tmp_path):                           # U-loop-2
    e = H.make_env(tmp_path)
    j, out = run(e, FakeProvider([turn("plan"), turn("done"), turn("done again")]))
    assert out.verdict == loop.ESCALATION_NEEDED and out.escalation["trigger"] == "T6"
    assert len(out.iterations) == 1 and out.iterations[0]["result"] == "trigger:T6"


def test_a_model_that_says_done_while_acceptance_passes_is_accepted_by_the_command_not_the_claim(tmp_path):
    e = H.make_env(tmp_path)
    script = fix_add_script()[:3] + [turn("DONE")]                             # edits, then stops without run_check
    j, out = run(e, FakeProvider(script))
    assert out.verdict == loop.PASS and out.iterations[0]["turns"] == 4


def test_t8_architect_feedback_ends_the_task(tmp_path):
    e = H.make_env(tmp_path)
    j, out = run(e, FakeProvider([turn("plan"), turn("Architect feedback required: the spec contradicts the test.")]))
    assert out.verdict == loop.ESCALATION_NEEDED and out.escalation["trigger"] == "T8"


def test_t5_three_failed_edits_one_file(tmp_path):
    e = H.make_env(tmp_path)
    bad = turn(calls=[("edit_file", {"path": "src/calc.py", "old": "nope", "new": "x"})])
    j, out = run(e, FakeProvider([turn("plan"), bad, bad, bad]))
    assert out.escalation["trigger"] == "T5" and out.escalation["observed"] == 3


def test_t5_two_failed_edits_do_not_fire(tmp_path):
    e = H.make_env(tmp_path)
    bad = turn(calls=[("edit_file", {"path": "src/calc.py", "old": "nope", "new": "x"})])
    j, out = run(e, FakeProvider([turn("plan"), bad, bad, *fix_add_script()[1:]]))
    assert out.verdict == loop.PASS


def test_t7_two_provider_errors_and_one_is_survivable(tmp_path):
    e = H.make_env(tmp_path)
    j, out = run(e, FakeProvider([turn("plan"), ProviderError("timeout"), ProviderError("timeout")]))
    assert out.escalation["trigger"] == "T7"
    e2 = H.make_env(tmp_path / "b")
    script = [turn("plan"), ProviderError("timeout"), *fix_add_script()[1:]]
    # a scripted error repeats only if it is last; here it is followed by good turns
    j2, out2 = run(e2, FakeProvider(script))
    assert out2.verdict == loop.PASS


def test_t4_context_over_75_percent_after_compaction(tmp_path):              # U-loop-4
    e = H.make_env(tmp_path)                                                 # usable_context 4096 -> limit 3072
    read = turn(calls=[("read_file", {"path": "src/calc.py"})], tokens_in=3500)
    j, out = run(e, FakeProvider([turn("plan"), read, read, read]))
    assert out.escalation["trigger"] == "T4" and out.escalation["threshold"] == 3072
    big_once = [turn("plan"), turn(calls=[("read_file", {"path": "src/calc.py"})], tokens_in=3500), *fix_add_script()[2:]]
    e2 = H.make_env(tmp_path / "b")
    j2, out2 = run(e2, FakeProvider(big_once))
    assert out2.verdict != loop.ESCALATION_NEEDED or out2.escalation["trigger"] != "T4"


def test_turn_cap_stops_with_the_branch_kept(tmp_path):                      # U-loop-5
    e = H.make_env(tmp_path)
    read = turn(calls=[("read_file", {"path": "src/calc.py"})])
    j, out = run(e, FakeProvider([turn("plan"), read]), spec_kw={"limits": {"turns": 4}})
    assert out.verdict == loop.STOPPED_CAP and "turns" in out.reason
    assert worktree.git(j.wt.repo_path, "rev-parse", "--verify", j.wt.branch).returncode == 0


def test_wall_clock_cap(tmp_path):                                           # U-loop-6
    e = H.make_env(tmp_path)
    t = {"now": 0.0}

    def clock():
        t["now"] += 400.0
        return t["now"]
    read = turn(calls=[("read_file", {"path": "src/calc.py"})])
    j, out = run(e, FakeProvider([turn("plan"), read]), spec_kw={"limits": {"wall_s": 1000}}, clock=clock)
    assert out.verdict == loop.STOPPED_CAP and "wall_s" in out.reason


def test_iteration_cap(tmp_path):
    e = H.make_env(tmp_path)
    wrong = turn(calls=[("replace_lines", {"path": "src/calc.py", "start": 2, "end": 2, "version": "x", "new_text": "y"})])
    wrong_edit = lambda m, t: turn(calls=[("replace_lines", {"path": "src/calc.py", "start": 2, "end": 2,
                                                           "version": last_version(m, "src/calc.py"), "new_text": "    return a * b"})])
    script = [turn("plan"), turn(calls=[("read_file", {"path": "src/calc.py"})]), wrong_edit, turn(calls=[("run_check", {"id": "unit"})])]
    j, out = run(e, FakeProvider(script), spec_kw={"limits": {"iterations": 1}})
    assert out.verdict == loop.STOPPED_CAP and "iterations" in out.reason and len(out.iterations) == 1
    assert out.iterations[0]["result"] == "acceptance_failed"


def _progress_script(fix_one_per_iteration: int):
    """Each iteration fixes one more of f1..f4 (the model reads, edits one line, runs the check)."""
    state = {"i": 0}

    def edit(messages, tools):
        state["i"] += 1
        k = state["i"]
        return turn(calls=[("replace_lines", {"path": "src/calc.py", "start": 2 + 4 * (k - 1), "end": 2 + 4 * (k - 1), "version": last_version(messages, "src/calc.py"),
                                              "new_text": f"    return x + {k}"})])
    read = lambda m, t: turn(calls=[("read_file", {"path": "src/calc.py"})])
    cycle = [read, edit, turn(calls=[("run_check", {"id": "unit"})])]
    return [turn("plan")] + cycle * fix_one_per_iteration


def test_t1_three_consecutive_failed_iterations_with_progress_each_time(tmp_path):
    e = H.make_env(tmp_path, src=H.FOUR_FUNCS, test=H.FOUR_TESTS)
    j, out = run(e, FakeProvider(_progress_script(3)))
    assert out.verdict == loop.ESCALATION_NEEDED and out.escalation["trigger"] == "T1", (out.reason, [i["progress"] for i in out.iterations])
    assert [i["progress"]["after"] for i in out.iterations] == [3, 2, 1]


def test_t2_no_progress_for_two_iterations(tmp_path):
    e = H.make_env(tmp_path)
    state = {"i": 0}

    def wrong(messages, tools):
        state["i"] += 1
        return turn(calls=[("replace_lines", {"path": "src/calc.py", "start": 2, "end": 2, "version": last_version(messages, "src/calc.py"),
                                              "new_text": f"    return a * b + {state['i']}"})])
    read = lambda m, t: turn(calls=[("read_file", {"path": "src/calc.py"})])
    j, out = run(e, FakeProvider([turn("plan")] + [read, wrong, turn(calls=[("run_check", {"id": "unit"})])] * 3))
    assert out.escalation["trigger"] == "T2" and len(out.iterations) == 2


def test_t2_when_the_diff_did_not_change_between_iterations(tmp_path):
    e = H.make_env(tmp_path)
    read = turn(calls=[("read_file", {"path": "src/calc.py"})])
    check = turn(calls=[("run_check", {"id": "unit"})])
    j, out = run(e, FakeProvider([turn("plan"), read, check]))
    assert out.escalation["trigger"] == "T2" and out.escalation["threshold"] == "diff unchanged"
    assert len(out.iterations) == 2 and out.iterations[0]["result"] == "acceptance_failed"      # iteration 1 gets a second chance


def test_t3_planning_tag_is_not_run(tmp_path):
    e = H.make_env(tmp_path)
    j, out = run(e, FakeProvider([turn("x")]), spec_kw={"tags": ["architecture"]})
    assert out.verdict == loop.NOT_RUN and loop.EXIT[out.verdict] == 5 and j.provider.calls == []


def test_env_prepare_failure_is_not_run(tmp_path):                           # I-env-1
    e = H.make_env(tmp_path)
    j, out = run(e, FakeProvider([turn("x")]), spec_kw={"env": {"prepare": [["python", "-m", "pytest", "--no-such-flag-xyz"]]}})
    assert out.verdict == loop.NOT_RUN and "env.prepare failed" in out.reason


def test_flaky_when_the_rerun_disagrees(tmp_path):                           # I-verify-2
    # The test passes only where an ignored file exists: true in the loop's worktree, false on a fresh one.
    e = H.make_env(tmp_path, test="import os\n\n\ndef test_cache():\n    assert os.path.exists('cache.txt')\n",
                   gitignore="__pycache__/\ncache.txt\n")
    script = [turn("plan"), turn(calls=[("write_file", {"path": "cache.txt", "content": "warm\n"}),
                                        ("write_file", {"path": "src/extra.py", "content": "X = 1\n"})]),
              turn(calls=[("run_check", {"id": "unit"})])]
    j, out = run(e, FakeProvider(script))
    assert out.final[0].exit_code == 0 and out.verdict == loop.FLAKY, out.reason
    assert out.verifier["verdict"] == "FLAKY" and out.verifier["exits"] == {"unit": 1}


def test_ledger_write_failure_stops_the_task(tmp_path):                      # U-ledger-2
    e = H.make_env(tmp_path)
    bad = tmp_path / "ledger-dir"
    bad.mkdir()
    j, out = run(e, FakeProvider(fix_add_script()), ledger_path=bad)
    assert out.verdict == loop.ERROR and "ledger" in out.reason


def test_hold_switch_ends_the_task_refused_halted(tmp_path, monkeypatch):    # I-hold-1
    e = H.make_env(tmp_path)
    monkeypatch.setattr("arail.scheduler.jobs_halted", lambda: True)
    monkeypatch.setattr("arail.agent_trace.record", lambda **f: None)

    class Backend:
        def chat(self, *a, **k):
            raise AssertionError("a held agent must not reach the backend")
    from arail.router.core import ModelRouter
    rp = RouterProvider(e.slot, router=ModelRouter.from_backend(Backend(), "ollama_native"))
    j, out = run(e, rp)
    assert out.verdict == loop.REFUSED_HALTED


def test_keyboard_interrupt_keeps_the_branch_and_marks_state(tmp_path):      # I-crash-1 (the live half)
    e = H.make_env(tmp_path)
    j, out = run(e, FakeProvider([turn("plan"), KeyboardInterrupt()]))
    assert out.verdict == loop.INTERRUPTED and loop.EXIT[out.verdict] == 130
    assert json.loads((e.state / "state.json").read_text())["status"] == "interrupted"
    assert worktree.git(j.wt.repo_path, "rev-parse", "--verify", j.wt.branch).returncode == 0


def test_compaction_stubs_old_tool_results_and_keeps_the_latest_failure(tmp_path):
    e = H.make_env(tmp_path)
    j = H.make_job(e, FakeProvider([turn("x")]))
    lp = loop.Loop(j)
    lp.head_msgs = [{"role": "system", "content": "S"}, {"role": "user", "content": "goal"}]
    mk = lambda n, first: {"n": n, "summary": f"it{n}", "msgs": ([first] if first else []) + [
        {"role": "assistant", "content": "", "tool_calls": [{"id": "1", "name": "read_file", "arguments": {}}]},
        {"role": "tool", "tool_call_id": "1", "name": "read_file", "content": "X" * 500}]}
    lp.segments = [mk(1, None), mk(2, {"role": "user", "content": "fail-1"}), mk(3, {"role": "user", "content": "LATEST FAILURE"})]
    msgs = lp._build_messages()
    assert sum(1 for m in msgs if m.get("content") == "X" * 500) == 2                 # iterations 2 and 3 full
    assert any("elided" in (m.get("content") or "") for m in msgs)                    # iteration 1 stubbed
    assert any(m.get("content") == "LATEST FAILURE" for m in msgs)
    lp.aggressive = True
    agg = lp._build_messages()
    assert sum(1 for m in agg if m.get("content") == "X" * 500) == 1 and any(m.get("content") == "it2" for m in agg)


# ---- review round 1: the T4 line, compaction inside an iteration, truncation, harness overhead --------------------

def test_t4_line_has_no_double_discount():                                       # feedback item 1 (a)
    assert loop.t4_line(32768, 23946)[0] == 23946                                 # min(0.75 x declared = 24576, measured)
    assert loop.t4_line(32768, 30000)[0] == 24576                                 # a bigger measurement never raises it past 75%
    assert loop.t4_line(32768, None)[0] == 24576                                  # no measurement: 75% of the declared window
    assert loop.t4_line(4096, None)[0] == 3072
    line, basis = loop.t4_line(32768, 23946)
    assert "23946" in basis and "24576" in basis and "32768" in basis


def write_big_files(e, n, lines=200):
    for i in range(n):
        (e.repo / "src" / f"big{i}.py").write_text("".join(f"value_{i}_{k} = '{'x' * 60}'\n" for k in range(lines)))
    H.git(e.repo, "add", "-A")
    H.git(e.repo, "commit", "-q", "-m", "big files")


def read_big(i):
    return turn(calls=[("read_file", {"path": f"src/big{i}.py"})])


def elided(messages):
    return [m for m in messages if m["role"] == "tool" and "result elided" in m["content"]]


def test_crossing_the_line_stubs_older_results_in_the_same_iteration_and_t4_does_not_fire(tmp_path):   # (b)
    e = H.make_env(tmp_path)
    write_big_files(e, 4)
    e.slot = dataclasses.replace(e.slot, usable_context=60000)                                                # a window that is not the constraint
    state = {"n": 0}

    def crossing(messages, tools):                                               # reports a count over the T4 line once, then what it measures
        state["n"] += 1
        return turn(calls=[("read_file", {"path": "src/big3.py"})], tokens_in=50000 if state["n"] == 1 else None)
    script = [turn("plan"), read_big(0), read_big(1), read_big(2), crossing, *fix_add_script()[1:]]
    j, out = run(e, FakeProvider(script), spec_kw={"limits": {"aimless_calls": 10}})
    msgs = [c["messages"] for c in j.provider.calls]
    assert not any(elided(m) for m in msgs[:5])                                  # below the line nothing is stubbed
    after = msgs[5]                                                              # the call after the crossing
    tool = [m for m in after if m["role"] == "tool"]
    assert len(elided(after)) == len(tool) - 2                                   # all but the last two were stubbed
    assert not elided(after)[-1]["content"].startswith("src/")
    assert out.verdict == loop.PASS and not out.escalation


def test_still_over_the_line_after_stubbing_is_t4_inside_iteration_one(tmp_path):
    e = H.make_env(tmp_path)                                                     # window 4096, line 3072
    read = turn(calls=[("read_file", {"path": "src/calc.py"})], tokens_in=3500)
    j, out = run(e, FakeProvider([turn("plan"), read, read, read]))
    assert out.escalation["trigger"] == "T4" and out.escalation["threshold"] == 3072 and out.iterations[0]["iteration"] == 1


def test_the_latest_full_read_of_an_edited_file_survives_the_stubbing(tmp_path):
    e = H.make_env(tmp_path)
    write_big_files(e, 3)
    e.slot = dataclasses.replace(e.slot, usable_context=60000)

    def edit(messages, tools):
        return turn(calls=[("replace_lines", {"path": "src/calc.py", "start": 2, "end": 2, "version": last_version(messages, "src/calc.py"),
                                              "new_text": "    return a + b"})], tokens_in=50000)
    script = [turn("plan"), turn(calls=[("read_file", {"path": "src/calc.py"})]), read_big(0), read_big(1), read_big(2), edit,
              read_big(0), read_big(1), turn(calls=[("run_check", {"id": "unit"})])]
    j, out = run(e, FakeProvider(script))
    after_edit = j.provider.calls[7]["messages"]                                 # the call after the crossing edit turn
    calc_reads = [m for m in after_edit if m["role"] == "tool" and m["content"].startswith("src/calc.py lines")]
    assert calc_reads, "the full read of the edited file must still be there"
    assert len(elided(after_edit)) >= 2


def last_n_calls_messages(j, n):
    return j.provider.calls[n]["messages"]


# ---- S6: a prompt the server would silently cut -------------------------------------------------------------------

def test_an_estimate_over_the_declared_window_compacts_before_sending(tmp_path):
    e = H.make_env(tmp_path)
    write_big_files(e, 4)
    e.slot = dataclasses.replace(e.slot, usable_context=9000)
    three_reads = turn(calls=[("read_file", {"path": f"src/big{i}.py"}) for i in range(3)])        # one turn adds about 9,600 estimated tokens
    j, out = run(e, FakeProvider([turn("plan"), three_reads, read_big(3)]))
    from arail.dev.tools import TOOLS
    sent = [c["messages"] for c in j.provider.calls]
    assert max(loop.estimate_tokens(m, TOOLS) for m in sent) <= 9000                              # nothing over the window was sent
    assert len(sent) >= 3 and any(elided(m) for m in sent)                                       # the third call went out, compacted
    assert len(elided(sent[2])) == 1                                                              # all but the last two results of the turn


def test_an_estimate_still_over_the_window_after_compaction_is_t4_without_sending(tmp_path):
    e = H.make_env(tmp_path)
    write_big_files(e, 3)
    e.slot = dataclasses.replace(e.slot, usable_context=4096)
    j, out = run(e, FakeProvider([turn("plan"), read_big(0), read_big(1), read_big(2)]))
    assert out.escalation["trigger"] == "T4" and "before sending" in out.escalation["detail"]
    assert out.escalation["observed"] > 4096 and len(j.provider.calls) < 4        # the over-window prompt never went to the server


def test_a_reported_count_far_below_the_estimate_is_a_cut_prompt_and_t4(tmp_path):
    e = H.make_env(tmp_path)
    e.slot = dataclasses.replace(e.slot, usable_context=60000)
    cut = turn(calls=[("read_file", {"path": "src/calc.py"})], tokens_in=200)     # the server says 200 for a prompt of ~1,900
    j, out = run(e, FakeProvider([turn("plan"), cut]))
    assert out.escalation["trigger"] == "T4" and "server truncated" in out.escalation["detail"]
    ok = H.make_env(tmp_path / "ok")
    j2, out2 = run(ok, FakeProvider(fix_add_script()))                            # the default fake reports the estimate
    assert out2.verdict == loop.PASS


# ---- S7: harness overhead -------------------------------------------------------------------------------------------

def test_harness_overhead_is_under_200_ms_per_turn(tmp_path, monkeypatch):
    """40 scripted turns; acceptance runs (sandboxed subprocesses) are replaced by an instant fake, so the figure is the
    loop's own cost: message building, estimation, the codec, tools, ledger and git per iteration."""
    import statistics
    import time
    from arail.dev import accept
    e = H.make_env(tmp_path, src=H.FOUR_FUNCS, test=H.FOUR_TESTS)
    state = {"i": 0}

    def fake_run_all(sandbox, acceptance, wt):
        state["i"] += 1
        return [accept.AcceptanceResult("unit", 1, False, 0.0, "1 failed", "sha256:x", {"failed": max(1, 6 - state["i"])})]
    monkeypatch.setattr(accept, "run_all", fake_run_all)
    step = {"k": 0}

    def edit(messages, tools):
        step["k"] += 1
        return turn(calls=[("replace_lines", {"path": "src/calc.py", "start": 2 + 4 * (step["k"] % 4), "end": 2 + 4 * (step["k"] % 4),
                                              "version": last_version(messages, "src/calc.py"), "new_text": f"    return x + {step['k']}"})])
    read = lambda m, t: turn(calls=[("read_file", {"path": "src/calc.py"})])
    stamps = []
    script = [turn("plan")] + [read, edit, read, edit, turn(calls=[("search", {"pattern": "def "})])] * 13
    prov = FakeProvider(script, on_call=lambda n: stamps.append(time.perf_counter()))
    j = H.make_job(e, prov, spec_kw={"limits": {"turns": 40, "iterations": 6, "act_turns": 13}})
    t0 = time.perf_counter()
    out = loop.Loop(j).run()
    stamps.append(time.perf_counter())
    gaps = [b - a for a, b in zip(stamps, stamps[1:])]
    assert len(prov.calls) >= 35                                                  # a real run's worth of turns, not three
    assert statistics.median(gaps) < 0.2, (statistics.median(gaps), len(gaps), out.verdict)
