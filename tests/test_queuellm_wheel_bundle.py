"""WP6 of sprints/2026-12-17-queuellm-api-rename: the bundle carries QueueLLM's own wheel (ruling R5-a).

The producer (scripts/package-aerollm-bundle.sh) packages a wheel built by the checkout's own
scripts/build-wheel.sh, or one given as QUEUELLM_WHEEL. The installer (scripts/build-aerollm.sh bundle,
with aerollm_bundle_format = "wheel") checks the tarball pin, the wheel against MANIFEST, the .so inside
the wheel against MANIFEST, and that mlx.metallib rides along; then it pip-installs the wheel.

The bundled channel is macOS-arm64-only, so these tests put a stub ``uname`` on PATH that says Darwin
arm64. The wheels are pure-Python stand-ins (tests/fakes/fake_queuellm_checkout.py) whose .so starts with
the Mach-O magic the installer checks. Nothing here touches the network or a real venv.
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path

import pytest

from tests.fakes.fake_queuellm_checkout import make_checkout

REPO = Path(__file__).resolve().parents[1]
BUILD = REPO / "scripts" / "build-aerollm.sh"
PRODUCE = REPO / "scripts" / "package-aerollm-bundle.sh"
MACHO = bytes.fromhex("cffaedfe") + b"\0" * 28
SO = MACHO + b"QUEUELLM-1.2.0-NATIVE\n" * 120
TAG = "v1.2.0-test"


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


class World:
    def __init__(self, tmp: Path) -> None:
        self.tmp = tmp
        self.bin = tmp / "fake-bin"
        self.bin.mkdir()
        (self.bin / "uname").write_text(
            '#!/usr/bin/env bash\ncase "${1:-}" in -s) echo Darwin ;; -m) echo arm64 ;; *) exec /usr/bin/env -i uname "$@" ;; esac\n')
        (self.bin / "cargo").write_text("#!/usr/bin/env bash\nexit 0\n")
        for f in ("uname", "cargo"):
            (self.bin / f).chmod(0o755)
        self.artifact = tmp / "artifact.bin"
        self.artifact.write_bytes(SO)
        self.repo = make_checkout(tmp / "queuellm", "queuellm-api")
        self.out = tmp / "out"
        venv = tmp / "venv"
        subprocess.run([sys.executable, "-m", "venv", str(venv)], check=True, capture_output=True)
        self.py = venv / "bin" / "python"
        self.site = Path(subprocess.check_output(
            [str(self.py), "-c", "import sysconfig; print(sysconfig.get_path('platlib'))"], text=True).strip())
        self.tmpdir = tmp / "tmpdir"
        self.tmpdir.mkdir()

    def env(self, **extra) -> dict:
        e = {**os.environ, "NO_COLOR": "1", "PYTHON": str(self.py), "HOME": str(self.tmp),
             "ARAIL_AEROLLM_REPO": str(self.repo), "ARAIL_DEEP_STATE_DIR": str(self.tmp / "state"),
             "TMPDIR": str(self.tmpdir), "PATH": f"{self.bin}{os.pathsep}{os.environ['PATH']}",
             "FAKE_CARGO_LOG": str(self.tmp / "cargo.log"), "FAKE_CARGO_ARTIFACT": str(self.artifact),
             "OUT_DIR": str(self.out), "ARAIL_RELEASE_TAG": TAG}
        for k in ("PYTHONPATH", "AEROLLM_CHANNEL", "AEROLLM_BUNDLE_FILE", "AEROLLM_BUNDLE_SHA256",
                  "PIP_INDEX_URL", "PIP_EXTRA_INDEX_URL", "ARAIL_DEEP_MODULE", "PMETAL_METALLIB_PATH"):
            e.pop(k, None)
        for k, v in extra.items():
            if v is None:
                e.pop(k, None)
            else:
                e[k] = str(v)
        return e

    def produce(self, **extra) -> subprocess.CompletedProcess:
        return subprocess.run(["bash", str(PRODUCE)], env=self.env(**extra), capture_output=True, text=True,
                              timeout=300, cwd=self.tmp)

    def tarball(self) -> Path:
        return self.out / f"aerollm-api-{TAG}-macos-arm64.tar.gz"

    def install(self, *args: str, tarball: "Path | None" = None, **extra) -> subprocess.CompletedProcess:
        tb = tarball or self.tarball()
        defaults = {"AEROLLM_BUNDLE_FORMAT": "wheel", "AEROLLM_BUNDLE_FILE": tb, "AEROLLM_BUNDLE_TAG": TAG,
                    "AEROLLM_BUNDLE_SHA256": sha(tb.read_bytes()) if tb.exists() else "0" * 64}
        defaults.update(extra)
        return subprocess.run(["bash", str(BUILD), "bundle", *args], env=self.env(**defaults),
                              capture_output=True, text=True, timeout=300)

    def run(self, mode: str, **extra) -> subprocess.CompletedProcess:
        return subprocess.run(["bash", str(BUILD), mode], env=self.env(**extra), capture_output=True,
                              text=True, timeout=300)

    def listing(self) -> list[str]:
        return sorted(str(p.relative_to(self.site)) for p in self.site.rglob("*") if "__pycache__" not in p.parts)

    def py_run(self, *args: str, **extra) -> subprocess.CompletedProcess:
        e = self.env(PYTHONPATH=REPO / "src", **extra)
        return subprocess.run([str(self.py), *args], env=e, capture_output=True, text=True, timeout=120)


def out(r: subprocess.CompletedProcess) -> str:
    return r.stdout + r.stderr


@pytest.fixture
def world(tmp_path):
    return World(tmp_path)


def _repack(world: World, *, manifest=None, drop=(), wheel_members=None, extra_members=None) -> Path:
    """A tampered copy of the produced bundle: change MANIFEST fields, drop members, or swap the wheel."""
    src = world.tmp / "repack"
    src.mkdir(exist_ok=True)
    with tarfile.open(world.tarball()) as tf:
        tf.extractall(src)
    m = json.loads((src / "MANIFEST.json").read_text())
    wheel = src / m["wheel"]
    if wheel_members is not None:
        with zipfile.ZipFile(wheel) as z:
            members = {n: z.read(n) for n in z.namelist()}
        members = wheel_members(members)
        wheel.unlink()
        with zipfile.ZipFile(wheel, "w") as z:
            for n, b in members.items():
                z.writestr(n, b)
    if manifest is not None:
        m = manifest(m, src)
    (src / "MANIFEST.json").write_text(json.dumps(m))
    names = [n for n in (m.get("wheel") or wheel.name, "MANIFEST.json", "LICENSE", "NOTICE") if n not in drop]
    names += list(extra_members or ())
    out_tb = world.tmp / "tampered.tar.gz"
    with tarfile.open(out_tb, "w:gz") as tf:
        for n in names:
            if (src / n).exists():
                tf.add(src / n, arcname=n)
    return out_tb


# ── the producer ────────────────────────────────────────────────────────────

def test_producer_packages_the_wheel_with_its_kernels_and_a_matching_manifest(world):
    r = world.produce()
    assert r.returncode == 0, out(r)
    tb = world.tarball()
    with tarfile.open(tb) as tf:
        names = sorted(tf.getnames())
    assert names == sorted(["queuellm_api-1.2.0-py3-none-any.whl", "MANIFEST.json", "LICENSE", "NOTICE"]), \
        "exactly the four members, and no macOS ._* resource forks"
    sidecar = (world.out / (tb.name + ".sha256")).read_text().split()
    assert sidecar == [sha(tb.read_bytes()), tb.name]
    with tarfile.open(tb) as tf:
        m = json.loads(tf.extractfile("MANIFEST.json").read())
        whl = tf.extractfile("queuellm_api-1.2.0-py3-none-any.whl").read()
        notice = tf.extractfile("NOTICE").read()
    head = subprocess.check_output(["git", "-C", str(world.repo), "rev-parse", "HEAD"], text=True).strip()
    assert m["schema"] == "arail.aerollm-bundle/v1" and m["format"] == "wheel"
    assert m["aerollm_version"] == "1.2.0" and m["aerollm_commit"] == head and m["aerollm_dirty"] is False
    assert m["sha256"] == sha(SO), "sha256 stays the native .so digest (R4-a), as BUNDLE.json compares it"
    assert m["wheel"] == "queuellm_api-1.2.0-py3-none-any.whl" and m["wheel_sha256"] == sha(whl)
    assert m["arail_release"] == TAG and m["platform"] == "macos-arm64" and m["license"] == "Apache-2.0"
    assert notice == b"QueueLLM NOTICE\n"


def test_producer_refuses_a_wheel_without_mlx_metallib(world):
    r = world.produce(FAKE_WHEEL_NO_METALLIB="1")
    assert r.returncode == 1
    assert "the wheel lacks queuellm_api/mlx.metallib. A bundle without it is broken at runtime." in out(r)


def test_producer_takes_a_given_wheel_only_with_its_commit(world):
    assert world.produce().returncode == 0
    with tarfile.open(world.tarball()) as tf:
        tf.extract("queuellm_api-1.2.0-py3-none-any.whl", world.tmp / "given")
    given = world.tmp / "given" / "queuellm_api-1.2.0-py3-none-any.whl"
    r = world.produce(QUEUELLM_WHEEL=given)
    assert r.returncode == 1 and "QUEUELLM_WHEEL needs QUEUELLM_COMMIT" in out(r)
    commit = _git(world.repo, "rev-parse", "HEAD")
    (world.tmp / "cargo.log").unlink(missing_ok=True)
    r = world.produce(QUEUELLM_WHEEL=given, QUEUELLM_COMMIT=commit)
    assert r.returncode == 0, out(r)
    assert not (world.tmp / "cargo.log").exists(), "a given wheel is not rebuilt"
    with tarfile.open(world.tarball()) as tf:
        m = json.loads(tf.extractfile("MANIFEST.json").read())
        assert tf.extractfile(given.name).read() == given.read_bytes(), "byte-identical to the wheel given"
    assert m["aerollm_commit"] == commit and "packaged unmodified" in m["modifications"]


# ── the producer: licence material comes from the named commit (loop 7) ──────

def _git(repo: Path, *args: str) -> str:
    return subprocess.check_output(["git", "-C", str(repo), *args], text=True).strip()


def _commit(repo: Path, files: dict, msg: str) -> str:
    for name, text in files.items():
        (repo / name).write_text(text)
    _git(repo, "add", "-A")
    _git(repo, "-c", "user.email=t@t.test", "-c", "user.name=t", "commit", "-q", "-m", msg)
    return _git(repo, "rev-parse", "HEAD")


def _given_wheel(world) -> Path:
    assert world.produce().returncode == 0
    with tarfile.open(world.tarball()) as tf:
        tf.extract("queuellm_api-1.2.0-py3-none-any.whl", world.tmp / "given")
    return world.tmp / "given" / "queuellm_api-1.2.0-py3-none-any.whl"


def test_producer_refuses_a_commit_the_checkout_does_not_have(world):
    given = _given_wheel(world)
    r = world.produce(QUEUELLM_WHEEL=given, QUEUELLM_COMMIT="ab" * 20)
    assert r.returncode == 1
    assert f"QueueLLM commit {'ab' * 20} is not in" in out(r) and "has to come from that commit" in out(r)


def test_producer_ships_the_named_commits_notice_not_the_checkouts(world):
    """The v1.2.0 defect: the checkout sat at another commit than the wheel, and its NOTICE shipped."""
    given = _given_wheel(world)
    built = _commit(world.repo, {"NOTICE": "QueueLLM NOTICE at the build commit\n",
                                 "LICENSES-THIRD-PARTY.md": "MIT texts at the build commit\n"}, "build")
    _commit(world.repo, {"NOTICE": "QueueLLM NOTICE, later\n",
                         "LICENSES-THIRD-PARTY.md": "MIT texts, later\n"}, "later")
    (world.repo / "NOTICE").write_text("uncommitted NOTICE in the working tree\n")
    r = world.produce(QUEUELLM_WHEEL=given, QUEUELLM_COMMIT=built)
    assert r.returncode == 0, out(r)
    with tarfile.open(world.tarball()) as tf:
        names = sorted(tf.getnames())
        notice = tf.extractfile("NOTICE").read()
        third = tf.extractfile("LICENSES-THIRD-PARTY.md").read()
    assert names == sorted([given.name, "MANIFEST.json", "LICENSE", "NOTICE", "LICENSES-THIRD-PARTY.md"])
    assert notice == b"QueueLLM NOTICE at the build commit\n"
    assert third == b"MIT texts at the build commit\n"


def test_producer_refuses_a_notice_that_points_to_a_missing_third_party_file(world):
    given = _given_wheel(world)
    built = _commit(world.repo, {"NOTICE": "The license texts are in LICENSES-THIRD-PARTY.md.\n"}, "build")
    r = world.produce(QUEUELLM_WHEEL=given, QUEUELLM_COMMIT=built)
    assert r.returncode == 1
    assert "points to LICENSES-THIRD-PARTY.md, which that commit does not have. Not packaged." in out(r)


def test_producer_build_path_also_reads_licence_files_from_head(world):
    _commit(world.repo, {"NOTICE": "N at HEAD; see LICENSES-THIRD-PARTY.md\n",
                         "LICENSES-THIRD-PARTY.md": "T at HEAD\n"}, "head")
    r = world.produce()
    assert r.returncode == 0, out(r)
    with tarfile.open(world.tarball()) as tf:
        assert tf.extractfile("NOTICE").read() == b"N at HEAD; see LICENSES-THIRD-PARTY.md\n"
        assert tf.extractfile("LICENSES-THIRD-PARTY.md").read() == b"T at HEAD\n"


def test_install_accepts_a_bundle_carrying_the_third_party_file(world):
    _commit(world.repo, {"NOTICE": "N; see LICENSES-THIRD-PARTY.md\n", "LICENSES-THIRD-PARTY.md": "T\n"}, "head")
    assert world.produce().returncode == 0
    r = world.install()
    assert r.returncode == 0, out(r)


def test_producer_refuses_the_pre_rename_checkout(world, tmp_path):
    old = make_checkout(tmp_path / "old", "aerollm-api")
    r = world.produce(ARAIL_AEROLLM_REPO=old)
    assert r.returncode == 1 and "No QueueLLM checkout with crates/queuellm-api" in out(r)


# ── the installer: the happy path ───────────────────────────────────────────

def test_install_puts_the_wheel_layout_in_place_and_records_it(world):
    assert world.produce().returncode == 0
    r = world.install()
    assert r.returncode == 0, out(r)
    text = out(r)
    assert f"QueueLLM installed (bundled 1.2.0, sha256 {sha(SO)[:12]}…)." in text
    assert "integrity-checked against the release manifest" in text, "the disclosure is still printed"
    pkg = world.site / "queuellm_api"
    assert (pkg / "queuellm_api.abi3.so").read_bytes() == SO
    assert (pkg / "mlx.metallib").is_file() and (pkg / "__init__.py").is_file()
    marker = json.loads((world.site / "aerollm_api.bundle.json").read_text())
    with tarfile.open(world.tarball()) as tf:
        assert marker == json.loads(tf.extractfile("MANIFEST.json").read()), "the marker is the MANIFEST"
    assert not (world.site / "aerollm_api.abi3.so").exists(), "no bare .so"
    assert world.py_run("-m", "arail.deep_module", "import").stdout.strip() == "queuellm_api"
    st = world.run("status")
    assert f"channel:      bundled — QueueLLM 1.2.0" in st.stdout, st.stdout
    assert "queuellm_api/mlx.metallib (beside the module; ARAIL set PMETAL_METALLIB_PATH)" in st.stdout
    assert list(world.tmpdir.iterdir()) == [], "no temp files are left behind"


def test_install_is_idempotent_and_force_reinstalls(world):
    assert world.produce().returncode == 0
    assert world.install().returncode == 0
    r = world.install()
    assert r.returncode == 0 and f"Bundled QueueLLM {TAG} already installed (use --force to reinstall)." in out(r)
    r = world.install("--force")
    assert r.returncode == 0 and "QueueLLM installed (bundled 1.2.0" in out(r)


def test_install_over_a_v1_1_0_bare_so_bundle_keeps_it_as_the_rollback(world):
    """The old bundle's .so stays (ARAIL_DEEP_MODULE=aerollm_api selects it); the marker now names the new one."""
    old = MACHO + b"OLD-1.0.0\n" * 50
    (world.site / "aerollm_api.abi3.so").write_bytes(old)
    (world.site / "aerollm_api.bundle.json").write_text(json.dumps({"arail_release": "v1.1.0", "sha256": sha(old)}))
    assert world.produce().returncode == 0
    r = world.install()
    assert r.returncode == 0, out(r)
    assert (world.site / "aerollm_api.abi3.so").read_bytes() == old
    assert json.loads((world.site / "aerollm_api.bundle.json").read_text())["arail_release"] == TAG


