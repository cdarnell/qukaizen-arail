"""scripts/build-aerollm.sh tells the truth.

C7 and F5 of sprints/2026-10-29-arail-deep-honest/ARCHITECTURE.md. Tests S1 to S11 are named for the
architecture's list. Each runs the real script against a throwaway venv, a fake ``cargo`` on PATH, and a
tiny import hook that lets a dummy file act as the native module, so identity and the sha256 check work
with no compiled code.

Migrated by sprints/2026-12-17-queuellm-api-rename (rulings R3-a, R5-a; BUILD_LOG.md loop 4): the source
channel now builds a checkout's ``crates/queuellm-api`` with that checkout's own ``scripts/build-wheel.sh``
and pip-installs the wheel, and it refuses the pre-rename crate. The source-build scenarios (S1-S8, N4,
M4) run against tests/fakes/fake_queuellm_checkout.py, in a venv with pip, and assert the same properties
under that contract. The bundle scenarios (S11, W1, F7, QA-8) are for the bare-.so bundle, which is
unchanged.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import tarfile
from pathlib import Path

import pytest

from tests.fakes.fake_queuellm_checkout import make_checkout

REPO = Path(__file__).resolve().parents[1]
BUILD = REPO / "scripts" / "build-aerollm.sh"
darwin_arm64 = pytest.mark.skipif(
    not (sys.platform == "darwin" and os.uname().machine == "arm64"),
    reason="the bundled channel is macOS-arm64-only by design (F4)")

FALSE_STRINGS = ("No QueueLLM sibling repo", "QueueLLM ready", "(missing → release/bundled channel)",
                 "(found → source/dev channel)")
GOOD = b"GOOD-ARTIFACT-BYTES\n" * 200
POISONED = b"GOOD-PREFIX\n" * 50 + b"cannot execute tool metal: downloadComponent\n" + b"X" * 100

FINDER = '''\
import importlib.abc, importlib.machinery, os, sys, types
SITE = os.path.dirname(os.path.abspath(__file__))
SO = os.path.join(SITE, "aerollm_api.abi3.so")
DECOY = os.path.join(SITE, "decoy", "aerollm_api.abi3.so")


class _Loader(importlib.abc.Loader):
    def __init__(self, path):
        self.path = path

    def create_module(self, spec):
        m = types.ModuleType(spec.name)
        m.__file__ = self.path
        m.__version__ = "9.9.9-fake"
        return m

    def exec_module(self, module):
        with open(self.path, "rb") as fh:
            if b"FAILS-TO-IMPORT" in fh.read():       # a native module the loader rejects
                raise ImportError("fake native module refused to load: " + self.path)


class Finder(importlib.abc.MetaPathFinder):
    def find_spec(self, name, path=None, target=None):
        if name != "aerollm_api" or not os.path.exists(SO):
            return None
        # the flag appears only once the (fake) build has run, so the pre-copy check sees a free target
        use = DECOY if os.path.exists(os.path.join(SITE, "mismatch.flag")) and os.path.exists(DECOY) else SO
        return importlib.machinery.ModuleSpec(name, _Loader(use), origin=use)


sys.meta_path.insert(0, Finder())
'''

FAKE_CARGO = """#!/usr/bin/env bash
set -euo pipefail
echo "$PWD :: $*" >> "${FAKE_CARGO_LOG:?}"
mkdir -p "$PWD/target/release"
cp "${FAKE_CARGO_ARTIFACT:?}" "$PWD/target/release/libaerollm_api.dylib"
if [[ -n "${FAKE_CARGO_TOUCH:-}" ]]; then touch "$FAKE_CARGO_TOUCH"; fi
if [[ -n "${FAKE_CARGO_UNREADABLE:-}" ]]; then chmod 000 "$PWD/target/release/libaerollm_api.dylib"; fi
"""


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


class Env:
    """One scenario: a venv, its site dir, an optional checkout and a fake cargo."""

    def __init__(self, tmp: Path, *, pip: bool = False) -> None:
        self.tmp = tmp
        venv = tmp / "venv"
        subprocess.run([sys.executable, "-m", "venv", *(() if pip else ("--without-pip",)), str(venv)], check=True)
        self.py = venv / "bin" / "python"
        self.site = Path(subprocess.check_output(
            [str(self.py), "-c", "import sysconfig; print(sysconfig.get_path('platlib'))"], text=True).strip())
        self.bin = tmp / "fake-bin"
        self.bin.mkdir()
        cargo = self.bin / "cargo"
        cargo.write_text(FAKE_CARGO)
        cargo.chmod(0o755)
        self.cargo_log = tmp / "cargo.log"
        self.artifact = tmp / "artifact.bin"
        self.artifact.write_bytes(GOOD)
        self.repo = tmp / "queuellm"
        self.tmpdir = tmp / "tmpdir"
        self.tmpdir.mkdir()

    # -- fixtures ---------------------------------------------------------
    def checkout(self, crate: "str | None", *, git: bool = True, dirty: bool = False,
                 build_script: bool = True) -> Path:
        """A QueueLLM checkout: crates/queuellm-api (with a stub scripts/build-wheel.sh), aerollm-api, or neither."""
        return make_checkout(self.repo, crate, git=git, dirty=dirty, build_script=build_script)

    def head(self) -> str:
        return subprocess.check_output(["git", "-C", str(self.repo), "rev-parse", "HEAD"], text=True).strip()

    def fake_importer(self, *, decoy: bytes = b"") -> None:
        (self.site / "zz_fake_aerollm_finder.py").write_text(FINDER)
        (self.site / "zz_fake_aerollm.pth").write_text("import zz_fake_aerollm_finder\n")
        if decoy:
            (self.site / "decoy").mkdir(exist_ok=True)
            (self.site / "decoy" / "aerollm_api.abi3.so").write_bytes(decoy)

    def pip_owned_package(self, *, record: bool = True) -> Path:
        """A pip install of aerollm-api: a package dir that wins the import over any top-level copy."""
        pkg = self.site / "aerollm_api"
        pkg.mkdir()
        (pkg / "__init__.py").write_text("")
        if record:
            di = self.site / "aerollm_api-0.1.0.dist-info"
            di.mkdir()
            (di / "METADATA").write_text("Metadata-Version: 2.1\nName: aerollm-api\nVersion: 0.1.0\n")
            (di / "RECORD").write_text("aerollm_api/__init__.py,,\naerollm_api-0.1.0.dist-info/RECORD,,\n")
            (di / "direct_url.json").write_text(json.dumps(
                {"dir_info": {"editable": True}, "url": "file:///Users/someone/src/aerollm/crates/aerollm-api"}))
        return pkg / "__init__.py"

    # -- running ----------------------------------------------------------
    def run(self, mode: str, *args: str, **extra) -> subprocess.CompletedProcess:
        env = {**os.environ, "NO_COLOR": "1", "PYTHON": str(self.py), "HOME": str(self.tmp),
               "ARAIL_AEROLLM_REPO": str(self.repo), "ARAIL_DEEP_STATE_DIR": str(self.tmp / "state"),
               "TMPDIR": str(self.tmpdir), "GIT_CEILING_DIRECTORIES": str(self.tmp),    # a folder is not a repo
               "PATH": f"{self.bin}{os.pathsep}{os.environ['PATH']}", "FAKE_CARGO_LOG": str(self.cargo_log),
               "FAKE_CARGO_ARTIFACT": str(self.artifact)}
        for k in ("AEROLLM_CHANNEL", "PIP_INDEX_URL", "PIP_EXTRA_INDEX_URL", "AEROLLM_BUNDLE_FILE",
                  "AEROLLM_BUNDLE_SHA256", "PYTHONPATH"):
            env.pop(k, None)
        for k, v in extra.items():
            if v is None:
                env.pop(k, None)        # None removes a variable (the default environment sets GIT_CEILING_DIRECTORIES)
            else:
                env[k] = str(v)
        return subprocess.run(["bash", str(BUILD), mode, *args], env=env, capture_output=True, text=True,
                              timeout=180)

    def listing(self) -> list[str]:
        return sorted(str(p.relative_to(self.site)) for p in self.site.rglob("*") if "__pycache__" not in p.parts)

    def cargo_ran(self) -> bool:
        return self.cargo_log.exists() and bool(self.cargo_log.read_text().strip())


@pytest.fixture
def env(tmp_path):
    return Env(tmp_path)


@pytest.fixture
def penv(tmp_path):
    """A scenario whose venv has pip: the source channel pip-installs the wheel it builds."""
    return Env(tmp_path, pip=True)


def pkg_so(env: Env) -> Path:
    return env.site / "queuellm_api" / "queuellm_api.abi3.so"


def out(r: subprocess.CompletedProcess) -> str:
    return r.stdout + r.stderr


# ── S1: no checkout ────────────────────────────────────────────────────────

def test_s1_no_checkout_gets_the_true_message(env):
    r = env.run("build")
    assert r.returncode == 1
    text = out(r)
    assert f"No QueueLLM checkout at {env.repo}." in text
    # Review M5: a checkout that is somewhere else is still a route, and ARAIL_AEROLLM_REPO is how it is named.
    assert "A checkout elsewhere: set ARAIL_AEROLLM_REPO." in text
    # queuellm-api-rename (R3-a): a source build needs crates/queuellm-api, QueueLLM 1.2.0 or later.
    assert ("A source build here needs a QueueLLM checkout with crates/queuellm-api (QueueLLM 1.2.0 or later). "
            "Nothing was built or installed.") in text
    assert "For the prebuilt QueueLLM: ./arailctl deep install." in text
    assert "git clone" not in text and "deep update" not in text
    assert "No QueueLLM sibling repo" not in text
    assert not env.cargo_ran()


# ── S2, S3: a checkout this ARAIL cannot build ─────────────────────────────

def test_s2_the_pre_rename_crate_is_refused_with_the_true_reason(env):
    env.checkout("aerollm-api")
    before = env.listing()
    r = env.run("build")
    assert r.returncode == 1
    text = out(r)
    assert (f"{env.repo} has only the pre-rename crate crates/aerollm-api (QueueLLM 1.0.x). This ARAIL builds "
            "crates/queuellm-api (QueueLLM 1.2.0 or later), so deep rebuild stops here. Nothing was built or "
            "installed.") in text
    assert f"Update that checkout (git -C {env.repo} pull), or for the prebuilt QueueLLM: ./arailctl deep install." in text
    assert not env.cargo_ran(), "nothing is built for the pre-rename crate"
    assert env.listing() == before, "SEC5: a refused install leaves the site dir identical"
    assert "No QueueLLM sibling repo" not in text


def test_s3_a_checkout_with_neither_crate_is_refused(env):
    env.checkout(None)
    before = env.listing()
    r = env.run("build")
    assert r.returncode == 1
    assert (f"{env.repo} has neither crates/queuellm-api nor crates/aerollm-api, so it is not a QueueLLM checkout "
            "this ARAIL can build. Nothing was built or installed.") in out(r)
    assert not env.cargo_ran() and env.listing() == before


def test_s3b_a_checkout_without_the_wheel_script_is_refused(env):
    env.checkout("queuellm-api", build_script=False)
    before = env.listing()
    r = env.run("build")
    assert r.returncode == 1
    assert (f"{env.repo} has crates/queuellm-api but no scripts/build-wheel.sh, which builds the wheel this ARAIL "
            "installs. Nothing was built or installed.") in out(r)
    assert not env.cargo_ran() and env.listing() == before


# ── S4: a package the import would never load ──────────────────────────────

def test_s4_a_package_on_pythonpath_shadows_the_install_so_nothing_is_built(penv, tmp_path):
    penv.checkout("queuellm-api")
    other = tmp_path / "elsewhere"
    (other / "queuellm_api").mkdir(parents=True)
    (other / "queuellm_api" / "__init__.py").write_text("")
    before = penv.listing()
    r = penv.run("build", PYTHONPATH=other)
    assert r.returncode == 1
    text = out(r)
    assert (f"import queuellm_api in {penv.py} loads {other}/queuellm_api/__init__.py (a PYTHONPATH entry). "
            f"A copy at {penv.site}/queuellm_api would never load. Nothing was installed.") in text
    assert penv.listing() == before, "SEC5: nothing installed"
    assert not penv.cargo_ran(), "the check runs before the minutes-long build, not after"


def test_s4_a_pip_install_in_the_same_site_is_replaced_not_refused(penv):
    """deep update's queuellm-api in this venv is where the new wheel goes: pip replaces it."""
    penv.checkout("queuellm-api")
    assert penv.run("build").returncode == 0                        # a first install, by pip
    penv.artifact.write_bytes(b"A-NEWER-BUILD\n" * 150)
    r = penv.run("build")
    assert r.returncode == 0, out(r)
    assert pkg_so(penv).read_bytes() == b"A-NEWER-BUILD\n" * 150


