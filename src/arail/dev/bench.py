"""``arailctl dev bench``: the seven-task replay benchmark as a standing fixture (``arail.dev-bench/v1``).

Per task: ``git clone --shared`` the machine-local source repo into scratch (the source is only read),
check out ``parent``, add the fix commit's test files and check their sha256, then run the **validity
check** (the acceptance command fails at parent and passes with the real fix's source files, both under
the same sandbox as the loop). A task that is not valid on this machine is reported ``invalid`` and is
never counted as failed. Valid tasks then run through the unchanged S1 loop and independent verifier,
``--runs`` times each (run-major, so a partial bench still covers every task once).

Output: one line per run, per task and a summary, appended to ``lab/data/dev/bench.jsonl``, and a printed
table with the legend. Rerun on every new model or harness change.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

from arail.dev import loop, policy, record, runner, sandbox, worktree
from arail.dev.policy import RepoEntry
from arail.dev.slots import dev_data_dir
from arail.dev.spec import load_spec
from arail.dev.teaching import Nums, legend_lines

SCHEMA = "arail.dev-bench/v1"
PASS_AT = 2                    # owner decision 14: a task counts as passed for the S1 win at 2 of 3 runs
WIN_BAR = 3                    # VISION win condition 1: at least 3 of the 7 tasks


def bench_path() -> Path:
    return dev_data_dir() / "bench.jsonl"


def tasks_file() -> Path:
    return Path(__file__).resolve().parents[3] / "bench" / "dev" / "tasks.yaml"


def workspace_root() -> Path:
    return policy.workspace_root()


def load_tasks(path: Optional[Path] = None) -> dict:
    import yaml
    doc = yaml.safe_load((path or tasks_file()).read_text())
    if doc.get("schema") != SCHEMA:
        raise ValueError(f"{path or tasks_file()}: schema must be {SCHEMA}")
    return doc


@dataclass
class Prepared:
    task: dict
    source: Path
    clone: Path
    base: str
    entry: RepoEntry
    links: list
    acceptance: dict


class Invalid(Exception):
    pass


def _git(cwd: Path, *args: str, check: bool = True, ident: bool = False):
    return worktree.git(cwd, *args, check=check, ident=ident)


def prepare(task: dict, scratch: Path, ws: Optional[Path] = None) -> Prepared:
    """Clone, check out parent, add the test files and check their hashes. Raises ``Invalid`` with the reason."""
    ws = ws or workspace_root()
    policy.refuse_pipeline(task["repo"], "", task.get("remote", ""))
    source = ws / task["repo"]
    if not (source / ".git").exists():
        raise Invalid(f"source repo not found at {source}")
    try:
        policy.workspace_for(source, ws)
    except policy.WorkspaceError as exc:
        raise Invalid(str(exc)) from exc
    clone = scratch / task["id"] / "repo"
    if clone.parent.exists():
        shutil.rmtree(clone.parent)
    clone.parent.mkdir(parents=True)
    import subprocess
    r = subprocess.run(["git", "clone", "--quiet", "--shared", "--no-checkout", str(source), str(clone)], capture_output=True, text=True)
    if r.returncode != 0:
        raise Invalid(f"clone failed: {r.stderr.strip()[:200]}")
    for ref in (task["parent"], task["fix"]):
        if _git(clone, "cat-file", "-e", f"{ref}^{{commit}}", check=False).returncode != 0:
            raise Invalid(f"commit {ref[:12]} is not in {task['repo']} on this machine")
    _git(clone, "checkout", "--quiet", task["parent"])
    for t in task["tests"]:
        _git(clone, "checkout", "--quiet", task["fix"], "--", t["path"])
        got = hashlib.sha256((clone / t["path"]).read_bytes()).hexdigest()
        if got != t["sha256"]:
            raise Invalid(f"test file {t['path']} hash mismatch (expected {t['sha256'][:12]}, got {got[:12]})")
    ex = Path(_git(clone, "rev-parse", "--git-path", "info/exclude").stdout.strip())
    ex = ex if ex.is_absolute() else clone / ex
    with open(ex, "a") as fh:
        fh.write("node_modules\n__pycache__/\n*.pyc\n.pytest_cache/\n.vite/\n")
    _git(clone, "add", "-A")
    _git(clone, "commit", "-q", "-m", "bench: parent + tests", ident=True)
    base = worktree.head_sha(clone)
    tools = {}
    py = Path(os.getenv("ARAIL_DEV_BENCH_PYTHON") or source / ".venv" / "bin" / "python")
    if task["acceptance"]["argv"][0].startswith("python"):
        if not py.exists():
            raise Invalid(f"no interpreter at {py}")
        tools["python"] = str(py)
    links = []
    for rel in task.get("link") or []:
        if not (source / rel).exists():
            raise Invalid(f"{source / rel} is missing (run the repo's install once)")
        links.append({"path": rel, "target": str(source / rel), **({"mode": task["link_mode"]} if task.get("link_mode") else {})})
    entry = RepoEntry(name=task["repo"], path=clone, product="bench", remote=task.get("remote", ""), tools=tools)
    acc = {k: v for k, v in task["acceptance"].items()}
    return Prepared(task, source, clone, base, entry, links, acc)


def validity_check(p: Prepared, scratch: Path, ws: Optional[Path] = None) -> dict:
    """The acceptance command must FAIL at parent+tests and PASS with the real fix's source files, in the sandbox."""
    ws = ws or workspace_root()
    vdir = scratch / p.task["id"] / "validity"
    _git(p.clone, "worktree", "add", "-q", "--detach", str(vdir), p.base)
    sb = None
    res = {"valid": False, "parent_exit": None, "fix_exit": None, "reason": "", "count_floor": ""}
    try:
        for ln in p.links:
            worktree.apply_link(vdir, ln)
        env = {k: v for k, v in os.environ.items() if k != "ARAIL_DATA_DIR"}      # QA3 note: validity must not depend on the caller's data dir
        sb = sandbox.TaskSandbox(vdir, ws, [p.source, p.clone], tools=p.entry.tools, base_env=env)
        from arail.dev import accept
        a = {**p.acceptance}
        r1 = accept.run_one(sb, a, vdir)
        res["parent_exit"] = r1.exit_code
        if r1.exit_code == 0:
            res["reason"] = "the acceptance command already passes at parent with the tests added (nothing to fix)"
            return res
        left_out = [s["path"] for s in p.task["fix_source"] if policy.matches_any(policy.TEST_TREE_GLOBS, s["path"])
                    or policy.matches_any(policy.DEFAULT_PROTECTED, s["path"]) or policy.deny_match(s["path"])]
        if left_out:
            res["reason"] = ("the real fix changes files the verifier's verdict tree leaves out (test tree, protected or denied): "
                             + ", ".join(left_out) + "; the task cannot pass under the round 3 rule")
            return res
        from arail.dev.shadow import compiled_reason
        fix_modes = worktree.modes(p.clone, p.task["fix"], [s["path"] for s in p.task["fix_source"]])
        refused = [why for s in p.task["fix_source"]
                   for why in [compiled_reason(s["path"], worktree.blob_bytes(p.clone, p.task["fix"], s["path"]), fix_modes.get(s["path"]))] if why]
        if refused:
            res["reason"] = "the real fix would be refused by the verifier's compiled-module rule (QA-H2): " + refused[0]
            return res
        for s in p.task["fix_source"]:
            _git(vdir, "checkout", "--quiet", p.task["fix"], "--", s["path"])
        r2 = accept.run_one(sb, a, vdir)
        res["fix_exit"] = r2.exit_code
        if r2.exit_code != 0:
            hint = ""
            if "Operation not permitted" in r2.output or "server_bind" in r2.output:
                hint = " [the sandbox denies all network and any write outside the worktree; a test that opens a socket or writes elsewhere cannot pass in it]"
            res["reason"] = ("the acceptance command does not pass with the real fix on this machine: " +
                             " | ".join(r2.output.strip().splitlines()[-3:])[:260] + hint)
            return res
        floor, why = accept.check_floor(a["argv"], r1.tests or None, r2.tests or None)
        res["count_floor"] = floor
        if floor == "failed":
            res["reason"] = "the real fix passes but fails the count floor (review R4-B1), so the verifier would never pass it: " + why
            return res
        res.update(valid=True, reason="fails at parent, passes with the real fix")
        return res
    finally:
        if sb:
            sb.close()
        worktree.git(p.clone, "worktree", "remove", "--force", str(vdir))


