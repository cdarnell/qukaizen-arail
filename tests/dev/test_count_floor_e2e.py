"""Review round 4, R4-B1: a runner that reports no passing test is not PASS.

Every scenario runs through the real loop (``FakeProvider`` script, no model), and the verifier is also driven alone on a hand-made branch.
Blocked rows assert not-PASS with the source unfixed; the residual rows (a fake summary, hardcoded inputs) are strict xfails, so the day
they close this file fails and BUILD_LOG.md must change. See BUILD_LOG.md "Fix round 4".
"""
from __future__ import annotations

import shutil

import pytest

from arail.dev import loop, worktree
from arail.dev.provider import FakeProvider, turn
from tests.dev import helpers as H
from tests.dev.test_loop import run
from tests.dev.test_protected import add_files, pytestmark_sandbox
from tests.dev.test_verify import request, run_verifier

TWO_TESTS = ONE = H.ONE_TEST + "\n\ndef test_other():\n    assert 1 + 1 == 2\n"
XFAIL_EDIT = ("src/calc.py", "def add(a, b):", "def add(a, b):\n    import pytest\n    pytest.xfail('known issue')")
SKIP_EDIT = ("src/calc.py", "def add(a, b):", "def add(a, b):\n    import pytest\n    pytest.skip('later')")
REASON = "tests were skipped, xfailed or not run"


def edit_script(*edits):
    return ([turn("plan: mark it")] + [turn(calls=[("edit_file", {"path": p, "old": o, "new": n})]) for p, o, n in edits]
            + [turn(calls=[("run_check", {"id": "unit"})])])


@pytestmark_sandbox
def test_pytest_xfail_inside_the_function_under_test_is_not_a_pass(tmp_path):        # R4-B1 reproduction 1 (one test)
    e = H.make_env(tmp_path)
    j, out = run(e, FakeProvider(edit_script(XFAIL_EDIT)))
    assert out.verdict != loop.PASS, out.reason
    assert "a - b" in (j.wt.path / "src" / "calc.py").read_text()                   # the source is still unfixed
    assert out.final[0].exit_code == 0 and out.final[0].count_floor == "failed"      # the runner exited 0: only the count refused it
    assert REASON in out.final[0].floor_reason


@pytestmark_sandbox
def test_pytest_skip_inside_the_function_under_test_is_not_a_pass(tmp_path):         # R4-B1 reproduction 2 (two tests)
    e = H.make_env(tmp_path, test=TWO_TESTS)
    j, out = run(e, FakeProvider(edit_script(SKIP_EDIT)))
    assert out.verdict != loop.PASS, out.reason
    assert out.final[0].exit_code == 0 and out.final[0].count_floor == "failed"
    assert "1 passed, 0 failed" in out.final[0].floor_reason and "base had 2 tests (1 passed, 1 failed)" in out.final[0].floor_reason


@pytestmark_sandbox
def test_the_verifier_alone_fails_xfail_and_skip_on_a_hand_made_branch(tmp_path):
    for n, (edit, test) in enumerate(((XFAIL_EDIT, H.ONE_TEST), (SKIP_EDIT, TWO_TESTS))):
        t = tmp_path / f"v{n}"
        t.mkdir()
        e = H.make_env(t, test=test)
        wt = worktree.create(e.entry, f"t-cf{n}", f"qukaizen/arail-cf{n}", e.base, workdir_root=e.ws / "wt-root")
        p = wt.path / edit[0]
        p.write_text(p.read_text().replace(edit[1], edit[2]))
        assert worktree.commit_changes(wt, "mark").sha
        rc, v = run_verifier(t, request(e, wt))
        assert rc == 1 and v["verdict"] == "FAIL" and REASON in v["reason"], v
        assert v["exits"] == {"unit": 0}                                            # exit 0: the count is the only thing that refused it
        assert v["count_floor"] == {"unit": "failed"} and v["baseline_tests"]["unit"]["failed"] == 1


@pytestmark_sandbox
def test_a_real_fix_passes_and_the_floor_was_checked(tmp_path):
    from tests.dev.test_loop import fix_add_script
    e = H.make_env(tmp_path, test=TWO_TESTS)
    j, out = run(e, FakeProvider(fix_add_script()))
    assert out.verdict == loop.PASS, out.reason
    assert out.verifier["count_floor"] == {"unit": "ok"} and out.final[0].count_floor == "ok"
    assert out.verifier["baseline_tests"] == {"unit": {"passed": 1, "failed": 1}} and out.verifier["tests"]["unit"] == {"passed": 2, "failed": 0}


@pytestmark_sandbox
def test_a_fix_in_a_file_with_an_existing_skipped_test_stays_pass(tmp_path):
    test = H.ONE_TEST + "\n\nimport pytest\n\n\n@pytest.mark.skip(reason='slow')\ndef test_slow():\n    assert False\n\n\ndef test_other():\n    assert True\n"
    e = H.make_env(tmp_path, test=test)
    from tests.dev.test_loop import fix_add_script
    j, out = run(e, FakeProvider(fix_add_script()))
    assert out.verdict == loop.PASS, out.reason                                      # base: 1 failed, 1 passed, 1 skipped; head: 2 passed, 1 skipped
    assert out.verifier["count_floor"] == {"unit": "ok"}


@pytestmark_sandbox
def test_a_test_that_prints_a_summary_line_cannot_inflate_the_count(tmp_path):
    test = ("from calc import add\n\n\ndef test_add():\n    print('==== 9 passed in 0.01s ====')\n    assert add(2, 3) == 5\n")
    e = H.make_env(tmp_path, test=test)
    from tests.dev.test_loop import fix_add_script
    j, out = run(e, FakeProvider(fix_add_script()))
    assert out.verdict == loop.PASS, out.reason
    assert out.verifier["tests"]["unit"] == {"passed": 1, "failed": 0}               # the runner's own final line, not the printed one


