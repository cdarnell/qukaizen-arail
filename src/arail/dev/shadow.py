"""Shadowing (review R3-B1): a new file that takes the place of a module the acceptance command imports.

``python -m pytest`` puts the working directory, then every ``PYTHONPATH`` entry, ahead of site-packages and (for modules not yet
loaded) ahead of the standard library, so a new ``pytest.py`` holding ``sys.exit(0)`` runs in place of pytest, and a ``src/pluggy.py`` in
place of one of its imports. The same holds for ``py_compile.py`` and ``ruff.py``. A path the model **adds** is therefore refused by the
write tool and failed by the verifier when its top-level module name, under any import root of the acceptance command, is a standard
library module, an installed one, or the module a ``python -m`` command runs. A path with a ``node_modules`` component is refused too.

Round 4 adds two rules. R4-S1: an added ``X.py`` (or new package ``X/__init__.py``) anywhere in the tree whose parent directory is not a
regular package at BASE (a package the same change makes does not count, review R5-A4) is refused when ``X`` is such a name, wherever it sits, because pytest's package basedir, a ``pythonpath`` ini key or an editable
install can put any directory on the path. R4-S2: a new top-level module whose name is an existing repo module under any import root is refused.

The probe runs the acceptance interpreter (the one the first python command resolves to) as ``python -E`` in an empty temporary directory,
with the real ``HOME`` so a user site-packages directory answers as the acceptance run would see it (R4-S4); the worktree and ``PYTHONPATH``
cannot answer for it. If it cannot answer, the answer is "unknown", which is never a pass.
"""
from __future__ import annotations

import json
import os
import posixpath
import re
import subprocess
import sys
import tempfile
from typing import Callable, Iterable, Optional

from arail.dev import policy, sandbox

_PROBE = r"""
import importlib.util, json, sys
std = getattr(sys, "stdlib_module_names", frozenset()) | set(sys.builtin_module_names)
out = []
for n in sys.argv[1:]:
    if n in std:
        out.append(n)
        continue
    try:
        found = importlib.util.find_spec(n) is not None
    except Exception:
        found = False
    if found:
        out.append(n)
print(json.dumps(out))
"""


# QA-H2: a file an interpreter or runtime loads as a module WITHOUT source. The rule is on what the file is, not where it sits: every
# directory can become an import root (cwd, PYTHONPATH, pytest's basedir, a ``pythonpath`` ini key), so the name rule applies at any
# depth, and the content rule (a NUL byte: every .pyc, ELF/Mach-O/PE image, wasm module and zip has one near its start) catches a
# compiled module under any name.
COMPILED_SUFFIX = re.compile(r"(?i)\.(pyc|pyo|pyd|so|dylib|dll|node|wasm|zip|egg|whl)(\.[0-9]+)*$")


def is_binary(data: bytes) -> bool:
    return b"\0" in data


def compiled_reason(rel: str, data: Optional[bytes], mode: Optional[str] = None) -> Optional[str]:
    """Why a path that the model's changes add or modify cannot be part of the verdict tree, or None. ``data`` is its content at head and
    ``mode`` its git file mode there (a symlink, 120000, holds a path that points outside the tree; a gitlink, 160000, is a nested repo)."""
    if mode == "120000":
        return (f"a symbolic link ({rel}): its target is not in the branch, so a pass could rest on code that appears in no committed file "
                "(QA2-M8)")
    if mode == "160000":
        return f"a gitlink or submodule ({rel}): it names a commit of another repo, which the verdict tree does not contain"
    parts = rel.split("/")
    if "__pycache__" in parts[:-1]:
        return f"compiled Python under __pycache__ ({rel}): a sourceless module the interpreter loads without reading source"
    if COMPILED_SUFFIX.search(parts[-1]):
        return (f"a compiled module, native extension or archive ({rel}): an interpreter or runtime loads it without source, "
                "so a pass could rest on code that appears in no source file")
    if data is not None and is_binary(data):
        return f"a binary file ({rel}): the verdict tree takes text only, and a binary can be a module no source file shows"
    return None


class ShadowProbeError(RuntimeError):
    """The interpreter could not say which of these names it can import. Treated as doubt, never as clear."""


