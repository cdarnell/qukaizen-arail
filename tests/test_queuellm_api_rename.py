"""sprints/2026-12-17-queuellm-api-rename: T-VERDICT, T-PIN and T-INSTALL.

T-VERDICT: deep_verdict identifies a `queuellm_api` package (the 1.2.0 wheel layout), finds the
`queuellm-api` pip dist, keeps both dists apart when they sit side by side, and refuses an install
target that a preferred module would shadow.
T-PIN: the install pin names queuellm-api, and setup.sh / build-aerollm.sh read it first.
T-INSTALL: `build-aerollm.sh update` installs queuellm-api 1.2.0 from a local index (no network),
next to an existing aerollm-api 1.0.0, and the loader then picks the new module.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import shutil
import subprocess
import sys
import textwrap
import types
import zipfile
from pathlib import Path

import pytest

from arail import deep_module
from arail import deep_verdict as dv

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src"


def _rec_hash(data: bytes) -> str:
    return "sha256=" + base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b"=").decode()


def _pip_package(site: Path, module: str, dist: str, version: str, so_bytes: bytes) -> Path:
    """A pip-installed package dir with a native file and a dist-info whose RECORD lists it."""
    pkg = site / module
    pkg.mkdir(parents=True, exist_ok=True)
    (pkg / "__init__.py").write_text(f"from .{module} import *\n")
    so = pkg / f"{module}.abi3.so"
    so.write_bytes(so_bytes)
    di = site / f"{module}-{version}.dist-info"
    di.mkdir()
    (di / "METADATA").write_text(f"Metadata-Version: 2.1\nName: {dist}\nVersion: {version}\n")
    (di / "RECORD").write_text(
        f"{module}/__init__.py,,\n{module}/{module}.abi3.so,{_rec_hash(so_bytes)},{len(so_bytes)}\n"
        f"{module}-{version}.dist-info/RECORD,,\n")
    return so


# ── T-VERDICT ────────────────────────────────────────────────────────────────

def test_pip_record_finds_the_queuellm_api_dist(tmp_path):
    so = _pip_package(tmp_path, "queuellm_api", "queuellm-api", "1.2.0", b"Q" * 100)
    rec = dv._pip_record(str(so), tmp_path)
    assert rec is not None
    assert rec["name"] == "queuellm-api" and rec["version"] == "1.2.0"
    assert rec["record_sha256"] == hashlib.sha256(b"Q" * 100).hexdigest()


def test_pip_record_with_both_dists_names_the_one_that_owns_the_file(tmp_path):
    q = _pip_package(tmp_path, "queuellm_api", "queuellm-api", "1.2.0", b"Q" * 100)
    a = _pip_package(tmp_path, "aerollm_api", "aerollm-api", "1.0.0", b"A" * 100)
    rq, ra = dv._pip_record(str(q), tmp_path), dv._pip_record(str(a), tmp_path)
    assert (rq["name"], rq["version"]) == ("queuellm-api", "1.2.0")
    assert (ra["name"], ra["version"]) == ("aerollm-api", "1.0.0")
    assert ra["record_sha256"] == hashlib.sha256(b"A" * 100).hexdigest()


def _run_target(site: Path, dest: str, **env: str) -> dict:
    e = {k: v for k, v in os.environ.items() if k not in ("ARAIL_DEEP_MODULE",)}
    e["PYTHONPATH"] = os.pathsep.join([str(site), str(SRC)])
    e.update(env)
    r = subprocess.run([sys.executable, "-m", "arail.deep_verdict", "target", dest], env=e,
                       capture_output=True, text=True, timeout=60)
    assert r.returncode in (0, 1), r.stderr
    return json.loads(r.stdout)


def test_import_target_refuses_a_legacy_copy_that_queuellm_api_would_shadow(tmp_path):
    site = tmp_path / "site"
    _pip_package(site, "queuellm_api", "queuellm-api", "1.2.0", b"Q" * 100)
    out = _run_target(site, str(site / "aerollm_api.abi3.so"))
    assert out["free"] is False
    assert out["winner"].endswith("queuellm_api/__init__.py")
    assert out["owner"] == "pip package queuellm-api 1.2.0"


def test_import_target_allows_a_queuellm_copy_over_a_legacy_install(tmp_path):
    site = tmp_path / "site"
    _pip_package(site, "aerollm_api", "aerollm-api", "1.0.0", b"A" * 100)
    out = _run_target(site, str(site / "queuellm_api.abi3.so"))
    assert out["free"] is True, "the preferred module wins once it is there; the legacy one is the fallback"


def test_import_target_honours_the_override(tmp_path):
    site = tmp_path / "site"
    _pip_package(site, "aerollm_api", "aerollm-api", "1.0.0", b"A" * 100)
    out = _run_target(site, str(site / "queuellm_api.abi3.so"), ARAIL_DEEP_MODULE="aerollm_api")
    assert out["free"] is False, "with ARAIL_DEEP_MODULE=aerollm_api a queuellm_api copy would never load"


def test_import_target_legacy_dest_unchanged_when_only_legacy(tmp_path):
    """Today's bundle/source channels install aerollm_api.abi3.so: unchanged behaviour on a 1.0.0-only lab."""
    site = tmp_path / "site"
    site.mkdir()
    dest = site / "aerollm_api.abi3.so"
    dest.write_bytes(b"A" * 10)
    out = _run_target(site, str(dest))
    assert out["free"] is True


