"""Git for the dev agent: worktree and branch, the loop's commits, diff and protected digests.

The loop is trusted code and runs these commands itself, outside the sandbox. The model has no
git verb that writes. Commits are refused unless HEAD is the task branch, and files that match a
deny glob are never staged.
"""
from __future__ import annotations

import hashlib
import os
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from arail.dev import policy
from arail.dev.policy import RepoEntry
from arail.nucleus.evals.hash import canonical_json

IDENTITY = ["-c", "user.name=arail-dev", "-c", "user.email=arail-dev@localhost", "-c", "commit.gpgsign=false",
            "-c", "core.hooksPath=/dev/null"]
PROTECTED_BRANCHES = ("main", "master")


class Refused(Exception):
    """The task is refused before any change (exit 1)."""


def git(cwd: Path, *args: str, check: bool = False, timeout: int = 120, ident: bool = False) -> subprocess.CompletedProcess:
    cmd = ["git", *(IDENTITY if ident else []), "-C", str(cwd), *args]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout,
                       env={**policy.scrub_env(dict(os.environ)), "GIT_OPTIONAL_LOCKS": "0"})
    if check and r.returncode != 0:
        raise RuntimeError(f"git {' '.join(args[:3])} failed: {(r.stderr or r.stdout).strip()[:300]}")
    return r


def blob_bytes(repo: Path, rev: str, path: str) -> Optional[bytes]:
    """The raw content of ``path`` at ``rev``, or None when it does not exist there."""
    r = subprocess.run(["git", "-C", str(repo), "cat-file", "blob", f"{rev}:{path}"], capture_output=True, timeout=120,
                       env={**policy.scrub_env(dict(os.environ)), "GIT_OPTIONAL_LOCKS": "0"})
    return r.stdout if r.returncode == 0 else None


def modes(repo: Path, rev: str, paths: list[str]) -> dict[str, str]:
    """The git file mode of each of ``paths`` at ``rev`` (``100644``, ``100755``, ``120000`` symlink, ``160000`` gitlink); a path absent at
    ``rev`` is left out. One ``git ls-tree`` per 200 paths."""
    out: dict[str, str] = {}
    for i in range(0, len(paths), 200):
        r = git(repo, "ls-tree", "-z", rev, "--", *paths[i:i + 200])
        for rec in r.stdout.split("\0"):
            meta, _, name = rec.partition("\t")
            if name and meta:
                out[name] = meta.split()[0]
    return out


def default_workdir(repo: RepoEntry) -> Path:
    env = os.getenv("ARAIL_DEV_WORKDIR")
    return Path(env) if env else repo.path.parent / f"{repo.name}-dev-wt"


def branch_name(repo: RepoEntry, slug: str) -> str:
    return f"qukaizen/{repo.product}-{slug}"


@dataclass
class Worktree:
    path: Path
    branch: str
    base: str
    repo_path: Path
    links: list = field(default_factory=list)      # [{path, target}] symlinks applied after creation (toolchain dirs)


def preflight(repo: RepoEntry, branch: str, base: str, base_ref: str) -> None:
    """Raise ``Refused`` when the branch exists or is main/master, or the base is a dirty checkout's HEAD (F23)."""
    if branch.split("/")[-1] in PROTECTED_BRANCHES or branch in PROTECTED_BRANCHES:
        raise Refused(f"branch {branch!r} is a protected name")
    if git(repo.path, "rev-parse", "--verify", "--quiet", f"refs/heads/{branch}").returncode == 0:
        raise Refused(f"branch {branch!r} already exists; the agent never reuses or moves a branch (use `dev continue`)")
    head = git(repo.path, "rev-parse", "HEAD").stdout.strip()
    if head == base and git(repo.path, "status", "--porcelain", "--untracked-files=no").stdout.strip():
        raise Refused(f"{repo.name} has uncommitted changes and the base ({base_ref}) is its HEAD: "
                      "the worktree would silently omit them. Commit or stash them, or name another base")


