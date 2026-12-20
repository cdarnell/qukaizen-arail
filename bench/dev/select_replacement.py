"""Select the replacement for a dropped bench task by a mechanical rule, before any model runs on it (review feedback item 2).

The rule (REVIEW.md, ruling on item 2): the most recent ``qukaizen-arail`` fix commit before the date ``bench/dev/tasks.yaml``
was first committed that

1. is a fix (subject starts ``fix`` as ``fix:`` or ``fix(scope):``),
2. adds or changes a test (``tests/**/test_*.py``) in the same commit,
3. has a real fix of 5 to 80 source lines (added plus deleted, in non-test files under ``src/``),
4. is not already a task in the fixture, and
5. passes the validity check in this sandbox: the acceptance command fails at the parent with the tests added, passes
   with the fix's source files, opens no socket and runs offline.

Candidates are tried newest first; each skipped one is printed with its reason; the first that passes is the choice and its
fixture entry is printed as YAML. No model is involved at any point.

    PYTHONPATH=src python bench/dev/select_replacement.py --before 2026-12-01T21:08:58-05:00   # run inside qukaizen-arail
"""
from __future__ import annotations

import argparse
import hashlib
import re
import subprocess
import sys
import time
from pathlib import Path

import yaml

from arail.dev import bench, policy, worktree
from arail.dev.slots import dev_data_dir

REPO = "qukaizen-arail"
REMOTE = "git@github.com:cdarnell/qukaizen-arail.git"
SRC_MIN, SRC_MAX = 5, 80
TEST_RX = re.compile(r"^tests/(?:.*/)?test_[^/]*\.py$")
FIX_RX = re.compile(r"^fix(\([^)]*\))?!?:")


def git(clone: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(clone), *args], capture_output=True, text=True, check=True).stdout


def numstat(clone: Path, sha: str) -> list[tuple[int, int, str]]:
    out = []
    for ln in git(clone, "show", "--numstat", "--format=", sha).splitlines():
        a, d, path = ln.split("\t", 2)
        out.append((int(a) if a.isdigit() else 0, int(d) if d.isdigit() else 0, path))
    return out


def evaluate(clone: Path, sha: str, exclude: set[str]) -> tuple[str, dict]:
    """``(reason, task)``: reason is empty when the cheap filters pass; ``task`` is the fixture entry being built."""
    subject = git(clone, "show", "-s", "--format=%s", sha).strip()
    if not FIX_RX.match(subject):
        return "not a fix commit", {}
    if sha in exclude:
        return "already a bench task", {}
    stats = numstat(clone, sha)
    tests = [p for _, _, p in stats if TEST_RX.match(p)]
    if not tests:
        return "no test added or changed in the commit", {}
    src = [(a, d, p) for a, d, p in stats if p.startswith("src/") and not TEST_RX.match(p)]
    lines = sum(a + d for a, d, _ in src)
    if not src:
        return "no source file under src/ changed", {}
    if not SRC_MIN <= lines <= SRC_MAX:
        return f"source change is {lines} lines, outside {SRC_MIN} to {SRC_MAX}", {}
    parent = git(clone, "rev-parse", f"{sha}^").strip()
    shas = {}
    for t in tests:
        shas[t] = hashlib.sha256(subprocess.run(["git", "-C", str(clone), "show", f"{sha}:{t}"], capture_output=True, check=True).stdout).hexdigest()
    task = {"id": "", "status": "live", "repo": REPO, "remote": REMOTE, "parent": parent, "fix": sha,
            "tests": [{"path": t, "sha256": shas[t]} for t in tests],
            "fix_source": [{"path": p, "added": a, "deleted": d} for a, d, p in src], "link": [],
            "acceptance": {"id": "unit", "kind": "test", "argv": ["python", "-m", "pytest", "-q", "-x", "-p", "no:cacheprovider", *tests],
                           "cwd": ".", "env": {"PYTHONPATH": "src"}, "timeout_s": 300},
            "env_prepare": [], "written_after_fix": True, "goal": git(clone, "show", "-s", "--format=%B", sha).strip()}
    return "", task


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--before", required=True, help="ISO time the fixture was first committed; only earlier commits count")
    ap.add_argument("--ref", default="origin/main", help="read in the repository this script is run from, which IS qukaizen-arail "
                    "(a worktree shares the object store and the remote-tracking refs of the main checkout)")
    ap.add_argument("--id", default="")
    ap.add_argument("--limit", type=int, default=400)
    a = ap.parse_args()
    ws = bench.workspace_root()
    doc = bench.load_tasks()
    exclude = {t["fix"] for t in doc["tasks"] if t["repo"] == REPO}
    scratch = dev_data_dir() / "bench-scratch" / f"select-{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime())}"
    scratch.mkdir(parents=True)
    clone = Path.cwd()
    tip = git(clone, "rev-parse", a.ref).strip()
    print(f"selection: repo {REPO}, ref {a.ref} at {tip}, commits before {a.before}, newest first")
    skipped = []
    chosen = None
    shas = git(clone, "log", a.ref, f"--before={a.before}", "--format=%H", f"-n{a.limit}").split()
    for sha in shas:
        subject = git(clone, "show", "-s", "--format=%as %s", sha).strip()
        reason, task = evaluate(clone, sha, exclude)
        if not reason:
            task["id"] = a.id or "arail-" + re.sub(r"[^a-z0-9]+", "-", re.sub(r"^fix(\([^)]*\))?:\s*", "", subject[11:].lower()))[:24].strip("-")
            try:
                p = bench.prepare(task, scratch / "p", ws)
                v = bench.validity_check(p, scratch / "p", ws)
                reason = "" if v["valid"] else "validity check: " + v["reason"][:240]
            except bench.Invalid as exc:
                reason = "validity check: " + str(exc)[:240]
        if reason:
            skipped.append((sha[:12], subject[:90], reason))
            continue
        chosen = task
        break
    print(f"\nskipped {len(skipped)} candidates before the choice:")
    for sha, subj, why in skipped:
        if why.startswith("not a fix commit"):
            continue
        print(f"  {sha}  {subj}\n      -> {why}")
    n_nonfix = sum(1 for _, _, w in skipped if w.startswith("not a fix commit"))
    print(f"  (and {n_nonfix} commits that are not fix commits, not listed)")
    if not chosen:
        print("\nNO candidate passed within the limit")
        return 1
    print(f"\nCHOSEN {chosen['fix']}  ({chosen['id']})")
    print(yaml.safe_dump([chosen], sort_keys=False, width=140))
    return 0


if __name__ == "__main__":
    sys.exit(main())
