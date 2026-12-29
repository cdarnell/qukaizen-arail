"""T-ENV (F2), T-PIN (F4) and the sealed-bytes checks (F3, F5) for the
QueueLLM display rename.

The rename changes what a person reads. Everything a machine reads must be
byte-for-byte what it was at the sprint base: env var names, ids, package and
module names, the hash-pinned bundle, the bundled NOTICE, sealed world files.

Amended by sprints/2026-12-17-queuellm-api-rename (rulings R1 and R4): the
Python module/distribution name left the freeze. That sprint removes
`aerollm_api` / `aerollm-api` tokens only where it moved an import to
arail.deep_module, and only the counts in SPRINT_ALLOWED. The rest of the
freeze is unchanged, and the T-QAR tests at the bottom check that sprint
against its own base, so the allowance cannot hide anything else.
"""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
from collections import Counter
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
BASE = "5f775f1c"        # origin/main when sprint 2026-10-07-queuellm-display-rename opened
QAR_BASE = "02fc6212bd6f52c74720711b3074fab662eec16f"   # sprint 2026-12-17-queuellm-api-rename opened

# Frozen tokens sprints/2026-12-17-queuellm-api-rename removes, per file, on purpose: the import
# sites it routed through arail.deep_module (ARCHITECTURE.md §4.2), the pin sentence in CLAUDE.md,
# and ARAIL_AEROLLM_REPO, which moved from AeroLLMBackend's error text into deep_module.REMEDY.
# Loop 4 (rulings R3-a, R5-a): the source channel and the bundle producer no longer build the pre-rename
# crate (`cargo build -p aerollm-api` → libaerollm_api.dylib → a bare aerollm_api.abi3.so); they use
# QueueLLM's own wheel. Those build-command tokens go with it, in build-aerollm.sh,
# package-aerollm-bundle.sh and docs/releasing.md.
SPRINT_ALLOWED: dict[str, Counter] = {
    "CLAUDE.md": Counter({"aerollm-api": 1}),
    "scripts/build-aerollm.sh": Counter({"aerollm_api": 12, "aerollm-api": 3, "libaerollm_api": 3}),
    "scripts/package-aerollm-bundle.sh": Counter({"aerollm_api": 5, "aerollm-api": 2, "libaerollm_api": 3}),
    "docs/releasing.md": Counter({"aerollm_api": 1}),
    "scripts/deep_honest_win.py": Counter({"aerollm_api": 2}),
    "scripts/setup.sh": Counter({"aerollm_api": 2}),
    "src/arail/deep_verdict.py": Counter({"aerollm_api": 5, "aerollm-api": 2}),
    "src/arail/model_resolve.py": Counter({"aerollm_api": 1}),
    "src/arail/portal/app.py": Counter({"aerollm_api": 1}),
    "src/arail/registry/health.py": Counter({"aerollm_api": 1}),
    "src/arail/registry/store.py": Counter({"aerollm_api": 1}),
    "src/arail/router/backends.py": Counter({"aerollm_api": 2, "aerollm-api": 1, "ARAIL_AEROLLM_REPO": 1}),
}

# Machine-read tokens. Their per-file occurrence counts must not shrink.
ENV_VAR = re.compile(r"[A-Z0-9_]*AERO(?:LLM)?_[A-Z0-9_]*|[A-Z0-9_]*_AEROLLM\b")
FROZEN_ID = re.compile(
    r"libaerollm_api|aerollm[_-]api|AeroLLMBackend|tier1-aerollm|backend_aerollm|"
    r"aerollm-mlx|aerollm-cuda|tn-arch-aerollm|show_aerollm|aerollm_status|"
    r"aerollm_model|aerollm_preload_loop|_record_aerollm_bench|optimize-aerollm|"
    r"aerollm_version|runtime: 'aerollm'|value=\"aerollm\"|"
    r"(?<=[\"'])aerollm(?=[\"'])"
)


def _git(*args: str) -> str | None:
    r = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True)
    return r.stdout if r.returncode == 0 else None


def _base_available() -> bool:
    return _git("cat-file", "-e", f"{BASE}^{{commit}}") is not None


needs_base = pytest.mark.skipif(
    not _base_available(), reason=f"base commit {BASE} not in this clone"
)


def _changed_files(base: str = BASE) -> list[str]:
    out = _git("diff", "--name-only", "--diff-filter=M", base) or ""
    skip = ("sprints/", "tests/", "docs/archive/", "retros/", "learnings/")
    return [f for f in out.splitlines() if not f.startswith(skip)]


@needs_base
def test_env_vars_and_frozen_ids_unchanged_in_every_modified_file():
    drift = []
    for rel in _changed_files():
        old = _git("show", f"{BASE}:{rel}")
        new_path = ROOT / rel
        if old is None or not new_path.is_file():
            continue
        new = new_path.read_text(encoding="utf-8")
        allowed = SPRINT_ALLOWED.get(rel, Counter())
        for name, rx in (("env var", ENV_VAR), ("frozen id", FROZEN_ID)):
            before, after = Counter(rx.findall(old)), Counter(rx.findall(new))
            lost = before - after          # a rename deletes tokens; adding is fine
            lost = lost - allowed          # the queuellm-api-rename removals (checked below)
            if lost:
                drift.append(f"{rel}: {name} tokens lost or renamed: {dict(lost)}")
    assert not drift, "frozen machine-read tokens drifted:\n" + "\n".join(drift)


