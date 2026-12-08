"""Fix round 5 (QA-H2): the rule on what a file is. Pure checks; the end-to-end shapes are in test_qa_s1.py."""
from __future__ import annotations

import pytest

from arail.dev.shadow import compiled_reason


@pytest.mark.parametrize("rel", [
    "calc.pyc", "src/calc.pyo", "src/__pycache__/calc.cpython-311.pyc", "a/b/__pycache__/x.txt",
    "calc.cpython-311-darwin.so", "calc.abi3.so", "lib/libx.so.1", "calc.pyd", "x.dylib", "x.dll", "addon.node", "m.wasm",
    "vendor.zip", "pkg.egg", "pkg.whl", "UPPER.SO",
])
def test_names_a_runtime_loads_without_source_are_refused_at_any_depth(rel):
    assert compiled_reason(rel, b"text") is not None
    assert compiled_reason(rel, None) is not None


@pytest.mark.parametrize("rel,data", [("src/calc.py", b"def add(a, b):\n    return a + b\n"), ("docs/a.md", "café\n".encode()),
                                      ("src/calc.mjs", b"export const x = 1;\n"), ("data/x.json", b"{}"), ("README", b"")])
def test_text_sources_are_not_refused(rel, data):
    assert compiled_reason(rel, data) is None


def test_a_compiled_module_under_any_name_is_refused_by_its_content():
    assert compiled_reason("calc", b"\xcf\xfa\xed\xfe\x07\x00\x00\x01\x00\x00") is not None          # Mach-O header, no suffix
    assert compiled_reason("data.bin", b"\x00asm\x01\x00\x00\x00") is not None                      # wasm magic, odd name
