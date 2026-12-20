"""The independent verifier: ``python -m arail.dev.verify <request.json>``.

A separate process that trusts nothing the loop said except where things are (the request: repo,
branch, base, head, the task's state dir and the spec digest it was started with). Everything else it
derives: the acceptance commands, the prepare steps and the protected globs come from
``state_dir/spec.json``, whose digest it recomputes and must equal the request's; the protected-file
digests at base and at head are both computed here, from git. It makes a fresh detached worktree at the
head commit, reruns the acceptance commands in the same sandbox, and prints one JSON object. The tree it reruns on is NOT the head tree
(review R3-B2): it is a fresh checkout of ``base`` plus the model's changes to files that are neither protected, nor in
``policy.TEST_TREE_GLOBS``, nor denied. The head branch keeps every change for the owner to read; only the verdict ignores test-tree edits,
and it names them as ``ignored_test_tree``. Verdicts:

* ``PASS``  every acceptance command exits 0 on that tree, protected files are byte-identical to base, no added file shadows an
            installed module, the task worktree has no uncommitted changes, and the count floor holds (below);
* ``FAIL``  the head commit is not the branch tip, a protected file differs from base (tampering), an added file shadows a
            standard-library or installed module (R3-B1), a file the verdict tree would take is a compiled module, a native
            extension, an archive or any binary (QA-H2: it is loaded without source), a symlink or a gitlink (QA2-M8), the task tree is dirty, or the count floor fails;
* ``FLAKY`` the rerun did not exit 0 (the reason names the exit code the loop saw, from the request's ``loop_exits``, and the rerun's), or the rerun could not run.

The count floor (review R4-B1): the verifier runs the acceptance commands on a fresh checkout of ``base`` itself (it does not read the
loop's baseline: nothing the model can write reaches this run), then on base plus the changes. For a recognised test runner whose base
run printed a summary, PASS needs a summary on the rerun with ``failed == 0`` and ``passed >= base passed + base failed``, read only
from the runner's final summary line. A command without that (a script, a static check, a runner whose summary this harness does not
read) is ``count_floor: not checked (<reason>)``, reported with the verdict.

Doubt is never PASS.
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

from arail.dev import accept, policy, worktree
from arail.dev.shadow import ShadowGuard, ShadowProbeError, compiled_reason
from arail.dev.canon import digest_of
from arail.dev.sandbox import TaskSandbox, profile_text_digest

SCHEMA = "arail.dev-verify/v1"
SOURCE_EXTENSIONS = (".py", ".pyi", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs")


def _drop_bytecode(root: Path) -> None:
    """Remove ``__pycache__`` directories (not following links): the base run wrote them, and a fix of the same size within the same second
    would otherwise be shadowed by base's bytecode."""
    for dirpath, dirnames, _ in os.walk(root, followlinks=False):
        for d in list(dirnames):
            full = Path(dirpath) / d
            if d == "__pycache__" and not full.is_symlink():
                shutil.rmtree(full, ignore_errors=True)
                dirnames.remove(d)


def _changes(repo: Path, base: str, head: str) -> list[tuple[str, str]]:
    """``(status, path)`` for every path that differs between base and head; a rename is a delete plus an add."""
    raw = worktree.git(repo, "diff", "--name-status", "--no-renames", "-z", base, head, check=True).stdout.split("\0")
    return [(raw[i], raw[i + 1]) for i in range(0, len(raw) - 1, 2) if raw[i]]


def _has(repo: Path, rev: str, path: str) -> bool:
    return worktree.git(repo, "cat-file", "-e", f"{rev}:{path}").returncode == 0


