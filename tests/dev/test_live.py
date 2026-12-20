"""Opt-in live test against the real local model: ``ARAIL_DEV_LIVE=1 pytest tests/dev/test_live.py``.

Needs a configured, reachable and probed slot (``lab/data/dev/slots.yaml`` and ``arailctl dev probe``). The model may or may
not solve the toy task; what is asserted is the contract: a terminal verdict, a record whose digest recomputes, and that a
PASS (if it happens) was confirmed by the independent verifier. Local and free; no cloud call is possible.
"""
from __future__ import annotations

import os
from pathlib import Path

import pytest

from arail.dev import loop, record, runner
from arail.dev.sandbox import available
from arail.dev.spec import load_spec
from tests.dev import helpers as H

pytestmark = [pytest.mark.skipif(os.getenv("ARAIL_DEV_LIVE") != "1", reason="set ARAIL_DEV_LIVE=1 to run against local Ollama"),
              pytest.mark.skipif(not available(), reason="needs sandbox-exec")]


def test_live_one_task_end_to_end(tmp_path, monkeypatch):
    # Slots and the stored probe live in the real dev data dir (the suite's conftest points ARAIL_DATA_DIR at a temp dir).
    real = os.getenv("ARAIL_DEV_DATA_DIR") or str(Path(__file__).resolve().parents[2] / "lab" / "data" / "dev")
    monkeypatch.setenv("ARAIL_DEV_DATA_DIR", real)
    try:
        ready = runner.preflight_model()
    except runner.NotRun as exc:
        pytest.skip(f"not ready: {exc}")
    e = H.make_env(tmp_path)
    spec = load_spec(H.spec_raw(limits={"turns": 16, "wall_s": 300}), e.allow, now_slug="live")
    res = runner.execute(spec, e.entry, ready, workdir_root=e.ws / "wt-root", workspace=e.ws, allowed_repos=[e.repo],
                         ledger_path=e.ledger, tasks_base=tmp_path / "tasks")
    o = res.outcome
    assert o.verdict in {loop.PASS, loop.FLAKY, loop.FAIL, loop.ESCALATION_NEEDED, loop.STOPPED_CAP}
    assert res.record_path and record.recompute_digest(res.record) == res.record["receipt_digest"]
    assert res.record["pinned"]["train_eligible"] is False and res.record["pinned"]["budget"]["cost_usd"] == "0.000000"
    if o.verdict == loop.PASS:
        assert o.verifier["verdict"] == "PASS" and res.exit_code == 0
