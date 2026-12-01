# Discovery: what exists today (Phase 0)

Date: 2026-12-01. Machine: Apple M5 Max, 36 GB RAM. Read-only; no repo was changed
and no paid API was called. Each claim is marked **measured** (run here today),
**read** (in code or docs, path given) or **recalled** (not checked here).

## 1. Local runtimes and models

### The probe

One session per model: 20 files each hold one integer; the model must call
`read_file` once per file, in order, one call per turn, then answer `SUM=<n>`. Every
tool result is fed back, so the context grows as it does in an agent loop (about
3,400 prompt tokens by the last turn).

- **"Survives 20 calls"** means 20 valid tool calls on 20 distinct files with no
  malformed or invented call. The bar is 20 of 20 because an agent loop that loses
  one call in twenty loses most tasks: at 95% per call, a 30-call task completes 21%
  of the time.
- **The final sum** is reported separately. It tests adding 20 numbers in the head,
  not tool use, so a wrong sum does not fail the session.
- **tok/s** is generation speed only (Ollama `eval_count / eval_duration`,
  llama.cpp `predicted_ms`). It excludes prompt processing and model load.
- One run per model at temperature 0. This is a screen, not a ranking: n = 1.

### Results (measured)

| Runtime | Model | Size | Context window | Tools declared | tok/s | Survives 20 calls | Where it failed |
|---|---|---|---|---|---|---|---|
| Ollama 0.40.11 | `gemma-4-26b-a4b` (Q4_0) | 14 GB | 262,144 | yes | 99 (84 thinking on) | **yes** | Sum wrong with thinking off (844 vs 878), right with thinking on |
| llama.cpp 0.7.0 (`llama-server --jinja`) | same weights | 14 GB | 262,144 | yes | 106 | **yes** | Sum wrong |
| Ollama | `qwen3:1.7b` | 1.4 GB | 40,960 | yes | 182 | **yes** | Sum wrong (512); dropped two values when adding |
| Ollama | `qwen2.5:7b` | 4.7 GB | 32,768 | yes | 78 | no | 22 calls: re-read two files, then summed the duplicates |
| llama.cpp | `qwen2.5:7b` weights | 4.7 GB | 32,768 | yes | 82 | no | Asked for `n21.txt`, a file that does not exist |
| Ollama | `ai-engineer` (Qwen2.5-7B persona) | 4.7 GB | 32,768 (set to 8,192) | yes | 79 | no | Same as `qwen2.5:7b` |
| Ollama | `nemotron3:33b` | 27 GB | 131,072 | yes | 91 | no | Turn 1: called `read_File`, not `read_file`; never recovered |
| Ollama | `deepseek-r1:14b` | 9.0 GB | 131,072 | yes | 40 | no | Never called the tool; answered `SUM=<total>` |
| Ollama | `llama-ai-eng` (Llama-3.2-1B) | 1.3 GB | 131,072 (set to 8,192) | yes | 215 | no | Printed the tool schema as text |
| Ollama | `LFM2.5-1.2B` | 730 MB | 128,000 | yes | 278 | no | One call, then guessed `SUM=12345` |
| `mlx_lm.server` 0.31.2 (mlx 0.31.2) | Qwen3-30B-A3B, gpt-oss-20b, gemma-4-26b | 11 to 16 GB | up to 262,144 | n/a | n/a | **no: server broken** | First request never returns. Server log: `RuntimeError: There is no Stream(gpu, 0) in current thread` in `mlx_lm/generate.py`. Not model-specific |
| QueueLLM (`aerollm_api` 0.1.0-rc.2) | Qwen2.5-7B-Instruct-4bit | 4.0 GB | n/a | no tool API | n/a | **no: excluded** | Deep probe 1 of 5, see below |

What this means:

- **A declared tool flag does not mean working tool use.** Six of nine Ollama models
  declare `tools` and fail the session. The flag cannot drive routing; a measured
  probe has to.
- **Two runtimes work today for tool-calling sessions:** Ollama and the llama.cpp
  server. They behaved the same on the same weights, which is the evidence that one
  provider interface over both is realistic.
- **MLX is unusable through its stock server as installed.** The failure is in the
  server's threading, not in a checkpoint. An upgrade may fix it. Not investigated
  further.
- **No code-specialised model is installed.** The owner has taken model selection:
  he will choose a small code model for the first tier, and QueueLLM will host a
  mid-tier code MoE model. The design treats tiers as slots.

### QueueLLM deep probe (measured)

`arail.deep_probe` from `origin/main`, run against the lab venv, with
`ARAIL_DEEP_STATE_DIR` pointed at a scratch folder so the lab's recorded verdict was
not changed.