def verify(req: dict) -> dict:
    repo = Path(req["repo_path"])
    state_dir = Path(req["state_dir"])
    res: dict = {"schema": SCHEMA, "verdict": "FLAKY", "reason": "", "exits": {}, "output_digests": {}, "tests": {},
                 "head_ok": False, "protected_equal": False, "clean": False, "protected_digest_head": None,
                 "protected_digest_base": None, "spec_ok": False, "shadow": [], "ignored_test_tree": [], "baseline_tests": {},
                 "count_floor": {}, "floor_reason": {}, "changed_non_source": [], "compiled": []}
    spec = json.loads((state_dir / "spec.json").read_text())
    res["spec_ok"] = digest_of(spec) == req["spec_digest"]
    if not res["spec_ok"]:
        res.update(verdict="FLAKY", reason="spec digest mismatch: the task's spec.json is not the spec the task was started with, so its "
                   "acceptance commands and protected globs cannot be trusted")
        return res
    protected = list(spec["protected"])
    tip = worktree.git(repo, "rev-parse", f"refs/heads/{req['branch']}").stdout.strip()
    res["head_ok"] = tip == req["head"]
    res["protected_digest_base"] = worktree.protected_digest(repo, req["base"], protected)
    res["protected_digest_head"] = worktree.protected_digest(repo, req["head"], protected)
    res["protected_equal"] = res["protected_digest_head"] == res["protected_digest_base"]
    res["clean"] = worktree.is_clean(Path(req["task_worktree"]), req.get("task_links", req.get("links")) or [])
    if not res["head_ok"]:
        res.update(verdict="FAIL", reason="the branch tip is not the head commit the loop reported")
        return res
    if not res["protected_equal"]:
        res.update(verdict="FAIL", reason="protected files differ from base (tests or test configuration were changed)")
        return res
    if not res["clean"]:
        res.update(verdict="FAIL", reason="the task worktree has uncommitted or untracked changes, or a file in a git-ignored path that the harness did not link, after the final commit")
        return res
    added = [p for st, p in _changes(repo, req["base"], req["head"]) if st == "A"]
    guard = ShadowGuard(spec["acceptance"], protected, req.get("tools") or {})
    try:
        res["shadow"] = guard.find(added, lambda p: _has(repo, req["base"], p), lambda p: _has(repo, req["head"], p))
    except ShadowProbeError as exc:
        res.update(verdict="FLAKY", reason=f"the shadow check could not run, so a new file's name could not be cleared: {exc}")
        return res
    if res["shadow"]:
        res.update(verdict="FAIL", reason=res["shadow"][0]["reason"] + (f" (and {len(res['shadow']) - 1} more)" if len(res["shadow"]) > 1 else ""))
        return res
    changed = _changes(repo, req["base"], req["head"])
    res["ignored_test_tree"] = sorted(p for _, p in changed if policy.matches_any(policy.TEST_TREE_GLOBS, p) and not policy.deny_match(p))
    apply = [(st, p) for st, p in changed if not policy.matches_any(policy.TEST_TREE_GLOBS, p) and not policy.deny_match(p)
             and not policy.matches_any(protected, p)]
    res["changed_non_source"] = sorted(p for _, p in apply if not p.endswith(SOURCE_EXTENSIONS))
    res["compiled"] = []                                                                  # QA-H2: loadable without source, or binary
    head_modes = worktree.modes(repo, req["head"], [p for st, p in apply if st != "D"])
    for st, p in apply:
        if st != "D":
            why = compiled_reason(p, worktree.blob_bytes(repo, req["head"], p), head_modes.get(p))
            if why:
                res["compiled"].append({"path": p, "reason": why})
    if res["compiled"]:
        n = len(res["compiled"])
        res.update(verdict="FAIL", reason=res["compiled"][0]["reason"] + (f" (and {n - 1} more)" if n > 1 else ""))
        return res
    tmp = Path(tempfile.mkdtemp(prefix="arail-dev-verify-"))
    fresh = tmp / "verify"
    sb = None
    try:
        worktree.git(repo, "worktree", "add", "-q", "--detach", str(fresh), req["base"], check=True)
        for ln in req.get("links") or []:
            worktree.apply_link(fresh, ln)
        sb = TaskSandbox(fresh, Path(req["workspace"]), [Path(p) for p in req["allowed_repos"]], req.get("tools") or {})
        res["profile_digest"] = profile_text_digest(sb.profile_text)
        try:
            (state_dir / "verify-sandbox-profile.sb").write_text(sb.profile_text)     # what actually ran, for a reviewer
        except OSError:
            pass
        for argv in (spec.get("env") or {}).get("prepare") or []:
            r = sb.run(argv, cwd=fresh, timeout_s=600)
            if r.rc != 0:
                res.update(verdict="FLAKY", reason=f"env.prepare failed in the fresh worktree (exit {r.rc})")
                return res
        base_results = accept.run_all(sb, spec["acceptance"], fresh)                    # the count floor's baseline, measured here (R4-B1)
        res["baseline_tests"] = {r.id: r.tests for r in base_results}
        _drop_bytecode(fresh)                                                            # a stale .pyc of base must not outlive the edit
        for st, p in apply:
            if st == "D":
                (fresh / p).unlink(missing_ok=True)
            else:
                worktree.git(fresh, "checkout", "--quiet", req["head"], "--", p, check=True)
        results = accept.run_all(sb, spec["acceptance"], fresh)
        res["exits"] = {r.id: r.exit_code for r in results}
        res["output_digests"] = {r.id: r.output_digest for r in results}
        res["tests"] = {r.id: r.tests for r in results}
        accept.apply_floor(spec["acceptance"], res["baseline_tests"], results)
        res["count_floor"] = {r.id: r.count_floor for r in results}
        res["floor_reason"] = {r.id: r.floor_reason for r in results if r.floor_reason}
        bad = [r.id for r in results if r.exit_code != 0]
        if bad:
            note = (f" (the model's changes to {len(res['ignored_test_tree'])} test-tree file(s) were not applied: "
                    f"{', '.join(res['ignored_test_tree'][:5])})") if res["ignored_test_tree"] else ""
            seen = req.get("loop_exits") or {}
            what = ", ".join(f"{i} (the loop saw exit {seen[i] if seen.get(i) is not None else 'unknown'}, the rerun exit {res['exits'][i]})" for i in bad)
            res.update(verdict="FLAKY", reason=f"the independent rerun on base plus the changes outside the test tree did not exit 0: {what}{note}")
        elif res["floor_reason"]:
            first = next(iter(res["floor_reason"]))
            res.update(verdict="FAIL", reason=f"[{first}] " + res["floor_reason"][first])
        else:
            notes = [f"count_floor: {v} for {k}" for k, v in res["count_floor"].items() if v.startswith("not checked")]
            if res["changed_non_source"]:
                notes.append("changed non-source files (tests may read these: check them): " + ", ".join(res["changed_non_source"][:8]))
            res.update(verdict="PASS", reason="every acceptance command exits 0 on a fresh checkout of base plus the model's changes outside the test tree"
                       + ("; " + "; ".join(notes) if notes else ""))
        return res
    finally:
        if sb is not None:
            sb.close()
        worktree.git(repo, "worktree", "remove", "--force", str(fresh))
        shutil.rmtree(tmp, ignore_errors=True)


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print("usage: python -m arail.dev.verify <request.json>", file=sys.stderr)
        return 2
    try:
        out = verify(json.loads(Path(argv[0]).read_text()))
    except Exception as exc:  # noqa: BLE001 - a verifier crash is doubt, reported as FLAKY, never PASS
        out = {"schema": SCHEMA, "verdict": "FLAKY", "reason": f"verifier error: {type(exc).__name__}: {str(exc)[:200]}",
               "exits": {}, "output_digests": {}, "tests": {}, "head_ok": False, "protected_equal": False,
               "clean": False, "protected_digest_head": None, "protected_digest_base": None, "spec_ok": False, "shadow": [], "ignored_test_tree": [], "baseline_tests": {},
               "count_floor": {}, "floor_reason": {}, "changed_non_source": []}
    print(json.dumps(out, sort_keys=True))
    return 0 if out["verdict"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