@pytest.fixture
def clean_modules(monkeypatch):
    for name in [n for n in sys.modules if n.split(".")[0] in deep_module.MODULE_NAMES]:
        monkeypatch.delitem(sys.modules, name)
    dv._reset_for_tests()
    yield
    dv._reset_for_tests()


def _register(monkeypatch, name: str, file: Path, version: str | None = None) -> None:
    mod = types.ModuleType(name)
    mod.__file__ = str(file)
    if version is not None:
        mod.__version__ = version
    monkeypatch.setitem(sys.modules, name, mod)


def test_identity_of_the_queuellm_package_layout(tmp_path, monkeypatch, clean_modules):
    init = tmp_path / "queuellm_api" / "__init__.py"
    init.parent.mkdir()
    init.write_text("")
    so = tmp_path / "queuellm_api" / "queuellm_api.abi3.so"
    so.write_bytes(b"Q" * 100)
    _register(monkeypatch, "queuellm_api", init, version="1.2.0")
    _register(monkeypatch, "queuellm_api.queuellm_api", so)
    b = dv.identity()
    assert b is not None
    assert (b.module, b.version) == ("queuellm_api", "1.2.0")
    assert b.resolves_to == str(init) and b.native_path == str(so)
    assert b.sha256 == hashlib.sha256(b"Q" * 100).hexdigest()


def test_status_says_which_module_loaded_and_names_the_other(tmp_path, monkeypatch, clean_modules):
    site = tmp_path / "site"
    q = _pip_package(site, "queuellm_api", "queuellm-api", "1.2.0", b"Q" * 100)
    _pip_package(site, "aerollm_api", "aerollm-api", "1.0.0", b"A" * 100)
    monkeypatch.syspath_prepend(str(site))
    _register(monkeypatch, "queuellm_api", site / "queuellm_api" / "__init__.py", version="1.2.0")
    _register(monkeypatch, "queuellm_api.queuellm_api", q)
    monkeypatch.setenv("ARAIL_DEEP_STATE_DIR", str(tmp_path / "deep"))
    lines = dv.status_lines(site_dir=site, quiet_import=False)
    imp = next(line for line in lines if line.strip().startswith("import:"))
    assert "queuellm_api -> " in imp
    also = next(line for line in lines if line.strip().startswith("also:"))
    assert "aerollm_api is installed and not loaded" in also
    kernels = next(line for line in lines if line.strip().startswith("kernels:"))
    assert "not pinned" in kernels and "~/.cache/pmetal" in kernels
    chan = next(line for line in lines if line.strip().startswith("channel:"))
    assert "queuellm-api 1.2.0" in chan
    assert "aerollm_api" not in sys.modules, "status must not import the second runtime"


