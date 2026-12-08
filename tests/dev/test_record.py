"""Task record, integers-only digest, legend coverage (R-digest-1 is in test_digest_golden.py)."""
from __future__ import annotations

import json
import re

import pytest

from arail.dev import canon, ledger, loop, record, teaching
from arail.dev.provider import FakeProvider
from arail.dev.sandbox import available
from tests.dev import helpers as H
from tests.dev.test_loop import fix_add_script

pytestmark = pytest.mark.skipif(not available(), reason="needs sandbox-exec")


@pytest.fixture
def done(tmp_path):
    e = H.make_env(tmp_path)
    j = H.make_job(e, FakeProvider(fix_add_script()))
    out = loop.Loop(j).run()
    from arail.dev import worktree
    summ = worktree.diff_summary(j.wt.path, j.wt.base)
    path, rec = record.write_record(j, out, summ, "2026-12-02T00:00:00Z", "2026-12-02T00:01:00Z", base_dir=tmp_path / "tasks")
    return e, j, out, path, rec


def test_record_is_written_with_a_recomputable_digest(done):
    e, j, out, path, rec = done
    assert out.verdict == loop.PASS and path.name == "record.json"
    on_disk = json.loads(path.read_text())
    assert on_disk["schema"] == "arail.dev-task/v1" and on_disk["receipt_digest"] == record.recompute_digest(on_disk)
    p = on_disk["pinned"]
    assert p["verdict"] == "PASS" and p["train_eligible"] is False and p["budget"]["cost_usd"] == "0.000000"
    assert p["budget"]["cost_basis"] == "local" and p["budget"]["frontier_tokens"] == 0
    assert p["repo"]["base_commit"] == j.wt.base and re.fullmatch(r"[0-9a-f]{40}", p["repo"]["head_commit"])
    assert p["acceptance"][0]["baseline_exit"] != 0 and p["acceptance"][0]["loop_exit"] == 0 and p["acceptance"][0]["verifier_exit"] == 0
    assert p["iterations"][0]["ledger_line_digest"] == ledger.digest(ledger.read_task(j.spec.id, e.ledger)[0])
    assert p["teaching_digest"] == teaching.teaching_digest() and p["spec_digest"] == j.spec.digest()


def test_a_change_to_pinned_changes_the_digest_and_environment_is_not_hashed(done):
    *_, rec = done
    d0 = record.recompute_digest(rec)
    rec["environment"]["wall_ms"] = 123456
    assert record.recompute_digest(rec) == d0
    rec["pinned"]["verdict"] = "FAIL"
    assert record.recompute_digest(rec) != d0


def test_pinned_has_no_local_paths_and_no_floats(done):
    e, j, out, path, rec = done
    blob = json.dumps(rec["pinned"])
    assert str(e.root) not in blob and str(j.wt.path) not in blob
    canon.assert_integers_only(rec["pinned"])


def test_floats_in_pinned_are_refused_and_the_task_errors(done, tmp_path):
    e, j, out, *_ = done
    out.iterations[0] = {**out.iterations[0], "tokens_in": 1.5}
    with pytest.raises(record.RecordError, match="float"):
        record.write_record(j, out, None, "a", "b", base_dir=tmp_path / "x")


def test_every_numeric_field_has_a_legend_entry(done):
    e, j, out, path, rec = done
    lines = ledger.read_task(j.spec.id, e.ledger)
    missing = set()
    for line in lines:
        missing |= teaching.numeric_paths({k: v for k, v in line.items() if k != "schema"}) - set(teaching.TEACHING)
    missing |= teaching.numeric_paths(rec["pinned"]) - set(teaching.TEACHING)
    missing |= teaching.numeric_paths({"environment": rec["environment"]}) - set(teaching.TEACHING)
    assert missing == set()
    for key, t in teaching.TEACHING.items():
        assert all(t[k].strip() for k in ("meaning", "threshold", "out_of_range", "failure_lives_in")), key


def test_numeric_paths_helper_ignores_bools_and_strings():
    assert teaching.numeric_paths({"a": True, "b": "1", "c": [1, {"d": 2.5}], "e": None}) == {"c[]", "c[].d"}


def test_the_record_names_the_interpreter_that_ran_each_acceptance_command(done):      # review S8
    import sys
    e, j, out, path, rec = done
    it = rec["environment"]["interpreters"]["unit"]
    assert it["argv0"] == sys.executable and it["version"].startswith("Python 3.")


def test_the_record_carries_the_t4_line_and_how_it_was_derived(done):
    e, j, out, path, rec = done
    assert rec["environment"]["t4_line"] == 3072 and "0.75 x declared window 4096" in rec["environment"]["t4_basis"]


def test_a_local_path_in_the_verdict_reason_stays_out_of_pinned(done, tmp_path):
    e, j, out, *_ = done
    out.reason = f"cannot continue in {j.wt.path}/src and {j.wt.repo_path}"
    path, rec = record.write_record(j, out, None, "a", "b", base_dir=tmp_path / "x2")
    assert str(j.wt.path) not in json.dumps(rec["pinned"]) and str(j.wt.repo_path) not in json.dumps(rec["pinned"])
    assert "<worktree>/src" in rec["pinned"]["verdict_reason"]
    assert str(j.wt.path) in rec["environment"]["verdict_reason_local"]                   # the full text is kept where paths belong
