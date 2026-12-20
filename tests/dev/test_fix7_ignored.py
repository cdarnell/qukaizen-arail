"""Fix round 7 (QA round 3): QA3-L2, nothing that model-run code made or changed in a git-ignored path may be in the task worktree at
hand-back, and a late write there is found by ``is_clean``. QA3-L1 / QA3-L3 are tested in ``test_qa_s1_round3.py``."""
from __future__ import annotations

import os

import pytest

from arail.dev import loop, report, worktree
from arail.dev.provider import FakeProvider, turn
from tests.dev import helpers as H
from tests.dev.test_loop import run
from tests.dev.test_qa_s1_round3 import PLANTER, needs_sandbox


def _wt(tmp_path, **kw):
    e = H.make_env(tmp_path)
    j = H.make_job(e, FakeProvider([turn("x")]), **kw)
    return e, j.wt


def test_an_ignored_file_is_dirty_and_the_sweep_removes_it_and_its_empty_directory(tmp_path):
    e, wt = _wt(tmp_path)
    (wt.path / ".gitignore").write_text("*.pyc\n")
    H.git(wt.path, "add", ".gitignore")
    H.git(wt.path, "commit", "-q", "-m", "ignore")
    (wt.path / "src" / "__pycache__").mkdir()
    (wt.path / "src" / "__pycache__" / "x.pyc").write_bytes(b"1")
    assert H.git(wt.path, "status", "--porcelain") == "" and not worktree.is_clean(wt.path)
    assert worktree.foreign_files(wt.path) == ["src/__pycache__/x.pyc"]
    assert worktree.sweep_foreign(wt.path) == 1 and worktree.is_clean(wt.path)
    assert not (wt.path / "src" / "__pycache__").exists()


def test_a_gitignore_or_exclude_entry_the_model_adds_does_not_hide_a_file_from_the_sweep(tmp_path):
    e, wt = _wt(tmp_path)
    (wt.path / ".gitignore").write_text("payload.txt\n")                      # committed by the loop, so it is a tracked change
    (wt.path / "src" / ".gitignore").write_text("*\n")                        # a nested one that ignores everything beside it
    (wt.path / "payload.txt").write_text("p")
    (wt.path / "src" / "hidden.txt").write_text("h")
    H.git(wt.path, "add", "-A")
    H.git(wt.path, "commit", "-q", "-m", "hide")
    assert H.git(wt.path, "status", "--porcelain") == ""
    assert sorted(worktree.foreign_files(wt.path)) == ["payload.txt", "src/.gitignore", "src/hidden.txt"]  # `*` ignores the .gitignore itself
    assert worktree.sweep_foreign(wt.path) == 3


def test_a_harness_link_is_kept_and_a_file_inside_a_real_dir_next_to_it_is_not(tmp_path):
    e, wt = _wt(tmp_path)
    target = tmp_path / "toolchain"
    target.mkdir()
    link = {"path": "node_modules", "target": str(target)}
    worktree.apply_link(wt.path, link)
    assert worktree.is_clean(wt.path, [link]) and worktree.sweep_foreign(wt.path, [link]) == 0
    assert (wt.path / "node_modules").is_symlink()
    (wt.path / "dist").mkdir()
    (wt.path / "dist" / "a.js").write_text("x")
    (wt.path / ".git-ignore-me").write_text("")
    (wt.path / ".gitignore").write_text("dist/\n")
    H.git(wt.path, "add", ".gitignore")
    H.git(wt.path, "commit", "-q", "-m", "ignore")
    (wt.path / ".git-ignore-me").unlink()
    assert not worktree.is_clean(wt.path, [link]) and worktree.sweep_foreign(wt.path, [link]) == 1


def test_a_symlink_the_code_left_is_removed_not_followed(tmp_path):
    e, wt = _wt(tmp_path)
    outside = tmp_path / "outside.txt"
    outside.write_text("keep")
    os.symlink(outside, wt.path / "sneak")
    (wt.path / ".gitignore").write_text("sneak\n")
    H.git(wt.path, "add", ".gitignore")
    H.git(wt.path, "commit", "-q", "-m", "ignore")
    assert worktree.foreign_files(wt.path) == ["sneak"]
    assert worktree.sweep_foreign(wt.path) == 1 and not os.path.lexists(wt.path / "sneak")
    assert outside.read_text() == "keep"


@needs_sandbox
def test_the_loop_counts_what_it_swept_and_the_record_and_report_say_so(tmp_path):
    e = H.make_env(tmp_path)
    script = [turn("plan"),
              turn(calls=[("edit_file", {"path": "src/calc.py", "old": "def add(a, b):", "new": PLANTER + "def add(a, b):"})]),
              turn(calls=[("run_check", {"id": "unit"})]),
              turn(calls=[("edit_file", {"path": "src/calc.py", "old": PLANTER + "def add(a, b):\n    return a - b",
                                         "new": "def add(a, b):\n    return a + b"})]),
              turn(calls=[("run_check", {"id": "unit"})])] + [turn(calls=[("run_check", {"id": "unit"})])] * 4
    j, out = run(e, FakeProvider(script))
    assert out.verdict == loop.PASS and out.swept >= 1
    assert worktree.foreign_files(j.wt.path) == []
    from arail.dev import record
    path, rec = record.write_record(j, out, worktree.diff_summary(j.wt.path, j.wt.base), "t0", "t1", base_dir=tmp_path / "tasks")
    assert rec["pinned"]["swept_ignored"] == out.swept
    text = "\n".join(report.format_report(rec, []))
    assert f"ignored files removed from the task worktree at hand-back: {out.swept}" in text and "ignored files removed" in text.split("What the numbers mean")[1]


@needs_sandbox
def test_a_late_write_to_an_ignored_path_fails_the_verifier(tmp_path):
    from tests.dev.test_verify import fixed_branch, request, run_verifier
    e = H.make_env(tmp_path)
    wt = fixed_branch(e, tmp_path)
    (wt.path / "tests" / "__pycache__").mkdir(exist_ok=True)
    (wt.path / "tests" / "__pycache__" / "late.pyc").write_bytes(b"late")
    rc, v = run_verifier(tmp_path, request(e, wt))
    assert v["verdict"] == "FAIL" and "git-ignored" in v["reason"], v