def test_status_when_neither_is_installed_names_both(tmp_path):
    e = {"PATH": "/usr/bin:/bin", "PYTHONPATH": str(SRC), "PYTHONDONTWRITEBYTECODE": "1",
         "ARAIL_DEEP_STATE_DIR": str(tmp_path / "deep")}
    r = subprocess.run([sys.executable, "-m", "arail.deep_verdict", "status"], env=e,
                       capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    assert "QueueLLM's module (queuellm_api, else aerollm_api) is not importable by" in r.stdout


def test_old_verdict_records_without_a_module_read_as_the_legacy_name():
    doc = {"binaries": {}}
    e = dv._entry_for(doc, {"sha256": "a" * 64, "native_path": "/x", "bytes": 1})
    assert e["module"] == "aerollm_api"
    e2 = dv._entry_for(doc, {"sha256": "b" * 64, "module": "queuellm_api"})
    assert e2["module"] == "queuellm_api"


# ── T-PIN ────────────────────────────────────────────────────────────────────

def test_pyproject_pins_queuellm_api_and_keeps_the_legacy_key():
    import tomllib
    src = tomllib.loads((ROOT / "pyproject.toml").read_text())["tool"]["arail"]["package-sources"]
    assert src["queuellm"] == "queuellm-api>=1.2,<2.0"
    assert src["aerollm"] == "aerollm-api>=1.0,<2.0", "legacy key kept for older setup.sh readers"
    assert src["aerollm_index"] == "https://pypi.qukaizen.com/simple/"


def _setup_metadata(tmp_path: Path, sources: str) -> dict:
    """Run setup.sh's load_pyproject_metadata against a tmp pyproject; return the shell assignments."""
    text = (ROOT / "scripts" / "setup.sh").read_text()
    start = text.index("load_pyproject_metadata() {")
    end = text.index("\n}\n", text.index('info "Loaded package and model metadata', start)) + 3
    (tmp_path / "pyproject.toml").write_text("[tool.arail.models]\n[tool.arail.package-sources]\n" + sources)
    script = ("info() { :; }\nerror() { echo \"ERR $*\" >&2; exit 1; }\n" + text[start:end] +
              "load_pyproject_metadata\nprintf 'SPEC=%s\\n' \"${AEROLLM_PIP_SPEC:-}\"\n")
    r = subprocess.run(["bash", "-c", script], cwd=tmp_path, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    return dict(line.split("=", 1) for line in r.stdout.splitlines() if "=" in line)


def test_setup_reads_the_queuellm_pin_first(tmp_path):
    out = _setup_metadata(tmp_path, 'queuellm = "queuellm-api>=1.2,<2.0"\naerollm = "aerollm-api>=1.0,<2.0"\n')
    assert out["SPEC"] == "queuellm-api>=1.2,<2.0"


def test_setup_falls_back_to_the_legacy_key(tmp_path):
    out = _setup_metadata(tmp_path, 'aerollm = "aerollm-api>=1.0,<2.0"\n')
    assert out["SPEC"] == "aerollm-api>=1.0,<2.0"


def test_setup_default_spec_is_no_longer_the_stale_0_1_pin():
    text = (ROOT / "scripts" / "setup.sh").read_text()
    assert 'AEROLLM_PIP_SPEC="aerollm-api>=0.1,<0.2"' not in text
    assert 'AEROLLM_PIP_SPEC="queuellm-api>=1.2,<2.0"' in text


_OFFLINE = {  # pip may not reach public PyPI from a test: the extra index fails fast and pip moves on
    "HTTPS_PROXY": "http://127.0.0.1:9", "HTTP_PROXY": "http://127.0.0.1:9",
    "https_proxy": "http://127.0.0.1:9", "http_proxy": "http://127.0.0.1:9", "NO_PROXY": "", "no_proxy": "",
    "PIP_RETRIES": "0", "PIP_TIMEOUT": "2", "PIP_DISABLE_PIP_VERSION_CHECK": "1", "PIP_NO_CACHE_DIR": "1",
    "PIP_CONFIG_FILE": os.devnull,
}


@pytest.mark.parametrize("pyproject,expect", [
    ('queuellm = "queuellm-api>=1.2,<2.0"\naerollm = "aerollm-api>=1.0,<2.0"\n', "queuellm-api>=1.2,<2.0"),
    ('aerollm = "aerollm-api>=1.0,<2.0"\n', "aerollm-api>=1.0,<2.0"),
    ("", "queuellm-api>=1.2,<2.0"),
])
def test_build_script_reads_the_pin_standalone(tmp_path, pyproject, expect):
    pp = tmp_path / "pyproject.toml"
    pp.write_text("[tool.arail.package-sources]\n" + pyproject)
    env = {k: v for k, v in os.environ.items() if k not in ("AEROLLM_PIP_SPEC", "AEROLLM_INDEX_URL")}
    env.update(_OFFLINE, AEROLLM_PYPROJECT=str(pp), ARAIL_AEROLLM_REPO="/nonexistent",
               AEROLLM_INDEX_URL=(tmp_path / "no-index").as_uri() + "/", PYTHON=sys.executable,
               ARAIL_DEEP_STATE_DIR=str(tmp_path / "deep"))
    r = subprocess.run(["bash", str(ROOT / "scripts" / "build-aerollm.sh"), "update"], env=env,
                       capture_output=True, text=True, timeout=120)
    assert f"Installing {expect} from index" in r.stdout + r.stderr


# ── T-INSTALL: `deep update` against a local index ───────────────────────────

_INIT = '''\
import os, sys, types
__version__ = {version!r}
class Runtime:
    pass
_native = types.ModuleType(__name__ + "._native")
_native.__file__ = os.path.join(os.path.dirname(os.path.abspath(__file__)), "_native.abi3.so")
sys.modules[_native.__name__] = _native
'''


def _wheel(out: Path, module: str, dist: str, version: str) -> Path:
    files = {
        f"{module}/__init__.py": _INIT.format(version=version).encode(),
        f"{module}/_native.abi3.so": (module + version).encode() * 40,
        # QueueLLM 1.2.0's wheel ships its kernels beside the .so (ARCHITECTURE.md §10); 1.0.0 did not.
        **({f"{module}/mlx.metallib": b"kernels-" + version.encode()} if module == "queuellm_api" else {}),
        f"{module}-{version}.dist-info/METADATA":
            f"Metadata-Version: 2.1\nName: {dist}\nVersion: {version}\n".encode(),
        f"{module}-{version}.dist-info/WHEEL":
            b"Wheel-Version: 1.0\nGenerator: test\nRoot-Is-Purelib: false\nTag: py3-none-any\n",
    }
    record = "".join(f"{n},{_rec_hash(b)},{len(b)}\n" for n, b in files.items())
    record += f"{module}-{version}.dist-info/RECORD,,\n"
    files[f"{module}-{version}.dist-info/RECORD"] = record.encode()
    whl = out / f"{module}-{version}-py3-none-any.whl"
    with zipfile.ZipFile(whl, "w") as z:
        for n, b in files.items():
            z.writestr(n, b)
    return whl


@pytest.fixture(scope="module")
def local_index(tmp_path_factory):
    """A PEP 503 index on disk: queuellm-api 1.2.0 and aerollm-api 1.0.0 stub wheels."""
    root = tmp_path_factory.mktemp("index")
    files = root / "files"
    files.mkdir()
    for module, dist, version in (("queuellm_api", "queuellm-api", "1.2.0"), ("aerollm_api", "aerollm-api", "1.0.0")):
        whl = _wheel(files, module, dist, version)
        d = root / "simple" / dist
        d.mkdir(parents=True)
        (d / "index.html").write_text(f'<html><body><a href="../../files/{whl.name}">{whl.name}</a></body></html>\n')
    return root / "simple"


@pytest.fixture
def venv(tmp_path):
    v = tmp_path / "venv"
    r = subprocess.run([sys.executable, "-m", "venv", str(v)], capture_output=True, text=True, timeout=300)
    if r.returncode != 0:
        pytest.skip("cannot create a venv with pip here: " + r.stderr[-200:])
    return v


def _update(venv: Path, index: Path, tmp_path: Path) -> subprocess.CompletedProcess:
    env = {k: v for k, v in os.environ.items() if k not in ("AEROLLM_PIP_SPEC", "PYTHONPATH", "ARAIL_DEEP_MODULE")}
    env.update(_OFFLINE, PYTHON=str(venv / "bin" / "python"), AEROLLM_INDEX_URL=index.as_uri() + "/",
               ARAIL_AEROLLM_REPO="/nonexistent", ARAIL_DEEP_STATE_DIR=str(tmp_path / "deep"), NO_COLOR="1")
    return subprocess.run(["bash", str(ROOT / "scripts" / "build-aerollm.sh"), "update"], env=env,
                          capture_output=True, text=True, timeout=600)


def _in_venv(venv: Path, *args: str) -> subprocess.CompletedProcess:
    env = {k: v for k, v in os.environ.items() if k not in ("ARAIL_DEEP_MODULE",)}
    env["PYTHONPATH"] = str(SRC)
    return subprocess.run([str(venv / "bin" / "python"), *args], env=env, capture_output=True, text=True, timeout=120)


def test_install_1_deep_update_picks_up_queuellm_api_1_2_0(local_index, venv, tmp_path):
    r = _update(venv, local_index, tmp_path)
    out = r.stdout + r.stderr
    assert r.returncode == 0, out
    assert "Installing queuellm-api>=1.2,<2.0 from index" in out
    assert "QueueLLM installed (release wheel 1.2.0" in out
    imp = _in_venv(venv, "-m", "arail.deep_module", "version")
    assert imp.stdout.strip() == "1.2.0", imp.stderr
    assert _in_venv(venv, "-m", "arail.deep_module", "find").stdout.strip() == "queuellm_api"
    chan = _in_venv(venv, "-m", "arail.deep_verdict", "channel")
    assert chan.stdout.startswith("pip (") and "queuellm-api 1.2.0" in chan.stdout, chan.stdout + chan.stderr


def test_install_2_update_over_an_aerollm_api_1_0_0_lab(local_index, venv, tmp_path):
    pre = subprocess.run([str(venv / "bin" / "python"), "-m", "pip", "install", "--no-deps",
                          "--index-url", local_index.as_uri() + "/", "aerollm-api==1.0.0"],
                         env={**os.environ, **_OFFLINE}, capture_output=True, text=True, timeout=300)
    assert pre.returncode == 0, pre.stderr
    # Before: the fallback is what loads.
    assert _in_venv(venv, "-m", "arail.deep_module", "import").stdout.strip() == "aerollm_api"
    r = _update(venv, local_index, tmp_path)
    assert r.returncode == 0, r.stdout + r.stderr
    listed = _in_venv(venv, "-m", "pip", "list", "--format=json")
    names = {d["name"].lower(): d["version"] for d in json.loads(listed.stdout)}
    assert names.get("queuellm-api") == "1.2.0" and names.get("aerollm-api") == "1.0.0", "pip removes neither"
    assert _in_venv(venv, "-m", "arail.deep_module", "installed").stdout.split() == ["queuellm_api", "aerollm_api"]
    assert _in_venv(venv, "-m", "arail.deep_module", "import").stdout.strip() == "queuellm_api"
    # Rollback rehearsal: the override loads the old module again.
    env = {**os.environ, "PYTHONPATH": str(SRC), "ARAIL_DEEP_MODULE": "aerollm_api"}
    back = subprocess.run([str(venv / "bin" / "python"), "-m", "arail.deep_module", "version"],
                          env=env, capture_output=True, text=True, timeout=60)
    assert back.stdout.strip() == "1.0.0", back.stderr
    status = subprocess.run([str(venv / "bin" / "python"), "-m", "arail.deep_verdict", "status"],
                            env={**os.environ, "PYTHONPATH": str(SRC), "ARAIL_DEEP_STATE_DIR": str(tmp_path / "deep")},
                            capture_output=True, text=True, timeout=60)
    assert "queuellm_api -> " in status.stdout and "aerollm_api is installed and not loaded" in status.stdout
    kernels = next(ln for ln in status.stdout.splitlines() if ln.strip().startswith("kernels:"))
    assert "queuellm_api/mlx.metallib (beside the module; ARAIL set PMETAL_METALLIB_PATH)" in kernels
    assert "never tested on this binary" in status.stdout, "a new binary starts untested, by design"


# ── T-SEC: `deep update` asks the private index only (no dependency confusion) ──

def test_deep_update_never_adds_public_pypi(tmp_path):
    """queuellm-api is not registered on public PyPI. With an extra index, anyone who registered the
    name could publish a higher 1.x and pip would take it. The pip call names the private index only."""
    log = tmp_path / "pip-argv.txt"
    wrapper = tmp_path / "py"
    wrapper.write_text(textwrap.dedent(f'''\
        #!/usr/bin/env bash
        if [[ "${{1:-}}" == "-m" && "${{2:-}}" == "pip" ]]; then
            printf '%s\\n' "$@" > {str(log)!r}
            exit 1
        fi
        exec {sys.executable!r} "$@"
        '''))
    wrapper.chmod(0o755)
    env = {k: v for k, v in os.environ.items() if k not in ("AEROLLM_PIP_SPEC", "PIP_EXTRA_INDEX_URL")}
    env.update(PYTHON=str(wrapper), ARAIL_AEROLLM_REPO="/nonexistent",
               AEROLLM_INDEX_URL="https://pypi.qukaizen.com/simple/", ARAIL_DEEP_STATE_DIR=str(tmp_path / "d"))
    r = subprocess.run(["bash", str(ROOT / "scripts" / "build-aerollm.sh"), "update"], env=env,
                       capture_output=True, text=True, timeout=120)
    assert r.returncode == 1 and log.is_file(), r.stdout + r.stderr
    argv = log.read_text().split("\n")
    assert "--index-url" in argv and argv[argv.index("--index-url") + 1] == "https://pypi.qukaizen.com/simple/"
    assert "--extra-index-url" not in argv
    assert not any("pypi.org" in a for a in argv), argv
    assert "queuellm-api>=1.2,<2.0" in argv
