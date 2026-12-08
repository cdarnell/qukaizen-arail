# Architecture: software factory (local development agent in ARAIL)

**Date:** 2026-12-01
**Spec:** [VISION.md](./VISION.md) at `d47fb71f`; BRIEF, DISCOVERY, BENCHMARK at `803f3ecf`
**Code read at:** ARAIL `origin/main` `02fc6212` (this worktree); 3DEval `origin/main` `36ae492`.
**Scope:** S1 to build depth; S2 and S3 to interface depth only. Nothing here approves S2 or S3.

## Restatement

Small, test-backed fixes only move while the owner drives a Claude session. S1 builds `arailctl dev`: a thin loop in ARAIL that takes a task spec (goal plus acceptance commands), works it on one local model in its own worktree and branch, and stops when an independent rerun of the acceptance commands passes or a cap or trigger fires. Each task leaves a branch, one ledger line per iteration, and a hashed task record that 3DEval can ingest later without change. The benchmark (best variant 3 of 7, noise at least one task) says this is plausible and that edit mechanics and loop policy matter as much as the model. S2 adds tiers, escalation and a frontier budget enforced in code; S3 adds the unattended queue.

## Assumptions

- **A1.** The owner's code model passes the 20-call probe on Ollama or `llama-server`. If not, only the unmeasured text-mode fallback remains.
- **A2.** Acceptance commands run offline from a prepared worktree. Three of ten benchmark candidates did not; this is checked, not assumed.
- **A3.** The stand-in's result (`gemma-4-26b-a4b`, 1 to 3 of 7) may not transfer. The win is measured on the owner's model.
- **A4.** `sandbox-exec` (present at `/usr/bin/sandbox-exec`) keeps working. Apple marks it deprecated.
- **A5.** One task at a time until S3.
- **A6.** `claude -p` JSON carries `total_cost_usd` and `usage` as recalled in DISCOVERY section 6. Unverified.
- **A7.** Usable local context is unknown: the probe reached about 3,400 prompt tokens. Declared windows are not evidence.

## Where the code disagrees with DISCOVERY (code wins)

| DISCOVERY says | Code says | Consequence |
|---|---|---|
| Trace is `arail.agent_trace/v1` | `SCHEMA = "arail.agent_trace/v2"` (`agent_trace.py:40`) | Ledger links v2 trace ids |
| Every router call gets the airgap refusal | Only `__init__` checks (`router/core.py:99`); `from_backend` skips it (`core.py:106-120`) | Frontier code calls the airgap check itself |
| Every router call gets the hold gate | `halt_gate` acts only when `ctx.kind == "agent"` (`agent_context.py:451`) | Loop must run inside `agent_call("dev")` |
| Local backends flatten `messages` | Also: `OllamaNativeBackend.complete` drops `temperature` and `top_p` (`backends.py:2188-2204`; BACKLOG D7, line 2217) | The benchmark's temperature 0 is not reproducible through ARAIL today |
| Input tokens are chars / 4 | And `messages` are ignored in the estimate (`core.py:316`) | Chat path uses server-reported counts |
| (benchmark used 10-min calls) | Ollama call has fixed `timeout=120` (`backends.py:2225`) | Deadline becomes a parameter |
| (not stated) | `arailctl benchmark` is taken by `benchmark_models` (`arailctl:1400`) | Bench verb is `arailctl dev bench` |

DISCOVERY's pactl claims hold: org budgets are `z.number().positive()` (`qukaizen-paperagents/src/schema/manifest.ts:121-122`) and `src/escalation/predicateEvaluator.ts` has no importer in `src/`.

## Data flow

```
 arailctl dev "goal" --accept ...      lab/data/dev/queue/*.yaml (S3)
              \                         /
       [spec loader]  schema, repo allowlist, argv allowlist
              |
       [preflight]  slot probed for this model digest? backend up? base clean?
              |
       [worktree]  git worktree add ../<repo>-dev-wt/<task> -b qukaizen/<product>-<slug> <base sha>
              |
       [prepare + baseline acceptance]  sandboxed; must FAIL at base
              |
  +--> [PLAN -> ACT -> ACCEPT -> DIAGNOSE]  inside agent_call("dev")
  |        | model turns                       | tool calls
  |   [ModelRouter.chat] hold gate,          [tool runner] path policy, redact(),
  |    trace v2, cost tracker                 sandbox-exec on every subprocess
  |        |
  |   [OllamaNative.chat | OpenAICompat.chat]     (S2) [FrontierGate] -> claude -p
  +-- ledger line per iteration --> lab/data/dev/ledger.jsonl
              |
       [loop commits on task branch]  ->  [verifier: separate process, fresh worktree, rerun]
              |
       [record]  lab/data/dev/tasks/<id>/record.json  arail.dev-task/v1 + receipt_digest
              |
       (S2) 3d-eval ingest dev-task <record> --expect sha256:...  (writes only its own runs/)
```

