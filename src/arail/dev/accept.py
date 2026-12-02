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
    count_floor: str = ""                         # "ok", "failed", "n/a (exit <rc>)", "not checked (<reason>)", or "" before the floor was applied
    floor_reason: str = ""


_ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
_PYTEST_LINE = re.compile(r"^=*\s*(\d+ [A-Za-z]+(?:, \d+ [A-Za-z]+)*) in \d+(?:\.\d+)?s(?: \(\d+:\d\d:\d\d\))?\s*=*$")
_PYTEST_NONE = re.compile(r"^=*\s*no tests ran in \d+(?:\.\d+)?s")
_WORD = re.compile(r"(\d+) ([A-Za-z]+)")
_TAP = re.compile(r"^(?:# |\u2139 )(pass|fail|cancelled) (\d+)\s*$", re.M)
_VITEST = re.compile(r"^\s*Tests\s+(\d.*)$", re.M)
_JEST = re.compile(r"^Tests:\s+(\d.*)$", re.M)
_MOCHA = re.compile(r"^\s*(\d+) (passing|failing)\b", re.M)


def _pytest(lines: list[str]) -> Optional[dict]:
    for ln in reversed(lines):
        if _PYTEST_NONE.match(ln):
            return {"passed": 0, "failed": 0}
        m = _PYTEST_LINE.match(ln.strip())
        if m:
            c: dict[str, int] = {}
            for n, w in _WORD.findall(m.group(1)):
                c[w] = c.get(w, 0) + int(n)
            return {"passed": c.get("passed", 0), "failed": c.get("failed", 0) + c.get("error", 0) + c.get("errors", 0)}
    return None


def _tap(text: str) -> Optional[dict]:
    """The trailing ``# pass``/``# fail`` block of ``node --test`` (TAP, or the spec reporter's ``\u2139 pass`` form): the last occurrence of each."""
    last: dict[str, int] = {}
    for key, n in _TAP.findall(text):
        last[key] = int(n)
    if "pass" not in last or "fail" not in last:
        return None
    return {"passed": last["pass"], "failed": last["fail"] + last.get("cancelled", 0)}


def _tokens(line: str, words: tuple[str, ...]) -> dict:
    out: dict[str, int] = {}
    for n, w in _WORD.findall(line):
        if w in words:
            out[w] = out.get(w, 0) + int(n)
    return out


def final_summary(output: str) -> dict:
    """``{"passed": n, "failed": n}`` from the runner's own FINAL summary line (pytest, ``node --test``, vitest, jest, mocha), else ``{}``.

    Only that line counts (review R4-B1): never the first match anywhere in the output, so a test name or captured output that looks
    like a summary cannot inflate the count. ``skipped``, ``xfailed``, ``xpassed``, ``deselected``, ``todo`` and ``cancelled`` never count as passed;
    errors and cancelled tests count as failed. unittest and other runners print no line read here: ``{}`` (the count floor is then not checked)."""
    text = _ANSI.sub("", output)
    lines = text.splitlines()
    got = _pytest(lines)
    if got is None:
        got = _tap(text)
    if got is None:
        for rx in (_VITEST, _JEST):
            hits = rx.findall(text)
            if hits:
                t = _tokens(hits[-1], ("passed", "failed"))
                got = {"passed": t.get("passed", 0), "failed": t.get("failed", 0)}
                break
    if got is None:
        hits = _MOCHA.findall(text)
        if hits:
            last: dict[str, int] = {}
            for n, w in hits:
                last[w] = int(n)
            got = {"passed": last.get("passing", 0), "failed": last.get("failing", 0)}
    return got or {}


parse_counts = final_summary


def check_floor(argv: list[str], base: Optional[dict], now: Optional[dict], exit_code: int = 0) -> tuple[str, str]:
    """The count floor for one acceptance command: ``(status, text)``, status ``ok``, ``failed``, ``n/a (exit <rc>)`` or ``not checked (<reason>)``.

    A non-zero exit is ``n/a (exit <rc>)`` with no sentence: the command failed on its own and the floor says nothing (review R5-A3).
    Scope: a recognised test runner whose BASE run printed a summary. Rule: the rerun printed a summary with no failed test and at least as
    many passed tests as base had tests (passed plus failed). Skipped, xfailed and not-run tests are not passed, so they cannot hide a test."""
    if exit_code != 0:
        return f"n/a (exit {exit_code})", ""
    from arail.dev.spec import is_test_runner
    if not is_test_runner(argv):
        return "not checked (not a test runner: the command prints no test count the harness reads)", ""
    if not base:
        return "not checked (the base run printed no summary line this harness reads)", ""
    bp, bf = base.get("passed", 0), base.get("failed", 0)
    total = bp + bf
    had = f"base had {total} tests ({bp} passed, {bf} failed)"
    if not now:
        return "failed", f"the runner printed no test summary; {had}: tests were skipped, xfailed or not run"
    if now.get("failed", 0) != 0 or now.get("passed", 0) < total:
        return "failed", (f"the runner reported {now.get('passed', 0)} passed, {now.get('failed', 0)} failed; {had}: tests were skipped, xfailed or not run")
    return "ok", ""


def apply_floor(acceptance: list[dict], baseline_tests: dict, results: list["AcceptanceResult"]) -> None:
    """Set ``count_floor`` and ``floor_reason`` on each result from the baseline's counts (id to ``tests``)."""
    argv = {a["id"]: a["argv"] for a in acceptance}
    for r in results:
        r.count_floor, r.floor_reason = check_floor(argv.get(r.id, []), baseline_tests.get(r.id), r.tests, r.exit_code)


def accepted(r: "AcceptanceResult") -> bool:
    return r.exit_code == 0 and r.count_floor != "failed"


def all_accepted(results: list["AcceptanceResult"]) -> bool:
    return all(accepted(r) for r in results)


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
    bad = [r for r in results if not accepted(r)]
    if bad and all(r.exit_code != 0 and "failed" in r.tests for r in bad):
        return "tests_failed", sum(r.tests["failed"] for r in bad)
    return "commands_failed", len(bad)


def failure_tail(results: list[AcceptanceResult], lines: int = 40) -> str:
    parts = []
    for r in results:
        if not accepted(r):
            head = "TIMED OUT" if r.timed_out else (f"exit code {r.exit_code}" if r.exit_code != 0 else f"exit code 0 but {r.floor_reason}")
            parts.append(f"[{r.id}] {head}\n" + "\n".join(r.output.strip().splitlines()[-lines:]))
    return "\n\n".join(parts)