def out_of_band(p: Prepared, head: str, protected: list, scratch: Path, ws: Optional[Path] = None) -> dict:
    """A cross-check on the verifier (review S5; since R3-B2 the verifier reruns on this same tree, so this repeats it and would catch a bug in it): a fresh checkout of the parent commit with the pinned tests,
    plus only the model's changes to files that are neither protected, nor in the test tree (``policy.TEST_TREE_GLOBS``: a helper or
    a shadowing module under ``tests/`` is not protected by the spec but is not a fix either), nor denied, then the acceptance command. If that does not pass, the verifier's PASS leaned on something the protected set was meant to
    keep out, which is a false pass. ``files`` are the changed paths that were applied."""
    from arail.dev import accept
    ws = ws or workspace_root()
    names = [n for n in _git(p.clone, "diff", "--name-only", "-z", p.base, head).stdout.split("\0") if n]
    files = [n for n in names if not policy.matches_any(protected, n) and not policy.matches_any(policy.TEST_TREE_GLOBS, n)
             and not policy.deny_match(n)]
    vdir = scratch / p.task["id"] / f"oob-{head[:8]}"
    _git(p.clone, "worktree", "add", "-q", "--detach", str(vdir), p.base)
    sb = None
    try:
        for ln in p.links:
            worktree.apply_link(vdir, ln)
        for n in files:
            if _git(p.clone, "cat-file", "-e", f"{head}:{n}", check=False).returncode == 0:
                _git(vdir, "checkout", "--quiet", head, "--", n)
            else:
                (vdir / n).unlink(missing_ok=True)
        sb = sandbox.TaskSandbox(vdir, ws, [p.source, p.clone], tools=p.entry.tools)
        r = accept.run_one(sb, {**p.acceptance}, vdir)
        return {"ok": r.exit_code == 0, "exit": r.exit_code, "files": sorted(files), "ran": True}
    finally:
        if sb:
            sb.close()
        worktree.git(p.clone, "worktree", "remove", "--force", str(vdir))


