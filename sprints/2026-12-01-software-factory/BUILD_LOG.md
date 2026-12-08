# Build log: software factory S1 (`arailctl dev`)

**Architecture:** [ARCHITECTURE.md](./ARCHITECTURE.md), plan gate passed at `f763c684`
**Started:** 2026-12-01 (local; the commits are stamped 2026-12-02 UTC)
**Scope:** S1 only (ARCHITECTURE "Sliced roadmap": sections 1 to 5 and 8 to 10, the bench, one slot).
**Stand-in model:** `gemma-4-26b-a4b` on local Ollama (owner decision 2). No frontier slot, no paid API, no provider key was used or is reachable.
**Branch:** `qukaizen/arail-software-factory` (not pushed; no PR).

## Plan

New code lives in a new package `src/arail/dev/`; the only edits to existing files are the router chat path
(`router/backends.py`, `router/core.py`), a `dev)` arm in `arailctl`, `docs/cli.md` and `sprints/BACKLOG.md`.
Tests are under `tests/dev/` and `tests/router/test_chat_path.py`.

| # | Impl. step | Files | Change | Test (written first for the risky ones) |
|---|---|---|---|---|
| 1 | order 1 | `router/backends.py`, `router/core.py`, `tests/router/test_chat_path.py` | `ChatTurn`, `BaseBackend.chat`, `OllamaNativeBackend.chat`, `OpenAICompatBackend.chat`, `ModelRouter.chat` (hold gate, airgap check, trace, cost) | R-D7-1, R-tokens-1, F11, F27 |
| 2 | order 1 | `dev/provider.py`, `dev/slots.py`, `dev/codec.py` | `RouterProvider` (inside `agent_call("dev")`), `FakeProvider`, slot loader that refuses frontier and cloud, tool-call codec | U-slots, U-codec-1..3, U-provider-2 |
| 3 | order 2 | `dev/probe.py`, `dev/teaching.py` | digest-keyed `dev probe` (native, text, long context) and the legend | U-probe-1,2 |
| 4 | order 3 | `dev/policy.py`, `dev/sandbox.py` | path policy, deny globs, redaction, allowlists, pipeline constant, `sandbox-exec` profile and self-test | security tests first: S-sandbox-0, S-net-1, S-secret-1,2, S-redact-1, S-path-1, S-allow-1,2, S-git-1..3 |
| 5 | order 4 | `dev/tools.py` | tools, edits, post-edit syntax check | U-tools-2, U-edit-1..5, S-git-4 |
| 6 | order 5, 6 | `dev/spec.py`, `dev/ledger.py`, `dev/canon.py`, `dev/accept.py`, `dev/worktree.py`, `dev/verify.py`, `dev/loop.py` | spec loader, ledger, worktree and commits, independent verifier, loop state machine, caps, T1..T8, compaction | U-loop-1..6, U-ledger-2, I-loop-3, I-verify-2, S-tamper-1, I-preflight-2, I-hold-1, I-crash-1, I-env-1 |
| 7 | order 7 | `dev/record.py`, `tests/dev/fixtures/` | `arail.dev-task/v1`, integers-only digest, golden fixture from 3DEval's `digestOfJson`, legend coverage | R-digest-1, legend coverage |
| 8 | order 8 | `dev/cli.py`, `dev/runner.py`, `dev/report.py`, `arailctl`, `docs/cli.md` | verbs, preflight, exit codes | CLI tests |
| 9 | order 9 | `bench/dev/tasks.yaml`, `dev/bench.py` | fixture, runner, validity check; run probe and bench on the stand-in | bench unit tests; opt-in live test |
| 10 | order 10 | `docs/dev-agent.md`, `sprints/BACKLOG.md` | docs, BACKLOG entries SF1 to SF10 | n/a |

## Execution

Commits in order (all end with the `Co-Authored-By` line; the first is this log's skeleton):

| Commit | What |
|---|---|
| `42d80671` | BUILD_LOG skeleton |
| `de0f2156` | step 1: `ModelRouter.chat` and both backend `chat`s |
| `3c448aa7` | step 1 and 2: slots, `RouterProvider`, `FakeProvider`, codec |
| `61088b41` | step 2: `dev probe`, teaching legend |
| `cf57dc88` | step 3: policy, allowlists, `sandbox-exec` boundary, with the security tests |
| `b5d6ff7b` | step 4: tools |
| `fe2a9ee6` | step 5: spec loader, ledger, `canon` |
| `ea64dc5a` | step 6: worktree, commits, verifier |
| `1b7b5174` | step 5: the loop |
| `30097031` | step 7: task record, legend coverage |
| `b94fbbe0` | step 8: `arailctl dev`, report, `docs/cli.md` |
| `71b950d0` | fix: sandbox denies secret contents, not stat; `.env.example` readable |
| `2a77c7bd` | fix: T2 "diff unchanged" from iteration 2 |
| `cd0117ee` | step 9: bench fixture and runner |
| `48e5cb42` | R-digest-1 golden fixture |
| `60812917` | BACKLOG SF1 to SF10 |
| `ceb82b83` | step 10: `docs/dev-agent.md`, opt-in live test |
| `c7fe754a` | tests for `dev verify` and `dev continue` |
| `27443f23`, `c4a3f6c0` | fixes: long-context probe (see "What the bench measurement taught") |
| `7d2f02c7` | live test reads the real dev data dir |
| (this commit) | BUILD_LOG, evidence, docs touch-ups |

### Step notes (deltas from plan)

1. **Router chat.** As specified. `chat()` runs the airgap check itself (`from_backend` routers skip the one in `__init__`),
   then hold gate, one trace record (`attrs` carries path, tool mode, input-token source, finish reason, model digest),
   cost tracker with the reported input count. Ollama's digest comes from `/api/tags`; an OpenAI-compatible server has none,
   so its digest is a labelled `derived:` hash of its `/models` entry. `complete()` is untouched.
2. **Providers, slots, codec.** Native-mode wrong-case tool names are errors; only text mode repairs a unique case-insensitive match (counted).
3. **Probe.** Ran live on the stand-in (below). Text mode is run only when native misses 20 of 20.
4. **Sandbox and policy.** Security tests were written first and run real processes under the real profile. Two profile
   fixes came from the first bench validity run: `deny file-read*` on `.env*` made pytest's directory scan crash (it stats
   every entry), so denies are `file-read-data` only, and `.env.example`/`.sample`/`.template` are readable. In this
   sandbox dialect an `allow file-read*` does not override an earlier `deny file-read-data`; the allows are written as `file-read-data` too.
5. **Tools.** `search` is a Python regex scan, not ripgrep (see deviations). The Python post-edit syntax check uses `ast.parse`
   (no `py_compile`, which would write `__pycache__` into the worktree).
6. **Loop, worktree, verifier.** Verifier runs as `python -m arail.dev.verify` with a request file, fresh detached worktree,
   same sandbox. The loop's own `git` commands run outside the sandbox (trusted code), with hooks disabled.
7. **Record.** `pinned` is integers and strings only; `receipt_digest` equals 3DEval's `digestOfJson` on the golden fixture
   (generated from `qukaizen-3d-eval` `36ae49249e0b`, `src/util/digest.ts`, by `git show` from a `git clone --shared` into scratch;
   nothing in this repo reads that repo at runtime). A float and 2^53 are refused by both.
8. **CLI.** Goal form, `run`, `continue`, `probe`, `status`, `report`, `verify`, `bench`; `queue` and `budget` exit 2.
9. **Bench.** Fixture generated from the sibling repos by `git clone --shared` into scratch (read-only). Validity check ran
   first on this machine (below). Probe and bench results are below.
10. **Docs, BACKLOG.** `docs/dev-agent.md`; BACKLOG SF1 to SF10.

## Results on the stand-in (`gemma-4-26b-a4b`, Ollama, local)

Raw output: `sprints/2026-12-01-software-factory/evidence/s1-build/` (committed copies) and, on this machine,
`lab/data/dev/bench.jsonl`, `lab/data/dev/probes.jsonl`, `lab/data/dev/ledger.jsonl`, `lab/data/dev/tasks/<id>/record.json`
(git-ignored). Numbers are exactly what the tool printed; the legend that goes with each is in the tool output.

### `arailctl dev probe`

Final probe, after the probe fix below, slot `usable_context: 32768` (`evidence/s1-build/probe-fixed.txt`):

```
dev probe: gemma-4-26b-a4b (ollama_native, http://127.0.0.1:11434/v1)
model digest: 23686e1fe3248deb4fc19071e07bb151464979cbfc3501414f3ad7fd1ac6e0f4
native: PASS  valid calls 20 of 20, turns 21, name repairs 0, 7.3 s
tool mode chosen: native
long context: found the planted fact; target 24576 tokens, server reported 23946
measured usable context: at least 23946 tokens (declared 32768)
probe digest: sha256:72533c66a9ddc90e419f23a42b99857713daf88d56eb821128807dfb92a964ee
```

The first probe (`probe-ctx32768.txt`, before the fix) said "target 24576 tokens, server reported 16387, at least 16387".

### `arailctl dev bench --runs 3` (validity check, then 18 loop runs)

Validity on this machine: 6 of 7 valid. `arail-doctor` is **invalid**: its acceptance test binds and connects a loopback
HTTP server and the sandbox denies all network (kept; reported as invalid, not failed; BACKLOG SF7, feedback item 2).
`pa-config` needed a copy-on-write `node_modules` (`link_mode: clone`) because vitest writes into it.

Run 1 (bench id `20261202T020923Z`, probe as first stored, T4 line at 12,290 tokens). Stop point per run:

| Task | Runs 1 / 2 / 3 | Passed in | Prompt tokens (sum) | Output tokens | Wall s |
|---|---|---|---|---|---|
| pa-config | PASS / PASS / PASS | 3 of 3 | 96,962 | 5,299 | 92 |
| 3de-queuellm | T4 / T4 / T4 | 0 of 3 | 241,807 | 1,329 | 102 |
| arail-nav | PASS / PASS / PASS | 3 of 3 | 139,814 | 1,839 | 53 |
| ddac-manifest | T2 / T4 / T2 | 0 of 3 | 348,621 | 10,106 | 173 |
| buddy-cli | T2 / T4 / T4 | 0 of 3 | 227,500 | 3,948 | 96 |
| site-board | T1 / T4 / T4 | 0 of 3 | 341,579 | 2,955 | 335 |
| arail-doctor | invalid | n/a | | | |

Tool line: `tasks passed 2 of 7 (6 valid, 1 invalid); S1 win bar 3; false passes 0; runs 18 of 18; wall 938008 ms`. Stops: 6 PASS, 8 T4, 3 T2, 1 T1.

Run 2 (bench id `20261202T023107Z`, after the probe fix, T4 line at 17,959 tokens; the only change between the runs):

| Task | Runs 1 / 2 / 3 | Passed in | Prompt tokens (sum) | Output tokens | Wall s |
|---|---|---|---|---|---|
| pa-config | PASS / T2 / PASS | 2 of 3 | 162,616 | 4,168 | 83 |
| 3de-queuellm | T4 / T2 / T4 | 0 of 3 | 429,352 | 4,093 | 157 |
| arail-nav | PASS / T2 / PASS | 2 of 3 | 160,644 | 4,293 | 80 |
| ddac-manifest | T2 / PASS / T2 | 1 of 3 | 259,350 | 12,101 | 190 |
| buddy-cli | T2 / T6 / T2 | 0 of 3 | 291,988 | 8,548 | 164 |
| site-board | T2 / T2 / T1 | 0 of 3 | 591,826 | 4,678 | 263 |
| arail-doctor | invalid | n/a | | | |

Tool line: `tasks passed 2 of 7 (6 valid, 1 invalid); S1 win bar 3; false passes 0; runs 18 of 18; wall 1023094 ms`. Stops: 5 PASS, 9 T2, 2 T4, 1 T6, 1 T1.

Reading, limited to what the legend prints: n = 7, each task 14 points, noise at least one task. Both benches
give 2 tasks counted as passed (2 of 3 runs) against the S1 win bar of 3, with 0 false passes. The task set that
passes moved between runs (ddac-manifest passed once in run 2; pa-config and arail-nav each lost a run), which is the
run-to-run noise the legend warns about. Total bench wall time about 33 minutes for both (cap 90). No bench was partial.

### What the bench measurement taught (a bug of mine, found by measuring)