# ── S5: a poisoned build ───────────────────────────────────────────────────

def test_s5_an_artifact_with_the_metal_error_marker_is_refused(penv):
    penv.checkout("queuellm-api")
    penv.artifact.write_bytes(POISONED)
    before = penv.listing()
    r = penv.run("build")
    assert r.returncode == 1
    assert ("The build carries the Metal toolchain error marker (downloadComponent). It would fail at runtime. "
            "Not installed. See QueueLLM docs/self-hosted-runner-setup.md.") in out(r)
    assert penv.cargo_ran()
    assert penv.listing() == before and not pkg_so(penv).exists()


def test_s5b_a_wheel_without_its_kernels_is_refused(penv):
    """A bare .so is not enough: MLX finds mlx.metallib beside the binary only (ARCHITECTURE.md §10)."""
    penv.checkout("queuellm-api")
    before = penv.listing()
    r = penv.run("build", FAKE_WHEEL_NO_METALLIB="1")
    assert r.returncode == 1
    assert "queuellm_api-1.2.0-py3-none-any.whl: the wheel lacks queuellm_api/mlx.metallib. Nothing was installed." in out(r)
    assert penv.listing() == before


def test_s5c_a_failed_build_or_a_build_that_names_no_wheel_installs_nothing(penv):
    penv.checkout("queuellm-api")
    before = penv.listing()
    r = penv.run("build", FAKE_WHEEL_FAIL="1")
    assert r.returncode == 1 and "QueueLLM's scripts/build-wheel.sh failed (output above). Nothing was installed." in out(r)
    r = penv.run("build", FAKE_WHEEL_SILENT="1")
    assert r.returncode == 1 and "named no wheel file (expected a 'Packaged: <path>' line)" in out(r)
    assert penv.listing() == before


