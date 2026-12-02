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

  The loader refuses the `frontier` tier, any backend but those two, and any non-loopback endpoint.
* `repos.yaml` (optional): the repo allowlist (`name`, `path`, `product`, `remote`, `commands`, `tools`). Absent, the
  one entry is this checkout, which means a worktree allowlists itself; `./arailctl dev status` prints the effective
  allowlist and says whether it is the default. `qukaizen-pipeline` is refused by a code constant whatever the file says.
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
  (`conftest.py`, `pytest.ini`, `.pytest.ini`, `tox.ini`, `setup.cfg`, `pyproject.toml`, `ruff.toml`, `sitecustomize.py`,
  `usercustomize.py`, `package.json`, `tsconfig*.json`, `vitest`/`vite`/`jest`/`mocha`/`babel` config, `.github/**`), your
  `protected:` globs, and every test an acceptance command names. **Protection follows the command, not the `kind`
  label:** a command whose runner is pytest, `python -m unittest`, vitest, jest, mocha or `node --test` is a test command
  whatever its `kind`, and so is any command labelled `kind: test`. `tests/test_x.py::test_a` protects `tests/test_x.py`, a
  directory protects `dir/**`, paths are read against the acceptance `cwd` and the base commit, and a target that names
  nothing at the base commit, or is a symlink in git, is a spec error (exit 2), because a test that cannot be pinned cannot
  be protected. **A test command with no positional target is a spec error** (`python -m pytest -q`, `-k add` only, or
  `--rootdir=tests` alone): the runner would collect whatever it finds and the model could edit all of it, so name the test
  files or the directory that holds them. Naming `tests/test_x.py` protects that file and every `conftest.py`, not the helper
  modules it imports (`tests/helpers.py`): name the directory to protect its helpers. A file or directory named by an option
  value is protected too: `-c`, `--config-file`, `--config`, `--rootdir`, `--confcutdir` (a missing path is a spec error),
  `-p <module>` when it is a module in the repo, and `node --import`/`--require` when it is a repo file; `-p no:name` and an
  installed plugin are left alone. A lint or build command that is not a test runner has a target that is the code to
  change, so it is not protected. Not covered: a runner a repo adds in `repos.yaml` that this list does not know and that
  is labelled `build` or `lint` (BUILD_LOG, "Architect feedback required"), and plugins or settings passed through
  `-o addopts=...`.
* **Only the acceptance commands end a task.** A reply with no tool call gets one re-prompt with the failing output;
  "done" is never accepted.
* **Verify** is a separate process on a fresh worktree at the head commit, in the same sandbox. It is handed only where
  things are and the spec's digest; it reads the acceptance commands, prepare steps and protected globs from the task's
  `spec.json` after recomputing that digest (a mismatch is `FLAKY`), and computes the protected-file digests at base and
  head itself. `PASS` needs the loop and the verifier both at exit 0, protected files byte-identical to base, and a clean
  tree. Tampering is `FAIL`; any disagreement is `FLAKY`; a verifier that cannot answer is never `PASS`.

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
generated `sandbox-exec` profile (`arail.dev.sandbox`). The profile that ran is kept as `sandbox-profile.sb` (and the
verifier's as `verify-sandbox-profile.sb`) in the task's folder under `lab/data/dev/tasks/<id>/`. What it enforces:

* **No network** (`deny network*`, loopback included). A task whose own tests need a socket, even a loopback one, is
  invalid in this sandbox by design. Beyond the network rule, `mach-lookup` is denied for the keychain daemon,
  LaunchServices, Apple Events, the pasteboard and the URL-session daemon (`MACH_DENY`), so `security` cannot reach the
  keychain and `open` cannot start a browser; pytest, node, git and `getpwuid` still run.
* **Writes only** in the task worktree (never `.git`) and a per-task temp dir.
* **Reads:** file *contents* in the workspace root are denied except the task worktree and the allowlisted repos (a
  `stat` and a listing of the worktree still work, because pytest and git stat every entry). `qukaizen-pipeline` is
  unreadable under the workspace root and, by name, anywhere on the machine. Inside the allowed trees `.env*` (not
  `.env.example`), `secrets.env`, `*.pem`, `*.key`, `id_*`, `portal*.token` and `lab/data` are unreadable (`.env`-shaped
  files stay unreadable inside `.venv` and `node_modules` too; certificate bundles and `id_*` modules there do not).
* **The environment** is scrubbed of `*_KEY`, `*_TOKEN`, `ANTHROPIC_*`, `GH_*` and friends. The tools add a path policy
  (`realpath` inside the worktree, deny globs in code) and redact every result. The model has no write-git tool: the loop
  commits, never the model, and never on `main`/`master`.

**What this does not do, stated plainly.**

* **The rest of `$HOME` is readable.** Outside the workspace the read boundary is a deny list (`.ssh`, `.aws`, `.config`,
  `Library/Keychains`, `.gnupg`, `.claude`, `.claude.json`, `.netrc`, `.git-credentials`, `.npmrc`, `.pypirc`, `.docker`,
  `.kube`, `.azure`, `.oci`, `.terraform.d`, two shell histories), not an allowlist. A credential file anywhere else in
  your home directory can be read by code the model wrote, and what it prints reaches the model and the record's failure
  tail (BACKLOG SF11).
* **Most mach services stay reachable** (`(allow default)`): only the five groups above are denied (BACKLOG SF12). "No
  network" means the socket layer; a service that acts on the process's behalf outside the sandbox and is not on the list
  is not ruled out. Exploiting one needs code that calls it, which model-written code can contain.
* **A loopback proxy that forwards to a cloud API** would pass the slot loader (it checks the hostname, not what listens
  there). Loopback means local only if nothing on loopback forwards.
* `sandbox-exec` is deprecated by Apple and macOS-only. It is a boundary around a process, not a separate OS user: that,
  or a container, comes before any unattended run (S3). Verified only on macOS 27 / Darwin 27.2.

## What it leaves

* The branch `qukaizen/<product>-<slug>` in a sibling worktree `<repo>-dev-wt/<task>` (`ARAIL_DEV_WORKDIR`).
* `lab/data/dev/ledger.jsonl`: one `arail.dev-ledger/v1` line per iteration (turns, tools, tokens with their source,
  acceptance exit codes, progress, the trigger, redaction count, trace id). If a line cannot be written, the task stops.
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
rerun leaves out every protected file, every test-tree file (`tests/**`, `test/**`, `__tests__`, `test_*.py`, `*_test.py`,
`*.test.*`, `*.spec.*`) and every denied file, so a helper or a shadowing module written under `tests/` counts against the PASS. It does not measure test gaming by changes the checks cannot see, so a 0 does not settle the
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
