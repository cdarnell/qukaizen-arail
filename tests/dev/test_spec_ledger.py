"""Spec loader (exit 2 names the field; exit 1 for a repo that is not allowed) and the ledger."""
from __future__ import annotations

import json

import pytest

from arail.dev import ledger
from arail.dev.policy import PolicyError
from arail.dev.spec import SpecError, load_spec
from tests.dev import helpers as H


@pytest.fixture
def e(tmp_path):
    return H.make_env(tmp_path)


def load(e, **kw):
    return load_spec(H.spec_raw(**kw), e.allow, now_slug="t")


def test_valid_spec_normalises_and_digests(e):
    s = load(e, tags=["bugfix"], protected=["docs/**"])
    assert s.base == e.base and s.id == "t-fix-calc" and s.limits["turns"] == 40
    assert "docs/**" in s.protected and "**/conftest.py" in s.protected
    assert s.digest() == load(e, tags=["bugfix"], protected=["docs/**"]).digest()
    assert s.digest() != load(e, goal="something else").digest()


@pytest.mark.parametrize("kw,field", [
    ({"slug": "A_b"}, "slug"), ({"goal": ""}, "goal"), ({"goal": "x" * 4001}, "goal"), ({"tags": ["nonsense"]}, "tags"),
    ({"acceptance": []}, "acceptance"),
    ({"acceptance": [{"id": "a", "argv": ["curl", "http://x"]}]}, "acceptance[0].argv"),
    ({"acceptance": [{"id": "a", "kind": "3d-eval", "argv": ["python", "-m", "pytest"]}]}, "acceptance[0].kind"),
    ({"acceptance": [{"id": "a", "argv": ["python", "-m", "pytest"], "timeout_s": 901}]}, "acceptance[0].timeout_s"),
    ({"acceptance": [{"id": "a", "argv": ["python", "-m", "pytest"], "cwd": "../x"}]}, "acceptance[0].cwd"),
    ({"acceptance": [{"id": "a", "argv": ["python", "-m", "pytest"], "env": {"LD_PRELOAD": "x"}}]}, "acceptance[0].env"),
    ({"acceptance": [{"id": "a", "argv": ["python", "-m", "pytest"], "env": {"PYTHONPATH": "/etc"}}]}, "PYTHONPATH"),
    ({"limits": {"turns": 41}}, "limits.turns"), ({"limits": {"nope": 1}}, "limits.nope"),
    ({"frontier_tokens": 100}, "frontier_tokens"), ({"start_tier": "frontier"}, "start_tier"),
    ({"base": "no-such-ref"}, "base"), ({"env": {"prepare": [["rm", "-rf", "/"]]}}, "env.prepare[0]"),
])
def test_bad_spec_is_exit_2_and_names_the_field(e, kw, field):
    with pytest.raises(SpecError) as x:
        load(e, **kw)
    assert field in str(x.value)


def test_limits_may_only_be_lowered(e):
    assert load(e, limits={"turns": 10, "wall_s": 60}).limits["turns"] == 10


def test_repo_not_on_allowlist_is_exit_1(e):                                  # S-allow-1
    with pytest.raises(PolicyError) as x:
        load(e, repo="qukaizen-buddy")
    assert x.value.code == "repo_not_allowed"


def test_pipeline_spec_is_refused(e):                                          # S-allow-2
    with pytest.raises(PolicyError) as x:
        load(e, repo="qukaizen-pipeline")
    assert x.value.code == "pipeline_refused"


def test_goal_is_redacted(e):
    s = load(e, goal="use key sk-ant-api03-ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789 to fix it")
    assert "sk-ant" not in s.goal and s.goal_redactions >= 1


def test_ledger_lines_are_integers_and_strings_only_and_digestible(tmp_path):
    p = tmp_path / "l.jsonl"
    d = ledger.append({"task_id": "t", "iteration": 1, "tokens_in": 10, "result": "x"}, p)
    line = json.loads(p.read_text())
    assert line["schema"] == ledger.SCHEMA and d == ledger.digest(line)
    assert ledger.read_task("t", p) == [line] and ledger.read_task("other", p) == []


def test_ledger_refuses_floats_and_unwritable_paths(tmp_path):                # U-ledger-2
    with pytest.raises(ledger.LedgerError):
        ledger.append({"task_id": "t", "x": 1.5}, tmp_path / "l.jsonl")
    with pytest.raises(ledger.LedgerError):
        ledger.append({"task_id": "t"}, tmp_path)
