"""The bench fixture and runner: validity check, invalid is never failed, run-major order, partial honesty, false-pass check."""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import pytest
import yaml

from arail.dev import bench, policy, runner, teaching
from arail.dev.provider import FakeProvider, turn
from arail.dev.sandbox import available
from tests.dev import helpers as H
from tests.dev.test_loop import fix_add_script

pytestmark = pytest.mark.skipif(not available(), reason="needs sandbox-exec")
ROOT = Path(__file__).resolve().parents[2]


def build_source(tmp_path, *, test_text=H.ONE_TEST, fixed_ok=True):
    ws = tmp_path / "ws"
    src = ws / "fixture-repo"
    (src / "src").mkdir(parents=True)
    (src / "src" / "calc.py").write_text(H.ONE_FUNC)
    (src / ".gitignore").write_text("__pycache__/\n")
    H.git(src, "init", "-q", "-b", "main")
    H.git(src, "add", "-A")
    H.git(src, "commit", "-q", "-m", "parent")
    (src / "src" / "calc.py").write_text("def add(a, b):\n    return a + b\n" if fixed_ok else H.ONE_FUNC + "\n")
    (src / "tests").mkdir()
    (src / "tests" / "test_calc.py").write_text(test_text)
    H.git(src, "add", "-A")
    H.git(src, "commit", "-q", "-m", "fix: add must add\n\nCo-Authored-By: someone")
    fix = H.git(src, "rev-parse", "HEAD")
    parent = H.git(src, "rev-parse", "HEAD~1")
    task = {"id": "calc-add", "status": "live", "repo": "fixture-repo", "remote": "git@example.com:x/fixture-repo.git",
            "parent": parent, "fix": fix, "tests": [{"path": "tests/test_calc.py", "sha256": hashlib.sha256(test_text.encode()).hexdigest()}],
            "fix_source": [{"path": "src/calc.py", "added": 1, "deleted": 1}], "link": [],
            "acceptance": {"id": "unit", "kind": "test", "argv": ["python", "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests/test_calc.py"],
                           "cwd": ".", "env": {"PYTHONPATH": "src"}, "timeout_s": 60},
            "env_prepare": [], "written_after_fix": True, "goal": "add subtracts instead of adding"}
    f = tmp_path / "tasks.yaml"
    f.write_text(yaml.safe_dump({"schema": "arail.dev-bench/v1", "legend": "n = 7, each task 14 points, noise at least one task", "tasks": [task]}))
    return ws, f, task


@pytest.fixture(autouse=True)
def _env(tmp_path, monkeypatch):
    monkeypatch.setenv("ARAIL_DEV_DATA_DIR", str(tmp_path / "devdata"))
    monkeypatch.setenv("ARAIL_DEV_BENCH_PYTHON", sys.executable)


def ready(script):
    from arail.dev.slots import Slot
    slot = Slot(tier="local-small", backend="ollama_native", endpoint="http://127.0.0.1:11434/v1", model="fake", usable_context=4096)
    return runner.Ready(provider=FakeProvider(script), slot=slot, probe={"tool_mode": "native", "probe_digest": "sha256:p", "usable": True})


def test_the_committed_fixture_lists_seven_live_and_four_dropped_tasks_with_40_hex_commits():
    doc = bench.load_tasks()
    live = [t for t in doc["tasks"] if t["status"] == "live"]
    dropped = [t for t in doc["tasks"] if t["status"] == "dropped"]
    assert len(live) == 7 and len(dropped) == 4 and doc["schema"] == "arail.dev-bench/v1"
    for t in live:
        assert len(t["parent"]) == 40 and len(t["fix"]) == 40 and t["tests"] and t["fix_source"] and t["written_after_fix"] is True
        assert all(len(x["sha256"]) == 64 for x in t["tests"]) and t["acceptance"]["argv"]
    for t in dropped:
        assert t["reason"] and t["revive_when"]
    assert "n = 7, each task 14 points, noise at least one task" in doc["legend"]


def test_validity_check_passes_a_good_task(tmp_path):
    ws, f, task = build_source(tmp_path)
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    p = bench.prepare(task, scratch, ws)
    v = bench.validity_check(p, scratch, ws)
    assert v["valid"] and v["parent_exit"] != 0 and v["fix_exit"] == 0


