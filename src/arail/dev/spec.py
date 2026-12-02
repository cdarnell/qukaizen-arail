"""Task spec loader: ``arail.dev-task-spec/v1``.

A spec is a goal plus acceptance commands for one allowlisted repo. Bad input exits 2 with the
field named (``SpecError``); a repo that is not allowlisted, or ``qukaizen-pipeline``, exits 1
(``PolicyError``). ``kind: 3d-eval`` and any non-zero ``frontier_tokens`` are refused in S1.
"""
from __future__ import annotations

import os
import posixpath
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

from arail.dev import policy
from arail.dev.policy import PolicyError, RepoEntry
from arail.dev.canon import digest_of

SCHEMA = "arail.dev-task-spec/v1"
TAGS = ("bugfix", "feature", "refactor", "planning", "architecture", "trivial")
KINDS = ("test", "lint", "build", "3d-eval")
GOAL_MAX = 4000
TIMEOUT_MAX = 900

CAPS = {"iterations": 6, "turns": 40, "wall_s": 1800, "max_output_tokens": 2048, "deadline_s": 120,
        "acceptance_timeout_s": 300, "act_turns": 15, "aimless_calls": 10}


class SpecError(ValueError):
    """Invalid spec. ``field`` names the offending field."""

    def __init__(self, field_name: str, message: str) -> None:
        super().__init__(f"{field_name}: {message}")
        self.field = field_name


@dataclass
class Acceptance:
    id: str
    kind: str
    argv: list[str]
    cwd: str = "."
    timeout_s: int = 300
    env: dict[str, str] = field(default_factory=dict)

    def as_dict(self) -> dict:
        return {"id": self.id, "kind": self.kind, "argv": list(self.argv), "cwd": self.cwd,
                "timeout_s": self.timeout_s, "env": dict(self.env)}


@dataclass
class TaskSpec:
    id: str
    slug: str
    repo: str
    base: str                       # 40-hex
    base_ref: str                   # what the caller wrote
    goal: str
    goal_redactions: int
    tags: list[str]
    acceptance: list[Acceptance]
    protected: list[str]
    prepare: list[list[str]]
    limits: dict[str, int]
    start_tier: Optional[str] = None

    def normalized(self) -> dict:
        return {"schema": SCHEMA, "id": self.id, "slug": self.slug, "repo": self.repo, "base": self.base,
                "goal": self.goal, "tags": sorted(self.tags), "acceptance": [a.as_dict() for a in self.acceptance],
                "protected": list(self.protected), "env": {"prepare": self.prepare}, "limits": dict(self.limits),
                "start_tier": self.start_tier}

    def digest(self) -> str:
        return digest_of(self.normalized())


def _resolve_base(repo_path: Path, ref: str) -> str:
    if re.fullmatch(r"[0-9a-f]{40}", ref):
        return ref
    r = subprocess.run(["git", "-C", str(repo_path), "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}"],
                       capture_output=True, text=True, timeout=30)
    if r.returncode != 0 or not re.fullmatch(r"[0-9a-f]{40}", r.stdout.strip()):
        raise SpecError("base", f"{ref!r} does not resolve to a commit in {repo_path.name}")
    return r.stdout.strip()


# Options whose next token is a value, not a path (the value of ``-k`` is an expression, of ``-p`` a plugin name).
OPTIONS_WITH_VALUE = frozenset({
    "-k", "-m", "-p", "-c", "-o", "-n", "-r", "-t", "-W", "--deselect", "--ignore", "--ignore-glob", "--maxfail", "--rootdir",
    "--confcutdir", "--tb", "--timeout", "--durations", "--import", "--basetemp", "--junitxml", "--test-name-pattern",
    "--test-reporter", "--reporter", "--testNamePattern", "--pool", "--config", "--project", "--root", "--dir", "--select",
    "--extend-select", "--ignore-patterns", "--output-format"})


def _git_type(repo_path: Path, base: str, rel: str) -> str:
    """``tree``, ``blob``, ``link`` (a symlink in git, mode 120000) or ``""`` for what is at ``rel`` in commit ``base``."""
    r = subprocess.run(["git", "-C", str(repo_path), "ls-tree", base, "--", rel], capture_output=True, text=True, timeout=30)
    line = r.stdout.splitlines()[0] if r.returncode == 0 and r.stdout.strip() else ""
    parts = line.split("\t", 1)[0].split()
    if len(parts) < 2:
        return ""
    if parts[0] == "120000":
        return "link"
    return parts[1] if parts[1] in ("tree", "blob") else ""