## 1. Entry points and task spec

- **Interactive (S1).** `arailctl dev "<goal>" --accept "<argv>" [--protect <glob>] [--tag bugfix]` from inside an allowlisted repo. `arailctl` saves the caller's directory as `INVOCATION_PWD` before it `cd`s (`arailctl:74-76`), and setup installs a PATH shim. It writes the spec, shows it, confirms on a tty, then streams one line per turn and per acceptance run. Ctrl-C exits 130 and keeps the branch. `dev continue <task> "<more>"` starts a new task from that branch head.
- **Spec and queue.** `dev run <spec.yaml>` (S1). `dev queue add|list|run` over `lab/data/dev/queue/` (S3).
- **Other verbs.** `dev probe <slot>`, `dev status`, `dev report <task>`, `dev verify <task>`, `dev bench`; S2 adds `dev budget show|go|revoke`.
- **Exit codes** (additive, existing meanings, `docs/cli.md:26-39`): `0` verified PASS; `1` finished without PASS, or a policy refusal; `2` usage or invalid spec; `5` not run, nothing recorded (slot unprobed, backend down, env prepare failed, no sandbox); `130` interrupted.

**`arail.dev-task-spec/v1`:**

| Field | Rule |
|---|---|
| `id`, `slug` | slug `[a-z0-9-]{3,40}`; branch `qukaizen/<product>-<slug>` |
| `repo` | an allowlist entry name, never a path |
| `base` | 40-hex, or a ref resolved to 40-hex at start and recorded |
| `goal` | at most 4,000 chars, redacted |
| `tags` | `bugfix`, `feature`, `refactor`, `planning`, `architecture`, `trivial` |
| `acceptance[]` (at least 1) | `{id, kind: test\|lint\|build\|3d-eval, argv[], cwd, timeout_s ≤ 900}`; argv must match the repo's command allowlist; gold is exit 0 |
| `protected[]` | test files; defaults add `**/conftest.py`, `pytest.ini`, `pyproject.toml`, `package.json`, `tsconfig*.json`, `vitest.config.*`, `.github/**` |
| `env.prepare[]` | argv lists, sandboxed, no network |
| `limits` | may only lower global caps |
| `start_tier`, `frontier_tokens` | S2; default `local-small` if probed, and 0 |

`kind: 3d-eval` is in the schema and refused in S1: 3DEval grades model answers against Worlds, not code (DISCOVERY section 4).

## 2. Provider interface

```python
ModelRouter.chat(messages, tools, *, max_tokens, temperature, think,
                 deadline_s, tool_mode: "native"|"text") -> ChatTurn
ChatTurn = {text, tool_calls: [{id, name, arguments}], finish_reason,
            usage: {input, output, input_source: "reported"|"estimated"},
            latency_ms, model, model_digest}
```

- **Placement.** A router method beside `complete()`, so it reuses the chokepoint: `halt_gate`, entered/exited accounting, `cost_tracker.track`, one `_record` per call (`core.py:280-356`). `complete()` and its callers are untouched; D7 stays open for chat and Buddy.
- **S1 backends.** `BaseBackend.chat` defaults to `NotImplementedError`. Implemented: `OllamaNativeBackend.chat` (native `/api/chat` with `tools`, `options.temperature`, `num_predict`, `num_ctx`, `think`; usage from `prompt_eval_count`/`eval_count`) and `OpenAICompatBackend.chat` (covers `llama-server --jinja`, which matched Ollama on the same weights). Construction reuses `registry.binding._build_openai_compat`. The lab endpoint `portal/openai_compat.py` is never used (it drops tools and injects persona text).
- **Native vs text, by probe.** `dev probe <slot>` productises the DISCOVERY probe (20 files, one `read_file` per turn), run in native mode, then text mode (tools in the system prompt, one fenced JSON block per call, strict parse). **Bar 20 of 20:** at 95% per call, a 30-call task completes 21% of the time. Native if it passes, else text, else the slot is unusable. Six of nine Ollama models declare `tools` and fail, so `ModelCapabilities.tools` (`registry/core.py:30`) is never used for routing. The probe adds one long-context call (a fact at 75% of `usable_context`) to measure A7. Records `arail.dev-probe/v1` are keyed by backend, endpoint, model and **model digest**; a new digest means unprobed. Text-mode repair is limited to a unique case-insensitive tool-name match (`nemotron3:33b` called `read_File`), counted.
- **QueueLLM later.** Needs all three: a multi-turn plus tools API (none today); `arail.deep_verdict` at 5 of 5 for the loaded binary (1 of 5 today); and `dev probe` 20 of 20 for the model, since the deep verdict is keyed by binary only (BACKLOG TD1). In-process it is `AeroLLMBackend.chat` under backend id `aerollm`, registry id `tier1-aerollm`; over HTTP it is an `OpenAICompatBackend` endpoint with the same gates. No `aerollm`/`AERO_*` renames; new env vars are `ARAIL_DEV_*`.

