"""Running acceptance commands and reading what they report."""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

from arail.dev import policy


@dataclass
class AcceptanceResult:
    id: str
    exit_code: int
    timed_out: bool
    seconds: float
    output: str                                   # redacted, tail-capped
    output_digest: str
    tests: dict = field(default_factory=dict)     # {passed, failed} when the runner reports them
    redactions: int = 0


_PATTERNS = (
    ("failed", re.compile(r"(\d+) (?:failed|failures?)\b")),
    ("errors", re.compile(r"(\d+) errors?\b")),
    ("passed", re.compile(r"(\d+) passed\b")),
    ("failed", re.compile(r"^# fail (\d+)", re.M)),
    ("passed", re.compile(r"^# pass (\d+)", re.M)),
    ("failed", re.compile(r"Tests\s+(?:(\d+) failed)")),
)


def parse_counts(output: str) -> dict:
    """pytest, node:test (TAP) and vitest summary counts. Empty when none of them reports any."""
    got: dict[str, int] = {}
    for key, rx in _PATTERNS:
        m = rx.search(output)
        if m and m.group(1) is not None:
            got[key] = max(got.get(key, 0), int(m.group(1)))
    if "errors" in got:
        got["failed"] = got.get("failed", 0) + got.pop("errors")
    return got


def run_one(sandbox: Any, a: dict, worktree: Path) -> AcceptanceResult:
    cwd = policy.resolve_in_worktree(worktree, a.get("cwd") or ".")
    r = sandbox.run(a["argv"], cwd=cwd, env_extra=a.get("env") or {}, timeout_s=float(a.get("timeout_s", 300)))
    clean, n_red = policy.redact_text(r.output)
    digest = "sha256:" + hashlib.sha256(clean.encode()).hexdigest()
    return AcceptanceResult(a["id"], r.rc, r.timed_out, r.seconds, clean[-6000:], digest, parse_counts(clean), n_red)


def run_all(sandbox: Any, acceptance: list[dict], worktree: Path) -> list[AcceptanceResult]:
    return [run_one(sandbox, a, worktree) for a in acceptance]


def failing_metric(results: list[AcceptanceResult]) -> tuple[str, int]:
    """(metric, value): failed-test count when every failing command reports one, else failing-command count."""
    bad = [r for r in results if r.exit_code != 0]
    if bad and all("failed" in r.tests for r in bad):
        return "tests_failed", sum(r.tests["failed"] for r in bad)
    return "commands_failed", len(bad)


def failure_tail(results: list[AcceptanceResult], lines: int = 40) -> str:
    parts = []
    for r in results:
        if r.exit_code != 0:
            head = "TIMED OUT" if r.timed_out else f"exit code {r.exit_code}"
            parts.append(f"[{r.id}] {head}\n" + "\n".join(r.output.strip().splitlines()[-lines:]))
    return "\n\n".join(parts)