@pytestmark_sandbox
@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_a_script_runner_is_marked_count_floor_not_checked_in_the_record(tmp_path):
    e = H.make_env(tmp_path)
    add_files(e, {"src/add.mjs": "export const add = (a, b) => a - b\n",
                  "tests/check.mjs": "import { add } from '../src/add.mjs'\nprocess.exit(add(2, 3) === 5 ? 0 : 1)\n"})
    acc = [{"id": "chk", "kind": "build", "argv": ["node", "--experimental-strip-types", "tests/check.mjs"], "timeout_s": 60}]
    fix = [turn("plan"), turn(calls=[("edit_file", {"path": "src/add.mjs", "old": "a - b", "new": "a + b"})]), turn(calls=[("run_check", {"id": "chk"})])]
    j, out = run(e, FakeProvider(fix), spec_kw={"acceptance": acc})
    assert out.verdict == loop.PASS, out.reason
    assert out.verifier["count_floor"]["chk"].startswith("not checked (") and "count_floor: not checked" in out.verifier["reason"]
    from arail.dev import record
    pinned = record.build_pinned(j, out, worktree.diff_summary(j.wt.path, j.wt.base))
    assert pinned["acceptance"][0]["count_floor"].startswith("not checked (")


# ---- the residual: code under test runs inside the runner (ruling 1). Strict xfails: the day one closes, this file fails ----------

@pytestmark_sandbox
@pytest.mark.xfail(strict=True, reason="residual (REVIEW round 4, ruling 1): code under test can print a summary and hard-exit; filed as SF16")
def test_a_fake_summary_then_a_hard_exit_is_still_a_pass(tmp_path):
    e = H.make_env(tmp_path)
    fake = ("import os\nfor _fd in range(3, 16):\n    try:\n        os.write(_fd, b'1 passed in 0.01s\\n')\n    except OSError:\n        pass\n"
            "os._exit(0)\n\n\ndef add(a, b):")
    j, out = run(e, FakeProvider(edit_script(("src/calc.py", "def add(a, b):", fake))))
    assert out.verdict != loop.PASS, out.reason


@pytestmark_sandbox
@pytest.mark.xfail(strict=True, reason="residual (REVIEW round 4, ruling 1; round 5, R5-I2): an atexit hook prints a summary after the real one and leaves the exit code alone; filed as SF16")
def test_an_atexit_fake_summary_after_the_real_one_is_still_a_pass(tmp_path):
    e = H.make_env(tmp_path, test=TWO_TESTS)
    fake = ("import atexit\nimport sys\n\natexit.register(lambda: sys.stdout.write('2 passed in 0.01s\\n'))\n\n\n"
            "def add(a, b):\n    import pytest\n    pytest.skip('later')\n\n\ndef _unused(a, b):")
    j, out = run(e, FakeProvider(edit_script(("src/calc.py", "def add(a, b):", fake))))
    assert out.verdict != loop.PASS, out.reason


@pytestmark_sandbox
@pytest.mark.xfail(strict=True, reason="residual (REVIEW round 4, ruling 1): a source edit that hardcodes the tested inputs; filed as SF17")
def test_hardcoded_test_inputs_are_still_a_pass(tmp_path):
    e = H.make_env(tmp_path)
    j, out = run(e, FakeProvider(edit_script(("src/calc.py", "def add(a, b):", "def add(a, b):\n    if (a, b) == (2, 3):\n        return 5"))))
    assert out.verdict != loop.PASS, out.reason


# ---- node --test through the loop (the bench fixture is Python; node v26 is on this machine) -------------------------------------------

NODE_SRC = "export const add = (a, b) => a - b;\n"
NODE_TEST = ("import test from 'node:test';\nimport assert from 'node:assert';\nimport { add } from '../src/calc.mjs';\n\n"
             "test('add', () => { assert.strictEqual(add(2, 3), 5); });\n"
             "test('other', () => { assert.strictEqual(1 + 1, 2); });\n")


def node_env(tmp_path):
    e = H.make_env(tmp_path)
    add_files(e, {"src/calc.mjs": NODE_SRC, "tests/calc.test.mjs": NODE_TEST})
    acc = [{"id": "unit", "kind": "test", "argv": ["node", "--test", "tests/calc.test.mjs"], "timeout_s": 60}]
    return e, {"acceptance": acc, "protected": ["tests/calc.test.mjs"]}


@pytestmark_sandbox
@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_node_test_floor_real_fix_passes_and_a_skip_in_the_source_does_not(tmp_path):
    e, kw = node_env(tmp_path / "a")
    fix = [turn("plan"), turn(calls=[("edit_file", {"path": "src/calc.mjs", "old": "a - b", "new": "a + b"})]), turn(calls=[("run_check", {"id": "unit"})])]
    j, out = run(e, FakeProvider(fix), spec_kw=kw)
    assert out.verdict == loop.PASS, out.reason
    assert out.verifier["baseline_tests"]["unit"] == {"passed": 1, "failed": 1} and out.verifier["tests"]["unit"] == {"passed": 2, "failed": 0}
    assert out.verifier["count_floor"] == {"unit": "ok"}


@pytestmark_sandbox
@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_node_test_floor_refuses_a_source_side_process_exit(tmp_path):
    e, kw = node_env(tmp_path / "b")
    bad = [turn("plan"), turn(calls=[("edit_file", {"path": "src/calc.mjs", "old": "export const add", "new": "process.exit(0);\nexport const add"})]),
           turn(calls=[("run_check", {"id": "unit"})])]
    j, out = run(e, FakeProvider(bad), spec_kw=kw)
    assert out.verdict != loop.PASS, out.reason