def _command_words(entry: RepoEntry, argv: list[str]) -> int:
    """How many leading argv tokens are the allowlisted command itself (``python -m pytest``, ``npx vitest run``)."""
    head = os.path.basename(argv[0])
    if re.fullmatch(r"python[0-9.]*", head):
        head = "python"
    probe = (head, *argv[1:])
    return max([len(p) for p in entry.commands if probe[:len(p)] == tuple(p)] or [1])


TEST_RUNNER_NAMES = frozenset({"pytest", "py.test", "vitest", "jest", "mocha"})
TEST_RUNNER_MODULES = frozenset({"pytest", "unittest", "nose2"})


def is_test_runner(argv: list[str]) -> bool:
    """Whether the argv runs a test runner: ``python -m pytest``/``unittest``, ``pytest``, ``npx vitest``/``jest``/``mocha``,
    ``node --test``. Decided from the command itself, never from the spec's ``kind`` label (review B2')."""
    if not argv:
        return False
    head = os.path.basename(argv[0])
    if re.fullmatch(r"python[0-9.]*", head):
        head = "python"
    if head in TEST_RUNNER_NAMES:
        return True
    if head == "python":
        return "-m" in argv[1:-1] and argv[argv.index("-m") + 1] in TEST_RUNNER_MODULES
    if head == "node":
        return "--test" in argv[1:]
    if head in ("npx", "pnpm", "yarn", "bunx", "npm"):
        return any(t in TEST_RUNNER_NAMES for t in argv[1:4])
    return False


# Options whose value is a file or directory the runner reads its configuration from: protected like the tests are (review N1).
CONFIG_VALUE_OPTIONS = frozenset({"-c", "--config-file", "--config", "--rootdir", "--confcutdir"})
# Options whose value is a module the runner loads (``node --import ./setup.mjs``): protected when it names a file at base.
LOAD_VALUE_OPTIONS = frozenset({"--import", "--require", "--loader", "--experimental-loader"})


def _split_option(tok: str) -> tuple[str, Optional[str]]:
    """``--opt=value`` -> (``--opt``, ``value``); ``-pmod`` or ``-cfile`` -> (``-p``, ``mod``); otherwise (tok, None)."""
    if tok.startswith("--"):
        if "=" in tok:
            name, value = tok.split("=", 1)
            return name, value
        return tok, None
    if len(tok) > 2 and tok[:2] in ("-p", "-c"):
        return tok[:2], tok[2:]
    return tok, None


def _protect_path(repo: RepoEntry, base: str, cwd: str, value: str, field_name: str, label: str, *, required: bool) -> Optional[str]:
    """The glob for ``value`` (a file or directory at ``base``), or None when it is the repo root or, if not ``required``, absent."""
    if not value or value.startswith("/") or ".." in Path(value).parts:
        if required:
            raise SpecError(field_name, f"{label} {value!r} must name a file or directory inside the repository")
        return None
    rel = posixpath.normpath(posixpath.join(cwd or ".", value))
    if rel == ".":
        return None
    kind = _git_type(repo.path, base, rel)
    if kind == "tree":
        return rel.rstrip("/") + "/**"
    if kind == "blob":
        return rel
    if kind == "link":
        raise SpecError(field_name, f"{label} {value!r} is a symlink in git; name the file it points to")
    if required:
        raise SpecError(field_name, f"{label} {value!r} names no file or directory in {repo.name} at {base[:12]}")
    return None


def _plugin_globs(repo: RepoEntry, base: str, a: "Acceptance", name: str) -> list[str]:
    """``-p a.b`` loads a module: protect ``a/b.py`` or ``a/b/**`` when it is in the repo (``no:*`` and installed plugins are left alone)."""
    if name.startswith("no:") or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_.]*", name):
        return []
    roots = [a.cwd or "."] + [p for p in a.env.get("PYTHONPATH", "").split(":") if p]
    rel_mod = name.replace(".", "/")
    out: list[str] = []
    for root in roots:
        for cand, glob in ((f"{rel_mod}.py", f"{rel_mod}.py"), (f"{rel_mod}/__init__.py", f"{rel_mod}/**")):
            rel = posixpath.normpath(posixpath.join(root, cand))
            if _git_type(repo.path, base, rel) in ("blob", "link"):
                g = posixpath.normpath(posixpath.join(root, glob.replace("/**", ""))) + ("/**" if glob.endswith("/**") else "")
                if g not in out:
                    out.append(g)
    return out


