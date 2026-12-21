# Mac run sheet — queuellm-api-rename

The steps of this sprint that need the maintainer's Apple Silicon Mac. A
cloud session cannot reach it: M5MB36 does not offer folders to cloud
sessions. Tick each box and paste the outputs asked for into TEST_REPORT.md
(or a new BUILD_LOG loop). The cloud side then builds WP5/WP6 from the
results.

**Assumptions.**
- ARAIL is checked out at `$HOME/ProJects/arail` and QueueLLM at
  `$HOME/ProJects/qukaizen-queuellm`. If yours differ, change the two
  `export` lines.
- ARAIL is on `main` at or after `5ff45533` (PR #217).
- The lab's `.env` names a deep model whose directory exists
  (`AEROLLM_MODEL` under `ARAIL_MODELS_DIR`).

Nothing here touches the lab's own `.venv`. Each step uses a scratch venv
under `/tmp` that you can delete afterwards.

```bash
export ARAIL="$HOME/ProJects/arail"
```

```bash
export QLLM="$HOME/ProJects/qukaizen-queuellm"
```

---

## 0. Gate G1 — is `queuellm-api` 1.2.0 on the private index?

- [ ] Download it (credentials as for any private-index install):

```bash
python3 -m pip download --no-deps --dest /tmp/g1 --index-url https://pypi.qukaizen.com/simple/ "queuellm-api==1.2.0"
```

Pass: a `queuellm_api-1.2.0-*.whl` lands in `/tmp/g1`. Record the
filename. If it fails, steps 1b, 3 and 4 wait; step 1a can still run.

---

## 1. Spike S1 — does a bare, cargo-built 1.2.0 `.so` generate?

This decides whether WP5 (source build) and WP6 (bundle) can install a
single `queuellm_api.abi3.so`, as planned. The alternative is that they
must ship the wheel's package layout, with `mlx.metallib` next to the `.so`
(ARCHITECTURE.md F2).

### 1a. Cargo build, bare `.so`

- [ ] Check out the commit the 1.2.0 wheel was built from. CHANGELOG
  `[1.2.0]` says the commit that merged #368, `feae2a9b`. If `SECURITY.md`
  on QueueLLM `main` records a different upload commit by now, use that
  one.

```bash
git -C "$QLLM" fetch origin && git -C "$QLLM" worktree add /tmp/qllm-120 feae2a9b08b111fbbd7971041fd5eb2502a978fd
```

- [ ] Build it the way ARAIL's source channel does (cargo, **not**
  maturin):

```bash
cd /tmp/qllm-120 && cargo build --release -p queuellm-api --features extension-module
```

- [ ] Make a scratch venv with arail's base dependencies, and copy the
  dylib in as `queuellm_api.abi3.so`:

```bash
python3 -m venv /tmp/s1a && /tmp/s1a/bin/pip install -q -e "$ARAIL"
```

```bash
cp /tmp/qllm-120/target/release/libqueuellm_api.dylib "$(/tmp/s1a/bin/python -c 'import sysconfig; print(sysconfig.get_path("platlib"))')/queuellm_api.abi3.so"
```

- [ ] Confirm the loader sees it. Expect `queuellm_api`, then `1.2.0`:

```bash
/tmp/s1a/bin/python -m arail.deep_module import && /tmp/s1a/bin/python -m arail.deep_module version
```

- [ ] Probe generation, 5 sequential calls in one process (stop the
  portal first, or add `--force` if memory allows):

```bash
cd "$ARAIL" && PYTHON=/tmp/s1a/bin/python ./arailctl deep probe
```

Record the result line (`n/5`). If it fails, record the first error,
verbatim. **Look specifically for** `Failed to load the default metallib`.

### 1b. The published wheel (needs G1)

- [ ] Same check against the wheel pip installs (the package layout, with
  `mlx.metallib` beside the `.so`):

```bash
python3 -m venv /tmp/s1b && /tmp/s1b/bin/pip install -q -e "$ARAIL" && /tmp/s1b/bin/pip install --index-url https://pypi.qukaizen.com/simple/ "queuellm-api==1.2.0"
```

```bash
cd "$ARAIL" && PYTHON=/tmp/s1b/bin/python ./arailctl deep probe
```

### S1 decision

| 1a | 1b | Meaning | Next |
|---|---|---|---|
| 5/5 | 5/5 (or not run) | A bare cargo `.so` works | WP5 and WP6 go ahead as planned (ARCHITECTURE.md §4.4–§4.5) |
| fails on metallib | 5/5 | The `.so` needs its `mlx.metallib` | The plan returns to the maintainer: the source and bundle channels must install the package layout |
| fails on anything else | any | A 1.2.0 runtime problem, not a packaging one | Report it to QueueLLM. WP5/WP6 hold |

---

## 2. Acceptance T-ACC — the change already on `main` (#217)

### 2a. Upgrade an existing lab with `deep update` (needs G1)

- [ ] Before:

```bash
cd "$ARAIL" && ./arailctl deep status
```

Record the `import:` line. On a lab that has only 1.0.0 it reads
`aerollm_api -> …`. That is T-ACC-3: the fallback works with no action.

- [ ] Upgrade:

```bash
cd "$ARAIL" && ./arailctl deep update
```

Expect `Installing queuellm-api>=1.2,<2.0 from index` and `QueueLLM
installed (release wheel 1.2.0 …)`. Pip asks only
`pypi.qukaizen.com`, never public PyPI.

- [ ] After:

```bash
cd "$ARAIL" && ./arailctl deep status
```

Expect:
- `import: queuellm_api -> …`
- `also: aerollm_api is installed and not loaded …`
- `generation: never tested on this binary`

- [ ] Probe. Pass is 5/5:

```bash
cd "$ARAIL" && ./arailctl deep probe
```

- [ ] One deep answer in the portal. Start the lab, open the Chat tab,
  pick the Deep chip, ask anything, and confirm that an answer arrives:

```bash
cd "$ARAIL" && ./arailctl start
```

- [ ] Model Forge's preflight check. This is the row `nucleus plan` and
  `nucleus build` print; here it runs on its own, without a domain config.
  Expect `required='queuellm_api', available='present', status='green'`:

```bash
"$ARAIL/.venv/bin/python" -c "from arail.nucleus import preflight; print(preflight._probe_deep_runtime_importable())"
```

### 2b. Rollback rehearsal (T-ACC-4)

- [ ] Force the old module, check it, then unset it:

```bash
cd "$ARAIL" && ARAIL_DEEP_MODULE=aerollm_api ./arailctl deep status
```

Expect `import: aerollm_api -> …` and version 1.0.0. Without the variable,
`queuellm_api` loads again.

---

## 3. WP5 / WP6 inputs (after S1 passes)

The cloud session needs these to build and cut the bundle:
- [ ] The S1 result table above, filled in.
- [ ] The QueueLLM commit to bundle (the 1.2.0 wheel's commit, from G1/S1).
- [ ] Confirmation that the ARAIL release tag is `v1.2.0` (ruling R2-a).

After WP6 is built, the maintainer runs the producer, uploads the assets
and runs the post-publish real-download E2E. Those steps are in
`docs/releasing.md` and in `sprints/2026-08-05-arail-bundled-aerollm/SPRINT.md`
§ "Post-publish verification".

## Cleanup

```bash
rm -rf /tmp/g1 /tmp/s1a /tmp/s1b && git -C "$QLLM" worktree remove /tmp/qllm-120
```
