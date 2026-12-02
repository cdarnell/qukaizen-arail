"""What the dev agent may touch: path policy, repo allowlist, argv allowlist, env scrub, redaction.

Everything here is code, not configuration: the deny globs and the refusal of
``qukaizen-pipeline`` (the vault gate) are constants that no config file overrides.
"""
from __future__ import annotations

import os
import re
import subprocess
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Optional

PIPELINE_NAME = "qukaizen-pipeline"

DENY_GLOBS: tuple[str, ...] = (
    ".git", ".git/**", "**/.git", "**/.git/**",
    "**/.env*", "**/secrets.env", "lab/data/**",
    "**/*.pem", "**/*.key", "**/id_*", "**/portal*.token",
)

# What changes how the test runner behaves (a plugin that marks every test passed, a startup hook, a reporter)
# is protected like the tests are. A pattern without a slash matches that name at any depth (review S1).
DEFAULT_PROTECTED: tuple[str, ...] = (
    "**/conftest.py", "pytest.ini", ".pytest.ini", "pytest.toml", ".pytest.toml", "tox.ini", "setup.cfg", "pyproject.toml", "ruff.toml", ".ruff.toml",
    "**/sitecustomize.py", "**/usercustomize.py",
    "package.json", "tsconfig*.json", "vitest.config.*", "vite.config.*", "vitest.workspace.*", "jest.config.*",
    ".mocharc*", "babel.config.*", ".babelrc*", ".github/**",
)

# What "test" means for the verdict (review N2, R3-B2): a file here can change what a test sees, so neither the verifier nor the bench's
# out-of-band rerun applies the model's changes to it, whether or not the spec protects it. ``**/`` matches any depth, nested ``tests/`` too (N9).
TEST_TREE_GLOBS: tuple[str, ...] = (
    "**/tests/**", "**/test/**", "**/__tests__/**", "**/test_*.py", "**/*_test.py", "**/*.test.*", "**/*.spec.*",
)

# Argv prefixes an acceptance command may start with, matched on the basename of argv[0].
# `python` here means "an interpreter running a module with -m <name>", never `python -c`.
DEFAULT_COMMANDS: tuple[tuple[str, ...], ...] = (
    ("python", "-m", "pytest"), ("python", "-m", "py_compile"), ("python", "-m", "ruff", "check"),
    ("node", "--test"), ("node", "--check"), ("node", "--experimental-strip-types"),
    ("npx", "vitest", "run"), ("npx", "tsc", "--noEmit"),
)
ACCEPTANCE_ENV_KEYS = frozenset({"PYTHONPATH", "CI", "NO_COLOR", "PYTHONDONTWRITEBYTECODE", "TZ"})