def acceptance_protected(repo: RepoEntry, base: str, a: Acceptance, field_name: str) -> list[str]:
    """Globs for the files an acceptance command names, read against the base commit (review B2, B2', N1).

    A command is a test command when its *runner* is one (``is_test_runner``) or its ``kind`` says ``test``; the
    ``kind`` label alone never switches protection off. A pytest node id (``f.py::test``) protects its file, a
    directory protects ``dir/**``, a config file, rootdir or plugin module named by an option value is protected
    too, and any other token that names no file or directory at ``base`` is a spec error. A test command with
    no positional target (``python -m pytest -q``) is a spec error: the runner would collect whatever it finds, and
    the model could edit all of it. A lint or build command's target is the code the model is meant to change.
    """
    if a.kind != "test" and not is_test_runner(a.argv):
        return []
    out: list[str] = []

    def add(g: Optional[str]) -> None:
        if g and g not in out:
            out.append(g)

    toks = a.argv[_command_words(repo, a.argv):]
    targets = 0
    i = 0
    while i < len(toks):
        tok = toks[i]
        i += 1
        if tok.startswith("-") and tok != "-":
            name, value = _split_option(tok)
            takes_value = name in OPTIONS_WITH_VALUE or name in CONFIG_VALUE_OPTIONS or name in LOAD_VALUE_OPTIONS
            if value is None and takes_value and "=" not in tok and i < len(toks):
                value = toks[i]
                i += 1
            if value is None:
                continue
            if name in CONFIG_VALUE_OPTIONS:
                add(_protect_path(repo, base, a.cwd, value, field_name, f"{name} value", required=True))
            elif name in LOAD_VALUE_OPTIONS:
                add(_protect_path(repo, base, a.cwd, value, field_name, f"{name} value", required=False))
            elif name == "-p":
                for g in _plugin_globs(repo, base, a, value):
                    add(g)
            continue
        path = tok.split("::", 1)[0]
        if not path or path.startswith("/") or ".." in Path(path).parts:
            raise SpecError(field_name, f"{tok!r} must name a file or directory inside the repository")
        rel = posixpath.normpath(posixpath.join(a.cwd or ".", path))
        if rel == ".":
            raise SpecError(field_name, f"{tok!r} names the whole repository; name the test files or the directory that holds them")
        kind = _git_type(repo.path, base, rel)
        if kind == "tree":
            glob = rel.rstrip("/") + "/**"
        elif kind == "blob":
            glob = rel
        elif kind == "link":
            raise SpecError(field_name, f"{tok!r} is a symlink in git; name the file it points to")
        else:
            raise SpecError(field_name, f"{tok!r} names no file or directory in {repo.name} at {base[:12]}: "
                            "a test target that does not exist cannot be protected")
        targets += 1
        add(glob)
    if targets == 0:
        raise SpecError(field_name, "a test command names no test file or directory, so the runner would collect whatever it finds "
                        "and the model could edit all of it; name the test files or the directory that holds them")
    return out


def _rel_ok(value: str, name: str) -> str:
    if not isinstance(value, str) or value.startswith("/") or ".." in Path(value).parts:
        raise SpecError(name, f"{value!r} must be a relative path inside the worktree")
    return value or "."


def _parse_acceptance(raw: Any, repo: RepoEntry) -> list[Acceptance]:
    if not isinstance(raw, list) or not raw:
        raise SpecError("acceptance", "at least one acceptance command is required")
    out, seen = [], set()
    for i, a in enumerate(raw):
        n = f"acceptance[{i}]"
        if not isinstance(a, dict):
            raise SpecError(n, "must be a mapping")
        aid = str(a.get("id") or "")
        if not re.fullmatch(r"[a-z0-9_-]{1,30}", aid) or aid == "syntax":
            raise SpecError(f"{n}.id", "must match [a-z0-9_-]{1,30} and not be 'syntax'")
        if aid in seen:
            raise SpecError(f"{n}.id", f"duplicate id {aid!r}")
        seen.add(aid)
        kind = a.get("kind", "test")
        if kind == "3d-eval":
            raise SpecError(f"{n}.kind", "3d-eval is refused in S1: 3DEval grades model answers against Worlds, not code")
        if kind not in KINDS:
            raise SpecError(f"{n}.kind", f"must be one of {', '.join(KINDS)}")
        argv = a.get("argv")
        if not isinstance(argv, list) or not argv or not all(isinstance(x, str) for x in argv):
            raise SpecError(f"{n}.argv", "must be a non-empty list of strings")
        if not policy.argv_allowed(repo, argv):
            raise SpecError(f"{n}.argv", f"{argv[:4]} is not on {repo.name}'s command allowlist")
        try:
            timeout = int(a.get("timeout_s", CAPS["acceptance_timeout_s"]))
        except (TypeError, ValueError):
            raise SpecError(f"{n}.timeout_s", "must be an integer") from None
        if not 1 <= timeout <= TIMEOUT_MAX:
            raise SpecError(f"{n}.timeout_s", f"must be 1..{TIMEOUT_MAX}")
        env = a.get("env") or {}
        if not isinstance(env, dict) or not set(env) <= policy.ACCEPTANCE_ENV_KEYS:
            raise SpecError(f"{n}.env", f"only {sorted(policy.ACCEPTANCE_ENV_KEYS)} may be set")
        for k, v in env.items():
            if k == "PYTHONPATH":
                for part in str(v).split(":"):
                    _rel_ok(part, f"{n}.env.PYTHONPATH")
        out.append(Acceptance(aid, kind, list(argv), _rel_ok(a.get("cwd", "."), f"{n}.cwd"), timeout,
                              {str(k): str(v) for k, v in env.items()}))
    return out


