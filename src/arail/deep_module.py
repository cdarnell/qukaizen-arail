"""The one place ARAIL imports QueueLLM's Python module.

QueueLLM's wheel was renamed. From 1.2.0 it is published only as
``queuellm-api`` (``import queuellm_api``). The pre-rename ``aerollm-api``
(``import aerollm_api``) stays on the index at 1.0.0 and gets no new releases.
A 1.2.0 binary cannot be loaded under the old name: its init symbol is
``PyInit_queuellm_api``. So ARAIL prefers the new module and falls back to the
old one for labs that only have that installed
(sprints/2026-12-17-queuellm-api-rename, ARCHITECTURE.md §4.1).

Rules:

1. Preference: ``queuellm_api``, then ``aerollm_api``. ``ARAIL_DEEP_MODULE``
   names one of them to force it (rollback, A/B). Any other value is an error.
2. One runtime per process: if either module is already in ``sys.modules``,
   that one is the answer and nothing else is imported. Two copies of MLX in
   one process is never what anyone wants.
3. No silent fallback on a broken install: ``aerollm_api`` is used only when
   ``queuellm_api`` is absent. If ``queuellm_api`` is present but fails to
   import, that error is raised, with the way to select the old module.
4. ``find()`` imports nothing. Use it for "is it installed?".
5. Kernels come from the module's own build (ruling R5-k). QueueLLM's MLX
   (``pmetal-mlx-sys``) looks for ``mlx.metallib`` in ``$PMETAL_METALLIB_PATH``,
   then ``~/.cache/pmetal/lib``, which holds whatever pmetal build ran last on
   this machine, and only then next to the binary. So before importing, when
   the variable is unset and an ``mlx.metallib`` sits beside the module,
   ``load()`` points the variable at it. A value already set is left alone.
   (sprints/2026-12-17-queuellm-api-rename, ARCHITECTURE.md §10.)

Every other module in ``src/`` and ``scripts/`` goes through here; a grep test
(tests/test_deep_module.py) enforces it. This module imports only the
standard library, so ``python -m arail.deep_module`` runs under any interpreter
that can see the ``arail`` package.
"""
from __future__ import annotations

import importlib
import importlib.util
import os
import sys
import threading
from types import ModuleType
from typing import Any, Optional

QUEUELLM_MODULE = "queuellm_api"
LEGACY_MODULE = "aerollm_api"
MODULE_NAMES = (QUEUELLM_MODULE, LEGACY_MODULE)          # preference order
DIST_NAMES = {QUEUELLM_MODULE: "queuellm-api", LEGACY_MODULE: "aerollm-api"}
OVERRIDE_ENV = "ARAIL_DEEP_MODULE"
KERNELS_ENV = "PMETAL_METALLIB_PATH"
METALLIB = "mlx.metallib"

REMEDY = (
    "Try, in order: `./arailctl deep install` (fetches a checksummed prebuilt binary "
    "from an ARAIL GitHub Release; no source repo or credentials needed; this is the "
    "route for most people). Maintainer-only alternatives: `./arailctl deep rebuild` "
    "(build crates/queuellm-api from a sibling QueueLLM checkout with its own "
    "scripts/build-wheel.sh; set ARAIL_AEROLLM_REPO if the checkout is not at "
    "~/ProJects/qukaizen-queuellm) or "
    "`./arailctl deep update` (pip install queuellm-api from the private index, "
    "needs credentials). Do NOT use `maturin develop`; see scripts/setup.sh for why."
)

_lock = threading.Lock()
_kernel_pin: dict = {}     # what load() did about the kernels; see kernel_pin()


class DeepModuleError(ImportError):
    """QueueLLM's module could not be loaded. The message says why and what to do."""


def override() -> Optional[str]:
    """The module ``ARAIL_DEEP_MODULE`` forces, or None. Raises on an unknown value."""
    raw = os.environ.get(OVERRIDE_ENV, "").strip()
    if not raw:
        return None
    if raw not in MODULE_NAMES:
        raise DeepModuleError(
            f"{OVERRIDE_ENV}={raw!r} is not a QueueLLM module name; "
            f"use one of: {', '.join(MODULE_NAMES)}, or unset it"
        )
    return raw


def candidates() -> tuple[str, ...]:
    """The names ``load()`` tries, in order. Raises ``DeepModuleError`` on a bad override."""
    forced = override()
    return (forced,) if forced else MODULE_NAMES


_candidates = candidates


def loaded_name() -> Optional[str]:
    """Which QueueLLM module this process has already imported, or None."""
    for name in MODULE_NAMES:
        if sys.modules.get(name) is not None:
            return name
    return None


def _spec(name: str) -> Any:
    try:
        return importlib.util.find_spec(name)
    except Exception:  # noqa: BLE001 - ValueError, ImportError, a broken finder: not findable
        return None


def find() -> Optional[tuple[str, Any]]:
    """``(name, spec)`` of the module ``load()`` would return, or None. Imports nothing.

    An invalid ``ARAIL_DEEP_MODULE`` gives None here (nothing would load);
    ``load()`` raises with the reason.
    """
    name = loaded_name()
    if name is not None:
        return name, getattr(sys.modules[name], "__spec__", None)
    try:
        names = _candidates()
    except DeepModuleError:
        return None
    for name in names:
        spec = _spec(name)
        if spec is not None:
            return name, spec
    return None