@needs_base
def test_sealed_and_frozen_paths_are_byte_identical_to_base():
    frozen = ["NOTICE", "THIRD-PARTY-LICENSES", "licenses", "lab/worlds",
              "pyproject.toml", "uv.lock", "CHANGELOG.md", "models/graduated",
              "eval", "research/aerollm", "docs/archive"]
    out = _git("diff", "--stat", BASE, "--", *frozen)
    assert out == "", f"frozen paths changed:\n{out}"


def test_bundle_pin_constants_in_build_script_are_untouched():
    text = (ROOT / "scripts" / "build-aerollm.sh").read_text(encoding="utf-8")
    for line in (
        'AEROLLM_BUNDLE_REPO="${AEROLLM_BUNDLE_REPO:-cdarnell/qukaizen-arail}"',
        'AEROLLM_BUNDLE_TAG="${AEROLLM_BUNDLE_TAG:-$(_read_bundle_pin aerollm_bundle_tag)}"',
        'AEROLLM_BUNDLE_TAG="${AEROLLM_BUNDLE_TAG:-v1.1.0}"',
        'AEROLLM_BUNDLE_SHA256="${AEROLLM_BUNDLE_SHA256:-$(_read_bundle_pin aerollm_bundle_sha256)}"',
        # queuellm-api-rename: the release pin reads `queuellm` (then legacy `aerollm`) from pyproject.
        'AEROLLM_PIP_SPEC="${AEROLLM_PIP_SPEC:-$(_read_bundle_pin queuellm)}"',
        'AEROLLM_PIP_SPEC="${AEROLLM_PIP_SPEC:-$(_read_bundle_pin aerollm)}"',
        'AEROLLM_PIP_SPEC="${AEROLLM_PIP_SPEC:-queuellm-api>=1.2,<2.0}"',
    ):
        assert line in text, line
    assert 'AEROLLM_PIP_SPEC="${AEROLLM_PIP_SPEC:-aerollm-api}"' not in text


def test_pyproject_bundle_pin_is_the_v1_2_0_wheel_bundle():
    """Re-pinned by sprints/2026-12-17-queuellm-api-rename (ruling R2-a): the v1.2.0 bundle, whose tarball
    carries QueueLLM's 1.2.0 wheel. Its sha256 is the asset as re-published on 2026-12-28 with the NOTICE
    and LICENSES-THIRD-PARTY.md of the wheel's own commit (BUILD_LOG.md, loop 7)."""
    text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert 'aerollm_bundle_tag = "v1.2.0"' in text
    assert ('aerollm_bundle_sha256 = '
            '"2451df2a2daba060ef610f7d2456c5c8dca6d06c78b96b36a594317c216e01b6"') in text
    assert 'aerollm_bundle_format = "wheel"' in text


def test_bundled_notice_and_bundle_manifest_are_byte_identical():
    """Pinned bytes. The NOTICE rebrand (A4) and the BUNDLE.json refresh landed with the v1.2.0 re-pin;
    THIRD-PARTY-LICENSES/aerollm/{NOTICE,LICENSES-THIRD-PARTY.md} are QueueLLM's at commit 0ee4939c."""
    def sha(p: str) -> str:
        return hashlib.sha256((ROOT / p).read_bytes()).hexdigest()
    assert sha("NOTICE") == (
        "2a88a55e047d22169348369c2448ca8fa30d7bc0f6f1956e81c39a0f680bbe29")
    assert sha("THIRD-PARTY-LICENSES/aerollm/BUNDLE.json") == (
        "caff2a4060750ff2bf191b6ebff8e7fa4fbec1f9cede683b569efdb57eb62fe4")
    assert sha("THIRD-PARTY-LICENSES/aerollm/NOTICE") == (
        "0912074edde7d5de3d8c801cf16cfe2067cdb75c3c142d7280aa58334269fee1")
    assert sha("THIRD-PARTY-LICENSES/aerollm/LICENSES-THIRD-PARTY.md") == (
        "cf29e8227dd6c04cf4e47ec3aa2dcb57dceec9c241736573deb1f51251dbd7d4")


# ── T-QAR: sprints/2026-12-17-queuellm-api-rename, checked against its own base ──

def _qar_base_available() -> bool:
    return _git("cat-file", "-e", f"{QAR_BASE}^{{commit}}") is not None


needs_qar_base = pytest.mark.skipif(
    not _qar_base_available(), reason=f"base commit {QAR_BASE[:8]} not in this clone"
)