class PolicyError(Exception):
    """A refusal. ``code`` is stable (tests and the model's error text use it)."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


class PathDenied(PolicyError):
    pass


class WorkspaceError(PolicyError):
    """The repo is not inside the workspace root the sandbox is built around (exit 5: not run)."""


# ---- the workspace root --------------------------------------------------------

def workspace_root() -> Path:
    """The one workspace root every caller (goal form, ``run``, ``continue``, ``verify``, the bench) builds the sandbox on:
    ``ARAIL_DEV_WORKSPACE``, else ``~/ProJects``. It is never derived from where a repo happens to sit."""
    return Path(os.getenv("ARAIL_DEV_WORKSPACE") or Path.home() / "ProJects")


def workspace_for(repo_path: object, root: object = None) -> Path:
    """The real workspace root (``root``, else ``workspace_root()``), or ``WorkspaceError`` when ``repo_path`` (by realpath) is not
    strictly inside it. A root equal to the repo hides no sibling, so it is refused too (review N3)."""
    ws = Path(os.path.realpath(root if root is not None else workspace_root()))
    rp = Path(os.path.realpath(str(repo_path)))
    if rp == ws:
        raise WorkspaceError("workspace_is_repo", f"the workspace root {ws} is the repo itself; the workspace root must be the folder "
                             "that holds your repos (set ARAIL_DEV_WORKSPACE): with the repo as the root no sibling is hidden")
    if ws not in rp.parents:
        raise WorkspaceError("outside_workspace", f"{rp} is not inside the workspace root {ws} (set ARAIL_DEV_WORKSPACE); "
                             "the sandbox cannot tell siblings from the repo without it")
    return ws


def workspace_warning(root: object, repo_paths: list) -> Optional[str]:
    """A line for ``dev status`` when the root hides nothing: it is a repo itself, or holds no git repo but the allowlisted ones; or when it
    is narrower than the default ``~/ProJects`` and so makes everything in the default root outside it readable (QA INFO I-1)."""
    ws = Path(os.path.realpath(root))
    repos = {Path(os.path.realpath(str(p))) for p in repo_paths}
    default = Path(os.path.realpath(Path.home() / "ProJects"))
    narrower = ("ARAIL_DEV_WORKSPACE is narrower than the default (" + str(default) + "): everything in that folder outside "
                f"{ws} is readable by model-run code, not hidden (only qukaizen-pipeline stays denied by name)") if ws != default and default in ws.parents else None
    if ws in repos:
        return "the workspace root must be the folder that holds your repos (it is a repo itself, so no sibling is hidden)"
    try:
        for child in sorted(ws.iterdir())[:500]:
            if child.is_dir() and (child / ".git").exists() and Path(os.path.realpath(child)) not in repos:
                return narrower
    except OSError:
        pass
    return ("the workspace root holds no git repo besides the allowlisted ones, so hiding siblings protects nothing; "
            "set ARAIL_DEV_WORKSPACE to the folder that holds your repos") + (f"; {narrower}" if narrower else "")


# ---- globs -----------------------------------------------------------------

@lru_cache(maxsize=256)
def _glob_re(pattern: str) -> "re.Pattern[str]":
    out, i = [], 0
    while i < len(pattern):
        if pattern.startswith("**/", i):
            out.append("(?:.*/)?"); i += 3
        elif pattern.startswith("**", i):
            out.append(".*"); i += 2
        elif pattern[i] == "*":
            out.append("[^/]*"); i += 1
        elif pattern[i] == "?":
            out.append("[^/]"); i += 1
        else:
            out.append(re.escape(pattern[i])); i += 1
    return re.compile("".join(out) + r"\Z")


def glob_match(pattern: str, rel: str) -> bool:
    """``rel`` is a posix path relative to the worktree. A pattern with no ``/`` matches that name at any depth."""
    rel = rel.strip("/")
    if "/" not in pattern:
        pattern = "**/" + pattern
    return bool(_glob_re(pattern).match(rel))


def deny_match(rel: str) -> Optional[str]:
    for g in DENY_GLOBS:
        if glob_match(g, rel):
            return g
    return None


def matches_any(globs, rel: str) -> bool:
    return any(glob_match(g, rel) for g in globs)


def resolve_in_worktree(worktree: Path, path: str) -> Path:
    """Resolve a model-supplied path to a real path inside the worktree, or raise ``PathDenied``.

    ``realpath`` must land inside the worktree (a symlink or ``..`` out is refused), and neither the
    path as written nor where it really points may match a deny glob.
    """
    if not isinstance(path, str) or not path or "\x00" in path:
        raise PathDenied("bad_path", "path must be a non-empty string")
    root = Path(os.path.realpath(worktree))
    raw = Path(path)
    cand = raw if raw.is_absolute() else root / raw
    real = Path(os.path.realpath(cand))
    if real != root and root not in real.parents:
        raise PathDenied("outside_worktree", f"{path!r} is outside the task worktree")
    for label, p in (("written", Path(os.path.normpath(cand))), ("real", real)):
        try:
            rel = p.relative_to(root).as_posix()
        except ValueError:
            try:
                rel = real.relative_to(root).as_posix()
            except ValueError:
                raise PathDenied("outside_worktree", f"{path!r} is outside the task worktree") from None
        hit = deny_match(rel)
        if hit:
            raise PathDenied("denied", f"{path!r} is denied by policy ({hit})")
    return real


def rel_to(worktree: Path, real: Path) -> str:
    return real.relative_to(Path(os.path.realpath(worktree))).as_posix()


# ---- redaction ---------------------------------------------------------------

def redact_text(text: str) -> tuple[str, int]:
    """``arail.redact.redact``: known secret values, then key shapes. Returns (text, count)."""
    from arail.redact import redact
    return redact(text)


# ---- environment -------------------------------------------------------------

_SCRUB = re.compile(r"(?i)(^(ANTHROPIC|GH|GITHUB|AWS|OPENAI|HF|HUGGING|GOOGLE|AZURE|NVIDIA|OPENROUTER|XAI)_"
                    r"|_KEY$|_TOKEN$|_SECRET$|PASSWORD|PASSPHRASE|CREDENTIAL|^SSH_AUTH_SOCK$|^ARAIL_(PASSWORD|DEV_)|_API$"
                    r"|^OP_|_PASS$|^PASS$|_AUTH(_|TOKEN|$)|_DSN$|^DATABASE_URL$|_DATABASE_URL$|^(MONGO|REDIS|POSTGRES|PG|MYSQL|AMQP)[A-Z_]*_(URL|URI)$"
                    r"|_CONNECTION_STRING$"                         # QA-L6: 1Password session, *_PASS, connection strings, npm _auth
                    r"|SECRET|TOKEN(?!IZERS)|PASSWD|_PWD$|_SESSION$|^BW_|_JWT$|_SK$|COOKIE|WEBHOOK)")      # QA2-L10: Bitwarden, MYSQL_PWD, JWT, Stripe sk
_URL_WITH_PASSWORD = re.compile(r"://[^/\s:@]+:[^/\s@]+@")


def _scrubbed(name: str, value: str) -> bool:
    """A name that looks like a credential, or a value that is a URL with a ``user:password@`` part (``PIP_INDEX_URL`` can be one)."""
    return bool(_SCRUB.search(name)) or bool(_URL_WITH_PASSWORD.search(value))


def scrub_env(env: dict[str, str]) -> dict[str, str]:
    """A copy of ``env`` without keys, tokens, provider and git-host variables."""
    out = {k: v for k, v in env.items() if not _scrubbed(k, str(v))}
    out["GIT_TERMINAL_PROMPT"] = "0"
    return out


# ---- repo allowlist ----------------------------------------------------------

@dataclass
class RepoEntry:
    name: str
    path: Path
    product: str
    remote: str
    commands: list[tuple[str, ...]] = field(default_factory=lambda: [tuple(c) for c in DEFAULT_COMMANDS])
    tools: dict[str, str] = field(default_factory=dict)       # e.g. {"python": "/abs/.venv/bin/python"}


def refuse_pipeline(name: str = "", path: object = "", remote: str = "") -> None:
    """The vault gate as a code constant: ``qukaizen-pipeline`` by name, by any path component, or by remote."""
    hay = [str(name).lower(), str(remote).lower()]
    parts = [p.lower() for p in Path(str(path)).parts] if path else []
    if path:
        try:
            parts += [p.lower() for p in Path(os.path.realpath(str(path))).parts]
        except OSError:
            pass
    if any(PIPELINE_NAME in h for h in hay) or PIPELINE_NAME in parts:
        raise PolicyError("pipeline_refused", f"{PIPELINE_NAME} is never entered by the dev agent")


def _norm_remote(url: str) -> str:
    u = url.strip().lower().rstrip("/")
    return u[:-4] if u.endswith(".git") else u


def repo_identity(path: object) -> dict:
    """What a rename of a folder does not change (QA-M4): the repo's own git facts. ``{"common_dir", "toplevel", "worktrees", "remotes"}``
    from ``git`` itself (a linked worktree reports the checkout it hangs off, and every remote URL in the shared config), or
    ``PolicyError("repo_unidentified")`` when git cannot say, so the caller fails closed."""
    p = Path(str(path)).expanduser()
    if not p.is_dir():
        raise PolicyError("repo_unidentified", f"{p} is not a directory, so it cannot be identified as a repo")

    def run(*args: str) -> str:
        r = subprocess.run(["git", "-C", str(p), *args], capture_output=True, text=True, timeout=30)
        if r.returncode != 0 and args[0] != "config":
            raise PolicyError("repo_unidentified", f"{p} is not a git work tree ({(r.stderr or '').strip()[:120]}), so it cannot be identified")
        return r.stdout.strip()
    try:
        common = Path(run("rev-parse", "--git-common-dir"))
        common = common if common.is_absolute() else p / common
        top = run("rev-parse", "--show-toplevel")
        wts = [ln[len("worktree "):] for ln in run("worktree", "list", "--porcelain").splitlines() if ln.startswith("worktree ")]
        remotes = [ln.split(None, 1)[1] for ln in run("config", "--get-regexp", r"^remote\..*\.(pushurl|url)$").splitlines() if " " in ln]
        nested = [ln.split(None, 1)[1] for ln in run("config", "--get-regexp", r"^submodule\..*\.url$").splitlines() if " " in ln]
        nested += [ln.split(None, 1)[1] for ln in run("config", "--file", ".gitmodules", "--get-regexp", r"^submodule\..*\.(url|path)$").splitlines()
                   if " " in ln]
        nested += [ln.split("\t", 1)[1] for ln in run("ls-files", "-s").splitlines() if ln.startswith("160000") and "\t" in ln]
    except (OSError, subprocess.SubprocessError) as exc:
        raise PolicyError("repo_unidentified", f"git could not identify {p}: {type(exc).__name__}") from exc
    return {"common_dir": str(Path(os.path.realpath(common))), "toplevel": str(Path(os.path.realpath(top))),
            "worktrees": [str(Path(os.path.realpath(w))) for w in wts], "remotes": remotes, "nested": nested}


def refuse_pipeline_repo(path: object, declared_remote: str = "") -> None:
    """The vault gate by identity, after the by-name checks (QA-M4): refuse when the repo at ``path`` IS ``qukaizen-pipeline`` under another
    folder name. It looks at the checkout a linked worktree hangs off (the common git dir and every worktree path git lists) and at every
    remote URL in the repo's config. It fails closed: a path git cannot identify, or a declared ``remote`` that contradicts the repo's
    own remotes, is refused, and so is a repo that has the pipeline as a submodule (QA2-L9: a gitlink path, a ``.gitmodules`` URL or path, or a
    ``submodule.*.url`` in its config, read through ``git``). It never opens a file inside the repo: only ``git`` is asked.

    Not covered: a pipeline checkout that was renamed, has no remote naming it, and is allowlisted only through a clone made by hand, or one
    that sits in an allowlisted repo as a plain directory (not a submodule, not a repo of its own) under another name."""
    ident = repo_identity(path)
    hay = [ident["common_dir"], ident["toplevel"], *ident["worktrees"]]
    parts = [q.lower() for h in hay for q in Path(h).parts]
    if PIPELINE_NAME in parts or any(PIPELINE_NAME in r.lower() for r in ident["remotes"]):
        raise PolicyError("pipeline_refused", f"{PIPELINE_NAME} is never entered by the dev agent (the repo at {path} is a checkout or worktree of it)")
    if any(PIPELINE_NAME in n.lower() for n in ident["nested"]):
        raise PolicyError("pipeline_refused", f"{PIPELINE_NAME} is never entered by the dev agent (the repo at {path} has it as a submodule or "
                          "nested repo: a gitlink, a submodule URL or path in .gitmodules, or the repo's own submodule config)")
    if declared_remote and ident["remotes"] and _norm_remote(declared_remote) not in {_norm_remote(r) for r in ident["remotes"]}:
        raise PolicyError("repo_unidentified", f"repos.yaml says the remote of {path} is {declared_remote!r} but git lists "
                          f"{sorted(set(ident['remotes']))}; the repo cannot be identified, so it is refused")


def _git(path: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(path), *args], capture_output=True, text=True, timeout=30).stdout.strip()


def repos_file() -> Path:
    from arail.dev.slots import dev_data_dir
    return dev_data_dir() / "repos.yaml"


def load_allowlist(path: Optional[Path] = None, *, default_repo_root: Optional[Path] = None) -> dict[str, RepoEntry]:
    """``lab/data/dev/repos.yaml``. When absent, the one S1 entry is this checkout (``qukaizen-arail``).

    A ``qukaizen-pipeline`` entry raises ``PolicyError`` whatever the file says.
    """
    import yaml
    path = path or repos_file()
    out: dict[str, RepoEntry] = {}
    if path.exists():
        doc = yaml.safe_load(path.read_text()) or {}
        for raw in doc.get("repos") or []:
            name, rpath, remote = str(raw.get("name", "")), raw.get("path", ""), str(raw.get("remote", ""))
            refuse_pipeline(name, rpath, remote)
            if Path(str(rpath)).expanduser().exists():
                refuse_pipeline_repo(rpath, remote)
            cmds = [tuple(c) for c in raw.get("commands") or []] or [tuple(c) for c in DEFAULT_COMMANDS]
            out[name] = RepoEntry(name=name, path=Path(str(rpath)).expanduser(), product=str(raw.get("product", name)),
                                  remote=remote, commands=cmds, tools={k: str(v) for k, v in (raw.get("tools") or {}).items()})
        return out
    root = default_repo_root or Path(__file__).resolve().parents[3]
    remote = _git(root, "remote", "get-url", "origin") if (root / ".git").exists() else ""
    refuse_pipeline("qukaizen-arail", root, remote)
    if (root / ".git").exists():
        refuse_pipeline_repo(root)
    out["qukaizen-arail"] = RepoEntry(name="qukaizen-arail", path=root, product="arail", remote=remote)
    return out


def argv_allowed(entry: RepoEntry, argv: list[str]) -> bool:
    """The argv starts with an allowlisted prefix. ``argv[0]`` is compared by basename, so an
    absolute interpreter path matches ``python``; every later token must match exactly."""
    if not argv or not all(isinstance(a, str) for a in argv):
        return False
    head = os.path.basename(argv[0])
    if re.fullmatch(r"python[0-9.]*", head):
        head = "python"
    probe = (head, *argv[1:])
    return any(probe[:len(p)] == tuple(p) for p in entry.commands)