def test_n4_a_checkout_git_cannot_read_is_not_written_as_clean(penv):
    """Review N4. queuellm_dirty was false when git status failed, which claims a clean tree on no evidence."""
    penv.checkout("queuellm-api", git=False)            # a folder, not a repository
    r = penv.run("build")
    assert r.returncode == 0, out(r)
    marker = json.loads((penv.site / "aerollm_api.build.json").read_text())
    assert marker["queuellm_commit"] == "unknown" and marker["queuellm_dirty"] is None


def test_m4_a_plain_folder_inside_another_repository_does_not_get_that_repositorys_commit(penv):
    """Review M4. git answers for the repository that contains the folder it is asked about. The default
    checkout path sits under ~/ProJects, which is a repository, so a checkout that is only a folder was
    recorded with the PARENT's commit and tree state. This runs with git able to find the parent (the
    default environment of these tests sets GIT_CEILING_DIRECTORIES, which hides the case)."""
    outer = penv.tmp / "outer"
    outer.mkdir()
    for cmd in (["init", "-q"], ["-c", "user.email=t@t.test", "-c", "user.name=t", "commit", "-q", "--allow-empty",
                                 "-m", "the outer repository"]):
        subprocess.run(["git", *cmd], cwd=outer, check=True, capture_output=True)
    outer_head = subprocess.check_output(["git", "-C", str(outer), "rev-parse", "HEAD"], text=True).strip()
    penv.repo = outer / "queuellm"
    penv.checkout("queuellm-api", git=False)            # a plain folder, inside a repository
    r = penv.run("build", GIT_CEILING_DIRECTORIES=None)
    assert r.returncode == 0, out(r)
    marker = json.loads((penv.site / "aerollm_api.build.json").read_text())
    assert marker["queuellm_commit"] == "unknown" and marker["queuellm_dirty"] is None
    assert outer_head not in json.dumps(marker)
    st = penv.run("status", GIT_CEILING_DIRECTORIES=None)
    assert re.search(r"channel:\s+source build — QueueLLM commit unknown, tree state unknown", st.stdout), st.stdout


