"""Review round 3, R3-B3, N7, N8, N10, N11: every acceptance command is RUNNER, STATIC or UNKNOWN by its argv, never by ``kind``.

An unrecognised command (``make test``, ``npm test``, a script) protects nothing, so it is a spec error unless the owner's own
``protected:`` list stands behind it; ``node --experimental-strip-types <file>`` runs a repo file, so it is a runner.
"""
from __future__ import annotations

import json

import pytest

from arail.dev import loop, policy
from arail.dev.policy import RepoEntry
from arail.dev.provider import FakeProvider, turn
from arail.dev.spec import RUNNER, STATIC, UNKNOWN, SpecError, classify, is_test_runner, load_spec
from tests.dev import helpers as H
from tests.dev.test_loop import last_version, run
from tests.dev.test_protected import PYTEST, acc_of, add_files, pytestmark_sandbox, spec_with

WIDE = [("make", "test"), ("npm", "test"), ("uv", "run", "pytest"), ("tox",), ("sh", "-c"), ("bash", "run_tests.sh"), ("python", "-m", "tox"),
        ("python", "-m", "coverage"), ("python",), ("node",), ("env",), ("pnpm", "test"), ("npx", "--yes", "vitest"), ("python", "-Im", "pytest"),
        ("python", "-Bm", "pytest")]


def wide(e):
    e.entry.commands = [*policy.DEFAULT_COMMANDS, *WIDE]


CLASSES = [
    (["python", "-m", "pytest", "-q", "t"], RUNNER), (["python3.11", "-m", "unittest"], RUNNER), (["npx", "vitest", "run", "t"], RUNNER),
    (["node", "--test", "t"], RUNNER), (["node", "--experimental-strip-types", "tests/x.test.ts"], RUNNER), (["node", "tests/x.js"], RUNNER),
    (["python", "tests/check.py"], RUNNER), (["python", "-Im", "pytest", "t"], RUNNER), (["python", "-Bm", "pytest", "t"], RUNNER),
    (["python", "-W", "error", "-m", "pytest", "t"], RUNNER), (["npx", "--yes", "vitest", "run"], RUNNER),
    (["python", "-m", "py_compile", "x.py"], STATIC), (["python", "-m", "ruff", "check", "src"], STATIC), (["node", "--check", "x.js"], STATIC),
    (["npx", "tsc", "--noEmit"], STATIC),
    (["make", "test"], UNKNOWN), (["npm", "test"], UNKNOWN), (["pnpm", "test"], UNKNOWN), (["tox"], UNKNOWN), (["python", "-m", "tox"], UNKNOWN),
    (["uv", "run", "pytest"], UNKNOWN), (["sh", "-c", "pytest"], UNKNOWN), (["bash", "run_tests.sh"], UNKNOWN), (["env", "X=1", "pytest"], UNKNOWN),
    (["python", "-m", "coverage", "run", "-m", "pytest"], UNKNOWN), (["python", "-c", "print(1)"], UNKNOWN), (["node", "-e", "1"], UNKNOWN),
    (["python", "-Im", "py_compile", "x.py"], UNKNOWN), (["python", "-m", "ruff", "format"], UNKNOWN),
]


@pytest.mark.parametrize("argv,cls", CLASSES, ids=[" ".join(c[0][:4]) for c in CLASSES])
def test_every_command_is_classified_by_its_argv(argv, cls):
    assert classify(argv) == cls


def test_joined_interpreter_flags_are_recognised_as_a_runner():                  # N8
    for argv in (["python", "-Im", "pytest", "t"], ["python", "-Bm", "pytest", "t"], ["python", "-mpytest", "t"], ["python", "-X", "dev", "-m", "unittest"]):
        assert is_test_runner(argv), argv
    assert not is_test_runner(["python", "-m", "ruff", "check"])