# ── the installer: guards before the tarball is opened ─────────────────────

def test_a_queuellm_api_this_channel_did_not_install_is_not_replaced(world):
    """F7 for the wheel layout: deep update's (or anyone's) queuellm_api stays unless --force."""
    assert world.produce().returncode == 0
    with tarfile.open(world.tarball()) as tf:
        tf.extract("queuellm_api-1.2.0-py3-none-any.whl", world.tmp / "w")
    other = world.tmp / "w" / "queuellm_api-1.2.0-py3-none-any.whl"
    # a pip install of the same wheel, made outside this channel: no bundle marker records it
    assert subprocess.run([str(world.py), "-m", "pip", "install", "--no-index", "--no-deps", str(other)],
                          capture_output=True).returncode == 0
    before = world.listing()
    r = world.install(AEROLLM_BUNDLE_FILE=world.tmp / "never-read.tar.gz")
    assert r.returncode == 1
    assert (f"a queuellm_api this channel did not install (for example by ./arailctl deep update) is already at "
            f"{world.site}/queuellm_api.") in out(r)
    assert "Refusing to replace it. Re-run with --force" in out(r)
    assert "does not exist" not in out(r), "the tarball was never looked at"
    assert world.listing() == before
    assert world.install("--force").returncode == 0


def test_a_source_build_is_named_in_the_refusal(world):
    assert world.run("build").returncode == 0, "a source build (WP5) of the same checkout"
    assert world.produce().returncode == 0
    head = subprocess.check_output(["git", "-C", str(world.repo), "rev-parse", "HEAD"], text=True).strip()
    r = world.install()
    assert r.returncode == 1
    assert f"a source build (QueueLLM commit {head[:7]}) is already at {world.site}/queuellm_api." in out(r)