def test_m4_a_symlink_to_a_checkout_still_records_the_real_repositorys_commit(penv):
    """The compat symlink qukaizen-aerollm points at qukaizen-queuellm. git reports the real path of the
    repository, so the folder it is compared with must be the real path too."""
    penv.checkout("queuellm-api")
    link = penv.tmp / "qukaizen-aerollm"
    link.symlink_to(penv.repo, target_is_directory=True)
    r = penv.run("build", ARAIL_AEROLLM_REPO=link, GIT_CEILING_DIRECTORIES=None)
    assert r.returncode == 0, out(r)
    marker = json.loads((penv.site / "aerollm_api.build.json").read_text())
    assert marker["queuellm_commit"] == penv.head() and marker["queuellm_dirty"] is False
    (penv.repo / "uncommitted.txt").write_text("x\n")
    assert penv.run("build", ARAIL_AEROLLM_REPO=link, GIT_CEILING_DIRECTORIES=None).returncode == 0
    assert json.loads((penv.site / "aerollm_api.build.json").read_text())["queuellm_dirty"] is True


# Review N3 (an artifact grep cannot read) no longer has a path: the .so that is checked is the one inside
# the wheel, which this script itself writes to a temp file it can read. refuse_poisoned() keeps the
# fail-closed branch for an unreadable file.


# ── S6: a good build is installed, verified and recorded ───────────────────

def test_s6_a_good_build_is_installed_by_sha256_and_leaves_a_build_marker(penv):
    penv.checkout("queuellm-api")
    r = penv.run("build")
    assert r.returncode == 0, out(r)
    digest = sha(GOOD)
    assert (f"QueueLLM installed (source build 1.2.0, sha256 {digest[:12]}…). "
            "Generation is not tested yet: run ./arailctl deep probe.") in out(r)
    assert "ready" not in out(r).lower().replace("already", "")
    assert pkg_so(penv).read_bytes() == GOOD
    assert (penv.site / "queuellm_api" / "mlx.metallib").is_file(), "the kernels ride along (R5-a)"
    assert not (penv.site / "aerollm_api.abi3.so").exists(), "no bare .so any more"
    marker = json.loads((penv.site / "aerollm_api.build.json").read_text())
    assert marker["schema"] == "arail.aerollm-build/v1" and marker["built_by"] == "scripts/build-aerollm.sh"
    assert marker["queuellm_commit"] == penv.head() and re.fullmatch(r"[0-9a-f]{40}", marker["queuellm_commit"])
    assert marker["queuellm_dirty"] is False and marker["crate"] == "crates/queuellm-api"
    assert marker["wheel"] == "queuellm_api-1.2.0-py3-none-any.whl"
    assert marker["artifact_sha256"] == digest and marker["artifact_bytes"] == len(GOOD)
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", marker["built_at"])
    assert penv.cargo_ran() and "build-wheel.sh" in penv.cargo_log.read_text()
    # status now proves the channel from the marker, and the kernels are the module's own (R5-k)
    st = penv.run("status")
    assert re.search(r"channel:\s+source build — QueueLLM commit " + penv.head()[:7], st.stdout), st.stdout
    assert re.search(r"kernels:\s+\S+/queuellm_api/mlx\.metallib \(beside the module; ARAIL set PMETAL_METALLIB_PATH\)",
                     st.stdout), st.stdout


def test_s6_the_marker_records_a_dirty_checkout(penv):
    penv.checkout("queuellm-api", dirty=True)
    assert penv.run("build").returncode == 0
    assert json.loads((penv.site / "aerollm_api.build.json").read_text())["queuellm_dirty"] is True


def test_s6_auto_builds_when_the_checkout_has_the_renamed_crate(penv):
    penv.checkout("queuellm-api")
    r = penv.run("auto")
    assert r.returncode == 0, out(r)
    assert "Local sibling repo found → building from source (dev channel)." in out(r)
    assert pkg_so(penv).read_bytes() == GOOD


def test_s6_a_checkout_with_both_crates_builds_the_renamed_one(penv):
    penv.checkout("both")
    r = penv.run("build")
    assert r.returncode == 0, out(r)
    assert json.loads((penv.site / "aerollm_api.build.json").read_text())["crate"] == "crates/queuellm-api"


# ── S7: the loaded file is not the one we installed ────────────────────────

def test_s7_a_sha256_mismatch_removes_the_install_and_exits_1(penv):
    penv.checkout("queuellm-api")
    decoy = penv.tmp / "decoy.abi3.so"
    decoy.write_bytes(b"SOME-OTHER-BINARY\n" * 90)
    r = penv.run("build", FAKE_NATIVE_FILE=decoy)
    assert r.returncode == 1
    assert (f"Installed queuellm_api-1.2.0-py3-none-any.whl, but the QueueLLM import loads {decoy} "
            f"(sha256 {sha(decoy.read_bytes())[:12]}…). Removed it.") in out(r)
    assert not (penv.site / "queuellm_api").exists()
    assert not (penv.site / "aerollm_api.build.json").exists(), "no marker for a build that did not load"