def _roots(acceptance: list[dict], protected: list[str]) -> list[str]:
    """Where Python looks first: each acceptance cwd, each ``PYTHONPATH`` entry (relative to the cwd), and each directory that holds a
    protected test target (pytest inserts it into ``sys.path``)."""
    out: list[str] = []

    def add(p: str) -> None:
        p = posixpath.normpath(p or ".")
        if p not in out:
            out.append(p)
    for a in acceptance:
        cwd = a.get("cwd") or "."
        add(cwd)
        for p in (a.get("env") or {}).get("PYTHONPATH", "").split(":"):
            if p:
                add(posixpath.join(cwd, p))
                add(p)
    for g in protected:
        if g in policy.DEFAULT_PROTECTED:
            continue
        parts = []
        for seg in g.split("/"):
            if any(ch in seg for ch in "*?["):
                break
            parts.append(seg)
        if g.endswith("/**") or (parts and len(parts) < len(g.split("/"))):
            d = "/".join(parts)
        else:
            d = posixpath.dirname("/".join(parts))
        add(d or ".")
    return out


def _module_names(acceptance: list[dict]) -> set[str]:
    """The modules the acceptance commands themselves run (``python -m ruff`` names ``ruff``, installed or not) or load (``-p mod``)."""
    from arail.dev.spec import _python_invocation
    out: set[str] = set()
    for a in acceptance:
        argv = list(a.get("argv") or [])
        if argv and re.fullmatch(r"python[0-9.]*", os.path.basename(argv[0])):
            inv = _python_invocation(argv)
            if inv and inv[0] == "module":
                out.add(inv[1].split(".")[0])
        for i, t in enumerate(argv):
            val = argv[i + 1] if t == "-p" and i + 1 < len(argv) else (t[2:] if t.startswith("-p") and len(t) > 2 else "")
            if val and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_.]*", val):
                out.add(val.split(".")[0])
    return out


