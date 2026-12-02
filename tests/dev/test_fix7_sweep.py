"""Fix round 6 (QA round 2): QA2-M6, a process that left the run's process group must not outlive the run, and what bounds the harm
when one still does."""
from __future__ import annotations

import os
import subprocess
import sys
import textwrap
import time

import pytest

from arail.dev import cli, loop, runner, sandbox, worktree
from arail.dev.provider import FakeProvider
from arail.dev.sandbox import TaskSandbox
from tests.dev import helpers as H
from tests.dev.test_cli import fix_add_script
from tests.dev.test_verify import fixed_branch, request, run_verifier

needs_sandbox = pytest.mark.skipif(not sandbox.available(), reason="needs sandbox-exec")


def _detach_and_write(late, delay=2.0, *, scrub_env=False):
    child = f"import time; time.sleep({delay}); open({str(late)!r}, 'w').write('late')"
    spawn = (f"os.execve(sys.executable, [sys.executable, '-c', {child!r}], {{}})" if scrub_env else
             f"subprocess.Popen([sys.executable, '-c', {child!r}], start_new_session=True, stdin=subprocess.DEVNULL, "
             "stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)")
    return textwrap.dedent(f"""
        import os, subprocess, sys, time
        if {scrub_env!r}:
            if os.fork() == 0:
                os.setsid()
                {spawn}
        else:
            {spawn}
    """)


@needs_sandbox
def test_a_detached_grandchild_is_killed_after_a_normal_exit_too(tmp_path):
    e = H.make_env(tmp_path)
    late = e.repo / "late-normal.txt"
    sb = TaskSandbox(e.repo, e.ws, [], tools=e.entry.tools)
    try:
        r = sb.run([sys.executable, "-I", "-c", _detach_and_write(late)], timeout_s=30)
        assert r.rc == 0 and r.survivors == 0
    finally:
        sb.close()
    time.sleep(3)
    assert not late.exists()


@needs_sandbox
def test_a_reparented_chain_that_forks_while_being_killed_is_still_swept(tmp_path):
    """A process that keeps forking detached copies of itself: the sweep repeats until none carries the token."""
    e = H.make_env(tmp_path)
    late = e.repo / "late-chain.txt"
    code = textwrap.dedent(f"""
        import os, subprocess, sys, time
        src = "import os, subprocess, sys, time\\nfor _ in range(3):\\n    subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(2); open(%r, \\"w\\").write(1)' % {str(late)!r}], start_new_session=True)\\ntime.sleep(2)"
        subprocess.Popen([sys.executable, '-c', src], start_new_session=True)
        time.sleep(0.3)
    """)
    sb = TaskSandbox(e.repo, e.ws, [], tools=e.entry.tools)
    try:
        r = sb.run([sys.executable, "-I", "-c", code], timeout_s=30)
        assert r.survivors == 0
        assert sandbox._tagged_pids(sb.token) == []
    finally:
        sb.close()
    time.sleep(3)
    assert not late.exists()


@needs_sandbox
def test_an_interrupt_sweeps_the_detached_grandchild_too(tmp_path, monkeypatch):
    e = H.make_env(tmp_path)
    late = e.repo / "late-int.txt"
    sb = TaskSandbox(e.repo, e.ws, [], tools=e.entry.tools)
    real = subprocess.Popen.wait

    def boom(self, timeout=None):
        if timeout == 30:
            time.sleep(1.0)                       # let the grandchild start
            raise KeyboardInterrupt
        return real(self, timeout)
    monkeypatch.setattr(subprocess.Popen, "wait", boom)
    try:
        code = _detach_and_write(late, 2.5) + "\ntime.sleep(60)\n"
        with pytest.raises(KeyboardInterrupt):
            sb.run([sys.executable, "-I", "-c", code], timeout_s=30)
        assert sandbox._tagged_pids(sb.token) == []
    finally:
        monkeypatch.undo()
        sb.close()
    time.sleep(3)
    assert not late.exists()


@needs_sandbox
def test_the_run_token_is_in_every_runs_environment_and_cannot_be_replaced_by_env_extra(tmp_path):
    e = H.make_env(tmp_path)
    sb = TaskSandbox(e.repo, e.ws, [], tools=e.entry.tools)
    try:
        r = sb.run([sys.executable, "-I", "-c", f"import os; print(os.environ['{sandbox.RUN_TOKEN_ENV}'])"], env_extra={sandbox.RUN_TOKEN_ENV: "x"})
        assert r.output.strip() == sb.token
    finally:
        sb.close()