def test_s7_an_import_failure_removes_the_install_and_says_what_else_went(penv):
    """pip replaced any earlier queuellm-api in place; a failed install cannot put it back, so it says so."""
    penv.checkout("queuellm-api")
    r = penv.run("build", FAKE_IMPORT_FAILS="1")
    assert r.returncode == 1
    text = out(r)
    assert f"Installed queuellm_api-1.2.0-py3-none-any.whl, but `import queuellm_api` fails in {penv.py}. Removed it." in text
    assert "./arailctl deep update reinstalls the published one." in text
    assert not (penv.site / "queuellm_api").exists() and not (penv.site / "aerollm_api.build.json").exists()


# ── S8: auto never switches channel on its own ─────────────────────────────

def test_s8_auto_with_the_pre_rename_crate_refuses_and_never_reads_the_bundle(env):
    env.checkout("aerollm-api")
    before = env.listing()
    nowhere = env.tmp / "must-not-be-read.tar.gz"
    r = env.run("auto", AEROLLM_BUNDLE_FILE=nowhere, AEROLLM_BUNDLE_SHA256="0" * 64)
    assert r.returncode == 1
    text = out(r)
    assert "has only the pre-rename crate crates/aerollm-api" in text
    assert ("Not switching to another channel on my own. Prebuilt instead: ./arailctl deep install "
            "(or AEROLLM_CHANNEL=bundle).") in text
    for forbidden in ("Using local bundle tarball", "AEROLLM_BUNDLE_FILE", "Downloading", "bundled binary",
                      "Checksum", str(nowhere)):
        assert forbidden not in text, forbidden
    assert not env.cargo_ran() and env.listing() == before


def test_s8_auto_with_neither_crate_refuses_the_same_way(env):
    env.checkout(None)
    r = env.run("auto")
    assert r.returncode == 1 and "has neither crates/queuellm-api nor crates/aerollm-api" in out(r)
    assert "Not switching to another channel on my own." in out(r)


def test_s8_auto_with_no_checkout_still_goes_to_the_bundle_as_before(env):
    r = env.run("auto")                     # no checkout, no credentials: the outside user's route
    assert "No QueueLLM checkout, no release credentials → installing the bundled binary (bundled channel)." in out(r)
    assert "Not switching to another channel" not in out(r)


def test_s8_a_forced_channel_still_wins(env):
    env.checkout("aerollm-api")
    r = env.run("auto", AEROLLM_CHANNEL="dev")
    assert r.returncode == 1 and "has only the pre-rename crate" in out(r), "dev means build, and build refuses"
    r = env.run("auto", AEROLLM_CHANNEL="nonsense")
    assert r.returncode == 2 and "AEROLLM_CHANNEL must be one of" in out(r)


# ── S9: status against a fixture that mimics the live layout ───────────────

LIVE_INIT = '''\
import os, sys, types
_n = types.ModuleType(__name__ + ".aerollm_api")
_n.__file__ = os.path.join(os.path.dirname(os.path.abspath(__file__)), "aerollm_api.abi3.so")
sys.modules[_n.__name__] = _n
__version__ = "0.1.0-rc.2"
'''


def _live_layout(env: Env) -> bytes:
    native = b"NATIVE-LIVE-2026-06-28\n" * 300
    pkg = env.site / "aerollm_api"
    pkg.mkdir()
    (pkg / "__init__.py").write_text(LIVE_INIT)
    (pkg / "aerollm_api.abi3.so").write_bytes(native)
    (env.site / "aerollm_api.abi3.so").write_bytes(b"NATIVE-OLD-2026-05-02\n" * 200)    # shadowed
    di = env.site / "aerollm_api-0.1.0.dist-info"
    di.mkdir()
    (di / "METADATA").write_text("Metadata-Version: 2.1\nName: aerollm-api\nVersion: 0.1.0\n")
    (di / "direct_url.json").write_text(json.dumps(
        {"dir_info": {"editable": True}, "url": "file:///Users/someone/src/aerollm/crates/aerollm-api"}))
    import base64
    recorded = hashlib.sha256(b"WHAT-PIP-ACTUALLY-INSTALLED").digest()
    (di / "RECORD").write_text(
        f"aerollm_api/aerollm_api.abi3.so,sha256={base64.urlsafe_b64encode(recorded).decode().rstrip('=')},20260240\n"
        "aerollm_api-0.1.0.dist-info/RECORD,,\n")
    return native


