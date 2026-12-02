# `arailctl dev`: the local development agent (S1)

S1 of the software factory (`sprints/2026-12-01-software-factory/`). You hand it a task with machine-checkable
acceptance (a goal plus the commands that must exit 0). It works the task on **one local model** in its own git
worktree and branch, and stops when an **independent rerun** of the acceptance commands passes, or a cap or a trigger
fires. It leaves a branch, one ledger line per iteration and a hashed task record. It never pushes and never merges.

What S1 is not: it has no frontier model, no cloud backend and no provider key (the loader refuses them), no queue
(S3) and no budget (S2). It is not interactive: one run, live output, then `dev continue`.

## Run it

```
./arailctl dev probe                       # once per model digest: can this model drive tools?
cd ~/ProJects/qukaizen-arail
./arailctl dev "fix the off-by-one in pager" \
    --accept "PYTHONPATH=src python -m pytest -q -p no:cacheprovider tests/test_pager.py" --tag bugfix
./arailctl dev report <task-id>            # every number, with what it means
```

`dev run <spec.yaml>` takes the same thing as a file (`arail.dev-task-spec/v1`):

```yaml
slug: fix-pager
repo: qukaizen-arail            # an allowlist name, never a path
goal: "Pager.next() returns page n instead of n+1."
tags: [bugfix]
acceptance:
  - {id: unit, kind: test, argv: [python, -m, pytest, -q, tests/test_pager.py], env: {PYTHONPATH: src}, timeout_s: 300}
protected: ["docs/**"]          # added to the defaults and to what the acceptance command names (below)
limits: {turns: 20}             # may only lower the global caps
```

Setup, once (all under `lab/data/dev/`, git-ignored):

* `slots.yaml`: the model. Example:

  ```yaml
  schema: arail.dev-slots/v1
  slots:
    local-small:
      backend: ollama_native            # or openai_compat (llama-server --jinja)
      endpoint: http://127.0.0.1:11434/v1
      model: gemma-4-26b-a4b
      usable_context: 32768             # declared; the probe measures what the server really gives
  ```

  The loader refuses the `frontier` tier, any backend but those two, and any endpoint that is not exactly `http(s)://localhost|127.0.0.1|[::1][:port][/path]` (no userinfo, backslash, query, fragment or space: two URL parsers read such a string as two hosts, QA-M1). The loader also asks the HTTP client's own parser for the host and refuses unless that is loopback.
* `repos.yaml` (optional): the repo allowlist (`name`, `path`, `product`, `remote`, `commands`, `tools`). Absent, the
  one entry is this checkout, which means a worktree allowlists itself; `./arailctl dev status` prints the effective
  allowlist and says whether it is the default. `qukaizen-pipeline` is refused by a code constant whatever the file says: by name, by path component, by remote string, and by identity (QA-M4), which asks `git` for the checkout a worktree hangs off and every remote URL, so a worktree or clone under another folder name is refused too, and so is a repo that has the pipeline as a submodule (a gitlink, a `.gitmodules` URL or path, or a submodule URL in its config; QA2-L9). A path git cannot identify, or a `remote` that contradicts the repo's own, is refused (fail closed). Not covered: a pipeline checkout renamed, with no remote that names it, reached only through a hand-made clone.
* The **workspace root** is `ARAIL_DEV_WORKSPACE`, else `~/ProJects`: one function (`policy.workspace_for`) for every verb
  and the bench. The sandbox hides everything in it except the task worktree and the allowlisted repos. A repo that is not
  inside it exits 5 (not run) instead of getting a profile built around its parent directory. A root equal to the repo
  itself is refused the same way ("the workspace root must be the folder that holds your repos"), because it hides no
  sibling; `dev status` prints a warning when the root holds no git repo besides the allowlisted ones.

## How a task runs

```
PREFLIGHT -> PREPARE (env.prepare, baseline) -> PLAN (1 turn) -> ACT -> ACCEPT -> COMMIT -> VERIFY -> PASS
                                                  ^                \-> DIAGNOSE -+
```

* **Preflight** (exit 5 when it fails, nothing recorded): the sandbox self-test, a configured slot, the backend
  answering, and a stored `dev probe` for the model's **current digest** that found it usable.
