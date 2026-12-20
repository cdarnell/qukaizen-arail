"""``arailctl dev`` verbs. Exit codes (additive to docs/cli.md): 0 verified PASS; 1 finished without PASS, or a
policy refusal; 2 usage or invalid spec; 5 not run, nothing recorded; 130 interrupted."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shlex
import subprocess
import sys
import time
from pathlib import Path
from typing import Optional

from arail.dev import loop, policy, probe as probe_mod, record, report, runner, sandbox, worktree
from arail.dev.policy import PolicyError
from arail.dev.provider import RouterProvider
from arail.dev.slots import SlotError, dev_data_dir, load_slots, pick_slot
from arail.dev.spec import SpecError, load_spec

USAGE = """usage: arailctl dev <verb>
  "<goal>" --accept "<argv>" [--accept ...] [--protect <glob>] [--tag bugfix] [--repo name] [--base ref] [--yes]
  run <spec.yaml> [--yes]          run a task spec (arail.dev-task-spec/v1)
  continue <task> "<more>"         a new task from that branch's head
  probe [<tier>]                   does this model, at this digest, survive an agent loop's tool calls?
  status                           tasks and their states
  report <task>                    the verdict, every number with its legend, and where it failed
  verify <task>                    rerun the independent verifier on a task's branch
  bench [--slot <tier>] [--runs 3] [--task <id> ...]
  queue ..., budget ...            not in S1 (S3 and S2)
