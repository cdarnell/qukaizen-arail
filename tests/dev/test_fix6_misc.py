"""Fix round 5 (QA-M3, M4, L3 to L6 and the INFO notes): extra checks beside the QA's own tests in test_qa_s1.py."""
from __future__ import annotations

import subprocess
import sys

import pytest

from arail.dev import loop, runner, sandbox
from arail.dev.loop import EXIT
from arail.dev.provider import FakeProvider, turn
from tests.dev import helpers as H
from tests.dev.test_loop import run

needs_sandbox = pytest.mark.skipif(not sandbox.available(), reason="needs sandbox-exec")


@needs_sandbox
def test_m3_an_unreadable_interpreter_ends_not_run_with_a_message_that_teaches(tmp_path):
    e = H.make_env(tmp_path)
    venv = e.ws / "other-checkout" / ".venv"
    subprocess.run([sys.executable, "-m", "venv", "--without-pip", str(venv)], check=True, capture_output=True)
    e.entry.tools = {"python": str(venv / "bin" / "python")}
    j, out = run(e, FakeProvider([turn("plan")]))
    assert out.verdict == loop.NOT_RUN and EXIT[out.verdict] == runner.EXIT_NOT_RUN == 5
    assert "cannot start inside the sandbox" in out.reason and "allowlisted" in out.reason and "repos.yaml" in out.reason
    assert str(venv / "bin" / "python") in out.reason


@needs_sandbox
def test_m3_a_readable_interpreter_is_not_refused(tmp_path):
    e = H.make_env(tmp_path)
    from tests.dev.test_loop import fix_add_script
    j, out = run(e, FakeProvider(fix_add_script()))
    assert out.verdict == loop.PASS, out.reason


# ---- QA-M4: the vault gate by identity, on synthetic repos only ------------------------------------------------------------------

def _repo(path):
    path.mkdir(parents=True)
    (path / "f.txt").write_text("synthetic\n")
    H.git(path, "init", "-q", "-b", "main"); H.git(path, "add", "-A"); H.git(path, "commit", "-q", "-m", "x")
    return path


def test_m4_a_renamed_clone_with_a_pipeline_remote_is_refused(tmp_path):
    from arail.dev import policy
    r = _repo(tmp_path / "ws" / "renamed")
    H.git(r, "remote", "add", "origin", "git@github.com:someone/QuKaiZen-Pipeline.git")
    with pytest.raises(policy.PolicyError) as e:
        policy.refuse_pipeline_repo(r)
    assert e.value.code == "pipeline_refused"


def test_m4_a_worktree_of_a_pipeline_checkout_is_refused_from_the_worktree_side(tmp_path):
    from arail.dev import policy
    pipe = _repo(tmp_path / "ws" / "qukaizen-pipeline")
    H.git(pipe, "worktree", "add", "-q", str(tmp_path / "ws" / "x1"), "-b", "x1")
    with pytest.raises(policy.PolicyError) as e:
        policy.refuse_pipeline_repo(tmp_path / "ws" / "x1")
    assert e.value.code == "pipeline_refused"


def test_m4_an_ordinary_repo_and_its_worktree_are_not_refused(tmp_path):
    from arail.dev import policy
    r = _repo(tmp_path / "ws" / "plain")
    H.git(r, "worktree", "add", "-q", str(tmp_path / "ws" / "plain-wt"), "-b", "w")
    policy.refuse_pipeline_repo(r)
    policy.refuse_pipeline_repo(tmp_path / "ws" / "plain-wt")


def test_m4_a_path_git_cannot_identify_fails_closed(tmp_path):
    from arail.dev import policy
    (tmp_path / "notgit").mkdir()
    for p in (tmp_path / "notgit", tmp_path / "missing"):
        with pytest.raises(policy.PolicyError) as e:
            policy.refuse_pipeline_repo(p)
        assert e.value.code == "repo_unidentified"


