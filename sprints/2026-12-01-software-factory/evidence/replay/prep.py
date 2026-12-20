#!/usr/bin/env python3
"""Prepare and validate replay tasks: parent commit + the fix commit's tests.

A task is valid only if its acceptance command FAILS at the parent (with the new
tests applied) and PASSES once the real fix's source files are applied.
Source repos are only read (git clone --shared); nothing is written into them.
"""
import json, os, shutil, subprocess, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = Path("/Users/netsushi/ProJects")
WORK = HERE / "work"


def sh(cmd, cwd, timeout=600):
    p = subprocess.run(cmd, shell=True, cwd=cwd, capture_output=True, text=True, timeout=timeout)
    return p.returncode, (p.stdout + p.stderr)


def prepare(t):
    d = WORK / t["id"]
    if d.exists():
        shutil.rmtree(d)
    src = ROOT / t["repo"]
    rc, out = sh(f"git clone --quiet --shared --no-checkout '{src}' '{d}'", HERE)
    assert rc == 0, out
    rc, out = sh(f"git checkout --quiet {t['sha']}~1", d)
    assert rc == 0, out
    for f in t["tests"]:
        rc, out = sh(f"git checkout --quiet {t['sha']} -- '{f}'", d)
        assert rc == 0, out
    for l in t["link"]:
        os.symlink(src / l, d / l)
    with open(d / ".git/info/exclude", "a") as fh:
        fh.write("node_modules\n__pycache__/\n*.pyc\n.pytest_cache/\n")
    sh("git add -A . && git -c user.name=bench -c user.email=bench@localhost commit --quiet -m 'bench: parent + tests'", d)
    return d


def main():
    tasks = json.loads((HERE / "tasks.json").read_text())
    only = set(sys.argv[1:])
    for t in tasks:
        if only and t["id"] not in only:
            continue
        d = prepare(t)
        rc_parent, out_parent = sh(t["cmd"], d)
        for f in t["src"]:
            sh(f"git checkout --quiet {t['sha']} -- '{f}'", d)
        rc_fix, out_fix = sh(t["cmd"], d)
        sh("git checkout --quiet HEAD -- . && git clean -fdq -e node_modules", d)
        valid = rc_parent != 0 and rc_fix == 0
        print(json.dumps({"id": t["id"], "valid": valid, "rc_parent": rc_parent, "rc_fix": rc_fix,
                          "parent_tail": out_parent[-300:] if not valid or True else "",
                          "fix_tail": out_fix[-300:] if rc_fix else ""}))


if __name__ == "__main__":
    main()
