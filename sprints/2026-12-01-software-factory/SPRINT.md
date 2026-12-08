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

Think and plan stopped at `ARCHITECTURE.md` for the owner's approval, given on
2026-12-02. The build covers **S1 only**.

## Phases

| Phase | Subagent | Artifact | Status | Started | Finished | Verdict |
|---|---|---|---|---|---|---|
| discover | orchestrator | BRIEF.md, DISCOVERY.md, BENCHMARK.md | done | 2026-12-01 | 2026-12-01 | local baseline 1, 3 and 2 of 7 across three loop variants; meets the VISION "confirms" bar in two of three |
| think | visionary | VISION.md | done | 2026-12-01 | 2026-12-01 | proceed, S1 only, conditional on BENCHMARK.md not landing in the disconfirm band (`d47fb71f`) |
| plan | architect (design) | ARCHITECTURE.md | done | 2026-12-01 | 2026-12-01 | complete (`06227d27`); gate to build is the owner's approval, not given yet |
| build | builder | BUILD_LOG.md | done | 2026-12-02 | 2026-12-02 | built to S1 scope; bench on the stand-in 2 of 7 twice (bar 3; 6 valid tasks, 1 invalid under the sandbox), 0 false passes; five items for the architect |
| review | architect (review) | REVIEW.md | BLOCK, back to build | 2026-12-02 | 2026-12-02 | BLOCK (`5b4a3576`): B1 sandbox workspace derived from the repo's parent folder, B2 a false PASS is possible when an acceptance argument is `file::test` or a directory; 8 should-fix |
| build (fix round 1) | builder | BUILD_LOG.md | done | 2026-12-02 | 2026-12-02 | B1, B2, S1 to S8 and the item rulings implemented; 400 passed, 1 skipped; bench run 3 on the stand-in 2 of 7 (7 valid), 0 T4 stops, T2 is the binding stop |
| review (round 2) | architect (review) | REVIEW.md | BLOCK, back to build | 2026-12-02 | 2026-12-02 | BLOCK (`47c1e9ca`): B1 closed; B2′ a false PASS is still possible when a test command has no positional target or is labelled a non-test kind; N1 to N3 should-fix |
| build (fix round 2) | builder | BUILD_LOG.md | done | 2026-12-02 | 2026-12-02 | B2′ and N1 to N6 fixed; 429 passed, 1 skipped; bench validity 7 of 7; one item for the architect (unrecognised runners get no test protection) |
| review (round 3, narrow) | architect (review) | REVIEW.md | BLOCK, back to build | 2026-12-02 | 2026-12-02 | BLOCK (`7f1f801d`): B2′ closed; three new false-PASS routes: R3-B1 a new file shadows the runner or its imports, R3-B2 test-folder files decide the verifier's verdict, R3-B3 unrecognised runners get no protection; ruling: classify by argv and fail closed |
| build (fix round 3) | builder | BUILD_LOG.md | done | 2026-12-02 | 2026-12-02 | R3-B1 to B3 and N7 to N11 fixed, two further routes closed; 547 passed, 2 skipped, 3 strict xfail (three open routes: source special-cases the test, oracle in an unprotected data file, oracle in a `src/` helper); bench validity 7 of 7 |
| review (round 4, narrow) | architect (review) | REVIEW.md | BLOCK, back to build | 2026-12-02 | 2026-12-02 | BLOCK (`5af5dc87`): R3-B1 to B3 closed; R4-B1 a run where every test is skipped or xfailed counts as PASS; ruling: passed-test count floor against a baseline; R4-S1 to S4 should-fix; enumeration stops at the test harness, the rest is documented and filed before S3 |
| build (fix round 4) | builder | BUILD_LOG.md | done | 2026-12-02 | 2026-12-02 | R4-B1 count floor and R4-S1 to S4 built; 610 passed, 1 skipped, 4 strict xfail; bench validity 7 of 7; bench run 4 on the stand-in 1 of 7 (runs 1 to 3 were 2 of 7), count floor checked and held on all 3 passing runs |
| review (round 5, narrow) | architect (review) | REVIEW.md | done | 2026-12-02 | 2026-12-02 | WEAK_PASS (`334ed005`): R4-B1 closed; R5-A1 to A4 asked before merge (two false-FAIL shapes, a mislabelled count_floor on failed runs, a shadow gap); bench run 4's drop judged model variance from the kept branches; no further architect round needed |
| build (review asks) | builder | BUILD_LOG.md | done | 2026-12-02 | 2026-12-02 | R5-A1 to A4 and I1 to I5 built, `edit_fail_reason` added; 654 passed, 1 skipped, 5 strict xfail; bench validity 7 of 7 |
| test | qa | TEST_REPORT.md | FAIL, back to build | 2026-12-02 | 2026-12-02 | FAIL (`b29bb587`): QA-H1 the sandbox profile sits in the task's writable temp dir, so model-run code can rewrite it and later runs are unconfined; QA-H2 a sourceless `.pyc` or a C extension written by model-run code gives a false PASS (shadow guard only checks `.py`); 4 medium, 6 low; 15 strict xfails filed in `tests/dev/test_qa_s1.py`; full ARAIL suite 61 failed, none from this branch |
| build (fix round 5, QA findings) | builder | BUILD_LOG.md | done | 2026-12-02 | 2026-12-02 | QA-H1, H2, M1 to M4, L1, L3 to L6 fixed (profile passed inline, compiled or binary files in the verdict tree are a FAIL); QA-L2 left as a documented residual (SF21); SF20 to SF23 filed; 756 passed, 1 skipped, 6 xfailed; bench validity 7 of 7; real SIGINT not rerun; two QA tests rewritten by the builder, for QA to check |
| test (round 2, narrow) | qa | TEST_REPORT.md | FAIL, back to build | 2026-12-02 | 2026-12-02 | FAIL (`4e8f093b`): every round-1 fix holds, no new High, builder's test edits judged sound; four new Medium: QA2-M5 sandboxed code writes user preferences through cfprefsd, QA2-M6 a `setsid` grandchild survives the group kill, QA2-M7 sandboxed code can signal processes outside, QA2-M8 false PASS through a symlink to a file in the task temp dir (inside a documented gap); 5 low; 788 passed, 1 skipped, 14 xfailed; validity reproduced for 5 of 7 tasks only (the two ARAIL tasks need a clone of the main checkout) |
| build (fix round 6, QA round 2) | builder | BUILD_LOG.md | done | 2026-12-02 | 2026-12-02 | QA2-M5 to M8 and L7, L9 to L11 fixed (preference writes and outside signals denied in the profile, token sweep for detached children, symlinks and gitlinks in the verdict tree are a FAIL); residuals filed: SF24 a detached process with an emptied environment survives the sweep, SF25 env allowlist, SF26 trading a skip; 857 passed, 1 skipped, 8 xfailed; bench validity 7 of 7; real SIGINT and `lsopen` denial not rerun |
| test (round 3, narrow) | qa | TEST_REPORT.md | done | 2026-12-02 | 2026-12-02 | WEAK_PASS (`63b4a398`): QA2-M5 to M8 and the lows closed, real SIGINT rerun clean, builder's tests not weakened; no new High or Medium; three Low: QA3-L2 a payload left in a git-ignored path (`tests/__pycache__`) survives a clean diff and runs unsandboxed when the owner runs pytest in the task worktree, QA3-L1 a fast-forking detached child escapes the sweep, QA3-L3 the sweep matches the token in argv; 878 passed, 1 skipped, 11 xfailed; validity 7 of 7 (one task depends on `ARAIL_DATA_DIR` being unset) |
| build (fix round 7, QA round 3 lows) | builder, then orchestrator | BUILD_LOG.md | done | 2026-12-02 | 2026-12-02 | QA3-L2 fixed (files outside the committed tree that the harness did not link are removed before the verifier and before the record, and count as dirty); QA3-L3 fixed (token matched in the environment only); QA3-L1 left as a documented residual (SF24): the builder's orphan kill rule was removed by the orchestrator because it killed on circumstance and could hit an unrelated process; orchestrator's own run after that change: 886 passed, 1 skipped, 9 xfailed; bench validity 7 of 7. Not re-tested by QA |
| bench (run 5, stand-in, after the QA fixes) | orchestrator | evidence/s1-build/post-qa-bench-run5.txt | done | 2026-12-03 | 2026-12-03 | 2 of 7 on `gemma-4-26b-a4b` (bar 3): `pa-config` and `arail-nav` passed 3 of 3 runs, the other five 0 of 3; 7 valid; 0 false passes; count floor held on all 6 passing runs; 13 of 15 failed runs stopped on T2; probe 20 of 20 tool calls, context 23,946. Not the S1 result: no code model is installed, so the slot file is unchanged |
| bench (run 6, `qwen3.6:35b-a3b-coding`) | orchestrator | evidence/s1-build/qwen36-probe.txt, qwen36-bench.txt | done | 2026-12-07 | 2026-12-07 | **5 of 7 (bar 3): clears the S1 win bar.** `pa-config` 3 of 3, `3de-queuellm` 3 of 3, `arail-mode-toggle` 2, `arail-nav` 2, `site-board` 2, `ddac-manifest` 1, `buddy-cli` 0; 7 valid; 21 of 21 runs; 0 false passes; count floor held on 11 passing runs and not checked on 2 (`site-board`: its command prints no test count, so those passes rest on the exit code and the verifier rerun); probe 20 of 20, context 23,936; 27 GB loaded, all on GPU. One bench, noise at least one task |
| probe (`flint-1.1:40b-a2b-q4_K_M`) | orchestrator | evidence/s1-build/flint11-probe.txt, flint11-bench.txt | NOT_RUN | 2026-12-07 | 2026-12-07 | Probe marked the slot unusable, so the bench refused to run (exit 5). Native mode: 21 valid calls over 20 distinct files, sum correct; it failed only because the probe demands exactly 20 calls and the model read one file twice. Flint is unmeasured, not failed. Open question for the owner: whether one valid repeat read should fail the probe |
| ship | orchestrator | PR | PR opened | 2026-12-08 | 2026-12-08 | Owner: "Ship with Qwen3.6". Branch pushed and a PR opened against `main`; the merge is the owner's. S1 win measured on `qwen3.6:35b-a3b-coding`: 5 of 7 (bar 3), 0 false passes, one bench |