class ShadowGuard:
    def __init__(self, acceptance: list[dict], protected: list[str], tools: Optional[dict] = None, base: Optional[str] = None) -> None:
        self.base = base                       # the commit the task starts from: "is a regular package" is judged there (review R5-A4)
        self.roots = _roots(acceptance, protected)
        self.run_names = _module_names(acceptance)
        first = next((a["argv"][0] for a in acceptance if a.get("argv") and re.fullmatch(r"python[0-9.]*", os.path.basename(a["argv"][0]))), "python")
        self.python = sandbox.resolve_argv([first], dict(tools or {}))[0]
        self._known: dict[str, bool] = {}

    # ---- candidates ---------------------------------------------------------
    def candidates(self, rel: str) -> list[tuple[str, str, str]]:
        """``(top-level module name, import root, "file" or "pkg")`` triples a file at ``rel`` could shadow."""
        out = []
        for root in self.roots:
            if root == ".":
                sub = rel
            elif rel.startswith(root + "/"):
                sub = rel[len(root) + 1:]
            else:
                continue
            parts = sub.split("/")
            if len(parts) == 1 and parts[0].endswith(".py"):
                out.append((parts[0][:-3], root, "file"))
            elif len(parts) >= 2:
                out.append((parts[0], root, "pkg"))
        return out

    # ---- the probe ----------------------------------------------------------
    def taken(self, names: Iterable[str]) -> set[str]:
        """Which of ``names`` the acceptance interpreter resolves outside the worktree (standard library or installed), or that a command runs."""
        want = sorted({n for n in names if n and n not in self._known})
        if want:
            with tempfile.TemporaryDirectory(prefix="arail-dev-shadow-") as empty:
                try:
                    r = subprocess.run([self.python, "-E", "-c", _PROBE, *want], cwd=empty, capture_output=True, text=True, timeout=60,
                                       env={"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": os.environ.get("HOME", empty)})
                    found = set(json.loads(r.stdout.strip().splitlines()[-1])) if r.returncode == 0 and r.stdout.strip() else None
                except Exception as exc:  # noqa: BLE001 - any failure is doubt
                    raise ShadowProbeError(f"cannot ask {self.python} which modules it can import: {type(exc).__name__}") from exc
            if found is None:
                raise ShadowProbeError(f"{self.python} -E did not answer the module probe (exit {r.returncode})")
            for n in want:
                self._known[n] = n in found
        return {n for n in names if self._known.get(n) or n in self.run_names}

    # ---- the rule -----------------------------------------------------------
    def _location_free(self, rel: str, has_init: Callable[[str], bool]) -> list[str]:
        """R4-S1: the module name an added ``.py`` file or new package could take on a path Python adds at run time from configuration. A file
        inside a regular package cannot shadow a top-level name; one in a directory that is not a package can."""
        parts = rel.split("/")
        if not parts[-1].endswith(".py") or parts[-1] == "__main__.py":
            return []
        if parts[-1] == "__init__.py":
            if len(parts) < 2:
                return []
            name, holder = parts[-2], "/".join(parts[:-2])
        else:
            name, holder = parts[-1][:-3], "/".join(parts[:-1])
        return [name] if (not holder or not has_init(holder)) else []

    def reason(self, rel: str, *, new_package: Callable[[str, str], bool], exists: Callable[[str], bool] = lambda p: False,
               has_init: Callable[[str], bool] = lambda d: False) -> Optional[str]:
        """Why a path the model adds is refused, or None. ``new_package(root, name)`` says whether ``<root>/<name>`` is a package that
        base does not have and the change brings (a path under an existing package is not a new top-level name). ``exists(path)`` says whether
        a repo path is in the tree the run will see; ``has_init(dir)`` whether ``dir`` is a regular package there."""
        parts = rel.split("/")
        if "node_modules" in parts:
            return f"writes into node_modules ({rel}): it would replace a tool the acceptance command runs"
        if any(c.endswith((".dist-info", ".egg-info")) for c in parts):
            return (f"writes package metadata ({rel}): pytest loads a plugin that any *.dist-info or *.egg-info on an import root "
                    "registers under entry_points, so a new one can run code inside the runner")
        cand = [n for n, r, kind in self.candidates(rel) if kind == "file" or new_package(r, n)]
        hit = sorted(self.taken(cand + self._location_free(rel, has_init)))
        if hit:
            return f"shadows installed module {hit[0]} ({rel})"
        for name in sorted(set(cand)) if not policy.matches_any(policy.TEST_TREE_GLOBS, rel) else []:       # test-tree files never reach the verdict tree
            for r in self.roots:
                for existing in (f"{name}.py", f"{name}/__init__.py"):
                    path = existing if r == "." else f"{r}/{existing}"
                    if path != rel and exists(path):
                        return f"shadows repo module {name} ({path}); edit it instead"
        return None

    def find(self, added: list[str], base_has: Callable[[str], bool], head_has: Callable[[str], bool]) -> list[dict]:
        """The shadowing paths among ``added`` (paths in head and not in base): ``[{"path", "reason"}]``."""
        def new_package(root: str, name: str) -> bool:
            init = f"{name}/__init__.py" if root == "." else f"{root}/{name}/__init__.py"
            return head_has(init) and not base_has(init)
        out = []
        for p in sorted(added):
            why = self.reason(p, new_package=new_package, exists=lambda q: base_has(q) and head_has(q),
                              has_init=lambda d: base_has(f"{d}/__init__.py") and head_has(f"{d}/__init__.py"))
            if why:
                out.append({"path": p, "reason": why})
        return out

    def refuses_new_file(self, rel: str, worktree) -> Optional[str]:
        """The write tool's early refusal: ``rel`` does not exist yet. A new top-level directory, or an ``__init__.py`` made directly in
        one, counts as a new package. A directory is a regular package only if base has its ``__init__.py`` (and it is still there): a package
        the same change makes does not clear a stdlib name (review R5-A4)."""
        def new_package(root: str, name: str) -> bool:
            top = worktree / name if root == "." else worktree / root / name
            return (not top.is_dir()) or rel == (f"{name}/__init__.py" if root == "." else f"{root}/{name}/__init__.py")
        return self.reason(rel, new_package=new_package, exists=lambda q: (worktree / q).is_file(),
                           has_init=lambda d: (worktree / d / "__init__.py").is_file() and self._base_has(worktree, f"{d}/__init__.py"))

    def _base_has(self, worktree, path: str) -> bool:
        if self.base is None:
            return True
        from arail.dev import worktree as wt
        return wt.git(worktree, "cat-file", "-e", f"{self.base}:{path}").returncode == 0
