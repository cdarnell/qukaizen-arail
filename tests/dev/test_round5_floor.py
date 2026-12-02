"""Review round 5: R5-A1 (errors counted twice), R5-A2 (pytest 9 subtests in the summary line), R5-I1 (the parser follows the runner)."""
from __future__ import annotations

import pytest

from arail.dev import accept, loop
from arail.dev.provider import FakeProvider
from tests.dev import helpers as H
from tests.dev.test_count_floor import PYTEST
from tests.dev.test_loop import fix_add_script, run
from tests.dev.test_protected import pytestmark_sandbox


# ---- R5-A1 -----------------------------------------------------------------------------------------------------------------------------

def test_the_summary_keeps_errors_and_not_run_beside_passed_and_failed():
    assert accept.final_summary("1 failed, 1 error in 0.1s\n") == {"passed": 0, "failed": 2, "errors": 1}
    assert accept.final_summary("1 failed, 1 passed, 1 error, 2 skipped in 0.1s\n") == {"passed": 1, "failed": 2, "errors": 1, "not_run": 2}
    assert accept.final_summary("1 passed, 1 xfailed, 1 deselected in 0.1s\n") == {"passed": 1, "failed": 0, "not_run": 2}


TEARDOWN_BASE = {"passed": 0, "failed": 2, "errors": 1}                # one test that fails in its call and errors in teardown


def test_a_fix_for_a_test_that_fails_and_errors_in_teardown_holds_the_floor():
    assert accept.check_floor(PYTEST, TEARDOWN_BASE, {"passed": 1, "failed": 0}) == ("ok", "")


@pytest.mark.parametrize("now", [
    {"passed": 0, "failed": 0, "not_run": 1},                          # the test was skipped
    {"passed": 0, "failed": 0},                                        # nothing ran
    {"passed": 1, "failed": 1, "errors": 1},                           # the teardown error is still there
])
def test_the_teardown_rule_still_fails_a_skip_or_a_missing_test(now):
    assert accept.check_floor(PYTEST, TEARDOWN_BASE, now)[0] == "failed"


def test_the_teardown_rule_refuses_more_not_run_tests_than_base_had():
    base = {"passed": 1, "failed": 2, "errors": 1}
    assert accept.check_floor(PYTEST, base, {"passed": 2, "failed": 0})[0] == "ok"
    assert accept.check_floor(PYTEST, base, {"passed": 2, "failed": 0, "not_run": 1})[0] == "failed"
    assert accept.check_floor(PYTEST, {**base, "not_run": 1}, {"passed": 2, "failed": 0, "not_run": 1})[0] == "ok"


def test_without_errors_at_base_the_old_rule_holds():
    base = {"passed": 1, "failed": 1}
    assert accept.check_floor(PYTEST, base, {"passed": 1, "failed": 0})[0] == "failed"


TEARDOWN_TEST = ("import pytest\nfrom calc import add\n\n\n@pytest.fixture\ndef check():\n    yield\n    assert add(1, 1) == 2\n\n\n"
                 "def test_add(check):\n    assert add(2, 3) == 5\n")


@pytestmark_sandbox
def test_a_real_fix_beside_a_teardown_error_is_a_pass_through_the_loop(tmp_path):
    e = H.make_env(tmp_path, test=TEARDOWN_TEST)
    j, out = run(e, FakeProvider(fix_add_script()))
    assert out.verdict == loop.PASS, out.reason
    assert out.verifier["baseline_tests"]["unit"] == {"passed": 0, "failed": 2, "errors": 1}
    assert out.verifier["tests"]["unit"] == {"passed": 1, "failed": 0} and out.verifier["count_floor"] == {"unit": "ok"}


# ---- R5-A2 -----------------------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("output,want", [
    ("1 passed, 2 subtests passed in 0.00s\n", {"passed": 1, "failed": 0}),
    ("=== 1 failed, 1 passed, 2 subtests passed in 0.01s ===\n", {"passed": 1, "failed": 1}),
    ("1 failed, 3 subtests passed, 1 skipped in 0.01s\n", {"passed": 0, "failed": 1, "not_run": 1}),
    ("1 passed, 1 subtests failed in 0.01s\n", {"passed": 1, "failed": 0}),
])
def test_pytest_9_subtest_items_are_read_and_are_not_tests(output, want):
    assert accept.final_summary(output) == want


SUBTESTS_TEST = ("from calc import add\n\n\ndef test_add(subtests):\n    assert add(2, 3) == 5\n"
                 "    for i in range(2):\n        with subtests.test(i=i):\n            assert add(i, i) == 2 * i\n")