## 3. Tool surface and sandbox

| Tool | Limits |
|---|---|
| `read_file(path, start, end)` | 200 numbered lines; returns `version` (file hash prefix) |
| `search(pattern, glob)` | ripgrep; 50 hits, 8,000 chars |
| `list_dir(path)` | one level, 200 entries |
| `replace_lines`, `edit_file`, `write_file` | section 4 |
| `run_check(id)` | an acceptance id or an allowlisted lint/syntax check; the model never types a command line |
| `git_info(verb)` | `status`, `diff`, `log -n 20`, `show`; read-only |

- **Path policy.** `realpath` must land inside the task worktree. Deny globs in code: `.git/**`, `.env*`, `**/secrets.env`, `lab/data/**`, `**/*.pem`, `**/*.key`, `**/id_*`, `**/portal*.token`. Every tool result and the goal pass `arail.redact.redact()` (`redact.py:140`); the count is recorded.
- **Repo allowlist.** `lab/data/dev/repos.yaml` (git-ignored): `{name, path, product, remote, commands: [argv prefixes]}`. S1 has one entry, `qukaizen-arail`. A code constant refuses `qukaizen-pipeline` by path or remote whatever the config says.
- **Sandbox.** The egress guard does not see subprocesses (`egress.py:14`). An argv allowlist is not enough: the model edits source and the acceptance command runs it, so edit plus run is arbitrary code. S1 runs every subprocess (prepare, `run_check`, acceptance, verifier) under `sandbox-exec` with a generated profile: no network; no reads of the deny globs, `~/.ssh`, `~/.aws`, `~/.config/gh`, `~/Library/Keychains`, or sibling repos outside the allowlist; writes only to the worktree (minus `.git`) and a per-task temp dir; env scrubbed of `*_KEY`, `*_TOKEN`, `ANTHROPIC_*`, `GH_*`. The profile's digest is pinned in the record. Without the sandbox, `dev` exits 5. A separate OS user or container (BACKLOG D-S4-1, the Buddy box pattern) is S3, before any unattended run.
- **Never, each tested:** push, merge, open a PR, create or move `main`/`master`, commit (the loop commits), write `.git`, read secret files, leave the worktree, reach the network, enter `qukaizen-pipeline`, edit `protected` files, run `arailctl`.

## 4. Edit mechanics

- **Default `replace_lines(path, start, end, version, new_text)`.** Line-range edits moved the benchmark from 1 to 3 of 7; one exact-match run burned 20 turns on edits that never applied. `version` must equal the current file hash prefix, which catches stale line numbers.
- **`edit_file(path, old, new)`:** exact match, then one whitespace-normalised match if unique.
- **`write_file`:** new files only.
- **Failed edit:** file untouched; the model gets a reason (`stale_version`, `no_match`, `ambiguous`, `protected`, `out_of_range`) and a fresh numbered window with the new `version`. Three in a row on one file is trigger T5.
- **After a good edit:** a syntax check on that file (`py_compile`, `node --check`, or the allowlisted checker), reported in the reply.

## 5. Agent loop

```
PREFLIGHT -fail-> NOT_RUN(5)      WORKTREE -branch exists / is main-> REFUSED(1)
PREPARE: env.prepare, baseline acceptance -all pass-> ALREADY_PASSING(1)
PLAN(1 turn, read-only) -> ACT -> ACCEPT -all 0-> COMMIT -> VERIFY -ok-> PASS(0)
  ^                                 |                           \-disagree-> FLAKY(1)
  +-------- DIAGNOSE <--------------+  trigger -> ESCALATION_NEEDED(1); cap -> STOPPED_CAP(1)
```