@needs_qar_base
def test_qar_removes_only_module_and_dist_names_within_the_allowance():
    """Since the sprint base, a frozen token disappears only where SPRINT_ALLOWED says, and only
    the module/distribution name (plus the one env var that moved into deep_module.REMEDY)."""
    drift = []
    for rel in _changed_files(QAR_BASE):
        old = _git("show", f"{QAR_BASE}:{rel}")
        new_path = ROOT / rel
        if old is None or not new_path.is_file():
            continue
        new = new_path.read_text(encoding="utf-8")
        lost = Counter()
        for rx in (ENV_VAR, FROZEN_ID):
            lost += Counter(rx.findall(old)) - Counter(rx.findall(new))
        over = lost - SPRINT_ALLOWED.get(rel, Counter())
        if over:
            drift.append(f"{rel}: frozen tokens lost beyond the allowance: {dict(over)}")
    assert not drift, "\n".join(drift)
    for rel, allowed in SPRINT_ALLOWED.items():
        assert set(allowed) <= {"aerollm_api", "aerollm-api", "libaerollm_api", "ARAIL_AEROLLM_REPO"}, rel
    assert "ARAIL_AEROLLM_REPO" in (ROOT / "src/arail/deep_module.py").read_text(), "it moved, not vanished"


@needs_qar_base
def test_qar_frozen_paths_change_only_the_pin_and_the_changelog():
    """The pin (ruling R2-a) moves pyproject's bundle keys and refreshes the compliance material;
    nothing else under a frozen path changes."""
    frozen = ["NOTICE", "THIRD-PARTY-LICENSES", "licenses", "lab/worlds",
              "pyproject.toml", "uv.lock", "CHANGELOG.md", "models/graduated",
              "eval", "research/aerollm", "docs/archive"]
    names = (_git("diff", "--name-only", QAR_BASE, "--", *frozen) or "").split()
    assert set(names) <= {"pyproject.toml", "CHANGELOG.md", "NOTICE",
                          "THIRD-PARTY-LICENSES/aerollm/BUNDLE.json",
                          "THIRD-PARTY-LICENSES/aerollm/NOTICE",
                          "THIRD-PARTY-LICENSES/aerollm/README.md",
                          "THIRD-PARTY-LICENSES/aerollm/LICENSES-THIRD-PARTY.md"}, names
    assert (_git("diff", "--name-only", QAR_BASE, "--", "THIRD-PARTY-LICENSES/aerollm/LICENSE") or "") == "", \
        "LICENSE is ARAIL's full Apache-2.0 text and does not change with a re-pin"
    log = _git("diff", "-U0", QAR_BASE, "--", "CHANGELOG.md") or ""
    removed = [ln for ln in log.splitlines() if ln.startswith("-") and not ln.startswith("---")]
    assert not removed, "CHANGELOG.md: this sprint only adds an entry"
    pp = _git("diff", "-U0", QAR_BASE, "--", "pyproject.toml") or ""
    changed = [ln[1:].strip() for ln in pp.splitlines()
               if ln[:1] in "+-" and not ln.startswith(("+++", "---"))]
    code = [ln for ln in changed if ln and not ln.startswith("#")]
    assert code == ['queuellm      = "queuellm-api>=1.2,<2.0"',
                    'aerollm_bundle_tag = "v1.1.0"',
                    'aerollm_bundle_tag = "v1.2.0"',
                    'aerollm_bundle_sha256 = "57f30364738580d4a7808f9165ddfdf692eb52afaa435e491b4eda39afb63e93"',
                    'aerollm_bundle_sha256 = "2451df2a2daba060ef610f7d2456c5c8dca6d06c78b96b36a594317c216e01b6"',
                    'aerollm_bundle_format = "wheel"'], code


def test_r4_machine_data_names_stay_frozen():
    """Ruling R4: keys, schema ids and file/asset names are unchanged; only values say what loaded."""
    from arail.nucleus import runtime_names as rn
    assert (rn.BACKEND_ID, rn.REGISTRY_ID, rn.USER_RUNTIME) == ("aerollm", "tier1-aerollm", "queuellm")
    backends = (ROOT / "src/arail/router/backends.py").read_text(encoding="utf-8")
    assert "class AeroLLMBackend(BaseBackend):" in backends
    build = (ROOT / "scripts/build-aerollm.sh").read_text(encoding="utf-8")
    for s in ('"$1/aerollm_api.build.json"', 'dest_marker="$dest_dir/aerollm_api.bundle.json"',
              '"schema": "arail.aerollm-build/v1"',
              "releases/download/%s/aerollm-api-%s-macos-arm64.tar.gz"):
        assert s in build, s
    producer = (ROOT / "scripts/package-aerollm-bundle.sh").read_text(encoding="utf-8")
    assert '"schema": "arail.aerollm-bundle/v1"' in producer
    from arail import deep_verdict as dv
    assert dv.SCHEMA == "arail.deep-verdict/v1"
    bundle = json.loads((ROOT / "THIRD-PARTY-LICENSES/aerollm/BUNDLE.json").read_text())
    assert {"schema", "aerollm_version", "aerollm_commit", "sha256", "arail_release"} <= set(bundle)
    import tomllib
    src = tomllib.loads((ROOT / "pyproject.toml").read_text())["tool"]["arail"]["package-sources"]
    assert {"aerollm_index", "aerollm_bundle_tag", "aerollm_bundle_sha256", "aerollm"} <= set(src)
