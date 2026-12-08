"""The task record: ``arail.dev-task/v1``, shaped like 3DEval's ``3d-eval.run/v1``.

``pinned`` is hashed; ``environment`` is not (times, durations, host, local paths). The digest is
``"sha256:" + sha256(canonical(pinned))`` with 3DEval's canonical rule, and ``pinned`` holds integers
only: decimals are strings, because 3DEval's ``receiptDigest`` refuses non-integers. Repos are named
by remote plus 40-hex commit; local paths appear only in ``environment``. Every record carries
``train_eligible: false``: nothing here is training data.
"""
from __future__ import annotations

import json
import os
import platform
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Optional

from arail.dev import loop, sandbox, teaching
from arail.dev.canon import NotCanonical, assert_integers_only, digest_of
from arail.dev.slots import dev_data_dir

SCHEMA = "arail.dev-task/v1"
HARNESS = {"name": "arail-dev", "version": "s1"}


class RecordError(RuntimeError):
    pass


def tasks_dir() -> Path:
    return dev_data_dir() / "tasks"


def task_dir(task_id: str) -> Path:
    return tasks_dir() / task_id


def interpreters(acceptance: list, tools: dict) -> dict:
    """Which program ran each acceptance command, resolved the way the sandbox resolves it, and its ``--version`` (review S8):
    a bare ``python`` is the repo's configured interpreter, else the one running ``dev``."""
    out = {}
    for a in acceptance:
        argv0 = sandbox.resolve_argv(list(a["argv"]), tools)[0]
        try:
            r = subprocess.run([argv0, "--version"], capture_output=True, text=True, timeout=15)
            ver = (r.stdout or r.stderr).strip().splitlines()[0][:80] if (r.stdout or r.stderr).strip() else f"exit {r.returncode}"
        except Exception as exc:  # noqa: BLE001
            ver = f"unknown ({type(exc).__name__})"
        out[a["id"]] = {"argv0": argv0, "version": ver}
    return out


def _unlocal(text: str, job: Any) -> str:
    """Local paths in free text become placeholders: ``pinned`` names no path on this machine."""
    for real, name in ((job.wt.path, "<worktree>"), (job.wt.repo_path, "<repo>"), (job.workspace, "<workspace>")):
        text = text.replace(str(real), name)
        text = text.replace(os.path.realpath(real), name)
    return text


def _harness() -> dict:
    root = Path(__file__).resolve().parents[3]
    try:
        sha = subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"], capture_output=True, text=True, timeout=15).stdout.strip()
        dirty = bool(subprocess.run(["git", "-C", str(root), "status", "--porcelain", "--untracked-files=no"],
                                    capture_output=True, text=True, timeout=15).stdout.strip())
    except Exception:  # noqa: BLE001
        sha, dirty = "", True
    return {**HARNESS, "git_sha": sha, "git_dirty": dirty}