- **Result: 1 of 5 calls answered. Exit code 1 (fail).** The bar is 5 of 5 because
  the known failure is "answers the first call in a process and fails the second",
  which is exactly what a multi-turn agent hits.
- Call 1 (33 prompt tokens) answered in 7.6 s. Call 2 (1,933 prompt tokens) failed
  at once, and every later call failed the same way:
  `backend mlx-native failed: apply_pre_block: Qwen2Model::forward (prefill head):
  [rms_norm] (*weight) must have the same size as the last dimension of x but has 1
  elements`.
- Binary: `aerollm_api.abi3.so` sha256 `d62e1e16…7579e`, built 2026-06-28. The probe
  also reports an older shadowed copy of the module in the same venv.
- **Consequence:** QueueLLM is not a candidate backend today. It also has no
  multi-turn or tool-calling API (section 2). The mid-tier slot is reserved for it
  and is gated on a 5 of 5 probe.

## 2. ARAIL's backend abstraction (read)

Paths are in `src/arail/` on `origin/main` unless noted.

- **`ModelRouter` (`router/core.py`) is the chokepoint worth reusing.** Every call
  through it gets the hold gate, an `arail.agent_trace/v1` trace line, cost
  tracking, and the refusal of cloud backends while airgapped.
- **The backends under it cannot run an agent loop as they are**
  (`router/backends.py`):
  - No tool calling anywhere: no `tools` parameter, no `tool_calls` in
    `ModelResponse`.
  - No real multi-turn on local backends. Only `ClaudeBackend` passes `messages`
    through; Ollama, OpenAI-compatible, MLX, llama.cpp and QueueLLM flatten to one
    user string. The backlog already files this (D7, `sprints/BACKLOG.md`).
  - Usage is output tokens only; input tokens are estimated as characters / 4.
- **The lab's OpenAI-compatible endpoint (`portal/openai_compat.py`) must not be
  used for the agent.** It drops `tools` and tool messages and mixes the lab's chat
  persona and knowledge-base text into every prompt.
- **`Provider` in `nucleus/providers/`** is batch generation for distillation. It is
  the only interface that names QueueLLM, and it is not chat-shaped.
- **Egress guard (`egress.py`, `airgap.py`)** patches `requests`, `urllib` and the
  httpx family in-process. It does not see subprocesses. Any shell command an agent
  runs (`curl`, `pip`, `git push`) is outside it. Backlog item D-S4-1 already asks
  for an OS-level boundary for opencode's shell for the same reason.
- **Agents today** (Buddy, SRE, Researcher) make single model calls. None has a
  tool loop. The autoresearch loop measures hand-listed variants and commits wins on
  a branch; it does not plan with a model. Its git discipline (whitelisted files,
  branch per variant, never pushes) is a pattern to copy.
- **opencode is embedded** (`portal/services/opencode.py`) but, on a local model, it
  talks to the endpoint that drops tools. The Homebrew binary on this machine
  (1.14.31) is killed on launch (exit 137), so it could not be exercised.
- **Adding `arailctl dev`:** `arailctl` is bash; add a `case` arm that execs
  `python -m arail.<module>`. Exit codes are additive only (0, 1, 2, 3, 4, 5).
- **No prior proposal** for a coding agent exists in `ROADMAP.md`, the ADRs or the
  backlog.

Verdict: reuse the router chokepoint and the registry; add a messages-plus-tools
path to the Ollama and OpenAI-compatible backends and a pass-through on the router.

## 3. Build the harness or adopt one

Requirements no candidate meets together: per-call model selection by an outer
router, model and token counts per step in machine-readable form, a real offline
switch, non-interactive permissions, and tolerance for weak tool callers.

| Harness | Headless + JSON | Offline | Per-call routing | Main risk |
|---|---|---|---|---|
| opencode (installed, MIT) | `run --format json` | Contested: issues report catalog fetches despite the env switches | no | Binary does not start here; fast churn |
| Pi (MIT, Node) | `-p`, `--mode json`, `--mode rpc` | `--offline` documented | between turns via RPC | No permission system |
| Aider (Apache-2.0) | `--message --yes`, no JSON events | yes | no | Maintenance mode; not a shell loop |
| Codex CLI (Apache-2.0) | `exec --json` | partly | no | Tool calling against Ollama reported broken |
| Claude Code pointed at a local endpoint | yes | no | no | Closed source; its system prompt swamps small models |

Sources were checked live on 2026-12-01 for the offline and headless claims; license
and edit-format details are partly recalled.