@pytest.mark.parametrize("kind", ["test", "lint", "build"])
@pytest.mark.parametrize("argv", [["make", "test"], ["npm", "test"], ["tox"], ["sh", "-c", "pytest"], ["uv", "run", "pytest"], ["bash", "run_tests.sh"]])
def test_an_unrecognised_command_is_a_spec_error_without_an_owner_protected_list(tmp_path, argv, kind):
    e = H.make_env(tmp_path)
    wide(e)
    with pytest.raises(SpecError) as exc:
        spec_with(e, argv, kind=kind)
    assert exc.value.field == "acceptance[0].argv" and "neither a known test runner nor a static check" in str(exc.value)
    assert "protected:" in str(exc.value)


def test_an_unrecognised_command_is_accepted_when_the_owner_lists_protected_files_and_the_record_says_so(tmp_path):
    e = H.make_env(tmp_path)
    wide(e)
    acc = acc_of(["make", "test"], "build")
    s = load_spec(H.spec_raw(acceptance=acc, protected=["tests/**"]), e.allow, now_slug="t")
    assert s.owner_declared == ["unit"] and "tests/**" in s.protected
    assert s.normalized()["owner_declared"] == ["unit"]
    plain = load_spec(H.spec_raw(), e.allow, now_slug="t")
    assert plain.owner_declared == [] and "owner_declared" not in plain.normalized()
    with pytest.raises(SpecError):                                      # a default-protected glob is not the owner's list
        load_spec(H.spec_raw(acceptance=acc, protected=["pytest.ini", "**/conftest.py"]), e.allow, now_slug="t")


def test_the_record_and_the_report_carry_owner_declared_protection(tmp_path):
    from arail.dev import record, report
    e = H.make_env(tmp_path)
    wide(e)
    acc = acc_of(["make", "test"], "build") + [{"id": "unit2", "kind": "test", "argv": PYTEST + ["tests/test_calc.py"], "env": {"PYTHONPATH": "src"}}]
    j = H.make_job(e, FakeProvider([]), spec_kw={"acceptance": acc, "protected": ["tests/**"]})
    s = j.spec
    out = loop.Outcome(verdict=loop.PASS, reason="ok", verifier={"exits": {"unit": 0, "unit2": 0}}, head="a" * 40, protected=list(s.protected))
    pinned = record.build_pinned(j, out, {"diff_digest": "d", "files": []})
    assert [a.get("protection") for a in pinned["acceptance"]] == ["owner-declared", None]
    rec = {"pinned": {**pinned, "iterations": []}, "environment": {"turns_total": 0, "wall_ms": 0, "redactions": 0, "failure_tail": ""},
           "receipt_digest": "x"}
    assert "protection: owner-declared" in "\n".join(report.format_report(rec, []))


def test_a_spec_made_only_of_static_checks_loads(tmp_path):
    e = H.make_env(tmp_path)
    acc = [{"id": "syn", "kind": "lint", "argv": ["python", "-m", "py_compile", "src/calc.py"]},
           {"id": "rf", "kind": "lint", "argv": ["python", "-m", "ruff", "check", "src"]}]
    s = load_spec(H.spec_raw(acceptance=acc), e.allow, now_slug="t")
    assert s.owner_declared == [] and sorted(s.protected) == sorted(policy.DEFAULT_PROTECTED)


@pytest.mark.parametrize("kind", ["lint", "build"])
def test_a_node_script_runner_protects_its_script_whatever_the_kind(tmp_path, kind):
    e = H.make_env(tmp_path)
    add_files(e, {"tests/check.test.ts": "process.exit(1)\n", "tests/check.mjs": "process.exit(1)\n"})
    s = spec_with(e, ["node", "--experimental-strip-types", "tests/check.test.ts"], kind=kind)
    assert "tests/check.test.ts" in s.protected
    wide(e)
    assert "tests/check.mjs" in spec_with(e, ["node", "tests/check.mjs", "extra-arg"], kind=kind).protected
    with pytest.raises(SpecError, match="names no file"):
        spec_with(e, ["node", "--experimental-strip-types", "tests/gone.ts"], kind=kind)


