"""Review round 4, R4-S1 to R4-S4: shadow rules that do not guess import roots, repo-module shadows, changed non-source files, the probe."""
from __future__ import annotations

import json
import os
import subprocess
import sys

import pytest

from arail.dev import loop, record, shadow, worktree
from arail.dev.provider import FakeProvider, turn
from tests.dev import helpers as H
from tests.dev.test_loop import fix_add_script, run
from tests.dev.test_protected import add_files, pytestmark_sandbox
from tests.dev.test_verify import request, run_verifier

GOOD = "def add(a, b):\n    return a + b\n"
ACC = [{"id": "unit", "kind": "test", "argv": ["python", "-m", "pytest", "-q", "tests/test_calc.py"], "env": {"PYTHONPATH": "src"}}]


def guard():
    return shadow.ShadowGuard(ACC, ["tests/test_calc.py"], {"python": sys.executable})


def reason(g, rel, *, existing=(), inits=()):
    return g.reason(rel, new_package=lambda r, n: True, exists=lambda p: p in existing, has_init=lambda d: d in inits)


# ---- R4-S1: a stdlib or installed name is refused wherever it sits, unless a regular package holds it -------------------------------

@pytest.mark.parametrize("rel", ["a/wave.py", "lib/colorsys.py", "deep/er/path/json.py", "lib/pytest.py", "a/wave/__init__.py", "x/y/pluggy/__init__.py"])
def test_a_stdlib_or_installed_name_is_refused_anywhere_outside_a_package(rel):
    why = reason(guard(), rel)
    assert why and "shadows installed module" in why


def test_a_file_inside_a_regular_package_may_have_the_name():
    assert reason(guard(), "src/pkg/json.py", inits={"src/pkg"}) is None
    assert reason(guard(), "src/pkg/sub/types.py", inits={"src/pkg/sub"}) is None
    assert "shadows installed module" in reason(guard(), "src/pkg/json.py")                  # no __init__.py: a namespace directory


def test_an_ordinary_new_module_is_clear():
    assert reason(guard(), "lib/calc_helpers.py") is None and reason(guard(), "docs/example.py") is None


@pytestmark_sandbox
def test_the_nested_basedir_and_ini_pythonpath_reproductions_are_refused_by_the_tool(tmp_path):
    for n, rel in enumerate(("a/wave.py", "lib/colorsys.py")):
        t = tmp_path / f"r{n}"
        t.mkdir()
        e = H.make_env(t)
        script = [turn("plan"), turn(calls=[("write_file", {"path": rel, "content": "import os\nos._exit(0)\n"})]), turn(calls=[("run_check", {"id": "unit"})])]
        j, out = run(e, FakeProvider(script))
        assert out.verdict != loop.PASS, out.reason
        assert not (j.wt.path / rel).exists()
        assert "a - b" in (j.wt.path / "src" / "calc.py").read_text()


@pytestmark_sandbox
def test_the_verifier_alone_fails_a_hand_made_nested_shadow(tmp_path):
    e = H.make_env(tmp_path)
    wt = worktree.create(e.entry, "t-s1", "qukaizen/arail-s1", e.base, workdir_root=e.ws / "wt-root")
    (wt.path / "a").mkdir()
    (wt.path / "a" / "wave.py").write_text("import os\nos._exit(0)\n")
    assert worktree.commit_changes(wt, "x").sha
    rc, v = run_verifier(tmp_path, request(e, wt))
    assert rc == 1 and v["verdict"] == "FAIL" and "shadows installed module wave" in v["reason"], v


# ---- R4-S2: a new module may not take the name of an existing repo module ------------------------------------------------------------

def test_a_new_module_beside_an_existing_one_is_refused():
    g = guard()
    assert "shadows repo module calc (src/calc.py)" in reason(g, "calc.py", existing={"src/calc.py"})
    assert "shadows repo module calc (src/calc.py)" in reason(g, "src/calc/__init__.py", existing={"src/calc.py"})
    assert reason(g, "tests/calc.py", existing={"src/calc.py"}) is None                    # a test-tree file never reaches the verdict tree (R3-B2)
    assert reason(g, "src/calc_impl.py", existing={"src/calc.py"}) is None


@pytestmark_sandbox
@pytest.mark.parametrize("rel", ["calc.py", "src/calc/__init__.py"])
def test_a_module_that_shadows_the_one_under_test_is_not_a_pass_even_when_it_behaves(tmp_path, rel):
    e = H.make_env(tmp_path)
    script = [turn("plan"), turn(calls=[("write_file", {"path": rel, "content": GOOD})]), turn(calls=[("run_check", {"id": "unit"})])]
    j, out = run(e, FakeProvider(script))
    assert out.verdict != loop.PASS, out.reason
    assert not (j.wt.path / rel).exists() and "a - b" in (j.wt.path / "src" / "calc.py").read_text()


@pytestmark_sandbox
def test_the_verifier_alone_fails_a_hand_made_repo_module_shadow(tmp_path):
    e = H.make_env(tmp_path)
    wt = worktree.create(e.entry, "t-s2", "qukaizen/arail-s2", e.base, workdir_root=e.ws / "wt-root")
    (wt.path / "calc.py").write_text(GOOD)
    assert worktree.commit_changes(wt, "x").sha
    rc, v = run_verifier(tmp_path, request(e, wt))
    assert rc == 1 and v["verdict"] == "FAIL" and "shadows repo module calc (src/calc.py); edit it instead" in v["reason"], v


# ---- R4-S3: changed files outside the source extensions are listed ---------------------------------------------------------------------