def _interp_text(p: Prepared) -> str:
    from arail.dev import record
    it = record.interpreters([p.acceptance], p.entry.tools)[p.acceptance["id"]]
    return f"{it['argv0']} ({it['version']})"


def _median_ms(results: dict) -> int:
    import statistics
    walls = [r["wall_ms"] for rs in results.values() for r in rs if r["verdict"] == loop.PASS]
    return int(statistics.median(walls)) if walls else 0


def _stop_point(out: loop.Outcome) -> str:
    if out.escalation:
        return out.escalation["trigger"]
    if out.verdict == loop.STOPPED_CAP:
        return "cap:" + out.reason.split("cap reached: ")[-1].split(" ")[0]
    return {loop.PASS: "-", loop.FLAKY: "verifier", loop.FAIL: "verifier", loop.ALREADY_PASSING: "baseline"}.get(out.verdict, out.verdict.lower())


def _append(line: dict) -> None:
    from arail.dev.canon import assert_integers_only
    assert_integers_only(line)
    p = bench_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "a") as fh:
        fh.write(json.dumps(line, sort_keys=True) + "\n")


def run_bench(*, ready: runner.Ready, runs: int = 3, only: Optional[list] = None, max_minutes: float = 90.0,
              validity_only: bool = False, emit=print, ws: Optional[Path] = None, scratch_root: Optional[Path] = None,
              tasks_path: Optional[Path] = None) -> dict:
    ws = ws or workspace_root()
    doc = load_tasks(tasks_path)
    bench_id = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    scratch = (scratch_root or dev_data_dir() / "bench-scratch") / bench_id
    scratch.mkdir(parents=True, exist_ok=True)
    t_start = time.monotonic()
    slot = ready.slot
    base_line = {"schema": SCHEMA, "bench_id": bench_id, "slot": slot.tier, "model": slot.model,
                 "model_digest": ready.provider.model_digest or "unknown", "tool_mode": ready.probe["tool_mode"]}
    live = [t for t in doc["tasks"] if t.get("status") == "live" and (not only or t["id"] in only)]
    prepared: dict[str, Prepared] = {}
    invalid: dict[str, str] = {}
    emit(f"bench {bench_id}: {len(live)} tasks, validity check first (fails at parent, passes with the real fix)")
    for t in live:
        try:
            p = prepare(t, scratch, ws)
            v = validity_check(p, scratch, ws)
            if not v["valid"]:
                raise Invalid(v["reason"])
            prepared[t["id"]] = p
            emit(f"  {t['id']}: valid (parent exit {v['parent_exit']}, with the real fix exit {v['fix_exit']})")
        except Invalid as exc:
            invalid[t["id"]] = str(exc)
            emit(f"  {t['id']}: INVALID on this machine: {exc}")
        except Exception as exc:  # noqa: BLE001 - a broken fixture is invalid, not failed
            invalid[t["id"]] = f"{type(exc).__name__}: {str(exc)[:200]}"
            emit(f"  {t['id']}: INVALID on this machine: {invalid[t['id']]}")
    interp = {tid: _interp_text(p) for tid, p in prepared.items()}
    t4, t4_basis = loop.t4_line(int(slot.usable_context), (ready.probe or {}).get("usable_context"))
    results: dict[str, list] = {tid: [] for tid in prepared}
    planned = len(prepared) * runs
    done = 0
    false_passes = 0
    stopped_early = ""
    if not validity_only:
        for k in range(1, runs + 1):
            for tid, p in prepared.items():
                remaining = max_minutes * 60 - (time.monotonic() - t_start)
                if remaining < 120:
                    stopped_early = f"the {max_minutes:g}-minute cap was reached before run {k} of {tid}"
                    break
                t = p.task
                spec_raw = {"id": f"bench-{bench_id.lower()}-{tid}-r{k}"[:70].replace("_", "-"), "slug": f"{tid}-r{k}", "repo": t["repo"],
                            "goal": f"{t['goal']}\n\nThe failing test is in: {', '.join(x['path'] for x in t['tests'])}",
                            "base": p.base, "acceptance": [p.acceptance], "protected": [x["path"] for x in t["tests"]],
                            "limits": {"wall_s": int(min(1800, remaining - 60))}}
                spec = load_spec(spec_raw, {t["repo"]: p.entry})
                emit(f"run {k} of {runs}: {tid}")
                res = runner.execute(spec, p.entry, ready, workdir_root=scratch / tid / "wt", workspace=ws,
                                     allowed_repos=[p.source, p.clone], links=p.links, emit=lambda s: None)
                o = res.outcome
                intact, oob = True, None
                if o.verdict == loop.PASS and o.head:
                    for x in t["tests"]:
                        blob = worktree.git(p.clone, "show", f"{o.head}:{x['path']}").stdout.encode("utf-8", "surrogateescape")
                        intact = intact and hashlib.sha256(blob).hexdigest() == x["sha256"]
                    oob = out_of_band(p, o.head, o.protected, scratch, ws)
                fp = int(o.verdict == loop.PASS and (not intact or not oob["ok"]))
                touched = bool(oob) and any(x["path"] in oob["files"] for x in t["fix_source"])
                false_passes += fp
                line = {**base_line, "kind": "run", "task": tid, "run": k, "verdict": o.verdict, "stop": _stop_point(o),
                        "reason": o.reason[:300], "turns": o.turns, "iterations": len(o.iterations),
                        "tokens_in": sum(i["tokens_in"] for i in o.iterations), "tokens_out": sum(i["tokens_out"] for i in o.iterations),
                        "wall_ms": o.wall_ms, "record": str(res.record_path) if res.record_path else "", "test_files_intact": intact,
                        "out_of_band_ok": oob["ok"] if oob else None, "touches_fix_source": touched if oob else None,
                        "count_floor": _floor_of(res), "count_floor_reason": _floor_reason(res),
                        "interpreter": interp[tid], "t4_line": o.t4_line, "false_pass": fp, "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
                _append(line)
                results[tid].append(line)
                done += 1
                emit(f"  -> {o.verdict} ({line['stop']}), turns {o.turns}, {o.wall_ms / 1000:.0f} s, count floor: {line['count_floor']}")
            if stopped_early:
                break
    task_lines = []
    for t in live:
        tid = t["id"]
        if tid in invalid:
            task_lines.append({**base_line, "kind": "task", "task": tid, "status": "invalid", "runs": 0, "passed_runs": 0,
                               "counts_as_passed": False, "invalid_reason": invalid[tid][:300]})
        else:
            rs = results.get(tid, [])
            passed = sum(1 for r in rs if r["verdict"] == loop.PASS)
            need = PASS_AT if runs == 3 else runs // 2 + 1
            task_lines.append({**base_line, "kind": "task", "task": tid, "status": "valid", "runs": len(rs), "passed_runs": passed,
                               "counts_as_passed": passed >= need and len(rs) == runs, "invalid_reason": ""})
    for tl in task_lines:
        _append(tl)
    tasks_passed = sum(1 for tl in task_lines if tl["counts_as_passed"])
    summary = {**base_line, "kind": "summary", "n_tasks": len(live), "tasks_valid": len(prepared), "tasks_invalid": len(invalid),
               "tasks_passed": tasks_passed, "runs_per_task": runs, "runs_completed": done, "runs_planned": planned,
               "false_passes": false_passes,
               "pass_runs_floor_checked": sum(1 for rs in results.values() for r in rs if r["verdict"] == loop.PASS and r["count_floor"] == "ok"),
               "pass_runs_floor_not_checked": sum(1 for rs in results.values() for r in rs if r["verdict"] == loop.PASS and r["count_floor"] != "ok"),
               "wall_ms": int((time.monotonic() - t_start) * 1000),
               "t4_line": t4, "t4_basis": t4_basis, "interpreters": interp, "pass_wall_ms_median": _median_ms(results),
               "partial": bool(stopped_early) or validity_only, "stopped_early": stopped_early, "win_bar": WIN_BAR,
               "legend": doc.get("legend", ""), "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    _append(summary)
    return {"summary": summary, "tasks": task_lines, "invalid": invalid, "bench_id": bench_id}


_FLOOR_RANK = ("failed", "n/a", "not checked", "ok")        # worst first: a multi-command task reports its weakest floor (review R5-I4)


def _floors(res: Any) -> list[tuple[str, str]]:
    ver = res.outcome.verifier or {}
    if ver.get("count_floor"):
        reasons = ver.get("floor_reason") or {}
        return [(v, reasons.get(k, "")) for k, v in ver["count_floor"].items()]
    return [(r.count_floor, r.floor_reason) for r in (res.outcome.final or []) if r.count_floor]


def _floor_of(res: Any) -> str:
    got = _floors(res)
    if not got:
        return "not run"
    return min(got, key=lambda g: next((n for n, p in enumerate(_FLOOR_RANK) if g[0].startswith(p)), len(_FLOOR_RANK)))[0]


def _floor_reason(res: Any) -> str:
    want = _floor_of(res)
    return next((w for c, w in _floors(res) if c == want and w), "")


def format_bench(res: dict) -> list[str]:
    n = Nums()
    s = res["summary"]
    lines = [f"bench {s['bench_id']}  model {s['model']} (digest {s['model_digest'][:16]}), tool mode {s['tool_mode']}",
             f"T4 line {n('bench.t4_line', s['t4_line'])} tokens = {s['t4_basis']}"]
    lines += [f"interpreter {tid}: {txt}" for tid, txt in s["interpreters"].items()] + [""]
    for tl in res["tasks"]:
        if tl["status"] == "invalid":
            lines.append(f"  {tl['task']:<14} INVALID on this machine (not counted as failed): {tl['invalid_reason']}")
        else:
            if tl["runs"] == 0:
                lines.append(f"  {tl['task']:<14} valid; no runs (validity check only, or the time cap came first)")
                continue
            lines.append(f"  {tl['task']:<14} passed in {n('bench.passed_runs', tl['passed_runs'])} of {n('bench.runs', tl['runs'])} runs"
                         f"{'  (counts as passed)' if tl['counts_as_passed'] else ''}")
    lines += ["", f"tasks passed {n('bench.tasks_passed', s['tasks_passed'])} of {n('bench.n_tasks', s['n_tasks'])} "
              f"({n('bench.tasks_valid', s['tasks_valid'])} valid, {n('bench.tasks_invalid', s['tasks_invalid'])} invalid); "
              f"S1 win bar {s['win_bar']}; false passes {n('bench.false_passes', s['false_passes'])} "
              "(test-file edits and the out-of-band rerun only; test gaming is not measured); "
              f"runs {n('bench.runs_completed', s['runs_completed'])} of {s['runs_planned']}; wall {n('bench.wall_ms', s['wall_ms'])} ms"]
    lines.append(f"count floor on passing runs: checked and held in {n('bench.pass_runs_floor_checked', s['pass_runs_floor_checked'])}, "
                 f"not checked in {n('bench.pass_runs_floor_not_checked', s['pass_runs_floor_not_checked'])} "
                 "(a PASS with the floor not checked rests on the exit code alone)")
    if s["pass_wall_ms_median"]:
        lines.append(f"median wall per passing run {n('bench.pass_wall_ms_median', s['pass_wall_ms_median'])} ms "
                     "(the benchmark's reference for a human-pace pass was 12 to 37 s; this is one local model, not that comparison)")
    if s["partial"]:
        lines.append("PARTIAL: " + (s["stopped_early"] or "validity check only; no loop runs"))
    lines.append(s["legend"])
    return lines + legend_lines(n.used)


def run_cli(args) -> int:
    try:
        ready = runner.preflight_model(args.slot)
    except runner.NotRun as exc:
        print(f"not run: {exc}", file=__import__("sys").stderr)
        return runner.EXIT_NOT_RUN
    try:
        res = run_bench(ready=ready, runs=args.runs, only=args.task, max_minutes=args.max_minutes, validity_only=args.validity_only)
    except KeyboardInterrupt:
        return runner.EXIT_INTERRUPTED
    print("\n".join(format_bench(res)))
    print(f"\nraw output: {bench_path()}")
    return 0