## Decisions log

| Date | Decision | Rationale |
|---|---|---|
| 2026-12-01 | Work proceeds although it is outside the three workspace priorities | The owner's brief is the explicit go; the workspace `CLAUDE.md` asks that this be said, and it was |
| 2026-12-01 | Owner: "don't worry about the model". He will pick a small code model for the first local tier, and QueueLLM will host a mid-tier code MoE model | Model choice is not a blocker for the design; tiers are slots filled by config |
| 2026-12-01 | No paid API call in discovery or planning | Brief; workspace teacher/API hard stop |
| 2026-12-02 | Owner: "Approve, start S1". ARCHITECTURE.md approved; S1 build starts | Plan gate passed. The owner did not answer the 17 decisions one by one, so the orchestrator reads the approval as accepting each recommendation as written (orchestrator's interpretation; any of them can be reversed). Decision 17 (name the first non-bench task) is still open and does not block the build. S2 and S3 each need their own go. Frontier stays at zero |
| 2026-12-02 | QA3-L2 fixed before the ship question although QA rated it Low and the test gate had passed | It runs model-written code outside the sandbox through the owner's own next step (running tests in the task worktree) |
| 2026-12-02 | Orphan kill rule removed from the process sweep; QA3-L1 stays a documented residual | The harm it prevents is bounded (a late write is found by `dev verify` and `dev continue`); the harm it risks is a SIGKILL to a process that is not the task's |
| 2026-12-03 | Owner: "Hold for the bench". No push and no PR for S1 until the bench has run on his code model | The S1 win (3 of 7) is unmeasured: the stand-in scored 2, 2, 2 and 1 of 7, and no bench has run since the QA fix rounds changed what counts as a PASS |
| 2026-12-03 | Owner: "do all". Probe and `dev bench --runs 3` run on the stand-in, because no code model is installed in Ollama; no model was pulled | Gives the first measurement since the QA fix rounds: the stricter PASS rules did not cost the stand-in a task (2 of 7, same two tasks, stable across 3 runs). The ship hold stands: it is tied to the owner's code model |
| 2026-12-07 | Owner: "Yes, pull both" (`qwen3.6:35b-a3b-coding`, `flint-1.1`), after a survey he asked for. `local-code` slot set to Qwen3.6; the stand-in stays in `local-small` | Qwen3.6 is the first model to clear the bar on this loop. The ship call is the owner's; the hold named "his code model", and he has not yet said this is it |
| 2026-12-08 | Owner: "Ship with Qwen3.6". The hold is lifted; push and PR for S1. Flint 1.1 stays unmeasured and the probe's exact-20 rule stays as reviewed | The S1 win bar is cleared on the owner's chosen code model. The agent opens the PR and never merges |

## Waiting on the owner

1. The merge of the S1 PR.
2. Decision 17: name the first non-benchmark task, so the 14-day real-use clock has a
   target. S2 and S3 each need their own go.
3. Optional: whether one valid repeat read should fail `dev probe` (it kept Flint 1.1 out of the bench).

## Skipped phases

| Phase | Reason |
|---|---|
| — | none; the plan gate passed on 2026-12-02 |

## Notes

- The main checkout `~/ProJects/qukaizen-arail` is on `qukaizen/arail-ingress-spine`
  (HEAD `63ee300f`, 2026-09-28) with uncommitted work. It was not touched. Everything
  here is based on `origin/main`.
- Measurement scripts used in discovery are throwaway probes, kept with their raw
  outputs under `evidence/`. They are not S1 code.