@needs_sandbox
@pytest.mark.xfail(strict=True, reason="residual (BACKLOG SF24): a detached process that scrubs its own environment carries no token and survives the sweep")
def test_residual_a_detached_process_that_scrubs_its_env_survives_the_run(tmp_path):
    e = H.make_env(tmp_path)
    late = e.repo / "late-scrubbed.txt"
    sb = TaskSandbox(e.repo, e.ws, [], tools=e.entry.tools)
    try:
        sb.run([sys.executable, "-I", "-c", _detach_and_write(late, 2.0, scrub_env=True)], timeout_s=30)
    finally:
        sb.close()
    time.sleep(3.5)
    try:
        assert not late.exists()
    finally:
        late.unlink(missing_ok=True)


@needs_sandbox
def test_bounded_harm_a_late_write_after_the_commit_fails_dev_verify_and_blocks_continue(tmp_path, monkeypatch, capsys):
    """If a process did survive and wrote after the final commit: the verifier reads git objects only, the record keeps the committed
    head, and ``dev verify`` and ``dev continue`` both see the dirty task worktree."""
    monkeypatch.setenv("ARAIL_DEV_DATA_DIR", str(tmp_path / "devdata"))
    e = H.make_env(tmp_path)
    monkeypatch.setenv("ARAIL_DEV_WORKSPACE", str(e.ws))
    from arail.dev.spec import load_spec
    monkeypatch.setattr("arail.dev.policy.load_allowlist", lambda *a, **k: e.allow)
    monkeypatch.setattr("arail.dev.ledger.ledger_path", lambda: e.ledger)
    monkeypatch.setattr(worktree, "default_workdir", lambda repo: e.ws / "wt-root")
    spec = load_spec(H.spec_raw(), e.allow, now_slug="t")
    probe = {"tool_mode": "native", "probe_digest": "sha256:x", "usable": True}
    res = runner.execute(spec, e.entry, runner.Ready(provider=FakeProvider(fix_add_script()), slot=e.slot, probe=probe),
                         workdir_root=e.ws / "wt-root", workspace=e.ws, allowed_repos=[e.repo], ledger_path=e.ledger)
    assert res.exit_code == 0
    wt_path = e.ws / "wt-root" / spec.id
    head = res.record["pinned"]["repo"]["head_commit"]
    (wt_path / "late.txt").write_text("late write by a surviving process\n")
    (wt_path / "src" / "calc.py").write_text("def add(a, b):\n    return 0\n")           # also a tracked file, changed after the commit
    assert worktree.git(e.repo, "rev-parse", f"refs/heads/{res.record['pinned']['repo']['branch']}").stdout.strip() == head
    capsys.readouterr()
    assert cli.main(["verify", spec.id]) == 1
    assert "uncommitted" in capsys.readouterr().out
    monkeypatch.setattr(runner, "preflight_model", lambda *a, **k: (_ for _ in ()).throw(AssertionError("must refuse before the model")))
    assert cli.main(["continue", spec.id, "more", "--yes"]) == 1
    assert "uncommitted or untracked" in capsys.readouterr().err
    (wt_path / "late.txt").unlink()                                                    # QA3-L2: a late write to an IGNORED path counts too
    worktree.git(wt_path, "checkout", "--", "src/calc.py")
    assert worktree.is_clean(wt_path)
    (wt_path / "tests" / "__pycache__").mkdir(exist_ok=True)
    (wt_path / "tests" / "__pycache__" / "late.pyc").write_bytes(b"late")
    assert cli.main(["verify", spec.id]) == 1
    assert "git-ignored" in capsys.readouterr().out
    assert cli.main(["continue", spec.id, "more", "--yes"]) == 1
    assert "git-ignored path" in capsys.readouterr().err


@needs_sandbox
def test_bounded_harm_the_verifier_ignores_a_file_written_into_the_task_worktree_after_the_head_commit_only_by_failing(tmp_path):
    e = H.make_env(tmp_path)
    wt = fixed_branch(e, tmp_path)
    (wt.path / "late.txt").write_text("late\n")
    rc, v = run_verifier(tmp_path, request(e, wt, ["tests/**"]))
    assert v["verdict"] == "FAIL" and v["clean"] is False