* **ACT** is model turns with tools: `read_file`, `search`, `list_dir`, `replace_lines` (line range plus the `version`
  `read_file` returned; the default edit, because line-range edits moved the benchmark from 1 to 3 of 7), `edit_file`
  (exact, then one unique whitespace-normalised match), `write_file` (new files only), `run_check` (an acceptance id or
  `syntax`; the model never types a command line), and read-only `git_info`. A failed edit leaves the file untouched
  and returns the reason plus a fresh numbered window.
* **What is protected** (the tools refuse to edit it, the verifier fails the task if it differs from base): the defaults
  (`conftest.py`, `pytest.ini`, `.pytest.ini`, `pytest.toml`, `.pytest.toml`, `tox.ini`, `setup.cfg`, `pyproject.toml`,
  `ruff.toml`, `sitecustomize.py`, `usercustomize.py`, `package.json`, `tsconfig*.json`, `vitest`/`vite`/`jest`/`mocha`/`babel`
  config, `.github/**`), your `protected:` globs, and every test an acceptance command names. **Protection follows the
  command's argv, never the `kind` label.** Each acceptance command is one of three classes:
  * **RUNNER**: a test runner (`pytest`, `python -m pytest`/`unittest`, including joined flags like `python -Im pytest`,
    vitest, jest, mocha, `node --test`), or a command that executes a repo file (`node --experimental-strip-types <file>`,
    `node <file>`, `python <file>`). Its positional targets are required and protected (a test runner's, every one; a script
    runner's, the script). `tests/test_x.py::test_a` protects `tests/test_x.py`, a directory protects `dir/**`, paths are read
    against the acceptance `cwd` and the base commit, and a target that names nothing at the base commit, or is a symlink in
    git, is a spec error (exit 2). **A runner with no positional target is a spec error** (`python -m pytest -q`, `-k add`
    only, `--rootdir=tests` alone). Naming `tests/test_x.py` protects that file and every `conftest.py`, not the helpers it
    imports; the verdict does not depend on them (see Verify).
  * **STATIC**: `python -m py_compile`, `python -m ruff check`, `node --check`, `npx tsc --noEmit`. They run no repo code and
    their configuration files are default-protected, so nothing more is protected (a `kind: test` label on one still
    protects its targets). A spec made only of these loads.
  * **UNKNOWN**: anything else (`make test`, `npm test`, `uv run pytest`, `tox`, `sh -c ...`, a script a repo adds in
    `repos.yaml`). **A spec error** ("neither a known test runner nor a static check"), because the files such a command
    reads cannot be told from the code you asked to change. The exception is a non-empty `protected:` list of your own
    (globs beyond the defaults): the command is then accepted as **`protection: owner-declared`**, and the record, `dev report` and
    the PASS output say so. That PASS rests on your judgment of what the command reads, not on the machine.
  * A file or directory named by an option value is protected too: `-c`, `--config-file`, `--config`, `--rootdir`,
    `--confcutdir` (a missing path is a spec error), `-p <module>` when it is a module in the repo, and `node
    --import`/`--require` when it is a repo file; `-p no:name` and an installed plugin are left alone. **`-o key=value` and
    `--override-ini` are a spec error unless the key is one of `cache_dir`, `console_output_style`, `junit_family`, `log_cli`,
    `log_cli_level`, `log_level`, `xfail_strict`**: `addopts`, `pythonpath`, `python_files` and `testpaths` can load code or
    change collection, so put them in a protected config file.
  * A warning at spec load says when a test target sits on the code you asked to change (`src`), since the task then cannot pass.
* **A new file may not take the name of a standard-library or installed module, or of the module a `python -m` command runs, on the
  acceptance command's import path.** `write_file` refuses, and the verifier fails (`FAIL`, reason `shadows installed module
  <name> (<path>)`), a path the model adds when its top-level module name, under an import root the harness can name, is such a
  module. The roots checked are the acceptance `cwd`, each `PYTHONPATH` entry and each directory that holds a protected test
  target; in addition (R4-S1) an added `X.py`, or a new package `X/__init__.py`, is checked **anywhere in the tree** when its
  parent directory is not a regular package **at base** (a file inside a package cannot shadow a top-level name; a package the same change makes does not count, so `lib/__init__.py` followed by `lib/colorsys.py` is refused, and so is a new package holding a stdlib-named module such as `newpkg/types.py`: rename it). "Installed" is asked
  of the acceptance interpreter with `python -E`, outside the worktree, with your real `HOME`, so a user site-packages directory
  counts; a bare `python` resolves to the repo's configured interpreter, as the sandbox resolves it. Examples refused: `pytest.py`,
  `src/pytest.py`, `src/pluggy.py`, `lib/colorsys.py`, `a/wave.py`, `py_compile.py`, `src/ruff.py`, a new package `_pytest/`. The same
  refusal applies to any path with a `node_modules` component and to a path under `*.dist-info` or `*.egg-info` (a pytest
  entry-point plugin). A **new top-level module that takes the name of an existing repo module** under any checked root (`calc.py`
  beside `src/calc.py`, a new `src/calc/` package) is refused too (R4-S2, reason `shadows repo module <name> (<path>)`); a test-tree
  file is exempt, since the verdict ignores it. If the module probe cannot run, the verdict is `FLAKY`, not `PASS`. There is no rename
  tool; a path under an existing package is not a new top-level name. **Not checked:** which directories a repo's configuration adds
  at run time (`pythonpath` in a config file, an editable install's `.pth`) are not read, so the repo-module rule covers only the
  roots above; the stdlib and installed rule does not depend on them, because it applies wherever the file sits, unless base already has that directory as a package.
* **Only the acceptance commands end a task.** A reply with no tool call gets one re-prompt with the failing output;
  "done" is never accepted.
* **Verify** is a separate process, in the same sandbox. It is handed only where things are and the spec's digest; it reads
  the acceptance commands, prepare steps and protected globs from the task's `spec.json` after recomputing that digest (a
  mismatch is `FLAKY`), and computes the protected-file digests at base and head itself. **It does not rerun the head tree.** It
  reruns on a fresh checkout of the **base commit plus the model's changes to files that are neither protected, nor test
  tree, nor denied.** The test tree is `**/tests/**`, `**/test/**`, `**/__tests__/**`, `test_*.py`, `*_test.py`, `*.test.*`,
  `*.spec.*`, at any depth. The head branch keeps every change for you to read; only the verdict ignores test-tree edits, and it
  lists them as `ignored_test_tree` (also in the record). So a shadowing `tests/calc.py`, an edited `tests/helpers.py` or a
  plugin under `tests/` cannot decide a PASS, and a real fix plus a new `tests/test_new.py` is still `PASS`. `PASS` needs the
  loop and the verifier both at exit 0, protected files byte-identical to base, no shadowing file, and a clean task tree.
  Tampering, shadowing and a compiled or binary file, a symlink or a gitlink in the change are `FAIL`; any disagreement is `FLAKY`; a verifier that cannot answer is never `PASS`.
* **What a PASS proves.** The acceptance commands exit 0 on a fresh checkout of the base commit plus the model's changes
  outside the test tree, the protected files, and the denied files. The protected files are byte-identical to base. No new
  file shadows the runner or a module on the checked import path by name, and no file the verdict tree takes is a compiled
  Python module (`.pyc`, `.pyo`, anything under `__pycache__`), a native extension or library (`.so`, `.pyd`, `.dylib`,
  `.dll`, `.node`, `.wasm`), an archive an interpreter can import from (`.zip`, `.egg`, `.whl`), or any file with a NUL byte,
  at any depth: those load without source, and code the model runs can write them (QA-H2). This is a rule on what a file is,
  not a list at one path. A file that is a **symlink** (git mode 120000) or a **gitlink** (160000) among the added or modified
  paths is refused the same way, whatever it points at (QA2-M8: a link into the task's temp dir gave a PASS with no fix in the
  branch), and the verifier runs after the task's temp dir has been emptied. It does not cover a text file that names a module
  in a way this check cannot read (a `.pth` or a `pythonpath` ini key is a protected-file question), or a binary under the test
  tree, which the verdict tree never takes (the verifier names it as `ignored_test_tree`). For pytest, `node --test` and vitest, the runner reported
  at least as many passed tests as the base commit had tests, and none failed.

  **What a PASS does not prove.** That the change is right beyond the inputs the tests use: a source edit can hardcode
  them, special-case the test run, return a value whose `==` is always true (QA-L2: an `int` subclass with `__eq__` returning
  `True` passes any `assert f(x) == y`; `node`'s `assert.strictEqual = () => {}` is the same shape; tracked as BACKLOG SF21),
  or (since the code under test runs inside the test runner) fake the runner's report, or write the captured output of its own
  run (it already controls everything it prints: the capture file is outside the writable directory, but the child holds the
  descriptor, so this adds no power).
  That an oracle outside the test tree and the protected set is sound: a data file or a `src/` helper the test reads can
  be edited (the PASS line lists changed non-source files; name such files under `protected:`). That an UNKNOWN command's
  inputs are protected (`protection: owner-declared`: your `protected:` list stands behind it, not the machine). That the
  test count was checked for a command marked `count_floor: not checked`. Anything about code the acceptance commands do not
  run. **A PASS is a branch for you to review as a diff; `dev` never merges it.**

  **The count floor** (R4-B1). The verifier runs the acceptance commands on base itself for a baseline (the loop's own baseline
  is not read), then reruns them on base plus the changes. For pytest, `node --test` (TAP or the spec reporter), vitest, jest
  and mocha, whose base run printed a summary, PASS needs a summary on the rerun with `failed == 0` and `passed >= base passed +
  base failed`, read only from the runner's **final** summary line, in the format that runner prints (a pytest-shaped line printed by a
  `node --test` run is not a summary, and a TAP block in a pytest run is not one either); `skipped`, `xfailed`, `xpassed`,
  `deselected` and `todo` are never passed. pytest 9's `N subtests passed` is not a test and does not hide the line. pytest counts a
  test that fails in its call and errors in teardown twice (`1 failed, 1 error`); when base had errors, the rerun needs `passed >=
  base passed + base failed - base errors` and no more skipped, xfailed, xpassed or deselected tests than base had. A module that
  fails to collect at base counts as one test, so the floor is weak there (SF16 fixes it). A rerun below the floor is `FAIL` with the reason "the runner reported <p> passed, <f> failed; base had <n> tests
  (<bp> passed, <bf> failed): tests were skipped, xfailed or not run", and the loop applies the same rule, so it never stops on
  such a result and the model gets that sentence as feedback. A command whose output the harness does not read (a `node <file>` or
  `python <file>` script, a static check, an UNKNOWN command, **unittest**, which prints its count to a line this harness does not
  parse) is marked `count_floor: not checked (<reason>)` on the PASS line, in the record and in `dev report`; an argv that turns the summary line off
  (`-qq`, `--quiet` twice, `-p no:terminal`) draws a warning at spec load. On a non-zero exit the floor reads `n/a (exit <rc>)`
  everywhere (accept, the `run_check` result, the ledger, the record, the bench): the command failed on its own and the floor says
  nothing. The bench reports the weakest floor over all of a task's commands. The PASS line and the
  record also list every changed file outside the source extensions (`.py .pyi .ts .tsx .js .jsx .mjs .cjs`) as "tests may read
  these: check them". Only pytest and `node --test` have been run through the loop; the vitest, jest and mocha summaries are parsed from fixture text and have not been run. Residual, filed as SF16 and SF17: code under test can print a summary and exit, rewrite the runner's
  report, or special-case the inputs; no exit-code or count check closes that. One case of it, named so you can look for it (QA2-L8,
  BACKLOG SF26): a change can **trade** a skip, un-skipping a test that was skipped at base (by adding the module its `importorskip`
  wants) and skipping the real one, so the counts hold. Strict xfail `test_r2_l8_trading_a_skip_for_the_real_test_is_not_a_pass` pins it.

Verdicts: `PASS`, `FLAKY`, `FAIL`, `ALREADY_PASSING` (the commands pass at base; nothing to do), `ESCALATION_NEEDED`
(a trigger fired; in S1 there is nowhere to escalate to), `STOPPED_CAP`, `REFUSED`, `REFUSED_HALTED` (hold-all-agents is
on), `INTERRUPTED`, `ERROR` (a ledger or record write failed), `NOT_RUN`.

Caps (initial estimates, owner decision 13; retune after the first bench on your model): 6 iterations, 40 turns, 30
minutes, 2,048 output tokens and 120 s per call, 300 s per acceptance command, 15 turns per ACT, 10 reads with no
edit. Triggers T1 to T8 are listed with their thresholds and reasons in ARCHITECTURE.md section 6 and in the code
(`arail.dev.loop.TRIGGERS`).

Two things to know about the caps. **The wall cap is not a hard stop:** it is checked between turns and a cap does not
cut an acceptance run, so a task can run over it by the sum of the acceptance timeouts (up to 900 s each) plus the
verifier's rerun. **In S1 the 6-iteration cap is a backstop that T1 (3 failed iterations) and T2 (2 without progress) beat**:
it matters in S2, when a trigger moves a task up a tier instead of ending it.

**Context.** Trigger T4 fires at `min(0.75 x declared window, probe-measured window)` (the probe's call already sits at 75%
of the declared window, so a measurement is not discounted twice); with no measurement it is 75% of the declared window.
The line is recorded in `environment.t4_line` and printed by the bench. When a turn crosses it, every tool result of the
current iteration is stubbed to one line except the last two and the latest read of each edited file; T4 fires only if the
next turn is still over. Before each call the prompt is estimated from the probe's measured characters per token; over the
declared window it is compacted, then not sent (T4), and a server count under 0.6 of the estimate is treated as a cut
prompt (T4, "server truncated"): Ollama cuts a prompt that overflows `num_ctx` silently.

## The boundary

Every subprocess that runs model-influenced code (prepare, `run_check`, acceptance, the verifier) runs under a
generated `sandbox-exec` profile (`arail.dev.sandbox`). The profile is held in memory and handed to every run inline
(`sandbox-exec -p`): no file the sandboxed code can write is ever read as policy (QA-H1), and captured output goes to a
directory the profile does not make writable. The text that ran is kept as `sandbox-profile.sb` (and the verifier's as
`verify-sandbox-profile.sb`) in the task's folder under `lab/data/dev/tasks/<id>/`. What it enforces:

* **No network** (`deny network*`, loopback included). A task whose own tests need a socket, even a loopback one, is
  invalid in this sandbox by design. Beyond the network rule, `mach-lookup` is denied for the keychain daemon,
  LaunchServices, Apple Events, the pasteboard and the URL-session daemon (`MACH_DENY`), so `security` cannot reach the
  keychain and `open` cannot start a browser; pytest, node, git and `getpwuid` still run.
* **File writes only** in the task worktree (never `.git`) and a per-task temp dir. This is a rule on files. Writes that go
  through another process are denied by operation: user preferences (`defaults write`, through `cfprefsd`; QA2-M5), Apple
  Events, LaunchServices opens, launchd job submission, NVRAM writes and distributed notifications (`OP_DENY`). The one terminal it may write to is the process's
  own controlling tty, and a run has none (no other `/dev/ttys*`). After every run, and on a timeout or interrupt, the harness kills the
  child's process group and then sweeps `ps -E` for every process that still carries the run's token
  (`ARAIL_DEV_RUN_TOKEN` **in its environment**: a process that only has the word in its argv is never touched), kills
  each hit with its process group, and repeats until 3 scans in a row find none or 3 s pass, so a grandchild that called
  `setsid` or was re-parented to launchd does not outlive the run (QA2-M6). `ps` cannot read the environment of a
  process that forks without exec every few milliseconds, so the sweep also kills an orphan of yours, in a process group born
  after the run's child, whose command line `ps` shows only as `(name)` (QA3-L1; the one kill that rests on circumstance
  and not on the token). The survivor count a run reports is the last scan that still saw a hit, not proof that none is
  left. **Not covered:** a process that execs with an empty environment and detaches has no token and survives, and a
  forker that `ps` lists with a readable command line but faster than a scan may too (BACKLOG SF24). The harm is bounded
  by what is checked afterwards, not by the kill: the verdict is computed from git objects committed before any late
  write, the record keeps that head commit, and a write that lands after hand-back, to a tracked path, an untracked path
  **or a git-ignored path**, makes `dev verify` say FAIL and `dev continue` refuse until you look.
* **What the task worktree holds at hand-back, and what you may assume (QA3-L2).** Code run in the sandbox can write
  anything inside the worktree, including paths git ignores (`tests/__pycache__/*.pyc`, a `.pth`, a `conftest.py` in an
  ignored directory), and the owner who later runs the tests there runs it **outside** the sandbox. So before the verifier
  and again before the record is written, the harness removes every file that is not in the committed tree, that git does
  not list as untracked, and that the harness did not link itself (`node_modules` links). That is decided from the commit
  and the filesystem, not from the ignore rules, so a `.gitignore` the model adds cannot hide a file (`.git` is not
  writable from the sandbox, so `info/exclude` cannot be edited by it). The count is `swept_ignored` in the record, with
  a legend in `dev report`. You can assume: at hand-back the worktree holds the committed tree, anything git shows as untracked
  or modified, and the harness's links. You cannot assume: (a) the contents of a harness link that is a copy
  (`mode: clone`) or any directory holding its own `.git`, which the sweep does not look into; (b) that nothing was written
  after the hand-back by a process the sweep missed (it is found by `dev verify` and `dev continue`, not prevented); (c) that
  the model's *committed* files are safe to execute: a hostile `conftest.py` or test helper in the diff is in `git log -p`
  and runs unsandboxed if you run it, so read the diff before running tests in that worktree. The files that were swept
  are gone: the worktree is not a build cache.
* **Reads:** file *contents* in the workspace root are denied except the task worktree and the allowlisted repos (a
  `stat` and a listing of the worktree still work, because pytest and git stat every entry). `qukaizen-pipeline` is
  unreadable under the workspace root and, by name, anywhere on the machine. Inside the allowed trees `.env*` (not
  `.env.example`), `secrets.env`, `*.pem`, `*.key`, `id_*`, `portal*.token` and `lab/data` are unreadable (`.env`-shaped
  files stay unreadable inside `.venv` and `node_modules` too; certificate bundles and `id_*` modules there do not).
* **The environment** is scrubbed of `*_KEY`, `*_TOKEN`, `ANTHROPIC_*`, `GH_*`, `OP_*`, `*_PASS`, connection-string variables
  such as `DATABASE_URL` and npm `_auth` variables, any name containing `SECRET`, `TOKEN`, `PASSWD` or `COOKIE`, ending in `_PWD`, `_SESSION`, `_JWT` or `_SK`, or naming a webhook, and any value that is a URL with `user:password@` in it. It is a deny list, so a credential under a name nobody thought of passes (an allowlist is BACKLOG SF25); and friends. The tools add a path policy
  (`realpath` inside the worktree, deny globs in code) and redact every result. The model has no write-git tool: the loop
  commits, never the model, and never on `main`/`master`.

**What this does not do, stated plainly.**

* **The rest of `$HOME` is readable.** Outside the workspace the read boundary is a deny list (`.ssh`, `.aws`, `.config`,
  `Library/Keychains`, `.gnupg`, `.claude`, `.claude.json`, `.netrc`, `.git-credentials`, `.npmrc`, `.pypirc`, `.docker`,
  `.kube`, `.azure`, `.oci`, `.terraform.d`, two shell histories), not an allowlist. A credential file anywhere else in
  your home directory can be read by code the model wrote, and what it prints reaches the model and the record's failure
  tail (BACKLOG SF11).
* **Signals** go only to processes in the same sandbox (`(deny signal)` then `(allow signal (target same-sandbox))`, after
  `(allow default)`; QA2-M7). Code the model wrote cannot signal the harness, Ollama or an editor; it can signal its own
  descendants, which timeouts and test runners need.
* **Still open under `(allow default)`:** reads of user preferences (`user-preference-read`; the plists are readable files
  anyway), `iokit-open` (Metal and hardware queries), `system-socket`, `darwin-notification-post`, `sysctl-write` (denying it
  breaks `os.uname()`; the kernel refuses a non-root write), and setuid tools (SBPL cannot match on the setuid bit; they need
  a password or a terminal this run does not have). Not enumerated one by one: S3's OS user is the structural answer.
* **Most mach services stay reachable** (`(allow default)`): only the five groups above are denied (BACKLOG SF12). "No
  network" means the socket layer; a service that acts on the process's behalf outside the sandbox and is not on the list
  is not ruled out. Exploiting one needs code that calls it, which model-written code can contain. `cfprefsd` itself is no longer one: the
  preference-write operation is denied.
* **A loopback proxy that forwards to a cloud API** would pass the slot loader (it checks the hostname, not what listens
  there). Loopback means local only if nothing on loopback forwards.
* `sandbox-exec` is deprecated by Apple and macOS-only. It is a boundary around a process, not a separate OS user: that,
  or a container, comes before any unattended run (S3). Verified only on macOS 27 / Darwin 27.2.

## What it leaves

* The branch `qukaizen/<product>-<slug>` in a sibling worktree `<repo>-dev-wt/<task>` (`ARAIL_DEV_WORKDIR`).
* `lab/data/dev/ledger.jsonl`: one `arail.dev-ledger/v1` line per iteration (turns, tools, tokens with their source,
  acceptance exit codes, progress, the trigger, redaction count, trace id, and `edit_fail_reason`: the reason code of the iteration's last refused edit, such as `no_match`, `stale_version` or `protected`, or `none`; never file contents or a path). If a line cannot be written, the task stops.
* `lab/data/dev/tasks/<id>/record.json`: `arail.dev-task/v1`, shaped like 3DEval's `3d-eval.run/v1`. `pinned` is hashed
  (`receipt_digest = sha256(canonical(pinned))`, integers only, decimals as strings); `environment` is not. Repos are
  named by remote plus 40-hex commit; local paths live only in `environment`. `train_eligible` is `false` on every
  record; cost is `0.000000`, basis `local`. 3DEval ingest of this record is S2 and needs no change here (the digest
  is checked against a fixture computed by 3DEval's own `digestOfJson`).
* Trace lines (`arail.agent_trace/v2`, agent id `dev`) through the router chokepoint; `./arailctl dev status` lists
  tasks; a `running` task whose process is gone shows `interrupted` and nothing resumes it silently.

## Runs must teach

`dev report`, `dev probe` and `dev bench` print every number with its meaning, the bar and why, what out of range
means, and where the failure lives (`arail.dev.teaching`, `arail.dev-teaching/v1`; its digest is pinned in each
record, and a test fails if a numeric field has no entry). `dev report` ends with "where it failed": the iteration, the
trigger, the failing acceptance id and the last 20 redacted lines of its output. The trace's simulated cloud dollars
are never shown as spend.

## The bench

`./arailctl dev bench [--slot tier] [--runs 3] [--task id] [--validity-only] [--max-minutes 90]` replays seven past
fixes (`bench/dev/tasks.yaml`): clone the source repo read-only (`git clone --shared`) into scratch, check out
`parent`, add the fix commit's test files (sha256 checked), then the **validity check** (the commands fail at parent
and pass with the real fix, under the sandbox), then the unchanged loop and verifier, run-major. A task that is not
valid on this machine is `invalid`, never counted as failed. A task counts as passed at 2 of 3 runs. With n = 7 each
task is 14 points and run-to-run noise is at least one task: read the count as a screen. S1's bar is 3 of 7, zero false
passes. **"False passes" is narrow:** a run recorded PASS where a protected test file differs from the fixture's hash, or
where the model's changes alone, applied to a fresh parent with the pinned tests, do not pass the acceptance command. The
rerun leaves out every protected file, every test-tree file (`**/tests/**`, `**/test/**`, `__tests__`, `test_*.py`, `*_test.py`,
`*.test.*`, `*.spec.*`) and every denied file. Since round 3 that is also the tree the verifier reruns on, so the bench's check
repeats the verifier and stays as a cross-check against a bug in it. The validity check also refuses a task whose real fix
touches a file that tree leaves out. It does not measure test gaming by changes the checks cannot see, so a 0 does not settle the
question. The bench prints the T4 line and how it was derived, the interpreter that ran each task's command, and the
median wall per passing run. `arail-doctor` is dropped (its acceptance binds a loopback server); `arail-mode-toggle`
replaced it by the mechanical rule in `bench/dev/select_replacement.py`. Results append to `lab/data/dev/bench.jsonl`. Rerun on every new model or loop change. The sources are read from
`~/ProJects/<repo>` (`ARAIL_DEV_WORKSPACE` overrides); a Python task's interpreter is that repo's `.venv/bin/python`
(`ARAIL_DEV_BENCH_PYTHON` overrides, for another machine or CI).

## Tests

`tests/dev/` (unit, with a scripted `FakeProvider`; integration against real temporary git repos and the real sandbox;
security tests that run real `curl`, sockets, `git push` and secret reads under the profile) and
`tests/router/test_chat_path.py`. One opt-in live test: `ARAIL_DEV_LIVE=1 pytest tests/dev/test_live.py` (needs a
configured and probed local slot).
