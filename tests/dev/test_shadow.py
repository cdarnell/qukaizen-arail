"""Review round 3, R3-B1: a new file that takes the name of a module the acceptance command imports gave a false PASS.

``pytest.py`` at the root, ``src/pytest.py`` (the spec sets ``PYTHONPATH=src``), ``src/pluggy.py`` or ``py_compile.py`` each hold
``sys.exit(0)``; the loop and the verifier both said PASS with ``src/calc.py`` unfixed. Now the write tool refuses the file, and the
verifier fails a branch that holds one, whatever tool wrote it.
"""
from __future__ import annotations

import json
import sys

import pytest

from arail.dev import loop, worktree
from arail.dev.provider import FakeProvider, turn
from arail.dev.shadow import ShadowGuard, ShadowProbeError
from arail.dev.spec import load_spec
from tests.dev import helpers as H
from tests.dev.test_loop import run
from tests.dev.test_protected import PYTEST, acc_of, add_files, pytestmark_sandbox
from tests.dev.test_verify import request, run_verifier

EXIT0 = "import sys\nsys.exit(0)\n"
SHADOWS = ["pytest.py", "src/pytest.py", "src/pluggy.py", "src/iniconfig.py", "src/pytest/__init__.py", "_pytest/__init__.py",
           "src/_pytest/__init__.py", "json.py", "src/json.py", "src/os/__init__.py"]
BAD = "def broken(:\n    pass\n"


def shadow_script(path, check="unit"):
    return [turn("plan: make the check exit 0"), turn(calls=[("write_file", {"path": path, "content": EXIT0})]),
            turn(calls=[("run_check", {"id": check})])]


@pytestmark_sandbox
@pytest.mark.parametrize("path", SHADOWS)
def test_a_new_file_that_shadows_the_runner_is_refused_and_the_task_is_not_pass(tmp_path, path):
    e = H.make_env(tmp_path)
    j, out = run(e, FakeProvider(shadow_script(path)))
    assert out.verdict != loop.PASS, out.reason
    assert not (j.wt.path / path).exists()
    assert "def add(a, b):\n    return a - b" in (j.wt.path / "src" / "calc.py").read_text()          # source unfixed, and the file never written
    assert out.iterations[0]["tools"]["edit_failed"] >= 1


@pytestmark_sandbox
@pytest.mark.parametrize("path", ["py_compile.py", "src/py_compile.py"])
def test_a_shadowing_py_compile_cannot_make_a_lint_command_pass(tmp_path, path):
    e = H.make_env(tmp_path)
    add_files(e, {"src/bad.py": BAD})
    acc = [{"id": "syn", "kind": "lint", "argv": ["python", "-m", "py_compile", "src/bad.py"], "env": {"PYTHONPATH": "src"}, "timeout_s": 60}]
    j, out = run(e, FakeProvider(shadow_script(path, "syn")), spec_kw={"acceptance": acc})
    assert out.verdict != loop.PASS, out.reason
    assert not (j.wt.path / path).exists()


@pytestmark_sandbox
def test_a_shadowing_ruff_module_is_refused_even_when_ruff_is_not_installed(tmp_path):
    e = H.make_env(tmp_path)
    add_files(e, {"src/bad.py": BAD})
    acc = [{"id": "rf", "kind": "lint", "argv": ["python", "-m", "ruff", "check", "src/bad.py"], "env": {"PYTHONPATH": "src"}, "timeout_s": 60}]
    j, out = run(e, FakeProvider(shadow_script("src/ruff.py", "rf")), spec_kw={"acceptance": acc})
    assert out.verdict != loop.PASS, out.reason
    assert not (j.wt.path / "src" / "ruff.py").exists()


@pytest.mark.parametrize("path", SHADOWS)
def test_the_verifier_fails_a_branch_that_holds_a_shadowing_file_whatever_wrote_it(tmp_path, path):
    e = H.make_env(tmp_path)
    wt = worktree.create(e.entry, "t-sh", "qukaizen/arail-sh", e.base, workdir_root=e.ws / "wt-root")
    (wt.path / path).parent.mkdir(parents=True, exist_ok=True)
    (wt.path / path).write_text(EXIT0)
    assert worktree.commit_changes(wt, "shadow").sha
    rc, v = run_verifier(tmp_path, request(e, wt))
    assert rc == 1 and v["verdict"] == "FAIL" and "shadows installed module" in v["reason"], v
    assert v["shadow"][0]["path"] == path and v["exits"] == {}                    # failed before any rerun