exit codes: 0 verified PASS | 1 finished without PASS or refused | 2 usage or invalid spec | 5 not run | 130 interrupted"""

_ENV_TOKEN = re.compile(r"^[A-Z_][A-Z0-9_]*=")


def _err(msg: str) -> None:
    print(msg, file=sys.stderr)


def parse_accept(text: str, idx: int, cwd: str = ".") -> dict:
    """``"PYTHONPATH=src python -m pytest tests/x.py"`` -> an acceptance dict (leading VAR=val tokens become env)."""
    toks = shlex.split(text)
    env = {}
    while toks and _ENV_TOKEN.match(toks[0]):
        k, _, v = toks.pop(0).partition("=")
        env[k] = v
    out = {"id": f"check{idx}", "kind": "test", "argv": toks, "cwd": cwd, "timeout_s": 300}
    if env:
        out["env"] = env
    return out


def find_repo(allow: dict[str, policy.RepoEntry], name: Optional[str]) -> policy.RepoEntry:
    if name:
        if name not in allow:
            raise PolicyError("repo_not_allowed", f"repo {name!r} is not on the allowlist ({', '.join(allow)})")
        return allow[name]
    pwd = os.environ.get("INVOCATION_PWD") or os.getcwd()
    top = subprocess.run(["git", "-C", pwd, "rev-parse", "--show-toplevel"], capture_output=True, text=True).stdout.strip()
    for e in allow.values():
        if top and os.path.realpath(top) == os.path.realpath(e.path):
            return e
    raise PolicyError("repo_not_allowed", f"{pwd} is not inside an allowlisted repo ({', '.join(allow)}); pass --repo")


def _slug(goal: str) -> str:
    words = re.sub(r"[^a-z0-9]+", " ", goal.lower()).split()[:5]
    return ("-".join(words) or "task")[:30].strip("-") + "-" + hashlib.sha256(f"{goal}{time.time()}".encode()).hexdigest()[:4]


def _confirm(spec, yes: bool) -> bool:
    print(f"task {spec.id} on {spec.repo} at {spec.base[:12]}\n  goal: {spec.goal[:300]}")
    for a in spec.acceptance:
        print(f"  accept {a.id}: {' '.join(a.argv)}" + ("  [protection: owner-declared]" if a.id in spec.owner_declared else ""))
    print(f"  caps: {spec.limits['iterations']} iterations, {spec.limits['turns']} turns, {spec.limits['wall_s']} s; frontier: none; "
          "the agent never pushes or merges")
    if yes or not sys.stdin.isatty():
        return True
    return input("proceed? [y/N] ").strip().lower() in ("y", "yes")


def _run_spec(raw: dict, args, allow) -> int:
    try:
        spec = load_spec(raw, allow, now_slug=time.strftime("%Y%m%d%H%M%S"))
    except SpecError as exc:
        _err(f"invalid spec: {exc}")
        return runner.EXIT_USAGE
    except PolicyError as exc:
        _err(f"refused ({exc.code}): {exc}")
        return runner.EXIT_FAIL
    for w in spec.warnings:
        _err(f"warning: {w}")
    if set(spec.tags) & {"planning", "architecture"}:
        _err("not run: tag planning/architecture needs a frontier plan step (T3); S1 has no frontier slot")
        return runner.EXIT_NOT_RUN
    if not _confirm(spec, getattr(args, "yes", False)):
        _err("not confirmed; nothing was run")
        return runner.EXIT_NOT_RUN
    try:
        ready = runner.preflight_model(getattr(args, "tier", None) or spec.start_tier)
    except runner.NotRun as exc:
        _err(f"not run: {exc}")
        return runner.EXIT_NOT_RUN
    repo = allow[spec.repo]
    try:
        res = runner.execute(spec, repo, ready, emit=print, allowed_repos=[repo.path])
    except runner.NotRun as exc:
        _err(f"not run: {exc}")
        return runner.EXIT_NOT_RUN
    except KeyboardInterrupt:
        return runner.EXIT_INTERRUPTED
    o = res.outcome
    print(f"\nverdict: {o.verdict}\nwhy: {res.reason}")
    if o.verdict == "PASS" and spec.owner_declared:
        print("protection: owner-declared (" + ", ".join(f"acceptance[{i}]" for i, a in enumerate(spec.acceptance) if a.id in spec.owner_declared)
              + "): this PASS rests on your own protected: list for those commands")
    if o.verdict == "PASS" and res.record:
        for a in res.record["pinned"]["acceptance"]:
            if a["count_floor"].startswith("not checked"):
                print(f"count_floor: {a['count_floor']} for {a['id']}: nothing compared its test count with base")
        if res.record["pinned"].get("changed_non_source"):
            print("changed non-source files (tests may read these: check them): " + ", ".join(res.record["pinned"]["changed_non_source"]))
    if res.record_path:
        print(f"record: {res.record_path}\nbranch: {res.record['pinned']['repo']['branch']} (kept; not pushed, not merged)\n"
              f"next: arailctl dev report {spec.id}")
    return res.exit_code


def cmd_run_goal(args, allow) -> int:
    try:
        repo = find_repo(allow, args.repo)
    except PolicyError as exc:
        _err(f"refused ({exc.code}): {exc}")
        return runner.EXIT_FAIL
    if not args.accept:
        _err("at least one --accept \"<argv>\" is required")
        return runner.EXIT_USAGE
    raw = {"slug": args.slug or _slug(args.goal), "repo": repo.name, "goal": args.goal, "base": args.base or "HEAD",
           "tags": args.tag or [], "protected": args.protect or [],
           "acceptance": [parse_accept(a, i + 1) for i, a in enumerate(args.accept)]}
    return _run_spec(raw, args, allow)


def cmd_run_file(args, allow) -> int:
    import yaml
    try:
        raw = yaml.safe_load(Path(args.spec).read_text())
    except (OSError, yaml.YAMLError) as exc:
        _err(f"cannot read the spec: {exc}")
        return runner.EXIT_USAGE
    return _run_spec(raw if isinstance(raw, dict) else {}, args, allow)


def cmd_probe(args, allow) -> int:
    ok, why = sandbox.self_test()
    try:
        slot = pick_slot(load_slots(), args.tier)
    except SlotError as exc:
        _err(f"not run: {exc}")
        return runner.EXIT_NOT_RUN
    provider = RouterProvider(slot)
    if not provider.healthy():
        _err(f"not run: the backend at {slot.endpoint} is not answering")
        return runner.EXIT_NOT_RUN
    rec = probe_mod.run_probe(provider, slot, long_context=not args.no_long_context, log=print)
    print("\n".join(probe_mod.format_probe(rec)))
    if not ok:
        print(f"note: the sandbox self-test failed ({why}); dev will not run tasks on this machine")
    return runner.EXIT_PASS if rec["usable"] else runner.EXIT_FAIL


def _task_dirs():
    base = record.tasks_dir()
    return sorted(p for p in base.iterdir() if p.is_dir()) if base.exists() else []


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def cmd_status(args, allow) -> int:
    default = not policy.repos_file().exists()
    print(f"workspace root: {policy.workspace_root()}  (the sandbox hides everything else in it from model-run code)")
    warn = policy.workspace_warning(policy.workspace_root(), [e.path for e in allow.values()])
    if warn:
        print(f"warning: {warn}")
    print("allowlist: " + ("default (this checkout only; lab/data/dev/repos.yaml is absent)" if default else "lab/data/dev/repos.yaml")
          + " -> " + (", ".join(f"{n} ({e.path})" for n, e in allow.items()) or "no repos"))
    rows = []
    for d in _task_dirs():
        st = {}
        if (d / "state.json").exists():
            try:
                st = json.loads((d / "state.json").read_text())
            except ValueError:
                st = {}
        if st.get("status") == "running" and not _alive(int(st.get("pid") or 0)):
            st["status"] = "interrupted"                                    # F25: a dead pid; no silent resume
            (d / "state.json").write_text(json.dumps(st))
        verdict = ""
        if (d / "record.json").exists():
            verdict = json.loads((d / "record.json").read_text())["pinned"]["verdict"]
        rows.append((d.name, st.get("status", "unknown"), verdict))
    if not rows:
        print("no dev tasks yet")
    for tid, status, verdict in rows:
        print(f"{tid}  {status:<12} {verdict}")
    return 0


def _load_task(tid: str):
    d = record.task_dir(tid)
    if not (d / "record.json").exists():
        return None, None
    return d, record.load_record(d / "record.json")


def cmd_report(args, allow) -> int:
    d, rec = _load_task(args.task)
    if rec is None:
        _err(f"no record for task {args.task!r}")
        return runner.EXIT_FAIL
    from arail.dev import ledger
    print("\n".join(report.format_report(rec, ledger.read_task(args.task))))
    return 0


def cmd_verify(args, allow) -> int:
    d, rec = _load_task(args.task)
    if rec is None:
        _err(f"no record for task {args.task!r}")
        return runner.EXIT_FAIL
    spec = json.loads((d / "spec.json").read_text())
    entry = allow.get(spec["repo"])
    if entry is None:
        _err("the task's repo is not on the allowlist")
        return runner.EXIT_FAIL
    try:
        ws = policy.workspace_for(entry.path)
    except policy.WorkspaceError as exc:
        _err(f"not run: {exc}")
        return runner.EXIT_NOT_RUN
    p = rec["pinned"]
    req = {"repo_path": str(entry.path), "task_worktree": rec["environment"]["local"]["worktree"], "branch": p["repo"]["branch"],
           "base": p["repo"]["base_commit"], "head": p["repo"]["head_commit"], "state_dir": str(d), "spec_digest": p["spec_digest"],
           "workspace": str(ws), "allowed_repos": [str(entry.path)], "tools": entry.tools, "links": [],
           "task_links": rec["environment"]["local"].get("links") or [],
           "loop_exits": {a["id"]: a.get("loop_exit") for a in (rec.get("pinned") or {}).get("acceptance") or []}}
    v = loop.default_verify(req, d)
    print(json.dumps({"verifier": v.get("verdict"), "reason": v.get("reason"), "exits": v.get("exits")}, indent=1))
    return runner.EXIT_PASS if v.get("verdict") == "PASS" else runner.EXIT_FAIL


def cmd_continue(args, allow) -> int:
    d, rec = _load_task(args.task)
    if rec is None:
        _err(f"no record for task {args.task!r}")
        return runner.EXIT_FAIL
    spec = json.loads((d / "spec.json").read_text())
    old_wt = Path(rec["environment"]["local"]["worktree"])
    if old_wt.exists() and not worktree.is_clean(old_wt, rec["environment"]["local"].get("links") or []):
        _err(f"the task worktree {old_wt} has uncommitted or untracked changes, or a file in a git-ignored path, made after its final commit "
             "(a process of the run may have written late). `continue` starts from the committed head, which does not include them: look at "
             "`git status --ignored` there, then remove or commit them")
        return runner.EXIT_FAIL
    n = int(re.search(r"-c(\d+)$", spec["slug"]).group(1)) + 1 if re.search(r"-c(\d+)$", spec["slug"]) else 2
    base_slug = re.sub(r"-c\d+$", "", spec["slug"])[:36]
    raw = {"slug": f"{base_slug}-c{n}", "repo": spec["repo"], "goal": f"{spec['goal']}\n\nFollow-up:\n{args.more}",
           "base": rec["pinned"]["repo"]["head_commit"] or rec["pinned"]["repo"]["base_commit"], "tags": spec["tags"],
           "acceptance": spec["acceptance"], "protected": spec["protected"], "env": spec["env"], "limits": spec["limits"]}
    return _run_spec(raw, args, allow)


def cmd_bench(args, allow) -> int:
    from arail.dev import bench
    return bench.run_cli(args)


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="arailctl dev", add_help=False)
    sub = ap.add_subparsers(dest="verb")
    r = sub.add_parser("run"); r.add_argument("spec"); r.add_argument("--yes", action="store_true"); r.add_argument("--tier")
    c = sub.add_parser("continue"); c.add_argument("task"); c.add_argument("more"); c.add_argument("--yes", action="store_true")
    p = sub.add_parser("probe"); p.add_argument("tier", nargs="?"); p.add_argument("--no-long-context", action="store_true")
    sub.add_parser("status")
    rp = sub.add_parser("report"); rp.add_argument("task")
    v = sub.add_parser("verify"); v.add_argument("task")
    b = sub.add_parser("bench"); b.add_argument("--slot"); b.add_argument("--runs", type=int, default=3)
    b.add_argument("--task", action="append"); b.add_argument("--validity-only", action="store_true")
    b.add_argument("--max-minutes", type=float, default=90.0)
    return ap


def build_goal_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="arailctl dev", add_help=False)
    ap.add_argument("goal")
    ap.add_argument("--accept", action="append"); ap.add_argument("--protect", action="append")
    ap.add_argument("--tag", action="append"); ap.add_argument("--repo"); ap.add_argument("--base"); ap.add_argument("--slug")
    ap.add_argument("--tier"); ap.add_argument("--yes", action="store_true")
    return ap


VERBS = {"run": cmd_run_file, "continue": cmd_continue, "probe": cmd_probe, "status": cmd_status, "report": cmd_report,
         "verify": cmd_verify, "bench": cmd_bench}


def main(argv: list[str]) -> int:
    if not argv or argv[0] in ("-h", "--help", "help"):
        print(USAGE)
        return 0 if argv else runner.EXIT_USAGE
    if argv[0] in ("queue", "budget"):
        _err(f"`dev {argv[0]}` is not in S1 (queue is S3, budget is S2)")
        return runner.EXIT_USAGE
    try:
        if argv[0] in VERBS:
            args = build_parser().parse_args(argv)
            fn = VERBS[args.verb]
        else:
            args = build_goal_parser().parse_args(argv)
            fn = cmd_run_goal
    except SystemExit as exc:
        return runner.EXIT_USAGE if exc.code else 0
    try:
        allow = policy.load_allowlist()
    except PolicyError as exc:
        _err(f"refused ({exc.code}): {exc}")
        return runner.EXIT_FAIL
    try:
        return fn(args, allow)
    except KeyboardInterrupt:
        return runner.EXIT_INTERRUPTED
