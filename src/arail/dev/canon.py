"""Canonical JSON and digests for dev records, with 3DEval's integers-only rule.

``receipt_digest = "sha256:" + sha256(canonical(pinned))``, canonical being
``json.dumps(sort_keys=True, separators=(",", ":"), ensure_ascii=True)``, the same bytes as
3DEval's ``digestOfJson`` (``src/util/digest.ts``) and ``arail.nucleus.evals.hash.canonical_json``.
3DEval's ``receiptDigest`` refuses non-integers, so a pinned block holds integers (below 2^53),
strings, booleans, null, lists and objects; decimals travel as strings.
"""
from __future__ import annotations

import hashlib
from typing import Any

from arail.nucleus.evals.hash import canonical_json

MAX_SAFE_INT = 2 ** 53


class NotCanonical(ValueError):
    """The value holds a float, an out-of-range integer or a non-string key."""


def assert_integers_only(obj: Any, path: str = "$") -> None:
    if isinstance(obj, bool) or obj is None or isinstance(obj, str):
        return
    if isinstance(obj, int):
        if abs(obj) >= MAX_SAFE_INT:
            raise NotCanonical(f"{path}: integer {obj} is not below 2^53")
        return
    if isinstance(obj, float):
        raise NotCanonical(f"{path}: {obj!r} is a float; carry decimals as strings")
    if isinstance(obj, dict):
        for k, v in obj.items():
            if not isinstance(k, str):
                raise NotCanonical(f"{path}: non-string key {k!r}")
            assert_integers_only(v, f"{path}.{k}")
        return
    if isinstance(obj, (list, tuple)):
        for i, v in enumerate(obj):
            assert_integers_only(v, f"{path}[{i}]")
        return
    raise NotCanonical(f"{path}: unsupported type {type(obj).__name__}")


def digest_of(obj: Any) -> str:
    """``sha256:<hex>`` of the canonical JSON of ``obj``. Raises ``NotCanonical`` for a float."""
    assert_integers_only(obj)
    return "sha256:" + hashlib.sha256(canonical_json(obj)).hexdigest()
