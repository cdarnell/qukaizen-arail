"""The independent verifier: ``python -m arail.dev.verify <request.json>``.

A separate process that trusts nothing the loop said except the request it was handed (commits,
globs, acceptance commands). It reads git, makes a fresh detached worktree at the head commit,
reruns the acceptance commands in the same sandbox, and compares protected-file digests between
base and head. It prints one JSON object. Verdicts:

* ``PASS``  every acceptance command exits 0, protected files are byte-identical to base, and the
            task worktree has no uncommitted changes;
* ``FAIL``  the head commit is not the branch tip, a protected file differs from base (tampering),
            or the task tree is dirty;
* ``FLAKY`` the loop saw exit 0 and the rerun did not (any disagreement), or the rerun could not run.

Doubt is never PASS.
"""
from __future__ import annotations

import json
import shutil
import sys
import tempfile
from pathlib import Path

from arail.dev import accept, worktree
from arail.dev.sandbox import TaskSandbox

SCHEMA = "arail.dev-verify/v1"


def verify(req: dict) -> dict:
    repo = Path(req["repo_path"])
    res: dict = {"schema": SCHEMA, "verdict": "FLAKY", "reason": "", "exits": {}, "output_digests": {}, "tests": {},
                 "head_ok": False, "protected_equal": False, "clean": False, "protected_digest_head": None}
    tip = worktree.git(repo, "rev-parse", f"refs/heads/{req['branch']}").stdout.strip()
    res["head_ok"] = tip == req["head"]
    res["protected_digest_head"] = worktree.protected_digest(repo, req["head"], req["protected"])
    res["protected_equal"] = res["protected_digest_head"] == req["protected_digest_base"]
    res["clean"] = worktree.is_clean(Path(req["task_worktree"]))
    if not res["head_ok"]:
        res.update(verdict="FAIL", reason="the branch tip is not the head commit the loop reported")
        return res
    if not res["protected_equal"]:
        res.update(verdict="FAIL", reason="protected files differ from base (tests or test configuration were changed)")
        return res
    if not res["clean"]:
        res.update(verdict="FAIL", reason="the task worktree has uncommitted or untracked changes after the final commit")
        return res
    tmp = Path(tempfile.mkdtemp(prefix="arail-dev-verify-"))
    fresh = tmp / "verify"
    sb = None
    try:
        worktree.git(repo, "worktree", "add", "-q", "--detach", str(fresh), req["head"], check=True)
        for ln in req.get("links") or []:
            worktree.apply_link(fresh, ln)
        sb = TaskSandbox(fresh, Path(req["workspace"]), [Path(p) for p in req["allowed_repos"]], req.get("tools") or {})
        for argv in req.get("prepare") or []:
            r = sb.run(argv, cwd=fresh, timeout_s=600)
            if r.rc != 0:
                res.update(verdict="FLAKY", reason=f"env.prepare failed in the fresh worktree (exit {r.rc})")
                return res
        results = accept.run_all(sb, req["acceptance"], fresh)
        res["exits"] = {r.id: r.exit_code for r in results}
        res["output_digests"] = {r.id: r.output_digest for r in results}
        res["tests"] = {r.id: r.tests for r in results}
        bad = [r.id for r in results if r.exit_code != 0]
        if bad:
            res.update(verdict="FLAKY", reason=f"the loop saw exit 0 and the independent rerun did not: {', '.join(bad)}")
        else:
            res.update(verdict="PASS", reason="every acceptance command exits 0 on a fresh worktree at the head commit")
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
               "clean": False, "protected_digest_head": None}
    print(json.dumps(out, sort_keys=True))
    return 0 if out["verdict"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
