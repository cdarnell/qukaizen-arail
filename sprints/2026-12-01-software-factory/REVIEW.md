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
