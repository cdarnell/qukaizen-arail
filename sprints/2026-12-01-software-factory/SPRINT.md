# Sprint: software-factory

**ID:** 2026-12-01-software-factory
**Started:** 2026-12-01T23:14Z
**Product:** arail
**Branch / worktree:** `qukaizen/arail-software-factory`, off `origin/main` `02fc6212`
(worktree `~/ProJects/.claude/worktrees/switching-to-sonnet-4c3e97/arail-software-factory-wt`)

## Task

Give QuKaiZen its own local development agent, hosted in ARAIL: the owner hands it
the kind of coding task he would give Claude CLI, and it writes the code, runs and
tests it, gets the result scored with a 3DEval receipt, debugs, and loops until the
task passes or escalates. Local models do the work by default; frontier models are
an escalation tier with a budget that defaults to zero. Queued work should move
while the owner is not driving a session.

This sprint covers **think and plan only**. It stops after `ARCHITECTURE.md` and
waits for the owner's approval before any build (S1).

## Phases

| Phase | Subagent | Artifact | Status | Started | Finished | Verdict |
|---|---|---|---|---|---|---|
| discover | orchestrator | BRIEF.md, DISCOVERY.md, BENCHMARK.md | done | 2026-12-01 | 2026-12-01 | local baseline 1, 3 and 2 of 7 across three loop variants; meets the VISION "confirms" bar in two of three |
| think | visionary | VISION.md | done | 2026-12-01 | 2026-12-01 | proceed, S1 only, conditional on BENCHMARK.md not landing in the disconfirm band (`d47fb71f`) |
| plan | architect (design) | ARCHITECTURE.md | done | 2026-12-01 | 2026-12-01 | complete (`06227d27`); gate to build is the owner's approval, not given yet |
| build | builder | BUILD_LOG.md | not in this sprint | — | — | — |
| review | architect (review) | REVIEW.md | not in this sprint | — | — | — |
| test | qa | TEST_REPORT.md | not in this sprint | — | — | — |
| ship | — | PR | not in this sprint | — | — | — |

## Decisions log

| Date | Decision | Rationale |
|---|---|---|
| 2026-12-01 | Work proceeds although it is outside the three workspace priorities | The owner's brief is the explicit go; the workspace `CLAUDE.md` asks that this be said, and it was |
| 2026-12-01 | Owner: "don't worry about the model". He will pick a small code model for the first local tier, and QueueLLM will host a mid-tier code MoE model | Model choice is not a blocker for the design; tiers are slots filled by config |
| 2026-12-01 | No paid API call in discovery or planning | Brief; workspace teacher/API hard stop |

## Waiting on the owner

The sprint is stopped here. S1 does not start until the owner approves
`ARCHITECTURE.md` and answers its "Owner decisions" section (17 items, each with a
recommendation). The ones that change S1's shape: receipt location (3), sandbox (5),
the bench protocol (14) and the first real task (17).

## Skipped phases

| Phase | Reason |
|---|---|
| build, review, test, ship | The brief stops this sprint after plan; S1 starts only on the owner's approval |

## Notes

- The main checkout `~/ProJects/qukaizen-arail` is on `qukaizen/arail-ingress-spine`
  (HEAD `63ee300f`, 2026-09-28) with uncommitted work. It was not touched. Everything
  here is based on `origin/main`.
- Measurement scripts used in discovery are throwaway probes, kept with their raw
  outputs under `evidence/`. They are not S1 code.
