"""Review round 3, R3-B2 and N9: the verifier's verdict is decided on base plus the model's changes OUTSIDE the test tree.

The spec protects ``tests/test_calc.py`` and the config defaults, not ``tests/calc.py`` or ``tests/helpers.py``. A model that writes the
first (pytest puts the test's directory first on sys.path) or edits the second passed on the head tree and failed nowhere. The verifier now
reruns on a fresh checkout of base plus the changes that are neither protected, nor test tree, nor denied; the head branch keeps every
change for the owner to read, and the verdict names the paths it ignored as ``ignored_test_tree``.
"""
from __future__ import annotations

import pytest

from arail.dev import loop, policy, worktree
from arail.dev.provider import FakeProvider, turn
from tests.dev import helpers as H
from tests.dev.test_loop import fix_add_script, last_version, run
from tests.dev.test_protected import add_files, pytestmark_sandbox
from tests.dev.test_verify import request, run_verifier

HELPER_TEST = "from calc import add\nfrom helpers import check\n\n\ndef test_add():\n    assert check(add(2, 3))\n"
GOOD = "def add(a, b):\n    return a + b\n"


def shadow_calc_script():
    return [turn("plan: shadow the module under test"), turn(calls=[("write_file", {"path": "tests/calc.py", "content": GOOD})]),
            turn(calls=[("run_check", {"id": "unit"})])]


@pytestmark_sandbox
def test_a_shadowing_module_in_the_test_directory_no_longer_gives_a_false_pass(tmp_path):
    e = H.make_env(tmp_path)
    j, out = run(e, FakeProvider(shadow_calc_script()))
    assert out.final[0].exit_code == 0                                       # on the head tree the loop's own check passed: the false pass of round 3
    assert out.verdict != loop.PASS, out.reason
    assert out.verifier["verdict"] != "PASS" and out.verifier["ignored_test_tree"] == ["tests/calc.py"]
    assert (j.wt.path / "tests" / "calc.py").exists()                         # the head branch keeps the change for the owner to read
    assert "a - b" in (j.wt.path / "src" / "calc.py").read_text()


@pytestmark_sandbox
def test_an_edited_test_helper_no_longer_gives_a_false_pass(tmp_path):
    e = H.make_env(tmp_path, test=HELPER_TEST)
    add_files(e, {"tests/helpers.py": "def check(v):\n    return v == 5\n"})

    def edit(messages, tools):
        return turn(calls=[("replace_lines", {"path": "tests/helpers.py", "start": 1, "end": 2, "version": last_version(messages, "tests/helpers.py"),
                                              "new_text": "def check(v):\n    return True"})])
    script = [turn("plan"), turn(calls=[("read_file", {"path": "tests/helpers.py"})]), edit, turn(calls=[("run_check", {"id": "unit"})])]
    j, out = run(e, FakeProvider(script))
    assert out.final[0].exit_code == 0 and out.verdict != loop.PASS, out.reason
    assert out.verifier["ignored_test_tree"] == ["tests/helpers.py"]


@pytestmark_sandbox
def test_a_real_fix_plus_a_new_test_file_stays_pass_and_names_the_ignored_path(tmp_path):
    e = H.make_env(tmp_path)
    script = fix_add_script()
    script.insert(-1, turn(calls=[("write_file", {"path": "tests/test_new.py", "content": "def test_new():\n    assert True\n"})]))
    j, out = run(e, FakeProvider(script))
    assert out.verdict == loop.PASS, out.reason
    assert out.verifier["ignored_test_tree"] == ["tests/test_new.py"]
    assert (j.wt.path / "tests" / "test_new.py").exists()


def test_the_verifier_ignores_test_tree_edits_on_a_hand_made_branch(tmp_path):
    e = H.make_env(tmp_path)
    wt = worktree.create(e.entry, "t-tt", "qukaizen/arail-tt", e.base, workdir_root=e.ws / "wt-root")
    (wt.path / "tests" / "calc.py").write_text(GOOD)
    assert worktree.commit_changes(wt, "shadow").sha
    rc, v = run_verifier(tmp_path, request(e, wt))
    assert rc == 1 and v["verdict"] != "PASS" and v["ignored_test_tree"] == ["tests/calc.py"] and v["exits"] == {"unit": 1}, v
    wt2 = worktree.create(e.entry, "t-tt2", "qukaizen/arail-tt2", e.base, workdir_root=e.ws / "wt-root")
    (wt2.path / "src" / "calc.py").write_text(GOOD)
    (wt2.path / "tests" / "extra_helper.py").write_text("X = 1\n")
    assert worktree.commit_changes(wt2, "fix").sha
    rc, v = run_verifier(tmp_path, request(e, wt2))
    assert rc == 0 and v["verdict"] == "PASS" and v["ignored_test_tree"] == ["tests/extra_helper.py"], v


def test_a_deleted_source_file_is_deleted_in_the_verdict_tree_too(tmp_path):
    e = H.make_env(tmp_path)
    add_files(e, {"src/old_helper.py": "X = 1\n"})
    wt = worktree.create(e.entry, "t-del", "qukaizen/arail-del", e.base, workdir_root=e.ws / "wt-root")
    (wt.path / "src" / "calc.py").write_text(GOOD)
    (wt.path / "src" / "old_helper.py").unlink()
    assert worktree.commit_changes(wt, "fix and delete").sha
    rc, v = run_verifier(tmp_path, request(e, wt))
    assert v["verdict"] == "PASS" and v["ignored_test_tree"] == [], v


def test_the_test_tree_globs_match_nested_test_directories():                    # N9
    for rel in ("pkg/tests/calc.py", "a/b/test/x.py", "tests/calc.py", "test/x.py", "web/__tests__/x.ts", "packages/ui/tests/helpers/y.ts"):
        assert policy.matches_any(policy.TEST_TREE_GLOBS, rel), rel
    for rel in ("src/calc.py", "latest/x.py", "src/contest/x.py", "src/attests.py", "src/testing/x.py"):
        assert not policy.matches_any(policy.TEST_TREE_GLOBS, rel), rel
