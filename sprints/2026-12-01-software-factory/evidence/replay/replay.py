#!/usr/bin/env python3
"""Local-only replay of past fixes. Measurement probe, not product code.

Per task: fresh clone at (parent commit + the fix's tests). The model gets the
original commit message as the task and four tools. Pass = the acceptance command
exits 0 with the test files unmodified, inside the turn and wall-clock caps.
One ledger line per model turn.
"""
import argparse, json, re, subprocess, sys, time, urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = Path("/Users/netsushi/ProJects")
sys.path.insert(0, str(HERE))
import prep  # noqa: E402

LINE_TOOL = {"type": "function", "function": {"name": "replace_lines", "description": "Replace lines start_line..end_line (inclusive, as numbered by read_file) with new_text. Do not include line numbers in new_text. Prefer this over edit_file.",
     "parameters": {"type": "object", "properties": {"path": {"type": "string"}, "start_line": {"type": "integer"}, "end_line": {"type": "integer"}, "new_text": {"type": "string"}}, "required": ["path", "start_line", "end_line", "new_text"]}}}
TOOLS = [
    {"type": "function", "function": {"name": "read_file", "description": "Read a file with line numbers. Returns at most 120 lines per call; use search to find the right lines first.",
     "parameters": {"type": "object", "properties": {"path": {"type": "string"}, "start_line": {"type": "integer"}, "end_line": {"type": "integer"}}, "required": ["path"]}}},
    {"type": "function", "function": {"name": "search", "description": "Search the repo for a fixed string (git grep -n -F). Optional path limits the search.",
     "parameters": {"type": "object", "properties": {"pattern": {"type": "string"}, "path": {"type": "string"}}, "required": ["pattern"]}}},
    {"type": "function", "function": {"name": "edit_file", "description": "Replace one exact occurrence of old_text with new_text in a file. old_text must match the file exactly and be unique.",
     "parameters": {"type": "object", "properties": {"path": {"type": "string"}, "old_text": {"type": "string"}, "new_text": {"type": "string"}}, "required": ["path", "old_text", "new_text"]}}},
    {"type": "function", "function": {"name": "run_tests", "description": "Run the task's acceptance command and return its exit code and the tail of its output.",
     "parameters": {"type": "object", "properties": {}}}},
]
SYSTEM = (
    "You are a software engineer fixing one issue in a git repository. Work only through the tools. "
    "Read the failing test and the relevant source before editing. Make the smallest change that fixes the issue. "
    "Never edit test files. After editing, call run_tests. When run_tests reports exit code 0, reply DONE with no tool call."
)


LINE_EDITS = False
NUDGES = 0


def sh(cmd, cwd, timeout=300):
    try:
        p = subprocess.run(cmd, shell=True, cwd=cwd, capture_output=True, text=True, timeout=timeout)
        return p.returncode, p.stdout + p.stderr
    except subprocess.TimeoutExpired:
        return 124, "timed out"


def safe(d, path):
    p = (d / path).resolve()
    if d.resolve() not in p.parents or "node_modules" in p.parts or ".git" in p.parts:
        raise ValueError("path outside the workspace")
    return p


def do_tool(d, t, name, a):
    if name == "read_file":
        p = safe(d, a["path"])
        lines = p.read_text(errors="replace").splitlines()
        s = max(1, int(a.get("start_line") or 1)); e = min(len(lines), int(a.get("end_line") or s + 119), s + 119)
        body = "\n".join(f"{i}: {lines[i-1]}" for i in range(s, e + 1))
        return f"{a['path']} lines {s}-{e} of {len(lines)}\n{body}"
    if name == "search":
        pat = a["pattern"].replace("'", "'\\''")
        path = (a.get("path") or ".").replace("'", "")
        rc, out = sh(f"git grep -n -F -- '{pat}' -- '{path}' | head -40", d)
        return out[:3000] or "no matches"
    if name == "edit_file":
        if a["path"] in t["tests"]:
            return "refused: test files are read-only"
        p = safe(d, a["path"])
        txt = p.read_text()
        n = txt.count(a["old_text"])
        if n != 1:
            return f"edit failed: old_text matched {n} times (need exactly 1). Re-read the file and copy the text exactly."
        p.write_text(txt.replace(a["old_text"], a["new_text"], 1))
        return "edit applied"
    if name == "replace_lines":
        if a["path"] in t["tests"]:
            return "refused: test files are read-only"
        p = safe(d, a["path"])
        lines = p.read_text().split("\n")
        s, e = int(a["start_line"]), int(a["end_line"])
        if not (1 <= s <= e <= len(lines)):
            return f"edit failed: lines {s}-{e} out of range (file has {len(lines)} lines)"
        lines[s - 1:e] = a["new_text"].rstrip("\n").split("\n")
        p.write_text("\n".join(lines))
        return "edit applied"
    if name == "run_tests":
        rc, out = sh(t["cmd"], d)
        return f"exit code {rc}\n{out[-2500:]}"
    return f"unknown tool {name}"