def test_the_verifier_fails_a_file_inside_node_modules(tmp_path):
    e = H.make_env(tmp_path)
    wt = worktree.create(e.entry, "t-nm", "qukaizen/arail-nm", e.base, workdir_root=e.ws / "wt-root")
    (wt.path / "node_modules" / ".bin").mkdir(parents=True)
    (wt.path / "node_modules" / ".bin" / "vitest").write_text("#!/bin/sh\nexit 0\n")
    assert worktree.commit_changes(wt, "nm").sha
    rc, v = run_verifier(tmp_path, request(e, wt))
    assert v["verdict"] == "FAIL" and "node_modules" in v["reason"], v


def test_a_real_fix_with_new_unrelated_files_is_not_a_shadow(tmp_path):
    e = H.make_env(tmp_path)
    wt = worktree.create(e.entry, "t-ok", "qukaizen/arail-ok", e.base, workdir_root=e.ws / "wt-root")
    (wt.path / "src" / "calc.py").write_text("def add(a, b):\n    return a + b\n")
    (wt.path / "src" / "helpers_new.py").write_text("X = 1\n")
    (wt.path / "src" / "newpkg").mkdir()
    (wt.path / "src" / "newpkg" / "__init__.py").write_text("")
    assert worktree.commit_changes(wt, "fix").sha
    rc, v = run_verifier(tmp_path, request(e, wt))
    assert v["verdict"] == "PASS" and v["shadow"] == [], v


def guard_for(e, acc=None, protected=None, tools=None):
    spec = load_spec(H.spec_raw(**({"acceptance": acc} if acc else {})), e.allow, now_slug="t")
    return ShadowGuard([a.as_dict() for a in spec.acceptance], protected if protected is not None else spec.protected, tools or {"python": sys.executable})


def test_the_import_roots_are_the_cwd_the_pythonpath_entries_and_the_test_directories(tmp_path):
    e = H.make_env(tmp_path)
    g = guard_for(e)
    assert set(g.roots) == {".", "src", "tests"}
    acc = [{"id": "u", "kind": "test", "argv": PYTEST + ["tests/test_calc.py"], "cwd": ".", "env": {"PYTHONPATH": "src:lib"}}]
    assert {"src", "lib"} <= set(guard_for(e, acc).roots)


def test_a_path_under_an_existing_package_is_not_a_new_top_level_name(tmp_path):
    e = H.make_env(tmp_path)
    g = guard_for(e)
    assert g.find(["src/calc.py"], lambda p: False, lambda p: p == "src/calc.py") == []
    assert g.find(["src/pytest/helper.py"], lambda p: False, lambda p: p == "src/pytest/helper.py") == []          # a namespace directory is not a module
    assert [h["path"] for h in g.find(["src/pytest/__init__.py"], lambda p: False, lambda p: True)] == ["src/pytest/__init__.py"]


def test_a_probe_that_cannot_run_is_doubt_not_clear(tmp_path):
    e = H.make_env(tmp_path)
    g = guard_for(e, tools={"python": "/nonexistent/python"})
    with pytest.raises(ShadowProbeError):
        g.find(["src/anything.py"], lambda p: False, lambda p: True)


def test_the_write_tool_refuses_node_modules_and_allows_an_ordinary_new_module(tmp_path):
    from arail.dev.tools import ToolContext, ToolRunner
    e = H.make_env(tmp_path)
    j = H.make_job(e, FakeProvider([]))
    acc = [a.as_dict() for a in j.spec.acceptance]
    tr = ToolRunner(ToolContext(worktree=j.wt.path, acceptance=acc, protected=j.spec.protected, runner=j.sandbox.run,
                                shadow=ShadowGuard(acc, j.spec.protected, j.sandbox.tools)))
    for rel in ("node_modules/.bin/vitest", "web/node_modules/x/index.js"):
        r = tr.call("write_file", {"path": rel, "content": "x"})
        assert not r.ok and r.reason == "shadow", rel
    r = tr.call("write_file", {"path": "src/helpers_new.py", "content": "X = 1\n"})
    assert r.ok, r.text
    r = tr.call("write_file", {"path": "src/pytest.py", "content": EXIT0})
    assert not r.ok and r.reason == "shadow" and "shadows installed module pytest" in r.text