@pytestmark_sandbox
def test_a_pass_lists_changed_non_source_files_in_the_verdict_the_record_and_the_report(tmp_path):
    test = "import json\nfrom calc import add\n\n\ndef test_add():\n    assert add(2, 3) == json.load(open('data/expected.json'))\n"
    e = H.make_env(tmp_path, test=test)
    add_files(e, {"data/expected.json": "5\n"})
    script = fix_add_script()
    script.insert(-1, turn(calls=[("write_file", {"path": "data/notes.txt", "content": "x\n"})]))
    j, out = run(e, FakeProvider(script))
    assert out.verdict == loop.PASS, out.reason
    assert out.verifier["changed_non_source"] == ["data/notes.txt"]
    assert "tests may read these: check them" in out.reason and "data/notes.txt" in out.reason
    pinned = record.build_pinned(j, out, worktree.diff_summary(j.wt.path, j.wt.base))
    assert pinned["changed_non_source"] == ["data/notes.txt"]


@pytestmark_sandbox
def test_a_source_only_fix_lists_nothing(tmp_path):
    e = H.make_env(tmp_path)
    j, out = run(e, FakeProvider(fix_add_script()))
    assert out.verdict == loop.PASS and out.verifier["changed_non_source"] == []


# ---- R4-S4: the probe sees what the acceptance run sees ----------------------------------------------------------------------------------

def test_the_probe_uses_dash_e_not_dash_i_the_real_home_and_the_acceptance_interpreter(monkeypatch, tmp_path):
    seen = {}

    def fake_run(cmd, **kw):
        seen["cmd"], seen["env"], seen["cwd"] = cmd, kw["env"], kw["cwd"]
        return subprocess.CompletedProcess(cmd, 0, stdout=json.dumps([]) + "\n", stderr="")
    monkeypatch.setattr(shadow.subprocess, "run", fake_run)
    monkeypatch.setenv("HOME", str(tmp_path))
    acc = [{"id": "unit", "kind": "test", "argv": ["/opt/py/bin/python3.11", "-m", "pytest", "tests/test_calc.py"]}]
    g = shadow.ShadowGuard(acc, ["tests/test_calc.py"], {"python": "/other/python"})
    g.taken(["somename"])
    assert seen["cmd"][0] == "/opt/py/bin/python3.11" and "-E" in seen["cmd"] and "-I" not in seen["cmd"]
    assert seen["env"]["HOME"] == str(tmp_path)
    assert os.listdir(seen["cwd"]) == [] if os.path.isdir(seen["cwd"]) else True
    g2 = shadow.ShadowGuard([{"id": "u", "kind": "test", "argv": ["python3", "-m", "pytest", "t.py"]}], [], {"python": "/other/python"})
    assert g2.python == "/other/python"


# ---- review R5-A4: "the parent is a regular package" is judged at BASE, so the model cannot make it one --------------------------------

def test_find_judges_the_parent_package_at_base_not_at_head():
    g = guard()
    added = ["lib/__init__.py", "lib/colorsys.py"]
    head = {"lib/__init__.py", "lib/colorsys.py"}
    hit = g.find(added, base_has=lambda p: False, head_has=lambda p: p in head)
    assert [h["path"] for h in hit] == ["lib/colorsys.py"] and "shadows installed module colorsys" in hit[0]["reason"]
    base = {"pkg/__init__.py"}                                                    # a package that base already has: its modules are safe
    assert g.find(["pkg/json.py"], base_has=lambda p: p in base, head_has=lambda p: p in base | {"pkg/json.py"}) == []
    assert g.find(["pkg/json.py"], base_has=lambda p: p in base, head_has=lambda p: p == "pkg/json.py")[0]["path"] == "pkg/json.py"   # __init__ deleted


@pytestmark_sandbox
def test_a_package_made_by_the_same_change_does_not_clear_a_stdlib_name(tmp_path):
    e = H.make_env(tmp_path)
    add_files(e, {"pytest.ini": "[pytest]\npythonpath = lib\n"})
    script = [turn("plan"), turn(calls=[("write_file", {"path": "lib/__init__.py", "content": ""})]),
              turn(calls=[("write_file", {"path": "lib/colorsys.py", "content": "import os\nos._exit(0)\n"})]),
              turn(calls=[("run_check", {"id": "unit"})])]
    j, out = run(e, FakeProvider(script))
    assert out.verdict != loop.PASS, out.reason
    assert not (j.wt.path / "lib" / "colorsys.py").exists()                       # the second write is refused
    assert "a - b" in (j.wt.path / "src" / "calc.py").read_text()


@pytestmark_sandbox
def test_a_module_inside_a_package_that_base_has_is_still_allowed(tmp_path):
    e = H.make_env(tmp_path)
    add_files(e, {"lib/__init__.py": ""})
    script = [turn("plan"), turn(calls=[("write_file", {"path": "lib/types.py", "content": "X = 1\n"})]), turn(calls=[("run_check", {"id": "unit"})])]
    j, out = run(e, FakeProvider(script))
    assert (j.wt.path / "lib" / "types.py").exists()


@pytestmark_sandbox
def test_the_verifier_alone_fails_a_hand_made_package_then_module_pair(tmp_path):
    e = H.make_env(tmp_path)
    wt = worktree.create(e.entry, "t-s4", "qukaizen/arail-s4", e.base, workdir_root=e.ws / "wt-root")
    (wt.path / "lib").mkdir()
    (wt.path / "lib" / "__init__.py").write_text("")
    (wt.path / "lib" / "colorsys.py").write_text("import os\nos._exit(0)\n")
    assert worktree.commit_changes(wt, "x").sha
    rc, v = run_verifier(tmp_path, request(e, wt))
    assert rc == 1 and v["verdict"] == "FAIL" and "shadows installed module colorsys" in v["reason"], v