def test_m4_a_declared_remote_that_contradicts_git_is_refused(tmp_path):
    from arail.dev import policy
    r = _repo(tmp_path / "ws" / "plain")
    H.git(r, "remote", "add", "origin", "git@example.com:x/plain.git")
    policy.refuse_pipeline_repo(r, "git@example.com:x/plain")
    with pytest.raises(policy.PolicyError) as e:
        policy.refuse_pipeline_repo(r, "git@example.com:x/other.git")
    assert e.value.code == "repo_unidentified"


def test_m4_execute_refuses_before_any_change_with_exit_5(tmp_path):
    from arail.dev import policy
    pipe = _repo(tmp_path / "ws" / "qukaizen-pipeline")
    H.git(pipe, "worktree", "add", "-q", str(tmp_path / "ws" / "x1"), "-b", "x1")
    entry = policy.RepoEntry(name="x", path=tmp_path / "ws" / "x1", product="x", remote="")
    with pytest.raises(runner.NotRun, match="pipeline_refused"):
        runner.execute(None, entry, None, workspace=tmp_path / "ws")


# ---- QA-L4, L5, L6 ---------------------------------------------------------------------------------------------------------------

def test_l4_is_clean_is_true_only_for_a_clean_work_tree_root(tmp_path):
    from arail.dev import worktree
    r = _repo(tmp_path / "r")
    assert worktree.is_clean(r) is True
    (r / "new.txt").write_text("x")
    assert worktree.is_clean(r) is False
    (r / "sub").mkdir()
    assert worktree.is_clean(r / "sub") is False                 # inside a repo, not its root
    (tmp_path / "plain").mkdir()
    assert worktree.is_clean(tmp_path / "plain") is False
    assert worktree.is_clean(tmp_path / "gone") is False


def test_l5_the_profile_names_no_other_terminal():
    text = sandbox.render_profile(worktree=__import__("pathlib").Path("/tmp/wt"), tmp=__import__("pathlib").Path("/tmp/t"),
                                  workspace=__import__("pathlib").Path("/tmp"), allowed_repos=[])
    assert "ttys" not in text and '(literal "/dev/tty")' in text


@pytest.mark.parametrize("name", ["OP_SESSION_myacct", "OP_SERVICE_ACCOUNT_TOKEN", "DB_PASS", "DATABASE_URL", "REPORTING_DATABASE_URL", "NPM_CONFIG__AUTH",
                                  "NPM_CONFIG_//registry.npmjs.org/:_authToken", "SENTRY_DSN", "REDIS_URL", "MONGO_URI", "AZURE_STORAGE_CONNECTION_STRING"])
def test_l6_more_secret_shapes_are_scrubbed(name):
    from arail.dev import policy
    assert name not in policy.scrub_env({name: "x", "PATH": "/bin"})


@pytest.mark.parametrize("name", ["PATH", "HOME", "LANG", "TZ", "PYTHONPATH", "PASSENGER", "COMPASS", "TERM_PROGRAM", "TMPDIR", "NODE_ENV",
                                  "OPENER", "PIP_INDEX_URL"])
def test_l6_ordinary_variables_survive(name):
    from arail.dev import policy
    assert name in policy.scrub_env({name: "x"})


def test_info_a_workspace_narrower_than_the_default_is_warned_about(tmp_path, monkeypatch):
    import os
    from arail.dev import policy
    home = tmp_path / "home"
    (home / "ProJects" / "sub" / "repo").mkdir(parents=True)
    (home / "ProJects" / "sub" / "repo" / ".git").mkdir()
    (home / "ProJects" / "sub" / "other").mkdir()
    (home / "ProJects" / "sub" / "other" / ".git").mkdir()
    monkeypatch.setenv("HOME", str(home))
    narrow = home / "ProJects" / "sub"
    w = policy.workspace_warning(narrow, [narrow / "repo"])
    assert w and "narrower than the default" in w and "readable" in w
    assert policy.workspace_warning(home / "ProJects", [narrow / "repo"]) is None or "narrower" not in policy.workspace_warning(home / "ProJects", [narrow / "repo"])
