# Build log: software factory S1 (`arailctl dev`)

**Architecture:** [ARCHITECTURE.md](./ARCHITECTURE.md), plan gate passed at `f763c684`
**Started:** 2026-12-01
**Scope:** S1 only (ARCHITECTURE "Sliced roadmap": sections 1 to 5 and 8 to 10, the bench, one slot).
**Stand-in model:** `gemma-4-26b-a4b` on local Ollama. No frontier slot, no paid API, no provider key.

## Plan

New code lives in a new package `src/arail/dev/`; the only edits to existing files are the router
chat path (`router/backends.py`, `router/core.py`), the `dev` case arm in `arailctl`, `docs/cli.md`
and `sprints/BACKLOG.md`. Tests go under `tests/dev/` and `tests/router/`.

| # | Impl. step | Files | Change | Test (written first for the risky ones) |
|---|---|---|---|---|
| 1 | order 1 | `router/backends.py`, `router/core.py`, `tests/router/test_chat_path.py` | `ChatTurn`, `BaseBackend.chat`, `OllamaNativeBackend.chat`, `OpenAICompatBackend.chat`, `ModelRouter.chat` (hold gate, airgap check, trace, cost) | R-D7-1, R-tokens-1, F11, F27 |
| 2 | order 1 | `dev/provider.py`, `dev/slots.py` | `Provider` interface, `RouterProvider` (inside `agent_call("dev")`), `FakeProvider`, slot loader that refuses frontier and cloud | U-slots, U-provider-2 |
| 3 | order 2 | `dev/codec.py`, `dev/probe.py` | native and text tool-call codec, digest-keyed `dev probe` | U-codec-1..3, U-probe-1..2 |
| 4 | order 3 | `dev/policy.py`, `dev/sandbox.py` | path policy, deny globs, redaction, allowlist, pipeline constant, `sandbox-exec` profile and self-test | security tests first: S-net-1, S-secret-1,2, S-redact-1, S-path-1, S-allow-1,2, S-git-1..4, S-sandbox-0 |
| 5 | order 4 | `dev/tools.py` | tool runner, `replace_lines`, `edit_file`, `write_file`, `run_check`, `git_info`, post-edit syntax check | U-tools-2, U-edit-1..5 |
| 6 | order 5 | `dev/spec.py`, `dev/ledger.py`, `dev/loop.py` | spec loader, ledger, state machine, caps, T1..T8 as terminal triggers, compaction | U-loop-1..6, U-ledger-2, I-loop-3 |
| 7 | order 6 | `dev/worktree.py`, `dev/verify.py` | worktree and branch, loop commits, independent verifier process | I-preflight-1,2, I-verify-2, I-crash-1, I-hold-1, I-env-1 |
| 8 | order 7 | `dev/record.py`, `dev/teaching.py`, `tests/dev/fixtures/` | `arail.dev-task/v1`, integers-only digest, golden fixture from 3DEval `digestOfJson`, legend | R-digest-1, legend coverage |
| 9 | order 8 | `dev/cli.py`, `dev/__main__.py`, `arailctl`, `docs/cli.md` | verbs `run`, `probe`, `status`, `report`, `verify`, `bench`; exit codes | CLI tests |
| 10 | order 9 | `bench/dev/tasks.yaml`, `dev/bench.py` | bench fixture, runner, validity check; run probe and bench on the stand-in | validity check on this machine; opt-in live test `ARAIL_DEV_LIVE=1` |
| 11 | order 10 | `docs/dev-agent.md`, `sprints/BACKLOG.md` | docs, BACKLOG entries for the debt ARCHITECTURE lists | n/a |

## Execution

(filled in per step as it lands)

## Deviations from ARCHITECTURE.md

(none yet)

## Architect feedback required

(none yet)

## Final state

(filled in at the end)
