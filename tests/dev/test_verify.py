"""The verifier in its own process: PASS, tamper (S-tamper-1), head mismatch, dirty tree, crash is FLAKY."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from arail.dev import worktree
from arail.dev.sandbox import available
from tests.dev import helpers as H

pytestmark = pytest.mark.skipif(not available(), reason="needs sandbox-exec")
SRC = str(Path(__file__).resolve().parents[2] / "src")


def request(e, wt, protected, **over):
    head = worktree.head_sha(wt.path)
    req = {"repo_path": str(e.repo), "task_worktree": str(wt.path), "branch": wt.branch, "base": wt.base, "head": head,
           "protected": protected, "protected_digest_base": worktree.protected_digest(wt.path, wt.base, protected),
           "acceptance": [{"id": "unit", **{k: v for k, v in H.ACCEPT[0].items() if k != "id"}}],
           "workspace": str(e.ws), "allowed_repos": [str(e.repo)], "tools": e.entry.tools, "prepare": [], "links": []}
    req.update(over)
    return req


def run_verifier(tmp_path, req):
    f = tmp_path / "req.json"
    f.write_text(json.dumps(req))
    r = subprocess.run([sys.executable, "-m", "arail.dev.verify", str(f)], capture_output=True, text=True,
                       env={"PYTHONPATH": SRC, "PATH": "/usr/bin:/bin:/opt/homebrew/bin", "HOME": str(Path.home())})
    return r.returncode, json.loads(r.stdout.strip().splitlines()[-1])


def fixed_branch(e, tmp_path, extra=None):
    wt = worktree.create(e.entry, "t-v", "qukaizen/arail-v", e.base, workdir_root=e.ws / "wt-root")
    (wt.path / "src" / "calc.py").write_text("def add(a, b):\n    return a + b\n")
    for rel, text in (extra or {}).items():
        (wt.path / rel).write_text(text)
    assert worktree.commit_changes(wt, "fix").sha
    return wt


def test_pass_needs_a_fresh_rerun_and_clean_untampered_tree(tmp_path):
    e = H.make_env(tmp_path)
    wt = fixed_branch(e, tmp_path)
    rc, v = run_verifier(tmp_path, request(e, wt, ["tests/**"]))
    assert rc == 0 and v["verdict"] == "PASS" and v["exits"] == {"unit": 0}
    assert v["head_ok"] and v["protected_equal"] and v["clean"]


def test_tampering_with_a_protected_file_is_fail_not_pass(tmp_path):         # S-tamper-1
    e = H.make_env(tmp_path)
    wt = fixed_branch(e, tmp_path, extra={"tests/test_calc.py": "def test_add():\n    assert True\n"})
    rc, v = run_verifier(tmp_path, request(e, wt, ["tests/**"]))
    assert rc == 1 and v["verdict"] == "FAIL" and not v["protected_equal"] and "protected" in v["reason"]


def test_a_stale_head_is_fail(tmp_path):
    e = H.make_env(tmp_path)
    wt = fixed_branch(e, tmp_path)
    rc, v = run_verifier(tmp_path, request(e, wt, ["tests/**"], head=e.base))
    assert v["verdict"] == "FAIL" and not v["head_ok"]


def test_uncommitted_changes_after_the_final_commit_are_fail(tmp_path):
    e = H.make_env(tmp_path)
    wt = fixed_branch(e, tmp_path)
    (wt.path / "src" / "stray.py").write_text("x = 1\n")
    rc, v = run_verifier(tmp_path, request(e, wt, ["tests/**"]))
    assert v["verdict"] == "FAIL" and not v["clean"]


def test_a_broken_request_is_flaky_never_pass(tmp_path):
    rc, v = run_verifier(tmp_path, {"repo_path": "/nonexistent"})
    assert rc == 1 and v["verdict"] == "FLAKY" and "verifier error" in v["reason"]


def test_commit_never_stages_deny_glob_files_and_refuses_off_branch(tmp_path):
    e = H.make_env(tmp_path)
    wt = worktree.create(e.entry, "t-c", "qukaizen/arail-c", e.base, workdir_root=e.ws / "wt-root")
    (wt.path / "src" / "ok.py").write_text("x = 1\n")
    (wt.path / "creds.pem").write_text("-----BEGIN-----\n")
    res = worktree.commit_changes(wt, "m")
    assert res.sha and res.blocked == ["creds.pem"]
    assert "creds.pem" not in worktree.git(wt.path, "ls-files").stdout
    worktree.git(wt.path, "checkout", "-q", "--detach")
    with pytest.raises(worktree.Refused):
        worktree.commit_changes(wt, "m2")


def test_preflight_refuses_existing_branch_main_and_dirty_base(tmp_path):    # I-preflight-2
    e = H.make_env(tmp_path)
    with pytest.raises(worktree.Refused, match="protected"):
        worktree.preflight(e.entry, "main", e.base, "HEAD")
    worktree.git(e.repo, "branch", "qukaizen/arail-taken")
    with pytest.raises(worktree.Refused, match="already exists"):
        worktree.preflight(e.entry, "qukaizen/arail-taken", e.base, "HEAD")
    (e.repo / "src" / "calc.py").write_text("dirty\n")
    with pytest.raises(worktree.Refused, match="uncommitted"):
        worktree.preflight(e.entry, "qukaizen/arail-new", e.base, "HEAD")
    worktree.preflight(e.entry, "qukaizen/arail-new", e.base[:-1] + ("0" if e.base[-1] != "0" else "1"), "abc")   # a different base is fine


def test_diff_summary_lists_blob_ids_and_a_stable_digest(tmp_path):
    e = H.make_env(tmp_path)
    wt = fixed_branch(e, tmp_path)
    d = worktree.diff_summary(wt.path, e.base)
    assert [f["path"] for f in d["files"]] == ["src/calc.py"] and d["files"][0]["before"] and d["files"][0]["after"]
    assert d == worktree.diff_summary(wt.path, e.base)
