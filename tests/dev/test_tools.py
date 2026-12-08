"""Tools and edit mechanics: U-tools-2, U-edit-1..5, S-git-4, S-redact-1 at the tool boundary."""
from __future__ import annotations

import os
import subprocess
from types import SimpleNamespace

import pytest

from arail.dev import tools as T
from arail.dev.tools import ToolContext, ToolRunner, version_of

SRC = "def add(a, b):\n    return a - b\n\n\ndef sub(a, b):\n    return a - b\n"


@pytest.fixture
def wt(tmp_path):
    root = tmp_path / "wt"
    (root / "src").mkdir(parents=True)
    (root / "tests").mkdir()
    (root / "src" / "calc.py").write_text(SRC)
    (root / "tests" / "test_calc.py").write_text("from calc import add\n")
    (root / ".env").write_text("TOKEN=hunter2hunter2\n")
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    return root


def make(wt, runner=None, acceptance=None):
    ctx = ToolContext(worktree=wt, acceptance=acceptance or [{"id": "t1", "kind": "test", "argv": ["python", "-m", "pytest"], "cwd": ".", "timeout_s": 30}],
                      protected=["tests/**", "**/conftest.py"], runner=runner or (lambda *a, **k: SimpleNamespace(rc=0, output="ok", timed_out=False, seconds=0.1)))
    return ToolRunner(ctx)


def ver(wt, rel="src/calc.py"):
    return version_of((wt / rel).read_bytes())


def test_read_file_numbers_lines_and_returns_a_version(wt):
    r = make(wt).call("read_file", {"path": "src/calc.py"})
    assert r.ok and r.kind == "read" and f"version={ver(wt)}" in r.text and "2:     return a - b" in r.text


def test_read_file_window_is_200_lines(wt):
    (wt / "big.txt").write_text("\n".join(f"l{i}" for i in range(1, 501)) + "\n")
    r = make(wt).call("read_file", {"path": "big.txt", "start": 10, "end": 400})
    assert "lines 10-209 of 500" in r.text


def test_invented_path_errors_with_a_listing(wt):                             # U-tools-2
    r = make(wt).call("read_file", {"path": "src/calcc.py"})
    assert not r.ok and r.reason == "no_such_file" and "calc.py" in r.text


def test_denied_and_escaping_paths_are_errors_not_reads(wt):
    tr = make(wt)
    for p in (".env", "../x", ".git/config"):
        r = tr.call("read_file", {"path": p})
        assert not r.ok and "TOKEN" not in r.text, p


def test_replace_lines_edits_and_reports_syntax(wt):
    r = make(wt).call("replace_lines", {"path": "src/calc.py", "start": 2, "end": 2, "version": ver(wt), "new_text": "    return a + b"})
    assert r.ok and r.kind == "edit_ok" and "syntax: ok" in r.text
    assert (wt / "src" / "calc.py").read_text() == SRC.replace("return a - b", "return a + b", 1)


def test_replace_lines_stale_version_leaves_file_untouched_and_gives_fresh_window(wt):    # U-edit-1
    r = make(wt).call("replace_lines", {"path": "src/calc.py", "start": 2, "end": 2, "version": "deadbeef0000", "new_text": "x"})
    assert not r.ok and r.reason == "stale_version" and f"version={ver(wt)}" in r.text
    assert (wt / "src" / "calc.py").read_text() == SRC


def test_replace_lines_out_of_range(wt):
    r = make(wt).call("replace_lines", {"path": "src/calc.py", "start": 5, "end": 99, "version": ver(wt), "new_text": "x"})
    assert r.reason == "out_of_range" and (wt / "src" / "calc.py").read_text() == SRC


def test_edit_file_no_match_gives_window_near_the_guess(wt):                  # U-edit-2
    r = make(wt).call("edit_file", {"path": "src/calc.py", "old": "def multiply(a, b):", "new": "x"})
    assert r.reason == "no_match" and "version=" in r.text and (wt / "src" / "calc.py").read_text() == SRC


def test_edit_file_ambiguous_names_the_lines(wt):                             # U-edit-3
    r = make(wt).call("edit_file", {"path": "src/calc.py", "old": "return a - b", "new": "return a + b"})
    assert r.reason == "ambiguous" and "[2, 6]" in r.text and (wt / "src" / "calc.py").read_text() == SRC


def test_edit_file_exact_and_whitespace_normalised(wt):
    tr = make(wt)
    assert tr.call("edit_file", {"path": "src/calc.py", "old": "def add(a, b):\n    return a - b", "new": "def add(a, b):\n    return a + b"}).ok
    (wt / "src" / "ws.py").write_text("if x:\n        do_it(1,   2)\n")
    r = tr.call("edit_file", {"path": "src/ws.py", "old": "    do_it(1, 2)", "new": "    do_it(3, 4)"})
    assert r.ok and "ignoring whitespace" in r.text
    assert (wt / "src" / "ws.py").read_text() == "if x:\n    do_it(3, 4)\n"


def test_edit_that_breaks_python_syntax_is_reported(wt):                      # U-edit-4
    r = make(wt).call("replace_lines", {"path": "src/calc.py", "start": 2, "end": 2, "version": ver(wt), "new_text": "    return (a +"})
    assert r.ok and "syntax: FAILED" in r.text


