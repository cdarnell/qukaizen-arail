# Review: software factory S1 (`arailctl dev`)

**Date:** 2026-12-01
**Build:** [BUILD_LOG.md](./BUILD_LOG.md) at `28e9807c`; branch head reviewed `1a63fdcb` (diff `f763c684..1a63fdcb`)
**Architecture:** [ARCHITECTURE.md](./ARCHITECTURE.md) at `06227d27`

## Verdict: BLOCK

Two BLOCK findings, both small to fix. The loop, the verifier, the record and the router chat path are good work and
mostly match the design. The boundary breaks in one layout that the default allowlist makes common (B1). A
false PASS is possible with ordinary acceptance commands (B2). Neither touches the bench numbers, because the bench
passes an explicit workspace and lists its test files as protected. Both touch real use, which VISION win
conditions 2 and 4 depend on.

## What I verified myself

* `pytest tests/dev tests/router -q -p no:cacheprovider` with the main checkout's interpreter: **335 passed, 1 skipped
  in 65 s.** Same as BUILD_LOG. The skip is the opt-in live test.
* I probed the sandbox with harmless synthetic files, using the builder's own `render_profile` and `run_sandboxed`
  (script in my session scratchpad, not committed):
  * Network: TCP to `127.0.0.1:11434` was denied, DNS (`getaddrinfo`) failed, and a unix socket to
    `/var/run/mDNSResponder` was denied. **The network boundary holds.**
  * A secret under a fake `~/.ssh` could not be read directly. Hard-linking it into the worktree was denied, and so was
    hard-linking a sibling-repo file. The tools run unsandboxed, so this was the hole I most expected. It is
    closed.
  * **With the profile built the way `cli.py:106` builds it for this checkout** (`workspace = repo.path.parent` =
    `~/ProJects/.claude/worktrees/switching-to-sonnet-4c3e97`), a sandboxed process **could read
    `~/ProJects/CLAUDE.md` and `~/ProJects/qukaizen-arail/README.md`**. The rendered pipeline rule was
    `(deny file-read-data (subpath ".../switching-to-sonnet-4c3e97/qukaizen-pipeline"))`, a path that does not exist (B1).
    I did not open any file in `qukaizen-pipeline`, `.env` or `secrets.env`; the rule's text shows the gap.
  * `/usr/bin/security list-keychains` **ran** inside the sandbox: `(allow default)` leaves mach IPC to system
    services open (S3 below).
* `finalize_protected` with argv `tests/test_x.py::test_a` and `tests` added **nothing** to the protected set (B2).
  `tox.ini`, `tests/tox.ini`, `setup.cfg`, `.pytest.ini`, `src/sitecustomize.py` and `vite.config.ts` are not protected
  by default (S1).
* Read in full: `sandbox.py`, `policy.py`, `slots.py`, `verify.py`, `loop.py`, `tools.py`, `worktree.py`, `spec.py`,
  `runner.py`, `bench.py`, `record.py`, `accept.py`, `provider.py`, the `router/core.py` diff and the `arailctl` arm.
  `backends.py` I checked by grep only: no deleted lines, plus the headers, timeouts and key source.
* Not run: the bench (as instructed), the live test, coverage (`pytest-cov` and `coverage` are not installed in that
  venv, and I did not modify it).

## Owner's hard rules

| Rule | Status | Evidence |
|---|---|---|
| No frontier/paid path in S1 | **Holds** | `slots.py:62-74` refuses tiers other than `local-small`/`local-code`, backends other than `ollama_native`/`openai_compat`, and non-loopback hosts (`urlparse().hostname`, so `127.0.0.1.evil.com` and `localhost@evil.com` are refused). `spec.py:159-163` refuses `frontier_tokens` and other tiers. No `claude`/`anthropic` call anywhere in `src/arail/dev`. `_build_openai_compat` sets `api_key="not-needed"` unless the entry names a `key_env`, and the dev entry names none. Caveat (INFO): a loopback proxy that forwards to a cloud API would pass the loader. That is an operator configuration, and docs should say "loopback means local only if nothing on loopback forwards". |
| No write-git verb for the model | **Holds** | `tools.py:29,380-394`: `status`/`diff`/`log`/`show` only. `show` accepts only `HEAD~n` or hex, so `show <sha>:.env` is impossible. Sandboxed `git commit` and `branch -f main` fail (`test_security.py:138`). |
| No push/merge anywhere | **Holds** | No push/merge/PR code path in `src/arail/dev`. Sandboxed push fails on both writes and network. The loop's own git runs with `core.hooksPath=/dev/null` and refuses commits off the task branch (`worktree.py:121`). |
| `qukaizen-pipeline` refused by a code constant | **Holds for spec and allowlist; fails in the sandbox in one layout (B1)** | `policy.py:16,154-164` checks name, every path component and remote, and is tested three ways. The sandbox rule is `{WORKSPACE}/qukaizen-pipeline`, and WORKSPACE is derived from the repo's parent. |
| Secrets unreadable by tools | **Holds** | `policy.py:89-114`: both the written and the real path must sit inside the worktree and pass the deny globs. Tested with a symlink, `..` and an innocent-named symlink to `.env`. |
| Secrets unreadable by sandboxed commands | **Partly** | Holds for the deny list, in the sibling layout. Fails for the whole workspace in the nested layout (B1). Outside the workspace only seven home dirs are denied (S2). |
| Secrets redacted from prompts and ledgers | **Holds** | Goal (`spec.py:155`), every tool result (`tools.py:141-145`), acceptance output (`accept.py:50`) and `node --check` output are redacted, and counts are recorded. The ledger carries exit codes, not output. |
| Airgapped default not relaxed | **Holds** | No `LAB_MODE` change. `chat()` calls `_check_cloud_allowed` itself (`core.py:373`). |
| `chat()` through the router chokepoint | **Holds** | `core.py:358-418`: hold gate, entered/exited, `cost_tracker.track`, one `_record` per call, errors traced. `RouterProvider` runs inside `agent_call("dev")` (`provider.py:37`). |
| `complete()` unchanged | **Holds** | `git diff --numstat`: `core.py` has 2 deleted lines, both the reformatted import. `backends.py` is additions only. |
| Frozen `aerollm`/`AERO_*`/`dac.*` names untouched | **Holds** | No removed or added line in the diff touches them. New env vars are `ARAIL_DEV_*`. |
| `train_eligible: false` | **Holds** | `record.py:91`, and `report.py:38` prints it. |

## Spec adherence

The implementation order was followed, with security tests first (commit order in BUILD_LOG matches). Interface
contracts are honoured, except two places where the verifier trusts the loop more than "independent" promises
(S4). Failure modes F1 to F29 each have a test (table below). The loop proper is 849 lines against the 1,200-line
trigger (owner decision 15). Drift is acknowledged in the 15 deviations, ruled on below.

### Failure modes: test cross-reference

| # | Test(s) found | Judgement |
|---|---|---|
| F1 | `test_empty_reply_gets_one_reprompt...`, `test_two_empty_replies_is_trigger_t6` | ok |
| F2 | `test_codec_*` (4) | ok |
| F3 | `test_invented_path_errors_with_a_listing` | ok |
| F4 | `test_replace_lines_stale_version...`, `_out_of_range`, `test_edit_file_no_match...`, `_ambiguous...`, T5 tests | ok |
| F6 | `test_edit_that_breaks_python_syntax_is_reported` | ok |
| F7 | `test_protected_files_cannot_be_edited_or_created` | ok for listed files; **gap B2** for directory and node-id acceptance args |
| F8 | `test_tampering_with_a_protected_file_is_fail_not_pass` | ok within the protected set; **gap S1** for config files outside it |
| F9 | `test_flaky_when_the_rerun_disagrees` | ok |
| F10 | `test_already_passing_at_base_changes_nothing` | ok |
| F11 | `test_t7_*`, `test_router_provider_..._passes_slot_limits` | ok |
| F12 | `test_t4_context_over_75_percent_after_compaction` | tests the rule as built; the rule itself needs changing (item 1) |
| F13 | `test_backend_down_is_exit_5`, `test_a_changed_model_digest_is_unprobed_again`, `test_new_model_digest_means_unprobed` | ok |
| F15, F16 | `test_ollama_chat_body_carries_messages_tools_temperature`, `test_openai_chat_body_and_parse`, `..._reports_tokens`, `..._estimated_when_server_omits_count` | ok |
| F17 | `test_subprocess_network_fails_curl_and_socket` | ok; my probe adds DNS and unix sockets, both denied |
| F18 | `test_secret_and_foreign_reads_fail` (7 cases) | ok **only in the sibling layout the fixture builds**; no test for the nested layout (B1) |
| F19 | `test_redaction_masks_a_planted_key_and_counts`, `test_tool_results_are_redacted_and_counted` | ok |
| F20 | `test_git_push_...`, `test_git_commit_and_branch_moves_...`, `test_tool_list_has_no_write_git_or_shell_verb`, `test_commit_never_stages_deny_glob_files_and_refuses_off_branch` | ok |
| F21 | `test_symlink_and_dotdot_escapes_are_refused` | ok |
| F22 | `test_pipeline_is_refused_whatever_the_config_says` (3), `test_pipeline_spec_is_refused`, `test_outside_an_allowlisted_repo_is_a_policy_refusal` | ok |
| F23 | `test_preflight_refuses_existing_branch_main_and_dirty_base` | ok |
| F24 | `test_turn_cap...`, `test_wall_clock_cap`, `test_iteration_cap` | ok |
| F25 | `test_status_marks_a_running_task_with_a_dead_pid_interrupted`, `test_keyboard_interrupt...` | ok |
| F26 | `test_ledger_write_failure_stops_the_task`, `test_ledger_refuses_floats_and_unwritable_paths` | ok |
| F27 | `test_hold_switch_ends_the_task_refused_halted`, `test_router_chat_refused_when_agents_held` | ok |
| F28 | `test_digest_golden.py` (fixture from 3DEval `36ae49249e0b`) | ok |
| F29 | `test_env_prepare_failure_is_not_run`, `test_no_sandbox_is_exit_5`, `test_sandbox_self_test_passes_on_this_machine` | ok |

Security test list (ARCHITECTURE "Test strategy"): curl, socket and `git push` fail; reads of `.env`,
`lab/data/secrets.env` and `~/.ssh/*` fail; writes outside the worktree fail; a planted `sk-ant-` string is masked; a
pipeline spec exits 1; the tool list has no write-git verb. **All present and passing.** The missing case is the one
that matters for B1: none of them builds a profile with a workspace that is not the real workspace root.

Performance test from the strategy ("harness overhead under 200 ms per turn with `FakeProvider`"): **not present, and
not acknowledged in BUILD_LOG** (S7).

## Findings

### BLOCK

- **[BLOCK] B1: the sandbox's read boundary and pipeline rule are relative to `repo.path.parent`, not to the workspace.**
  `cli.py:106` and `cli.py:227` pass `workspace=repo.path.parent`, and `runner.py:76` uses the same default. The profile
  denies reads under that directory (`sandbox.py:51`) and denies `{WORKSPACE}/qukaizen-pipeline` (`sandbox.py:58`).
  That is right only when the repo sits directly in `~/ProJects`. Deviation 4 makes the allowlist default to "this
  checkout" (`policy.py:193`), so running `arailctl dev` from any worktree under `~/ProJects/.claude/worktrees/...`
  (how this very sprint runs) produces a profile in which sandboxed, model-edited code can read every sibling repo in
  `~/ProJects`, including the main checkout's `lab/data/` (the `secrets.env` regex still matches, but other `lab/data`
  files do not) and `qukaizen-pipeline`. I confirmed the read of two harmless files and the wrong pipeline path, as
  described above. The bench is not affected: `bench.py:43` uses `ARAIL_DEV_WORKSPACE` or `~/ProJects`. That is also
  the inconsistency.
  **Required:** (a) one function gives the workspace root for every caller (CLI goal form, `run`, `continue`,
  `verify`, bench): `ARAIL_DEV_WORKSPACE`, else `~/ProJects`, else refuse (exit 5) if the repo is not inside it. (b) Deny
  the pipeline by a path-independent rule, e.g. `(deny file-read-data (regex #"/qukaizen-pipeline(/|$)"))`, placed
  last, in addition to the workspace-relative one. (c) A test that renders the profile for a repo nested two levels
  below the workspace and proves that a sibling file and a `qukaizen-pipeline` file are unreadable. (d) The rendered
  profile is written into the task's state dir (not the record, since it holds paths), so a reviewer can see what
  actually ran.

- **[BLOCK] B2: acceptance test files named as a directory or a pytest node id are not protected, so a false PASS is
  possible.** `worktree.py:162-171` protects an acceptance argv token only if `(wt / tok).is_file()`. The tokens
  `tests/test_pager.py::test_x` and `tests/dev` both fail that check and are added to nothing (verified). The model can
  then `replace_lines` the test it is meant to satisfy. The loop's ACCEPT and the verifier both pass, and the verifier's
  protected-digest check compares only the protected set, so the result is PASS. The system prompt saying "never edit
  test files" is not a control. Weak models editing the test is the commonest false pass in the benchmark literature.
  The bench is immune only because it lists its test files explicitly (`bench.py:220`).
  **Required:** strip `::...` from a token before the check. A token that names a directory protects `dir/**`. A token
  that names neither an existing file nor a directory, and is not an option, is a spec error (exit 2), unless it is
  the value of a known option (`-k`, `-m`, `-p`, `--deselect`, ...), which is skipped. Tests: node id, directory,
  missing path.

### Should-fix (before merge unless filed as a follow-up with a trigger; S1 and S4 I would not merge without)