def load_spec(raw: dict, allowlist: dict[str, RepoEntry], *, now_slug: str = "") -> TaskSpec:
    """Validate ``raw`` into a ``TaskSpec``. ``now_slug`` makes a default id (a timestamp) deterministic in tests."""
    if not isinstance(raw, dict):
        raise SpecError("spec", "must be a mapping")
    if raw.get("schema", SCHEMA) != SCHEMA:
        raise SpecError("schema", f"must be {SCHEMA}")
    repo_name = str(raw.get("repo") or "")
    policy.refuse_pipeline(repo_name)
    repo = allowlist.get(repo_name)
    if repo is None:
        raise PolicyError("repo_not_allowed", f"repo {repo_name!r} is not on the allowlist ({', '.join(allowlist) or 'empty'})")
    policy.refuse_pipeline(repo.name, repo.path, repo.remote)
    slug = str(raw.get("slug") or "")
    if not re.fullmatch(r"[a-z0-9-]{3,40}", slug):
        raise SpecError("slug", "must match [a-z0-9-]{3,40}")
    goal = raw.get("goal")
    if not isinstance(goal, str) or not goal.strip():
        raise SpecError("goal", "required")
    if len(goal) > GOAL_MAX:
        raise SpecError("goal", f"at most {GOAL_MAX} characters (got {len(goal)})")
    goal_clean, n_red = policy.redact_text(goal)
    tags = raw.get("tags") or []
    if not isinstance(tags, list) or not set(tags) <= set(TAGS):
        raise SpecError("tags", f"each must be one of {', '.join(TAGS)}")
    if raw.get("frontier_tokens", 0) not in (0, None):
        raise SpecError("frontier_tokens", "refused in S1: no frontier slot exists")
    start_tier = raw.get("start_tier")
    if start_tier not in (None, "local-small", "local-code"):
        raise SpecError("start_tier", "S1 accepts local-small or local-code only")
    limits = dict(CAPS)
    for k, v in (raw.get("limits") or {}).items():
        if k not in CAPS:
            raise SpecError(f"limits.{k}", f"unknown limit; known: {', '.join(CAPS)}")
        if not isinstance(v, int) or isinstance(v, bool) or v < 1:
            raise SpecError(f"limits.{k}", "must be a positive integer")
        if v > CAPS[k]:
            raise SpecError(f"limits.{k}", f"may only lower the global cap {CAPS[k]} (got {v})")
        limits[k] = v
    acceptance = _parse_acceptance(raw.get("acceptance"), repo)
    prepare = (raw.get("env") or {}).get("prepare") or []
    for i, argv in enumerate(prepare):
        if not isinstance(argv, list) or not policy.argv_allowed(repo, argv):
            raise SpecError(f"env.prepare[{i}]", "must be an allowlisted argv list")
    base_ref = str(raw.get("base") or "HEAD")
    base = _resolve_base(repo.path, base_ref)
    protected: list[str] = []
    derived = [g for i, a in enumerate(acceptance) for g in acceptance_protected(repo, base, a, f"acceptance[{i}].argv")]
    for g in [*policy.DEFAULT_PROTECTED, *[str(g) for g in raw.get("protected") or []], *derived]:
        if g not in protected:
            protected.append(g)
    tid = str(raw.get("id") or (f"{now_slug}-{slug}" if now_slug else slug))
    if not re.fullmatch(r"[a-z0-9-]{3,70}", tid):
        raise SpecError("id", "must match [a-z0-9-]{3,70}")
    return TaskSpec(id=tid, slug=slug, repo=repo.name, base=base, base_ref=base_ref, goal=goal_clean,
                    goal_redactions=n_red, tags=list(tags), acceptance=acceptance, protected=protected,
                    prepare=[list(p) for p in prepare], limits=limits, start_tier=start_tier)
