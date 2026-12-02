"""Review round 4, R4-B1: the summary parser and the floor rule, without a sandbox (the end-to-end rows are in test_count_floor_e2e.py)."""
from __future__ import annotations

import pytest

from arail.dev import accept

PYTEST = ["python", "-m", "pytest", "-q", "tests/test_calc.py"]


@pytest.mark.parametrize("output,want", [
    ("....\n4 passed in 0.02s\n", {"passed": 4, "failed": 0}),
    ("==== 1 failed, 2 passed in 0.10s ====\n", {"passed": 2, "failed": 1}),
    ("1 failed, 2 passed, 1 skipped, 3 warnings in 0.10s\n", {"passed": 2, "failed": 1, "not_run": 1}),
    ("1 passed, 2 skipped in 0.01s\n", {"passed": 1, "failed": 0, "not_run": 2}),
    ("1 xfailed in 0.01s\n", {"passed": 0, "failed": 0, "not_run": 1}),
    ("1 xpassed, 1 xfailed, 2 deselected in 0.01s\n", {"passed": 0, "failed": 0, "not_run": 4}),
    ("2 passed, 1 error in 0.30s\n", {"passed": 2, "failed": 1, "errors": 1}),
    ("1 failed, 1 error in 0.30s\n", {"passed": 0, "failed": 2, "errors": 1}),
    ("3 passed in 1.20s (0:00:01)\n", {"passed": 3, "failed": 0}),
    ("no tests ran in 0.01s\n", {"passed": 0, "failed": 0}),
    ("\x1b[32m4 passed\x1b[0m in 0.02s\n", {"passed": 4, "failed": 0}),
])
def test_pytest_final_summary(output, want):
    assert accept.final_summary(output) == want


def test_only_the_final_summary_line_counts_not_captured_output():
    out = "..\n==== 9 passed in 0.01s ====\n.F\n1 failed, 1 passed in 0.02s\n"
    assert accept.final_summary(out) == {"passed": 1, "failed": 1}
    assert accept.final_summary("tests/test_x.py::test_5_passed FAILED\n1 failed in 0.02s\n") == {"passed": 0, "failed": 1}


def test_a_summary_like_line_in_the_middle_of_a_test_name_or_log_is_not_a_summary():
    assert accept.final_summary("log: 5 passed in the end\nsomething 3 failed to start\n") == {}


TAP = ("TAP version 13\n# Subtest: add\nok 1 - add\n  ---\n  duration_ms: 0.5\n  ...\n1..2\n# tests 2\n# suites 0\n# pass 1\n"
       "# fail 1\n# cancelled 0\n# skipped 0\n# todo 0\n# duration_ms 41.2\n")
SPEC = "✔ add (0.5ms)\n✖ other (0.2ms)\nℹ tests 2\nℹ suites 0\nℹ pass 1\nℹ fail 1\nℹ cancelled 0\nℹ skipped 0\nℹ todo 0\n"


@pytest.mark.parametrize("output,want", [
    (TAP, {"passed": 1, "failed": 1}),
    (SPEC, {"passed": 1, "failed": 1}),
    (TAP.replace("# cancelled 0", "# cancelled 2"), {"passed": 1, "failed": 3}),
    ("# pass 7\n# fail 0\n# skipped 3\n", {"passed": 7, "failed": 0}),
])
def test_node_test_summary(output, want):
    assert accept.final_summary(output) == want


def test_node_test_without_the_pass_and_fail_pair_is_no_summary():
    assert accept.final_summary("# tests 2\n# skipped 2\n") == {}


@pytest.mark.parametrize("output,want", [
    (" Test Files  1 failed (1)\n      Tests  1 failed | 2 passed | 1 skipped (4)\n", {"passed": 2, "failed": 1}),
    ("      Tests  3 passed (3)\n", {"passed": 3, "failed": 0}),
    ("      Tests  2 skipped (2)\n", {"passed": 0, "failed": 0}),
    ("Tests:       1 failed, 2 passed, 3 total\n", {"passed": 2, "failed": 1}),
    ("Tests:       2 skipped, 3 total\n", {"passed": 0, "failed": 0}),
    ("\n  3 passing (9ms)\n  1 pending\n  1 failing\n", {"passed": 3, "failed": 1}),
    ("\n  3 passing (9ms)\n", {"passed": 3, "failed": 0}),
])
def test_vitest_jest_and_mocha_summaries(output, want):
    assert accept.final_summary(output) == want