def test_s9_status_names_what_it_finds_and_proves_only_what_it_can(env):
    env.checkout("queuellm-api")
    native = _live_layout(env)
    r = env.run("status")
    assert r.returncode == 0, out(r)
    text = r.stdout
    assert "• QueueLLM (2nd inference) status" in text
    assert f"repo:         {env.repo}" in text
    assert "crate:        crates/queuellm-api; deep rebuild builds its wheel (scripts/build-wheel.sh)" in text
    assert f"python:       {env.py}" in text
    assert f"import:       aerollm_api -> {env.site}/aerollm_api/__init__.py (package)" in text
    assert f"binary:       {env.site}/aerollm_api/aerollm_api.abi3.so" in text
    assert sha(native)[:12] + "…" in text and f"{len(native)} bytes" in text and "version 0.1.0-rc.2" in text
    assert re.search(rf"shadowed:\s+{re.escape(str(env.site))}/aerollm_api\.abi3\.so · sha256 [0-9a-f]{{12}}… · "
                     r"modified \d{4}-\d\d-\d\d · on the path, never loaded", text)
    ch = next(ln for ln in text.splitlines() if ln.lstrip().startswith("channel:"))
    assert "unknown — pip package aerollm-api 0.1.0 (editable, file:///Users/someone/src/aerollm/crates/aerollm-api)" in ch
    assert "but its binary was replaced outside pip" in ch and sha(native)[:12] in ch
    assert re.search(r"generation:\s+never tested on this binary — run ./arailctl deep probe "
                     r"\(an import is not a generation test\)", text)
    for forbidden in FALSE_STRINGS:
        assert forbidden not in out(r)


def test_s9_status_shows_a_recorded_failure_and_teaches_it(env):
    env.checkout("queuellm-api")
    native = _live_layout(env)
    state = env.tmp / "state"
    state.mkdir()
    (state / "verdict.json").write_text(json.dumps({
        "schema": "arail.deep-verdict/v1", "updated_at": "2026-10-29T13:36:02Z",
        "binaries": {sha(native): {
            "module": "aerollm_api", "native_path": "x", "bytes": len(native), "version": "0.1.0-rc.2",
            "last_pass_at": None,
            "last_probe": {"started_at": "2026-10-29T13:35:50Z", "started_ts": 1.0, "at": "2026-10-29T13:36:02Z",
                           "outcome": "fail", "passed": 1, "total": 5, "median_ok_s": 9.65,
                           "first_error": {"call": 2, "kind": "long", "error": "RuntimeError: [rms_norm] has 1 elements"}},
            "failure": {"since": "2026-10-29T13:36:02Z", "since_ts": 2.0, "last_at": "2026-10-29T13:36:02Z",
                        "last_ts": 2.0, "source": "probe", "consumer": "deep-probe", "lab": "root",
                        "error": "RuntimeError: [rms_norm] has 1 elements", "last_error": "x", "count": 1}}}}))
    text = env.run("status").stdout
    assert "generation:   FAILING — 1/5 at the last probe (2026-10-29 13:36 UTC); first error at call 2:" in text
    block = text.split("generation:", 1)[1].split("bg pressure:", 1)[0]
    assert all(lbl in block for lbl in ("Bar:", "Out of range:", "Fault lives in:")), block


def test_s9_the_bg_pressure_number_is_taught(env):
    text = env.run("status").stdout
    line = next(ln for ln in text.splitlines() if "bg pressure:" in ln)
    assert "0.60 (default)" in line
    teach = text.split("bg pressure:", 1)[1]
    for part in ("the Metal memory-pressure ceiling", "Bar:", "Out of range:", "Fault lives in:",
                 "clamped 0.30 to 0.75"):
        assert part in teach, part
    custom = env.run("status", ARAIL_AEROLLM_BG_PRESSURE_PCT="0.45").stdout
    assert "bg pressure:  0.45" in custom and "0.45: the Metal memory-pressure ceiling" in custom


def test_s9_status_with_nothing_installed(env):
    env.checkout("aerollm-api")
    text = env.run("status").stdout
    assert "crate:        crates/aerollm-api, the pre-rename crate (QueueLLM 1.0.x); deep rebuild refuses it" in text
    # queuellm-api-rename: the line names both module names the loader tries.
    assert re.search(r"import:\s+QueueLLM's module \(queuellm_api, else aerollm_api\) is not importable by .* "
                     r"— run: ./arailctl deep install", text)
    assert ("(maintainers: deep rebuild needs a QueueLLM checkout; deep update needs the private index)") in text
    assert "(or: deep rebuild" not in text
    assert re.search(r"channel:\s+none", text) and "not applicable — nothing is installed" in text


def test_the_cli_docs_describe_auto_as_the_script_does():
    """Review V4. docs/cli.md said `auto` picks DEV if the sibling repo is present and that a bare `deep install`
    runs `auto`. Neither is true: S6 and S8 pin what `auto` does, and arailctl runs `bundle` for `deep install`."""
    doc = " ".join((REPO / "docs" / "cli.md").read_text(encoding="utf-8").split())
    assert "`auto` picks DEV if the sibling repo is present" not in doc
    assert "a bare `./arailctl deep install` with no forced" not in doc
    # queuellm-api-rename (R3-a, R5-a): the source channel builds crates/queuellm-api's own wheel.
    for said in ("`deep install` runs `scripts/build-aerollm.sh bundle`",
                 "a QueueLLM checkout with `crates/queuellm-api` (QueueLLM 1.2.0 or later)",
                 "**never switches channel on its own**", "builds and installs nothing, and exits `1`",
                 "`dev` still refuses a checkout that has no `crates/queuellm-api`", "Any other value exits `2`"):
        assert said in doc, said
    assert "pre-rename QueueLLM checkout (it has" not in doc
    assert 'install) exec bash "$REPO_ROOT/scripts/build-aerollm.sh" bundle' in (REPO / "arailctl").read_text()
    readme = " ".join(ln.lstrip("> ") for ln in (REPO / "README.md").read_text(encoding="utf-8").splitlines())
    assert "(source build of a local QueueLLM checkout's own wheel)" in readme