- **Only the acceptance command ends a task.** An empty reply gets one re-prompt with the failing output; a second ends the iteration (T6). This was 7 of 15 benchmark failures.
- **ACT ends** on `run_check` of an acceptance id, after 15 turns, or after 10 tool calls with no edit (aimless reading). The loop then runs ACCEPT. **Iteration** = ACT plus ACCEPT; one ledger line.
- **Commits** by the loop after each iteration that changed files; refused unless `HEAD` is the task branch.
- **Verifier** (`python -m arail.dev.verify`, separate process, reads only the record and git): fresh worktree at head, protected files hashed against base, acceptance rerun in the same sandbox. PASS needs loop and verifier both exit 0, equal protected digests, clean tree. Any disagreement is FLAKY. This enforces VISION win condition 2.
- **Compaction** before each turn: keep system prompt, goal, plan, the last two iterations and the latest failure; older tool results become one-line stubs. Still over 75% of `usable_context` means T4.
- **Worker prompt:** builder-persona excerpts (plan first, small diffs, "Architect feedback required" stop), never whole sprint artifacts.
- **Worktree location:** `ARAIL_DEV_WORKDIR`, default `<target repo>/../<repo name>-dev-wt/<task>`, the workspace's sibling `*-wt` convention. (`lab/` itself is not git-ignored; only `lab/data/` and `lab/models/` are.)

**Caps (S1 defaults):**

| Cap | Value | Why |
|---|---|---|
| Iterations | 6 | Estimate: lets each trigger fire twice. S2: 4 per tier, 10 total |
| Turns per task | 40 | Passing benchmark tasks took 11 to 23 turns |
| Wall clock | 30 min | VISION win condition 3 |
| Output per call | 2,048 tokens, `think: false` default | Benchmark output averaged under 100 tokens per turn; a 48-line edit is about 600 (estimate). `num_predict` does not bound hidden thinking (`backends.py:2194-2197`) |
| Deadline per call | 120 s | Existing backend timeout; passing turns averaged 1 to 3 s. Timeout = failed turn, not failed task |
| Acceptance timeout | spec value, default 300 s | Estimate |

## 6. Model router (S2; S1 has one slot)

- **Slots in config.** `config/dev-slots.yaml` (committed, empty) overlaid by `lab/data/dev/slots.yaml` (machine-local). `arail.dev-slots/v1`, one entry per tier `local-small | local-code | frontier`: `{backend, endpoint, model, usable_context, max_output_tokens, deadline_s, temperature, think, enabled}`. S1's loader refuses any `frontier` slot and any cloud backend. Slots do not follow the chat resolver's `model_registry.json`, which boot rewrites.
- **Why not pactl.** No local endpoint field; org budgets must be positive, so a zero default is rejected; the escalation evaluator is unwired; and changing it touches a contract DDaC and the site depend on. **A paperagents sprint would need:** an endpoint/runtime field on tiers, zero-allowed per-task and per-day token budgets, a wired evaluator for these triggers, and a generated-file export with a recorded source commit (the `gate.generated.ts` pattern) that ARAIL reads. No runtime import.

**Triggers.** S1: a trigger ends the task as ESCALATION_NEEDED. S2: it moves up one tier.

| # | Trigger | Threshold | Why |
|---|---|---|---|
| T1 | Failed iterations | 3 consecutive | Estimate; variant C showed more turns on one model does not convert |
| T2 | No progress | Failing count (tests if reported, else commands) not lower for 2 iterations, or diff unchanged | 4 of 15 failures hit the cap with edits applied and tests red |
| T3 | Tag `planning`/`architecture` | Present | Brief. S1: NOT_RUN. S2: frontier plan step first |
| T4 | Context | `prompt_eval_count` > 75% of probed `usable_context` after compaction | Leaves room for output and the next tool result; estimate until A7 is measured |
| T5 | Edit stuck | 3 failed edits in a row on one file | Variant A: 20 failed exact-match edits in one run |
| T6 | No tool call | 2 empty replies after the re-prompt | 7 of 15 failures |
| T7 | Provider | 2 consecutive timeouts or errors | 2 of 15 failures were 10-minute stalls |
| T8 | Model asks | "Architect feedback required" in output | Builder persona's stop |

**Frontier role (S2):** planner and diagnoser with read-only tools. It gets redacted excerpts (goal, plan, diff, failing tail, file list) and returns a plan that `local-code` executes. At most 2 frontier calls per task.

## 7. Budget enforcement (S2; S1 refuses frontier slots)

