"""The dev agent's tools: read, search, list, three edits, run_check, read-only git.

There is no write-git tool, no shell and no network tool: the model never types a command line.
Every path goes through ``policy.resolve_in_worktree``; every result is redacted and capped at
8,000 characters. A failed edit leaves the file untouched and returns a reason plus a fresh
numbered window with the file's new ``version``.
"""
from __future__ import annotations

import ast
import hashlib
import json
import os
import re
import signal
import subprocess
import tempfile
import threading
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Optional

from arail.dev import accept, policy
from arail.dev.policy import PathDenied

RESULT_CAP = 8000
READ_LINES = 200
SEARCH_HITS = 50
LIST_ENTRIES = 200
SEARCH_LINE_CAP = 2000
SEARCH_TIMEOUT_S = 5
WRITE_CAP = 200_000
GIT_VERBS = ("status", "diff", "log", "show")
EDIT_REASONS = ("stale_version", "no_match", "ambiguous", "protected", "out_of_range", "denied", "not_text", "exists", "bad_args", "shadow")
SKIP_DIRS = {".git", "node_modules", ".venv", "venv", "__pycache__", ".pytest_cache", "dist", "build"}


def _fn(name: str, description: str, props: dict, required: list[str]) -> dict:
    return {"type": "function", "function": {"name": name, "description": description,
            "parameters": {"type": "object", "properties": props, "required": required}}}


TOOLS = [
    _fn("read_file", f"Read a file with line numbers ({READ_LINES} lines per call). Returns a version you need for replace_lines.",
        {"path": {"type": "string"}, "start": {"type": "integer"}, "end": {"type": "integer"}}, ["path"]),
    _fn("search", "Search the repo with a regular expression (falls back to literal text). Optional glob limits files, e.g. src/**/*.py.",
        {"pattern": {"type": "string"}, "glob": {"type": "string"}}, ["pattern"]),
    _fn("list_dir", "List one directory level.", {"path": {"type": "string"}}, []),
    _fn("replace_lines", "Replace lines start..end (inclusive, as numbered by read_file) with new_text. new_text must not "
        "contain line numbers. version must be the version read_file returned; if it is stale you get a fresh window. Preferred edit.",
        {"path": {"type": "string"}, "start": {"type": "integer"}, "end": {"type": "integer"},
         "version": {"type": "string"}, "new_text": {"type": "string"}}, ["path", "start", "end", "version", "new_text"]),
    _fn("edit_file", "Replace one exact occurrence of old with new (whitespace differences are tolerated when the match is unique).",
        {"path": {"type": "string"}, "old": {"type": "string"}, "new": {"type": "string"}}, ["path", "old", "new"]),
    _fn("write_file", "Create a NEW file. Refuses a path that exists; use replace_lines for existing files.",
        {"path": {"type": "string"}, "content": {"type": "string"}}, ["path", "content"]),
    _fn("run_check", "Run an acceptance check by id, or id 'syntax' to syntax-check the files you changed. Returns exit code and output tail.",
        {"id": {"type": "string"}}, ["id"]),
    _fn("git_info", "Read-only git: status, diff, log (last 20), show.",
        {"verb": {"type": "string", "enum": list(GIT_VERBS)}, "arg": {"type": "string"}}, ["verb"]),
]
TOOL_NAMES = [t["function"]["name"] for t in TOOLS]


EDIT_FAIL_REASONS = EDIT_REASONS + ("outside_worktree", "bad_path", "other")


def edit_fail_code(reason: Optional[str]) -> str:
    """The ledger's ``edit_fail_reason``: one of ``EDIT_FAIL_REASONS``, never free text, a file's contents or a path."""
    return reason if reason in EDIT_FAIL_REASONS else "other"


@dataclass
class ToolResult:
    text: str
    kind: str                       # read | search | list | edit_ok | edit_failed | run | git | error
    ok: bool = True
    reason: Optional[str] = None    # edit failure reason, or error code
    path: Optional[str] = None      # relative path the call touched
    exit_code: Optional[int] = None
    check_id: Optional[str] = None


@dataclass
class ToolContext:
    worktree: Path
    acceptance: list[dict]                              # [{id, kind, argv, cwd, timeout_s, env}]
    protected: list[str]
    runner: Callable[..., Any]                          # TaskSandbox.run
    baseline_tests: dict = field(default_factory=dict)  # acceptance id -> the baseline run's counts (the count floor, review R4-B1)
    shadow: Any = None                                  # shadow.ShadowGuard: refuses a new file that would take an installed module's name
    redactions: int = 0
    edit_fail_file: Optional[str] = None
    edit_fail_streak: int = 0
    changed: set = field(default_factory=set)

    def __post_init__(self) -> None:
        self.worktree = Path(os.path.realpath(self.worktree))