# ── S10: the false lines never come back, in any mode ──────────────────────

@pytest.mark.parametrize("state", ["no-repo", "old", "new", "none"])
def test_s10_no_mode_prints_a_false_line(env, state):
    if state != "no-repo":
        env.checkout({"old": "aerollm-api", "new": "queuellm-api", "none": None}[state])
        env.fake_importer()
    for mode in ("status", "build", "auto", "bundle", "update"):
        r = env.run(mode, AEROLLM_BUNDLE_FILE=env.tmp / "absent.tar.gz")
        text = out(r)
        for forbidden in FALSE_STRINGS:
            assert forbidden not in text, (mode, state, forbidden)
        assert not re.search(r"channel:\s+(release|dev)\b", text), (mode, state, text)


# ── S11: the bundle channel checks the import target before F7 ─────────────

@darwin_arm64
def test_s11_bundle_refuses_a_shadowed_target_before_anything_else_and_force_does_not_skip_it(env):
    init = env.pip_owned_package()
    before = env.listing()
    absent = env.tmp / "never-looked-at.tar.gz"
    for extra in ((), ("--force",)):
        r = env.run("bundle", *extra, AEROLLM_BUNDLE_FILE=absent, AEROLLM_BUNDLE_SHA256="0" * 64)
        assert r.returncode == 1
        text = out(r)
        assert f"import aerollm_api in {env.py} loads {init} (pip package aerollm-api 0.1.0" in text
        assert "A copy at" in text and "would never load. Nothing was installed." in text
        assert "does not exist" not in text and "Checksum" not in text, "the tarball was never looked at"
        assert env.listing() == before


# ── W1 of the review: a bundle that will not import must not cost the user the install they had ──────────

MACHO = bytes.fromhex("cffaedfe") + b"\0" * 28           # the 4 magic bytes the script checks, then padding


def make_bundle(tmp: Path, so: bytes, version: str = "1.1.0") -> tuple[Path, str]:
    """A bundle tarball the script accepts: the four expected members and a MANIFEST that matches the .so."""
    src = tmp / "bundle-src"
    src.mkdir()
    (src / "aerollm_api.abi3.so").write_bytes(so)
    (src / "MANIFEST.json").write_text(json.dumps({"sha256": sha(so), "aerollm_version": version,
                                                   "aerollm_commit": "abcdef0123456789", "built_at": "2026-10-01"}))
    (src / "LICENSE").write_text("license\n")
    (src / "NOTICE").write_text("notice\n")
    tarball = tmp / "bundle.tar.gz"
    with tarfile.open(tarball, "w:gz") as tf:
        for name in ("aerollm_api.abi3.so", "MANIFEST.json", "LICENSE", "NOTICE"):
            tf.add(src / name, arcname=name)
    return tarball, sha(tarball.read_bytes())


@darwin_arm64
@pytest.mark.parametrize("force", [False, True], ids=["the pin moved to a new tag", "install --force"])
def test_w1_a_bundle_that_fails_to_import_puts_the_previous_working_install_back(env, force):
    env.fake_importer()
    old_so = MACHO + b"PREVIOUS-WORKING-BUNDLE\n" * 40
    old_marker = json.dumps({"arail_release": "v1.1.0" if force else "v0.9.0", "sha256": sha(old_so),
                             "aerollm_version": "0.9.0"}).encode()
    (env.site / "aerollm_api.abi3.so").write_bytes(old_so)
    (env.site / "aerollm_api.bundle.json").write_bytes(old_marker)
    tarball, tar_sha = make_bundle(env.tmp, MACHO + b"NEW-BUNDLE-FAILS-TO-IMPORT\n" * 40)

    r = env.run("bundle", *(("--force",) if force else ()), AEROLLM_BUNDLE_FILE=tarball,
                AEROLLM_BUNDLE_SHA256=tar_sha, AEROLLM_BUNDLE_TAG="v1.1.0")

    text = out(r)
    assert r.returncode == 1, text
    assert f"Installed {env.site}/aerollm_api.abi3.so, but `import aerollm_api` fails in {env.py}. Removed the copy." in text
    assert "The file that was there before was put back." in text
    assert (env.site / "aerollm_api.abi3.so").read_bytes() == old_so, "the working install, byte for byte"
    assert (env.site / "aerollm_api.bundle.json").read_bytes() == old_marker, "and its install record"
    assert list(env.tmpdir.iterdir()) == [], "no temp backup or extract folder is left behind"


@darwin_arm64
def test_w1_a_first_install_that_fails_to_import_leaves_nothing_behind(env):
    env.fake_importer()
    tarball, tar_sha = make_bundle(env.tmp, MACHO + b"NEW-BUNDLE-FAILS-TO-IMPORT\n" * 40)
    before = env.listing()
    r = env.run("bundle", AEROLLM_BUNDLE_FILE=tarball, AEROLLM_BUNDLE_SHA256=tar_sha, AEROLLM_BUNDLE_TAG="v1.1.0")
    assert r.returncode == 1 and "fails in" in out(r) and "was put back" not in out(r)
    assert env.listing() == before, "the failed first install is removed with its marker"
    assert list(env.tmpdir.iterdir()) == []


