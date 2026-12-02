"""Fix round 6 (QA round 2): QA2-L7 port range, QA2-L9 pipeline as a submodule, QA2-L10 env scrub, QA2-L11 verify's exit code."""
from __future__ import annotations

import pytest

from arail.dev.slots import SlotError
from tests.dev.test_qa_s1_round2 import _slot


@pytest.mark.parametrize("port", ["0", "65536", "99999", "00000"])
def test_l7_an_out_of_range_port_is_a_slot_error_naming_the_port(port):
    with pytest.raises(SlotError, match="out of range"):
        _slot(f"http://127.0.0.1:{port}/v1")


@pytest.mark.parametrize("port", ["1", "11434", "65535"])
def test_l7_the_edges_of_the_range_are_accepted(port):
    assert _slot(f"http://127.0.0.1:{port}/v1").endpoint.endswith(f":{port}/v1")