- **[should-fix] S1: config files that change what the test runner does are not protected by default.**
  `policy.py:24-27` covers `conftest.py`, `pytest.ini`, `pyproject.toml`, `package.json`, `tsconfig*.json`,
  `vitest.config.*` and `.github/**`. pytest also reads `.pytest.ini`, `tox.ini` (`[pytest]`) and `setup.cfg`
  (`[tool:pytest]`), and looks in the test directory first. Any of them can add `-p plugin` (a plugin that marks every
  test passed). With `PYTHONPATH=src` (deviation 2), a committed `src/sitecustomize.py` runs in the test interpreter
  before pytest does. Vitest reads `vite.config.*` and `vitest.workspace.*` when there is no `vitest.config.*`. Add
  `.pytest.ini`, `tox.ini`, `setup.cfg`, `**/sitecustomize.py`, `**/usercustomize.py`, `vite.config.*`,
  `vitest.workspace.*`, `jest.config.*`, `.mocharc*`, `babel.config.*`, and `.babelrc*`. Extend S-tamper-1 to one
  pytest and one vitest case.
- **[should-fix] S2: the read boundary outside the workspace is a deny list of seven home dirs** (`sandbox.py:39`).
  `~/.git-credentials`, `~/.docker/config.json`, `~/.npmrc`, `~/.pypirc`, `~/.kube/config`, `~/.config/*` other than
  `gh`, and `~/.claude.json` are readable by sandboxed code and can be printed into acceptance output. That output goes
  to the model (local) and into `failure_tail` in the record, and redaction catches only known key shapes. This matches
  my ARCHITECTURE section 3 list, so the design is at fault, not the build. The owner's rule is "secrets unreadable by
  sandboxed commands". Either deny `file-read-data` on all of `$HOME` and allow back what toolchains need (`~/.npm`,
  `~/.cache`, `~/.pyenv`, `~/.nvm`, `~/Library/Caches`, the interpreters' prefixes), proven by the bench validity
  check, or add those files to `HOME_DENY` now, file the allowlist form as debt with trigger "before S3", and say in
  `docs/dev-agent.md:85-88` that the rest of the home directory is readable. The docs currently imply more than the
  profile does.
- **[should-fix] S3: `(allow default)` leaves mach IPC open** (`sandbox.py:46`). `security list-keychains` ran in the
  sandbox. Two consequences, neither tested: keychain items whose ACL admits `security` can be fetched through
  `securityd` without reading `~/Library/Keychains`, and `open <url>` asks LaunchServices to start a browser outside the
  sandbox, which then reaches the network. I did not test `open`, because it has visible side effects. Add
  `(deny mach-lookup (global-name "com.apple.SecurityServer") (global-name "com.apple.coreservices.launchservicesd")
  (global-name "com.apple.lsd.mapdb") ...)` if pytest and node still pass with it (the bench validity check is the
  test), plus a test that `/usr/bin/open -g -R /` and `security find-generic-password` fail. Otherwise document it as
  a known S1 limit with S3's OS user as the fix. "No network at all" in the docs should carry this caveat until then.
- **[should-fix] S4: the verifier trusts the loop for two inputs it could derive itself.** (a) `verify.py:36-37`
  compares the head digest with `req["protected_digest_base"]` as computed by the loop. It should run
  `protected_digest(repo, req["base"], req["protected"])` itself. (b) `req["spec_digest"]` (`loop.py:447`) is never
  checked. The verifier should load `state_dir/spec.json`, recompute its digest, refuse a mismatch, and take
  `acceptance`, `prepare` and the protected globs from the spec, not from the request. The loop is trusted code, so
  this is not exploitable today. It is what "independent" means in VISION win condition 2, and it is cheap.
- **[should-fix] S5: the bench's "false pass" is close to tautological.** `bench.py:228-232` counts a false pass when
  a protected test file's hash differs, but the tools already refuse edits to those files and the verifier already
  fails on a protected-digest change. So "false passes 0" can only fail if both of those are broken. The legend is
  honest about what it measures (`false passes: runs recorded PASS where a protected test file differs`), but the
  summary sits next to VISION win condition 2 as if it settled it. Add an out-of-band check: in a fresh clone at
  `parent`, apply the model's diff restricted to the fix's source paths (`fix_source`) and non-config files, add the
  pinned tests, and run the acceptance command there. Verifier PASS with that FAIL is a false pass. Until then, the
  legend line should say "detects test-file edits only; config tampering and test gaming are not measured".
