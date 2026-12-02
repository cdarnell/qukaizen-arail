"""Fix round 5 (QA-M3, M4, L3 to L6 and the INFO notes): extra checks beside the QA's own tests in test_qa_s1.py."""
from __future__ import annotations

import subprocess
import sys

import pytest

from arail.dev import loop, runner, sandbox
from arail.dev.loop import EXIT
from arail.dev.provider import FakeProvider, turn
from tests.dev import helpers as H
from tests.dev.test_loop import run

needs_sandbox = pytest.mark.skipif(not sandbox.available(), reason="needs sandbox-exec")


@needs_sandbox
def test_m3_an_unreadable_interpreter_ends_not_run_with_a_message_that_teaches(tmp_path):
    e = H.make_env(tmp_path)
    venv = e.ws / "other-checkout" / ".venv"
    subprocess.run([sys.executable, "-m", "venv", "--without-pip", str(venv)], check=True, capture_output=True)
    e.entry.tools = {"python": str(venv / "bin" / "python")}
    j, out = run(e, FakeProvider([turn("plan")]))
    assert out.verdict == loop.NOT_RUN and EXIT[out.verdict] == runner.EXIT_NOT_RUN == 5
    assert "cannot start inside the sandbox" in out.reason and "allowlisted" in out.reason and "repos.yaml" in out.reason
    assert str(venv / "bin" / "python") in out.reason


@needs_sandbox
def test_m3_a_readable_interpreter_is_not_refused(tmp_path):
    e = H.make_env(tmp_path)
    from tests.dev.test_loop import fix_add_script
    j, out = run(e, FakeProvider(fix_add_script()))
    assert out.verdict == loop.PASS, out.reason