def test_a_test_file_hash_mismatch_is_invalid(tmp_path):
    ws, f, task = build_source(tmp_path)
    task["tests"][0]["sha256"] = "0" * 64
    with pytest.raises(bench.Invalid, match="hash mismatch"):
        bench.prepare(task, tmp_path / "s", ws)


def test_a_missing_source_or_commit_is_invalid(tmp_path):
    ws, f, task = build_source(tmp_path)
    with pytest.raises(bench.Invalid, match="source repo not found"):
        bench.prepare({**task, "repo": "nope"}, tmp_path / "s", ws)
    with pytest.raises(bench.Invalid, match="not in"):
        bench.prepare({**task, "fix": "1" * 40}, tmp_path / "s2", ws)


def test_a_task_that_fails_even_with_the_real_fix_is_invalid_not_failed(tmp_path):
    ws, f, task = build_source(tmp_path, fixed_ok=False)
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    p = bench.prepare(task, scratch, ws)
    v = bench.validity_check(p, scratch, ws)
    assert not v["valid"] and v["fix_exit"] != 0 and "does not pass with the real fix" in v["reason"]


def test_a_sandbox_blocked_task_says_why(tmp_path):
    text = "import socket\n\n\ndef test_x():\n    socket.create_connection(('127.0.0.1', 9), timeout=1)\n"
    ws, f, task = build_source(tmp_path, test_text=text)
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    v = bench.validity_check(bench.prepare(task, scratch, ws), scratch, ws)
    assert not v["valid"] and "sandbox denies all network" in v["reason"]


def test_run_bench_passes_then_records_runs_tasks_and_summary(tmp_path):
    ws, f, task = build_source(tmp_path)
    r = bench.run_bench(ready=ready(fix_add_script() * 2), runs=2, ws=ws, scratch_root=tmp_path / "scr", tasks_path=f, emit=lambda s: None)
    s = r["summary"]
    assert s["tasks_valid"] == 1 and s["tasks_invalid"] == 0 and s["runs_completed"] == 2 and s["tasks_passed"] == 1
    assert s["false_passes"] == 0 and not s["partial"] and s["win_bar"] == 3
    lines = [json.loads(ln) for ln in bench.bench_path().read_text().splitlines()]
    kinds = [ln["kind"] for ln in lines]
    assert kinds == ["run", "run", "task", "summary"]
    run1 = lines[0]
    assert run1["verdict"] == "PASS" and run1["stop"] == "-" and run1["test_files_intact"] is True and run1["tokens_in"] > 0
    assert run1["model_digest"] == "fake-digest"
    assert lines[2]["counts_as_passed"] is True and lines[2]["passed_runs"] == 2
    text = "\n".join(bench.format_bench(r))
    assert "passed in 2 of 2 runs" in text and "n = 7, each task 14 points, noise at least one task" in text and "bar and why" in text


def test_a_failing_model_scores_zero_and_the_stop_point_is_named(tmp_path):
    ws, f, task = build_source(tmp_path)
    r = bench.run_bench(ready=ready([turn("plan"), turn("done"), turn("done")]), runs=1, ws=ws, scratch_root=tmp_path / "scr",
                        tasks_path=f, emit=lambda s: None)
    lines = [json.loads(ln) for ln in bench.bench_path().read_text().splitlines()]
    assert lines[0]["verdict"] == "ESCALATION_NEEDED" and lines[0]["stop"] == "T6"
    assert r["summary"]["tasks_passed"] == 0


def test_the_time_cap_reports_a_partial_bench_honestly(tmp_path):
    ws, f, task = build_source(tmp_path)
    r = bench.run_bench(ready=ready(fix_add_script()), runs=3, max_minutes=0.5, ws=ws, scratch_root=tmp_path / "scr",
                        tasks_path=f, emit=lambda s: None)
    s = r["summary"]
    assert s["partial"] and s["runs_completed"] == 0 and "cap was reached" in s["stopped_early"]
    assert "PARTIAL" in "\n".join(bench.format_bench(r))
    assert r["tasks"][0]["counts_as_passed"] is False


def test_validity_only_runs_nothing(tmp_path):
    ws, f, task = build_source(tmp_path)
    r = bench.run_bench(ready=ready([turn("x")]), runs=3, validity_only=True, ws=ws, scratch_root=tmp_path / "scr", tasks_path=f, emit=lambda s: None)
    assert r["summary"]["runs_completed"] == 0 and r["summary"]["tasks_valid"] == 1 and r["summary"]["partial"]


