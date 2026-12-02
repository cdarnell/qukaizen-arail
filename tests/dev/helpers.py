"""Shared builders for loop, verifier and CLI tests: a temp workspace with a git repo holding a failing test."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

from arail.dev import policy, worktree
from arail.dev.loop import Job
from arail.dev.sandbox import TaskSandbox
from arail.dev.slots import Slot
from arail.dev.spec import load_spec

FOUR_FUNCS = "".join(f"def f{i}(x):\n    return x + {i} + 1\n\n\n" for i in range(1, 5))
FOUR_TESTS = "from calc import f1, f2, f3, f4\n\n" + "".join(
    f"def test_f{i}():\n    assert f{i}(10) == {10 + i}\n\n" for i in range(1, 5))
ONE_FUNC = "def add(a, b):\n    return a - b\n"
ONE_TEST = "from calc import add\n\n\ndef test_add():\n    assert add(2, 3) == 5\n"
ACCEPT = [{"id": "unit", "kind": "test", "argv": ["python", "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests/test_calc.py"],
           "env": {"PYTHONPATH": "src"}, "timeout_s": 60}]


def git(cwd, *args):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false", *args],
                          cwd=cwd, capture_output=True, text=True, check=True).stdout.strip()


class Env:
    pass


def make_env(tmp_path: Path, src: str = ONE_FUNC, test: str = ONE_TEST, gitignore: str = "__pycache__/\n.pytest_cache/\n") -> Env:
    e = Env()
    root = Path(os.path.realpath(tmp_path))
    e.root, e.ws = root, root / "ws"
    e.repo = e.ws / "qukaizen-arail"
    (e.repo / "src").mkdir(parents=True)
    (e.repo / "tests").mkdir()
    (e.repo / "src" / "calc.py").write_text(src)
    (e.repo / "tests" / "test_calc.py").write_text(test)
    (e.repo / ".gitignore").write_text(gitignore)
    git(e.repo, "init", "-q", "-b", "main")
    git(e.repo, "add", "-A")
    git(e.repo, "commit", "-q", "-m", "base")
    e.base = git(e.repo, "rev-parse", "HEAD")
    e.entry = policy.RepoEntry(name="qukaizen-arail", path=e.repo, product="arail", remote="", tools={"python": sys.executable})
    e.allow = {"qukaizen-arail": e.entry}
    e.state = root / "state"
    e.state.mkdir()
    e.ledger = root / "ledger.jsonl"
    e.slot = Slot(tier="local-small", backend="ollama_native", endpoint="http://127.0.0.1:11434/v1", model="fake", usable_context=4096)
    e.events = []
    return e


def spec_raw(**kw):
    raw = {"slug": "fix-calc", "repo": "qukaizen-arail", "goal": "calc.add subtracts instead of adding", "acceptance": ACCEPT}
    raw.update(kw)
    return raw


OPEN_SANDBOXES: list = []          # every TaskSandbox ``make_job`` opened; tests/dev/conftest.py closes them after each test (no leaked temp dirs)


def make_job(e: Env, provider, *, spec_kw=None, tool_mode="native", clock=None, verify_fn=None, links=None, ledger_path=None) -> Job:
    spec = load_spec(spec_raw(**(spec_kw or {})), e.allow, now_slug="t")
    branch = worktree.branch_name(e.entry, spec.slug)
    (e.state / "spec.json").write_text(json.dumps(spec.normalized(), sort_keys=True, indent=1))      # the verifier reads it
    wt = worktree.create(e.entry, spec.id, branch, spec.base, workdir_root=e.ws / "wt-root", links=links)
    sb = TaskSandbox(wt.path, e.ws, [e.repo], tools=e.entry.tools)
    OPEN_SANDBOXES.append(sb)
    kw = {}
    if clock:
        kw["clock"] = clock
    return Job(spec=spec, repo=e.entry, provider=provider, tool_mode=tool_mode, slot=e.slot, probe={}, sandbox=sb, wt=wt,
               state_dir=e.state, workspace=e.ws, allowed_repos=[e.repo], ledger_path=ledger_path or e.ledger,
               verify_fn=verify_fn, emit=e.events.append, **kw)