**Recommendation: write a thin loop in ARAIL.** The parts no harness provides (the
ledger, the router, the budget, the airgap) are the parts this project exists to
own. Estimated 700 to 900 lines plus tests. The largest standing cost is edit-format
robustness. **Fallback: drive Pi as a subprocess** inside our own sandbox if the
loop passes 1,200 lines or a week before it clears the benchmark.

## 4. 3DEval today (read, `qukaizen-3d-eval`)

- **Invocation:** Node/TypeScript, no build step: `./bin/3d-eval <cmd>`. Exit codes
  0 complete, 1 failure, 2 refusal, 3 determinism drift, 4 incomplete, 5 verdict not
  clean.
- **Receipt:** `runs/<id>/manifest.json`, schema `3d-eval.run/v1`, split into a
  hashed `pinned` block and an unhashed `environment` block.
  `receipt_digest = sha256(canonicalJson(pinned))`. One line per run in
  `runs/ledger.jsonl` (`3d-eval.ledger/v1`).
- **DDaC pinning:** `ddac.pin.json` holds a 40-hex commit, per-file hashes and a
  tree digest; the commit is materialised with `git archive` and re-hashed on every
  use. It never reads the sibling's working tree.
- **It only grades model answers against Worlds.** Nothing evaluates a code change,
  a test run, a lint or a build.
- **What a code-change receipt needs that is missing:** the repo under change with
  base and head commit; a diff hash and file list; each acceptance command with
  argv, exit code and output digest; test counts; one record per iteration with
  model, tier, tokens and cost; the escalation reason; and a suite type whose gold
  is "these commands exit 0".
- **Where it fits:** the `ingest` path already adopts a foreign tool's log and pins
  it by sha256. A code-task receipt is a new additive schema on that pattern. The
  agent writes its own record in ARAIL; 3DEval reads it and writes only into its
  own `runs/`.
- **Collision risks:** `qukaizen/3d-eval-judge-templates-v2` is 105 commits ahead of
  main and touches `src/audit/`; ADR-0006 proposes `3d-eval.recommendation/v1`. The
  frozen cut suite (version 4) and `src/grade/versions.json` must not be touched.

## 5. What `/sprint` and the personas already provide (read)

- **Reuse as-is:** the sprint folder layout, artifact names, the `SPRINT.md` ledger,
  the verdict vocabulary (PASS / WEAK_PASS / BLOCK / FAIL) and the loop-back rules.
- **Builder persona (about 1,100 tokens)** is the worker prompt: it refuses to start
  without a plan, commits atomically, and stops with "Architect feedback required"
  when the plan is wrong. That stop is a ready-made escalation trigger.
- **Architect review and QA verdict logic** are usable as evaluator prompts.
- **Does not transfer:** the visionary (interactive), the designer (site-specific),
  and any persona step that reads whole artifacts. Recent `ARCHITECTURE.md` files
  run 10,000 to 22,000 tokens; a local worker gets excerpts, not the stack.
- **`pactl` is a stretch for the router config.** Its schema has the tier
  vocabulary and validates escalation predicates, but it has no local provider or
  endpoint field, budgets are per organisation per month and must be positive (a
  default of zero is rejected), and nothing evaluates the rules
  (`predicateEvaluator.ts` is imported nowhere). Extending it touches a contract
  DDaC and the site depend on.

## 6. Driving Claude Code headlessly

- **Read from `claude --help` (2.1.333):** `-p/--print`, `--output-format
  json|stream-json`, `--max-budget-usd`, `--model`, `--allowedTools`,
  `--disallowedTools`, `--append-system-prompt`, `--json-schema`, `--bare`.
- **Recalled, not run here** (running it would spend frontier usage): the JSON
  result carries `total_cost_usd`, `usage` (input, output, cache read and write
  tokens), per-model usage, `num_turns` and `session_id`.
- **Metering:** no `ANTHROPIC_API_KEY` is set in this shell, so `claude -p` would
  run on the subscription login. There `total_cost_usd` is an API-price estimate,
  not an invoice; with an API key it is billed spend. The receipt must say which.
- **The Python Agent SDK is not installed.** `claude -p` needs nothing new.
- **`pactl`** already ingests Claude Code transcripts into a metadata-only ledger
  (`costs`, `usage`, `sessions`). It can cross-check the agent's own figures.

## Limits of this discovery

- Model results are one run each; speed was not measured under a long context.
- The MLX failure was read from the server log, not debugged.
- The harness comparison rests on documentation; only opencode was attempted
  locally, and it did not start.
- The headless Claude output fields are recalled and must be confirmed in S2 with
  one owner-approved call.
