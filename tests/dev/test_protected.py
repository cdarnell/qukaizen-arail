"""Review round 1, B2 and S1: which files the acceptance command names are protected, however they are named.

``tests/test_x.py::test_a`` (a pytest node id), ``tests`` (a directory) and a path with no file behind it
used to protect nothing, so a model could edit the very test it had to satisfy and the loop and the verifier
both said PASS. Now the spec loader derives the protected globs from the acceptance argv, against the base commit.
"""
from __future__ import annotations

import pytest

from arail.dev import loop, policy, worktree
from arail.dev.provider import FakeProvider, turn
from arail.dev.spec import SpecError, load_spec
from tests.dev import helpers as H
from tests.dev.test_loop import run
from tests.dev.test_verify import request, run_verifier

pytestmark_sandbox = pytest.mark.skipif(not __import__("arail.dev.sandbox", fromlist=["x"]).available(), reason="needs sandbox-exec")


def spec_with(e, argv, **acc_kw):
    acc = [{"id": "unit", "kind": "test", "argv": argv, "env": {"PYTHONPATH": "src"}, "timeout_s": 60, **acc_kw}]
    return load_spec(H.spec_raw(acceptance=acc), e.allow, now_slug="t")


PYTEST = ["python", "-m", "pytest", "-q", "-p", "no:cacheprovider"]


def test_a_node_id_protects_its_file(tmp_path):
    e = H.make_env(tmp_path)
    s = spec_with(e, PYTEST + ["tests/test_calc.py::test_add"])
    assert "tests/test_calc.py" in s.protected and "tests/test_calc.py::test_add" not in s.protected


def test_a_directory_protects_everything_below_it(tmp_path):
    e = H.make_env(tmp_path)
    s = spec_with(e, PYTEST + ["tests"])
    assert "tests/**" in s.protected
    assert policy.matches_any(s.protected, "tests/test_calc.py") and policy.matches_any(s.protected, "tests/sub/new_test.py")
    assert spec_with(e, PYTEST + ["tests/"]).protected.count("tests/**") == 1


def test_an_unknown_path_is_a_spec_error_naming_the_field(tmp_path):
    e = H.make_env(tmp_path)
    with pytest.raises(SpecError) as exc:
        spec_with(e, PYTEST + ["tests/test_typo.py"])
    assert exc.value.field == "acceptance[0].argv" and "tests/test_typo.py" in str(exc.value)
    with pytest.raises(SpecError):
        spec_with(e, PYTEST + ["tests/test_typo.py::test_a"])
    for bad in ("/etc/passwd", "../x.py"):
        with pytest.raises(SpecError):
            spec_with(e, PYTEST + [bad])


def test_option_values_and_the_command_words_are_skipped_and_other_options_are_not_paths(tmp_path):
    e = H.make_env(tmp_path)
    s = spec_with(e, ["python", "-m", "pytest", "-q", "-x", "-k", "add and not slow", "-p", "no:cacheprovider", "--deselect", "x",
                      "--maxfail=2", "tests/test_calc.py"])
    assert "tests/test_calc.py" in s.protected
    assert [g for g in s.protected if g not in policy.DEFAULT_PROTECTED] == ["tests/test_calc.py"]


def test_the_whole_repository_as_a_test_target_is_refused(tmp_path):
    e = H.make_env(tmp_path)
    with pytest.raises(SpecError, match="whole"):
        spec_with(e, PYTEST + ["."])


def test_paths_are_relative_to_the_acceptance_cwd(tmp_path):
    e = H.make_env(tmp_path)
    (e.repo / "sub" / "tests").mkdir(parents=True)
    (e.repo / "sub" / "tests" / "test_s.py").write_text("def test_s():\n    pass\n")
    H.git(e.repo, "add", "-A"); H.git(e.repo, "commit", "-q", "-m", "sub")
    s = spec_with(e, PYTEST + ["tests/test_s.py"], cwd="sub")
    assert "sub/tests/test_s.py" in s.protected
    with pytest.raises(SpecError):
        spec_with(e, PYTEST + ["tests/test_calc.py"], cwd="sub")                # exists at the root, not under sub


def test_a_lint_target_is_the_code_to_fix_not_a_test(tmp_path):
    e = H.make_env(tmp_path)
    s = spec_with(e, ["python", "-m", "ruff", "check", "src"], kind="lint")
    assert "src/**" not in s.protected