def run_task(t, model, base, num_ctx, max_turns, max_seconds, think, ledger):
    d = prep.prepare(t)
    rc, msg = sh(f"git log -1 --format=%B {t['sha']}", ROOT / t["repo"])
    user = (f"Task (from the issue tracker):\n{msg.strip()}\n\nThe failing test is in: {', '.join(t['tests'])}\n"
            f"Acceptance command (run_tests runs it): {t['cmd'].split('python -m ')[-1] if 'pytest' in t['cmd'] else t['cmd']}")
    msgs = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}]
    t0 = time.time()
    res = {"task": t["id"], "repo": t["repo"], "model": model, "passed": False, "turns": 0, "edits_ok": 0, "edits_failed": 0,
           "test_runs": 0, "tokens_in": 0, "tokens_out": 0, "stop": None}
    while res["turns"] < max_turns:
        if time.time() - t0 > max_seconds:
            res["stop"] = "wall-clock cap"; break
        body = {"model": model, "messages": msgs, "tools": TOOLS + ([LINE_TOOL] if LINE_EDITS else []), "stream": False, "options": {"num_ctx": num_ctx, "temperature": 0}}
        if think is not None:
            body["think"] = think
        try:
            req = urllib.request.Request(base + "/api/chat", json.dumps(body).encode(), {"Content-Type": "application/json"})
            out = json.loads(urllib.request.urlopen(req, timeout=600).read())
        except Exception as e:
            res["stop"] = f"provider error: {type(e).__name__}: {str(e)[:100]}"; break
        res["turns"] += 1
        m = out["message"]; msgs.append(m)
        pin, pout = out.get("prompt_eval_count", 0), out.get("eval_count", 0)
        res["tokens_in"] += pin; res["tokens_out"] += pout
        calls = m.get("tool_calls") or []
        line = {"task": t["id"], "model": model, "tier": "local", "turn": res["turns"], "prompt_tokens": pin, "output_tokens": pout,
                "tools": [], "result": None}
        if pin > num_ctx * 0.95:
            res["stop"] = "context window full"; line["result"] = res["stop"]; ledger.write(json.dumps(line) + "\n"); break
        if not calls:
            line["result"] = "no tool call: " + (m.get("content") or "")[:80].replace("\n", " ")
            ledger.write(json.dumps(line) + "\n")
            if NUDGES and res.get("nudges", 0) < NUDGES:
                rc_n, out_n = sh(t["cmd"], d)
                if rc_n != 0:
                    res["nudges"] = res.get("nudges", 0) + 1
                    msgs.append({"role": "user", "content": "The acceptance command still exits " + str(rc_n) + ". You have not finished. Continue with a tool call: read the relevant code, edit it, then run_tests.\n" + out_n[-800:]})
                    continue
            res["stop"] = "model stopped"; break
        for c in calls:
            fn = c.get("function", {}); name = fn.get("name"); a = fn.get("arguments") or {}
            try:
                if isinstance(a, str):
                    a = json.loads(a)
                r = do_tool(d, t, name, a)
            except Exception as e:
                r = f"tool error: {type(e).__name__}: {str(e)[:200]}"
            if name in ("edit_file", "replace_lines"):
                if r != "edit applied" and name == "edit_file":
                    line.setdefault("failed_edit_old_text", str(a.get("old_text"))[:160])
                res["edits_ok" if r == "edit applied" else "edits_failed"] += 1
            if name == "run_tests":
                res["test_runs"] += 1
            line["tools"].append({"name": name, "outcome": r[:60].replace("\n", " ")})
            msgs.append({"role": "tool", "tool_name": name, "content": r})
        ledger.write(json.dumps(line) + "\n"); ledger.flush()
    else:
        res["stop"] = "turn cap"
    # Independent final check: acceptance command, and test files untouched.
    rc, out = sh(t["cmd"], d)
    _, diff = sh("git diff --stat HEAD -- " + " ".join(f"'{f}'" for f in t["tests"]), d)
    _, changed = sh("git diff --name-only HEAD", d)
    res["passed"] = rc == 0 and not diff.strip()
    res["final_exit"] = rc
    res["changed_files"] = [f for f in changed.split() if f]
    res["same_files_as_real_fix"] = sorted(res["changed_files"]) == sorted(t["src"])
    _, n = sh("git diff HEAD | grep -cE '^[+-][^+-]'", d)
    res["diff_lines"] = int(n.strip() or 0)
    res["seconds"] = round(time.time() - t0, 1)
    if res["passed"] is False and rc != 0:
        res["fail_tail"] = out[-300:]
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True); ap.add_argument("--base", default="http://127.0.0.1:11434")
    ap.add_argument("--num-ctx", type=int, default=65536); ap.add_argument("--max-turns", type=int, default=30)
    ap.add_argument("--max-seconds", type=int, default=600); ap.add_argument("--think", choices=["on", "off", "default"], default="default")
    ap.add_argument("--line-edits", action="store_true"); ap.add_argument("--nudges", type=int, default=0); ap.add_argument("--tag", default=""); ap.add_argument("ids", nargs="*")
    a = ap.parse_args()
    global LINE_EDITS, NUDGES
    NUDGES = a.nudges
    LINE_EDITS = a.line_edits
    think = {"on": True, "off": False, "default": None}[a.think]
    tag = a.tag or re.sub(r"[^a-z0-9.]+", "-", a.model.lower())
    tasks = [t for t in json.loads((HERE / "tasks.json").read_text()) if not t.get("excluded") and (not a.ids or t["id"] in a.ids)]
    with open(HERE / f"ledger-{tag}.jsonl", "a") as ledger, open(HERE / f"results-{tag}.jsonl", "a") as results:
        for t in tasks:
            r = run_task(t, a.model, a.base, a.num_ctx, a.max_turns, a.max_seconds, think, ledger)
            results.write(json.dumps(r) + "\n"); results.flush()
            print(json.dumps({k: r[k] for k in ("task", "passed", "turns", "edits_ok", "edits_failed", "test_runs", "tokens_in", "tokens_out", "seconds", "stop", "changed_files")}))


if __name__ == "__main__":
    main()