def create(repo: RepoEntry, task_id: str, branch: str, base: str, workdir_root: Optional[Path] = None,
           links: Optional[list] = None) -> Worktree:
    root = workdir_root or default_workdir(repo)
    path = root / task_id
    if path.exists():
        raise Refused(f"worktree path {path} already exists")
    root.mkdir(parents=True, exist_ok=True)
    git(repo.path, "worktree", "add", "-q", "-b", branch, str(path), base, check=True)
    wt = Worktree(path=path, branch=branch, base=base, repo_path=repo.path, links=list(links or []))
    for ln in wt.links:
        apply_link(path, ln)
    return wt


def apply_link(wt_path: Path, link: dict) -> None:
    """Make a toolchain directory (``node_modules``) available in a worktree: a symlink, or with ``mode: clone`` a
    copy-on-write copy (APFS ``cp -c``) for tools that write into it (vitest). Either way the source is never written."""
    dest = wt_path / link["path"]
    if not dest.exists() and not dest.is_symlink():
        dest.parent.mkdir(parents=True, exist_ok=True)
        if link.get("mode") == "clone":
            r = subprocess.run(["cp", "-c", "-R", link["target"], str(dest)], capture_output=True, text=True)
            if r.returncode != 0:
                raise RuntimeError(f"cannot clone {link['target']}: {r.stderr.strip()[:200]}")
        else:
            os.symlink(link["target"], dest)
    exclude = Path(git(wt_path, "rev-parse", "--git-path", "info/exclude").stdout.strip())
    exclude = exclude if exclude.is_absolute() else wt_path / exclude
    exclude.parent.mkdir(parents=True, exist_ok=True)
    with open(exclude, "a") as fh:
        fh.write(f"/{link['path']}\n")


def head_sha(path: Path) -> str:
    return git(path, "rev-parse", "HEAD", check=True).stdout.strip()


def current_branch(path: Path) -> str:
    return git(path, "rev-parse", "--abbrev-ref", "HEAD").stdout.strip()


def foreign_files(path: Path, links: Optional[list] = None) -> list[str]:
    """Files (and symlinks) in the work tree that are not in the HEAD tree, that git does not list as untracked, and that the harness did
    not link: what git ignores. Sandboxed code can leave one there (a pytest ``.pyc``, a ``.pth``, a ``conftest`` in an ignored directory)
    that runs unsandboxed when the owner runs the tests (QA3-L2).

    It is computed from the committed tree and the filesystem, not from the ignore rules, so a ``.gitignore`` or ``info/exclude`` entry the
    model adds cannot hide a file from it. Left out: ``.git``, a harness link (a ``node_modules`` symlink, or a clone whose contents
    are not watched), and a directory that holds its own ``.git`` (a gitlink, which the verifier fails by itself)."""
    committed = set(git(path, "ls-tree", "-r", "-z", "--name-only", "HEAD").stdout.split("\0"))
    visible = {rec[3:] for rec in git(path, "status", "--porcelain=v1", "-z", "--untracked-files=all").stdout.split("\0") if rec.startswith("?? ")}
    skip = {str(ln["path"]).strip("/") for ln in (links or [])}
    root = str(path)
    found: list[str] = []
    for dirpath, dirnames, filenames in os.walk(root):
        rel_dir = os.path.relpath(dirpath, root)
        rel_dir = "" if rel_dir == "." else rel_dir
        keep = []
        for d in dirnames:
            rel = os.path.join(rel_dir, d)
            full = os.path.join(dirpath, d)
            if d == ".git" or rel in skip or os.path.lexists(os.path.join(full, ".git")) or rel in committed:
                continue
            if os.path.islink(full):
                if rel not in visible:
                    found.append(rel)
                continue
            keep.append(d)
        dirnames[:] = keep
        for f in filenames:
            rel = os.path.join(rel_dir, f)
            if f == ".git" and not rel_dir or rel in skip or rel in committed or rel in visible:
                continue
            found.append(rel)
    return sorted(found)


