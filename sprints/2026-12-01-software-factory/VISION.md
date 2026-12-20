# Vision: software factory (local development agent in ARAIL)

**Date:** 2026-12-01
**Product:** arail
**Wedge size:** one sprint (S1 only; S2 and S3 are not approved by this document)

## Priority check

This work is outside the workspace's three current priorities. The owner's brief is the go, and that has been said plainly. It most directly serves priority 3 (Run): QueueLLM gets its first multi-turn consumer, and the mid-tier slot cannot be filled until QueueLLM passes the 5 of 5 deep probe (it answers 1 of 5 today, DISCOVERY section 1). It competes hardest with priority 1 (Bake + 3DEval) for owner review time and 3DEval attention.

## User

The owner, working alone across about ten QuKaiZen repos. He gives Claude CLI small fixes that have tests (a broken check, a CI red), watches the session and reviews the branch. The benchmark's seven merged fixes from six repos are this kind of task.

## Problem

Work only moves while he drives a session. Small, checkable tasks wait for his attention, and frontier usage goes on tasks a cheaper model might finish. Nothing today takes a task with machine-checkable acceptance, works it without him, and leaves evidence he can trust without redoing it.

## Win condition

S1 wins if all of the following hold:

1. **Pass rate.** The S1 loop, on one local model with no frontier, passes at least 3 of the 7 benchmark tasks (43%). "Pass" means the task's original tests exit 0 when an independent process reruns them on the agent's branch. Why 3: below that, the owner spends more time triaging failed branches than he saves. With n = 7, each task is 14 points, so this is a coarse screen and not a rate.
2. **No false passes.** No receipt says PASS on a branch whose tests fail on rerun. One false pass fails S1: the receipt is why he can skip redoing the work.
3. **Bounded.** Each task stops within the iteration cap and a 30-minute wall-clock cap, and writes one ledger line per iteration.
4. **Real use.** Within 14 days of S1 shipping, the owner hands it at least one real task that was not in the benchmark, and merges the result with no hand rewrite beyond review nits.

## Wedge

S1: one agent, one local model, one repo, loop plus receipt, no frontier.

- `arailctl dev` runs a task spec (goal plus acceptance commands) in its own worktree and branch. It never pushes and never merges.
- The loop: plan, edit, run acceptance, diagnose, retry. Hard iteration cap and wall-clock cap.
- Tools: read, search, edit, run allowlisted commands, local git. One repo on the allowlist.
- Messages plus tools on the Ollama backend, behind `ModelRouter` (existing trace and airgap gate).
- Receipt: base and head commit, diff hash, each acceptance command (argv, exit code, output digest), per-iteration model and tokens. Cost is zero by construction.
- Edit-format robustness is core S1 work, not polish.

## Benchmark reading guide

BENCHMARK.md is still running. No pass rate is claimed here. **Preliminary only:** the model found the right code but repeatedly failed exact-match text edits.

- **Confirms the wedge:** at least 2 of 7 pass end to end, OR at least 4 of 7 locate the right code and fail only because edits would not apply. The second case means the bottleneck is edit mechanics, which S1 can fix with tolerant matching and whole-hunk replacement, not model capability.
- **Weak signal:** anything between. Proceed only if the owner's code model is ready for S1.
- **Disconfirms the wedge for current models:** 0 of 7 pass AND most failures are in locating or diagnosing the bug, not in applying edits. Then the gap is the model, and no harness work closes it.

## Disconfirming evidence (pre-committed)

- S1 passes fewer than 2 of 7 after the edit-format work: stop at S1, and do not start S2 until a different model rerun clears 3 of 7.
- Any false pass: S1 fails until the receipt verification is fixed.
- No real task handed over within 14 days of shipping, or the owner says reviewing agent branches costs more than driving Claude CLI: shelve the queue (S3).
- The loop grows past 1,200 lines, or takes more than a week, before it clears the benchmark: switch to the Pi subprocess fallback (DISCOVERY section 3).

## Displacement

- Main cost: owner review time for Nucleus S4 and 3DEval suite v4 (priority 1).
- Photo gateway routing (priority 2) waits a sprint.
- QueueLLM (priority 3) gains a consumer and a demand: a tool and multi-turn API it lacks.

## Owner decisions

1. **Proceed outside priorities, S1 only, one-week time-box.** Recommend yes; S2 and S3 each need their own go.
2. **S1 model.** Recommend `gemma-4-26b-a4b` on Ollama. It passed the 20-call probe and is large enough to be plausible (`qwen3:1.7b` passed but is too small). Your code model takes the slot by config.
3. **Where the receipt lives in S1.** Recommend an ARAIL-side record whose schema 3DEval can ingest later, with the 3DEval ingest schema in S2. This keeps `qukaizen-3d-eval` untouched during Bake (its `judge-templates-v2` branch is 105 commits ahead of main). Cost: the brief's 3DEval receipt per task slips one slice.
4. **S1 repo.** Recommend `qukaizen-arail` (the host) in a separate worktree, unless BENCHMARK.md shows another repo's tasks passing clearly more often.
5. **Command sandbox.** The egress guard does not see subprocesses. Recommend allowlisted argv commands only (tests, lint, local git), no generic shell; OS-level boundary in S2.
6. **Build vs adopt.** Recommend a thin loop in ARAIL, with the Pi fallback trigger above.
7. **Frontier and teacher.** Zero frontier in S1. No training on agent or Claude outputs; the teacher question stays open.

## Recommended next step

**Proceed to /architect with S1 as the spec, conditional on BENCHMARK.md.** If the benchmark lands in the "disconfirms" band, defer S1 until your code model is installed and the benchmark is rerun on it.