def test_unittest_prints_no_line_this_harness_reads():
    assert accept.final_summary("Ran 3 tests in 0.001s\n\nOK (skipped=1)\n") == {}


# ---- the rule -----------------------------------------------------------------------------------------------------------------------

BASE = {"passed": 1, "failed": 1}


def test_the_floor_holds_for_a_fix_and_for_extra_tests():
    assert accept.check_floor(PYTEST, BASE, {"passed": 2, "failed": 0}) == ("ok", "")
    assert accept.check_floor(PYTEST, BASE, {"passed": 5, "failed": 0}) == ("ok", "")


@pytest.mark.parametrize("now", [{"passed": 1, "failed": 0}, {"passed": 0, "failed": 0}, {"passed": 2, "failed": 1}, None])
def test_the_floor_fails_below_the_base_count_or_with_a_failure_or_with_no_summary(now):
    status, why = accept.check_floor(PYTEST, BASE, now)
    assert status == "failed" and "tests were skipped, xfailed or not run" in why and "base had 2 tests (1 passed, 1 failed)" in why


def test_the_failure_sentence_is_the_ruled_one():
    _, why = accept.check_floor(PYTEST, BASE, {"passed": 1, "failed": 0})
    assert why == ("the runner reported 1 passed, 0 failed; base had 2 tests (1 passed, 1 failed): "
                   "tests were skipped, xfailed or not run")


def test_no_baseline_summary_or_not_a_runner_is_not_checked_with_the_reason():
    s, _ = accept.check_floor(PYTEST, None, {"passed": 1, "failed": 0})
    assert s.startswith("not checked (") and "base run printed no summary" in s
    s, _ = accept.check_floor(["node", "tests/check.mjs"], BASE, {"passed": 1, "failed": 0})
    assert s.startswith("not checked (") and "not a test runner" in s
    s, _ = accept.check_floor(["python", "-m", "py_compile", "src/calc.py"], None, None)
    assert s.startswith("not checked (")


def test_node_test_and_vitest_are_in_scope():
    assert accept.check_floor(["node", "--test", "tests/a.test.mjs"], BASE, {"passed": 1, "failed": 0})[0] == "failed"
    assert accept.check_floor(["npx", "vitest", "run"], BASE, {"passed": 2, "failed": 0})[0] == "ok"


def test_a_result_below_the_floor_is_not_accepted_and_its_tail_carries_the_sentence():
    r = accept.AcceptanceResult("unit", 0, False, 0.1, "1 passed, 1 skipped in 0.1s", "d", {"passed": 1, "failed": 0})
    assert accept.accepted(r)                                     # before the floor is applied
    accept.apply_floor([{"id": "unit", "argv": PYTEST}], {"unit": BASE}, [r])
    assert r.count_floor == "failed" and not accept.accepted(r) and not accept.all_accepted([r])
    assert "exit code 0 but the runner reported 1 passed, 0 failed" in accept.failure_tail([r])
    assert accept.failing_metric([r]) == ("commands_failed", 1)


# ---- review R5-A3: a non-zero exit is n/a, never a floor failure ---------------------------------------------------------------------

def test_a_non_zero_exit_reads_n_a_with_no_sentence():
    assert accept.check_floor(PYTEST, BASE, {"passed": 1, "failed": 1}, 1) == ("n/a (exit 1)", "")
    assert accept.check_floor(PYTEST, BASE, None, 2) == ("n/a (exit 2)", "")
    assert accept.check_floor(PYTEST, BASE, {"passed": 1, "failed": 0}, 0)[0] == "failed"          # exit 0 below the floor still fails


def test_a_failing_result_carries_n_a_not_the_skipped_sentence():
    r = accept.AcceptanceResult("unit", 1, False, 0.1, "1 failed, 1 passed in 0.1s", "d", {"passed": 1, "failed": 1})
    accept.apply_floor([{"id": "unit", "argv": PYTEST}], {"unit": BASE}, [r])
    assert r.count_floor == "n/a (exit 1)" and r.floor_reason == "" and not accept.accepted(r)
    assert "tests were skipped" not in accept.failure_tail([r])
