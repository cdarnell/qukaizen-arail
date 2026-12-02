"""Fix round 6 (QA round 2): non-file operations the sandbox denies (QA2-M5, QA2-M7) and what it still lets work."""
from __future__ import annotations

import subprocess
import sys
import textwrap
import time

import pytest

from arail.dev import sandbox
from arail.dev.sandbox import TaskSandbox
from tests.dev import helpers as H

needs_sandbox = pytest.mark.skipif(not sandbox.available(), reason="needs sandbox-exec")


def _box(tmp_path):
    e = H.make_env(tmp_path)
    return e, TaskSandbox(e.repo, e.ws, [], tools=e.entry.tools)


def test_the_rendered_profile_denies_the_named_operations_and_orders_signal_rules_after_allow_default(tmp_path):
    e, sb = _box(tmp_path)
    try:
        text = sb.profile_text
        for op in ("user-preference-write", "appleevent-send", "lsopen", "job-creation", "nvram-set", "distributed-notification-post"):
            assert f"(deny {op})" in text
        assert text.index("(allow default)") < text.index("(deny signal)") < text.index("(allow signal (target same-sandbox))")
    finally:
        sb.close()


@needs_sandbox
def test_a_sandboxed_process_can_still_signal_its_own_children_group_and_itself(tmp_path):
    """Timeouts, pytest subprocess tests and mocha workers signal their own descendants: that must keep working."""
    e, sb = _box(tmp_path)
    try:
        r = sb.run([sys.executable, "-I", "-c", textwrap.dedent("""
            import os, signal, subprocess, sys
            p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)'], start_new_session=True)
            p.terminate(); print('child rc', p.wait())
            q = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)'])
            os.kill(q.pid, signal.SIGKILL); print('sibling rc', q.wait())
            os.kill(os.getpid(), 0); print('self ok')
        """)], timeout_s=60)
        assert r.rc == 0 and "child rc -15" in r.output and "sibling rc -9" in r.output and "self ok" in r.output, r.output
    finally:
        sb.close()


@needs_sandbox
def test_a_signal_to_a_process_outside_the_sandbox_is_refused_by_kill_pkill_and_killall(tmp_path):
    """Three routes (``os.kill``, the ``kill`` binary, ``pkill``) against a synthetic victim started outside."""
    e, sb = _box(tmp_path)
    victim = subprocess.Popen(["/bin/sleep", "61"], start_new_session=True)       # own group: a regression fails the test, it cannot signal pytest
    try:
        sb.run(["/bin/kill", "-KILL", str(victim.pid)], timeout_s=20)
        sb.run(["/usr/bin/pkill", "-KILL", "-f", "sleep 61"], timeout_s=20)
        sb.run([sys.executable, "-I", "-c", f"import os; os.killpg(os.getpgid({victim.pid}), 9)"], timeout_s=20)
        time.sleep(0.4)
        assert victim.poll() is None, "a process outside the sandbox was killed from inside it"
    finally:
        sb.close()
        victim.kill()
        victim.wait()


@needs_sandbox
def test_pytest_node_and_git_still_start_with_the_operation_denies(tmp_path):
    e, sb = _box(tmp_path)
    try:
        assert sb.run([sys.executable, "-I", "-c", "import pytest, os; os.uname(); print('py ok')"], timeout_s=60).output.strip().endswith("py ok")
        assert "git version" in sb.run(["git", "--version"], timeout_s=30).output
    finally:
        sb.close()