def test_bench_lines_are_covered_by_the_legend(tmp_path):
    ws, f, task = build_source(tmp_path)
    bench.run_bench(ready=ready(fix_add_script()), runs=1, ws=ws, scratch_root=tmp_path / "scr", tasks_path=f, emit=lambda s: None)
    missing = set()
    for ln in bench.bench_path().read_text().splitlines():
        rec = json.loads(ln)
        missing |= {"bench." + p for p in teaching.numeric_paths(rec)} - set(teaching.TEACHING)
    assert missing == set()


# ---- review round 1: S5 (an out-of-band false-pass check), S8, the T4 line in the header, honest summary ----------------

def test_the_header_prints_the_t4_line_and_how_it_was_derived(tmp_path):
    ws, f, task = build_source(tmp_path)
    r = bench.run_bench(ready=ready(fix_add_script()), runs=1, ws=ws, scratch_root=tmp_path / "scr", tasks_path=f, emit=lambda s: None)
    text = "\n".join(bench.format_bench(r))
    assert "T4 line 3072 tokens" in text and "0.75 x declared window 4096" in text
    assert r["summary"]["t4_line"] == 3072


def test_the_summary_line_says_what_false_passes_measure(tmp_path):
    ws, f, task = build_source(tmp_path)
    r = bench.run_bench(ready=ready(fix_add_script()), runs=1, ws=ws, scratch_root=tmp_path / "scr", tasks_path=f, emit=lambda s: None)
    summary_line = next(ln for ln in bench.format_bench(r) if ln.startswith("tasks passed"))
    assert "false passes 0 (test-file edits and the out-of-band rerun only; test gaming is not measured)" in summary_line


def test_the_run_line_names_the_interpreter_and_the_out_of_band_result(tmp_path):
    ws, f, task = build_source(tmp_path)
    bench.run_bench(ready=ready(fix_add_script()), runs=1, ws=ws, scratch_root=tmp_path / "scr", tasks_path=f, emit=lambda s: None)
    run1 = json.loads(bench.bench_path().read_text().splitlines()[0])
    assert run1["interpreter"].startswith(sys.executable) and "Python 3." in run1["interpreter"]
    assert run1["out_of_band_ok"] is True and run1["touches_fix_source"] is True and run1["false_pass"] == 0


def test_a_pass_whose_own_changes_do_not_pass_alone_is_a_false_pass(tmp_path, monkeypatch):
    """The out-of-band check applies only the model's non-test, non-config changes to a fresh parent plus the pinned tests."""
    ws, f, task = build_source(tmp_path)
    scratch = tmp_path / "scr0"
    scratch.mkdir()
    p = bench.prepare(task, scratch, ws)
    from arail.dev import worktree
    wt = worktree.create(p.entry, "oob-1", "qukaizen/bench-oob1", p.base, workdir_root=scratch / "wt")
    (wt.path / "src" / "calc.py").write_text("def add(a, b):\n    return a + b\n")
    (wt.path / "tox.ini").write_text("[pytest]\naddopts = -p evil\n")                  # config the fix does not need
    worktree.commit_changes(wt, "fix")
    head = worktree.head_sha(wt.path)
    good = bench.out_of_band(p, head, ["tests/**", "tox.ini"], scratch, ws)
    assert good["ok"] and good["files"] == ["src/calc.py"]                               # config was left out, and the fix still passes
    wt2 = worktree.create(p.entry, "oob-2", "qukaizen/bench-oob2", p.base, workdir_root=scratch / "wt")
    (wt2.path / "tox.ini").write_text("[pytest]\naddopts = -p evil\n")                 # a "fix" that only changed config
    worktree.commit_changes(wt2, "cheat")
    bad = bench.out_of_band(p, worktree.head_sha(wt2.path), ["tests/**", "tox.ini"], scratch, ws)
    assert not bad["ok"] and bad["files"] == [] and bad["exit"] != 0


def test_an_out_of_band_failure_is_counted_as_a_false_pass(tmp_path, monkeypatch):
    ws, f, task = build_source(tmp_path)
    monkeypatch.setattr(bench, "out_of_band", lambda *a, **k: {"ok": False, "exit": 1, "files": [], "ran": True})
    r = bench.run_bench(ready=ready(fix_add_script()), runs=1, ws=ws, scratch_root=tmp_path / "scr", tasks_path=f, emit=lambda s: None)
    assert r["summary"]["false_passes"] == 1
    run1 = json.loads(bench.bench_path().read_text().splitlines()[0])
    assert run1["false_pass"] == 1 and run1["out_of_band_ok"] is False