def test_a_shadowing_package_is_refused_before_the_tarball_is_read(world, tmp_path):
    other = tmp_path / "elsewhere"
    (other / "queuellm_api").mkdir(parents=True)
    (other / "queuellm_api" / "__init__.py").write_text("")
    before = world.listing()
    for extra in ((), ("--force",)):
        r = world.install(*extra, AEROLLM_BUNDLE_FILE=tmp_path / "never-read.tar.gz", PYTHONPATH=other)
        assert r.returncode == 1
        assert (f"loads {other}/queuellm_api/__init__.py (a PYTHONPATH entry). A copy at {world.site}/queuellm_api "
                "would never load. Nothing was installed.") in out(r)
        assert "does not exist" not in out(r) and "Checksum" not in out(r)
    assert world.listing() == before


# ── the installer: a bundle that is not what MANIFEST says ─────────────────

@pytest.mark.parametrize("case,expect", [
    ("wheel digest", "does not match MANIFEST.json's wheel_sha256 — refusing to install."),
    ("so digest", "The wheel's queuellm_api.abi3.so does not match MANIFEST.json's recorded sha256 — refusing to install."),
    ("no metallib", "the wheel lacks queuellm_api/mlx.metallib. Refusing to install."),
    ("not Mach-O", "is not a Mach-O arm64 binary"),
    ("no format", "its MANIFEST.json has no format \"wheel\". Refusing to install."),
    ("bad wheel name", "MANIFEST.json names no wheel file in the bundle"),
    ("missing NOTICE", "Bundle tarball is missing expected member: NOTICE"),
])
def test_a_tampered_bundle_installs_nothing(world, case, expect):
    assert world.produce().returncode == 0

    def rehash(m, src):
        m["wheel_sha256"] = sha((src / m["wheel"]).read_bytes())
        return m

    if case == "wheel digest":
        tb = _repack(world, manifest=lambda m, src: {**m, "wheel_sha256": "0" * 64})
    elif case == "so digest":
        tb = _repack(world, manifest=lambda m, src: {**m, "sha256": "0" * 64})
    elif case == "no metallib":
        tb = _repack(world, wheel_members=lambda ms: {n: b for n, b in ms.items() if not n.endswith("mlx.metallib")},
                     manifest=rehash)
    elif case == "not Mach-O":
        def swap(ms):
            ms["queuellm_api/queuellm_api.abi3.so"] = b"#!/bin/sh\necho not a binary\n"
            return ms
        tb = _repack(world, wheel_members=swap,
                     manifest=lambda m, src: {**rehash(m, src), "sha256": sha(b"#!/bin/sh\necho not a binary\n")})
    elif case == "no format":
        tb = _repack(world, manifest=lambda m, src: {k: v for k, v in m.items() if k != "format"})
    elif case == "bad wheel name":
        tb = _repack(world, manifest=lambda m, src: {**m, "wheel": "../evil.whl"})
    else:
        tb = _repack(world, drop=("NOTICE",))
    before = world.listing()
    r = world.install(tarball=tb)
    assert r.returncode == 1, out(r)
    assert expect in out(r), out(r)
    assert world.listing() == before


