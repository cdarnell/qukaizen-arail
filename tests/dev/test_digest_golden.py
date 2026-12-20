"""R-digest-1 (F28): our receipt digest equals 3DEval's ``digestOfJson`` on a fixture computed at a recorded commit.

The fixture is a generated file with its source commit (the ``gate.generated.ts`` pattern), not a path into the sibling
repo: this test imports nothing from 3DEval and reads no sibling checkout.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from arail.dev import canon

FIX = json.loads((Path(__file__).parent / "fixtures" / "digest_golden.json").read_text())


def test_the_fixture_records_its_source_commit():
    s = FIX["source"]
    assert len(s["commit"]) == 40 and s["file"] == "src/util/digest.ts" and len(s["file_sha256"]) == 64


@pytest.mark.parametrize("case", [c for c in FIX["cases"] if c["expect"] == "digest"], ids=lambda c: c["name"])
def test_digest_matches_3deval(case):
    assert canon.digest_of(case["pinned"]) == case["digest"]


@pytest.mark.parametrize("case", [c for c in FIX["cases"] if c["expect"] == "refused"], ids=lambda c: c["name"])
def test_values_3deval_refuses_are_refused_here_too(case):
    with pytest.raises(canon.NotCanonical):
        canon.digest_of(case["pinned"])


def test_the_fixture_covers_a_record_shaped_block_unicode_and_key_order():
    names = {c["name"] for c in FIX["cases"]}
    assert {"task-record-shape", "key-order-and-empties", "unicode-escapes-and-controls", "float-is-refused"} <= names
