"""CLI wiring: exit codes, goal-flag parsing, preflight refusals (I-preflight-1, I-crash-1 status half)."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from arail.dev import cli, loop, runner
from arail.dev.provider import FakeProvider, turn
from arail.dev.sandbox import available
from tests.dev import helpers as H
from tests.dev.test_loop import fix_add_script

REPO = Path(__file__).resolve().parents[2]


def test_parse_accept_splits_env_prefix_and_argv():
    a = cli.parse_accept("PYTHONPATH=src CI=1 python -m pytest -q tests/x.py", 1)
    assert a["argv"] == ["python", "-m", "pytest", "-q", "tests/x.py"] and a["env"] == {"PYTHONPATH": "src", "CI": "1"} and a["id"] == "check1"


def test_usage_and_unknown_slice_verbs_exit_2(capsys):
    assert cli.main([]) == 2
    assert cli.main(["queue", "add"]) == 2 and cli.main(["budget", "go"]) == 2
    assert cli.main(["probe", "--bogus"]) == 2
    assert cli.main(["-h"]) == 0


def test_goal_without_accept_is_usage_error(tmp_path, monkeypatch):
    e = H.make_env(tmp_path)
    monkeypatch.setattr("arail.dev.policy.load_allowlist", lambda *a, **k: e.allow)
    monkeypatch.setenv("INVOCATION_PWD", str(e.repo))
    assert cli.main(["fix the add bug"]) == 2


def test_outside_an_allowlisted_repo_is_a_policy_refusal(tmp_path, monkeypatch):
    e = H.make_env(tmp_path)
    monkeypatch.setattr("arail.dev.policy.load_allowlist", lambda *a, **k: e.allow)
    monkeypatch.setenv("INVOCATION_PWD", str(tmp_path))
    assert cli.main(["x", "--accept", "python -m pytest"]) == 1
    assert cli.main(["x", "--accept", "python -m pytest", "--repo", "qukaizen-pipeline"]) == 1


def test_invalid_spec_exits_2_and_unlisted_command_names_the_field(tmp_path, monkeypatch, capsys):
    e = H.make_env(tmp_path)
    monkeypatch.setattr("arail.dev.policy.load_allowlist", lambda *a, **k: e.allow)
    monkeypatch.setenv("INVOCATION_PWD", str(e.repo))
    assert cli.main(["x", "--accept", "curl http://example.com", "--yes"]) == 2
    assert "acceptance[0].argv" in capsys.readouterr().err


def test_planning_tag_is_exit_5(tmp_path, monkeypatch):
    e = H.make_env(tmp_path)
    monkeypatch.setattr("arail.dev.policy.load_allowlist", lambda *a, **k: e.allow)
    monkeypatch.setenv("INVOCATION_PWD", str(e.repo))
    assert cli.main(["x", "--accept", "python -m pytest tests/test_calc.py", "--tag", "planning", "--yes"]) == 5


def test_unprobed_or_missing_slot_is_exit_5_and_records_nothing(tmp_path, monkeypatch):    # I-preflight-1
    e = H.make_env(tmp_path)
    monkeypatch.setenv("ARAIL_DEV_DATA_DIR", str(tmp_path / "devdata"))
    monkeypatch.setattr("arail.dev.policy.load_allowlist", lambda *a, **k: e.allow)
    monkeypatch.setenv("INVOCATION_PWD", str(e.repo))
    assert cli.main(["fix", "--accept", "python -m pytest tests/test_calc.py", "--yes"]) == 5               # no slot configured
    assert not (tmp_path / "devdata" / "tasks").exists()
    with pytest.raises(runner.NotRun, match="unprobed"):
        runner.preflight_model(provider=FakeProvider([turn("x")]), slot=e.slot, sandbox_ok=(True, ""))


def test_a_changed_model_digest_is_unprobed_again(tmp_path, monkeypatch):               # U-probe-2 at the preflight
    from arail.dev import probe
    monkeypatch.setenv("ARAIL_DEV_DATA_DIR", str(tmp_path / "devdata"))
    e = H.make_env(tmp_path)
    probe.run_probe(FakeProvider([lambda m, t: turn("SUM=0")], digest="d1"), e.slot, long_context=False)   # unusable probe
    with pytest.raises(runner.NotRun, match="unusable"):
        runner.preflight_model(provider=FakeProvider([turn("x")], digest="d1"), slot=e.slot, sandbox_ok=(True, ""))
    with pytest.raises(runner.NotRun, match="unprobed"):
        runner.preflight_model(provider=FakeProvider([turn("x")], digest="d2"), slot=e.slot, sandbox_ok=(True, ""))


def test_backend_down_is_exit_5(tmp_path):
    e = H.make_env(tmp_path)
    fp = FakeProvider([turn("x")])
    fp.healthy = lambda: False
    with pytest.raises(runner.NotRun, match="not answering"):
        runner.preflight_model(provider=fp, slot=e.slot, sandbox_ok=(True, ""))


def test_no_sandbox_is_exit_5(tmp_path):
    with pytest.raises(runner.NotRun, match="no sandbox"):
        runner.preflight_model(provider=FakeProvider([turn("x")]), slot=H.make_env(tmp_path).slot, sandbox_ok=(False, "gone"))


@pytest.mark.skipif(not available(), reason="needs sandbox-exec")
def test_execute_pass_writes_record_and_exit_0_and_report_teaches(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("ARAIL_DEV_DATA_DIR", str(tmp_path / "devdata"))
    e = H.make_env(tmp_path)
    from arail.dev.spec import load_spec
    spec = load_spec(H.spec_raw(), e.allow, now_slug="t")
    ready = runner.Ready(provider=FakeProvider(fix_add_script()), slot=e.slot, probe={"tool_mode": "native", "probe_digest": "sha256:x", "usable": True})
    res = runner.execute(spec, e.entry, ready, workdir_root=e.ws / "wt-root", workspace=e.ws, allowed_repos=[e.repo], ledger_path=e.ledger)
    assert res.exit_code == 0 and res.record_path.exists()
    monkeypatch.setattr("arail.dev.policy.load_allowlist", lambda *a, **k: e.allow)
    monkeypatch.setattr("arail.dev.ledger.ledger_path", lambda: e.ledger)
    assert cli.main(["report", spec.id]) == 0
    out = capsys.readouterr().out
    assert "verdict PASS" in out and "What the numbers mean" in out and "bar and why" in out and "the fault lives in" in out
    assert cli.main(["status"]) == 0 and "PASS" in capsys.readouterr().out


@pytest.mark.skipif(not available(), reason="needs sandbox-exec")
def test_report_for_a_failure_says_where_it_failed(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("ARAIL_DEV_DATA_DIR", str(tmp_path / "devdata"))
    e = H.make_env(tmp_path)
    from arail.dev.spec import load_spec
    spec = load_spec(H.spec_raw(), e.allow, now_slug="t")
    ready = runner.Ready(provider=FakeProvider([turn("plan"), turn("done"), turn("done")]), slot=e.slot,
                         probe={"tool_mode": "native", "probe_digest": "sha256:x", "usable": True})
    res = runner.execute(spec, e.entry, ready, workdir_root=e.ws / "wt-root", workspace=e.ws, allowed_repos=[e.repo], ledger_path=e.ledger)
    assert res.exit_code == 1 and res.outcome.verdict == loop.ESCALATION_NEEDED
    monkeypatch.setattr("arail.dev.ledger.ledger_path", lambda: e.ledger)
    cli.main(["report", spec.id])
    out = capsys.readouterr().out
    assert "Where it failed" in out and "trigger T6" in out and "failing acceptance id: unit" in out
    assert "last output lines (redacted):" in out and "test_add" in out


def test_status_marks_a_running_task_with_a_dead_pid_interrupted(tmp_path, monkeypatch, capsys):    # I-crash-1
    monkeypatch.setenv("ARAIL_DEV_DATA_DIR", str(tmp_path))
    d = tmp_path / "tasks" / "t-dead"
    d.mkdir(parents=True)
    (d / "state.json").write_text(json.dumps({"task_id": "t-dead", "status": "running", "pid": 99999999}))
    assert cli.main(["status"]) == 0
    assert "interrupted" in capsys.readouterr().out
    assert json.loads((d / "state.json").read_text())["status"] == "interrupted"


def test_arailctl_dev_arm_runs_this_checkout_and_exits_5_without_a_venv(tmp_path):
    env = {"PATH": os.environ["PATH"], "HOME": str(Path.home())}
    r = subprocess.run(["bash", str(REPO / "arailctl"), "dev", "status"], capture_output=True, text=True, cwd=str(tmp_path),
                       env={**env, "PYTHON": "/nonexistent/python"})
    assert r.returncode == 5 and "not run" in r.stderr
    r2 = subprocess.run(["bash", str(REPO / "arailctl"), "dev", "--help"], capture_output=True, text=True, cwd=str(tmp_path),
                        env={**env, "PYTHON": sys.executable, "ARAIL_DEV_DATA_DIR": str(tmp_path)})
    assert r2.returncode == 0 and "exit codes" in r2.stdout


@pytest.mark.skipif(not available(), reason="needs sandbox-exec")
def test_verify_and_continue_work_from_a_finished_task(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("ARAIL_DEV_DATA_DIR", str(tmp_path / "devdata"))
    e = H.make_env(tmp_path)
    monkeypatch.setenv("ARAIL_DEV_WORKSPACE", str(e.ws))
    from arail.dev import worktree
    from arail.dev.spec import load_spec
    monkeypatch.setattr("arail.dev.policy.load_allowlist", lambda *a, **k: e.allow)
    monkeypatch.setattr("arail.dev.ledger.ledger_path", lambda: e.ledger)
    spec = load_spec(H.spec_raw(), e.allow, now_slug="t")
    probe = {"tool_mode": "native", "probe_digest": "sha256:x", "usable": True}
    ready = runner.Ready(provider=FakeProvider(fix_add_script()), slot=e.slot, probe=probe)
    monkeypatch.setattr(worktree, "default_workdir", lambda repo: e.ws / "wt-root")
    res = runner.execute(spec, e.entry, ready, workdir_root=e.ws / "wt-root", workspace=e.ws, allowed_repos=[e.repo], ledger_path=e.ledger)
    assert res.exit_code == 0
    assert cli.main(["verify", spec.id]) == 0
    assert '"verifier": "PASS"' in capsys.readouterr().out
    # continue: a new task whose base is the old branch head, with the follow-up in its goal
    ready2 = runner.Ready(provider=FakeProvider([turn("x")]), slot=e.slot, probe=probe)
    monkeypatch.setattr(runner, "preflight_model", lambda *a, **k: ready2)
    monkeypatch.setattr(runner, "execute", lambda spec2, repo, rdy, **kw: (_ for _ in ()).throw(AssertionError((spec2.base, spec2.goal, spec2.slug))))
    with pytest.raises(AssertionError) as seen:
        cli.main(["continue", spec.id, "also handle negative numbers", "--yes"])
    base, goal, slug = seen.value.args[0]
    assert base == res.record["pinned"]["repo"]["head_commit"] and "Follow-up:\nalso handle negative numbers" in goal and slug.endswith("-c2")


@pytest.mark.skipif(not available(), reason="needs sandbox-exec")
def test_workspace_comes_from_one_root_and_the_rendered_profile_is_saved(tmp_path, monkeypatch):    # B1 (c), (d)
    monkeypatch.setenv("ARAIL_DEV_DATA_DIR", str(tmp_path / "devdata"))
    e = H.make_env(tmp_path)
    from arail.dev.spec import load_spec
    spec = load_spec(H.spec_raw(), e.allow, now_slug="t")
    ready = runner.Ready(provider=FakeProvider(fix_add_script()), slot=e.slot, probe={"tool_mode": "native", "probe_digest": "sha256:x", "usable": True})
    monkeypatch.setenv("ARAIL_DEV_WORKSPACE", str(tmp_path / "elsewhere"))
    with pytest.raises(runner.NotRun, match="not inside the workspace root"):
        runner.execute(spec, e.entry, ready, workdir_root=e.ws / "wt-root", allowed_repos=[e.repo], ledger_path=e.ledger)
    assert not (e.ws / "wt-root").exists()                                  # refused before anything was created
    monkeypatch.setenv("ARAIL_DEV_WORKSPACE", str(e.ws))
    res = runner.execute(spec, e.entry, ready, workdir_root=e.ws / "wt-root", allowed_repos=[e.repo], ledger_path=e.ledger)
    assert res.exit_code == 0, res.reason
    prof = (tmp_path / "devdata" / "tasks" / spec.id / "sandbox-profile.sb").read_text()
    assert f'(deny file-read-data (subpath "{e.ws}"))' in prof and "(deny network*)" in prof
    assert "sandbox-profile" not in json.dumps(res.record["pinned"]) and str(e.ws) not in json.dumps(res.record["pinned"])


def test_status_prints_the_effective_allowlist_and_whether_it_is_the_default(tmp_path, monkeypatch, capsys):   # deviation 4 condition
    monkeypatch.setenv("ARAIL_DEV_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("ARAIL_DEV_WORKSPACE", str(tmp_path / "ws"))
    e = H.make_env(tmp_path)
    monkeypatch.setattr("arail.dev.policy.load_allowlist", lambda *a, **k: e.allow)
    assert cli.main(["status"]) == 0
    out = capsys.readouterr().out
    assert "allowlist: default (this checkout only" in out and "qukaizen-arail" in out and f"workspace root: {tmp_path / 'ws'}" in out
    (tmp_path / "repos.yaml").write_text("repos: []\n")
    assert cli.main(["status"]) == 0
    assert "allowlist: lab/data/dev/repos.yaml" in capsys.readouterr().out


def test_status_warns_when_the_workspace_root_holds_no_other_repo(tmp_path, monkeypatch, capsys):          # review N3
    monkeypatch.setenv("ARAIL_DEV_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("ARAIL_DEV_WORKSPACE", str(tmp_path / "ws"))
    e = H.make_env(tmp_path)
    monkeypatch.setattr("arail.dev.policy.load_allowlist", lambda *a, **k: e.allow)
    assert cli.main(["status"]) == 0
    assert "warning: the workspace root holds no git repo besides" in capsys.readouterr().out
    (e.ws / "sibling" / ".git").mkdir(parents=True)
    assert cli.main(["status"]) == 0
    assert "warning" not in capsys.readouterr().out
    monkeypatch.setenv("ARAIL_DEV_WORKSPACE", str(e.repo))
    assert cli.main(["status"]) == 0
    assert "warning: the workspace root must be the folder that holds your repos" in capsys.readouterr().out
