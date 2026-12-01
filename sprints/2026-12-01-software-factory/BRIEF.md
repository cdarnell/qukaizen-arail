# Owner brief (verbatim, 2026-12-01)

You are working in ~/ProJects/qukaizen-arail. Read its CLAUDE.md and the workspace
CLAUDE.md at ~/ProJects/CLAUDE.md first; their gates apply to everything below.

## GOAL

Give QuKaiZen its own local development agent, hosted in ARAIL: something the
owner can hand the kind of coding task he would normally give Claude CLI, and
have it done on local models. It takes a scoped task, writes the code, runs and
tests it, scores the result with 3DEval, debugs, and loops until the task passes
or escalates. Local models do the work by default. Frontier models (Claude Fable
for planning and deep thinking) are an escalation tier. The owner's problem is
that he is the bottleneck: work only moves while he is driving a Claude session.
Queued work should progress unattended, and frontier tokens should be spent only
where they change the outcome.

The backend is not fixed. Any local runtime that serves a capable code model is
a candidate (Ollama, llama.cpp, MLX, QueueLLM, others already installed). Pick
by measurement, behind one provider interface, so backends can be swapped.

## PHASE 0: DISCOVER (read-only, no code changes)

Report what actually exists before designing:

1. Local runtimes and code-capable models installed on this machine: name, size,
   context window, tool-calling support, tokens/sec, and whether each survives a
   20-call multi-turn session. Measure; do not assume. QueueLLM is optional: run
   `./arailctl deep probe` and include it only if it passes.
2. ARAIL's existing backend abstraction and whether a coding agent can reuse it.
3. Whether to build the agent harness or adopt one. Evaluate open-source local
   coding agents that can point at a local OpenAI-compatible endpoint against
   writing a thin loop in ARAIL. Recommend one, with the reason.
4. How 3DEval is invoked today (CLI, receipt format, DDaC commit pinning) and
   what a receipt for a code-change task would need that it lacks.
5. What the /sprint pipeline and personas (visionary, architect, builder, qa)
   already do that the agent should reuse rather than rebuild.
6. How Claude Code can be driven headlessly here (Agent SDK or `claude -p`) and
   how its usage is metered, so escalation cost is measurable.

## PHASE 1: PLAN (run /sprint through think and plan only: VISION.md, ARCHITECTURE.md)

The architecture must cover:

- Two ways in: an interactive command the owner runs in any QuKaiZen repo the
  way he runs Claude CLI, and a queue of task specs for unattended work. Queued
  tasks need acceptance criteria a machine can check (tests, 3DEval suite,
  lint/build).
- Tool surface: the minimum set that makes local development real (read, search,
  edit, run commands, git), each sandboxed, with an allowlist of repos.
- Model router: tiers local-small -> local-code -> frontier, declared as config
  (use pactl if it fits). State the escalation triggers explicitly: N failed
  loop iterations, no measurable progress, task tagged planning/architecture,
  context beyond the local window.
- Agent loop: plan -> edit -> build/test -> 3DEval -> diagnose -> retry, with a
  hard iteration cap and a wall-clock cap per task. Each task runs in its own
  git worktree and branch (qukaizen/<product>-<slug>). The agent never pushes to
  main and never merges; it opens a PR or leaves a branch for the owner.
- Verification: every finished task produces a 3DEval receipt. 3DEval never
  writes into other repos' ledgers. Cross-repo edges are pinned refs or hash
  stamps, never bare relative paths.
- Budget and spend: a per-task and per-day frontier token budget, enforced in
  code, defaulting to zero. Paid API calls are a HARD STOP until the owner gives
  an explicit go. Record tokens and cost per task on the receipt.
- Observability: one ledger line per loop iteration (model, tier, tokens,
  result, why it escalated). Runs must teach: every number comes with what it
  means, why the threshold, and where it failed.
- Safety: no secrets in prompts, the pipeline vault gate stays untouched.
- Out of scope: do not train or distil local models on Claude outputs. The
  teacher question is an open owner decision.
- Frozen names: keep `aerollm` / `AERO_*` / `dac.*` surfaces as they are.

Also produce:

- A first benchmark: 5 to 10 real, already-completed tasks from this workspace's
  git history (small fixes with tests, across at least three repos), replayed
  through the local tier only. The measured local pass rate is the baseline for
  what share of the owner's Claude CLI work a local model can take. Report it
  honestly, including zero, and say which kinds of task passed and which failed.
- A sliced roadmap: S1 = single agent, one local model, one repo, loop plus
  receipt, no frontier. S2 = router and escalation with budget enforcement.
  S3 = multiple agents and unattended queue. Each slice has a win condition and
  disconfirming evidence.
- A list of decisions that belong to the owner, each with your recommendation.

STOP after Phase 1. Commit VISION.md and ARCHITECTURE.md under
sprints/<date>-software-factory/ and wait for the owner's approval before
building S1. Do not spend on any paid API in Phase 0 or 1.

## Owner follow-up, same day

"keep going and don't worry about the model. I'll find a small but powerful codex
model to call and queueLLM will host a mid tier codex moe model."