def build_pinned(job: Any, out: loop.Outcome, summ: Optional[dict]) -> dict:
    spec, wt = job.spec, job.wt
    ver = out.verifier or {}
    base_ex = {r.id: r for r in out.baseline}
    fin_ex = {r.id: r for r in out.final}
    acceptance = []
    for a in spec.acceptance:
        b, f = base_ex.get(a.id), fin_ex.get(a.id)
        acceptance.append({
            "id": a.id, "kind": a.kind, "argv": list(a.argv), "cwd": a.cwd,
            "baseline_exit": b.exit_code if b else None, "loop_exit": f.exit_code if f else None,
            "verifier_exit": (ver.get("exits") or {}).get(a.id),
            "output_digests": {"baseline": b.output_digest if b else None, "loop": f.output_digest if f else None,
                               "verifier": (ver.get("output_digests") or {}).get(a.id)},
            "tests": {"baseline": b.tests if b else {}, "loop": f.tests if f else {}, "verifier": (ver.get("tests") or {}).get(a.id) or {},
                      "verifier_base": (ver.get("baseline_tests") or {}).get(a.id) or {}},
            "count_floor": (ver.get("count_floor") or {}).get(a.id) or (f.count_floor if f else "") or "not run",
            "count_floor_reason": (ver.get("floor_reason") or {}).get(a.id) or (f.floor_reason if f else ""),
        })
        if a.id in spec.owner_declared:
            acceptance[-1]["protection"] = "owner-declared"
    probe = job.probe or {}
    pinned = {
        "harness": _harness(),
        "spec_digest": spec.digest(),
        "repo": {"remote": job.repo.remote, "base_commit": wt.base, "head_commit": out.head, "branch": wt.branch,
                 "diff_digest": (summ or {}).get("diff_digest"), "files": (summ or {}).get("files", []),
                 "protected": {"globs": out.protected, "digest_base": out.protected_digest_base,
                               "digest_head": out.protected_digest_head}},
        "slots_used": [{"tier": job.slot.tier, "backend": job.slot.backend, "model": job.slot.model,
                        "model_digest": job.provider.model_digest or "unknown", "tool_mode": job.tool_mode,
                        "probe_digest": probe.get("probe_digest")}],
        "limits": dict(spec.limits),
        "sandbox_profile_digest": sandbox.template_digest(),
        "prompts_digest": loop.prompts_digest(),
        "acceptance": acceptance,
        "iterations": [{"n": i["iteration"], "tier": i["tier"], "model": i["model"], "turns": i["turns"],
                        "tokens_in": i["tokens_in"], "tokens_in_source": i["tokens_in_source"], "tokens_out": i["tokens_out"],
                        "result": i["result"], "escalation": i["escalation"], "ledger_line_digest": i["ledger_line_digest"]}
                       for i in out.iterations],
        "budget": {"caps": {"frontier_tokens": 0, "cost_usd": "0.000000"}, "frontier_tokens": 0,
                   "cost_usd": "0.000000", "cost_basis": "local"},
        "verdict": out.verdict,
        "swept_ignored": out.swept,
        "ignored_test_tree": list(ver.get("ignored_test_tree") or []),
        "changed_non_source": list(ver.get("changed_non_source") or []),
        "verdict_reason": _unlocal(out.reason, job),
        "teaching_digest": teaching.teaching_digest(),
        "train_eligible": False,
    }
    return pinned


def build_environment(job: Any, out: loop.Outcome, started: str, finished: str) -> dict:
    toks = sum(i["tokens_out"] for i in out.iterations)
    return {"started_at": started, "finished_at": finished, "wall_ms": out.wall_ms, "turns_total": out.turns,
            "redactions": out.redactions, "name_repairs": out.repairs, "rejected_tool_calls": out.tool_errors,
            "host": platform.node(), "os": platform.platform(), "python": sys.version.split()[0],
            "local": {"worktree": str(job.wt.path), "repo_path": str(job.wt.repo_path), "links": list(job.wt.links)},
            "verdict_reason_local": out.reason, "t4_line": out.t4_line, "t4_basis": out.t4_basis,
            "interpreters": interpreters([a.as_dict() for a in job.spec.acceptance], job.sandbox.tools),
            "sandbox_profile_text_digest": sandbox.profile_text_digest(job.sandbox.profile_text),
            "verifier_profile_text_digest": (out.verifier or {}).get("profile_digest"),
            "tokens_out_total": toks, "plan": out.plan, "failure_tail": out.failure_tail}


def write_record(job: Any, out: loop.Outcome, summ: Optional[dict], started: str, finished: str,
                 base_dir: Optional[Path] = None) -> tuple[Path, dict]:
    """Build and atomically write ``record.json``. Raises ``RecordError`` (a task ``error``) when ``pinned``
    holds a float or the file cannot be written."""
    pinned = build_pinned(job, out, summ)
    try:
        assert_integers_only(pinned)
        digest = digest_of(pinned)
    except NotCanonical as exc:
        raise RecordError(f"the record cannot be digested: {exc}") from exc
    rec = {"schema": SCHEMA, "pinned": pinned, "environment": build_environment(job, out, started, finished),
           "receipt_digest": digest}
    d = (base_dir or tasks_dir()) / job.spec.id
    try:
        d.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=d, prefix=".record-")
        with os.fdopen(fd, "w") as fh:
            json.dump(rec, fh, indent=1, sort_keys=True)
        os.replace(tmp, d / "record.json")
    except OSError as exc:
        raise RecordError(f"the record cannot be written: {exc}") from exc
    return d / "record.json", rec


def load_record(path: Path) -> dict:
    return json.loads(Path(path).read_text())


def recompute_digest(rec: dict) -> str:
    return digest_of(rec["pinned"])