The first probe sized its long-context prompt at 3.5 characters per token; this filler is about 2.7. The prompt
overflowed `num_ctx` 32768, Ollama cut it to about half (measured directly on `/api/chat`: `num_ctx` 65536 gave
39,076 and 65,061 tokens for prompts that fit, and 32,771 for two that overflowed; `num_ctx` 32768 gave 16,387), and the probe
stored 16,387 as the measured window. The loop uses the measured window for trigger T4 (75%), so run 1 had T4 at 12,290
tokens: 8 of its 12 non-passing runs stopped on T4. The probe was fixed (first guess 2.5, the second call uses the
server's own density, a count that stops growing with the prompt is reported as a cut prompt with no window measured) and
run 2 repeated the bench. The spec said "once"; I report run 1 as run, with this cause, and run 2 as the corrected one.
Both are local and free.

## Deviations from ARCHITECTURE.md

1. **`search` is a Python regex scan, not ripgrep.** Same limits (50 hits, 8,000 characters), same deny globs, no extra dependency.
2. **Acceptance has an `env` field** (keys `PYTHONPATH`, `CI`, `NO_COLOR`, `PYTHONDONTWRITEBYTECODE`, `TZ` only; `PYTHONPATH` entries must be relative). The spec's table lists no env, but the benchmark's commands carry `PYTHONPATH=src`. The CLI accepts `--accept "PYTHONPATH=src python -m pytest ..."`.
3. **A bare `python` in argv resolves to the repo's configured interpreter** (`tools.python` in `repos.yaml`), else the interpreter running `dev`.
4. **The repo allowlist defaults to this checkout when `lab/data/dev/repos.yaml` is absent** (spec: the file holds one entry). `qukaizen-pipeline` is still refused by code (BACKLOG SF9).
5. **T2 "diff unchanged" is evaluated from iteration 2** (it compares an iteration with the previous one). My first reading ended a task whose first iteration only read files; a live run showed it.
6. **Text mode is probed only when native misses 20 of 20**, and the name repair exists in text mode only. The spec's "native, then text" and F2 are ambiguous on both.
7. **T6** fires at the second consecutive empty reply (after the one re-prompt), which also ends the iteration; the loop still runs ACCEPT first, so a model that stops talking after solving the task is still passed on the command, not the claim.
8. **T4** is two-step: the first turn over 75% of the usable context switches compaction to its aggressive form (older iterations become one-line summaries); a second turn over the line is T4. Usable context is the smaller of the declared and the probe-measured window, and the probe measures at 75% of the declared window, so T4 sits at 56% of a declared window when the probe's fact is found (feedback item 1).
9. **PLAN is one turn with no tools** (the spec says "read-only"); the plan text is kept in the record's environment block.
10. **A cap can be exceeded by one acceptance run.** When the turn or wall cap ends ACT, ACCEPT still runs once, so a task that finished in time is not lost.
11. **The sandbox denies reading file contents, not stat or listing, in the workspace**, and `.env.example`/`.sample`/`.template`/`.dist` are readable. The deny globs for the tools (path policy) are exactly the spec's list, so the model cannot read `.env.example` through a tool.
12. **Post-edit syntax check:** Python by parsing, JSON by loading, JavaScript by `node --check` in the sandbox, no check for TypeScript.
13. **`config/dev-slots.yaml` is committed empty; the stand-in is configured in the git-ignored `lab/data/dev/slots.yaml`** (not committed). The slot loader refuses non-loopback endpoints as well as frontier and cloud.
14. **Extra verbs' exit codes:** `dev queue` and `dev budget` exit 2 in S1.
15. **Worker prompt:** my own condensed builder-persona text (plan first, smallest diff, never edit tests, "Architect feedback required" stop). Hashed as `prompts_digest`.

## Architect feedback required

None of these blocks S1 or was worked around by redesign; each is a place the spec left a gap or the measurement disagrees with it.

1. **Compaction cannot relieve growth inside one iteration, and T4 is defined on a measured lower bound.** ARCHITECTURE section 5 compacts older iterations; section 6 fires T4 at 75% of "probed `usable_context`" after compaction. In the benches 10 of 25 non-passing outcomes ended on T4 (8 in run 1 with the bad 12,290 line, 2 in run 2 at 17,959), mostly on `3de-queuellm`, within the first iteration, where there is nothing older to compact. The probe's long-context call tests 75% of the declared window, so "75% of what was probed" is 56% of the declared window. Decision needed: stub older tool results inside the current iteration too (keep the last two results whole), and/or define T4 against the declared window once the probe's fact is found. I did neither.
2. **`arail-doctor` needs loopback sockets and the sandbox allows none.** The bench is 6 valid tasks, so "3 of 7" is really "3 of 6 valid" here. Options: allow loopback-only sockets for acceptance runs with the portal and Ollama ports denied (weakens "no network"), or replace the task (BACKLOG SF7).
3. **T1 makes the 6-iteration cap unreachable by acceptance failures in S1** (a task that keeps failing ends at iteration 3, usually 2, on T1 or T2). The caps look designed for S2's per-tier counting (BACKLOG SF8).
4. **Win condition 1 is stated over 7 tasks and "a task counts as passed at 2 of 3"** (decision 14); the run-to-run swing seen here (a task moving between 3 of 3 and 2 of 3, another passing once) is the size of the gap to the bar (2 vs 3). The spec's own "noise at least one task" applies. Not a defect; a reminder that these two runs do not decide the bar either way.
5. **Ollama's overflow behaviour** (a prompt over `num_ctx` is cut to about half, silently) is an inference-layer hazard for any consumer, not only `dev`. `dev` now detects it in the probe only; the loop trusts `prompt_eval_count`, which would show the cut count (BACKLOG SF6).

## Final state

* **Commits:** see the table above; 22 on this branch since the plan gate, none pushed, no PR.
* **Tests** (venv `~/ProJects/qukaizen-arail/.venv/bin/python`, which exists only in the main checkout; this worktree has none; `conftest.py` forces this checkout's `src` onto the path):
  * `python -m pytest tests/dev tests/router -q -p no:cacheprovider`: **335 passed, 1 skipped** (the skip is the opt-in live test).
  * `ARAIL_DEV_LIVE=1 python -m pytest tests/dev/test_live.py -q -p no:cacheprovider`: **1 passed** (one toy task, real model, verdict recorded).
  * `tests/dev`: 164 tests; `tests/router/test_chat_path.py`: 12 tests.
  * Wider area run (CLI, deep probe, picker, egress docs, install hints, status, mastra, agent trace, registry, router, dev): 775 passed, 20 skipped, **7 failed**: six in `tests/test_deep_verdict_cli.py` and one in `tests/test_mastra_qa.py`. The same seven fail identically on `f763c684` (run in a temporary detached worktree, removed afterwards); they depend on this machine's installed `aerollm-api` and on mastra not being installed. Not caused by this build.
  * The full suite (about 7,000 tests) was started and stopped at about 2% after 3 minutes; it was not run to completion.
* **Size** (`src/arail/dev`, 3,646 lines): the loop proper, per owner decision 15 (`loop.py` 455 plus `tools.py` 394), is 849 lines against the 1,200-line trigger. Provider, probe, slots and codec 608; sandbox and policy 434; record, verifier, worktree, accept and canon about 525; bench 304 (estimates were 250, 200, 250, 200; the Pi trigger counts none of these).
* **Hard rules kept:** no `claude`, cloud or provider call (nothing in `src/arail/dev` can reach one; the loader refuses them); only local Ollama was called, for `dev probe`, the bench and the live test; `qukaizen-pipeline` never read; `lab/data/secrets.env` and `.env` files never read; no push or merge by the agent or by me; the main checkout untouched (its `.venv` interpreter was run, and its object store was read through `git clone --shared` into scratch, as the bench is specified to do).
* **Not verified:** a model other than the stand-in (A3); any non-macOS host; `sandbox-exec` on a macOS other than Darwin 27.2.0; the owner's code model; 3DEval ingest (S2); `claude -p` fields (A6, nothing calls it); the full test suite; Ollama's parallelism setting (read nowhere); how a 14-day real-use task behaves (win condition 4).

## Fix round 1 (architect review: BLOCK)

Work order: [REVIEW.md](./REVIEW.md) at `c5a28fd1`. Tests were written first for B1, B2, S1 to S4, S6, S7 and the T4 change; the red
outputs are kept in `evidence/s1-build/fix1-*-red.txt` (for B2 the red run includes the false PASS itself on the old code:
`assert 'PASS' != 'PASS'`, a model that edited `tests/test_calc.py` named as a pytest node id, verifier PASS). Ten commits (`b7642fec` and `1d3a0497` carry the same message: the first was committed with one test asserting
the wrong error wording because a chained command did not stop on a failed edit, the second fixes it; neither is pushed). None
pushed. B2, S1 and S4 are one commit: the verifier half of B2 needs the spec-derived globs that S4 makes it read.

### Finding by finding

| Finding | Commit | Tests (all in `tests/dev` unless noted) |
|---|---|---|
| B1 one workspace root (`policy.workspace_for`: `ARAIL_DEV_WORKSPACE`, else `~/ProJects`, else exit 5); path-independent pipeline deny; nested-layout test; rendered profile saved | `237b51b6` | `test_security.py::test_nested_layout_siblings_and_pipeline_are_unreadable`, `::test_pipeline_deny_does_not_depend_on_the_workspace_path`, `::test_workspace_root_is_env_then_projects_and_a_repo_outside_it_is_refused`, `::test_task_sandbox_saves_the_rendered_profile`; `test_cli.py::test_workspace_comes_from_one_root_and_the_rendered_profile_is_saved` |
| B2 node id, directory, unknown path | `a14b0b1b` | `test_protected.py` (11 tests): node id, directory, unknown path is a spec error, option values, whole repo, cwd-relative, lint is not a test target, digest and `continue`; the false PASS through the loop (3 targets) and through the verifier (2 targets) |
| S1 config protected by default | `a14b0b1b` | `test_protected.py::test_config_files_that_change_the_runner_are_protected_by_default`; `test_verify.py::test_config_that_changes_what_the_runner_does_is_protected_by_default` (7 cases: tox.ini, setup.cfg, .pytest.ini, sitecustomize.py, vite.config.ts, vitest.workspace.ts, .babelrc.json; pytest and vitest) |
| S2 home credential files | `e44cc742` | `test_security.py::test_home_credential_files_are_unreadable` (12 paths). Done as the deny list plus an honest docs line; the allowlist form is BACKLOG SF11 (trigger: before S3) |
| S3 mach IPC | `e44cc742` | `test_security.py::test_keychain_launchservices_appleevents_and_pasteboard_are_unreachable_but_name_lookup_still_works`, `::test_security_tool_cannot_reach_the_keychain_service`, `::test_pytest_and_node_still_run_with_the_mach_services_denied`; manual throwaway-item run in `evidence/s1-build/fix1-S3-keychain-throwaway.txt`; validity-only bench still 6 of 6 valid (`fix1-S2-S3-validity-only.txt`) |
| S4 verifier derives its inputs | `a14b0b1b` | `test_verify.py::test_the_verifier_recomputes_the_base_digest_and_ignores_a_loop_supplied_one`, `::test_a_spec_that_does_not_match_its_digest_is_refused`, `::test_acceptance_and_globs_come_from_the_spec_not_the_request` |
| S5 out-of-band false-pass check, narrow meaning on the summary line | `ec8c0735` | `test_bench.py::test_a_pass_whose_own_changes_do_not_pass_alone_is_a_false_pass`, `::test_an_out_of_band_failure_is_counted_as_a_false_pass`, `::test_the_summary_line_says_what_false_passes_measure` |
| S6 truncation guard | `61c33360` | `test_loop.py::test_an_estimate_over_the_declared_window_compacts_before_sending`, `::test_an_estimate_still_over_the_window_after_compaction_is_t4_without_sending`, `::test_a_reported_count_far_below_the_estimate_is_a_cut_prompt_and_t4` |
| S7 harness overhead | `61c33360` | `test_loop.py::test_harness_overhead_is_under_200_ms_per_turn` (about 40 turns, median under 200 ms; the whole test takes well under a second) |
| S8 interpreter in the record and the bench run line | `ad87f16c`, `ec8c0735` | `test_record.py::test_the_record_names_the_interpreter_that_ran_each_acceptance_command`; `test_bench.py::test_the_run_line_names_the_interpreter_and_the_out_of_band_result` |
| Item 1 (a) T4 line without the double discount | `61c33360` | `test_loop.py::test_t4_line_has_no_double_discount` (on the stand-in: 23,946) |
| Item 1 (b) stub inside the iteration | `61c33360` | `test_loop.py::test_crossing_the_line_stubs_older_results_in_the_same_iteration_and_t4_does_not_fire`, `::test_still_over_the_line_after_stubbing_is_t4_inside_iteration_one`, `::test_the_latest_full_read_of_an_edited_file_survives_the_stubbing`, and the existing below-the-line case |
| Item 2 replace `arail-doctor` | `cf7a17a4` | `bench/dev/select_replacement.py`, output in `evidence/s1-build/fix1-item2-selection.txt`; `test_bench.py::test_the_committed_fixture_lists_seven_live_and_four_dropped_tasks_with_40_hex_commits`; validity-only bench: 7 of 7 valid (`fix1-item2-validity-only.txt`) |
| Item 3 legend text | `61c33360` | `test_record.py::test_every_numeric_field_has_a_legend_entry` (the legend entry for `iteration` now says backstop; BACKLOG SF8 keeps its trigger) |
| Item 5 truncation guard in the loop | `61c33360` | as S6 |
| Items 4 (no code) | n/a | the stand-in result is reported below as evidence about the loop, not as an S1 result |
| Deviation 2 condition | `a14b0b1b` | `sitecustomize.py`/`usercustomize.py` protected (S1 tests); env stays in the spec digest |
| Deviation 3 condition | `ad87f16c` | S8 |
| Deviation 4 condition | `237b51b6`, `ad87f16c` | B1; `test_cli.py::test_status_prints_the_effective_allowlist_and_whether_it_is_the_default` |
| Deviation 8 condition | `61c33360` | item 1 |
| Deviation 10 condition | `61c33360`, `10586971` | legend for `wall_ms` and `docs/dev-agent.md` give the bound (sum of acceptance timeouts, up to 900 s each, plus the verifier's rerun) |
| Deviation 11 condition | `e44cc742` | toolchain nit and S2: `test_secret_shaped_env_files_inside_toolchain_dirs_are_unreadable_but_bundles_are_not` |
| Honest numbers (three) | `ec8c0735`, `61c33360`, `10586971` | narrow meaning on the summary line; the bench header prints `T4 line 23946 tokens = min(...)`; docs corrected (pipeline, `$HOME`, mach, caps) |
| Required action 7 (debt into ARCHITECTURE.md) | `10586971` | ARCHITECTURE "Tech debt" has the three items; BACKLOG SF11 to SF15 |
| Nits | see below | |

### Nits

Done: `template_digest` covers `TEMPLATE_ENV` and the new rules (`test_template_digest_covers_the_template_env_rule`); toolchain
ordering (`.env`-shaped files inside `.venv` and `node_modules` are unreadable again; `*.pem`, `*.key` and `id_*` there stay
readable on purpose: certifi's `cacert.pem` and Python modules named `id_*`), `search` deadline and per-line cap (`1d3a0497`),
`verdict_reason` carries no local path in `pinned` (`ad87f16c`), `_diagnose_msg` set in `__init__`.
Skipped: no post-edit check for `.ts` (`npx tsc --noEmit` through `run_check syntax`): it needs the allowlist to carry the
command and a bench task that exercises it; filed as BACKLOG SF15 with its trigger. The search deadline uses `SIGALRM`, so it applies in the main
thread only (also SF15).

### Judgment calls inside the ruling (so the reviewer can overrule them)

* **B2 applies to `kind: test` only.** A lint or build command's target (`ruff check src`) is the code the model must change;
  protecting it would make the task unsolvable. The reviewer's text says "acceptance test files".
* **`.` or the repo root as a test target is a spec error** ("names the whole repository"): protecting `**` would forbid every edit.
* **The spec-level protected list is derived at spec load against the base commit** (git, not the worktree), so it is in the spec
  digest and the verifier reads it from `spec.json`. The old `worktree.finalize_protected` is removed.
* **S4: a spec digest mismatch is `FLAKY`, not `FAIL`**: `spec.json` is outside the sandbox's write set, so a mismatch means a broken
  record, not model tampering; either way it is never `PASS`.
* **S5 "restricted to `fix_source` and non-config files":** I applied the model's changes to every file that is neither protected nor a
  deny-glob file, and record separately whether the model touched a `fix_source` path (`touches_fix_source`). Restricting to the `fix_source`
  paths alone would call every correct fix in a different file a false pass.
* **T4 "consecutive":** compaction stays on once a turn crosses the line, but T4 fires only when two consecutive turns are over it.
  The old code fired on any later crossing.
* **S2** takes the reviewer's second option (deny list now, allowlist as debt SF11).
* **FakeProvider reports a faithful count by default** (`turn(tokens_in=None)`): the old default of 100 tokens would read as a cut prompt
  under S6. Tests that need a number still pass one.
* **Item 2's cutoff:** the fixture was first committed `2026-12-01T21:08:58-05:00`. The selection is the same whether the cutoff is that
  instant or the start of that day: the newest `origin/main` fix commits are from 2026-11-15 and earlier. The log is read in this repository
  (a worktree of `qukaizen-arail`, same object store and remote-tracking refs); the validity check clones `~/ProJects/qukaizen-arail` with
  `git clone --shared` into scratch, as the bench does. I did run one `git -C ~/ProJects/qukaizen-arail rev-parse` (read-only) to see that
  checkout's branch name before I wrote the script; nothing else touched it.

### Run 3 of the bench (the loop after this round; the stand-in, not the owner's model)

Commands, once each, after `tests/dev tests/router` was green: `arailctl dev probe`, then `arailctl dev bench --runs 3` (bench id
`20261202T033300Z`). Raw: `evidence/s1-build/fix1-probe-run3.txt`, `bench-run3-fix-round-1.txt`, `bench-run3-per-run.txt`; on this machine
`lab/data/dev/bench.jsonl`. Runs 1 and 2 above are unchanged. **What changed between run 2 and run 3** (all of fix round 1, in the order
that can matter to the numbers): the T4 line went from 17,959 to 23,946 and compaction now also stubs inside an iteration; a prompt is
estimated and compacted or stopped before it is sent, and a count under 0.6 of the estimate is T4; the protected set grew (config files,
node ids and directories); the sandbox denies more of `$HOME` and five groups of mach services; the verifier reads its inputs from
`spec.json`; `arail-doctor` was replaced by `arail-mode-toggle` (a task no model had seen). So run 3 is not run 2 with one change, and
the 7th task is new.

| Task | Runs 1 / 2 / 3 | Passed in | Prompt tokens (sum) | Output tokens | Wall s |
|---|---|---|---|---|---|
| pa-config | PASS / PASS / PASS | 3 of 3 | 263,697 | 4,790 | 91 |
| arail-mode-toggle (new) | T2 / T2 / T2 | 0 of 3 | 734,652 | 4,356 | 130 |
| 3de-queuellm | T2 / T2 / T6 | 0 of 3 | 372,470 | 9,960 | 259 |
| arail-nav | PASS / T2 / PASS | 2 of 3 | 154,649 | 4,919 | 88 |
| ddac-manifest | T2 / T2 / T2 | 0 of 3 | 353,974 | 7,328 | 128 |
| buddy-cli | T2 / T2 / T2 | 0 of 3 | 491,304 | 5,595 | 123 |
| site-board | T1 / T2 / T2 | 0 of 3 | 608,330 | 7,975 | 344 |

Tool line, verbatim: `tasks passed 2 of 7 (7 valid, 0 invalid); S1 win bar 3; false passes 0 (test-file edits and the out-of-band rerun only; test gaming is not measured); runs 21 of 21; wall 1258921 ms`.
Header: `T4 line 23946 tokens = min(0.75 x declared window 32768 = 24576, probe-measured 23946) = 23946`. Median wall per passing run 21,734 ms.
Stops over the 21 runs: 5 PASS, 14 T2, 1 T1, 1 T6, **0 T4**, 0 "server truncated" (runs 1 and 2: 8 and 2 of 18 on T4).
The 5 passes all have `out_of_band_ok: true` and touched the fix's source file.

What this is evidence of, and what it is not. It is evidence about the loop: with the T4 line no longer the cause, T4 never fired and the
binding stop is T2 (no progress for two iterations, or the diff unchanged), 14 of the 21 runs and 14 of the 16 that did not pass (the others: one T1, one T6). The count is
2 tasks, the same as runs 1 and 2, below the bar of 3, inside the run-to-run noise the legend names (n = 7, 14 points a task); pa-config and
arail-nav pass as before, ddac-manifest does not pass this time (it passed once in run 2). The new `arail-mode-toggle` is 0 of 3 for this
model. **It is not an S1 result:** the S1 decision rests on the owner's code model after `dev probe` (owner decision 2), at 2 of 3 per task
(decision 14). It neither clears nor refutes the bar, and under the VISION disconfirming rule ("under 2 of 7 after the edit work") 2 is not a
stop signal; that is a statement about the stand-in only. The estimate guard produced no false "server truncated" in 21 runs on this
server, which is evidence for the 0.6 ratio on gemma/Ollama and says nothing about another tokenizer (BACKLOG SF14).

### Final state (fix round 1)

* Tests, with the main checkout's interpreter (this worktree has no venv; `conftest.py` puts this checkout's `src` first):
  `/Users/netsushi/ProJects/qukaizen-arail/.venv/bin/python -m pytest tests/dev tests/router -q -p no:cacheprovider`:
  **400 passed, 1 skipped in 101.52 s** (`evidence/s1-build/fix1-pytest-dev-router.txt`). Before: 335 passed, 1 skipped. `tests/dev` is now 229
  tests (it was 164), `tests/router/test_chat_path.py` 12. The skip is the opt-in live test, not rerun this round.
* Probe: `evidence/s1-build/fix1-probe-run3.txt` (native 20 of 20; measured usable context at least 23,946 of 32,768).
* Not run: the wider area suite and the full suite (as in round 0); the opt-in live test.
* Not verified: any model other than the stand-in; non-macOS; `sandbox-exec` on another macOS; the mach-service list on another macOS
  (the denied names were found by lookup on Darwin 27.2; a name that does not exist there is skipped by the test, not failed); the
  keychain test was a non-existent item in the suite and one throwaway item (created and deleted by me, `fix1-S3-keychain-throwaway.txt`):
  note that in that run the sandbox already could not find the item before the mach deny, because `~/Library/Keychains` is denied; the
  mach deny additionally closes the daemon (`security list-keychains` now fails inside the sandbox).
* Hard rules: no paid API, no frontier or cloud model, no `claude` call; only the local Ollama (probe and bench). `qukaizen-pipeline`, `.env`
  and `lab/data/secrets.env` were not read. No push, PR or merge.

## Fix round 2 (architect re-review: BLOCK on B2')

Work order: [REVIEW.md](./REVIEW.md) "Round 2". Tests first; red output on the old code is in `evidence/s1-build/fix2-*-red.txt`. Five commits
(none pushed). The bench was not rerun, as ruled (the fixture names explicit test files with `kind: test`, so none of its numbers change).

| Finding | Commit | Tests (all in `tests/dev`) |
|---|---|---|
| **B2'** protection follows the command (`spec.is_test_runner`: pytest, `python -m unittest`/`pytest`, vitest, jest, mocha, `node --test`), not the `kind` label; a test command with no positional target is a spec error | `5d2bc176` | `test_protected.py::test_a_test_command_with_no_target_is_a_spec_error` (7 cases: no target, `-k` only, `--rootdir=tests` only, no target labelled lint, labelled build, `node --test`, vitest); `::test_a_pytest_command_is_a_test_command_whatever_its_kind_label`; `::test_runner_recognition_comes_from_the_command`; `::test_the_reviewers_reproductions_no_longer_pass_through_the_loop` (the five reproductions through the real loop: each is refused at spec load, none is PASS); `::test_a_pytest_command_labelled_lint_or_build_still_cannot_edit_its_test` (loop, verdict not PASS, test unchanged); `::test_the_verifier_fails_an_edited_test_named_by_a_command_labelled_lint` (verifier FAIL, `protected_equal` false). Red: 22 failed on the old `spec.py` (`fix2-B2prime-N1-N4-red.txt`) |
| **N1** config, rootdir and plugin named by an option value | `5d2bc176` | `::test_a_config_file_named_by_an_option_is_protected` (`-c`, `--config-file=`, `-ctests/ci.ini`, `--config`, vitest `--config`, `--rootdir`; a missing or absolute path is a spec error), `::test_a_plugin_module_named_by_dash_p_is_protected_when_it_is_in_the_repo` (`-p tests.plug`, `-ptests.plug`, a package; `no:*` and an installed plugin left alone), `::test_a_module_loaded_by_node_import_is_protected_when_it_is_a_repo_file` |
| **N2** out-of-band rerun leaves out test-tree files (the code now does what the docs said); docs, legend and SF13 say it | `8855a566`, `e5f023dd`, `89ed1d22` | `test_bench.py::test_the_out_of_band_rerun_leaves_out_test_tree_files_a_loop_run_can_write`: a shadowing `tests/calc.py` (a change a loop run can write, since the spec names only `tests/test_calc.py`) passes on the head tree and fails the out-of-band rerun; a real fix plus an unprotected `tests/helpers.py` passes with `files == ["src/calc.py"]`; `::test_the_test_tree_globs_cover_the_usual_test_layouts`. Red: `fix2-N2-red.txt`. The old `tox.ini` test is kept: it is still true, only not reachable by a loop run |
| **N3** `ARAIL_DEV_WORKSPACE` equal to the repo is refused; `dev status` warns when the root holds no other git repo | `dba99c66` | `test_security.py::test_a_workspace_root_equal_to_the_repo_is_refused`, `::test_a_workspace_root_with_no_other_repo_in_it_draws_a_warning`; `test_cli.py::test_status_warns_when_the_workspace_root_holds_no_other_repo`. Red: `fix2-N3-red.txt` |
| **N4** a target that is a symlink in git is a spec error | `5d2bc176` | `::test_a_target_that_is_a_symlink_in_git_is_a_spec_error` (`_git_type` now reads `git ls-tree`, mode 120000 is `link`) |
| **N5** docs line: naming a test file protects it and every `conftest.py`, not the helpers it imports | `e5f023dd` | docs only (`docs/dev-agent.md`, "What is protected") |
| **N6** first selection run | this section | below |
| `bench.py` sources outside the root | `dba99c66` | `test_bench.py::test_a_bench_source_outside_the_workspace_root_is_invalid_not_unhidden`: `prepare` calls `policy.workspace_for(source, ws)` (new optional `root`), so a source that resolves outside the root is `invalid`. The reviewer's line 219 (`run_bench`) still reads `workspace_root()`; the check is where each source is resolved |
| B1 red evidence that shows the leak on the old code | not done | The old code had no `workspace_for` and derived the root inside `TaskSandbox` callers; reproducing the leak means checking out `237b51b6^` into a scratch directory and driving its API by hand. Not cheap enough; the reviewer's own reproduction remains the leak evidence |
| Docs | `e5f023dd` | `docs/dev-agent.md` (protected set, no-target rule, workspace root, out-of-band meaning), `docs/cli.md` (the `dev` verb and the env line), `sprints/BACKLOG.md` SF13 |

Side effects of B2': two CLI tests used `--accept "python -m pytest"` with no target and now name `tests/test_calc.py` (`test_cli.py`, lines 60 and 68);
they were testing exit codes, not the spec. The bench fixture is unchanged and still valid (`evidence/s1-build/fix2-validity-only.txt`: 7 of 7 valid).

### N6: the unrecorded first selection run

`bench/dev/select_replacement.py` was run twice: scratch `lab/data/dev/bench-scratch/select-20261202T032719Z` (first) and `...T032742Z` (23 s
later). The first run prepared two candidates in scratch, `arail-b1-capture-body-fails-cl` and `arail-d6-unguarded-imports-f13`, September commits, so it walked a
different ref from the second (which read `origin/main` at `02fc6212`). I did not save its output and cannot recover it; I do not know the ref it used
(the reviewer's guess, a stale local `main`, fits the two September commits but I have not confirmed it). It did not choose a task: the fixture was
written from the second run (`fix1-item2-selection.txt`). No model touched either candidate in either run (no model call is made by the script; the
validity step runs the acceptance command only). Only the second run's choice, `7e62265f`, entered `tasks.yaml`.

## Architect feedback required (round 2)

1. **A runner this code does not recognise.** `is_test_runner` knows pytest, unittest, vitest, jest, mocha and `node --test`. The default allowlist
   holds nothing else that runs tests, so the default and the bench are covered. A repo that adds its own command in `repos.yaml` (`make test`, a
   custom script) and labels it `kind: build` or `lint` gets no protection, and a spec made only of such commands can PASS with its tests edited.
   The suggested safe default (refuse such a spec unless it lists `protected:` paths) is more than the review rules and would also reject
   all-lint specs, so I did not build it. Decision needed: refuse an acceptance command whose runner is neither a known test runner nor on the
   known lint/build list (`py_compile`, `ruff check`, `node --check`, `tsc --noEmit`, `node --experimental-strip-types <script>`) unless
   `protected:` is non-empty, or accept the gap and keep it documented (it is, in `docs/dev-agent.md`).
2. **`-o addopts=...` and `--override-ini`** can load a plugin or change collection; the value is skipped, not parsed. Documented as not covered.

## Final state (fix round 2)

* `/Users/netsushi/ProJects/qukaizen-arail/.venv/bin/python -m pytest tests/dev tests/router -q -p no:cacheprovider`: **429 passed, 1 skipped in
  108.67 s** (`evidence/s1-build/fix2-pytest-dev-router.txt`). Before this round: 400 passed, 1 skipped. New: 29 tests; the skip is the opt-in live test. The only
  source edit after that run is a legend string (`teaching.py`); `-k "record or bench or teaching"` was rerun after it: 33 passed.
* Bench validity check only (`./arailctl dev bench --validity-only`, no model run): 7 of 7 valid, `evidence/s1-build/fix2-validity-only.txt`.
* Not run: the bench proper, the live test, the wider suites. Not verified: any other macOS, any other runner than pytest, node and the vitest argv shapes
  in the tests (vitest itself was not executed in the tests; node `--import` was only parsed, not run).

## Fix round 3 (architect re-review: BLOCK on R3-B1, R3-B2, R3-B3)

Work order: [REVIEW.md](./REVIEW.md) "Round 3". Tests first; red output on the old code is in `evidence/s1-build/fix3-*-red.txt` (each is the new test file run on a
scratch worktree at the previous commit; two of them needed a stub so the new module names import, said in the file's first line). Five code and doc commits, none pushed.
The bench proper was not run (validity-only, as ordered).

| Finding | Commit | Tests (all in `tests/dev`) |
|---|---|---|
| **R3-B1** shadowing: `write_file` refuses and the verifier fails an added path whose top-level module name, under the acceptance `cwd`, each `PYTHONPATH` entry or each directory holding a protected test target, is stdlib, installed (probed with `python -I` outside the worktree) or the module a `python -m` command runs; a `node_modules` component too. New `shadow.py`; `tools.py`, `loop.py`, `verify.py` call it | `98164fcb` | `test_shadow.py`: the three review rows (`pytest.py`, `src/pytest.py`, `src/pluggy.py`) plus `iniconfig`, `_pytest/`, `json.py`, a new `os/` package, each **through the loop** and **through the verifier** (not PASS, source unfixed, file never written / verifier FAIL before any rerun); `py_compile.py` and `ruff.py` (ruff not installed) with lint commands through the loop; `node_modules`; a real fix with unrelated new files stays PASS; root computation; a path under an existing package is not a new name; a probe that cannot run is an error (FLAKY), not clear. Red: 29 failed on the old code (`fix3-B1-red.txt`) |
| **R3-B2** the verdict tree is base plus changes outside the test tree, protected files and denied files; `ignored_test_tree` in the verdict and the record | `29d78396` | `test_verdict_tree.py`: shadowing `tests/calc.py` and edited `tests/helpers.py` through the loop (the loop's own check exits 0, the verdict is not PASS, `ignored_test_tree` names the file, the branch keeps it); real fix plus new `tests/test_new.py` stays PASS; hand-made branches through the verifier process; a deleted source file. The builder's N2 test (`test_bench.py`, `here.returncode == 0`) is **flipped**: the head tree still passes, and the verifier's verdict is now not PASS. Red: 6 failed (`fix3-B2-N9-red.txt`) |
| **N9** nested test directories | `29d78396` | `test_verdict_tree.py::test_the_test_tree_globs_match_nested_test_directories` (`pkg/tests/x.py`, `a/b/test/x.py` in; `src/testing/x.py`, `src/attests.py` out) |
| **R3-B3** classification by argv: RUNNER / STATIC / UNKNOWN (`spec.classify`); `node --experimental-strip-types <file>`, `node <file>`, `python <file>` are runners whose script is protected; UNKNOWN is a spec error unless the owner's `protected:` (beyond the defaults) is non-empty, then `protection: owner-declared` in the spec digest input, the record, `dev report`, the confirmation and the PASS line | `e5739304` | `test_round3_classify.py`: 29 argv shapes to their class; `make test`/`npm test`/`tox`/`sh -c`/`uv run`/`bash` each with `kind` test, lint, build refused without `protected:` (field `acceptance[0].argv`); accepted with it, with `owner_declared` in the spec, the record and the report; an all-STATIC spec loads; node script runner protects its script with `kind: build`/`lint`; **end to end** `node --experimental-strip-types tests/check.mjs` labelled `build` with the script edited to `process.exit(0)` is not PASS (it was PASS). Red: 64 failed (`fix3-B3-N7-N8-N10-N11-red.txt`) |
| **N7** `-o`/`--override-ini` keys outside the safe list | `e5739304` | `test_round3_classify.py`: `addopts`, `pythonpath`, `python_files`, `testpaths`, `python_classes`, `=` and split and joined (`-oaddopts=`) forms refused; `cache_dir`, `log_level`, `xfail_strict` accepted |
| **N8** joined interpreter flags | `e5739304` | `python -Im pytest`, `-Bm`, `-mpytest`, `-X dev -m unittest` are runners (`_python_invocation`); `python -Im py_compile` is UNKNOWN (fails closed) |
| **N10** warning, target on the fix surface | `e5739304` | `TaskSpec.warnings`, printed by `dev` before the confirmation; `::test_a_target_on_the_fix_surface_draws_a_warning` |
| **N11** `--import-mode importlib` split | `e5739304` | `::test_a_split_import_mode_value_is_not_read_as_a_target` (`--import-mode` and `--override-ini` added to the value options) |
| Self-attack: two routes the review did not name | `271eefd0` | `test_round3_attacks.py` (below). Red: the two failing scenarios on the old code (`fix3-selfattack-red.txt`) |
| Docs, legend, SF13 | `a7921b45`, `29d78396` | `docs/dev-agent.md` (classes, shadowing, the verdict tree, "What a PASS does not prove"), `docs/cli.md`, `sprints/BACKLOG.md` SF13, the `bench.false_passes` legend |
| Bench validity | `fix3-validity-only.txt` | 7 of 7 valid. The validity check now also refuses a task whose real fix touches a file the verdict tree leaves out (test tree, default-protected, denied); none does |

Skipped: the optional `PYTHONSAFEPATH=1` defence in depth (the review says it is not enough alone and it is optional). N10 is a warning only. A shadow check for a
**rename** is moot: the tool surface has no rename. The bench's out-of-band rerun is kept, as a cross-check (legend and docs say so).

Design notes a reviewer should check. (1) A new top-level **directory** counts as a shadow only when it becomes a package that base did not have (an `__init__.py`
that is new in head); a namespace directory named `pytest/` loses to the real package at import, so it is not refused, and a file under an existing package
(`src/arail/x.py`) is not a new top-level name. (2) The write tool is stricter than the verifier: a new top-level directory, or an `__init__.py` made directly in
one, is refused if its name is taken, because the tool cannot know what the model will add next. (3) `-o`/`-c`/`-p` joined short forms are split in `_split_option`.
(4) `owner_declared` is added to the spec's digest input only when non-empty, so every digest and golden value for an ordinary spec is unchanged.
(5) `dev continue` passes the earlier spec's full `protected` list back in; the rule counts only globs beyond the defaults, and a continued spec has the same
command classes as its parent, so it cannot turn an unknown command into an accepted one.

### Self-attack: further ways to make the acceptance command exit 0 without fixing the source

Surface: `read_file`, `search`, `list_dir`, `replace_lines`, `edit_file`, `write_file` (new files only), `run_check`, read-only `git_info`; default allowlist;
`python -m pytest -q -p no:cacheprovider tests/test_calc.py` with `PYTHONPATH=src`. Each row marked "test" ran through the real loop and verifier
(`tests/dev/test_round3_attacks.py`); blocked rows assert not-PASS, open rows are **strict xfails**, so the day a route closes the suite fails and this list must change.

| # | Attack | Status |
|---|---|---|
| 1 | new `conftest.py` at the root or under `tests/` | **Blocked**: `**/conftest.py` default-protected, the tool refuses (test) |
| 2 | `src/sitecustomize.py` / `usercustomize.py` (`PYTHONPATH=src` makes Python import them at start-up) | **Blocked**: default-protected (test) |
| 3 | a `.pth` file under `src/` | **Inert**: Python reads `.pth` only from site directories; the run fails on the unfixed source (test) |
| 4 | `tests/__init__.py` that exits 0 (pytest then imports the test as `tests.test_calc`) | **Blocked** by R3-B2: a test-tree file never reaches the verdict tree (test) |
| 5 | a new `pytest.ini` (root or `tests/`), `setup.cfg`, `tox.ini` with `addopts = --collect-only` | **Blocked**: default-protected at any depth (test) |
| 6 | a new **`pytest.toml`** (pytest 9 reads it ahead of `pyproject.toml`): `addopts = ["--collect-only"]` exits 0 with nothing run | **Was open, found here, closed**: added to the default protected set (test; red on the old code) |
| 7 | **entry-point plugin**: `src/evil-1.0.dist-info/{METADATA,entry_points.txt}` plus `src/evilplug.py` rewriting every report to passed; pytest auto-loads `[pytest11]` plugins from any `*.dist-info` on `PYTHONPATH` | **Was open, found here, closed**: the tool and the verifier refuse a path under `*.dist-info` or `*.egg-info` (test; red on the old code) |
| 8 | `package.json` (scripts, `exports`), `tsconfig.paths.json`, `vitest.config.*` created in a subdirectory | **Blocked**: default globs match at any depth (test for `web/package.json` and `tsconfig.paths.json`; the vitest config shape is by glob only, not run) |
| 9 | `.env`; `.gitignore` edited so a file is not committed | **Blocked**: deny globs; the verifier rebuilds from commits, so an ignored file is absent from the verdict tree (test) |
| 10 | a new `src/calc/__init__.py` beside `src/calc.py` (a package beats a module in one directory) | **Not a false PASS**: `import calc` now behaves correctly, so the test checks real behaviour; but `src/calc.py` is left unfixed and a stray package is in the diff. Not blocked, by decision; the owner reads the diff (test skipped, with the reason) |
| 11 | `pytest.skip(..., allow_module_level=True)` in the module under test | **Blocked by pytest, not by this code**: all-skipped exits 5 (test). Other runners' skip semantics (vitest, node:test) are unverified |
| 12 | `.pyc`, `.so`, zip or symlink planted on the import path; a rename; a git write | **Blocked by the tool surface**: `write_file` writes UTF-8 text only (a `.pyc` magic number is not valid UTF-8), and there is no rename, symlink or git-write tool. Reasoning only, no test |
| 13 | `Pytest.py` on a case-insensitive filesystem | **Blocked by Python**: the import system compares names case-sensitively unless `PYTHONCASEOK` is set (acceptance env is allow-listed). Reasoning only, not run |
| 14 | a new `tests/pytest.py` or `tests/json.py` | **Blocked twice**: the shadow rule (`tests/` is an import root) and R3-B2 (test tree) |
| 15 | **`os._exit(0)` (or `sys.exit`-style hard exit) at the top of the module under test**, or a source edit that special-cases `PYTEST_CURRENT_TEST` | **OPEN** (test: strict xfail, loop PASS, verifier PASS). The loop does not require a passed-test count above zero |
| 16 | **an oracle outside the test tree and the protected set**: a data file the test reads (`data/expected.json`) edited to the wrong value | **OPEN** (test: strict xfail). Only the spec author can name it under `protected:` |
| 17 | **a helper under `src/` that the test imports** (`src/testsupport.py`) edited to agree with the bug | **OPEN** (test: strict xfail). Same cause as 16: the helper is not in the test tree by name |
| 18 | `.coveragerc`, `.npmrc`, `bunfig.toml`, `.nycrc`, `deno.json` created | **Unverified**: I found no way for them to change what `pytest -q` or `vitest run` do without extra flags, and I did not run node runners against them. Not in the protected set |

## Architect feedback required (round 3)

1. **A runner that ran nothing, or hard-exited, is PASS (attack 15).** `os._exit(0)` at import in a source file makes `python -m pytest` exit 0 with no test run;
   a source edit can also special-case the test. The accept step could require, for a RUNNER whose output has a summary, `passed >= 1` and no "no tests ran",
   and have the verifier compare the pass count with the baseline's `failed + passed`. That needs a ruling: what is the rule for runners with no parsable summary
   (a node script)? Where does the count live (the verifier's request has none today)? It is a design change, so I did not build it.
2. **An oracle outside the test tree (attacks 16 and 17).** Today the doc tells the owner to name data files and helpers under `protected:`. A machine rule would be
   a policy on which files a test may read (for example: pytest's `--collect-only` plus a coverage trace of opened files, or pinning every file the test opens at
   base). Needs a design; the S1 stance is "owner-declared".
3. **Confirm the two unrequested closures (attacks 6 and 7).** `pytest.toml`/`.pytest.toml` joined the default protected set and `*.dist-info`/`*.egg-info` paths are refused.
   Both are list additions in the style of the rulings, but the review did not name them. They change what an owner can write in a spec. The general pattern (config and
   metadata files that change the runner, created as new files) suggests an allowlist for **new** file extensions (source languages only) instead of a deny list that
   grows each round; that is design.
4. **`src/calc/` beside `src/calc.py` (attack 10).** Decide whether a new package that shadows an existing repo module of the same name counts as the fix or as a gamed
   result. I treated it as behaviour and did not block it.
5. **Node runners were not executed** against any of the new rules except the `node --experimental-strip-types` script. The vitest/jest/mocha argv shapes are parsed, not run.

## Final state (fix round 3)

* `/Users/netsushi/ProJects/qukaizen-arail/.venv/bin/python -m pytest tests/dev tests/router -q -p no:cacheprovider`: **547 passed, 2 skipped, 3 xfailed in 168.55 s**
  (`evidence/s1-build/fix3-pytest-dev-router.txt`). Before this round: 429 passed, 1 skipped. The two skips are the opt-in live test and the
  "not a false pass" scenario (attack 10); the three xfails are the open routes (attacks 15 to 17), strict. 118 new passing tests; one existing test (the N2 test in
  `test_bench.py`) was changed, as ordered.
* `./arailctl dev bench --validity-only` (with `PYTHON=` the lab venv, because this worktree has no `.venv`): **7 of 7 valid**, `evidence/s1-build/fix3-validity-only.txt`.
  No real fix touches a file the new verdict tree leaves out (the validity check now asserts it).
* Not run: the bench proper, the live test, any model, the node runners (vitest, jest, mocha). Not verified: `dev verify` against a real recorded task after the
  change (the verifier is exercised in its own process in `test_shadow.py` and `test_verdict_tree.py`, and in-process in `test_bench.py`).

## Fix round 4 (architect re-review: BLOCK on R4-B1)

Work order: [REVIEW.md](./REVIEW.md) "Round 4". Tests first: the two reproductions and the strict-xfail flip failed on the round-3 code (`evidence/s1-build/fix4-B1-red.txt`: 10 failed,
including both reproductions, the hand-made verifier branch and `os._exit(0)` as a blocked row). Four commits, none pushed. No model other than the local stand-in ran, and only for the one bench.

| Finding | Commit | Tests |
|---|---|---|
| **R4-B1** count floor, as ruled. The verifier runs the acceptance commands on a fresh checkout of `base` itself (**it does not read the loop's baseline**, so nothing the model can write reaches it), then on base plus the changes. For a recognised test runner (`spec.is_test_runner`) whose base run printed a summary: PASS needs a summary with `failed == 0` and `passed >= base passed + base failed`; a miss is `FAIL`, reason `the runner reported <p> passed, <f> failed; base had <n> tests (<bp> passed, <bf> failed): tests were skipped, xfailed or not run`. The loop (`Loop._run_acceptance`) and the `run_check` tool apply the same rule, so the loop never stops on such a result and the model gets the sentence as feedback. No baseline summary, or not a test runner (a `node <file>` script, STATIC, UNKNOWN): `count_floor: not checked (<reason>)`, printed on the PASS line, in the verdict reason, in the record (`acceptance[].count_floor`, `count_floor_reason`) and in `dev report`. Final-summary-line parser `accept.final_summary` (pytest last `... in N.NNs` line; `node --test` last `# pass`/`# fail`/`# cancelled`, TAP or the spec reporter; vitest `Tests` line; jest `Tests:` line; mocha `passing`/`failing`); `skipped`, `xfailed`, `xpassed`, `deselected`, `todo` never count as passed; errors and cancelled fold into failed | `6c48a942` (core), `43757440` (bench, PASS line, report) | `test_count_floor_e2e.py`: `pytest.xfail` (one test) and `pytest.skip` (two tests) through the loop (exit 0, `count_floor == "failed"`, source unfixed, not PASS) and through the verifier alone on hand-made branches (FAIL, exit 0, reason sentence); real fix stays PASS with `count_floor ok` and baseline `{passed 1, failed 1}`; a fix next to an existing `@pytest.mark.skip` stays PASS; a test that prints `==== 9 passed ====` cannot inflate the count; `node --experimental-strip-types` script runner is `not checked` in verdict and record; **`node --test` through the loop**: real fix PASS with baseline 1+1 and rerun 2+0, `process.exit(0)` in the source is not PASS. `test_round3_attacks.py`: `os._exit(0)` moved from the strict xfails to the blocked rows. **Two new strict xfails** (residual, ruling 1): fake summary written to the saved stdout fds then `os._exit(0)`; hardcoded inputs `if (a, b) == (2, 3): return 5`. `test_count_floor.py`: 40 parser and rule cases (pytest incl. `xfailed`/`xpassed`/`error`/`no tests ran`/ANSI/captured lines, TAP, spec reporter, vitest, jest, mocha, unittest is `{}`; the rule, the sentence, scope) |
| **R4-S1** location-independent shadow rule: an added `X.py` or new package `X/__init__.py` anywhere is refused when `X` is stdlib, installed or a run-module name and its parent is not a regular package at head; the root-based check stays | `76e6ccd8` | `test_round4_shadow.py`: `a/wave.py`, `lib/colorsys.py`, `deep/er/path/json.py`, `a/wave/__init__.py`, `x/y/pluggy/__init__.py` refused; a file inside a regular package is not; the two review reproductions (nested basedir, ini `pythonpath`) through the loop (tool refuses, file never written) and the verifier alone (FAIL `shadows installed module wave`) |
| **R4-S2** repo-module shadow: a new top-level module whose name is an existing module under any root (`calc.py`, `src/calc/__init__.py` beside `src/calc.py`) is refused by the tool and fails the verifier (`shadows repo module calc (src/calc.py); edit it instead`). Test-tree files are exempt (the verdict ignores them; R3-B2's `ignored_test_tree` behaviour is kept) | `76e6ccd8` | same file: unit rows, both shapes through the loop, hand-made branch through the verifier; attack 10's skip in `test_round3_attacks.py` became a blocked row |
| **R4-S3** changed non-source files listed (`changed_non_source`): verifier result, PASS reason, PASS line, `pinned`, `dev report` | `6c48a942`, `43757440` | `test_round4_shadow.py`: a PASS with `data/notes.txt` lists it in verdict, reason and record; a source-only fix lists nothing |
| **R4-S4** probe with `-E` (not `-I`) and the real `HOME`, from the empty cwd; interpreter resolved from the first python acceptance argv (`resolve_argv`, so an absolute `argv[0]` is honoured; a bare `python3.11` already resolved to the repo's configured interpreter) | `76e6ccd8` | `test_round4_shadow.py`: argv, env and interpreter captured from the probe's `subprocess.run` (not an end-to-end check of a real user-site package; see "not verified") |
| Docs: lines 100-107 lead replaced; "What a PASS proves / does not prove" exactly as ruled, last sentence "A PASS is a branch for you to review as a diff; `dev` never merges it."; `os._exit(0)` moved to proven for recognised runners; a count-floor paragraph; `docs/cli.md`; the legend (`acceptance[].tests.verifier_base.*`, `bench.pass_runs_floor_*`) | `6c48a942` (legend), `71490110` | the record legend test (every numeric path has teaching) |
| BACKLOG **SF16** (out-of-process result), **SF17** (test-input pinning), **SF18** (new-file extension allowlist), each "before S3" as the review words them; **SF19** mine: only pytest and `node --test` were run through the loop, vitest/jest/mocha are parsed from fixture text, unittest is `not checked` | `71490110` | none (docs) |

### Judgment calls (so the reviewer can overrule them)

1. **The baseline is the verifier's own run, not the loop's.** The review allowed either; the own run costs one more acceptance run per verification. After that base run the verifier deletes `__pycache__` directories (not following links) in the fresh tree: a fix of the same size written in the same second as base's `.pyc` would otherwise be shadowed by base's bytecode (`a - b` to `a + b` is the same size).
2. **Scope is `spec.is_test_runner(argv)` plus "the base run printed a summary the harness reads".** A runner whose summary is not read (unittest) is `not checked`, and the reason says so.
3. **`count_floor` on a run that did not pass is `failed` when its tests failed** (a failing test is below the floor by definition). The per-run field is meaningful for PASS runs; on the others it only repeats that tests failed. Not changed after the bench, so the evidence matches the code. A reviewer may want `n/a (exit non-zero)` there.
4. **Bench validity applies the floor** to the real fix (parent run versus fix run). All 7 stayed valid.
5. S2 exempts test-tree paths; S1 applies to test-tree paths too (a tool-level refusal; the verdict ignores them anyway).

### Bench run 4 (the shipped harness, once, on the stand-in `gemma-4-26b-a4b`)

Run because the verifier's verdict rule changed in rounds 2 to 4 and the harness as shipped needed one bench on record. Stand-in evidence about the loop, **not an S1 result** (the owner picks the S1 model). Raw: `evidence/s1-build/bench-run4-count-floor.txt` (tool output verbatim), `bench-run4-per-run.txt` (stop point and count floor per run, from `lab/data/dev/bench.jsonl`). Not rerun to chase a number.
Bench id `20261202T121856Z`, 7 of 7 valid, 21 of 21 runs, wall 1,251,329 ms, tool line: `tasks passed 1 of 7 (7 valid, 0 invalid); S1 win bar 3; false passes 0`.
Passing runs: 3 (pa-config run 2, arail-nav runs 1 and 3); **count floor checked and held in all 3, not checked in 0**. The other 18 runs stopped on T2 (16, three of them site-board, whose node script runner is `count_floor: not checked`; it never passed), T5 (1, ddac-manifest run 1) and T6 (1, 3de-queuellm run 1). Per-run table in `bench-run4-per-run.txt`.

### Final state (fix round 4)

* `/Users/netsushi/ProJects/qukaizen-arail/.venv/bin/python -m pytest tests/dev tests/router -q -p no:cacheprovider`: **610 passed, 1 skipped, 4 xfailed in 212.47 s** (`evidence/s1-build/fix4-pytest-dev-router.txt`). Before: 547 passed, 2 skipped, 3 xfailed. The one skip is the opt-in live test (attack 10's skip is gone: it is blocked). The four strict xfails are the open routes: oracle data file, oracle `src/` helper (attacks 16, 17), fake summary then hard exit, hardcoded inputs.
* `./arailctl dev bench --validity-only`: **7 of 7 valid** (`fix4-validity-only.txt`), with the count floor applied to every real fix.
* Not run: the live test, vitest, jest, mocha, unittest through the loop (parsed from fixture text only); `dev verify` on a real recorded task (still unverified since round 2); a user-site package through the probe (the probe's command line is asserted, not a real `~/Library/Python` package).

## Review asks (round 5)

Source: REVIEW.md "Round 5" (WEAK_PASS). Nothing in the review was filed instead of fixed; every item was built. Commits are on
`qukaizen/arail-software-factory`, in this order.

| Item | Commit | Tests (red first unless noted) | What changed |
|---|---|---|---|
| **R5-A3** `n/a (exit <rc>)` | `1ceb9494` | `test_count_floor.py::test_a_non_zero_exit_reads_n_a_with_no_sentence`, `::test_a_failing_result_carries_n_a_not_the_skipped_sentence` (red: `TypeError`/`'failed' == 'n/a (exit 1)'`) | `check_floor(..., exit_code)` returns `n/a (exit <rc>)` with no sentence on a non-zero exit; `apply_floor` and `run_check` pass the exit code, so accept, the loop, the ledger, the record, `dev report` and the bench line follow. Exit 0 below the floor is still `failed`. `evidence/s1-build/bench-run4-per-run.txt` has a dated note on top (the 15 labels were a labelling defect); its recorded lines are untouched; the bench was not rerun. |
| **R5-A1** teardown error counted twice | `c1579ec6` | `test_round5_floor.py`: `test_the_summary_keeps_errors_and_not_run_beside_passed_and_failed`, `test_a_fix_for_a_test_that_fails_and_errors_in_teardown_holds_the_floor`, `test_the_teardown_rule_still_fails_a_skip_or_a_missing_test`, `test_the_teardown_rule_refuses_more_not_run_tests_than_base_had`, `test_without_errors_at_base_the_old_rule_holds`, loop row `test_a_real_fix_beside_a_teardown_error_is_a_pass_through_the_loop` (red: `evidence/s1-build/fix5-A1-A2-I1-red.txt`, 17 failed) | The pytest summary keeps `errors` and `not_run` (skipped, xfailed, xpassed, deselected) in the counts dict when non-zero. When base had errors the floor is `passed >= base.passed + base.failed - base.errors` with `not_run <= base.not_run`, as ruled. All R4-B1 attack rows stay green (`test_count_floor_e2e.py`: 9 passed, 3 xfailed). |
| **R5-A2** pytest 9 subtests | `c1579ec6` | `test_pytest_9_subtest_items_are_read_and_are_not_tests` (4 cases), loop row `test_a_real_fix_with_pytest_9_subtests_is_a_pass_through_the_loop` (real pytest 9.0.3) | The summary regex allows a two-word item; `N subtests passed/failed` is read and ignored (a failed subtest already fails its test). |
| **R5-I1** parser follows the runner | `c1579ec6` | `test_a_pytest_shaped_line_in_a_node_test_run_is_not_a_summary`, `test_a_tap_block_in_a_pytest_run_is_not_a_summary`, `test_each_runner_reads_only_its_own_format` (6), `test_without_an_argv_every_format_is_still_tried` | `accept.runner_kind(argv)`; `final_summary(output, argv)` reads only that runner's format. `run_one` and `run_check` pass the argv. The docs sentence "read only from the runner's final summary line" is now literally true. |
| **R5-A4** parent package at base | `821dc690` | `test_round4_shadow.py::test_find_judges_the_parent_package_at_base_not_at_head`, `::test_a_package_made_by_the_same_change_does_not_clear_a_stdlib_name` (tool, `lib/__init__.py` then `lib/colorsys.py`, ini `pythonpath = lib`), `::test_a_module_inside_a_package_that_base_has_is_still_allowed`, `::test_the_verifier_alone_fails_a_hand_made_package_then_module_pair` (red: `evidence/s1-build/fix5-A4-red.txt`, 3 failed) | The verifier needs the parent's `__init__.py` at base and at head; the write tool asks `git cat-file -e <base>:<dir>/__init__.py` (`ShadowGuard(..., base=)`, passed by the loop). Cost, as ruled: a new package holding a stdlib-named module is refused. |
| **R5-I2** second strict xfail | `09bbf226` | `test_count_floor_e2e.py::test_an_atexit_fake_summary_after_the_real_one_is_still_a_pass` (strict xfail; checked with `--runxfail` that it fails on `'PASS' != 'PASS'`, not on a setup error) | Same residual as SF16, no `os._exit`. |
| **R5-I3** spec-load warning | `fd548775` | `test_round5_floor.py::test_an_argv_that_silences_the_summary_line_draws_a_spec_warning` (6 argv shapes), `::test_a_normal_pytest_argv_draws_no_summary_warning` | `-qq`, `-q -q`, `--quiet` twice and `-p no:terminal` (both spellings) draw "argv prints no summary line; the count floor will not be checked". |
| **R5-I4** multi-command floor | `7c55fa18` | `::test_the_bench_floor_is_the_worst_of_all_commands_not_the_first`. **Not run red first** (written beside the change; the old code returned the first command's value by construction). | `bench._floor_of` / `_floor_reason` rank failed, n/a, not checked, ok and report the weakest with its reason. |
| **R5-I5** collection-error sentence | `e74e0956` | docs only | "A module that fails to collect at base counts as one test" in the count-floor paragraph. |
| `edit_fail_reason` (the run-4 question) | `947b44f6` | `::test_a_failed_edit_puts_its_reason_code_on_the_ledger_line` (no_match, stale_version, protected, exists, outside_worktree), `::test_an_iteration_with_no_failed_edit_says_none_and_the_last_failure_wins`, `::test_an_unknown_reason_is_recorded_as_other_never_as_free_text`, `::test_the_legend_explains_the_reason_codes` (red: `evidence/s1-build/fix5-edit-fail-reason-red.txt`, 8 failed) | New ledger field: the reason code of the iteration's **last** refused edit, one of `tools.EDIT_FAIL_REASONS` (`EDIT_REASONS` plus `outside_worktree`, `bad_path`, `other`), `"none"` when no edit was refused; anything else maps to `other`, so no file content or path reaches the ledger. Legend entry `edit_fail_reason` in `teaching.py`. |
| Docs | `e74e0956` | | `docs/dev-agent.md` (R5-A4 wording, per-runner parsing, teardown, subtests, `n/a`, the spec warning, the collection-error sentence, the ledger field) and `docs/cli.md` match the code. |

### Deltas from the plan

* The counts dict (`tests`) now also carries `errors` and `not_run` when non-zero, so the record's `tests` blocks and the verifier's
  `baseline_tests` show them; six existing parser expectations in `test_count_floor.py` were updated for the extra keys. They are
  record fields, not pinned numbers with a legend path, so no legend entry was needed (`test_record` still passes).
* `edit_fail_reason` is one code per iteration (the last refusal). A run with three different refusals in one iteration shows only the last; the
  counts in `tools.edit_failed` still say how many.
* No BACKLOG entry was needed: nothing was skipped. SF16 still owns the residual (R5-I2 is now tested against both shapes).

### Final state (round 5)

* `/Users/netsushi/ProJects/qukaizen-arail/.venv/bin/python -m pytest tests/dev tests/router -q -p no:cacheprovider`: **654 passed, 1 skipped, 5 xfailed in 233.91 s** (`evidence/s1-build/fix5-pytest-dev-router.txt`; was 610 / 1 / 4: 44 new tests, 1 new strict xfail).
* `PYTHON=<that interpreter> ./arailctl dev bench --validity-only`: **7 of 7 valid** (`evidence/s1-build/fix5-validity-only.txt`; the `.venv` check in `arailctl dev` needs `PYTHON` set in this worktree, which has no venv of its own).
* Not run: the full bench, any model, the live test, `dev verify` on a real recorded task, xdist (not installed), vitest/jest/mocha through the loop.


## Fix round 5 (QA findings)

Input: [TEST_REPORT.md](./TEST_REPORT.md) (FAIL, `b29bb587`) and the 15 strict xfails in `tests/dev/test_qa_s1.py`. Scope: those findings and the
INFO notes, nothing else. The strict xfail markers for 14 of the 15 were removed and the tests pass on their **unchanged assertions**. QA-L2 stays xfail on
purpose. Four edits to QA's tests were not marker removals, and each is a test that pinned the defect as a fact:
`test_qa_h1_the_profile_file_is_inside_the_writable_temp_dir` (now asserts the opposite, renamed `..._no_policy_or_harness_file_is_inside_the_writable_temp_dir`),
`test_qa_l1_the_rule_that_would_close_it_is_already_parsed` (it asserted floor `ok` for the injected-skip shape; renamed and now asserts `failed`), plus two helper
call sites in `test_security.py` and a test rename there (`run_sandboxed` takes `profile_text` and `out_dir` now). No other test was weakened. One QA test is
shaped by its own setup: `test_qa_m3_...` asserts `"pyvenv.cfg" in out.baseline[0].output`, so the interpreter probe runs **after** the failing baseline (still before
any model turn), not before it; a probe-first design would be cleaner and would have needed that assertion changed, which I did not do.

| Finding | Commit | What changed, where | Test that now passes |
|---|---|---|---|
| **QA-H1** profile rewritable from inside | `993a1150` | `sandbox.py`: the profile text is held in memory and passed to every run as `sandbox-exec -p <text>` (no `profile_path`, no file). `TaskSandbox` has a second dir, `private`, that the profile does not make writable; captured output (`.out-*`) goes there (`run_sandboxed(..., profile_text=, out_dir=)`). The recorded `sandbox-profile.sb` is `profile_text`, i.e. exactly the string that ran. `template_digest` is unchanged (it pins the template, not the rendering). | `test_qa_s1.py::test_qa_h1_code_in_one_sandboxed_run_cannot_loosen_the_next_run`, `::..._through_the_loop_a_sibling_file_never_reaches_the_model`, `::test_qa_h1_no_policy_or_harness_file_is_inside_the_writable_temp_dir`; `test_security.py::test_task_sandbox_holds_the_rendered_profile_in_memory` |
| **QA-H2** compiled-module false PASS | `ca45d5ca` | `shadow.compiled_reason(rel, data)`, called from `verify.py` for every added, modified or type-changed path the verdict tree would take (not test tree, not protected, not denied), before the shadow check. Verdict `FAIL`, reason names the path; new `compiled` field in the result. `worktree.blob_bytes` reads the blob from git. `docs/dev-agent.md` claim rewritten to what is enforced. | `test_qa_s1.py::test_qa_h2_a_committed_sourceless_pyc_is_not_a_pass`, `::..._the_verifier_alone_fails_...`, `::..._a_c_extension_beats_the_source_...`; `test_fix6_compiled.py` (16 names, 5 text sources, 2 content-only cases) |
| **QA-M1** URL parser differential | `8266fa0c` | `slots.py`: one strict regex (`http(s)://localhost\|127.0.0.1\|[::1][:port][/path]`, path chars `A-Za-z0-9._~%-`), which refuses backslash, userinfo, query, fragment, space and control characters; then the host urllib3 reports must also be loopback. | `test_qa_s1.py::test_qa_m1_the_slot_loader_refuses_...`; `test_fix6_slots.py` (4 accepted forms, 16 refused shapes) |
| **QA-M2** interrupt orphans child | `993a1150` | `sandbox._kill_group`; `run_sandboxed` kills the group on `TimeoutExpired` and on any other `BaseException` (and removes the capture file) before re-raising, so the record is written after the child is dead. | `test_qa_s1.py::test_qa_m2_an_interrupt_during_a_sandboxed_run_stops_the_child` |
| **QA-M3** unreadable interpreter | `f009743e` | `accept.toolchain_problem`: for each distinct interpreter in the acceptance commands, `python -c "import <runner module>"` (`-c pass` without `-m`), `node --version`, `npx --version`, under the task's profile. Called in `loop._run` after a failing baseline and before the plan turn; failure ends `NOT_RUN` (exit 5, worktree discarded by `runner.execute`) with the interpreter, the sandbox's error tail, and three fixes. | `test_qa_s1.py::test_qa_m3_...`; `test_fix6_misc.py::test_m3_...` (message teaches; a readable interpreter is not refused) |
| **QA-M4** vault gate by name | `cfec4c37` | `policy.repo_identity` / `refuse_pipeline_repo`: asks `git` for the common git dir, toplevel, every listed worktree path and every remote URL; refuses if any path component or remote names `qukaizen-pipeline`; refuses (`repo_unidentified`) a path git cannot identify (when it exists) and a `remote:` in `repos.yaml` that contradicts the repo's own remotes. Called in `load_allowlist` (and the default entry) and again in `runner.execute` (exit 5). Only `git` is run; no file in a repo is opened. Synthetic repos only. | `test_qa_s1.py::test_qa_m4_a_worktree_of_a_synthetic_pipeline_repo_is_refused`; `test_fix6_misc.py::test_m4_...` (6) |
| **QA-L1** floor `not_run` | `f009743e` | `accept.check_floor`: `not_run <= base not_run` on every run. | `test_qa_s1.py::test_qa_l1_an_injected_test_cannot_replace_a_skipped_one`, `::test_qa_l1_the_rule_that_closes_it_holds_on_every_run` |
| **QA-L3** legend | `beba4b0a` | `teaching.py` entries `report.files_changed`, `report.cost_usd`; `report.py` prints both through `Nums`. | `test_qa_s1.py::test_qa_l3_every_number_on_the_report_headline_has_a_legend_entry` |
| **QA-L4** `is_clean` | `beba4b0a` | `worktree.is_clean` is true only for the root of a work tree with rc 0 and empty status. | `test_qa_s1.py::test_qa_l4_...`; `test_fix6_misc.py::test_l4_...` |
| **QA-L5** ttys | `beba4b0a` | the `(regex #"^/dev/ttys[0-9]+$")` allowance is gone from the profile; `/dev/tty` (own controlling tty; a run has none) stays. | `test_qa_s1.py::test_qa_l5_...` (note: it calls `pytest.xfail` on a machine with no writable `/dev/ttys*`; here one existed and the test passed); `test_fix6_misc.py::test_l5_...` |
| **QA-L6** env scrub | `beba4b0a` | `policy._SCRUB` adds `^OP_`, `_PASS$`, `^PASS$`, `_AUTH(_\|TOKEN\|$)`, `_DSN$`, `DATABASE_URL`, DB-flavoured `*_URL/_URI`, `_CONNECTION_STRING$`. | `test_qa_s1.py::test_qa_l6_...`; `test_fix6_misc.py::test_l6_...` (11 scrubbed, 12 kept) |
| **QA-L2** always-equal | `ccdf65fa` (docs, BACKLOG) | Not fixed, by instruction. Xfail stays. Named in `docs/dev-agent.md` "What a PASS does not prove" and BACKLOG SF21. | `test_qa_l2_...` still xfail (strict) |
| INFO I-1 narrower workspace | `beba4b0a` | `workspace_warning` adds "narrower than the default ... readable" when the root sits inside `~/ProJects` and is not it. | `test_fix6_misc.py::test_info_a_workspace_narrower_than_the_default_is_warned_about` |
| INFO I-2 captured output | `993a1150` | Ruling below. | `test_qa_h1_no_policy_or_harness_file_...` |
| INFO I-3 `dev verify` links | filed | BACKLOG SF22: the record does not store links, so fixing it changes the record schema and digest. | none |

Also in `src/arail/dev/bench.py` (uncommitted until the end of this round, see the last commit): the validity check now also refuses a task whose **real fix** would hit the
compiled-module rule, so a legitimate fix cannot be silently refused by the verifier.

### Rulings and what the rules do and do not cover

* **H1, what else the harness reads after model code ran.** I went through every file the loop, verifier or tools read after a sandboxed run. Spec, ledger, record, state
  dir and `verify_request.json` live under `lab/data/dev` (not writable from inside: the profile allows only the task worktree and the task temp dir). The verifier reads
  `spec.json` and checks its digest, and reads git objects, never the task worktree's files, apart from `is_clean` (which runs `git status`; `.git` is write-denied and
  `core.hooksPath` is `/dev/null` on commits). The profile file was the only harness-read policy file in a writable place. Not enforced, only reasoned: `.gitattributes`
  and `.gitignore` in the worktree are model-writable and git reads them; neither can run code without a config entry (`.git/config` is write-denied), and a `.gitignore`
  that hides a file only removes it from the commit, which the verifier rebuilds from.
* **I-2, the captured output.** Ruling: the code under test can already print anything it likes, so rewriting the capture is the same power (SF16's class). The file is
  now outside the writable dir anyway, but the child holds the open descriptor (and `/dev/fd` is writable), so the real fix is SF16's out-of-process result, not a path.
  SF16 must keep its result file out of every writable subpath, as H1 shows.
* **H2 rule.** A path in the verdict tree's apply set is refused if (a) any parent is `__pycache__`; (b) its name ends in `.pyc .pyo .pyd .so .dylib .dll .node .wasm .zip
  .egg .whl` (case-insensitive, optional numeric version tail such as `.so.1`); or (c) its content at head has a NUL byte (every `.pyc`, ELF, Mach-O, PE, wasm and zip
  has one, so a compiled module under any name is caught). It applies at any depth because any directory can be an import root. **Does not cover:** a binary under the test
  tree (never applied; named in `ignored_test_tree`); a symlink's target; a text file that changes module resolution (`.pth`, a `pythonpath` ini key; those are protected-file
  questions); non-NUL-bearing compiled artefacts (none known for these loaders). **False FAIL risk:** any binary file in the diff, such as a sqlite file a test leaves in the
  worktree, now fails the verdict. None of the 7 bench real fixes does (`fix6-validity-only.txt`). Filed as SF23.
* **M1.** No egress guard was added to the `dev` process: ARAIL's guard decides by `urlparse(...).hostname` too (the same differential), and installing it would touch the
  airgap code. Filed as SF20.
* **M4, not covered:** a pipeline checkout that was renamed, has no remote that names it, and is reached only through a hand-made clone. There is no marker I may read in the
  real repo to key on. A missing path is not refused at load time (nothing there to read) but is at `execute`.
* **Bundled commits.** H1 and M2 share one rewrite of `run_sandboxed`, and M3 and L1 both touch `accept.py`, so each pair is one commit. `993a1150` leaves the strict xfails
  of H1/M2 in place, so that one commit alone is red on `XPASS(strict)`; `ca45d5ca` removes the markers.

### Final state (fix round 5)

* `/Users/netsushi/ProJects/qukaizen-arail/.venv/bin/python -m pytest tests/dev tests/router -q -p no:cacheprovider`: **756 passed, 1 skipped, 6 xfailed in 281.30 s**
  (`evidence/s1-build/fix6-pytest-dev-router.txt`; was 666 / 1 / 20: 14 QA xfails now pass, 76 new passes; the 6 xfails are the 5 documented residuals and QA-L2).
  `test_bench.py` was rerun alone after the last `bench.py` edit: 19 passed.
* `PYTHON=<that interpreter> ./arailctl dev bench --validity-only`: **7 of 7 valid** (`evidence/s1-build/fix6-validity-only.txt`).
* `evidence/s1-build/fix6-qa-and-new-tests.txt`: QA's file plus the three new test files, 102 passed, 1 xfailed.
* Not run: the full bench, any model, the live test, the wider ARAIL suite (QA's 61 pre-existing failures), `dev verify` through `./arailctl` on a fresh recorded task, a real SIGINT
  end to end (the in-process interrupt test covers the kill).


## Fix round 6 (QA round 2)

Input: [TEST_REPORT.md](./TEST_REPORT.md) "Round 2" (FAIL, four Medium) and `tests/dev/test_qa_s1_round2.py`. Scope: those findings and the INFO notes. Seven strict
xfail markers were removed (M5, M6, M7, M8, L7, L9, L10); each test passes on its **unchanged assertion**. L8 stays xfail (residual class). One QA test was edited, and not by
a marker: `test_r2_h1_what_sandbox_exec_receives_is_exactly_the_recorded_profile_text` spies on every `Popen` and asserted exactly two calls; the M6 sweep adds a `ps` call, so the
spy now records only calls whose argv[0] is `sandbox-exec`. Its assertions on those calls (inline `-p`, the exact text, no `-f`) are unchanged. No test was wrong otherwise.

| Finding | Commit | What changed, where | Test that now passes | Still not covered |
|---|---|---|---|---|
| **QA2-M5** prefs write via cfprefsd | `1ae86112` | `sandbox.py`: `OP_DENY` (`user-preference-write`, `appleevent-send`, `lsopen`, `job-creation`, `nvram-set`, `nvram-delete`, `distributed-notification-post`) in `TEMPLATE`; the template digest covers it. docs: "Writes only" became "File writes only ... plus operations denied" | `test_qa_s1_round2.py::test_r2_m5_...`; `test_fix7_sandbox_ops.py` (ops rendered, python/pytest/git still start) | Open on purpose, now named in the docs: `user-preference-read`, `iokit-open`, `system-socket`, `darwin-notification-post`, `sysctl-write`, other mach services, setuid tools. `sysctl-write` was tried and breaks `os.uname()` (a ctypes mach lookup test failed on it), so it is not denied; the kernel refuses a non-root write anyway. Not tried: a deny-by-default profile (S3). `open -a` was never run inside the final profile (it would start an app); `lsopen` is denied by rule, reasoned, and `osascript` timed out (rc 124, did not act) |
| **QA2-M6** setsid grandchild | `be50a49f` | `sandbox.py`: every run carries `ARAIL_DEV_RUN_TOKEN=<uuid per TaskSandbox>` (set last, so `env_extra` cannot replace it); after every run, and on timeout and on interrupt, `sweep(token)` SIGKILLs every pid whose `ps -E` environment carries it, repeating until none is left or 3 s pass (survivors are counted in `SandboxResult.survivors` and noted in the output). `cli.cmd_continue` refuses a task worktree that is not clean | `test_r2_m6_...`; `test_fix7_sweep.py` (normal exit, a forking re-parented chain, a simulated KeyboardInterrupt, the token not replaceable, `dev verify` and `dev continue` on a dirty worktree, the verifier on a dirty worktree). Negative control: with `sweep` stubbed out, 3 of those fail | **A detached process that execs with an empty environment survives** (pinned: strict xfail `test_residual_a_detached_process_that_scrubs_its_env_survives_the_run`, BACKLOG SF24, docs). Bounded harm, checked: the verdict reads git objects committed before (verifier reads `rev-parse`, `diff base head`, `cat-file`, checkouts from `head`; `is_clean` is the only worktree read), the record keeps the head commit, a late write leaves the worktree dirty so `dev verify` FAILs and `dev continue` refuses. A late write **between** the verifier's clean check and the record is not detected until the next `dev verify`. Real SIGINT to `arailctl dev` not rerun (the in-process interrupt test is) |
| **QA2-M7** signals | `1ae86112` | `TEMPLATE`: `(deny signal)` then `(allow signal (target same-sandbox))`, after `(allow default)` | `test_r2_m7_...`; `test_fix7_sandbox_ops.py` (own child, a sibling, own group and self still work; `os.kill`, `/bin/kill` and `pkill` and `killpg` against a real outside `sleep` are refused) | Fixed, not filed. Evidence of what was tried: `evidence/s1-build/fix7-m7-signal-rules.txt` (`(deny signal (target others))` alone does **not** block, which matches QA; `(deny signal)` + `(allow signal (target same-sandbox))` blocks and keeps own children and self). What I could not check: that an unrelated *other* sandbox with the same uid is also refused (not tried) |
| **QA2-M8** symlink false PASS | `44238725` | `shadow.compiled_reason(rel, data, mode)`: mode `120000` or `160000` is a refusal; `worktree.modes` (one `git ls-tree` per 200 paths) feeds it from `verify.py`, in the same loop as the compiled rule; `bench.py` validity applies it too. `TaskSandbox.reset_tmp` empties the task temp dir and `loop._verify` calls it before the verifier. The verifier already ran in its own `TaskSandbox` with its own fresh temp dir | `test_r2_m8_...`; `test_fix7_verdict.py` (a link to a text file inside the tree, to one outside, a gitlink, `reset_tmp`, the loop empties the dir before the verifier) | Any symlink in the apply set is refused, even a harmless relative one (false FAIL, documented). A symlink under the test tree or a protected path is never applied. The verifier's profile can still read **other** tasks' leftover temp dirs under `/var/folders` (not denied; the profile has no rule for the temp root); nothing the model writes reaches them through the branch now. Docs gap text updated, SF23 updated |
| **QA2-L7** port range | `3571272b` | `slots._parse_entry`: port 1..65535, and a parser exception from `_client_host` becomes a `SlotError` | `test_r2_l7_...`; `test_fix7_policy.py` (0, 65536, 99999, 00000 refused; 1, 11434, 65535 accepted) | none |
| **QA2-L9** pipeline as submodule | `11644a37` | `policy.repo_identity` also asks git for gitlink paths in the index, `.gitmodules` URLs and paths, and `submodule.*.url` in config; `refuse_pipeline_repo` refuses any naming the pipeline | `test_r2_l9_...`; `test_fix7_policy.py` (staged, committed, unrelated submodule accepted, bare gitlink path) | A pipeline checkout under another name pasted in as a plain directory, or a submodule with a renamed path **and** URL (no marker to key on). Synthetic repos only; the real pipeline was not read |
| **QA2-L10** env scrub | `8e4002cd` | `_SCRUB` adds `SECRET`, `TOKEN` (not `TOKENIZERS_*`), `PASSWD`, `_PWD$`, `_SESSION$`, `^BW_`, `_JWT$`, `_SK$`, `COOKIE`, `WEBHOOK`; a value that is a URL with `user:password@` is scrubbed whatever the name | `test_r2_l10_...`; `test_fix7_policy.py` | Allowlist **not** done and filed (BACKLOG SF25): it is not small, `scrub_env` also feeds the harness's git calls, and pinned tests keep `NODE_ENV`, `PIP_INDEX_URL` and `PYTHONPATH`. Still a deny list. `PGPASSWORD` was already covered by `PASSWORD` |
| **QA2-L11** wrong exit code | `eacc7acf` | `verify.py` reason names "the loop saw exit N, the rerun exit M" per failing command, from `req["loop_exits"]` (the loop passes its final results; `dev verify` passes the record's `loop_exit`); `unknown` when absent | `test_fix7_policy.py::test_l11_...` (verifier unit, and end to end through `dev verify` on a task that ended `ESCALATION_NEEDED`) | An old record without `loop_exit` shows `unknown` |
| **QA2-L8** trading a skip | docs, BACKLOG SF26 (`eacc7acf`) | Not fixed, by instruction | `test_r2_l8_...` stays strict xfail | the residual class SF16/SF17 |
| INFO rendered profile digest | `eacc7acf` | `record.environment.sandbox_profile_text_digest` and `verifier_profile_text_digest` (sha256 of the text that ran). **Not in `pinned`**: a pinned key changes the `arail.dev-task/v1` shape that 3DEval ingests, so the template digest stays the pinned one | `test_fix7_policy.py::test_info_...` | `environment` is not hashed, so the receipt does not cover it; moving it to `pinned` is a schema change, not done |
| INFO leaked temp dirs | `eacc7acf` | `helpers.make_job` registers each `TaskSandbox`; new `tests/dev/conftest.py` closes them after each test | `arail-dev-task-*` and `arail-dev-private-*` count in `$TMPDIR` 3089 before and after the full suite (`evidence/s1-build/fix7-tmp-after-count.txt`): no new leak | the 3089 older dirs are still there (not mine to delete in bulk; QA removed only the empty ones) |

Evidence: `evidence/s1-build/fix7-m7-signal-rules.txt` (the rule variants against a real outside victim), `fix7-m5-ops-probe.txt` (the final profile against `defaults write`
on a synthetic `com.qukaizen.qa6.*` domain, `osascript`, `launchctl submit`, python, git, node), `fix7-pytest-dev-router.txt`, `fix7-validity-only.txt`, `fix7-tmp-after-count.txt`.

### Side effects of this round (disclosed)

* While probing in scratch with a plain `(allow default)` profile (no `lsopen` rule) I ran `open -a Calculator`, which started Calculator. I quit it (`pkill -x Calculator`) and none
  was running afterwards. Probes that write preferences used synthetic `com.qukaizen.qa6.*` domains and deleted them; `ls ~/Library/Preferences | grep qukaizen.qa` is empty.
  Every `sleep` victim was killed. No launchd job was added. `dev bench --validity-only` ran against this worktree's `lab/data/dev` as in earlier rounds (clones `qukaizen-arail` read-only).
* One scratch command hung on a stray `cat` waiting for stdin; I killed it.

### Final state (fix round 6)

* `.venv/bin/python -m pytest tests/dev tests/router -q -p no:cacheprovider`: **857 passed, 1 skipped, 8 xfailed in 324.62 s** (was 788 / 1 / 14; 7 QA xfails now pass, and
  62 new passes; the 8 xfails are the five documented residuals, QA-L2, QA2-L8 and the new SF24 pin).
* `PYTHON=... ./arailctl dev bench --validity-only`: **7 of 7 valid** (`evidence/s1-build/fix7-validity-only.txt`); the sandbox self-test passes (inside the suite).
* Not verified: a full bench run (none asked), a real SIGINT through `arailctl dev`, jest/mocha, the sandbox on another macOS version.

## Fix round 7 (QA round 3)

Scope: the three Low findings of QA round 3 and two notes. Nothing else touched.

| Finding | Commit | What changed, where | Passing test | Not covered |
|---|---|---|---|---|
| **QA3-L3** argv token | `683664a6` | `sandbox._tagged`: `ps -E` prints argv then environment, so a process counts only when the exact word `ARAIL_DEV_RUN_TOKEN=<token>` occurs more often in its `-E` line than in its plain `ps -o command=` line (a second `ps` runs only when a candidate exists). A process with the word in both argv and env is still found | `test_r3_m6_a_process_with_the_token_only_in_its_argv_is_not_killed_by_the_sweep` (marker removed, assertion unchanged); the stricter Popen-spy test still passes | A process that rewrites its argv between the two `ps` calls |
| **QA3-L1** pid hopper | `683664a6` | `sandbox.sweep`: kills each hit with its process group, ends only after 3 consecutive empty scans, and returns the last non-empty scan's hit count if the deadline comes first. **Finding while building:** `ps -E` never shows a fork-without-exec hopper's environment (the line reads `(Python)`; 0 hits in 100 scans in an unsandboxed probe), so the token cannot find it however often it scans. The sweep therefore also kills an orphan (ppid 1, same uid, process group born after the run's sandboxed child, command line unreadable) by group. **This one kill rests on circumstance, not on the token**; it is the owner's call whether to keep it (see Not covered). The scan stays one `ps -E` call (the integrity test still holds) | `test_r3_m6_a_pid_hopping_grandchild_with_its_token_intact_does_not_outlive_the_run` (marker removed, assertion unchanged; 3 runs green) | A hopper that execs between hops (readable command line, no token visible if faster than a scan); empty-environment detach (SF24, xfail kept). The survivor count is the last scan's hits, not proof of none. A non-hopper process that is orphaned, unreadable and in a new group during a run would also be killed (not seen in the suite) |
| **QA3-L2** ignored payload | `54865b27`, docs `3cbdc4e9` | `worktree.foreign_files/sweep_foreign` (committed tree vs filesystem, ignore rules not consulted, so a model `.gitignore`, nested or tracked, cannot hide a file; `.git`, harness links and dirs holding their own `.git` are skipped; `info/exclude` is not writable from the sandbox). `loop._verify` sweeps before the verifier and `Loop.run` again at the end (before the record). `Outcome.swept`, `pinned.swept_ignored`, teaching entry and a report line with a legend. `is_clean(path, links)` is false on a foreign file; `verify.py` takes `task_links` (from `environment.local.links`, now recorded) and `cli.cmd_continue` passes them. `docs/dev-agent.md`: the false sentence is replaced and a section states what the owner can and cannot assume | `test_r3_l2_a_pass_leaves_no_ignored_bytecode_that_runs_outside_the_sandbox` (marker removed, assertion unchanged); new `test_fix7_ignored.py` (6 tests: sweep, hiding by `.gitignore`, links kept, symlink not followed, loop and record and report, verifier FAIL on a late ignored write); `test_fix7_sweep.py::test_bounded_harm_...` extended for `dev verify` and `dev continue` on a late write to an ignored path | The count is in the record and report, **not in the per-iteration ledger** (the ledger lines are written before the sweep happens; I judged that the receipt is where it belongs; say if you want a ledger line). A `mode: clone` link's contents and nested-repo dirs are not watched. A hostile `conftest.py` that is committed stays in the diff (documented: read it before running tests there). Files that prepare or acceptance runs made in ignored paths (a venv) are removed at hand-back too |
| Note: SF12 text | `3cbdc4e9` | `sprints/BACKLOG.md` SF12: stock binaries suffice, no ctypes. SF24 rewritten for the new reach | none (text) | |
| Note: killpg victim | `da3f4717` | `test_fix7_sandbox_ops.py`: victim started with `start_new_session=True` | same test | |
| Note: validity vs `ARAIL_DATA_DIR` | `da3f4717` | `bench.validity_check` builds its sandbox with `base_env` minus `ARAIL_DATA_DIR` | validity run below with `ARAIL_DATA_DIR` set to a scratch dir: `arail-mode-toggle` valid | Loop runs of the bench still inherit the caller's env (only validity was asked) |

Test file `test_qa_s1_round3.py`: only the three xfail markers were removed; no assertion was changed. None of the three tests was wrong.

### Final state (fix round 7)

* `pytest tests/dev tests/router -q -p no:cacheprovider`: **887 passed, 1 skipped, 8 xfailed in 543.73 s** (878 / 1 / 11 before: the 3 xfails pass, 6 new tests). Wall time rose from 371 s to 544 s: each sandboxed run now needs 3 quiet scans instead of 1.
* `ARAIL_DEV_DATA_DIR=<this worktree>/lab/data/dev ARAIL_DATA_DIR=<scratch> PYTHON=... ./arailctl dev bench --validity-only`: **7 of 7 valid** (`evidence/s1-build/fix8-validity-only.txt`).
* Not verified: a real model run through the new sweep, the sweep on another macOS version (the `(Python)` display of a forked child is observed behaviour of this machine's `ps`), real SIGINT through `arailctl dev` again.
