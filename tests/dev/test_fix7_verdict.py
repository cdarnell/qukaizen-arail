"""Fix round 6 (QA round 2): QA2-M8, the verdict tree refuses symlinks and gitlinks, and the verifier cannot read the task's temp dir."""
from __future__ import annotations

import os
import sys

import pytest

from arail.dev import sandbox, worktree
from arail.dev.sandbox import TaskSandbox
from arail.dev.shadow import compiled_reason
from tests.dev import helpers as H
from tests.dev.test_qa_s1_round2 import _branch
from tests.dev.test_verify import request, run_verifier

needs_sandbox = pytest.mark.skipif(not sandbox.available(), reason="needs sandbox-exec")


def test_compiled_reason_names_a_symlink_and_a_gitlink_by_mode_alone():
    assert "symbolic link" in compiled_reason("src/calc.py", b"/tmp/x.py", "120000")
    assert "gitlink" in compiled_reason("vendor/p", None, "160000")
    assert compiled_reason("src/calc.py", b"def add(a, b):\n    return a + b\n", "100644") is None
    assert compiled_reason("src/calc.py", b"x = 1\n") is None                      # no mode given: the old behaviour


@needs_sandbox
def test_a_source_file_that_is_a_symlink_to_a_text_file_inside_the_tree_is_still_a_fail(tmp_path):
    e = H.make_env(tmp_path)
    wt = _branch(e, {"src/real_calc.py": "def add(a, b):\n    return a + b\n"}, links={"src/calc.py": "real_calc.py"})
    rc, v = run_verifier(tmp_path, request(e, wt))
    assert v["verdict"] == "FAIL" and any(c["path"] == "src/calc.py" and "symbolic link" in c["reason"] for c in v["compiled"]), v


@needs_sandbox
def test_a_new_symlink_to_an_outside_text_file_is_a_fail(tmp_path):
    e = H.make_env(tmp_path)
    target = tmp_path / "elsewhere.py"
    target.write_text("def add(a, b):\n    return a + b\n")
    wt = _branch(e, {}, links={"src/calc.py": str(target)})
    rc, v = run_verifier(tmp_path, request(e, wt))
    assert v["verdict"] == "FAIL" and "symbolic link" in v["reason"], v


@needs_sandbox
def test_a_gitlink_among_the_changes_is_a_fail(tmp_path):
    e = H.make_env(tmp_path)
    wt = worktree.create(e.entry, "t-gl", "qukaizen/arail-gl", e.base, workdir_root=e.ws / "wt-root")
    (wt.path / "src" / "calc.py").write_text("def add(a, b):\n    return a + b\n")
    H.git(wt.path, "add", "-A")
    H.git(wt.path, "update-index", "--add", "--cacheinfo", f"160000,{e.base},vendor/nested")
    H.git(wt.path, "commit", "-q", "-m", "gitlink")
    (wt.path / "vendor" / "nested").mkdir(parents=True, exist_ok=True)               # a checked-out gitlink is an empty directory
    assert worktree.modes(e.repo, worktree.head_sha(wt.path), ["vendor/nested"]) == {"vendor/nested": "160000"}
    rc, v = run_verifier(tmp_path, request(e, wt))
    assert v["verdict"] == "FAIL" and any("gitlink" in c["reason"] for c in v["compiled"]), v


@needs_sandbox
def test_a_deleted_symlink_is_not_refused_and_a_plain_fix_still_passes(tmp_path):
    e = H.make_env(tmp_path)
    wt = _branch(e, {"src/calc.py": "def add(a, b):\n    return a + b\n"})
    rc, v = run_verifier(tmp_path, request(e, wt))
    assert v["verdict"] == "PASS", v


def test_modes_reports_each_path_at_a_revision(tmp_path):
    e = H.make_env(tmp_path)
    assert worktree.modes(e.repo, e.base, ["src/calc.py", "missing.py"]) == {"src/calc.py": "100644"}


@needs_sandbox
def test_reset_tmp_empties_the_task_temp_dir_and_keeps_it_usable(tmp_path):
    e = H.make_env(tmp_path)
    sb = TaskSandbox(e.repo, e.ws, [], tools=e.entry.tools)
    try:
        sb.run([sys.executable, "-I", "-c", "import os; t = os.environ['TMPDIR']; os.makedirs(t + '/d/e'); open(t + '/d/e/f', 'w').write('x'); open(t + '/g', 'w').write('y')"])
        assert any(sb.tmp.iterdir())
        sb.reset_tmp()
        assert not any(sb.tmp.iterdir())
        assert "ok" in sb.run([sys.executable, "-I", "-c", "import os; open(os.environ['TMPDIR'] + '/h', 'w').write('1'); print('ok')"]).output
    finally:
        sb.close()


@needs_sandbox
def test_the_loop_empties_the_task_temp_dir_before_it_starts_the_verifier(tmp_path):
    from arail.dev import loop
    from arail.dev.provider import FakeProvider
    from tests.dev.test_loop import fix_add_script, run
    e = H.make_env(tmp_path)
    seen = {}

    def verify_fn(req, state_dir):
        seen["left"] = sorted(p.name for p in sb_ref[0].tmp.iterdir())
        return loop.default_verify(req, state_dir)
    sb_ref = []
    j = H.make_job(e, FakeProvider(fix_add_script()), verify_fn=verify_fn)
    sb_ref.append(j.sandbox)
    (j.sandbox.tmp / "left-by-the-task.txt").write_text("x")
    out = loop.Loop(j).run()
    j.sandbox.close()
    assert out.verdict == loop.PASS, out.reason
    assert seen["left"] == []
