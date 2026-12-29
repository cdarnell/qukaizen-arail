"""ARCHITECTURE.md §7/§9 compliance block + F10 (licence drift is a build
break, not a surprise).

Apache-2.0 requires ARAIL, as a redistributor of a compiled Object form of
AeroLLM, to carry LICENSE + NOTICE + attribution alongside the binary and
in the repo. These tests assert the compliance material exists, is
non-empty, matches the upstream files byte-for-byte, and stays in lockstep
with the version pinned in pyproject.toml.
"""
from __future__ import annotations

import json
import pathlib
import re
import subprocess

import pytest

REPO = pathlib.Path(__file__).resolve().parents[1]
TPL_DIR = REPO / "THIRD-PARTY-LICENSES" / "aerollm"
AEROLLM_SIBLING = pathlib.Path.home() / "ProJects" / "qukaizen-queuellm"


def test_compliance_files_exist_and_nonempty():
    for name in ("LICENSE", "NOTICE", "README.md", "BUNDLE.json"):
        p = TPL_DIR / name
        assert p.exists(), p
        assert p.stat().st_size > 0, p


def test_root_notice_mentions_aerollm():
    notice = (REPO / "NOTICE").read_text()
    assert "AeroLLM" in notice
    assert "THIRD-PARTY-LICENSES/aerollm" in notice


def test_bundle_json_matches_pinned_tag():
    bundle = json.loads((TPL_DIR / "BUNDLE.json").read_text())
    pyproject = (REPO / "pyproject.toml").read_text()
    m = re.search(r'(?m)^aerollm_bundle_tag\s*=\s*"([^"]+)"', pyproject)
    assert m, "pyproject.toml is missing [tool.arail.package-sources] aerollm_bundle_tag"
    pinned_tag = m.group(1)
    assert bundle["arail_release"] == pinned_tag, (
        f"THIRD-PARTY-LICENSES/aerollm/BUNDLE.json.arail_release "
        f"({bundle['arail_release']!r}) is out of sync with pyproject.toml's "
        f"aerollm_bundle_tag ({pinned_tag!r}) — re-run "
        f"scripts/package-aerollm-bundle.sh and refresh BUNDLE.json (F10)."
    )
    assert bundle["schema"] == "arail.aerollm-bundle/v1"
    assert re.fullmatch(r"[0-9a-f]{40}", bundle["aerollm_commit"])


def _sibling_file_at_bundle_commit(name: str) -> "bytes | None":
    """*name* as QueueLLM has it at BUNDLE.json's aerollm_commit, or None without that sibling commit."""
    commit = json.loads((TPL_DIR / "BUNDLE.json").read_text())["aerollm_commit"]
    if not (AEROLLM_SIBLING / ".git").exists():
        return None
    r = subprocess.run(["git", "-C", str(AEROLLM_SIBLING), "show", f"{commit}:{name}"], capture_output=True)
    return r.stdout if r.returncode == 0 else None


def test_notice_byte_identical_to_sibling_at_the_bundle_commit_when_available():
    # This assertion only has teeth on a maintainer machine with the sibling
    # repo and the bundle's commit; on CI/forks without them it skips. It
    # compares against that commit, not the sibling's working tree: the
    # working tree can sit at another commit, which is how the first v1.2.0
    # bundle shipped a stale NOTICE (rename sprint BUILD_LOG.md, loop 7).
    for name in ("NOTICE", "LICENSES-THIRD-PARTY.md"):
        upstream = _sibling_file_at_bundle_commit(name)
        if upstream is None:
            pytest.skip("no sibling QueueLLM checkout with the bundle's commit")
        assert (TPL_DIR / name).read_bytes() == upstream, name


def test_third_party_licence_texts_travel_with_a_notice_that_points_to_them():
    notice = (TPL_DIR / "NOTICE").read_text()
    if "LICENSES-THIRD-PARTY.md" in notice:
        third = TPL_DIR / "LICENSES-THIRD-PARTY.md"
        assert third.exists() and third.stat().st_size > 0
        text = third.read_text()
        assert "Permission is hereby granted, free of charge" in text, "the MIT licence text itself"
        for work in ("mlx-lm", "mlx-vlm", "mlx-rs"):
            assert work in text and work in notice, work


def test_license_is_full_apache2_text_not_upstream_stub():
    # Upstream's own LICENSE file (~/ProJects/qukaizen-queuellm/LICENSE) is
    # only the Apache-2.0 header boilerplate + copyright line (17 lines) —
    # NOT the full ~200-line license text. Apache-2.0 §4(a) requires giving
    # recipients "a copy of this License," and NOTICE says "See the LICENSE
    # file for the full license text" — so byte-identity to upstream's stub
    # would make that sentence false. This bundle's LICENSE must therefore
    # carry the full, standard Apache-2.0 text (verbatim from
    # apache.org/licenses/LICENSE-2.0.txt), not a copy of upstream's stub.
    # See sprints/2026-08-05-arail-bundled-aerollm/REVIEW.md finding A1.
    text = (TPL_DIR / "LICENSE").read_text()
    for marker in (
        "TERMS AND CONDITIONS FOR USE, REPRODUCTION, AND DISTRIBUTION",
        "1. Definitions.",
        "2. Grant of Copyright License.",
        "7. Disclaimer of Warranty.",
        "END OF TERMS AND CONDITIONS",
    ):
        assert marker in text, f"LICENSE is missing full-text marker: {marker!r}"
    assert len(text.splitlines()) > 150, "LICENSE looks like the upstream stub, not the full text"