def module_name() -> Optional[str]:
    """The name ``load()`` would use (or has used), or None. Imports nothing."""
    hit = find()
    return hit[0] if hit else None


def installed() -> list[str]:
    """Every QueueLLM module name findable on this interpreter's path, in preference order."""
    return [n for n in MODULE_NAMES if sys.modules.get(n) is not None or _spec(n) is not None]


def is_available() -> bool:
    """True when some QueueLLM module is findable. Imports nothing."""
    return find() is not None


def colocated_metallib(spec: Any) -> Optional[str]:
    """The ``mlx.metallib`` beside the module *spec* describes, or None. Imports nothing."""
    if spec is None:
        return None
    locs = list(getattr(spec, "submodule_search_locations", None) or [])
    origin = getattr(spec, "origin", None)
    folder = locs[0] if locs else (os.path.dirname(origin) if isinstance(origin, str) else None)
    if not folder:
        return None
    path = os.path.join(folder, METALLIB)
    return path if os.path.isfile(path) else None


def _pin_kernels(name: str) -> None:
    """Rule 5: before importing *name*, point MLX at the module's own kernels."""
    current = os.environ.get(KERNELS_ENV, "")
    if current:
        _kernel_pin.update(module=name, path=current, source="env")
        return
    path = colocated_metallib(_spec(name))
    if path:
        os.environ[KERNELS_ENV] = path
        _kernel_pin.update(module=name, path=path, source="colocated")
    else:
        _kernel_pin.update(module=name, path=None, source="none")


def kernel_pin() -> dict:
    """How this process's QueueLLM kernels were chosen.

    ``source`` is one of:

    * ``colocated``: ARAIL set ``PMETAL_METALLIB_PATH`` to the ``mlx.metallib``
      beside the module.
    * ``env``: the variable was already set, and ARAIL left it alone.
    * ``none``: there was no ``mlx.metallib`` beside the module, so MLX searches
      ``~/.cache/pmetal/lib`` first.
    * ``not-loaded``: ``load()`` has not run in this process.

    Without loading anything, :func:`planned_kernels` says what ``load()`` would do.
    """
    return dict(_kernel_pin) if _kernel_pin else {"module": None, "path": None, "source": "not-loaded"}


def planned_kernels() -> dict:
    """What ``load()`` would do about the kernels, without importing anything."""
    hit = find()
    if hit is None:
        return {"module": None, "path": None, "source": "none"}
    name, spec = hit
    current = os.environ.get(KERNELS_ENV, "")
    if current:
        return {"module": name, "path": current, "source": "env"}
    path = colocated_metallib(spec)
    return {"module": name, "path": path, "source": "colocated" if path else "none"}


def dist_name(module: Optional[str]) -> Optional[str]:
    """The pip distribution name that ships *module*, or None."""
    return DIST_NAMES.get(module or "")


def load() -> ModuleType:
    """Import and return QueueLLM's module, following the rules in the module docstring."""
    with _lock:
        name = loaded_name()
        if name is not None:
            return sys.modules[name]
        names = _candidates()
        for name in names:
            if _spec(name) is None:
                continue
            _pin_kernels(name)
            try:
                return importlib.import_module(name)
            except Exception as e:  # noqa: BLE001 - surfaced, never swallowed (rule 3)
                others = [n for n in MODULE_NAMES if n != name and _spec(n) is not None]
                hint = (
                    f" {others[0]} is also installed; set {OVERRIDE_ENV}={others[0]} to use it."
                    if others else ""
                )
                raise DeepModuleError(
                    f"{name} is installed but failed to import: {type(e).__name__}: {e}.{hint}"
                ) from e
        tried = ", then ".join(names)
        raise DeepModuleError(f"QueueLLM's Python module is not installed (tried {tried}). {REMEDY}")


# ---------------------------------------------------------------------------
# CLI for shell scripts: python -m arail.deep_module <op>
# ---------------------------------------------------------------------------
_USAGE = """usage: python -m arail.deep_module <op>
find      print the module name `load()` would use; exit 1 if none (imports nothing)
installed print every installed QueueLLM module name, one per line; exit 1 if none
import    import it; print the name; exit 1 with the reason on stderr if that fails
version   import it; print its __version__ (or "unknown"); exit 1 if the import fails
"""


def main(argv: Optional[list[str]] = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    op = args[0] if args else ""
    if op == "find":
        name = module_name()
        if name is None:
            print("no QueueLLM module is importable by this interpreter", file=sys.stderr)
            return 1
        print(name)
        return 0
    if op == "installed":
        names = installed()
        for n in names:
            print(n)
        return 0 if names else 1
    if op in ("import", "version"):
        try:
            mod = load()
        except Exception as e:  # noqa: BLE001
            print(str(e), file=sys.stderr)
            return 1
        print(mod.__name__ if op == "import" else str(getattr(mod, "__version__", None) or "unknown"))
        return 0
    print(_USAGE, file=sys.stderr, end="")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