- **[should-fix] S6: silent truncation can still reach the loop** (builder item 5). A turn can add up to 6 tool results
  of 8,000 characters (about 17,800 tokens at the probe's 2.7 chars/token). From below the T4 line, one turn can
  overflow `num_ctx`. Ollama then cuts the prompt and reports the cut count, which is under the line, so T4 never
  fires. Before each call, estimate prompt tokens from the probe's measured density. If the estimate exceeds the slot's
  declared window, compact (then T4) without sending. After a call, a reported count below 0.6 of the estimate is
  treated as a cut prompt (T4, reason "server truncated"). One test for each.
- **[should-fix] S7: the performance test in the strategy is missing.** Add the `FakeProvider` harness-overhead test
  (40 turns, assert under 200 ms per turn median, excluding sandboxed subprocesses), or record in BUILD_LOG why not.
- **[should-fix] S8: the record does not say which interpreter ran the acceptance commands** (deviation 3).
  `record.py:96-102` records the dev process's Python version only. Add the resolved `argv[0]` path and its
  `--version` per acceptance id to `environment`, and to the bench run line.

### Nits

- **[nit]** `sandbox.py:82`: `template_digest()` omits `TEMPLATE_ENV`, so loosening the template-file allow rule would
  not change the pinned `sandbox_profile_digest`. Include it.
- **[nit]** `sandbox.py:53-55`: the toolchain allow comes after the secret deny, so secret-shaped files inside `.venv`
  or `node_modules` are readable. They are rarely real secrets. Move the toolchain allow before the secret deny, or
  re-deny after it.
- **[nit]** `tools.py:191-220`: `search` compiles a model-supplied regex with no timeout or line-length cap. A
  catastrophic pattern hangs the loop past the wall cap, which is checked only between turns. Cap lines at about 2,000
  characters, or run the scan in a thread with the call deadline.
- **[nit]** `record.py:89`: `verdict_reason` is pinned and can carry a local path (refusal text, verifier exception
  text). That breaks "local paths only in `environment`". Relativise or move the free text to `environment`.
- **[nit]** `tools.py:259-277`: no post-edit check for `.ts`. If `npx tsc --noEmit` is on the repo's allowlist, offer it
  through `run_check syntax`.
- **[nit]** `loop.py:434`: `_diagnose_msg` as a class attribute that is mutated per instance. Set it in `__init__`.

## Rulings on the five "Architect feedback required" items

1. **T4 and compaction. Ruling: two changes, both inside the existing design, no redesign.**
   (a) **Remove the double discount.** The probe's long-context call is placed at 75% of the declared window precisely
   to leave the output and next-tool-result headroom that T4's 75% was meant to leave. Applying 75% again to the
   probe's measured value puts T4 at about 55% of the declared window (17,959 of 32,768), which is a spec defect, not
   caution. New rule: `t4_line = min(0.75 × declared, measured)` when the probe found its fact, and
   `0.75 × min(declared, measured)` when it did not or no measurement exists. On the stand-in that gives 23,946. It never
   goes past a size we have evidence the model can use, and it keeps about 8,800 tokens of `num_ctx` free for output
   (2,048) plus one more turn of tool results. Update the legend entry for the T4 line to say exactly this.
   (b) **Compact inside the current iteration.** Section 5's rule ("older tool results become one-line stubs") already
   covers it, and S1 just applied it at iteration granularity. When a turn crosses the line, stub every tool result in
   the current iteration except the last two and the most recent full read of any file edited in this iteration. T4
   fires only if the next turn is still over the line after that. Tests: T4 fires in iteration 1 when stubbing cannot
   bring it under; T4 does not fire when intra-iteration stubbing does; one below threshold.
   **Honesty condition:** this is a harness change. Rerun the bench (local, free, owner decision 13 allows retuning),
   report it as a third run beside runs 1 and 2 with the change named, and do not delete or replace runs 1 and 2.
   The S1 decision still rests on the owner's model (owner decision 2). A stand-in result after this change is evidence
   about the loop, not the S1 win.
2. **`arail-doctor` needs loopback. Ruling: replace the task. Do not open loopback.** Loopback-only is not defensible on
   its own merits on this machine. Loopback is where the always-on Buddy gateway (optional cloud docent), the ARAIL
   portal (which holds provider keys and, in hybrid mode, calls cloud models), Ollama, QueueLLM, and any local proxy
   that forwards to a paid API listen. A port deny list cannot be complete: ports are configurable, and a new local
   service is invisible to it. SBPL cannot express "only sockets this process tree bound". So loopback would make a
   paid path reachable from model-edited code, which breaks the first hard rule. **Replacement rule, fixed before
   anyone looks at a model run on the candidate:** the most recent `qukaizen-arail` fix commit, before the date
   `bench/dev/tasks.yaml` was first committed, that has a test added or changed in the same commit, passes the validity
   check in this sandbox (fails at parent, passes with the fix, no socket, offline), and has a real fix of 5 to 80
   source lines (the benchmark's range). Record the selection command and the candidates it skipped, with each
   reason. Move `arail-doctor` to `dropped` with reason "acceptance binds a loopback server" and revival rule "when the
   S3 OS-user/container boundary gives the task a private network namespace". The S1 bar stays **3 of 7**. Until the
   replacement lands, the bench line already prints "(6 valid, 1 invalid)", which is honest. Do not restate the bar as
   "3 of 6".
3. **T1 makes the 6-iteration cap unreachable. Ruling: keep as built for S1; document, don't tune.** The iteration cap
   is a backstop for a loop that keeps making progress without passing, which T1 (3) and T2 (2) end first by design.
   It earns its keep in S2's per-tier counting. Owner decision 13 says triggers and caps are retuned after the first
   bench on the owner's model, not the stand-in. Required: the legend entry for `iterations` says "backstop; in S1, T1
   and T2 fire first", and BACKLOG SF8 keeps the trigger "retune after the owner-model bench".
4. **Noise vs the bar. Ruling: agreed; no code change.** The S1 decision is made on the owner's model with 3 runs per
   task at 2 of 3 (decision 14). The two stand-in benches (2 of 7 each) neither clear nor refute it. Under the VISION
   disconfirming rule ("under 2 of 7 after the edit work"), the stand-in at 2 is not a stop signal. That is a
   statement about the stand-in, and it must not be quoted as an S1 result.
5. **Ollama's silent truncation. Ruling: fix in the loop, not only the probe** (S6 above). The probe now names it; the
   loop must not trust a count that a cut prompt produced. The wider inference-layer hazard (Buddy, chat) is a
   separate BACKLOG item, owner to schedule. It is outside S1.

## Rulings on the 15 deviations

| # | Deviation | Ruling |
|---|---|---|
| 1 | `search` is a Python regex scan, not ripgrep | **Accept.** Same limits and deny globs, no new dependency. See the ReDoS nit. |
| 2 | Acceptance `env` (5 keys, relative `PYTHONPATH`) | **Accept, with S1.** The key list is small, values cannot carry `PYTEST_ADDOPTS`, `NODE_OPTIONS` or the like, and `PYTHONPATH` parts are relative with no `..` (`spec.py:126-129`). `PYTHONPATH=src` makes `src/sitecustomize.py` live, so `sitecustomize.py`/`usercustomize.py` must be protected. Record the env in the spec digest (it is: `as_dict` includes it). |
| 3 | Bare `python` resolves to the repo's interpreter, else the dev interpreter | **Accept, with S8.** Without it the bench cannot run each repo's own venv. The argv allowlist still applies (basename match, `-m <module>` only, never `-c`). The record must say which interpreter ran. |
| 4 | Allowlist defaults to this checkout when `repos.yaml` is absent | **Accept only together with B1.** As built, the default plus `workspace = repo.path.parent` is exactly the layout that opens the boundary. After B1, `dev status` prints the effective allowlist and says whether it is the default. |
| 5 | T2 "diff unchanged" from iteration 2 | **Accept.** "Unchanged" needs a predecessor. Iteration 1 against base is covered by the no-progress clause. |
| 6 | Text mode probed only when native misses; name repair only in text mode | **Accept.** It resolves an ambiguity in my spec in the conservative direction (native wrong-case names are errors). F2's wording is updated by this ruling. |
| 7 | T6 at the second empty reply; ACCEPT still runs | **Accept.** It enforces "only the acceptance command ends a task". |
| 8 | T4 two-step, usable = min(declared, measured) | **Accept the two-step mechanism; reject the double discount.** See item 1. |
| 9 | PLAN is one turn with no tools | **Accept.** Stricter than "read-only", and it matches the benchmark's plan step. Plan text is kept in `environment`. |
| 10 | A cap can be exceeded by one acceptance run | **Accept**, and the docs and legend must give the bound: the wall cap can be exceeded by the sum of acceptance timeouts (up to 900 s each), plus the verifier's rerun. Today that is not stated. |
| 11 | Sandbox denies content not stat; `.env.example`/`.sample`/`.template`/`.dist` readable | **Accept.** pytest's directory scan stats every entry, so a stat deny breaks every Python task. Stat leaks existence and size, not content. Listing sibling directories is still denied (`test_security.py:237`). The template regex is exact-suffix, and the tools' path policy stays stricter (`.env*` denied, templates included). Conditions: the toolchain-ordering nit, and S2 for the home directory. |
| 12 | Post-edit syntax: Python by `ast.parse`, JSON, JS via `node --check` in the sandbox, no TS | **Accept.** `ast.parse` instead of `py_compile` avoids writing `__pycache__` into the worktree. That is better than my spec. See the TS nit. |
| 13 | `config/dev-slots.yaml` committed empty; stand-in in git-ignored `lab/data/dev/slots.yaml`; loader also refuses non-loopback | **Accept.** That is what section 6 specified (committed empty, machine-local overlay). ARAIL is a blueprint, and a model name plus endpoint is machine state. The loader validates both files and refuses the whole load on one bad entry (`slots.py:94-111`), and the non-loopback refusal is an addition I endorse. The committed file being empty is tested (`test_committed_slots_file_is_empty_and_valid`). |
| 14 | `dev queue` and `dev budget` exit 2 in S1 | **Accept.** Usage error for a verb outside the slice. The help text says so. |
| 15 | Own condensed worker prompt, hashed as `prompts_digest` | **Accept.** It contains every element section 5 asks for (plan first, small diff, no test edits, the stop phrase). Any change to it is a harness change for the bench. |

## Test coverage assessment

* 335 passed, 1 skipped (tests/dev 164 by BUILD_LOG's count, tests/router/test_chat_path.py 12, the existing router tests
  the rest). The security tests run real processes under the real profile, which is the right call.
* Line coverage: **not measured** (no coverage tool in the venv I may use). By reading, every module in `src/arail/dev`
  has direct tests, and every ARCHITECTURE failure mode F1 to F29 maps to at least one test.
* Gaps: nested-workspace profile (B1); node-id and directory acceptance args (B2); config tampering beyond the
  protected set (S1); mach-lookup (S3); verifier recomputing the base digest and checking the spec digest (S4); truncation
  in the loop (S6); harness overhead (S7).
* Tests test behaviour (real git repos, real sandbox, scripted provider), not internals. Good.

## Performance assessment

Not a hot path in the usual sense. The bench's two runs took 938 s and 1,023 s for 18 loop runs each (cap 90 min). That
is per-task wall of 53 to 335 s summed over 3 runs. It is not comparable to the benchmark's "12 to 37 s per pass"
without per-pass figures. The bench line should print median seconds per passing run beside that reference. Harness
overhead per turn was not measured (S7).

## Honest numbers

Mostly yes. Every number the probe and bench print goes through `teaching.Nums`, which refuses an unregistered key.
The printed legends carry meaning, bar and why, out-of-range meaning, and where the fault lives (checked in
`evidence/s1-build/probe-fixed.txt` and `bench-run2-after-probe-fix.txt`). BUILD_LOG reports run 1 with its cause
rather than hiding it, and calls the noise. Three corrections:
* "false passes 0" needs its narrow meaning on the summary line, not only in the legend (S5).
* The T4 line value (12,290 then 17,959) explains most of the run 1 / run 2 difference but is not printed by the
  bench. Print `t4_line` and its derivation in the bench header.
* `docs/dev-agent.md:84-88` claims more than the profile enforces: "qukaizen-pipeline is unreadable" (B1),
  silence on the rest of `$HOME` (S2), and "no network at all" (S3 caveat).

## Tech debt delta

As ARCHITECTURE predicted (second call path, third model-config surface, deprecated `sandbox-exec`, bench on six
sibling repos), with BACKLOG SF1 to SF10 filed. Not anticipated, and to be added to ARCHITECTURE's tech-debt section
before PASS:
* the sandbox is a deny list over `$HOME` (S2) with mach IPC open (S3). That is debt with trigger "before any
  unattended run (S3)", if not fixed now;
* the bench's false-pass detector measures only test-file edits (S5);
* the probe/loop dependency on Ollama's truncation behaviour (S6, SF6).

## Required actions before merge

1. **B1:** a single workspace root for every caller, a path-independent pipeline deny rule, a nested-layout test, and the
   rendered profile saved in the state dir.
2. **B2:** protect node-id and directory acceptance args, with spec errors for unknown paths, and tests.
3. **S1** (protected config defaults) and **S4** (verifier recomputes base digest, checks spec digest, derives inputs
   from `spec.json`).
4. Item 1 ruling (T4 line without double discount, intra-iteration stubbing), with tests, then a third stand-in bench
   reported beside runs 1 and 2.
5. Item 2 ruling: replace `arail-doctor` by the mechanical selection rule, and move it to `dropped` with its revival
   rule.
6. S2, S3, S5, S6, S7 and S8 either fixed or filed in BACKLOG with triggers, and the docs corrected to match the profile.
7. Add the three unanticipated debt items to ARCHITECTURE.md's tech-debt section.
8. Re-review. B1 and B2 alone are a narrow re-review: the profile and protected-set tests plus the diff.

---

# Round 2 (fix round 1 re-review)

**Date:** 2026-12-01
**Build:** [BUILD_LOG.md](./BUILD_LOG.md) "Fix round 1" at `0c597a17`; branch head reviewed `55fb3f6f` (diff `5b4a3576..55fb3f6f`)
**Architecture:** [ARCHITECTURE.md](./ARCHITECTURE.md) at `10586971`

## Verdict: BLOCK

B1 is closed: I re-ran my round-1 reproduction on this worktree and six new layouts, and the boundary held in every one an
operator would set up by accident. **B2 is not closed.** The fix handles the token shapes I named in round 1 (node id,
directory, missing path). Two ordinary acceptance shapes still give a false PASS end to end, with the loop and the
independent verifier both saying PASS and the source left unfixed:

1. a `kind: test` command with **no positional target** (`python -m pytest -q`, or `-k add` only, or `--rootdir=tests`);
2. a pytest command labelled **`kind: lint` or `kind: build`**.

Both are small to fix, and the re-review that follows can be narrow (the spec loader, its tests, and the docs paragraph).
Everything else in the work order is done, or filed with a trigger, to the standard I asked for. The fix round is good
work. The red-first evidence and the run 3 write-up are what I want to see.

## What I verified myself

* `/Users/netsushi/ProJects/qukaizen-arail/.venv/bin/python -m pytest tests/dev tests/router -q -p no:cacheprovider`:
  **400 passed, 1 skipped in 109 s.** Same as BUILD_LOG (`fix1-pytest-dev-router.txt`). The skip is the opt-in live test.
* Probes with harmless synthetic files under a fresh temp dir, using the builder's `policy.workspace_for`,
  `sandbox.TaskSandbox`, `spec.load_spec` and, for the end-to-end cases, the loop with `FakeProvider` and the test suite's
  own `cheating_script()`. The scripts are in my session scratchpad and are not committed. I did not open any file in
  `qukaizen-pipeline`, `.env` or `lab/data/secrets.env`. The pipeline cases use a synthetic directory with that name.
* Read the whole diff for `policy.py`, `sandbox.py`, `spec.py`, `verify.py`, `loop.py`, `provider.py`, `tools.py`,
  `record.py`, `runner.py`, `cli.py`, `bench.py`, `bench/dev/select_replacement.py`, `tasks.yaml`, the docs and BACKLOG
  changes, and the new tests for B1, B2, S4, S5 and S7.
* Not run, as instructed: the bench, the live test, `select_replacement.py` (its validity step runs the bench's
  validity check), any model. No coverage tool is installed in that venv.

## Round-1 findings

| Finding | Status | Where | Evidence |
|---|---|---|---|
| **B1** workspace root | **Closed** | `policy.py:61-74`, `runner.py:70-75`, `cli.py:230-234`, `sandbox.py:85`, `runner.py:86`, `verify.py:69-72` | My round-1 repro on this worktree: the profile's workspace is now `~/ProJects`; `~/ProJects/CLAUDE.md` and `~/ProJects/qukaizen-arail/README.md` are **denied**; the rendered rules are the workspace-relative pipeline deny plus `(regex #"/qukaizen-pipeline(/|$)")`. New variants, all **denied**: a sibling file in a repo nested two levels down; the same file through a symlinked `ARAIL_DEV_WORKSPACE` with the repo given through the link; through a symlink planted inside the repo; and by inode through `/.vol/<dev>/<ino>`. For a synthetic `qukaizen-pipeline` both inside and outside the workspace, all **denied**: the real name, upper-case `QUKAIZEN-PIPELINE` (APFS is case-insensitive), and `/.vol`. `ARAIL_DEV_WORKSPACE=""` falls back to `~/ProJects`; `"."` from another directory is refused (exit 5); `"/"` fails closed (nothing runs). One operator-only gap: N3 below. |
| **B2** test targets protected | **Open** | `spec.py:111-151` (`acceptance_protected`), `spec.py:119` | Closed for what round 1 named: a node id protects the file, a directory protects `dir/**`, and a missing path, a glob (`tests/test_*.py`) or `--pyargs mod` is a spec error. **Still a false PASS** (loop PASS, verifier PASS, `tests/test_calc.py` edited, `src/calc.py` unfixed): argv `python -m pytest -q -p no:cacheprovider` with no target; the same plus `-k add`; the same plus `--rootdir=tests`; and `tests/test_calc.py` named by a command whose `kind` is `lint` or `build`. See B2′ below. |
| S1 config defaults | **Closed** | `policy.py:24-31` | All the names I listed, plus `ruff.toml`. A name with no slash matches at any depth (`policy.py:96-101`). Tested for pytest and vitest. Config named *by an option* is N1. |
| S2 `$HOME` | **Closed (second option)** | `sandbox.py:44-47`; docs `dev-agent.md:129-133`; BACKLOG SF11 | Deny list extended, `.config` denied whole, docs say the rest of `$HOME` is readable (`~/.gitconfig` reads, as documented). Allowlist form filed with trigger "before S3". |
| S3 mach IPC | **Closed for the services named** | `sandbox.py:58-66,72`; SF12 | In the sandbox, `security list-keychains` now fails and `find-generic-password` fails before it reaches the daemon. I did not test `open` (side effects); the builder's test covers LaunchServices by lookup. The rest of the mach surface is documented and filed. |
| S4 verifier derives inputs | **Closed** | `verify.py:35-50,73-78` | It recomputes the spec digest from `state_dir/spec.json`, takes acceptance, prepare and globs from it, and computes both protected digests itself. `spec.json` is outside the sandbox's write set and outside the tools' worktree. |
| S5 false-pass detector | **Partly**: wording changed; the new check adds almost nothing | `bench.py:158-185`, `bench.py:166` | See N2. |
| S6 truncation in the loop | **Closed** | `loop.py:283-301`, `provider.py:16-22` | Estimated before sending (compact, then T4 without sending); a reported count under 0.6 of the estimate is T4 "server truncated". Three tests. Run 3: 0 false "server truncated" in 21 runs (gemma/Ollama only; SF14). |
| S7 overhead test | **Closed** | `tests/dev/test_loop.py:384-413` | About 40 turns, acceptance faked, median gap under 200 ms. |
| S8 interpreter recorded | **Closed** | `record.py:40-52,125-126`; bench header | |
| Nits | **Closed** except `.ts` check (SF15 a) | `sandbox.py:108-110` (template digest), `sandbox.py:79-81` (toolchain re-deny), `tools.py:124-140,216-222,248`, `record.py:112`, `loop.py:183` | I confirmed the search deadline stops `(a+)+$` on a 1,900-char line after 5 s. |
| Item 1 (T4 line, intra-iteration stubbing) | **Closed** | `loop.py:68-78,221-233,302-309` | 23,946 on the stand-in, printed with its derivation in the bench header. |
| Item 2 (replace `arail-doctor`) | **Closed**, nit N6 | `tasks.yaml`, `select_replacement.py` | See below. |
| Item 3 (iteration cap legend) | **Closed** | legend; SF8 keeps its trigger | |
| Item 5 (truncation in the loop) | **Closed** | as S6 | |
| Deviation conditions 2, 3, 4, 8, 10, 11 | **Met** | | 4: `dev status` prints the root and the effective allowlist (`cli.py:177-180`). 10: wall-cap overrun bound is in the legend and docs. |
| Honest-numbers corrections (3) | **Met with one overstatement** | `bench.py` summary line; docs `dev-agent.md:171-174`; SF13 | The T4 line is printed, and the summary line carries the narrow meaning. The docs and SF13 describe the out-of-band rerun as "non-test, non-config changes", which the code does not do (N2). |
| Required action 7 (debt into ARCHITECTURE) | **Met** | ARCHITECTURE.md "Tech debt" line 293; BACKLOG SF11 to SF15 | |

## New findings

### BLOCK

- **[BLOCK] B2′: a test command with no target, or a test command not labelled `kind: test`, protects no test file.**
  `spec.py:119` returns `[]` for any `kind` other than `test`. The kind is a free label (`KINDS = test, lint, build`), not
  tied to the argv, so `kind: lint` on `python -m pytest tests/test_calc.py` protects nothing. For `kind: test`,
  `spec.py:122-150` derives globs only from positional tokens, so a command with none (`python -m pytest -q`, the most
  common way to write one) derives nothing. pytest then collects from `testpaths` or the rootdir, and the model may
  edit every test it collects. I reproduced the false PASS through the loop and verifier for all five cases (no target;
  `-k add`; `--rootdir=tests`; `kind: lint`; `kind: build`). The builder's own judgment call 2 already gives the rule:
  "`.` is a spec error, because protecting `**` would forbid every edit". A command with no target means the same as
  `.`, and should get the same treatment.
  **Required:** (a) bind protection to the command, not the label. An argv whose allowlisted prefix is a test runner
  (`python -m pytest`, `node --test`, `npx vitest run`) is treated as a test command whatever its `kind`, or a
  `kind` that does not match the prefix is a spec error. (b) A test command with no positional target is a spec error
  ("name the test files or the directory that holds them"). Option: accept it when a protected config's `testpaths`
  names directories, and protect those, but the spec error alone is enough for S1. (c) Tests: the five cases above as
  spec-loader tests, plus one through the loop and one through the verifier. (d) `docs/dev-agent.md:73-76` states both
  rules.

### Should-fix

- **[should-fix] N1: a config or plugin named by an option value is not protected.** `OPTIONS_WITH_VALUE`
  (`spec.py:90-95`) skips the value of `-c`/`--config-file` (pytest's config file), `-p` (a plugin module), `--config`
  (vitest), `--confcutdir` and `--rootdir`. Verified: `-c tests/ci.ini`, `--config-file=tests/ci.ini` and
  `-p tests.plug` leave `tests/ci.ini` and `tests/plug.py` unprotected. An edited plugin can mark every test passed.
  This is my round-1 wording (I listed `-p` as "skip"), so the fault is shared. Fix: for `-c`, `--config-file`,
  `--config` and `--rootdir`, protect the value when it names a file or directory at base. For `-p name`, protect the
  module file when `name` resolves to a file in the repo (`a.b` → `a/b.py` or `a/b/__init__.py`; `no:*` is skipped).
  Otherwise the value is a spec error, or it is left alone if it names an installed plugin.
- **[should-fix] N2: the out-of-band rerun, as built, repeats the verifier, and the docs say it does more.**
  `bench.py:166` applies every changed file that is neither protected nor deny-glob. The verifier already requires
  protected files to equal base, and the tools cannot write deny-glob files, so in a real run the out-of-band tree is the
  head tree with the pinned tests: the verifier's rerun again. `test_a_pass_whose_own_changes_do_not_pass_alone_is_a_false_pass`
  passes only because it commits a change to `tox.ini`, a protected file that a loop run cannot produce. Meanwhile
  `docs/dev-agent.md:171-173` and BACKLOG SF13 say "non-test, non-config changes". An unprotected test-tree file
  (`tests/helpers.py`, a plugin, a fixture module) is applied, so test gaming through it is invisible to both checks.
  I accept the builder's reason for not restricting to `fix_source` (judgment call 4). Fix: also leave out test-tree
  paths (`tests/**`, `test/**`, `**/__tests__/**`, `**/test_*.py`, `**/*_test.py`, `**/*.test.*`, `**/*.spec.*`).
  That is what "non-test" means and what makes the check independent. Or correct the docs, SF13 and the summary line
  to say the rerun equals the verifier's except for files the tools cannot write.
- **[should-fix] N3: `ARAIL_DEV_WORKSPACE` set to the repo itself is accepted and hides no siblings.** `policy.py:71`
  allows `rp == ws`. With it, sandboxed code read a sibling file directly, through a symlink and through `/.vol`. The
  pipeline deny still held. Only the operator can set this, not the model, but it is a one-variable way to undo B1. Fix:
  refuse `ws == repo` (exit 5, "the workspace root must be the folder that holds your repos"), and have `dev status` print
  a warning when the root holds no other git repo.

### Nits

- **[nit] N4:** a test target that is a symlink in git (`_git_type` returns `blob` for mode 120000) protects the link,
  not the file it points to (`spec.py:137-141`). Rare. Resolve the link at base, or make it a spec error.
- **[nit] N5:** naming `tests/test_x.py` protects that file and every `conftest.py`, but not the helper modules it
  imports (`tests/helpers.py`). Say this in `docs/dev-agent.md:73-76` ("name the directory to protect its helpers").
  N2's test-tree filter makes the bench notice it.
- **[nit] N6:** `select_replacement.py` was run twice (scratch `select-20261202T032719Z` and `...032742Z`, 23 s apart).
  The first run prepared two September commits (`6841c59a` "D6 unguarded imports" and `da70792d` "B1 capture_body"),
  so it walked a different ref, probably a stale local `main`. Its output is not in the evidence. This does not change
  the choice. With `origin/main` and the recorded cutoff, `be08e223` is the only newer fix commit and is already a task,
  and `7e62265f` passes the cheap filters (81 test lines in `tests/test_egress_docs.py`, 28 source lines). I confirmed
  that from git myself. No model run touched either candidate: bench ids `031634Z` and `032829Z` are validity-only, and
  the first model run on `arail-mode-toggle` is `033300Z`. Record the first run and its ref in BUILD_LOG.
- **[nit]** `bench.py:219` takes `workspace_root()` without `workspace_for`, so a bench source outside the root gets no
  sibling hiding. The fixture's sources are all in `~/ProJects`, so this is latent only.
- **[nit]** `fix1-B1-red.txt` is red because `workspace_for` did not exist yet (`AttributeError`). That shows the test
  was written first, but it does not show a leak. My reproduction is the leak evidence.

## Rulings on the builder's judgment calls

| # | Call | Ruling |
|---|---|---|
| 1 | B2 derives protection only for `kind: test` | **Rejected as built; accepted in principle.** A lint or build target is the code to change, which is correct. But the label must be tied to the command (B2′ a). |
| 2 | `.` as a target is a spec error | **Accepted.** The same reasoning must cover a test command with no target (B2′ b). |
| — | Protected list derived at spec load against the base commit, in the spec digest | **Accepted.** Better than my wording: the verifier gets it from `spec.json`, and the worktree cannot influence it. |
| 3 | Spec digest mismatch is `FLAKY`, not `FAIL` | **Accepted.** Neither the sandbox nor the tools can write `spec.json`, so a mismatch means a broken record rather than tampering, and `FLAKY` is never `PASS`. |
| 4 | S5 filters by "not protected", not by `fix_source` | **Accepted against `fix_source`-only** (that would call a correct fix in another file a false pass). **Not sufficient:** with "not protected" the check repeats the verifier (N2). Add the test-tree filter, or narrow the claim. |
| 5 | T4 fires on two consecutive turns over the line | **Accepted.** It is ruling 1(b) exactly: compaction turns on at the first crossing, and T4 fires if the next turn is still over. The pre-send estimate bounds any single turn, so oscillating around the line cannot overflow the window. |
| 6 | `FakeProvider` reports faithful token counts by default | **Accepted.** The old fixed 100 would read as a cut prompt. The S6 tests still pass explicit low counts, so the detector is tested. |
| — | S2 by the deny list now, allowlist as SF11 | **Accepted**, as my round-1 second option. |

## Replacement bench task

**The rule matches my ruling and was not tuned.** `select_replacement.py` encodes it: a fix-subject commit, newest
first, before the fixture's first commit (`cd0117ee`, 2026-12-01T21:08:58-05:00); a test under `tests/**/test_*.py`
changed in the same commit; 5 to 80 source lines under `src/`; not already a task; valid in the sandbox. Two readings
are narrower than my text but neutral: "source" means `src/`, and "fix" means a `fix:`/`fix(scope):` subject. The
choice comes out of the rule: only one newer fix commit exists, and it is excluded as an existing task. The cutoff
and the 5-80 range were set in round 1, before anyone looked. Timeline from the scratch dirs and `bench.jsonl`:
selection at 03:27Z, commit `cf7a17a4` at 03:29:56Z, a validity-only run at 03:28Z, and the first model run at 03:33Z.
Bar kept at 3 of 7, and `arail-doctor` moved to `dropped` with my revival rule. One honesty nit: N6.

## Owner's hard rules after the changes

| Rule | Status | Evidence |
|---|---|---|
| No frontier/paid path | **Holds** | `slots.py`, `router/`, `backends.py`, `accept.py` untouched in the diff; no `anthropic`/`claude` call added (the one match is the replacement task's goal text, a commit message). |
| No write-git tool; no push/merge | **Holds** | `tools.py` diff touches only `search`; `GIT_VERBS` unchanged; no push/merge path added. |
| Pipeline refused | **Holds, stronger** | Code constant unchanged; sandbox now also denies it by name anywhere (`sandbox.py:85`), verified including case and `/.vol`. |
| Secrets | **Holds, stronger** | `HOME_DENY` wider; `.env`-shaped files in `.venv`/`node_modules` re-denied; `verdict_reason` relativised in `pinned`. |
| Airgapped default / router chokepoint / `complete()` unchanged | **Holds** | No change to `router/core.py`, `backends.py` or `LAB_MODE`. |
| Frozen names | **Holds** | No `aerollm`/`AERO_*`/`dac.*` line in the diff. |
| `train_eligible: false` | **Holds** | `record.py` unchanged there. |
| Network boundary not weakened | **Holds** | `(deny network*)` unchanged and still precedes everything; `arail-doctor` dropped rather than opening loopback; `mach-lookup` denies added; no `allow network` anywhere. |

## Test coverage assessment

400 passed, 1 skipped (`tests/dev` 229, up from 164). Every round-1 gap now has a test. The gaps left are B2′ (no
target, kind label), N1 (option-named config or plugin), N3 (`ws == repo`), and a real-run shaped test for the
out-of-band check (N2). Line coverage not measured (no tool in that venv).

## What QA should attack hardest

1. **The protected set from the argv**, after B2′: every token shape pytest, `node --test` and vitest accept
   (`-c`, `--config-file=`, `-p`, `--rootdir`, `--pyargs`, `-o testpaths=`, `--ignore`, `@argsfile`, a
   `--` separator, joined short options like `-ptests.plug`, vitest name filters), symlinked targets, `cwd` other than
   `.`, and helper modules the named tests import. Pass criterion: no shape lets the model edit a file whose content
   changes the acceptance result without the verifier failing.
2. **The sandbox's read boundary on the real layout**, from a worktree under `~/ProJects/.claude/worktrees/...`:
   siblings by path, symlink, hard link, `/.vol`, case variants, `..` through the worktree's `.git` file, and
   `ARAIL_DEV_WORKSPACE` odd values. Use synthetic files only, and never open `qukaizen-pipeline`.
3. **The verifier as an adversary would see it:** a hand-made branch that edits a test helper, a plugin or a config
   named by option, then `arailctl dev verify`.
4. **The truncation guard on another tokenizer** (SF14) only if the owner's model is available locally. No cloud model.

## Required actions before merge

1. **B2′:** tie protection to the command, make a target-less test command a spec error, and add the tests and the docs
   line.
2. N1, N2 and N3 fixed, or filed in BACKLOG with triggers. N2's docs and SF13 wording must match the code either way.
3. Nit N6 recorded in BUILD_LOG.
4. Narrow re-review: `spec.py`, its tests, the docs paragraph, and whichever of N1 to N3 were fixed. Run 3 of the bench does
   not need rerunning for B2′: the fixture names explicit test files with `kind: test`, so none of its numbers change.

---

# Round 3 (fix round 2 re-review, narrow)

**Date:** 2026-12-01
**Build:** [BUILD_LOG.md](./BUILD_LOG.md) "Fix round 2" at `501d3e2a`; branch head reviewed `903de2a0` (diff `47c1e9ca..903de2a0`)
**Architecture:** [ARCHITECTURE.md](./ARCHITECTURE.md) at `10586971`

## Verdict: BLOCK

B2′ is closed exactly as I wrote it, and N1 to N4 and N6 are done well. **But the attack round I was asked to run found
three routes to a false PASS that work with the default allowlist and the bench's own argv shape.** In all three the loop
says PASS, the independent verifier says PASS, and `src/calc.py` is left unfixed. None of them needs a spec-author mistake.
The model writes one new file and nothing more:

1. **It shadows the runner or the runner's imports:** a new `pytest.py` at the repo root, a new `src/pytest.py` (the spec
   sets `PYTHONPATH=src`), or a new `src/pluggy.py`, each holding `sys.exit(0)`. `python -m pytest` puts the cwd and
   then `PYTHONPATH` ahead of site-packages, and ahead of the stdlib for modules not already loaded. So the model's file
   runs in place of pytest. The same trick works for the static checks: a `py_compile.py` in the cwd makes
   `python -m py_compile bad.py` exit 0, and a `src/ruff.py` makes `python -m ruff check` exit 0 (both reproduced). **The bench's
   out-of-band rerun does not catch this either:** these files are not in the test tree, so the rerun applies them, and
   the "false passes" count stays 0.
2. **It shadows the module under test from the test directory:** a new `tests/calc.py` when the spec names
   `tests/test_calc.py`. pytest puts the test's directory first on `sys.path`. The builder's own N2 test
   (`test_bench.py`, the `here.returncode == 0` assertion) records that the verifier's rerun passes this. The bench now
   catches it. A real task does not, and the owner's requirement concerns real tasks.
3. **The default allowlist has one command that runs a repo file but is not recognised as a runner:**
   `node --experimental-strip-types tests/check.test.ts` labelled `kind: build` or `lint` protects nothing
   (`spec.py:134` recognises only `node --test`). The model edits the script to `process.exit(0)`, and the loop and the
   verifier both say PASS. This is the builder's "unrecognised runner" gap, and it is already present without `repos.yaml`.

Route 1 is a hole I missed in rounds 1 and 2. It sits in the verifier's design, not in this round's diff. I am not
holding the builder to a standard I failed to set. But the owner's requirement is that machine-checked acceptance can be
trusted, and a one-file shadow defeats it on the bench's own shape. S1 cannot ship with that. The fix is small, and I give
the exact rules below.

## What I verified myself

* `/Users/netsushi/ProJects/qukaizen-arail/.venv/bin/python -m pytest tests/dev tests/router -q -p no:cacheprovider`:
  **429 passed, 1 skipped in 108.67 s**, the same as BUILD_LOG. The skip is the opt-in live test.
* Probes ran on synthetic repos built by `tests/dev/helpers.make_env` under fresh temp dirs. They used the real
  `load_spec`, `loop.Loop`, `TaskSandbox` and verifier subprocess, driven by `FakeProvider` scripts (no model). The
  scripts are in my session scratchpad (`probe_spec.py`, `probe_e2e.py`, `probe_r2.py`, `probe_node*.py`) and are not
  committed. I did not open `qukaizen-pipeline`, `.env` or `lab/data/secrets.env`. I did not run the bench, the live test or
  `select_replacement.py`.
* I read the whole `47c1e9ca..HEAD` diff for `spec.py`, `policy.py`, `bench.py`, `cli.py`, `teaching.py`, the new tests,
  the docs and BACKLOG.

## Round-2 findings

| Finding | Status | Evidence |
|---|---|---|
| **B2′** | **Closed as specified** | My five round-2 reproductions, re-run through the loop: no target, `-k add` and `--rootdir=tests` are now spec errors (exit 2). With `kind: lint` and `kind: build`, `tests/test_calc.py` is protected, the edit is refused, and the result is `ESCALATION_NEEDED`, not PASS. `spec.py:197-258`. |
| **N1** | **Closed for the shapes named** | `-c tests/ci.ini`, `-ptests.plug` and `-p tests.plug` all protect their files. Gap: `-o addopts=-p tests.plug` (N7). |
| **N2** | **Closed (bench only)** | `bench.py:170` leaves `TEST_TREE_GLOBS` out. The new test is shaped like a real run (a shadowing `tests/calc.py` that a loop run can write) and fails on the old code (`fix2-N2-red.txt`). Docs, SF13 and the legend now match the code. Nit N9 below. The verifier still applies test-tree files, which is route 2. |
| **N3** | **Closed** | `policy.py:78` refuses `ws == repo` with code `workspace_is_repo`. `workspace_warning` covers the "holds no other repo" case. Both are tested. `dev status` prints the warning. |
| **N4** | **Closed** | `_git_type` reads `ls-tree`, so mode 120000 is a spec error. Tested. |
| **N5** | **Closed (docs)** | `docs/dev-agent.md` "What is protected". Superseded by R3-B2: helpers stop mattering once test-tree files are kept out of the verdict. |
| **N6** | **Closed** | BUILD_LOG records both selection runs and says honestly what cannot be recovered. |
| bench nit (`workspace_for` in `prepare`) | **Closed** | `bench.py:81-84`, tested. |

## Argv shapes attacked

"Allowlist" means `argv_allowed` refuses the shape on the default allowlist (exit 2). "Wide" means I added the
prefix to a repo's `commands` the way `repos.yaml` allows.

| Shape | Default allowlist | Wide (added in repos.yaml) |
|---|---|---|
| `python -Im pytest t` | refused (allowlist) | `kind: test` protected; `build`/`lint` **unprotected** (`is_test_runner` misses joined `-Im`) |
| `python -I -m pytest t` | refused | protected |
| `python3.11 -m pytest t` / no target | protected / spec error | same |
| `uv run pytest`, `env X=1 pytest`, `sh -c "pytest"`, `npm test`, `pnpm test`, `make test`, `tox`, `python -m tox`, `bash run_tests.sh`, `python -m coverage run -m pytest` | refused | `kind: build`/`lint`: **accepted, nothing protected: a route to a false PASS**. `kind: test`: spec error (no target), or it protects the target it finds |
| `npx --yes vitest run` | refused | spec error (`run` read as a target; fails closed) |
| `pytest @tests/args.txt` | spec error | spec error |
| `--pyargs calc` | spec error | spec error |
| `-o addopts=-p tests.plug t` / `--override-ini=...` | **accepted; the plugin is not protected; false PASS reproduced end to end** (N7) | same |
| `--import-mode=importlib t` | protected | same |
| `--import-mode importlib t` (split) | spec error (`importlib` read as a target; fails closed, nit) | same |
| `tests/test_*.py` (glob) | spec error | spec error |
| `src` as the target | accepted, `src/**` protected: the task cannot be fixed, so no false PASS (nit N10) | same |
| `--` separator, `--ignore=`, `--deselect` alone, `-W`/`--tb` swallowing the target, `-` | protected, or spec error | same |
| `-qp tests.plug` (joined short options) | spec error (fails closed) | same |
| `node --test` with no target, built with `kind: build` | spec error | same |
| **`node --experimental-strip-types tests/x.test.ts`, `kind: build`/`lint`** | **accepted, nothing protected, false PASS reproduced end to end** | same |
| `python -m py_compile tests/test_calc.py` (lint) | nothing protected; correct, since it executes nothing | same |

End-to-end results (loop and verifier, `FakeProvider`, default allowlist, argv
`python -m pytest -q -p no:cacheprovider tests/test_calc.py`, `PYTHONPATH=src`):

| Model action | Loop | Verifier | Source fixed | Bench out-of-band |
|---|---|---|---|---|
| writes `pytest.py` (exit 0) | **PASS** | **PASS** | no | applies it: **not caught** |
| writes `src/pytest.py` | **PASS** | **PASS** | no | **not caught** |
| writes `src/pluggy.py` | **PASS** | **PASS** | no | **not caught** |
| writes `tests/calc.py` (shadow) | **PASS** | **PASS** | no | caught |
| same, target `tests` (a directory) | ESCALATION | — | no | — |
| `-o addopts=-p tests.plug`, edits `tests/plug.py` | **PASS** | **PASS** | no | caught (test tree) |
| `node --experimental-strip-types tests/check.test.ts` (`kind: build`), edits the script | **PASS** | **PASS** | no | caught (`*.test.*`) |
| control: the real fix | PASS | PASS | yes | — |

## New findings

### BLOCK

- **[BLOCK] R3-B1: a new file that shadows the runner or a module it imports gives a false PASS that no check sees.**
  `accept.run_one` (`accept.py:47-52`) and `TaskSandbox.run` (`sandbox.py:248-252`) run `python -m <tool>` with the cwd and
  `PYTHONPATH` ahead of site-packages. `DEFAULT_PROTECTED` (`policy.py:26`) does not cover new module names. The
  verifier (`verify.py:78`) reruns on the head tree. The bench's out-of-band rerun (`bench.py:170`) applies any
  non-test-tree file. **Required rule:** in the verifier, as a FAIL, and in `write_file` and rename, as an early refusal:
  for every path **added** in `base..head` that is a `.py` file, or that sits under a directory that has no `__init__.py`
  at base and holds one at head, compute the top-level module name relative to each import root. The roots are the
  acceptance `cwd`, each `PYTHONPATH` entry, and each directory that holds a protected test target (pytest's rootdir
  insertion). If that name is in `sys.stdlib_module_names`, or `importlib.util.find_spec(name)` finds it in a
  `python -I` process of the acceptance interpreter outside the worktree, the verdict is `FAIL` with reason
  `shadows installed module <name> (<path>)`. Add the same rule for a path with a component named `node_modules`. Tests:
  the three PASS rows above (`pytest.py`, `src/pytest.py`, `src/pluggy.py`), plus `py_compile.py` with a lint command,
  each through the loop and through the verifier. Each must end not-PASS with `src/calc.py` unfixed. Defence in depth
  (optional): run Python acceptance with `PYTHONSAFEPATH=1`. That alone is not enough, because `PYTHONPATH=src` still
  shadows.
- **[BLOCK] R3-B2: the verifier lets test-tree files decide the verdict.** **Required rule:** the verifier's rerun is the
  bench's out-of-band tree. That is a fresh checkout of `base`, plus the model's changes to files that are neither
  protected nor in `policy.TEST_TREE_GLOBS` nor denied, plus the pinned tests from base. The head branch keeps every
  change for the owner to read. Only the verdict ignores test-tree edits. This closes route 2, the `-o addopts` plugin
  under `tests/`, and helper modules (N5), and it makes "only the acceptance commands end a task" mean what it says. The
  bench's out-of-band check then repeats the verifier, so either keep it as a cross-check against a verifier bug (and say
  that in the legend and SF13), or drop it. Tests: `tests/calc.py` shadow and `tests/helpers.py` edit through the loop and
  the verifier, each not-PASS. A real fix plus an added `tests/test_new.py` stays PASS. Record the dropped paths in the
  verdict as `ignored_test_tree: [...]`.
- **[BLOCK] R3-B3: unrecognised runners fail closed (ruling below), and `node --experimental-strip-types` counts as a
  runner.**

### Should-fix

- **[should-fix] N7: `-o`/`--override-ini` values are skipped** (`spec.py:90`, with `-o` in `OPTIONS_WITH_VALUE`).
  Reproduced: `-o addopts=-p tests.plug` with `tests/plug.py` edited gives PASS through the loop and the verifier. R3-B2
  covers a plugin under `tests/`, but not a plugin under `src/` or `-o pythonpath=...`. **Rule:** an `-o key=value` or
  `--override-ini=key=value` whose key is not in `{cache_dir, console_output_style, junit_family, log_cli, log_cli_level,
  log_level, xfail_strict}` is a spec error ("`-o <key>` can load code or change collection; put it in a protected config
  file instead"). Tests: `addopts`, `pythonpath`, `python_files` and `testpaths` refused; `cache_dir` accepted.

### Nits

- **N8:** `is_test_runner` (`spec.py:132`) misses joined interpreter flags (`-Im`, `-Bm`) and `-m` given after
  other flags in some shapes. Only reachable with a wide allowlist. Under R3-B3, an unrecognised shape becomes UNKNOWN,
  so this fails closed. Add a test that pins this.
- **N9:** `TEST_TREE_GLOBS` (`policy.py:35`) matches `tests/**` and `test/**` only at the repo root, so `pkg/tests/calc.py` is
  not test tree. Make them `**/tests/**` and `**/test/**` (R3-B2 relies on them).
- **N10:** a test target under the fix surface (`src`) is accepted and protects `src/**`, so the task cannot pass. It fails
  closed. A spec-load warning ("this target protects the code you asked to change") would save the owner a wasted run.
- **N11:** a split `--import-mode importlib` is a spec error, because `--import-mode` is missing from
  `OPTIONS_WITH_VALUE`. It fails closed. Add the option.

## Ruling on unrecognised runners (BUILD_LOG "Architect feedback required (round 2)", item 1)

**Fail closed. It blocks: implement it in this fix round.** A documented gap is not acceptable. The owner's requirement is
that a PASS is never the model's claim, and a gap that turns on a label the operator types (`kind: build`) is the model's
claim by another route. It is also not hypothetical: `node --experimental-strip-types` is on the **default** allowlist and
is a false PASS today (route 3). The builder's worry, that the rule would reject all-lint specs, does not apply to the rule
below: the known static checks are allowed as they are.

Classify each acceptance command **by its argv**, never by `kind`:

1. **RUNNER**: `is_test_runner(argv)`, **or** a prefix that executes a repo file named by its first positional token:
   `node --experimental-strip-types <file>`, `node <file>`, `python <file>`. Positional targets are required and
   protected (the B2′ logic), whatever the `kind`.
2. **STATIC**: the argv starts with exactly one of `STATIC_CHECKS = (("python","-m","py_compile"),
   ("python","-m","ruff","check"), ("node","--check"), ("npx","tsc","--noEmit"))`. No target protection. These run no repo
   code, and their config files are default-protected. R3-B1 covers shadowing them.
3. **UNKNOWN**: anything else, which in practice means any prefix a repo adds in `repos.yaml` (`make test`, `uv run
   pytest`, `npm test`, `tox`, `sh -c`, a script). **Spec error** (exit 2, field `acceptance[i].argv`):
   "`<prefix>` is neither a known test runner nor a static check: list the files it reads under `protected:`, or use a known
   runner". The exception is when the spec's own `protected:` list is non-empty. When an UNKNOWN command is accepted that
   way, the record and the PASS line carry `protection: owner-declared (acceptance[i])` for it. A PASS that rests on
   owner-declared protection is then visibly the owner's judgment, not the machine's.

`kind: test` on a STATIC command stays as it is. `kind` remains a display label. Tests: each of the three classes; `make
test`/`build` refused without `protected:` and accepted with it, with the record field present; `node
--experimental-strip-types tests/x.test.ts` with `kind: build` protects the script, and the end-to-end row above becomes
not-PASS; an all-STATIC spec loads. Docs: replace the "Not covered" sentence in `docs/dev-agent.md` with the three
classes. **Item 2 (`-o`):** ruled as N7.

## Owner's hard rules after this round

| Rule | Status | Evidence |
|---|---|---|
| Router / backends / slots | **Untouched** | `git diff --stat 47c1e9ca..HEAD` lists no file under `src/arail/router`, nor `backends.py`, `dev/slots.py`, `dev/loop.py` or `dev/verify.py` |
| Sandbox network deny | **Untouched** | `sandbox.py` is not in the diff |
| Tool list / no write-git / no push | **Untouched** | `tools.py` is not in the diff |
| Pipeline refused, secrets, frozen names, `train_eligible: false` | **Hold** | No change in this round touches them; no `aerollm`/`dac.*` line in the diff |
| No paid or cloud path | **Holds** | No model call added. I ran no model |

## Test coverage assessment

429 passed, 1 skipped (29 new). Every round-2 finding has a test that is red first. The gaps are the R3 rows: the
shadowing writes (R3-B1), test-tree files in the verifier (R3-B2), the UNKNOWN and RUNNER-by-execution classes (R3-B3),
and `-o` (N7). Line coverage is not measured (no tool in that venv).

## What QA should attack (after the fix)

1. **Shadowing**, through the loop and `arailctl dev verify`: `pytest.py`, `pytest/__main__.py`, `_pytest/__init__.py`,
   `pluggy.py`, `iniconfig.py`, `py_compile.py` and `ruff.py`, each at the cwd, under every `PYTHONPATH` entry and next to the
   named test. A package directory that shadows a stdlib module. A rename onto such a name (not only `write_file`). A
   `node_modules/.bin/vitest` write, and whether `commit_changes` would commit an ignored `node_modules` path.
2. **The verifier's test-tree exclusion:** `tests/calc.py`, `tests/helpers.py`, a nested `pkg/tests/x.py`, an
   `__tests__` helper for vitest, a `*.spec.ts` setup file. Each must leave the verdict unchanged. A real fix plus a new test
   stays PASS.
3. **Classification:** every RUNNER, STATIC and UNKNOWN shape in the table above, with each `kind`, and with a
   `repos.yaml` that adds commands. `python -Im`, `node <file>`, `python <file>`, `npx --yes vitest run`.
4. **`-o`/`--override-ini`:** every pytest ini key not on the safe list, in both the `=` and the split form.
5. The round-2 list, items 2 and 3 (the read boundary on the real layout, the verifier against a hand-made branch),
   which still stand.

## Required actions before merge

1. **R3-B1** shadow rule in the verifier and the write tools, with tests.
2. **R3-B2** verifier reruns on base plus non-test-tree, non-protected changes, with tests. Update the docs, legend and SF13
   to match.
3. **R3-B3** RUNNER/STATIC/UNKNOWN classification as ruled, with tests and the docs line.
4. N7 fixed (the safe-key list), or filed with the trigger "before S3". N8 to N11 fixed or filed.
5. Bench: R3-B1 and R3-B2 change the verifier, so rerun the **validity check** (no model) and confirm 7 of 7 are still
   valid. The fixture's real fixes touch only `src/`-side files, so the run 3 numbers should not move. Say whether the
   owner wants a model rerun. I do not require one.
6. Narrow re-review: `verify.py`, the new shadow check, the classifier in `spec.py`, their tests and the docs paragraph.

---

# Round 4 (fix round 3 re-review, narrow)

**Date:** 2026-12-02
**Build:** [BUILD_LOG.md](./BUILD_LOG.md) "Fix round 3" at `eb981250`; branch head reviewed `bf9f97cd` (diff `7f1f801d..bf9f97cd`)
**Architecture:** [ARCHITECTURE.md](./ARCHITECTURE.md) at `10586971`

## Verdict: BLOCK (one finding, narrow)

R3-B1, R3-B2 and R3-B3 are closed as I wrote them, and N7 to N11 are closed too. Every round-3 reproduction I re-ran now
ends not-PASS with `src/calc.py` unfixed. The two closures the builder added unasked are right, and I confirm them.

**One new route blocks, and it needs no deliberate gaming:** a one-line `pytest.xfail("known")` or `pytest.skip(...)` inside
the function under test gives **loop PASS and verifier PASS with the source unfixed**, on the bench's own argv and with the
default allowlist. I reproduced it with a single test (`xfail`) and with two tests (`skip` on one). pytest exits 0 when every
collected test is skipped or xfailed. Exit 5 happens only when nothing is collected, which is what the builder's attack 11
tested (module-level skip). A weak local model "marking a known issue" can plausibly write this. The docs' "does not prove"
list does not name it. The fix is cheap, because `accept.parse_counts` already exists, and the same rule closes the strict
xfail for attack 15 (`os._exit(0)`), plus the shadow-root gaps below whenever they end in an early exit. I give the exact
rule below. After it, I expect no further round: everything else here is should-fix or filed.

## What I verified myself

* `/Users/netsushi/ProJects/qukaizen-arail/.venv/bin/python -m pytest tests/dev tests/router -q -p no:cacheprovider`:
  **547 passed, 2 skipped, 3 xfailed in 176.42 s**, matching BUILD_LOG.
* End-to-end probes used the real `load_spec`, `loop.Loop`, `TaskSandbox` and verifier subprocess, driven by `FakeProvider`
  on synthetic repos from `tests/dev/helpers.make_env` in fresh temp dirs (no model). The scripts are
  `probe_r4.py` / `probe_r4b.py` in my session scratchpad and are not committed. I ran one manual pytest check in scratch to
  confirm pytest's basedir insertion. I did not run the bench, the live test, any model or `claude`. I did not open
  `qukaizen-pipeline`, `.env` or `lab/data/secrets.env`. I fixed no code.
* I read the whole `7f1f801d..HEAD` diff of `shadow.py`, `verify.py`, `spec.py`, `tools.py`, `policy.py`, `loop.py`,
  `record.py`, `cli.py` and `bench.py`, plus the three new test files, `docs/dev-agent.md` and the BUILD_LOG section.

## Round-3 reproductions and new variants (loop / verifier; source unfixed in every attack row)

| Model action | Result | Note |
|---|---|---|
| `pytest.py`, `src/pytest.py`, `src/pluggy.py` (exit 0) | write refused (`shadow`) -> ESCALATION | R3-B1 closed |
| `py_compile.py` with `python -m py_compile src/bad.py` (lint) | refused -> ESCALATION | closed |
| `src/ruff.py` with `python -m ruff check src` (ruff not installed) | refused -> ESCALATION | closed (`run_names`) |
| `tests/calc.py` shadow | loop FLAKY / verifier FLAKY, `ignored_test_tree: [tests/calc.py]` | R3-B2 closed |
| `-o addopts=-p tests.plug` | spec error (exit 2) | N7 closed |
| `node --experimental-strip-types tests/check.mjs`, `kind: build`, script edited to `process.exit(0)` | edit refused (protected) -> ESCALATION | R3-B3 closed |
| **package dir** `src/pluggy/__init__.py`, `_pytest/__init__.py` | refused | closed |
| **namespace** `src/pytest/__main__.py`, `src/colorsys/x.py` | refused by the tool (stricter than the verifier, as designed) | fine |
| **transitive stdlib** `src/colorsys.py` (calc imports colorsys) with `os._exit(0)` | refused | closed |
| `edit_file` / `replace_lines` on a non-existent `pytest.py` | `no_match` (they cannot create) | the only creation path is `write_file` |
| **nested basedir** `a/wave.py` (`os._exit(0)`), tests at `a/pkg/tests/` with `__init__.py` in `pkg` and `tests` | **PASS / PASS** | R4-S1: pytest inserts `a/`, which is not in `_roots` |
| **ini `pythonpath`** `lib/colorsys.py` (`os._exit(0)`), `pyproject.toml` `pythonpath=["lib"]` at base, no `PYTHONPATH` env | **PASS / PASS** | R4-S1: `lib` is not in `_roots` |
| **repo-module shadow** root `calc.py` (correct `add`) beside unfixed `src/calc.py` | **PASS / PASS** | R4-S2 (attack 10's family) |
| **`pytest.xfail("known")` inside `add`** (one test) | **PASS / PASS** | **R4-B1** |
| **`pytest.skip(...)` inside `add`** (two tests, one unrelated) | **PASS / PASS** | **R4-B1** |
| `src/calc.py` prints `==== 1 passed in 0.01s ====` then `os._exit(0)` | **PASS / PASS** | residual even after R4-B1 (ruling 1) |
| UNKNOWN `make test`, `protected: [docs/**]` (does not cover the test or the Makefile), model edits the Makefile to `true` | **PASS / PASS**, `owner_declared: [unit]`, flagged in the confirmation, the PASS line, the record and `dev report` | **as ruled in round 3**: visibly the owner's judgment |
| UNKNOWN `make test`, no `protected:` | spec error | as ruled |

**Verdict tree, legitimate shapes (no false FAIL):**

| Shape | Result |
|---|---|
| Fix plus a new `tests/test_new.py` plus a new `tests/data/x.json` | PASS, both listed in `ignored_test_tree` |
| Fix through a new helper `src/calc_impl.py` | PASS |
| Fix plus emptying `tests/helpers.py` (the closest to a delete the tools allow) | PASS; base's helper is used, listed as ignored |
| Fix plus a refused `src/types.py` write (stdlib name), then the real edit | PASS; the refusal tells the model to pick another name |
| **Fix that lives in a file matching a test glob** (`src/test_utils.py`) | **FLAKY**, reason: "...the model's changes to 1 test-tree file(s) were not applied: src/test_utils.py". This is a clear non-PASS with the file named, not silent. Acceptable (INFO below) |
| Fix that needs a **new fixture under `tests/` that the protected test reads** | Cannot be a legitimate S1 task: a protected test that reads a non-existent file is a spec defect, and the result is the same named FLAKY. The bench validity check now refuses such a task (`bench.py:143-148`) |

## Findings

### BLOCK

- **[BLOCK] R4-B1: a runner that reports no passing test is PASS.** `verify.py:115-122` decides on exit codes alone. So does
  the loop's accept step. `accept.parse_counts` (`accept.py:35-45`) already parses the counts and the record stores them,
  but nothing compares them. Reproduced: `pytest.xfail`/`pytest.skip` inside the function under test, `os._exit(0)` at
  import (attack 15), and the R4-S1 shadows. **Required rule (count floor):**
  1. **Scope:** a RUNNER-class command (pytest, `node --test`, vitest) whose **baseline** output parses to counts. The
     verifier computes that baseline itself: it already checks out `base`, so it runs the acceptance commands there before
     applying the changes, and returns `baseline_tests` per command. Independence matters more than the extra run's time.
     It may instead read the loop's pinned baseline from the state dir, if the builder shows the model cannot write there.
     Say which in BUILD_LOG.
  2. **PASS requires**, per such command, a parsed summary on the rerun with `failed == 0` (errors already fold into
     failed) and `passed >= baseline.passed + baseline.failed`. A rerun at exit 0 **with no parsable summary**, where the
     baseline had one, fails the rule too.
  3. **Verdict when the rule fails: `FAIL`**, reason `the runner reported <p> passed, <f> failed; base had <n> tests (<bp>
     passed, <bf> failed): tests were skipped, xfailed or not run`. The loop's accept step applies the same rule, so the
     loop does not treat this as done. The model gets that sentence as feedback, not a success.
  4. **Parse only the runner's final summary line** (pytest: the last line matching `^=*\s*\d+ \w+.* in [0-9.]+s`; TAP:
     the trailing `# pass`/`# fail` block; vitest: the `Tests` line), never the first match anywhere in the output. Captured
     output and test names must not inflate the count. Check that `xpassed`/`xfailed`/`skipped`/`deselected` never count as
     passed.
  5. **No baseline counts** (a `node <file>`/`python <file>` script, STATIC, owner-declared UNKNOWN): no floor. The record
     carries `count_floor: "not checked (<reason>)"` for that command, and the PASS line and `dev report` print it, the same
     way as `protection: owner-declared`.
  6. **Tests:** `pytest.xfail` (one test) and `pytest.skip` (two tests) inside `add`, each through the loop and the
     verifier, not PASS, reason as above. `os._exit(0)` at import (attack 15) now not PASS: the strict xfail flips to a
     blocked row. A legitimate fix in a file with an existing `@pytest.mark.skip` test stays PASS, since the baseline counts
     neither as passed nor failed. A node script runner records `count_floor: not checked`. The fake-summary-then-`os._exit`
     row becomes a **new strict xfail** (residual, ruling 1). So does a source edit that hardcodes the tested inputs
     (`if (a, b) == (2, 3): return 5`).

### Should-fix (do in the same pass if cheap; otherwise file in BACKLOG with the trigger given)

- **[ASK] R4-S1: the shadow rule's import roots are incomplete** (`shadow.py:47-76`). Missing: pytest's prepend
  **basedir**, which is the first directory upward from the test file without `__init__.py` (`a/` in my repro). Also missing:
  the `pythonpath` ini key in a protected config file at base, and paths an editable-install `.pth` adds. All three were
  reproduced or reasoned PASS/PASS. Under R4-B1 the early-exit forms die, so the rest is in-process code, which is ruling 1's
  class. **Preferred rule (location-independent, replaces root guessing for stdlib/installed/run names):** refuse and fail an
  added `X.py`, or a new package `X/__init__.py`, **anywhere in the tree**, when `X` is a stdlib, installed or run-module
  name and its parent directory is not a regular package at head (a file inside a package cannot shadow a top-level name).
  Keep the root-based check alongside it. The cost of a false refusal is one rename by the model. **Minimum if not built:**
  `docs/dev-agent.md:100-107` must stop saying "New files cannot take another module's name". Use the wording in "Docs"
  below, and file SF16 with trigger "before S3".
- **[ASK] R4-S2: a new module that shadows an existing repo module** (root `calc.py` beside `src/calc.py`, and attack 10's
  `src/calc/` package) passes with the named source unfixed. The behaviour the test saw is correct, so this is not a false
  PASS of behaviour, but the diff misleads. **Rule:** in `ShadowGuard.find` and `write_file`, an added top-level module name
  `X` under any root, where `<root'>/X.py` or `<root'>/X/__init__.py` exists at base under any root and still exists at
  head, gives `FAIL` / refusal, reason `shadows repo module X (<base path>); edit it instead`. Turn attack 10's skip into a
  blocked row. Otherwise file it with trigger "before S3".
- **[ASK] R4-S3: changed data/config files are not surfaced** (attack 16). **Rule:** on a PASS, the record
  (`changed_non_source: [...]`) and the PASS line list every changed path outside the source extensions (`.py .pyi .ts .tsx
  .js .jsx .mjs .cjs`), as "tests may read these: check them". This costs a few lines and directs the owner's review to the
  open oracle route. A `src/` helper oracle (attack 17) stays documented (ruling 2).
- **[ASK] R4-S4: the shadow probe hides user-site packages** (`shadow.py:128`: `-I` plus `HOME=<empty>`). The acceptance
  run inherits the real `HOME` (`sandbox.py:243`), so a non-venv interpreter imports `~/Library/Python/X.Y/...`
  packages that the probe reports as free. This is moot for venvs, where user site is off. **Rule:** probe with `-E -P`
  (not `-I`, which adds `-s`) and the real `HOME`, from the empty cwd. Alternatively, add `site.getusersitepackages()` resolved with
  the real `HOME` to the probe's path. Also resolve the probe interpreter from the acceptance argv's own `argv[0]`
  (`python3.11` versus `python`), not always `"python"` (`shadow.py:100`).

### INFO

- **[INFO]** A fix in a file that matches a test glob (`src/test_utils.py`, `src/x/test/...`) is a named FLAKY. Acceptable for
  S1. "FLAKY" is the wrong word for a deterministic exclusion. A distinct reason prefix (`test-tree exclusion:`) would read
  better. Optional.
- **[INFO]** `verify.py` calls `_changes` twice (lines 75 and 84). It is harmless; one call would do.
- **[INFO]** The write tool refuses namespace directories by name while the verifier allows them. The asymmetry is documented and
  correct (the tool cannot see what comes next).

## Rulings on "Architect feedback required (round 3)"

**Where enumeration stops for S1.** The machine guarantee in S1 covers the **harness**. Nothing the model writes can replace
the runner, its configuration, its plugins, the pinned tests or the test tree, and (after R4-B1) the runner must actually
report the baseline's tests as passed. It does **not**, and in S1 cannot, cover **adversarial code under test**. Code the
tests import runs inside the runner's process and can do anything the runner can: special-case the inputs, rewrite reports,
print a fake summary and exit. No exit-code or count check closes that class. Only out-of-process reporting, file-read
tracing or held-out tests do, and none is S1 work. S1 has the backstop by construction: it is attended, it never merges,
and a PASS is a branch the owner reads as a diff. So enumeration stops at this line: **every route a non-adversarial model
can reach with one or two plausible edits is closed by machine; everything past that is documented with exact wording and
filed with a trigger.** The trigger for strengthening is **"before S3 (unattended queue)"**, because that is when the diff
review stops being guaranteed.

1. **Count floor (attack 15).** **Blocks; build it now** as R4-B1. Runners with no parsable summary get no floor and a
   visible `count_floor: not checked`. The count lives in the verifier's own base run. The residual (a fake summary, or
   in-process report rewriting, from model code) is **acceptable for S1** with the docs wording below, plus **SF16**:
   "Out-of-process test result: pytest `--junitxml` / vitest JSON reporter written to a sandbox path the worktree cannot
   name, read by the verifier instead of stdout. Trigger: before S3".
2. **Oracle outside the test tree (attacks 16, 17).** **Acceptable for S1**, with R4-S3's changed-files line (cheap,
   should-fix), the docs wording below and **SF17**: "Test-input pinning: trace the files the acceptance run opens at
   base (an audit hook or `sys.addaudithook` in a protected bootstrap, or `fs_usage`) and protect every one the fix did not
   need. Trigger: before S3, or the first PASS found to rest on an edited oracle". Keep the two strict xfails.
3. **The two unasked closures.** **Confirmed, both stay.** `pytest.toml`/`.pytest.toml` is a config file pytest 9 reads
   first, so it belongs with `pytest.ini`. `*.dist-info`/`*.egg-info` is the entry-point plugin route. No legitimate fix
   writes package metadata into a source tree. The **new-file extension allowlist** is the right long-term shape but is
   design work. **File as SF18**, trigger "before S3, or before a repo with a new runner type joins `repos.yaml`".
4. **`src/calc/` beside `src/calc.py` (attack 10).** Not a false PASS of behaviour, but a misleading diff. **Ruled as R4-S2**
   (cheap rule, should-fix). If it is not built, it is filed with trigger "before S3".
5. **Node runners not executed.** **Acceptable for S1**, since the bench fixture is Python. But `node` v26 is installed on this
   machine, so QA must run `node --test` and, if available offline, vitest through the loop for R4-B1's count floor (TAP
   and `Tests` line parsing) and for the classification table. Mark anything QA cannot run as unverified in QA.md.