def test_a_wheel_bundle_under_a_bare_so_pin_says_so(world):
    assert world.produce().returncode == 0
    before = world.listing()
    r = world.install(AEROLLM_BUNDLE_FORMAT="so")
    assert r.returncode == 1
    assert "This bundle holds QueueLLM's wheel, but the pin says it is a bare .so" in out(r)
    assert world.listing() == before


def test_an_unknown_format_is_refused(world):
    r = world.install(AEROLLM_BUNDLE_FORMAT="zip", AEROLLM_BUNDLE_FILE=world.tmp / "x.tar.gz")
    assert r.returncode == 2 and 'aerollm_bundle_format must be "wheel" or "so" (got "zip").' in out(r)


def test_a_wheel_that_does_not_import_is_removed_and_the_marker_put_back(world):
    old_marker = json.dumps({"arail_release": "v1.1.0", "sha256": "1" * 64})
    (world.site / "aerollm_api.bundle.json").write_text(old_marker)
    assert world.produce().returncode == 0
    r = world.install(FAKE_IMPORT_FAILS="1")
    assert r.returncode == 1
    assert "but `import queuellm_api` fails in" in out(r)
    assert not (world.site / "queuellm_api").exists()
    assert (world.site / "aerollm_api.bundle.json").read_text() == old_marker
    assert list(world.tmpdir.iterdir()) == []


def test_the_pin_reads_the_format_from_pyproject(world, tmp_path):
    """aerollm_bundle_format comes from [tool.arail.package-sources]; absent means the bare-.so bundle."""
    assert world.produce().returncode == 0
    pp = tmp_path / "pyproject.toml"
    pp.write_text("[tool.arail.package-sources]\n")
    r = world.install(AEROLLM_BUNDLE_FORMAT=None, AEROLLM_PYPROJECT=pp)
    assert r.returncode == 1 and "the pin says it is a bare .so" in out(r), out(r)
    pp.write_text('[tool.arail.package-sources]\naerollm_bundle_format = "wheel"\n')
    r = world.install(AEROLLM_BUNDLE_FORMAT=None, AEROLLM_PYPROJECT=pp)
    assert r.returncode == 0, out(r)
