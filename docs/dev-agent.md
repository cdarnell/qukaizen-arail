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
protected: ["docs/**"]          # added to the defaults (conftest, pyproject, package.json, .github, the test files)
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
  one entry is this checkout. `qukaizen-pipeline` is refused by a code constant whatever the file says.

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
* **Only the acceptance commands end a task.** A reply with no tool call gets one re-prompt with the failing output;
  "done" is never accepted.
* **Verify** is a separate process on a fresh worktree at the head commit, in the same sandbox. `PASS` needs the loop
  and the verifier both at exit 0, protected files byte-identical to base, and a clean tree. Tampering is `FAIL`; any
  disagreement is `FLAKY`; a verifier that cannot answer is never `PASS`.

Verdicts: `PASS`, `FLAKY`, `FAIL`, `ALREADY_PASSING` (the commands pass at base; nothing to do), `ESCALATION_NEEDED`
(a trigger fired; in S1 there is nowhere to escalate to), `STOPPED_CAP`, `REFUSED`, `REFUSED_HALTED` (hold-all-agents is
on), `INTERRUPTED`, `ERROR` (a ledger or record write failed), `NOT_RUN`.

Caps (initial estimates, owner decision 13; retune after the first bench on your model): 6 iterations, 40 turns, 30
minutes, 2,048 output tokens and 120 s per call, 300 s per acceptance command, 15 turns per ACT, 10 reads with no
edit. Triggers T1 to T8 are listed with their thresholds and reasons in ARCHITECTURE.md section 6 and in the code
(`arail.dev.loop.TRIGGERS`).

## The boundary

Every subprocess that runs model-influenced code (prepare, `run_check`, acceptance, the verifier) runs under a
generated `sandbox-exec` profile (`arail.dev.sandbox`): no network at all (loopback included); writes only in the
task worktree (never `.git`) and a per-task temp dir; no reading file contents in the workspace folder except the
worktree and the allowlisted repos, nor `~/.ssh`, `~/.aws`, `~/.config/gh`, `~/Library/Keychains`, `~/.gnupg`,
`~/.claude`; `.env*` (but not `.env.example`), `secrets.env`, `*.pem`, `*.key`, `id_*`, `portal*.token` and `lab/data`
are unreadable inside the allowed trees; `qukaizen-pipeline` is unreadable. The environment is scrubbed of `*_KEY`,
`*_TOKEN`, `ANTHROPIC_*`, `GH_*` and friends. The tools add a path policy (`realpath` inside the worktree, deny globs
in code) and redact every result. The model has no write-git tool: the loop commits, never the model, and never on
`main`/`master`. A task whose own tests need a socket (even loopback) is invalid in this sandbox by design.

`sandbox-exec` is deprecated by Apple and macOS-only. It is a boundary around a process, not a separate OS user:
that, or a container, comes before any unattended run (S3).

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
passes. Results append to `lab/data/dev/bench.jsonl`. Rerun on every new model or loop change. The sources are read from
`~/ProJects/<repo>` (`ARAIL_DEV_WORKSPACE` overrides); a Python task's interpreter is that repo's `.venv/bin/python`
(`ARAIL_DEV_BENCH_PYTHON` overrides, for another machine or CI).

## Tests

`tests/dev/` (unit, with a scripted `FakeProvider`; integration against real temporary git repos and the real sandbox;
security tests that run real `curl`, sockets, `git push` and secret reads under the profile) and
`tests/router/test_chat_path.py`. One opt-in live test: `ARAIL_DEV_LIVE=1 pytest tests/dev/test_live.py` (needs a
configured and probed local slot).