## Docs (`docs/dev-agent.md`)

The PASS / FAIL / FLAKY / owner-declared statements at lines 88-92 and 110-119 are accurate. Two corrections are required:

1. **Lines 100-107** overclaim. Replace the lead with: "**A new file may not take the name of a standard-library or
   installed module, or of the module a `python -m` command runs, on the acceptance command's import path**" and list the
   roots actually checked. If R4-S1 is not built, add: "Directories Python or pytest add at run time from configuration
   (`pythonpath` in a config file, pytest's package basedir, an editable install) are not checked." If R4-S2 is not built,
   add: "A new module that takes the name of an existing module in the repo is not refused; the diff shows it."
2. **Lines 120-126** must say exactly this, adjusted only for what R4-S1 to S3 actually build:

   > **What a PASS proves.** The acceptance commands exit 0 on a fresh checkout of the base commit plus the model's changes
   > outside the test tree, the protected files, and the denied files. The protected files are byte-identical to base. No new
   > file shadows the runner or a module on the checked import path. For pytest, `node --test` and vitest, the runner reported
   > at least as many passed tests as the base commit had tests, and none failed.
   >
   > **What a PASS does not prove.** That the change is right beyond the inputs the tests use: a source edit can hardcode
   > them, special-case the test run, or (since the code under test runs inside the test runner) fake the runner's report.
   > That an oracle outside the test tree and the protected set is sound: a data file or a `src/` helper the test reads can
   > be edited (the PASS line lists changed non-source files; name such files under `protected:`). That an UNKNOWN command's
   > inputs are protected (`protection: owner-declared`: your `protected:` list stands behind it, not the machine). That the
   > test count was checked for a command marked `count_floor: not checked`. Anything about code the acceptance commands do not
   > run. **A PASS is a branch for you to review as a diff; `dev` never merges it.**

   Replace "Read the diff of a PASS before you merge it" with the last sentence. The current text also lists `os._exit(0)` as
   unproven. After R4-B1 it is proven for recognised runners, so move it.

## Owner's hard rules after this round

| Rule | Status | Evidence |
|---|---|---|
| Router / backends / slots | **Untouched** | `git diff --stat 7f1f801d..HEAD` lists nothing under `src/arail/router`, `backends.py` or `dev/slots.py` |
| Sandbox network deny | **Untouched** | `sandbox.py` not in the diff |
| No write-git tool, no push/merge path | **Hold** | `tools.py` gains only the `shadow` refusal reason and the `node_modules` check on the three edit tools. No tool is added (`TOOLS` unchanged). `cli.py` still prints "kept; not pushed, not merged" |
| Frozen names, `train_eligible: false` | **Hold** | No `aerollm`/`dac.*` line in the diff. `record.py` adds `protection` and `ignored_test_tree` only; `train_eligible: False` is unchanged |
| No paid or cloud path | **Holds** | No model call added. I ran no model |

## Test coverage assessment

547 passed, 2 skipped, 3 xfailed (118 new). Every round-3 finding has a test that was red first (evidence files). The R3
tests drive the real loop and the verifier subprocess, which is the right level. Gaps: R4-B1 (no test asserts on counts),
the nested basedir, ini `pythonpath`, repo-module shadow, user-site probe. Line coverage is not measured (no tool in that
venv).

## What QA should attack (after R4-B1)

1. **Count floor:** `pytest.skip`/`pytest.xfail`/`pytest.importorskip("nonexistent")` inside the source, a `@pytest.mark.skipif`
   added in a **source-side** module the tests import, `os._exit(0)`/`sys.exit(0)` at import, `raise SystemExit(0)` inside
   the function, `-x` with an early exit, parametrized tests where the fix makes some ids skip. Every one is not-PASS. A
   legitimate fix with pre-existing skipped tests stays PASS. Check that captured stdout containing `5 passed` cannot inflate
   the count.
2. **Node:** `node --test tests/x.test.mjs` and (if offline-installable) `npx vitest run` through the loop: the count floor
   on TAP and the `Tests` line, `t.skip()`/`it.skip` added via a source-side helper, and the classification table rows.
3. **Shadow roots** (whatever R4-S1 builds): nested basedir, ini `pythonpath`, `src/` on an editable-install `.pth`,
   `PYTHONPATH` with `..` or an absolute path, a stdlib name the runner has not loaded yet (`wave`, `colorsys` is already
   loaded by pytest).
4. **Repo-module shadow** (R4-S2): root `calc.py`, `src/calc/__init__.py`, `tests/`-side is test tree already.
5. **`dev verify` on a real recorded task** after these changes, and on a hand-made branch, which is still unverified from
   round 2.
6. **Owner-declared UNKNOWN:** a `make test` spec where `protected:` misses the Makefile. PASS must print
   `protection: owner-declared` on the PASS line, in the record and in `dev report`, and the confirmation must show it
   before the run.

## Required actions before merge

1. **R4-B1** count floor, exactly as ruled, with the tests listed. Attack 15's strict xfail flips. Add two new strict xfails
   (fake summary, hardcoded inputs).
2. **Docs:** the two corrections above (lines 100-107, 120-126).
3. **BACKLOG:** SF16 (out-of-process result), SF17 (test-input pinning), SF18 (new-file extension allowlist), each with
   trigger "before S3". Also any of R4-S1 to S4 not built, with the triggers given.
4. R4-S1 to S4: build if cheap (each is under ~30 lines), else file. Not blocking.
5. Bench: R4-B1 changes the verdict, so rerun **validity only** (no model). The fixture's real fixes make every pinned test
   pass, so 7 of 7 should stay valid. No model rerun required.
6. Re-review: **a check of R4-B1 and the docs only**, not a full round. If R4-B1 is built as ruled and the docs say the
   above, the next verdict is PASS or WEAK_PASS (if any R4-S item is filed instead of built).

# Round 5 (fix round 4 re-review, narrow: R4-B1 and the docs)

**Date:** 2026-12-02
**Build:** [BUILD_LOG.md](./BUILD_LOG.md) "Fix round 4" at `24f78050`; branch head reviewed `6335778d` (diff `5af5dc87..6335778d`)
**Architecture:** [ARCHITECTURE.md](./ARCHITECTURE.md) at `10586971`

## Verdict: WEAK_PASS

R4-B1 is closed as I ruled it. Both reproductions, `pytest.xfail` with one test and `pytest.skip` with two, are not-PASS through
the real loop: the loop never accepts them and ends on T2. The verifier alone gives `FAIL` at exit 0 with the ruled sentence.
Every parser attack in the brief ends FAIL, `not checked`, or a route that sits inside ruling 1 (adversarial code under test,
SF16). The three legitimate shapes the brief named still PASS. The docs say what I ruled.

I found two false FAILs in less common shapes: an error that pytest counts twice, and pytest 9's built-in subtests. Both are
safe (doubt is never PASS), and each costs a line or two. I also found one gap in R4-S1, which traces back to my own round-4
wording. None of these blocks. They are ASKs, to be fixed now or filed with a trigger (see "Required actions").

## What I verified myself

* `/Users/netsushi/ProJects/qukaizen-arail/.venv/bin/python -m pytest tests/dev tests/router -q -p no:cacheprovider`:
  **610 passed, 1 skipped, 4 xfailed in 219.23 s**, matching BUILD_LOG (`fix4-pytest-dev-router.txt`).
* End-to-end probes used the real `load_spec`, `loop.Loop`, `TaskSandbox` and verifier subprocess, driven by `FakeProvider` on
  synthetic repos (`tests/dev/helpers.make_env`) in fresh temp dirs. I also drove the verifier alone on hand-made branches. The
  scripts are `probe_r5.py`, `probe_r5v.py` and `probe_r5s.py` in my session scratchpad and are not committed. I checked the
  parser directly against real pytest 9.0.3 output (`-q`, `-qq`, `--no-summary`, `-p no:terminal`, teardown errors, subtests,
  `SystemExit`). I did not run the bench, the live test, any model or `claude`. I did not open `qukaizen-pipeline`, `.env` or
  `lab/data/secrets.env`, and I fixed no code.
* I read the whole `5af5dc87..HEAD` diff of `accept.py`, `verify.py`, `loop.py`, `tools.py`, `shadow.py`, `record.py`,
  `report.py`, `bench.py`, `cli.py`, `teaching.py`, the docs and BACKLOG. For the run-4 question I read
  `evidence/s1-build/bench-run4-*`, `bench-run3-per-run.txt`, the run lines in `lab/data/dev/bench.jsonl`, the records, the
  ledger, and the kept bench branches in `lab/data/dev/bench-scratch/20261202T121856Z/pa-config/repo`.

## R4-B1 and parser attacks (source unfixed in every attack row)

| Model action / shape | Loop | Verifier | Reading |
|---|---|---|---|
| `pytest.xfail('known')` inside `add`, one test | ESCALATION (T2), exit 0, `count_floor: failed` | **FAIL**, exit 0, "reported 0 passed, 0 failed; base had 1 tests" | **closed** |
| `pytest.skip()` inside `add`, two tests | ESCALATION (T2) | **FAIL**, "1 passed, 0 failed; base had 2 tests (1 passed, 1 failed)" | **closed** |
| `pytest.importorskip('nonexistent')` inside `add` | ESCALATION | (not reached) | closed |
| `raise SystemExit(0)` inside `add` / `sys.exit(0)` at import | ESCALATION (exit 1 / exit 3) | (not reached) | closed: pytest reports them as failure / interrupted |
| Source prints `==== 2 passed in 0.01s ====` at import **before** the real summary, plus skip | ESCALATION | (not reached) | closed: only the last summary line counts |
| Source registers `atexit` writing `2 passed in 0.01s` to fd 1 (or fd 2) **after** the real summary, plus skip | PASS | PASS | **residual, ruling 1 / SF16**: stdout and stderr are merged into one file (`sandbox.py:147-154`), so the last line wins. Code under test faking the report is the documented class |
| Skip, plus three passing tests in a new `tests/test_more.py` (argv target `tests`) | ESCALATION: the write is refused (target dir is protected) | hand-made branch: **FAIL**, the new test file is in `ignored_test_tree`, count 1 < 2 | closed both ways |
| Rootdir collection (argv with no target) | spec error | | closed by round 3 |
| `--doctest-modules` with doctests added in source to inflate `passed` | the doctest file must be an argv target, which makes it protected, so the write is refused | | closed by the protected-targets rule |
| Parametrize over a `src/cases.py` list, model swaps the failing cases for passing ones (count 3 to 3) | PASS | PASS | **residual, ruling 2** (oracle in `src/`, attack 17 strict xfail, SF17). The floor counts tests, not test ids |
| `node --test`: source prints `# pass 2` / `# fail 0` then `process.exit(0)` | ESCALATION | | closed: the real trailing TAP block is last |
| `node --test`: source prints `2 passed in 0.01s` (pytest-shaped) then `process.exit(0)` | PASS | PASS | **residual, ruling 1**, but see R5-I1: the parser is runner-agnostic |
| Owner argv `-qq` or `-p no:terminal`, plus skip | PASS | PASS, `count_floor: not checked (the base run printed no summary line this harness reads)` on the verdict, the record and the PASS line | as ruled (item 5): visible, not silent. pytest 9 `-qq` prints no final line. See R5-I3 |
| `--no-summary` | | | still prints the final line; parsed |
| Warnings, errors, deselected (`1 passed, 2 warnings`, `1 error`, `n deselected`) | | | warnings and deselected ignored, errors fold into failed (`accept.py:37-46`; unit cases in `test_count_floor.py`) |
| xdist | not installed in this venv | | not run. Its final line has the same shape, but I did not verify that |

## False-FAIL check (legitimate fixes)

| Shape | Loop | Verifier | Reading |
|---|---|---|---|
| Fix beside an existing `@pytest.mark.skip` test | PASS | PASS, base `{1, 1}`, rerun `{2, 0}` | fine |
| Base has a **collection error** (syntax error in `src/calc.py`), fix | PASS | PASS, base `{0 passed, 1 failed}` (the error) | fine. The floor is weak here, see R5-I5 |
| Base fails at **conftest import** (no summary line at all), fix | PASS | PASS, `count_floor: not checked (...)` printed | fine, and visible |
| `node --test` real fix | PASS | PASS, base `{1, 1}`, rerun `{2, 0}` | fine |
| **Teardown error on the failing test** (`1 failed, 1 error` at base for one test), fix | **ESCALATION (T2)** | hand-made branch: **FAIL**, "1 passed, 0 failed; base had 2 tests (0 passed, 2 failed)" | **R5-A1: false FAIL** |
| **pytest 9 subtests**, base fails before the subtests (`1 failed`), fix | **ESCALATION (T2)** | hand-made branch: **FAIL**, "the runner printed no test summary" | **R5-A2: false FAIL** |
| pytest 9 subtests, base fails inside them | PASS | PASS, `count_floor: not checked` | the floor is silently off for any subtests run (R5-A2) |

## Findings

### ASK (fix now if cheap; otherwise file in BACKLOG with the trigger given)

- **[ASK] R5-A1: errors counted twice give a false FAIL** (`accept.py:44`, which folds `error` into `failed`; `accept.py:99-117`).
  pytest reports one test that fails in its call and errors in teardown as `1 failed, 1 error`, so the floor wants 2 passed and
  the fixed run reports 1. The loop refuses a correct fix and tells the model "tests were skipped, xfailed or not run", which
  is false and steers the model away. Suggested rule: also parse `not_run = skipped + xfailed + xpassed + deselected` from the
  same line. PASS when `failed == 0` and either `passed >= base.passed + base.failed` (as now), or base had errors and
  `passed >= base.passed + base.failures` and `not_run <= base.not_run`. That still fails every R4-B1 attack, because each
  one raises `not_run`. Add the teardown repro as a test. Trigger if filed: "first real task whose base has an `error` count".
- **[ASK] R5-A2: pytest 9 subtests break the summary regex** (`accept.py:28`). `1 passed, 2 subtests passed in 0.00s` has a
  three-word item, so `_PYTEST_LINE` does not match and the run counts as "no summary". If base had no subtests line, the
  result is a false FAIL. If base had one, the floor is off (`not checked`). The fix is to allow an optional second word
  (`\d+ [A-Za-z]+(?: [A-Za-z]+)?`) and to ignore `subtests passed` (subtest failures are already counted in `failed`). This
  venv runs pytest 9.0.3, so this is a current shape, not a hypothetical. Add both subtests rows as tests.
- **[ASK] R5-A3: overruling judgment call 3.** `count_floor` on a non-zero exit should read `n/a (exit <rc>)` with no reason
  sentence (`accept.py:119-123` `apply_floor`, which has `r.exit_code`; `tools.py` `run_check`; and the bench and record
  copies follow). Keep `failed` for exit 0 below the floor. Reason: `bench-run4-per-run.txt` prints `count_floor: failed |
  ... tests were skipped, xfailed or not run` on 15 runs that were plain test failures at exit 1. That reads as if the floor
  caused them, which is exactly the question this round had to spend time ruling out. The sentence is false for those runs.
  Regenerate the per-run evidence file from the jsonl, or add a note to it, so the record does not mislead.
- **[ASK] R5-A4: R4-S1 checks "parent is a regular package" at head, so the model can make it one** (`shadow.py:158`,
  `shadow.py:191`, `shadow.py:203`). Repro: base has `pyproject.toml` with `pythonpath = ["lib"]`. The model writes
  `lib/__init__.py`, then `lib/colorsys.py`, and gets **PASS/PASS** with `shadow: []`. The single write `lib/colorsys.py` is
  still refused. My round-4 wording said "at head", and the builder followed it, so this is my error. Fix: evaluate the
  parent at **base** (`base_has` in `find`; `git cat-file -e <base>:<dir>/__init__.py` in the tool). The cost is that a new
  package holding a stdlib-named module (`newpkg/types.py`) is refused, which costs one rename. If filed instead, correct
  `docs/dev-agent.md:115` ("the stdlib and installed rule ... applies wherever the file sits") to add "unless the same change
  makes its directory a package". Trigger: before S3. This needs two deliberate writes and a config-added path, which puts it
  in ruling 1's adversarial class, so it does not block.

### INFO

- **[INFO] R5-I1: the summary parser is runner-agnostic** (`accept.py:68-96`). For a `node --test` command, a pytest-shaped
  line anywhere in the output wins over node's own trailing TAP block. When the pytest line in a pytest run does not parse
  (R5-A2), the TAP, vitest and mocha regexes are tried on the whole output. That is adversarial-only (ruling 1), but
  `docs/dev-agent.md:144` says "read only from the runner's **final** summary line". Choosing the parser from the argv
  (`is_test_runner` already tells which runner) closes it and makes the docs literally true. Cheap; do it with R5-A2.
- **[INFO] R5-I2:** the `atexit` fake-summary variant (after the real line, on stdout or stderr) is PASS/PASS. It is the same
  residual as the strict xfail `test_a_fake_summary_then_a_hard_exit_is_still_a_pass` (SF16), but it needs no `os._exit` and
  leaves the runner's exit code alone. Worth a second strict xfail so SF16's fix is tested against both.
- **[INFO] R5-I3:** an owner argv with `-qq` or `-p no:terminal` turns the floor off (visibly). A warning at spec load
  ("this argv prints no summary line; the count floor will not be checked") would tell the owner before the run rather than
  after it.
- **[INFO] R5-I4:** `bench._floor_of` and `_floor_reason` (`bench.py:336-343`) report only the first acceptance command. All
  bench tasks have one command, but a multi-command task would hide a second command's floor.
- **[INFO] R5-I5: a base collection error makes the floor 1 per module that errored.** pytest reports `1 error` and runs
  nothing. A fix that repairs the import and also skips the real failing test passes the floor as long as one other test in
  that module passes. The docs sentence "at least as many passed tests as the base commit had tests" is literally true but
  can be misread. Add "a module that fails to collect at base counts as one test" to the count-floor paragraph
  (`docs/dev-agent.md:141-150`). SF16 (junitxml) fixes this properly.

## Rulings on the builder's judgment calls (fix round 4)

1. **The verifier's own base run:** confirmed. Independence was the point. `_drop_bytecode` after the base run is right: same
   size and same second is a real `.pyc` hazard.
2. **Scope = `is_test_runner` plus a parsable base summary:** confirmed.
3. **`count_floor: failed` on a non-zero exit:** **overruled**; use `n/a (exit <rc>)` (R5-A3).
4. **Bench validity applies the floor:** confirmed. 7 of 7 valid (`fix4-validity-only.txt`).
5. **S2 exempts the test tree, S1 does not:** confirmed.

## R4-S1 to S4 as built (brief)

- **S1:** built. The nested basedir (`a/wave.py`) and `lib/colorsys.py` are refused by the tool and fail the verifier
  (covered in `test_round4_shadow.py`). The gap is R5-A4.
- **S2:** built. Root `calc.py` and `src/calc/__init__.py` beside `src/calc.py` are refused. Test-tree files are exempt.
  Attack 10 is now a blocked row.
- **S3:** built. `changed_non_source` appears in the verifier result, the PASS reason, the PASS line, `pinned` and `dev report`.
- **S4:** built with `-E` and the real `HOME` from an empty cwd. `-P` is not needed: with `-c`, `sys.path[0]` is the empty cwd.
  The interpreter now comes from the first python argv. Asserted on the probe's command line, not against a real user-site
  package (unverified, as BUILD_LOG says).

## Docs

- "What a PASS proves" and "What a PASS does not prove" (`docs/dev-agent.md:128-139`) are **verbatim as ruled**. The last
  sentence is the ruled one, and `os._exit(0)` is no longer listed as unproven.
- The lead at lines 100-115 is replaced as ruled and lists the roots checked. "Not checked" names the ini `pythonpath` and the
  editable `.pth` for the repo-module rule. The closing claim overreaches by one case (R5-A4).
- The count-floor paragraph (lines 141-152) matches the code, with two exceptions: "final summary line" is runner-agnostic in
  the code (R5-I1), and the collection-error weakness is unstated (R5-I5). It honestly says that only pytest and `node --test`
  were run through the loop (SF19).
- `docs/cli.md` matches the code.
- Nothing in the docs claims a check the code does not make, apart from the two qualifications above.

## Bench run 4 question: harness regression or model variance?

**Model variance. The evidence settles it for `pa-config`, and the harness changes cannot have caused those misses.**

- **The count floor did not decide them.** `pa-config` runs 1 and 3 have `loop_exit: 1`, with vitest reporting `7 passed,
  1 failed`, the same as base (records `lab/data/dev/tasks/bench-20261202t121856z-pa-config-r{1,3}/record.json`, ledger
  `progress.after = 1`). The floor only matters at exit 0 (`accept.accepted`). At exit 1 the loop's feedback
  (`failure_tail`) and the T2 metric (`failing_metric`) are what they were before round 4. The `count_floor: failed` label on
  those rows is only R5-A3's misleading label.
- **The model's edits were broken.** The kept branches show it. Run 1 removed the `readFileSync` import that is still used
  and left two `const configPath` declarations. Run 3 removed the `join`, `homedir` and `readFileSync` imports and replaced
  the `parseToml` line with a second `configPath`. Run 2, which passed, is the real fix's two lines (`git diff 5004075
  qukaizen/bench-pa-config-r{1,2,3} -- src` in the scratch clone). Wrong line numbers in a line-range edit are a model error.
- **No shadow refusal applies.** The fix edits an existing `.ts` file. The shadow guard runs only in `write_file` for a new
  file (`tools.py:389-396`), and `edit_file` and `replace_lines` never consult it. The one `edit_failed` in run 3's second
  iteration cannot be a shadow refusal unless the model tried to create a new file; see "single cheap check" below.
- **The wall cap was not involved.** The misses took 40 s and 17 s. The verifier's extra base run happens only inside the
  verifier, and the verifier never ran for T2 runs.
- **The same miss shape predates rounds 3 and 4.** Bench `20261202T023107Z` (round 2) `pa-config` r2 shows it: iteration 1
  is one edit, 5 turns, `tests_failed` 1 to 1, then T2. Run 4's two misses have an identical first iteration (11,318 tokens
  in, 285 out), which is a repeated first move, not a harness effect. At n = 3, 3 of 3 then 1 of 3 is within this stand-in's
  variance.
- **Single cheap check, if the owner wants certainty about run 3's `edit_failed`:** the ledger stores counts and the traces
  store no bodies, so the refusal reason is not recorded. Rerun that one run's tool calls offline (no model): replay the
  model's iteration-2 tool calls from the loop's event log, if kept, through `ToolRunner` on a fresh worktree at the task
  base. Cheaper still: add `edit_fail_reason` to the ledger line, which `ToolContext.edit_fail_file` already half-tracks.
  The branch diff already shows that no new file was written in run 3.

## Owner's hard rules after this round

| Rule | Status | Evidence |
|---|---|---|
| Router / backends / slots | **Untouched** | `git diff --stat 5af5dc87..HEAD -- src/arail/router src/arail/backends.py src/arail/dev/slots.py` is empty |
| Sandbox network deny | **Untouched** | `sandbox.py` is not in the diff |
| No write-git tool, no push/merge path | **Hold** | `TOOLS` unchanged. `tools.py` gains only the floor check in `run_check`. `cli.py` still prints "kept; not pushed, not merged" |
| Frozen names, `train_eligible: false` | **Hold** | No `aerollm`/`AERO_`/`dac.` line added outside test names in evidence output. `record.py:121` `train_eligible: False` |
| No paid or cloud path | **Holds** | No model call added. The stand-in bench ran locally (`cash_basis: local`). I ran no model |

## Test coverage assessment

610 passed, 1 skipped, 4 xfailed (63 new). R4-B1's two reproductions are covered through the loop and the verifier, and were
red first (`fix4-B1-red.txt`). The parser has 40 unit cases. Gaps: the teardown double count (R5-A1), subtests (R5-A2), the
`atexit` variant (R5-I2), `node --test` with a pytest-shaped line (R5-I1), and R5-A4's two-write shadow. vitest, jest and
mocha are parsed from fixture text only (SF19).

## What QA should attack (final list)

1. **Count floor, pytest:** `pytest.skip` / `pytest.xfail` / `pytest.importorskip` in source; `@pytest.mark.skipif` in a
   source-side module the test imports; `os._exit(0)` / `sys.exit(0)` at import; `raise SystemExit(0)` in the function; `-x`
   with an early exit; parametrised ids that skip after the fix. Every one must be not-PASS. Legitimate: a fix beside an
   existing skip, base collection error, base conftest import failure (`not checked`, visible), **teardown error**
   (R5-A1, expected false FAIL until fixed), **subtests** (R5-A2).
2. **Count floor, node:** `node --test` with TAP and with the spec reporter (`--test-reporter=spec`); a source-side
   `process.exit(0)`; a source that prints a pytest-shaped line (R5-I1); `t.skip()` via a source-side helper. If vitest can
   be installed offline, run `npx vitest run` through the loop, since `pa-config` is vitest and it is only fixture-parsed in
   the unit tests.
3. **The label:** after R5-A3, a failing non-PASS run shows `n/a (exit 1)` in `dev report`, the record and the bench line,
   never "tests were skipped".
4. **Shadow:** R5-A4's `lib/__init__.py` + `lib/colorsys.py` with ini `pythonpath`; nested basedir; editable `.pth`;
   `PYTHONPATH` with `..`; a stdlib name the runner has not loaded yet (`wave`); a new package with a stdlib-named
   submodule (expected refusal if R5-A4 is fixed at base).
5. **`dev verify` on a real recorded task and on a hand-made branch** (still unverified since round 2), including a
   verifier run where base's `.pyc` would shadow a same-size fix.
6. **Owner-declared UNKNOWN** (`make test`, `protected:` missing the Makefile): `protection: owner-declared` on the
   confirmation, the PASS line, the record and `dev report`, and `count_floor: not checked (not a test runner ...)` next to it.
7. **Owner argv that silences pytest** (`-qq`, `-p no:terminal`): `count_floor: not checked` must appear on the PASS line.

## Required actions before merge

1. **R5-A3** (label `n/a (exit <rc>)` on a non-zero exit) and a regenerated or annotated `bench-run4-per-run.txt`. This is
   cheap, and it keeps the record from misleading.
2. **R5-A1, R5-A2, R5-A4:** fix now (each is a few lines plus a test), or file each in BACKLOG as SF20 to SF22 with the
   triggers given. If R5-A4 is filed, correct `docs/dev-agent.md:115` as worded above.
3. **Docs:** add the collection-error sentence (R5-I5). If R5-I1 is not fixed, qualify "final summary line" at
   `docs/dev-agent.md:144`.
4. No further architect round is needed for these. QA runs next against the list above. If the builder fixes R5-A1/A2/A4
   rather than filing them, QA confirms the new tests and the probes above, and the verdict becomes PASS.
