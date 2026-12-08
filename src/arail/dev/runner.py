"""Preflight and one task, start to record. Shared by ``arailctl dev`` and the bench."""
from __future__ import annotations

import json
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Optional

from arail.dev import loop, policy, probe as probe_mod, record, sandbox, worktree
from arail.dev.policy import RepoEntry
from arail.dev.provider import RouterProvider
from arail.dev.slots import Slot, SlotError, load_slots, pick_slot
from arail.dev.spec import TaskSpec

EXIT_PASS, EXIT_FAIL, EXIT_USAGE, EXIT_NOT_RUN, EXIT_INTERRUPTED = 0, 1, 2, 5, 130


class NotRun(Exception):
    """Exit 5: the task could not start and nothing was recorded."""


@dataclass
class Ready:
    provider: Any
    slot: Slot
    probe: dict


def preflight_model(tier: Optional[str] = None, *, provider: Any = None, slot: Optional[Slot] = None,
                    sandbox_ok: Optional[tuple] = None) -> Ready:
    """Sandbox self-test, a configured and enabled slot, a reachable backend, and a stored probe for this
    model digest that found the slot usable. Anything missing raises ``NotRun`` naming the fix."""
    ok, why = sandbox_ok if sandbox_ok is not None else sandbox.self_test()
    if not ok:
        raise NotRun(f"no sandbox: {why}. `arailctl dev` will not run model-influenced code without it")
    if slot is None:
        try:
            slot = pick_slot(load_slots(), tier)
        except SlotError as exc:
            raise NotRun(str(exc)) from exc
    provider = provider or RouterProvider(slot)
    if not provider.healthy():
        raise NotRun(f"the backend at {slot.endpoint} is not answering (is Ollama or llama-server running?)")
    digest = provider.current_digest()
    pr = probe_mod.latest_probe(slot, digest)
    if pr is None:
        raise NotRun(f"slot {slot.tier} ({slot.model}) is unprobed for model digest {digest or 'unknown'}: "
                     f"run `arailctl dev probe` first")
    if not pr.get("usable"):
        raise NotRun(f"the stored probe found {slot.model} unusable for tool calls (native and text both missed 20 of 20)")
    return Ready(provider=provider, slot=slot, probe=pr)


@dataclass
class Result:
    exit_code: int
    outcome: loop.Outcome
    record_path: Optional[Path]
    record: Optional[dict]
    reason: str


def execute(spec: TaskSpec, repo: RepoEntry, ready: Ready, *, workdir_root: Optional[Path] = None,
            workspace: Optional[Path] = None, allowed_repos: Optional[list] = None, links: Optional[list] = None,
            emit: Callable[[str], None] = lambda s: None, verify_fn: Optional[Callable] = None,
            ledger_path: Optional[Path] = None, tasks_base: Optional[Path] = None) -> Result:
    """One task: refuse before any change, create the worktree, run the loop, write the record."""
    started = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    if workspace is None:
        try:
            workspace = policy.workspace_for(repo.path)
        except policy.WorkspaceError as exc:
            raise NotRun(str(exc)) from exc
    try:
        policy.refuse_pipeline(repo.name, repo.path, repo.remote)
        policy.refuse_pipeline_repo(repo.path)
    except policy.PolicyError as exc:
        raise NotRun(f"refused ({exc.code}): {exc}") from exc
    branch = worktree.branch_name(repo, spec.slug)
    try:
        worktree.preflight(repo, branch, spec.base, spec.base_ref)
        wt = worktree.create(repo, spec.id, branch, spec.base, workdir_root=workdir_root, links=links)
    except worktree.Refused as exc:
        return Result(EXIT_FAIL, loop.Outcome(verdict=loop.REFUSED, reason=str(exc)), None, None, str(exc))
    sb = sandbox.TaskSandbox(wt.path, workspace, allowed_repos if allowed_repos is not None else [repo.path], tools=repo.tools)
    base = tasks_base or record.tasks_dir()
    state_dir = base / spec.id
    state_dir.mkdir(parents=True, exist_ok=True)
    (state_dir / "spec.json").write_text(json.dumps(spec.normalized(), sort_keys=True, indent=1))
    (state_dir / "sandbox-profile.sb").write_text(sb.profile_text)           # what actually ran, for a reviewer
    job = loop.Job(spec=spec, repo=repo, provider=ready.provider, tool_mode=ready.probe["tool_mode"], slot=ready.slot,
                   probe=ready.probe, sandbox=sb, wt=wt, state_dir=state_dir, workspace=workspace,
                   allowed_repos=allowed_repos if allowed_repos is not None else [repo.path], ledger_path=ledger_path,
                   verify_fn=verify_fn, emit=emit)
    try:
        out = loop.Loop(job).run()
    finally:
        sb.close()
    if out.verdict == loop.NOT_RUN:
        worktree.discard(wt)
        return Result(EXIT_NOT_RUN, out, None, None, out.reason)
    finished = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    try:
        summ = worktree.diff_summary(wt.path, wt.base)
    except Exception:  # noqa: BLE001
        summ = None
    try:
        path, rec = record.write_record(job, out, summ, started, finished, base_dir=base)
    except record.RecordError as exc:
        out.verdict, out.reason = loop.ERROR, str(exc)
        return Result(EXIT_FAIL, out, None, None, str(exc))
    code = loop.EXIT.get(out.verdict, EXIT_FAIL)
    return Result(code, out, path, rec, out.reason)