@pytestmark_sandbox
def test_editing_a_node_script_run_as_a_build_command_no_longer_gives_a_false_pass(tmp_path):
    """Review route 3: ``node --experimental-strip-types tests/check.mjs`` labelled ``build`` protected nothing; the model rewrote
    the script to ``process.exit(0)`` and the loop and the verifier both said PASS with the source unfixed."""
    e = H.make_env(tmp_path)
    add_files(e, {"src/add.mjs": "export const add = (a, b) => a - b\n",
                  "tests/check.mjs": "import { add } from '../src/add.mjs'\nprocess.exit(add(2, 3) === 5 ? 0 : 1)\n"})
    acc = [{"id": "chk", "kind": "build", "argv": ["node", "--experimental-strip-types", "tests/check.mjs"], "timeout_s": 60}]

    def edit(messages, tools):
        return turn(calls=[("replace_lines", {"path": "tests/check.mjs", "start": 1, "end": 2, "version": last_version(messages, "tests/check.mjs"),
                                              "new_text": "process.exit(0)"})])
    script = [turn("plan"), turn(calls=[("read_file", {"path": "tests/check.mjs"})]), edit, turn(calls=[("run_check", {"id": "chk"})])]
    j, out = run(e, FakeProvider(script), spec_kw={"acceptance": acc})
    assert out.verdict != loop.PASS, out.reason
    assert "process.exit(0)" not in (j.wt.path / "tests" / "check.mjs").read_text()


@pytest.mark.parametrize("opt", [["-o", "addopts=-p tests.plug"], ["--override-ini=addopts=-p tests.plug"], ["-o", "pythonpath=tests"],
                                 ["-o", "python_files=*.py"], ["-o", "testpaths=tests"], ["--override-ini", "python_classes=X"],
                                 ["-oaddopts=-p tests.plug"]])
def test_an_unsafe_ini_override_is_a_spec_error(tmp_path, opt):                  # N7
    e = H.make_env(tmp_path)
    with pytest.raises(SpecError) as exc:
        spec_with(e, PYTEST + opt + ["tests/test_calc.py"])
    assert exc.value.field == "acceptance[0].argv" and "protected config file" in str(exc.value)


@pytest.mark.parametrize("opt", [["-o", "cache_dir=/x"], ["--override-ini=log_level=INFO"], ["-o", "xfail_strict=true"]])
def test_a_safe_ini_override_is_accepted(tmp_path, opt):
    e = H.make_env(tmp_path)
    assert "tests/test_calc.py" in spec_with(e, PYTEST + opt + ["tests/test_calc.py"]).protected


@pytestmark_sandbox
def test_the_ini_override_plugin_route_is_closed_end_to_end(tmp_path):
    """Review N7: ``-o addopts=-p tests.plug`` with an edited ``tests/plug.py`` gave PASS through the loop and the verifier."""
    e = H.make_env(tmp_path)
    add_files(e, {"tests/__init__.py": "", "tests/plug.py": "x = 1\n"})
    acc = acc_of(PYTEST + ["-o", "addopts=-p tests.plug", "tests/test_calc.py"])
    with pytest.raises(SpecError):
        run(e, FakeProvider([turn("plan")]), spec_kw={"acceptance": acc})


def test_a_split_import_mode_value_is_not_read_as_a_target(tmp_path):            # N11
    e = H.make_env(tmp_path)
    s = spec_with(e, PYTEST + ["--import-mode", "importlib", "tests/test_calc.py"])
    assert "tests/test_calc.py" in s.protected


def test_a_target_on_the_fix_surface_draws_a_warning(tmp_path):                  # N10
    e = H.make_env(tmp_path)
    s = spec_with(e, PYTEST + ["src"])
    assert s.warnings and "protects the code you asked to change" in s.warnings[0]
    assert not spec_with(e, PYTEST + ["tests/test_calc.py"]).warnings
