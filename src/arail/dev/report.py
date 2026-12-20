"""``dev report``: the verdict, each number with its legend, then where it failed."""
from __future__ import annotations

from typing import Optional

from arail.dev.teaching import Nums, legend_lines


def format_report(rec: dict, ledger_lines: list[dict]) -> list[str]:
    n = Nums()
    p, env = rec["pinned"], rec["environment"]
    lim = p["limits"]
    lines = [f"task {p['repo']['branch']}  verdict {p['verdict']}", f"why: {p['verdict_reason']}",
             f"receipt digest: {rec['receipt_digest']}",
             f"base {p['repo']['base_commit'][:12]}  head {(p['repo']['head_commit'] or '')[:12]}  "
             f"files changed: {n('report.files_changed', len(p['repo']['files']))}  cost {n('report.cost_usd', p['budget']['cost_usd'])} USD "
             f"(basis {p['budget']['cost_basis']})"]
    s = p["slots_used"][0]
    lines.append(f"model {s['model']} ({s['backend']}, digest {str(s['model_digest'])[:20]}), tool mode {s['tool_mode']}")
    lines.append(f"turns {n('environment.turns_total', env['turns_total'])} of {n('limits.turns', lim['turns'])}; "
                 f"wall {n('environment.wall_ms', env['wall_ms'])} ms; iterations {len(p['iterations'])} of "
                 f"{n('limits.iterations', lim['iterations'])}; redactions {n('environment.redactions', env['redactions'])}")
    for a in p["acceptance"]:
        lines.append(f"check {a['id']}: base exit {n('acceptance[].baseline_exit', a['baseline_exit'])}, loop exit "
                     f"{n('acceptance[].loop_exit', a['loop_exit'])}, verifier exit {n('acceptance[].verifier_exit', a['verifier_exit'])}"
                     + ("; protection: owner-declared (the owner's own protected: list stands behind this command, not the machine)"
                        if a.get("protection") == "owner-declared" else "")
                     + f"; count_floor: {a.get('count_floor', 'not run')}" + (f" ({a['count_floor_reason']})" if a.get("count_floor_reason") else ""))
    lines.append(f"ignored files removed from the task worktree at hand-back: {n('swept_ignored', p.get('swept_ignored', 0))}")
    if p.get("changed_non_source"):
        lines.append("changed non-source files (tests may read these: check them): " + ", ".join(p["changed_non_source"]))
    for it in p["iterations"]:
        led = next((l for l in ledger_lines if l["iteration"] == it["n"]), None)
        extra = ""
        if led:
            pr = led["progress"]
            t = led["tools"]
            extra = (f"; {pr['metric']} {n('progress.before', pr['before'])} -> {n('progress.after', pr['after'])}; "
                     f"edits ok {n('tools.edit_ok', t['edit_ok'])} refused {n('tools.edit_failed', t['edit_failed'])}")
        lines.append(f"iteration {n('iterations[].n', it['n'])}: turns {n('iterations[].turns', it['turns'])}, tokens in "
                     f"{n('iterations[].tokens_in', it['tokens_in'])} ({it['tokens_in_source']}), out "
                     f"{n('iterations[].tokens_out', it['tokens_out'])}, result {it['result']}{extra}")
    if p["verdict"] != "PASS":
        lines += where_it_failed(rec)
    lines.append("This record is not training data (train_eligible: false). It holds no cloud spend: the model ran locally.")
    return lines + legend_lines(n.used)


def where_it_failed(rec: dict) -> list[str]:
    p, env = rec["pinned"], rec["environment"]
    out = ["", "Where it failed"]
    last = p["iterations"][-1] if p["iterations"] else None
    if last is None:
        out.append(f"  before iteration 1: {p['verdict_reason']}")
    else:
        esc = last.get("escalation")
        out.append(f"  iteration {last['n']}: {last['result']}" + (f"; trigger {esc['trigger']} ({esc['rule']}), threshold {esc['threshold']}, observed {esc['observed']}" if esc else ""))
    bad = [a["id"] for a in p["acceptance"] if a["loop_exit"] not in (0, None) or a["verifier_exit"] not in (0, None)]
    if bad:
        out.append(f"  failing acceptance id: {', '.join(bad)}")
    tail = env.get("failure_tail") or ""
    if tail:
        out.append("  last output lines (redacted):")
        out += ["    " + ln for ln in tail.strip().splitlines()[-20:]]
    return out