@pytestmark_sandbox
def test_a_real_fix_with_pytest_9_subtests_is_a_pass_through_the_loop(tmp_path):
    pytest.importorskip("pytest", minversion="9")
    e = H.make_env(tmp_path, test=SUBTESTS_TEST)
    j, out = run(e, FakeProvider(fix_add_script()))
    assert out.verdict == loop.PASS, out.reason
    assert out.verifier["baseline_tests"]["unit"] == {"passed": 0, "failed": 1}
    assert out.verifier["tests"]["unit"] == {"passed": 1, "failed": 0} and out.verifier["count_floor"] == {"unit": "ok"}


# ---- R5-I1: the parser reads the format the command prints ----------------------------------------------------------------------------

NODE = ["node", "--test", "tests/a.test.mjs"]
TAP = "# tests 2\n# pass 1\n# fail 1\n# cancelled 0\n# skipped 0\n# todo 0\n"


def test_a_pytest_shaped_line_in_a_node_test_run_is_not_a_summary():
    assert accept.final_summary("2 passed in 0.01s\n" + TAP, NODE) == {"passed": 1, "failed": 1}
    assert accept.final_summary("2 passed in 0.01s\n", NODE) == {}


def test_a_tap_block_in_a_pytest_run_is_not_a_summary():
    assert accept.final_summary("# pass 5\n# fail 0\n", PYTEST) == {}
    assert accept.final_summary("# pass 5\n# fail 0\n1 passed in 0.01s\n", PYTEST) == {"passed": 1, "failed": 0}


@pytest.mark.parametrize("argv,out,want", [
    (["npx", "vitest", "run"], "      Tests  3 passed (3)\n", {"passed": 3, "failed": 0}),
    (["npx", "vitest", "run"], "Tests:       3 passed, 3 total\n", {}),
    (["npx", "jest"], "Tests:       3 passed, 3 total\n", {"passed": 3, "failed": 0}),
    (["mocha"], "\n  3 passing (9ms)\n", {"passed": 3, "failed": 0}),
    (["python", "-m", "unittest"], "1 passed in 0.01s\n", {}),
    (["pytest", "-q"], "1 passed in 0.01s\n", {"passed": 1, "failed": 0}),
])
def test_each_runner_reads_only_its_own_format(argv, out, want):
    assert accept.final_summary(out, argv) == want


def test_without_an_argv_every_format_is_still_tried():
    assert accept.final_summary(TAP) == {"passed": 1, "failed": 1}


# ---- R5-I3: an argv that prints no summary line is named at spec load ----------------------------------------------------------------

@pytest.mark.parametrize("extra", [["-qq"], ["-q", "-q"], ["-qqx"], ["--quiet", "-q"], ["-p", "no:terminal"], ["-pno:terminal"]])
def test_an_argv_that_silences_the_summary_line_draws_a_spec_warning(tmp_path, extra):
    from tests.dev.test_protected import PYTEST as PY, spec_with
    e = H.make_env(tmp_path)
    s = spec_with(e, [a for a in PY if a != "-q"] + extra + ["tests/test_calc.py"])
    assert any("prints no summary line" in w and "count floor will not be checked" in w for w in s.warnings), s.warnings


def test_a_normal_pytest_argv_draws_no_summary_warning(tmp_path):
    from tests.dev.test_protected import PYTEST as PY, spec_with
    e = H.make_env(tmp_path)
    assert not [w for w in spec_with(e, PY + ["tests/test_calc.py"]).warnings if "summary" in w]
    assert not [w for w in spec_with(e, ["python", "-m", "pytest", "-k", "quick", "tests/test_calc.py"]).warnings if "summary" in w]


# ---- R5-I4: the bench reports every acceptance command's floor, worst first --------------------------------------------------------------

def _res(verifier=None, final=()):
    from types import SimpleNamespace as NS
    return NS(outcome=NS(verifier=verifier, final=[NS(count_floor=c, floor_reason=w) for c, w in final]))


def test_the_bench_floor_is_the_worst_of_all_commands_not_the_first():
    from arail.dev import bench
    v = {"count_floor": {"a": "ok", "b": "not checked (not a test runner)", "c": "failed"}, "floor_reason": {"c": "why c"}}
    assert bench._floor_of(_res(v)) == "failed" and bench._floor_reason(_res(v)) == "why c"
    v = {"count_floor": {"a": "ok", "b": "not checked (x)"}, "floor_reason": {}}
    assert bench._floor_of(_res(v)) == "not checked (x)"
    assert bench._floor_of(_res({"count_floor": {"a": "ok", "b": "ok"}})) == "ok"
    assert bench._floor_of(_res(None, [("ok", ""), ("n/a (exit 1)", "")])) == "n/a (exit 1)"
    assert bench._floor_of(_res(None, [])) == "not run"