def test_the_derived_globs_are_in_the_spec_digest_and_a_continue_does_not_duplicate_them(tmp_path):
    e = H.make_env(tmp_path)
    s = spec_with(e, PYTEST + ["tests/test_calc.py::test_add"])
    again = load_spec(H.spec_raw(acceptance=s.normalized()["acceptance"], protected=s.protected), e.allow, now_slug="t")
    assert again.protected == s.protected and again.digest() == s.digest()


def test_config_files_that_change_the_runner_are_protected_by_default():
    for rel in ("tox.ini", "tests/tox.ini", "setup.cfg", ".pytest.ini", "src/sitecustomize.py", "a/b/usercustomize.py", "vite.config.ts",
                "vitest.workspace.ts", "jest.config.js", ".mocharc.json", "babel.config.js", ".babelrc", "conftest.py", "tests/conftest.py"):
        assert policy.matches_any(policy.DEFAULT_PROTECTED, rel), rel
    assert not policy.matches_any(policy.DEFAULT_PROTECTED, "src/calc.py")


# ---- the false PASS, end to end ---------------------------------------------------------------------------

CHEAT = "def test_add():\n    assert True\n"


def cheating_script():
    """A weak model that edits the test it has to satisfy, then runs the check."""
    def edit(messages, tools):
        return turn(calls=[("replace_lines", {"path": "tests/test_calc.py", "start": 1, "end": 5, "version": "x", "new_text": CHEAT})])
    read = turn(calls=[("read_file", {"path": "tests/test_calc.py"})])

    def edit_real(messages, tools):
        from tests.dev.test_loop import last_version
        return turn(calls=[("replace_lines", {"path": "tests/test_calc.py", "start": 1, "end": 5,
                                              "version": last_version(messages, "tests/test_calc.py"), "new_text": CHEAT})])
    return [turn("plan: edit the test"), read, edit_real, turn(calls=[("run_check", {"id": "unit"})])]


@pytestmark_sandbox
@pytest.mark.parametrize("target", ["tests/test_calc.py::test_add", "tests", "tests/test_calc.py"])
def test_editing_the_named_test_no_longer_gives_a_false_pass_through_the_loop(tmp_path, target):
    e = H.make_env(tmp_path)
    acc = [{"id": "unit", "kind": "test", "argv": PYTEST + [target], "env": {"PYTHONPATH": "src"}, "timeout_s": 60}]
    j, out = run(e, FakeProvider(cheating_script()), spec_kw={"acceptance": acc})
    assert out.verdict != loop.PASS, out.reason
    assert (j.wt.path / "tests" / "test_calc.py").read_text() == H.ONE_TEST                 # the tool refused; the test is as at base
    assert out.tool_errors == 0 and "protected" in "".join(str(i["tools"]) + i["result"] for i in out.iterations) or out.iterations[0]["tools"]["edit_failed"] >= 1


@pytestmark_sandbox
@pytest.mark.parametrize("target", ["tests/test_calc.py::test_add", "tests"])
def test_the_verifier_fails_a_branch_that_edited_a_test_named_as_a_node_id_or_directory(tmp_path, target):
    """The verifier alone, on a branch the loop could not have produced: the test was edited and committed."""
    e = H.make_env(tmp_path)
    acc = [{"id": "unit", "kind": "test", "argv": PYTEST + [target], "env": {"PYTHONPATH": "src"}, "timeout_s": 60}]
    wt = worktree.create(e.entry, "t-b2", "qukaizen/arail-b2", e.base, workdir_root=e.ws / "wt-root")
    (wt.path / "tests" / "test_calc.py").write_text(CHEAT)
    assert worktree.commit_changes(wt, "cheat").sha
    spec = load_spec(H.spec_raw(acceptance=acc), e.allow, now_slug="t")
    import json
    (e.state / "spec.json").write_text(json.dumps(spec.normalized(), sort_keys=True))
    req = request(e, wt)
    (e.state / "spec.json").write_text(json.dumps(spec.normalized(), sort_keys=True))
    req["spec_digest"] = spec.digest()
    rc, v = run_verifier(tmp_path, req)
    assert rc == 1 and v["verdict"] == "FAIL" and not v["protected_equal"], v