def version_of(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()[:12]


def _cap(text: str, n: int = RESULT_CAP) -> str:
    return text if len(text) <= n else text[: n - 40] + f"\n... [truncated, {len(text) - n + 40} chars]"


def _int(v: Any, default: Optional[int] = None) -> Optional[int]:
    if v is None or v == "":
        return default
    try:
        return int(v)
    except (TypeError, ValueError):
        return default


def _numbered(lines: list[str], s: int, e: int) -> str:
    return "\n".join(f"{i}: {lines[i - 1]}" for i in range(s, e + 1))


def _window(path: str, text: str, around: int) -> str:
    """A fresh numbered window (up to READ_LINES lines) centred on ``around``, with the current version."""
    lines = text.splitlines()
    n = len(lines)
    if n == 0:
        return f"{path} is empty. version={version_of(text.encode())}"
    s = max(1, min(around - READ_LINES // 2, n - READ_LINES + 1))
    e = min(n, s + READ_LINES - 1)
    return f"{path} lines {s}-{e} of {n} version={version_of(text.encode())}\n{_numbered(lines, s, e)}"


@contextmanager
def _deadline(seconds: int):
    """SIGALRM deadline for a model-supplied regex (the regex engine checks signals while matching). Where signals cannot
    be used (not the main thread) there is no deadline; the per-line cap still bounds the damage."""
    if threading.current_thread() is not threading.main_thread() or not hasattr(signal, "setitimer"):
        yield
        return

    def _raise(signum, frame):
        raise TimeoutError("search timed out")
    old = signal.signal(signal.SIGALRM, _raise)
    signal.setitimer(signal.ITIMER_REAL, seconds)
    try:
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, old)


class ToolRunner:
    def __init__(self, ctx: ToolContext) -> None:
        self.ctx = ctx

    # ---- dispatch --------------------------------------------------------
    def call(self, name: str, args: dict) -> ToolResult:
        fn = getattr(self, f"_t_{name}", None)
        if fn is None or name not in TOOL_NAMES:
            return self._done(ToolResult(f"unknown tool {name!r}", "error", False, "unknown_tool"))
        try:
            res = fn(**args)
        except PathDenied as exc:
            res = ToolResult(f"error ({exc.code}): {exc}", "edit_failed" if name in ("replace_lines", "edit_file", "write_file") else "error",
                             False, "denied" if exc.code == "denied" else exc.code)
            if res.kind == "edit_failed":
                self._note_edit(None, False)
        except TypeError as exc:
            res = ToolResult(f"error (bad_args): {exc}", "error", False, "bad_args")
        except Exception as exc:  # noqa: BLE001 - a tool bug must reach the model as text, not crash the loop
            res = ToolResult(f"error ({type(exc).__name__}): {str(exc)[:200]}", "error", False, type(exc).__name__)
        return self._done(res)

    def _done(self, res: ToolResult) -> ToolResult:
        text, n = policy.redact_text(res.text)
        self.ctx.redactions += n
        res.text = _cap(text)
        return res

    def _note_edit(self, rel: Optional[str], ok: bool) -> None:
        c = self.ctx
        if ok:
            c.edit_fail_file, c.edit_fail_streak = None, 0
        elif rel is not None and rel == c.edit_fail_file:
            c.edit_fail_streak += 1
        else:
            c.edit_fail_file, c.edit_fail_streak = rel, 1

    def _path(self, path: str) -> tuple[Path, str]:
        real = policy.resolve_in_worktree(self.ctx.worktree, path)
        return real, policy.rel_to(self.ctx.worktree, real)

    def _read_text(self, real: Path) -> Optional[str]:
        try:
            data = real.read_bytes()
        except (IsADirectoryError, FileNotFoundError):
            return None
        if b"\x00" in data[:8192]:
            raise ValueError("binary file")
        return data.decode("utf-8", "replace")

    # ---- reading -----------------------------------------------------------
    def _t_read_file(self, path: str, start: Any = None, end: Any = None) -> ToolResult:
        real, rel = self._path(path)
        if real.is_dir():
            return ToolResult(f"error (is_directory): {rel} is a directory; use list_dir", "error", False, "is_directory", rel)
        if not real.exists():
            parent = real.parent if real.parent.is_dir() else self.ctx.worktree
            near = sorted(p.name for p in parent.iterdir() if not policy.deny_match(p.name))[:30]
            return ToolResult(f"error (no_such_file): {rel} does not exist. Entries in {policy.rel_to(self.ctx.worktree, parent) or '.'}: "
                              f"{', '.join(near)}", "error", False, "no_such_file", rel)
        text = self._read_text(real)
        lines = text.splitlines()
        n = len(lines)
        if n == 0:
            return ToolResult(f"{rel} is empty. version={version_of(text.encode())}", "read", True, path=rel)
        s = max(1, _int(start, 1))
        e = min(n, _int(end, s + READ_LINES - 1), s + READ_LINES - 1)
        if s > n:
            return ToolResult(f"error (out_of_range): {rel} has {n} lines", "error", False, "out_of_range", rel)
        return ToolResult(f"{rel} lines {s}-{e} of {n} version={version_of(text.encode())}\n{_numbered(lines, s, e)}",
                          "read", True, path=rel)

    def _t_search(self, pattern: str, glob: Optional[str] = None) -> ToolResult:
        try:
            with _deadline(SEARCH_TIMEOUT_S):
                return self._search(pattern, glob)
        except TimeoutError:
            return ToolResult(f"error (search_timeout): the search timed out after {SEARCH_TIMEOUT_S} s; use a simpler pattern or a glob",
                              "error", False, "search_timeout")

    def _search(self, pattern: str, glob: Optional[str] = None) -> ToolResult:
        if not pattern:
            return ToolResult("error (bad_args): empty pattern", "error", False, "bad_args")
        try:
            rx = re.compile(pattern)
        except re.error:
            rx = re.compile(re.escape(pattern))
        hits: list[str] = []
        root = self.ctx.worktree
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
            for fn in sorted(filenames):
                p = Path(dirpath) / fn
                rel = p.relative_to(root).as_posix()
                if policy.deny_match(rel) or (glob and not policy.glob_match(glob, rel)) or p.is_symlink():
                    continue
                try:
                    if p.stat().st_size > 1_000_000:
                        continue
                    data = p.read_bytes()
                except OSError:
                    continue
                if b"\x00" in data[:4096]:
                    continue
                for i, ln in enumerate(data.decode("utf-8", "replace").splitlines(), 1):
                    if rx.search(ln[:SEARCH_LINE_CAP]):
                        hits.append(f"{rel}:{i}: {ln.strip()[:200]}")
                        if len(hits) >= SEARCH_HITS:
                            return ToolResult(_cap("\n".join(hits) + f"\n... stopped at {SEARCH_HITS} hits"), "search", True)
        return ToolResult("\n".join(hits) or "no matches", "search", True)

    def _t_list_dir(self, path: str = ".") -> ToolResult:
        real, rel = self._path(path or ".")
        if not real.is_dir():
            return ToolResult(f"error (not_a_directory): {rel or '.'}", "error", False, "not_a_directory")
        names = []
        for p in sorted(real.iterdir(), key=lambda q: (not q.is_dir(), q.name)):
            r = p.relative_to(self.ctx.worktree).as_posix() if not p.is_symlink() else None
            if p.name in SKIP_DIRS or (r and policy.deny_match(r)):
                continue
            names.append(p.name + ("/" if p.is_dir() else ""))
        more = f"\n... {len(names) - LIST_ENTRIES} more" if len(names) > LIST_ENTRIES else ""
        return ToolResult("\n".join(names[:LIST_ENTRIES]) + more or "(empty)", "list", True)

    # ---- editing -----------------------------------------------------------
    def _protected(self, rel: str) -> bool:
        return policy.matches_any(self.ctx.protected, rel)

    def _node_modules(self, rel: str) -> Optional[ToolResult]:
        if "node_modules" in rel.split("/"):
            return self._fail(rel, "shadow", f"{rel} is inside node_modules: it would replace a tool the acceptance command runs; change the source instead")
        return None

    def _fail(self, rel: str, reason: str, detail: str, window: str = "") -> ToolResult:
        self._note_edit(rel, False)
        return ToolResult(f"edit failed ({reason}): {detail}" + (f"\n{window}" if window else ""), "edit_failed", False, reason, rel)

    def _commit_write(self, real: Path, rel: str, text: str) -> ToolResult:
        mode = real.stat().st_mode & 0o777 if real.exists() else 0o644
        fd, tmp = tempfile.mkstemp(dir=real.parent, prefix=".edit-")
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="") as fh:
                fh.write(text)
            os.chmod(tmp, mode)
            os.replace(tmp, real)
        finally:
            if os.path.exists(tmp):
                os.unlink(tmp)
        self.ctx.changed.add(rel)
        self._note_edit(rel, True)
        syn = self._syntax(real, rel)
        return ToolResult(f"edit applied to {rel}. version={version_of(text.encode())}. syntax: {syn}", "edit_ok", True, path=rel)

    def _syntax(self, real: Path, rel: str) -> str:
        """Post-edit check of the one file: Python by parsing (no execution), JSON by loading, JS by ``node --check`` in the sandbox."""
        suffix = real.suffix
        try:
            if suffix == ".py":
                ast.parse(real.read_text(), filename=rel)
            elif suffix == ".json":
                json.loads(real.read_text())
            elif suffix in (".js", ".mjs", ".cjs"):
                r = self.ctx.runner(["node", "--check", str(real)], cwd=self.ctx.worktree, timeout_s=30)
                if r.rc != 0:
                    return "FAILED " + policy.redact_text(r.output.strip().splitlines()[0] if r.output.strip() else "node --check failed")[0][:200]
            else:
                return "not checked (no checker for this file type)"
        except SyntaxError as exc:
            return f"FAILED line {exc.lineno}: {exc.msg}"
        except ValueError as exc:
            return f"FAILED {str(exc)[:160]}"
        return "ok"

    def _t_replace_lines(self, path: str, start: Any, end: Any, version: str, new_text: str) -> ToolResult:
        real, rel = self._path(path)
        if self._protected(rel):
            return self._fail(rel, "protected", f"{rel} is a protected file (tests and test configuration); change the source instead")
        if (nm := self._node_modules(rel)):
            return nm
        text = self._read_text(real)
        if text is None:
            return self._fail(rel, "no_match", f"{rel} does not exist; use write_file for a new file")
        s, e = _int(start), _int(end)
        if s is None or e is None or not isinstance(new_text, str):
            return self._fail(rel, "bad_args", "start and end must be integers and new_text a string")
        win = _window(rel, text, s or 1)
        if str(version) != version_of(text.encode()):
            return self._fail(rel, "stale_version", f"version {version!r} is not the file's current version; line numbers may have moved", win)
        n = len(text.splitlines())
        if not (1 <= s <= e <= n):
            return self._fail(rel, "out_of_range", f"lines {s}-{e} are outside 1-{n}", win)
        eol = "\r\n" if "\r\n" in text else "\n"
        parts = text.split(eol)
        new = new_text.rstrip("\r\n").split("\n") if new_text.strip("\r\n") != "" else []
        parts[s - 1:e] = [ln.rstrip("\r") for ln in new]
        return self._commit_write(real, rel, eol.join(parts))

    def _t_edit_file(self, path: str, old: str, new: str) -> ToolResult:
        real, rel = self._path(path)
        if self._protected(rel):
            return self._fail(rel, "protected", f"{rel} is a protected file (tests and test configuration); change the source instead")
        if (nm := self._node_modules(rel)):
            return nm
        text = self._read_text(real)
        if text is None:
            return self._fail(rel, "no_match", f"{rel} does not exist")
        if not isinstance(old, str) or not old or not isinstance(new, str):
            return self._fail(rel, "bad_args", "old must be a non-empty string and new a string")
        spans = [(m.start(), m.end()) for m in re.finditer(re.escape(old), text)]
        how = "exact"
        if not spans:
            toks = old.split()
            if toks:
                rx = r"\s+".join(re.escape(t) for t in toks)
                spans = [(m.start(), m.end()) for m in re.finditer(rx, text)]
                how = "whitespace-normalised"
                if len(spans) == 1 and old[:1] in " \t":
                    ls = text.rfind("\n", 0, spans[0][0]) + 1
                    if text[ls:spans[0][0]].strip() == "":
                        spans = [(ls, spans[0][1])]
        if not spans:
            first = next((t.strip() for t in old.splitlines() if t.strip()), "")
            around = next((i for i, ln in enumerate(text.splitlines(), 1) if first and first in ln), 1)
            return self._fail(rel, "no_match", "old did not match anywhere, even ignoring whitespace", _window(rel, text, around))
        if len(spans) > 1:
            where = [text.count("\n", 0, s) + 1 for s, _ in spans][:8]
            return self._fail(rel, "ambiguous", f"old matched {len(spans)} times (lines {where}); include more surrounding text, or use replace_lines",
                              _window(rel, text, where[0]))
        s, e = spans[0]
        res = self._commit_write(real, rel, text[:s] + new + text[e:])
        if how != "exact":
            res.text += " (matched ignoring whitespace)"
        return res

    def _t_write_file(self, path: str, content: str) -> ToolResult:
        real, rel = self._path(path)
        if self._protected(rel):
            return self._fail(rel, "protected", f"{rel} is a protected file")
        if (nm := self._node_modules(rel)):
            return nm
        if real.exists():
            return self._fail(rel, "exists", f"{rel} already exists; write_file only creates new files. Use replace_lines")
        if not isinstance(content, str) or len(content) > WRITE_CAP:
            return self._fail(rel, "bad_args", f"content must be a string of at most {WRITE_CAP} characters")
        if self.ctx.shadow is not None:
            from arail.dev.shadow import ShadowProbeError
            try:
                why = self.ctx.shadow.refuses_new_file(rel, self.ctx.worktree)
            except ShadowProbeError as exc:
                why = f"cannot tell whether {rel} would shadow an installed module ({exc})"
            if why:
                return self._fail(rel, "shadow", f"{why}; a new file may not take the name of a module the acceptance command imports. Pick another name")
        real.parent.mkdir(parents=True, exist_ok=True)
        return self._commit_write(real, rel, content)

    # ---- running -----------------------------------------------------------
    def acceptance_by_id(self, cid: str) -> Optional[dict]:
        return next((a for a in self.ctx.acceptance if a["id"] == cid), None)

    def run_acceptance(self, a: dict) -> Any:
        cwd = policy.resolve_in_worktree(self.ctx.worktree, a.get("cwd") or ".")
        return self.ctx.runner(a["argv"], cwd=cwd, env_extra=a.get("env") or {}, timeout_s=float(a.get("timeout_s", 300)))

    def _t_run_check(self, id: str) -> ToolResult:  # noqa: A002 - the tool's argument is named id
        if id == "syntax":
            return self._syntax_all()
        a = self.acceptance_by_id(id)
        if a is None:
            ids = ", ".join([x["id"] for x in self.ctx.acceptance] + ["syntax"])
            return ToolResult(f"error (unknown_check): {id!r}; the checks are: {ids}", "error", False, "unknown_check")
        r = self.run_acceptance(a)
        tail = "\n".join(r.output.strip().splitlines()[-60:])
        head = "TIMED OUT" if r.timed_out else f"exit code {r.rc}"
        floor, why = accept.check_floor(a["argv"], self.ctx.baseline_tests.get(id), accept.final_summary(r.output, a["argv"]), r.rc)
        if r.rc == 0 and floor == "failed":
            head = f"exit code 0 but {why}"
        return ToolResult(f"{id}: {head} in {r.seconds:.1f}s\n{tail}", "run", r.rc == 0 and floor != "failed", None, None, r.rc, id)

    def _syntax_all(self) -> ToolResult:
        if not self.ctx.changed:
            return ToolResult("syntax: no files changed yet", "run", True, exit_code=0, check_id="syntax")
        out, bad = [], 0
        for rel in sorted(self.ctx.changed):
            real = self.ctx.worktree / rel
            if not real.exists():
                continue
            res = self._syntax(real, rel)
            bad += res.startswith("FAILED")
            out.append(f"{rel}: {res}")
        return ToolResult("\n".join(out), "run", bad == 0, exit_code=1 if bad else 0, check_id="syntax")

    def _t_git_info(self, verb: str, arg: Optional[str] = None) -> ToolResult:
        if verb not in GIT_VERBS:
            return ToolResult(f"error (bad_args): verb must be one of {', '.join(GIT_VERBS)}", "error", False, "bad_args")
        argv = {"status": ["status", "--short"], "diff": ["diff", "--stat", "--patch", "--no-color"],
                "log": ["log", "-n", "20", "--oneline", "--no-color"], "show": ["show", "--stat", "--patch", "--no-color"]}[verb]
        if arg:
            if verb == "show" and re.fullmatch(r"(HEAD(~\d{1,3})?|[0-9a-f]{4,40})", arg):
                argv.append(arg)
            elif verb == "diff" and not arg.startswith("-"):
                argv += ["--", str(policy.rel_to(self.ctx.worktree, policy.resolve_in_worktree(self.ctx.worktree, arg)))]
            else:
                return ToolResult("error (bad_args): arg must be a commit (show) or a path (diff)", "error", False, "bad_args")
        r = subprocess.run(["git", "-C", str(self.ctx.worktree), "--no-pager", *argv], capture_output=True, text=True, timeout=30,
                           env={**policy.scrub_env(dict(os.environ)), "GIT_PAGER": "cat"})
        return ToolResult((r.stdout + r.stderr).strip() or "(no output)", "git", r.returncode == 0)
