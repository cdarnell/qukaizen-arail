"""Fix round 5 (QA-M1): the slot endpoint has one strict shape, and the client's host is checked as well as urlparse's."""
from __future__ import annotations

import pytest

from arail.dev.slots import SlotError, _parse_entry


def _slot(endpoint):
    return _parse_entry("local-small", {"backend": "ollama_native", "endpoint": endpoint, "model": "m", "usable_context": 4096})


@pytest.mark.parametrize("endpoint", ["http://127.0.0.1:11434/v1", "http://localhost:11434", "http://[::1]:8080/v1/", "https://127.0.0.1/x"])
def test_the_plain_loopback_forms_still_load(endpoint):
    assert _slot(endpoint).endpoint == endpoint


@pytest.mark.parametrize("endpoint", [
    "http://evil.example\\@127.0.0.1:11434/v1", "http://127.0.0.1:11434\\@evil.example/v1", "http://u:p@127.0.0.1:11434/v1",
    "http://127.0.0.1:11434/v1?x=1", "http://127.0.0.1:11434/v1#f", "http://127.0.0.1 :11434/v1", "http://127.0.0.1:11434/v1\n",
    "http://127.0.0.1:99999999/v1", "ftp://127.0.0.1/v1", "http://127.0.0.1:11434/a b", "http://localhost.:11434/v1",
    "//127.0.0.1:11434/v1", "127.0.0.1:11434", "http://127.1:11434/v1", "http://0x7f.0.0.1:11434/v1", "http://2130706433/v1"])
def test_every_other_shape_is_refused(endpoint):
    with pytest.raises(SlotError):
        _slot(endpoint)