def sweep_foreign(path: Path, links: Optional[list] = None) -> int:
    """Remove every file ``foreign_files`` lists, and the directories that leaves empty. Returns how many files were removed. Run before the
    verifier and before the record, so the task worktree is handed back with nothing in it that model-run code made or changed in an
    ignored path (QA3-L2)."""
    n = 0
    for rel in foreign_files(path, links):
        full = Path(path) / rel
        try:
            full.unlink()
            n += 1
        except OSError:
            continue
        parent = full.parent
        while parent != Path(path):
            try:
                parent.rmdir()
            except OSError:
                break
            parent = parent.parent
    return n


def is_clean(path: Path, links: Optional[list] = None) -> bool:
    """True only for the root of a git work tree with no change and no file in an ignored path that is not the harness's own. A missing directory, a directory that is not a work tree, or one that
    sits inside another repo is not clean: git's failure must not read as an empty status (QA-L4)."""
    top = git(path, "rev-parse", "--show-toplevel")
    if top.returncode != 0 or os.path.realpath(top.stdout.strip()) != os.path.realpath(str(path)):
        return False
    st = git(path, "status", "--porcelain", "--untracked-files=normal")
    return st.returncode == 0 and st.stdout.strip() == "" and not foreign_files(path, links)


@dataclass
class CommitResult:
    sha: Optional[str]                  # None when nothing was committed
    blocked: list = field(default_factory=list)   # staged paths that a deny glob kept out


def commit_changes(wt: Worktree, message: str) -> CommitResult:
    """Stage everything not ignored, unstage any path a deny glob matches, commit. Refused unless HEAD is the task branch."""
    if current_branch(wt.path) != wt.branch:
        raise Refused(f"HEAD is {current_branch(wt.path)!r}, not the task branch {wt.branch!r}; refusing to commit")
    git(wt.path, "add", "-A", check=True)
    staged = [p for p in git(wt.path, "diff", "--cached", "--name-only", "-z").stdout.split("\0") if p]
    blocked = [p for p in staged if policy.deny_match(p)]
    for p in blocked:
        git(wt.path, "rm", "-q", "--cached", "-f", "--", p)
    if not [p for p in staged if p not in blocked]:
        return CommitResult(None, blocked)
    git(wt.path, "commit", "-q", "-m", message, ident=True, check=True)
    return CommitResult(head_sha(wt.path), blocked)


def diff_summary(path: Path, base: str, head: str = "HEAD") -> dict:
    """``{diff_digest, files: [{path, before, after}]}``: blob ids at base and head for each changed path."""
    raw = git(path, "diff", "--raw", "--no-abbrev", "-z", base, head, check=True).stdout.split("\0")
    files, i = [], 0
    while i + 1 < len(raw) and raw[i].startswith(":"):
        meta = raw[i].split()
        before, after = meta[2], meta[3]
        zero = "0" * 40
        files.append({"path": raw[i + 1], "before": None if before == zero else before, "after": None if after == zero else after})
        i += 2
    patch = git(path, "diff", "--binary", "--no-color", base, head, check=True).stdout
    return {"diff_digest": "sha256:" + hashlib.sha256(patch.encode("utf-8", "replace")).hexdigest(),
            "files": sorted(files, key=lambda f: f["path"])}


def protected_digest(path: Path, ref: str, globs: list[str]) -> str:
    """Digest of every file at ``ref`` whose path matches a protected glob (path and blob id)."""
    out = git(path, "ls-tree", "-r", "-z", "--full-tree", ref, check=True).stdout.split("\0")
    entries = []
    for ent in out:
        if not ent:
            continue
        meta, _, p = ent.partition("\t")
        if policy.matches_any(globs, p):
            entries.append([p, meta.split()[2]])
    return "sha256:" + hashlib.sha256(canonical_json(sorted(entries))).hexdigest()


def discard(wt: Worktree) -> None:
    """Remove a worktree and its branch. Used only when the task is NOT_RUN: the agent just made both."""
    git(wt.repo_path, "worktree", "remove", "--force", str(wt.path))
    git(wt.repo_path, "branch", "-D", wt.branch)