@darwin_arm64
def test_f7_says_only_what_is_known(env):
    (env.site / "aerollm_api.abi3.so").write_bytes(b"half-written")
    r = env.run("bundle", AEROLLM_BUNDLE_FILE=env.tmp / "absent.tar.gz", AEROLLM_BUNDLE_SHA256="0" * 64)
    text = out(r)
    assert r.returncode == 1
    assert f"an aerollm_api.abi3.so with no install record is already at {env.site}/aerollm_api.abi3.so." in text
    assert "Refusing to overwrite it. Re-run with --force" in text
    assert "looks like a DEV or RELEASE install" not in text
    assert (env.site / "aerollm_api.abi3.so").read_bytes() == b"half-written"


# ── QA-8 (fix pass 3): the F7 refusal names the build record when one describes that very file ─────

def _plant_installed_file_and_record(env, record) -> None:
    (env.site / "aerollm_api.abi3.so").write_bytes(GOOD)
    (env.site / "aerollm_api.build.json").write_text(record if isinstance(record, str) else json.dumps(record))


def _refused(env) -> str:
    r = env.run("bundle", AEROLLM_BUNDLE_FILE=env.tmp / "absent.tar.gz", AEROLLM_BUNDLE_SHA256="0" * 64)
    assert r.returncode == 1
    assert (env.site / "aerollm_api.abi3.so").read_bytes() == GOOD, "the install is never overwritten"
    return out(r)


@darwin_arm64
def test_qa8_a_record_that_names_the_file_makes_the_refusal_say_source_build(env):
    _plant_installed_file_and_record(env, {"artifact_sha256": sha(GOOD), "queuellm_commit": "e730d5fe" + "0" * 32})
    text = _refused(env)
    assert f"a source build (QueueLLM commit e730d5f) is already at {env.site}/aerollm_api.abi3.so." in text
    assert "no install record" not in text
    assert "Refusing to overwrite it. Re-run with --force" in text


@darwin_arm64
@pytest.mark.parametrize("record,why", [
    ({"artifact_sha256": "a" * 64, "queuellm_commit": "e730d5fe" + "0" * 32}, "a record of a different file"),
    ({"queuellm_commit": "e730d5fe" + "0" * 32}, "a record that names no file"),
    ("{not json", "a record that is not JSON"),
    ("[1, 2]", "a record that is not an object"),
    ("[" * 5000 + "]" * 5000, "a record nested too deeply to read"),
])
def test_qa8_a_record_that_does_not_name_the_file_keeps_todays_sentence(env, record, why):
    _plant_installed_file_and_record(env, record)
    text = _refused(env)
    assert f"an aerollm_api.abi3.so with no install record is already at {env.site}/aerollm_api.abi3.so." in text, why
    assert "source build" not in text


@darwin_arm64
@pytest.mark.parametrize("commit,shown", [
    ("unknown", "unknown"), ("", "unknown"), (None, "unknown"), ("abc", "unknown"),
    ("\x1b[2K\x07forged text", "unknown"), ("E730D5FE" + "0" * 32, "E730D5F"),
], ids=["unknown", "empty", "missing", "too short", "control characters", "upper-case hex"])
def test_qa8_the_commit_shown_is_seven_hex_characters_or_unknown_never_the_raw_text(env, commit, shown):
    record = {"artifact_sha256": sha(GOOD)}
    if commit is not None:
        record["queuellm_commit"] = commit
    _plant_installed_file_and_record(env, record)
    text = _refused(env)
    assert f"a source build (QueueLLM commit {shown}) is already at " in text
    assert "\x1b" not in text and "forged" not in text


# ── QA-11 (fix pass 3): a digest is taken from the file's content, never from a name that may need escaping ──
# QA's test covers the build path (sha256_of). The bundle path hashed by name at two more places, and both sit
# under $TMPDIR: the script's own copy of the tarball ($tmp/bundle.tar.gz) and the .so it extracts beside it.
# shasum escapes the output line for a name with a backslash and puts a "\" before the digest, so a correct
# bundle was refused ("Checksum mismatch") when TMPDIR had one. Where the user keeps the original tarball does
# not matter: the script hashes its copy.

@darwin_arm64
def test_qa11_a_bundle_installs_when_the_temp_folder_has_a_backslash_in_its_name(env):
    env.fake_importer()
    odd_tmp = env.tmp / "tmp\\dir"
    odd_tmp.mkdir()
    so = MACHO + b"BUNDLE-EXTRACTED-UNDER-AN-ODD-TMPDIR\n" * 40
    tarball, tar_sha = make_bundle(env.tmp, so)
    r = env.run("bundle", AEROLLM_BUNDLE_FILE=tarball, AEROLLM_BUNDLE_SHA256=tar_sha, AEROLLM_BUNDLE_TAG="v1.1.0",
                TMPDIR=odd_tmp)
    text = out(r)
    assert r.returncode == 0, "a correct bundle was refused:\n" + text
    assert "Checksum verified" in text and "Checksum mismatch" not in text
    assert "does not match MANIFEST.json" not in text
    assert (env.site / "aerollm_api.abi3.so").read_bytes() == so


def test_a_good_install_leaves_no_temp_files_behind(penv):
    """queuellm-api-rename: the build log, the wheel inspection folder and pip's own temp files all go."""
    penv.checkout("queuellm-api")
    assert penv.run("build").returncode == 0
    penv.artifact.write_bytes(b"A-SECOND-BUILD\n" * 40)
    assert penv.run("build").returncode == 0                       # over a previous install
    assert list(penv.tmpdir.iterdir()) == []
    assert pkg_so(penv).read_bytes() == b"A-SECOND-BUILD\n" * 40
