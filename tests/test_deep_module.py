"""T-LOAD and T-GREP for arail.deep_module (sprints/2026-12-17-queuellm-api-rename).

T-LOAD: the loader's rules, each case in a fresh interpreter so ``sys.modules``
starts clean. The QueueLLM modules are pure-Python stubs on a temp path.

T-GREP: ``arail.deep_module`` is the only file in ``src/``, ``scripts/`` or
``arailctl`` that imports or probes ``queuellm_api`` / ``aerollm_api``.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src"


def _stub(site: Path, name: str, version: str, body: str = "") -> None:
    pkg = site / name
    pkg.mkdir(parents=True, exist_ok=True)
    (pkg / "__init__.py").write_text(
        f"__version__ = {version!r}\n"
        "class Runtime:\n"
        "    pass\n" + body
    )


def _run(site: Path, code: str, **env: str) -> subprocess.CompletedProcess:
    e = {k: v for k, v in os.environ.items() if k not in ("ARAIL_DEEP_MODULE", "PYTHONPATH")}
    e["PYTHONPATH"] = os.pathsep.join([str(site), str(SRC)])
    e.update(env)
    return subprocess.run([sys.executable, "-c", code], env=e, capture_output=True, text=True, timeout=60)


_REPORT = (
    "import json, sys\n"
    "from arail import deep_module as dm\n"
    "{pre}\n"
    "out = {{}}\n"
    "try:\n"
    "    m = dm.load()\n"
    "    out.update(ok=True, name=m.__name__, version=m.__version__)\n"
    "except Exception as e:\n"
    "    out.update(ok=False, type=type(e).__name__, msg=str(e), isimport=isinstance(e, ImportError))\n"
    "out['loaded'] = dm.loaded_name()\n"
    "out['in_sys'] = sorted(n for n in ('queuellm_api', 'aerollm_api') if n in sys.modules)\n"
    "print(json.dumps(out))\n"
)


def _report(site: Path, pre: str = "", **env: str) -> dict:
    r = _run(site, _REPORT.format(pre=pre), **env)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout.strip().splitlines()[-1])


# ── T-LOAD ───────────────────────────────────────────────────────────────────

def test_load_1_only_queuellm(tmp_path):
    _stub(tmp_path, "queuellm_api", "1.2.0")
    out = _report(tmp_path)
    assert out["ok"] and out["name"] == "queuellm_api" and out["version"] == "1.2.0"
    assert out["loaded"] == "queuellm_api"


def test_load_2_only_legacy_falls_back(tmp_path):
    _stub(tmp_path, "aerollm_api", "1.0.0")
    out = _report(tmp_path)
    assert out["ok"] and out["name"] == "aerollm_api" and out["version"] == "1.0.0"
    assert out["loaded"] == "aerollm_api"


def test_load_3_both_prefers_queuellm_and_never_imports_legacy(tmp_path):
    _stub(tmp_path, "queuellm_api", "1.2.0")
    _stub(tmp_path, "aerollm_api", "1.0.0")
    out = _report(tmp_path)
    assert out["name"] == "queuellm_api"
    assert out["in_sys"] == ["queuellm_api"], "two runtimes in one process"


def test_load_4_neither_names_both_and_the_remedies(tmp_path):
    out = _report(tmp_path)
    assert not out["ok"] and out["isimport"] and out["type"] == "DeepModuleError"
    for needle in ("queuellm_api", "aerollm_api", "deep install", "deep update", "deep rebuild"):
        assert needle in out["msg"], needle
    assert out["loaded"] is None


def test_load_5_broken_queuellm_is_not_silently_replaced(tmp_path):
    _stub(tmp_path, "queuellm_api", "1.2.0", body="raise RuntimeError('symbol not found: _mlx_x')\n")
    _stub(tmp_path, "aerollm_api", "1.0.0")
    out = _report(tmp_path)
    assert not out["ok"] and out["isimport"]
    assert "queuellm_api is installed but failed to import" in out["msg"]
    assert "symbol not found" in out["msg"]
    assert "ARAIL_DEEP_MODULE=aerollm_api" in out["msg"]
    assert "aerollm_api" not in out["in_sys"], "fell back silently"


def test_load_6_already_imported_legacy_wins(tmp_path):
    _stub(tmp_path, "queuellm_api", "1.2.0")
    _stub(tmp_path, "aerollm_api", "1.0.0")
    out = _report(tmp_path, pre="import aerollm_api")
    assert out["name"] == "aerollm_api"
    assert out["in_sys"] == ["aerollm_api"], "imported a second runtime"


def test_load_7_override_forces_and_rejects_unknown(tmp_path):
    _stub(tmp_path, "queuellm_api", "1.2.0")
    _stub(tmp_path, "aerollm_api", "1.0.0")
    forced = _report(tmp_path, ARAIL_DEEP_MODULE="aerollm_api")
    assert forced["name"] == "aerollm_api" and forced["in_sys"] == ["aerollm_api"]
    bogus = _report(tmp_path, ARAIL_DEEP_MODULE="nope_api")
    assert not bogus["ok"] and "ARAIL_DEEP_MODULE='nope_api'" in bogus["msg"]
    assert bogus["in_sys"] == []


def test_load_7b_override_to_a_missing_module_does_not_fall_back(tmp_path):
    _stub(tmp_path, "queuellm_api", "1.2.0")
    out = _report(tmp_path, ARAIL_DEEP_MODULE="aerollm_api")
    assert not out["ok"] and "tried aerollm_api)" in out["msg"]
    assert out["in_sys"] == []


def test_load_8_find_imports_nothing(tmp_path):
    _stub(tmp_path, "queuellm_api", "1.2.0", body="raise SystemExit('imported!')\n")
    _stub(tmp_path, "aerollm_api", "1.0.0", body="raise SystemExit('imported!')\n")
    code = (
        "import json, sys\n"
        "from arail import deep_module as dm\n"
        "hit = dm.find()\n"
        "print(json.dumps({'find': hit[0] if hit else None, 'name': dm.module_name(),\n"
        "  'installed': dm.installed(), 'avail': dm.is_available(),\n"
        "  'in_sys': [n for n in ('queuellm_api','aerollm_api') if n in sys.modules]}))\n"
    )
    r = _run(tmp_path, code)
    assert r.returncode == 0, r.stderr
    out = json.loads(r.stdout)
    assert out == {"find": "queuellm_api", "name": "queuellm_api",
                   "installed": ["queuellm_api", "aerollm_api"], "avail": True, "in_sys": []}


def test_find_with_bad_override_is_none_not_a_crash(tmp_path):
    _stub(tmp_path, "queuellm_api", "1.2.0")
    r = _run(tmp_path, "from arail import deep_module as dm; print(dm.find(), dm.is_available())",
             ARAIL_DEEP_MODULE="bogus")
    assert r.returncode == 0, r.stderr
    assert r.stdout.split() == ["None", "False"]


def test_dist_names():
    from arail import deep_module as dm
    assert dm.dist_name("queuellm_api") == "queuellm-api"
    assert dm.dist_name("aerollm_api") == "aerollm-api"
    assert dm.dist_name(None) is None


@pytest.mark.parametrize("op,expect_rc,expect_out", [
    ("find", 0, "queuellm_api"),
    ("import", 0, "queuellm_api"),
    ("version", 0, "1.2.0"),
    ("installed", 0, "queuellm_api\naerollm_api"),
])
def test_cli_with_both(tmp_path, op, expect_rc, expect_out):
    _stub(tmp_path, "queuellm_api", "1.2.0")
    _stub(tmp_path, "aerollm_api", "1.0.0")
    r = _run(tmp_path, f"import sys; from arail.deep_module import main; sys.exit(main([{op!r}]))")
    assert r.returncode == expect_rc, r.stderr
    assert r.stdout.strip() == expect_out


@pytest.mark.parametrize("op", ["find", "import", "version", "installed"])
def test_cli_with_neither_exits_1(tmp_path, op):
    r = _run(tmp_path, f"import sys; from arail.deep_module import main; sys.exit(main([{op!r}]))")
    assert r.returncode == 1
    assert r.stdout.strip() == ""


def test_cli_unknown_op_is_usage():
    from arail.deep_module import main
    assert main(["bogus"]) == 2


def test_module_imports_only_stdlib():
    """`python -m arail.deep_module` must run under any interpreter that can see arail."""
    import ast
    tree = ast.parse((SRC / "arail" / "deep_module.py").read_text())
    roots = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            roots |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            roots.add(node.module.split(".")[0])
    roots -= {"__future__"}
    assert roots <= set(sys.stdlib_module_names), roots - set(sys.stdlib_module_names)


# ── T-GREP ───────────────────────────────────────────────────────────────────

_MOD = r"(?:aerollm|queuellm)_api"
_DIRECT = re.compile(
    rf"^\s*import\s+{_MOD}\b"                                  # import x
    rf"|^\s*from\s+{_MOD}\b"                                   # from x import y
    rf"|find_spec\(\s*[\"']{_MOD}[\"']"                        # find_spec("x")
    rf"|import_module\(\s*[\"']{_MOD}[\"']"                    # import_module("x")
    rf"|__import__\(\s*[\"']{_MOD}[\"']"                       # __import__("x")
    rf"|-c\s+[\"'][^\"']*\bimport\s+{_MOD}\b"                  # python -c "import x"
)
_ALLOWED = {Path("src/arail/deep_module.py")}


def _scanned_files():
    for base in ("src", "scripts"):
        for p in sorted((ROOT / base).rglob("*")):
            if p.is_file() and p.suffix in (".py", ".sh", "") and "__pycache__" not in p.parts:
                yield p
    yield ROOT / "arailctl"


def test_grep_one_import_site():
    offenders = []
    for p in _scanned_files():
        rel = p.relative_to(ROOT)
        if rel in _ALLOWED:
            continue
        try:
            text = p.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        for n, line in enumerate(text.splitlines(), 1):
            if line.lstrip().startswith("#"):
                continue
            if _DIRECT.search(line):
                offenders.append(f"{rel}:{n}: {line.strip()}")
    assert not offenders, (
        "import QueueLLM through arail.deep_module (load/find), not directly:\n" + "\n".join(offenders)
    )


def test_grep_pattern_catches_the_forms_it_bans():
    for bad in ('import aerollm_api', '    from queuellm_api import Runtime',
                'importlib.util.find_spec("aerollm_api")', "importlib.import_module('queuellm_api')",
                "__import__('aerollm_api')", 'python3 -c "import aerollm_api" 2>/dev/null'):
        assert _DIRECT.search(bad), bad
    for ok in ('dm.find()', 'msg = "aerollm_api is not installed"', 'FROZEN = "aerollm_api"'):
        assert not _DIRECT.search(ok), ok


# ── R5-k: the module's own kernels (sprints/2026-12-17-queuellm-api-rename §10) ──

_KERNEL_REPORT = (
    "import json, os\n"
    "from arail import deep_module as dm\n"
    "planned = dm.planned_kernels()\n"
    "before = dm.kernel_pin()\n"
    "m = dm.load()\n"
    "print(json.dumps({'name': m.__name__, 'env': os.environ.get('PMETAL_METALLIB_PATH'),\n"
    "                  'pin': dm.kernel_pin(), 'planned': planned, 'before': before}))\n"
)


def _kernels(site: Path, **env: str) -> dict:
    r = _run(site, _KERNEL_REPORT, **env)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout.strip().splitlines()[-1])


def test_kernels_pinned_to_the_colocated_metallib(tmp_path):
    _stub(tmp_path, "queuellm_api", "1.2.0")
    lib = tmp_path / "queuellm_api" / "mlx.metallib"
    lib.write_bytes(b"kernels")
    out = _kernels(tmp_path)
    assert out["env"] == str(lib)
    assert out["pin"] == {"module": "queuellm_api", "path": str(lib), "source": "colocated"}
    assert out["planned"] == out["pin"], "planned_kernels() predicts load() without importing"
    assert out["before"]["source"] == "not-loaded"


def test_kernels_a_preset_variable_is_left_alone(tmp_path):
    _stub(tmp_path, "queuellm_api", "1.2.0")
    (tmp_path / "queuellm_api" / "mlx.metallib").write_bytes(b"kernels")
    out = _kernels(tmp_path, PMETAL_METALLIB_PATH="/opt/mine/mlx.metallib")
    assert out["env"] == "/opt/mine/mlx.metallib"
    assert out["pin"]["source"] == "env" and out["pin"]["path"] == "/opt/mine/mlx.metallib"


def test_kernels_no_metallib_beside_the_module_sets_nothing(tmp_path):
    _stub(tmp_path, "aerollm_api", "1.0.0")
    out = _kernels(tmp_path)
    assert out["name"] == "aerollm_api" and out["env"] is None
    assert out["pin"] == {"module": "aerollm_api", "path": None, "source": "none"}


def test_kernels_pinned_for_the_module_actually_imported(tmp_path):
    """Both installed, only the legacy one has a metallib: queuellm_api is imported, nothing is pinned."""
    _stub(tmp_path, "queuellm_api", "1.2.0")
    _stub(tmp_path, "aerollm_api", "1.0.0")
    (tmp_path / "aerollm_api" / "mlx.metallib").write_bytes(b"old kernels")
    out = _kernels(tmp_path)
    assert out["name"] == "queuellm_api" and out["env"] is None and out["pin"]["source"] == "none"


def test_kernels_pinned_before_the_import_runs(tmp_path):
    """MLX reads the variable when it first loads its library, so it must be set before import."""
    _stub(tmp_path, "queuellm_api", "1.2.0",
          body="import os\nSEEN = os.environ.get('PMETAL_METALLIB_PATH')\n")
    lib = tmp_path / "queuellm_api" / "mlx.metallib"
    lib.write_bytes(b"kernels")
    r = _run(tmp_path, "from arail import deep_module as dm; print(dm.load().SEEN)")
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip() == str(lib)


def test_colocated_metallib_for_a_bare_extension(tmp_path):
    from importlib.machinery import ModuleSpec
    from arail import deep_module as dm
    so = tmp_path / "queuellm_api.abi3.so"
    so.write_bytes(b"x")
    spec = ModuleSpec("queuellm_api", None, origin=str(so))
    assert dm.colocated_metallib(spec) is None
    (tmp_path / "mlx.metallib").write_bytes(b"k")
    assert dm.colocated_metallib(spec) == str(tmp_path / "mlx.metallib")
    assert dm.colocated_metallib(None) is None
