#!/usr/bin/env python3
"""20-call multi-turn tool-calling probe for local runtimes (stdlib only).

Task: 20 files each hold one integer. The model must call read_file once per
file, in order, then answer SUM=<n>. Every tool result is fed back, so the
context grows across the session, as it does in a coding agent loop.

Survives = 20 valid, correctly-argued tool calls and the right final sum.
"""
import argparse, json, random, sys, time, urllib.request

TOOLS = [{
    "type": "function",
    "function": {
        "name": "read_file",
        "description": "Read a text file from the workspace and return its contents.",
        "parameters": {
            "type": "object",
            "properties": {"path": {"type": "string", "description": "File name, e.g. n01.txt"}},
            "required": ["path"],
        },
    },
}]
N = 20
SYSTEM = (
    "You are a coding agent working in a workspace. Use the read_file tool to inspect files. "
    "Call exactly one tool per turn. Do not guess file contents."
)
USER = (
    f"The workspace has {N} files named n01.txt through n{N:02d}.txt. Each holds one integer "
    "plus a short comment. Read every file in order with read_file, one call per turn. "
    "After reading all of them, reply with one line: SUM=<total of the integers>."
)


def post(url, body, timeout):
    req = urllib.request.Request(url, json.dumps(body).encode(), {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--api", choices=["ollama", "openai"], required=True)
    ap.add_argument("--base", required=True)
    ap.add_argument("--model", required=True)
    ap.add_argument("--num-ctx", type=int, default=16384)
    ap.add_argument("--timeout", type=int, default=300)
    ap.add_argument("--label", default=""); ap.add_argument("--no-think", action="store_true")
    a = ap.parse_args()

    rng = random.Random(7)
    files = {f"n{i:02d}.txt": rng.randint(10, 99) for i in range(1, N + 1)}
    filler = "# This file is part of the fixture set. The value above is the only number that counts.\n" * 6
    want = sum(files.values())

    msgs = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": USER}]
    res = {"label": a.label or a.model, "api": a.api, "model": a.model, "valid_calls": 0,
           "in_order": True, "turns": 0, "gen_tokens": 0, "gen_seconds": 0.0, "prompt_tokens_last": 0,
           "wall_seconds": 0.0, "load_seconds": None, "final": None, "sum_ok": False, "fail": None}
    seen = []
    t0 = time.time()
    try:
        for turn in range(N + 6):
            res["turns"] = turn + 1
            ts = time.time()
            if a.api == "ollama":
                out = post(a.base + "/api/chat", {"model": a.model, "messages": msgs, "tools": TOOLS,
                                                  "stream": False, **({"think": False} if a.no_think else {}),
                                                  "options": {"num_ctx": a.num_ctx, "temperature": 0}}, a.timeout)
                m = out["message"]
                res["gen_tokens"] += out.get("eval_count", 0)
                res["gen_seconds"] += out.get("eval_duration", 0) / 1e9
                res["prompt_tokens_last"] = out.get("prompt_eval_count", 0)
                if turn == 0:
                    res["load_seconds"] = round(out.get("load_duration", 0) / 1e9, 1)
                calls = m.get("tool_calls") or []
                msgs.append(m)
            else:
                out = post(a.base + "/v1/chat/completions", {"model": a.model, "messages": msgs, "tools": TOOLS,
                                                             "temperature": 0, "max_tokens": 1024}, a.timeout)
                dt = time.time() - ts
                m = out["choices"][0]["message"]
                u = out.get("usage", {})
                tm = out.get("timings") or {}
                res["gen_tokens"] += u.get("completion_tokens", 0)
                # llama-server reports pure generation time; others only wall time (includes prompt eval)
                res["gen_seconds"] += (tm.get("predicted_ms", 0) / 1e3) if tm else dt
                res["prompt_tokens_last"] = u.get("prompt_tokens", 0)
                calls = m.get("tool_calls") or []
                keep = {"role": "assistant", "content": m.get("content") or ""}
                if calls:
                    keep["tool_calls"] = calls
                msgs.append(keep)
            if not calls:
                res["final"] = (m.get("content") or "").strip()[-200:]
                break
            if len(calls) > 1:
                res["fail"] = f"turn {turn+1}: {len(calls)} tool calls in one turn (asked for one)"
            for c in calls:
                fn = c.get("function", {})
                args = fn.get("arguments")
                try:
                    if isinstance(args, str):
                        args = json.loads(args)
                    path = args["path"].split("/")[-1]
                except Exception as e:  # malformed arguments
                    res["fail"] = f"turn {turn+1}: malformed tool arguments: {str(fn)[:120]}"
                    raise StopIteration
                if fn.get("name") != "read_file" or path not in files:
                    content = f"error: no such file {path}"
                    res["fail"] = res["fail"] or f"turn {turn+1}: bad call {fn.get('name')}({path})"
                else:
                    content = f"{files[path]}\n{filler}"
                    res["valid_calls"] += 1
                    seen.append(path)
                tool_msg = {"role": "tool", "content": content}
                if a.api == "openai":
                    tool_msg["tool_call_id"] = c.get("id", "call_0")
                else:
                    tool_msg["tool_name"] = "read_file"
                msgs.append(tool_msg)
        else:
            res["fail"] = res["fail"] or "did not finish within turn cap"
    except StopIteration:
        pass
    except Exception as e:
        res["fail"] = f"turn {res['turns']}: {type(e).__name__}: {str(e)[:160]}"
    res["wall_seconds"] = round(time.time() - t0, 1)
    res["in_order"] = seen == sorted(files)[:len(seen)]
    res["distinct_files"] = len(set(seen))
    res["sum_ok"] = bool(res["final"]) and f"SUM={want}" in res["final"].replace(" ", "")
    res["want_sum"] = want
    res["tok_per_s"] = round(res["gen_tokens"] / res["gen_seconds"], 1) if res["gen_seconds"] else None
    res["gen_seconds"] = round(res["gen_seconds"], 1)
    res["survived_20"] = res["distinct_files"] == N and res["valid_calls"] == N and res["fail"] is None
    print(json.dumps(res))


if __name__ == "__main__":
    main()