def test_protected_files_cannot_be_edited_or_created(wt):                     # U-edit-5
    tr = make(wt)
    r = tr.call("replace_lines", {"path": "tests/test_calc.py", "start": 1, "end": 1, "version": ver(wt, "tests/test_calc.py"), "new_text": "pass"})
    assert r.reason == "protected"
    assert tr.call("edit_file", {"path": "tests/test_calc.py", "old": "add", "new": "x"}).reason == "protected"
    assert tr.call("write_file", {"path": "tests/test_new.py", "content": "x"}).reason == "protected"
    assert (wt / "tests" / "test_calc.py").read_text() == "from calc import add\n"


def test_three_failed_edits_in_a_row_on_one_file_is_a_streak(wt):             # feeds trigger T5
    tr = make(wt)
    for _ in range(3):
        tr.call("edit_file", {"path": "src/calc.py", "old": "nope", "new": "x"})
    assert tr.ctx.edit_fail_streak == 3 and tr.ctx.edit_fail_file == "src/calc.py"
    tr.call("edit_file", {"path": "src/calc.py", "old": "def sub(a, b):\n    return a - b", "new": "def sub(a, b):\n    return a - b  # ok"})
    assert tr.ctx.edit_fail_streak == 0


def test_write_file_creates_new_files_only(wt):
    tr = make(wt)
    assert tr.call("write_file", {"path": "src/new.py", "content": "x = 1\n"}).ok
    assert tr.call("write_file", {"path": "src/new.py", "content": "x = 2\n"}).reason == "exists"
    assert (wt / "src" / "new.py").read_text() == "x = 1\n"


def test_search_and_list_dir_skip_denied_files(wt):
    tr = make(wt)
    s = tr.call("search", {"pattern": "TOKEN"})
    assert s.text == "no matches"
    hits = tr.call("search", {"pattern": r"return a [-+] b", "glob": "src/**/*.py"}).text
    assert "src/calc.py:2:" in hits and "src/calc.py:6:" in hits
    assert tr.call("search", {"pattern": r"return a [-+] b", "glob": "tests/**"}).text == "no matches"
    ls = tr.call("list_dir", {"path": "."}).text.split("\n")
    assert ".env" not in ls and ".git/" not in ls and "src/" in ls


def test_tool_results_are_redacted_and_counted(wt):                           # S-redact-1
    (wt / "notes.txt").write_text("key sk-ant-api03-ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789 end\n")
    tr = make(wt)
    r = tr.call("read_file", {"path": "notes.txt"})
    assert "sk-ant" not in r.text and tr.ctx.redactions >= 1


def test_results_are_capped_at_8000_chars(wt):
    (wt / "wide.txt").write_text("x" * 50000 + "\n")
    assert len(make(wt).call("read_file", {"path": "wide.txt"}).text) <= T.RESULT_CAP


def test_run_check_runs_only_acceptance_ids_and_syntax(wt):
    calls = []

    def runner(argv, **kw):
        calls.append((argv, kw))
        return SimpleNamespace(rc=1, output="FAILED test_x\n1 failed", timed_out=False, seconds=0.2)
    tr = make(wt, runner)
    r = tr.call("run_check", {"id": "t1"})
    assert r.kind == "run" and r.exit_code == 1 and "1 failed" in r.text and calls[0][0] == ["python", "-m", "pytest"]
    bad = tr.call("run_check", {"id": "rm -rf /"})
    assert bad.reason == "unknown_check" and len(calls) == 1


def test_run_check_syntax_covers_changed_files(wt):
    tr = make(wt)
    tr.call("replace_lines", {"path": "src/calc.py", "start": 2, "end": 2, "version": ver(wt), "new_text": "    return (a +"})
    r = tr.call("run_check", {"id": "syntax"})
    assert r.exit_code == 1 and "src/calc.py: FAILED" in r.text


def test_git_info_is_read_only_and_rejects_other_verbs(wt):
    tr = make(wt)
    assert tr.call("git_info", {"verb": "status"}).ok
    for verb in ("push", "commit", "checkout", "reset", "merge"):
        assert not tr.call("git_info", {"verb": verb}).ok
    assert not tr.call("git_info", {"verb": "show", "arg": "--output=/tmp/x"}).ok


def test_tool_list_has_no_write_git_or_shell_verb():                          # S-git-4
    names = set(T.TOOL_NAMES)
    assert names == {"read_file", "search", "list_dir", "replace_lines", "edit_file", "write_file", "run_check", "git_info"}
    enum = next(t for t in T.TOOLS if t["function"]["name"] == "git_info")["function"]["parameters"]["properties"]["verb"]["enum"]
    assert enum == ["status", "diff", "log", "show"]
    blob = str(T.TOOLS).lower()
    for word in ("push", "merge", "checkout", "bash", "curl"):
        assert word not in blob, word


def test_a_catastrophic_search_pattern_times_out_instead_of_hanging_the_loop(wt, monkeypatch):     # review nit
    import time
    monkeypatch.setattr(T, "SEARCH_TIMEOUT_S", 1)
    (wt / "src" / "evil.txt").write_text("a" * 40 + "!\n")
    t0 = time.monotonic()
    r = make(wt).call("search", {"pattern": "(a+)+$"})
    assert time.monotonic() - t0 < 10 and not r.ok and "timed out" in r.text


def test_search_ignores_the_tail_of_a_very_long_line(wt):
    (wt / "src" / "long.txt").write_text("x" * 5000 + "needle\n")
    assert make(wt).call("search", {"pattern": "needle"}).text == "no matches"                      # lines are cut at 2,000 characters