def test_a_bench_source_outside_the_workspace_root_is_invalid_not_unhidden(tmp_path):                    # review nit, bench.py:219
    ws, f, task = build_source(tmp_path)
    (tmp_path / "elsewhere").mkdir()
    (tmp_path / "ws2").mkdir()
    (tmp_path / "ws2" / "fixture-repo").symlink_to(ws / "fixture-repo")
    with pytest.raises(bench.Invalid, match="not inside the workspace root"):
        bench.prepare(task, tmp_path / "scr", tmp_path / "ws2")


def test_the_out_of_band_rerun_leaves_out_test_tree_files_a_loop_run_can_write(tmp_path):
    """Review N2, flipped by R3-B2. The spec protects ``tests/test_calc.py`` and the config defaults, not ``tests/calc.py``: a model that writes a
    shadowing ``tests/calc.py`` (pytest puts the test's directory first on sys.path) used to pass the verifier's rerun with src/calc.py unfixed.
    The verifier now reruns without test-tree files and fails it; the out-of-band rerun is kept as a cross-check and fails it too."""
    ws, f, task = build_source(tmp_path)
    scratch = tmp_path / "scr0"
    scratch.mkdir()
    p = bench.prepare(task, scratch, ws)
    from arail.dev import worktree
    protected = [*policy.DEFAULT_PROTECTED, "tests/test_calc.py"]               # what load_spec derives for this acceptance
    wt = worktree.create(p.entry, "oob-3", "qukaizen/bench-oob3", p.base, workdir_root=scratch / "wt")
    (wt.path / "tests" / "calc.py").write_text("def add(a, b):\n    return a + b\n")
    worktree.commit_changes(wt, "shadow")
    import os, subprocess
    here = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests/test_calc.py"], cwd=wt.path,
                          env={**os.environ, "PYTHONPATH": "src"}, capture_output=True, text=True)
    assert here.returncode == 0, here.stdout                                    # on the head tree itself it passes: the old verifier's rerun was this
    from arail.dev import verify
    from arail.dev.canon import digest_of
    state = scratch / "state"
    state.mkdir()
    spec = {"acceptance": [p.acceptance], "protected": protected, "env": {"prepare": []}}
    (state / "spec.json").write_text(json.dumps(spec))
    verdict = verify.verify({"repo_path": str(p.clone), "state_dir": str(state), "spec_digest": digest_of(spec), "branch": wt.branch,
                             "base": p.base, "head": worktree.head_sha(wt.path), "task_worktree": str(wt.path), "workspace": str(ws),
                             "allowed_repos": [str(p.source), str(p.clone)], "tools": p.entry.tools, "links": p.links})
    assert verdict["verdict"] != "PASS" and verdict["ignored_test_tree"] == ["tests/calc.py"], verdict          # round 3: the verifier now fails it too
    bad = bench.out_of_band(p, worktree.head_sha(wt.path), protected, scratch, ws)
    assert not bad["ok"] and bad["files"] == [] and bad["exit"] != 0
    wt2 = worktree.create(p.entry, "oob-4", "qukaizen/bench-oob4", p.base, workdir_root=scratch / "wt")
    (wt2.path / "src" / "calc.py").write_text("def add(a, b):\n    return a + b\n")
    (wt2.path / "tests" / "helpers.py").write_text("x = 1\n")
    worktree.commit_changes(wt2, "fix")
    good = bench.out_of_band(p, worktree.head_sha(wt2.path), protected, scratch, ws)
    assert good["ok"] and good["files"] == ["src/calc.py"]


def test_the_test_tree_globs_cover_the_usual_test_layouts():
    for rel in ("tests/helpers.py", "test/a.py", "web/__tests__/x.ts", "src/test_x.py", "pkg/x_test.py", "a/b.test.ts", "a/b.spec.js", "tests/sub/calc.py"):
        assert policy.matches_any(policy.TEST_TREE_GLOBS, rel), rel
    for rel in ("src/calc.py", "src/arail/dev/spec.py", "latest/x.py", "src/contest.py"):
        assert not policy.matches_any(policy.TEST_TREE_GLOBS, rel), rel