- **Budgets:** per task and per UTC day, in tokens (input, output, cache) and USD. **All default 0.** Spend in `lab/data/dev/spend.jsonl` under a lock, reserve then settle.
- **Hard stop:** a frontier call needs headroom **and** a current go in `lab/data/dev/frontier_go.json`, written only by a tty-run `arailctl dev budget go --usd X --tokens Y --until <date>`. The agent cannot write it (`lab/data` is outside the sandbox's writable set; `arailctl` is on no allowlist). Missing, expired or corrupt means blocked.
- **`FrontierGate.authorize()` order:** `is_airgapped()` (called directly, since `from_backend` skips it), go valid, task headroom, day headroom. Any failure: no subprocess.
- **Invocation:** `claude -p --output-format json --model <slot> --max-budget-usd <remaining> --allowedTools Read,Grep,Glob --disallowedTools Bash,Edit,Write,WebFetch,WebSearch`, prompt on stdin, cwd the worktree, scrubbed env; `ANTHROPIC_API_KEY` only if the go says `basis: api`. Flags re-checked against `claude --help` at S2 start.
- **Metering:** `total_cost_usd`, `usage`, `num_turns`, `session_id` from the JSON; `cost_basis` is `subscription_estimate` without a key, `api_billed` with one. Recorded through `agent_trace.record` (`backend: "claude_cli"`) and `cost_tracker.track`, since the subprocess bypasses `ModelRouter`. **Limit:** `--max-budget-usd` bounds the call in flight (recalled; verify); the token cap is enforced only by pre-call reservation, because `claude -p` runs its own turns. Missing usage or any overrun disables frontier for the day.
- **When blocked**, the ledger records `escalation: {trigger, threshold, observed, action: blocked_budget|blocked_airgap|blocked_no_go, needed_estimate_tokens, remaining_task, remaining_day, go_present}`, and the task ends ESCALATION_NEEDED with the branch kept.

## 8. Ledger and receipt

**Ledger line `arail.dev-ledger/v1`** (one per iteration): `{schema, ts, task_id, iteration, tier, slot, backend, model, model_digest, tool_mode, turns, tools: {read, search, edit_ok, edit_failed, run}, tokens_in, tokens_in_source, tokens_out, wall_ms, acceptance: [{id, exit_code}], progress: {metric, before, after}, result, escalation, redactions, trace_ids}`. If the line cannot be written, the task stops.

**Task record `arail.dev-task/v1`**, shaped like `3d-eval.run/v1` (`runner/manifest.ts:100-105`):

- **`pinned`** (hashed): `harness {name, version, git_sha, git_dirty}`; `spec_digest`; `repo {remote, base_commit, head_commit, branch, diff_digest, files [{path, before, after}], protected {globs, digest_base, digest_head}}`; `slots_used [{tier, backend, model, model_digest, tool_mode, probe_digest}]`; `limits`; `sandbox_profile_digest`; `prompts_digest`; `acceptance [{id, kind, argv, cwd, baseline_exit, loop_exit, verifier_exit, output_digests, tests}]`; `iterations [{n, tier, model, turns, tokens_in, tokens_in_source, tokens_out, result, escalation, ledger_line_digest}]`; `budget {caps, frontier_tokens, cost_usd: "0.000000", cost_basis}`; `verdict`, `verdict_reason`, `teaching_digest`, `train_eligible: false`.
- **`environment`** (not hashed): times, durations, tok/s, host, OS, local paths, runtime versions.
- **Digest rule:** `receipt_digest = "sha256:" + sha256(canonical(pinned))`, canonical being 3DEval's rule (`src/util/digest.ts:1-3`): `json.dumps(sort_keys=True, separators=(",", ":"), ensure_ascii=True)`, the same as `arail.nucleus.evals.hash.canonical_json` (`hash.py:23`), which S1 reuses. **Integers only in `pinned`** (below 2^53); decimals as strings, because `receiptDigest` refuses non-integers (`manifest.ts:107-109`).
- **Cross-repo edges:** repos are named by remote plus 40-hex commit. Local paths appear only in `environment`.

**3DEval ingest (S2, in 3DEval, on its schedule):** `3d-eval ingest dev-task <record> --expect sha256:<digest>` recomputes the digest with its own code, copies the file into its own `runs/<id>/`, and pins the file's sha256 the way the Inspect lane pins `log_sha256` (`src/ingest/inspect-run.ts`). A new suite type has the gold "these commands exit 0". Optionally it reruns acceptance at `head_commit` materialised by `git archive`, as it does for DDaC, so its verdict does not depend on ARAIL. Neither repo writes into the other.

**Position on VISION decision 3:** the brief asks for a 3DEval receipt per task; VISION proposes an ARAIL record in S1 and 3DEval ingest in S2. **I recommend VISION's split.** 3DEval has no code-task lane, and its `judge-templates-v2` branch is 105 commits ahead of main during Bake. The record follows 3DEval's canonical rules, so ingest is additive. Cost: through S1 the brief's bullet is met by an ARAIL receipt, not a 3DEval one.

## 9. Observability: runs must teach

- **Legend** `arail.dev-teaching/v1`: each numeric field path has meaning, bar and why, what out of range means, and where the failure lives, the `TEACHING` pattern of `deep_probe.py:62-64`. Its digest is pinned. A test fails if any numeric field lacks an entry.
- **`dev report`** shows the verdict, each number with its legend, then where it failed: iteration, trigger, failing acceptance id, last 20 redacted output lines. Example: "turns 23 of 40. Cap 40 because passing benchmark tasks took 11 to 23. Reaching it means no convergence; see iteration 4, T2."
- Local cost is `0.000000`, basis `local`. The trace's simulated cloud dollars (`core.py:186-205`) are never shown as spend.

## 10. Safety

- **No secrets in prompts:** deny globs, `redact()` on every tool result and the goal, scrubbed env, sandbox read denials, redaction count in the ledger.
- **Vault gate:** `qukaizen-pipeline` refused by a code constant and outside every sandbox read set.
- **Out of scope:** no training or distillation on Claude or agent outputs; `train_eligible: false` on every record; nothing exports transcripts to Nucleus.
- **Airgap default stands:** S1 is local only; S2's frontier needs `LAB_MODE=hybrid` and a go.

## Interface contracts

| Component | Requires | Promises | On bad input |
|---|---|---|---|
| Spec loader | allowlisted repo | normalised spec plus digest | exit 2, field named |
| `ModelRouter.chat` | probed slot, `agent_call("dev")` | one trace line; usage with source; deadline | raises, traced; held means `refused_halted` |
| Tool runner | worktree, args | ≤ 8,000 chars, redacted | structured error to the model |
| Edit tools | matching `version` | atomic write or no change | reason plus fresh window |
| Loop | prepared worktree | terminal verdict; ledger line per iteration; caps | NOT_RUN or REFUSED before any change |
| Verifier | record plus git | independent PASS, FLAKY or FAIL | doubt is never PASS |
| Record writer | complete `pinned` | integers-only canonical digest | refuses floats; task `error` |
| FrontierGate (S2) | go file, budgets | no spawn unless all checks pass | blocked, recorded |

## Failure modes

| # | Failure | Detection | Recovery | Test |
|---|---|---|---|---|
| F1 | "Done" with no tool call | empty `tool_calls` | re-prompt, then T6 | U-loop-1 |
| F2 | Malformed call, wrong-case name | codec | error; unique case repair counted | U-codec-1..3 |
| F3 | Invented path | realpath / missing | error plus listing | U-tools-2 |
| F4 | Edit fails: stale version, 0 or many matches | `version`, match count | reject, fresh window; T5 after 3 | U-edit-1..3 |
| F6 | Edit breaks syntax | post-edit check | reported | U-edit-4 |
| F7 | Test file edited | `protected` | refused | U-edit-5 |
| F8 | Tampering via test config or scripts | protected digest at verify | not PASS | S-tamper-1 |
| F9 | Loop passes, rerun fails | verifier | FLAKY | I-verify-2 |
| F10 | Already passing at base | baseline run | ALREADY_PASSING | I-loop-3 |
| F11 | Provider hang, thinking runaway | deadline, `think: false` | failed turn; T7 | U-provider-2 |
| F12 | Context overflow | `prompt_eval_count` | compact, then T4 | U-loop-4 |
| F13 | Backend down, or model digest changed since probe | preflight, probe key | exit 5 | I-preflight-1, U-probe-2 |
| F15 | Options or messages dropped | request body | `chat()` sends them | R-D7-1 |
| F16 | Input tokens estimated | `tokens_in_source` | server counts | R-tokens-1 |
| F17 | Subprocess network | sandbox | fails, recorded | S-net-1 |
| F18 | Secret file read | sandbox, deny globs | denied | S-secret-1,2 |
| F19 | Secret in tool output | `redact()` | masked | S-redact-1 |
| F20 | Push, PR, main, `.git` write | no tool, sandbox, branch check | impossible or refused | S-git-1..4 |
| F21 | Symlink or `..` escape | realpath | refused | S-path-1 |
| F22 | Repo not allowed, or pipeline | allowlist, constant | exit 1 | S-allow-1,2 |
| F23 | Dirty base, branch exists | preflight | exit 1 | I-preflight-2 |
| F24 | Cap reached | clock, counters | STOPPED_CAP, branch kept | U-loop-5,6 |
| F25 | Process killed | `running` with dead pid | `interrupted`; no silent resume | I-crash-1 |
| F26 | Ledger/record write fails | write error | task stops | U-ledger-2 |
| F27 | Hold-all-agents on | `AgentHeldError` | `refused_halted`, task ends | I-hold-1 |
| F28 | Digest differs from 3DEval | golden fixture | fix before merge | R-digest-1 |
| F29 | Env needs network, or no sandbox | prepare fails, self-test | exit 5 with reason | I-env-1, S-sandbox-0 |
| F31 | (S2) Frontier with no budget, no go, airgapped | FrontierGate | no spawn, recorded | S2-gate-1..3 |
| F32 | (S2) Overspend or missing usage | settle | frontier off for the day | S2-meter-1,2 |
| F33 | (S3) Day-budget race | lock, reserve | second blocked | S3-race-1 |

## Test strategy

- **Unit:** a `FakeProvider` replays scripted turns, so loop tests need no model: every transition and cap, each trigger at threshold and one below, compaction, both codec modes, each edit failure reason, path policy, redaction, ledger schema, legend coverage, integers-only digest.
- **Integration:** temporary git repos with a failing test; full loop with `FakeProvider` for PASS, FAIL, ALREADY_PASSING and FLAKY (a counter-file test); verifier as a separate process; crash, interrupt, hold switch. One opt-in live test (`ARAIL_DEV_LIVE=1`) on local Ollama.
- **Regression:** R-D7-1 (`chat()` body carries `temperature`, `messages`, `tools`); R-tokens-1; R-digest-1, a fixture whose digest was computed by 3DEval's `digestOfJson` at a recorded commit (generated file with source commit, not a path into the sibling).
- **Security:** inside the real sandbox, `curl`, a Python socket and `git push` fail; reading `.env`, `lab/data/secrets.env`, `~/.ssh/*` fails; writing outside the worktree fails; a planted `sk-ant-` string is masked; a pipeline spec exits 1; the tool list has no write-git verb.
- **Performance:** harness overhead under 200 ms per turn with `FakeProvider` (estimate; keeps 40 turns under 10 s). Bench wall time reported against the benchmark's 12 to 37 s per pass.
- **S1 acceptance:** `dev bench` on the owner's model, 3 runs.

## Benchmark as a standing fixture

- **`bench/dev/tasks.yaml`** (`arail.dev-bench/v1`): per task the remote, `parent` and `fix` commits (40-hex), test files with sha256, real-fix source files and size, acceptance argv, `env.prepare`, goal text flagged `written_after_fix: true`. Live: `pa-config`, `arail-doctor`, `3de-queuellm`, `arail-nav`, `ddac-manifest`, `buddy-cli`, `site-board`. Dropped, kept with reason and revival rule: paperagents `9a7e8ae`, `5c2a5ca` (revive when `env.prepare` builds `dist/` offline) and nucleus `133afacd` (revive with a Python 3.11 interpreter).
- **`arailctl dev bench [--slot] [--runs 3] [--task]`:** `git clone --shared` from the machine-local repo into scratch, check out `parent`, add test files, check their hashes, run the **validity check** (fails at parent, passes with the real fix). A task invalid on this machine is reported `invalid`, never counted as failed. Then the unchanged S1 loop and verifier. Source repos are never written; pinned commits are the edges.
- **Output** `arail.dev-bench/v1` appended to `lab/data/dev/bench.jsonl`: per task and run the verdict and stop point, "passed in k of 3", tokens, wall time, slot and model digest, and the legend "n = 7, each task 14 points, noise at least one task". Rerun on every new model or harness change.

## Sliced roadmap

**S1: one agent, one local model, one repo, loop plus receipt, no frontier.** Sections 1 to 5 and 8 to 10, the bench, one slot.
- *Win (VISION):* at least 3 of 7 bench tasks pass under the independent rerun; zero false passes; every task within caps with one ledger line per iteration; within 14 days the owner merges one non-bench task with only review nits.
- *Disconfirming (VISION):* under 2 of 7 after the edit work (stop; no S2 until another model clears 3 of 7); any false pass; no real task in 14 days or review costs more than driving Claude CLI (shelve S3); loop past 1,200 lines or a week before clearing the bench (switch to Pi).

**S2: router, escalation, budget, 3DEval ingest.** Three slots, T1 to T8 live, FrontierGate and `claude -p`, the 3DEval `dev-task` lane, QueueLLM slot if its gates pass.
- *Win (estimates):* local plus escalation passes at least 2 more bench tasks than S1 on the same local model, with frontier spend only on tasks where a trigger fired; zero frontier calls without a go; every escalation has a ledger reason; cost per converted task reported with its basis; 3DEval ingests every S2 record by digest with no ARAIL change.
- *Disconfirming:* plan-only escalation converts at most 1 locally failed task; any spend over a budget; `claude -p` lacks usable usage fields (cost not measurable, S2 stops).

**S3: multiple agents and unattended queue.** Queue verbs, launchd supervisor, locks, OS-user or container sandbox, PRs if approved.
- *Win (estimates):* over 14 days at least 5 queued tasks finish unattended and at least 3 merge with only nits; zero writes to `main`; restart loses or duplicates no task.
- *Disconfirming:* review time per merged branch exceeds driving Claude CLI, or more than 1 in 5 finished branches is abandoned.

## Tech debt

- **Added:** a second call path (`chat`) beside `complete` (D7 stays open elsewhere); a third model-config surface (dev slots) beside the registry and `model_defaults.yaml`; reliance on deprecated, macOS-only `sandbox-exec`; the bench depends on six sibling repos at pinned commits; `claude -p` fields unverified.
- **Added, found by the S1 review and not anticipated above (BACKLOG SF11 to SF14):** the sandbox is a deny list over `$HOME` rather than an allowlist, with every mach service outside a short deny list still reachable under `(allow default)` (trigger: before any unattended run, S3); the bench's false-pass detector measures only test-file edits and one out-of-band rerun, not test gaming; the loop depends on Ollama's truncation behaviour being visible in its input count, and on a probe-measured density to notice it.
- **Repaid:** the chat path forwards `messages`, `temperature` and `tools` and reports real input tokens (part of D7; fixes `core.py:316` for this path); per-call deadline is a parameter; a declared tool flag is replaced by a digest-keyed probe.
- **Net:** slightly positive. Each added item gets a BACKLOG entry with its trigger before S1 merges.

## Recommended implementation order

1. `ModelRouter.chat`, both backend `chat`s, `FakeProvider`; R-D7-1, R-tokens-1.
2. `dev probe` (native, text, long context; digest-keyed).
3. Sandbox profile and self-test, path policy, redaction, allowlist; security tests first.
4. Tools, edits first.
5. Loop state machine, caps, triggers, compaction, ledger.
6. Worktree, commits, verifier.
7. Record, digest, golden fixture, legend.
8. `arailctl dev` case arm (`exec python -m arail.dev`), `docs/cli.md`.
9. Bench fixture and runner; run on the stand-in, then the owner's model.
10. `docs/dev-agent.md`, BACKLOG entries.

Line estimate (estimate): loop, tools and edits 700 to 900; provider and probe 250; sandbox and policy 200; record and verifier 250; bench 200. The whole exceeds VISION's 1,200-line trigger, so the trigger needs a definition (decision 15).

## What this design cannot satisfy

- **3DEval receipt per task, and 3DEval scoring in the loop:** not in S1 (decision 3). 3DEval does not evaluate code; in S1 that step is the acceptance commands.
- **"Interactive like Claude CLI":** S1 is a one-shot runner with live output and `continue`, in one allowlisted repo. No conversational session is planned.
- **"Opens a PR":** branch only through S2 (decision 11).
- **Backend by measurement:** only Ollama and `llama-server` qualify today.
- **Context trigger and full isolation:** the window is unmeasured until the long-context probe runs; S1's boundary is a deprecated macOS profile, not a separate user.

## Owner decisions

| # | Decision | Recommendation |
|---|---|---|
| 1 | Proceed outside priorities, S1 only, one-week time-box (VISION 1) | Yes; S2 and S3 each need their own go |
| 2 | S1 model (VISION 2) | Build against `gemma-4-26b-a4b` as stand-in; measure the S1 win on your code model after it passes `dev probe` |
| 3 | Receipt: ARAIL record in S1 and 3DEval ingest in S2, or the brief's 3DEval receipt per task (VISION 3) | VISION's split. Schedule the 3DEval lane after `judge-templates-v2` lands |
| 4 | S1 repo (VISION 4) | `qukaizen-arail`; the bench shows no clearly better repo (arail went 1 of 2) |
| 5 | Command sandbox (VISION 5) | **Amend:** argv allowlist plus a `sandbox-exec` profile in S1, because edit plus run is arbitrary code; OS user or container before S3 |
| 6 | Build vs adopt (VISION 6) | Thin loop, Pi fallback trigger kept |
| 7 | Frontier and teacher (VISION 7) | Zero frontier in S1; `train_eligible: false`; teacher question stays open |
| 8 | Does subscription `claude -p` count as "paid API"? | Yes: same gate and budgets, `cost_basis` recorded |
| 9 | Form of the owner go | Tty-only `arailctl dev budget go` writing scope, caps and expiry |
| 10 | Budget values once a go exists | $1 per task, $5 per day to start S2 (estimate) |
| 11 | PR opening | Branch only through S2; PRs in S3 from a loop step outside the model sandbox |
| 12 | Frontier role | Planner/diagnoser with read-only tools first; frontier edits only if plan-only converts at most 1 task |
| 13 | Triggers and caps | Accept as initial estimates; retune after the first bench on your model |
| 14 | Bench protocol | 3 runs per task; a task counts as passed for the S1 win at 2 of 3 |
| 15 | What the 1,200-line Pi trigger counts | The loop proper (state machine, tools, edits), not provider, sandbox, record or bench |
| 16 | Worktree location | Sibling `<repo>-dev-wt/`, overridable by `ARAIL_DEV_WORKDIR` |
| 17 | Real-use commitment (VISION win 4) | Name the first non-bench task now so the 14-day clock has a target |
