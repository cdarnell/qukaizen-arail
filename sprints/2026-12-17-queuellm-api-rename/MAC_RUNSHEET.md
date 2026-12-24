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

## 1. Spike S1 — where does a 1.2.0 build find its `mlx.metallib`?

**Read ARCHITECTURE.md §10 first.** The source already answers most of
this. MLX (as patched by `pmetal-mlx-sys`) looks in
`$HOME/.cache/pmetal/lib/mlx.metallib` *before* it looks next to the
binary, and every cargo build fills that cache. So on this Mac every
layout passes. **Each probe below therefore runs with an empty `HOME`**,
which is what a Mac that never built pmetal looks like. Steps 1a, 1b and
1d need no private index.

If your `.env` gives a model path with `~` in it, the empty `HOME` breaks
that path. Set it absolutely for these commands. Check it with:

```bash
grep -E '^(AEROLLM_MODEL|ARAIL_MODELS_DIR)=' "$ARAIL/.env"
```

- [ ] Record the cache that every build on this Mac currently uses (paste
  the line):

```bash
ls -la "$HOME/.cache/pmetal/lib/mlx.metallib"
```

### 1a. A cargo build of 1.2.0, bare `.so`

- [ ] Check out the 1.2.0 commit (the merge of #368; if `SECURITY.md` on
  QueueLLM `main` now names a different upload commit, use that):

```bash
git -C "$QLLM" fetch origin && git -C "$QLLM" worktree add /tmp/qllm-120 feae2a9b08b111fbbd7971041fd5eb2502a978fd
```

- [ ] Build it the way ARAIL's source channel does (cargo, **not**
  maturin):

```bash
cd /tmp/qllm-120 && cargo build --release -p queuellm-api --features extension-module
```

- [ ] Scratch venv, with the bare `.so` installed as `queuellm_api.abi3.so`:

```bash
python3 -m venv /tmp/s1a && /tmp/s1a/bin/pip install -q -e "$ARAIL"
```

```bash
cp /tmp/qllm-120/target/release/libqueuellm_api.dylib "$(/tmp/s1a/bin/python -c 'import sysconfig; print(sysconfig.get_path("platlib"))')/queuellm_api.abi3.so"
```

- [ ] Probe as **an outside user** (empty `HOME`). Expected: **fails**,
  with `Failed to load the default metallib`:

```bash
cd "$ARAIL" && HOME="$(mktemp -d)" PYTHON=/tmp/s1a/bin/python ./arailctl deep probe
```

- [ ] Probe as **you** (normal `HOME`). Expected: passes, because the
  cache answers. Together with the line above, this proves the cache is
  what makes builds work on this Mac:

```bash
cd "$ARAIL" && PYTHON=/tmp/s1a/bin/python ./arailctl deep probe
```

### 1b. The same build in the wheel's package layout (colocated `mlx.metallib`)

- [ ] Assemble `queuellm_api/{__init__.py, queuellm_api.abi3.so,
  mlx.metallib}` from the 1a build. This is exactly what QueueLLM's
  `scripts/build-wheel.sh` packages:

```bash
python3 -m venv /tmp/s1b && /tmp/s1b/bin/pip install -q -e "$ARAIL"
```

```bash
PKG="$(/tmp/s1b/bin/python -c 'import sysconfig; print(sysconfig.get_path("platlib"))')/queuellm_api" && mkdir -p "$PKG" && cp /tmp/qllm-120/crates/queuellm-api/python/queuellm_api/__init__.py "$PKG/" && cp /tmp/qllm-120/target/release/libqueuellm_api.dylib "$PKG/queuellm_api.abi3.so" && cp "$(find /tmp/qllm-120/target/release/build -path '*/pmetal-mlx-sys-*/out/build/lib/mlx.metallib' | head -n1)" "$PKG/mlx.metallib" && ls -la "$PKG"
```

- [ ] Probe as **an outside user**. Expected: **5/5**. This is the layout
  WP5/WP6 must install (ruling R5):

```bash
cd "$ARAIL" && HOME="$(mktemp -d)" PYTHON=/tmp/s1b/bin/python ./arailctl deep probe
```

### 1c. The published wheel (needs G1)

```bash
python3 -m venv /tmp/s1c && /tmp/s1c/bin/pip install -q -e "$ARAIL" && /tmp/s1c/bin/pip install --index-url https://pypi.qukaizen.com/simple/ "queuellm-api==1.2.0"
```

```bash
cd "$ARAIL" && HOME="$(mktemp -d)" PYTHON=/tmp/s1c/bin/python ./arailctl deep probe
```

Expected: 5/5 (the wheel carries its own `mlx.metallib`).

### 1d. Today's `deep install` bundle (v1.1.0), as an outside user gets it

This checks BACKLOG QAR-6: the shipped bundle has no metallib.

```bash
python3 -m venv /tmp/s1d && /tmp/s1d/bin/pip install -q -e "$ARAIL" && cd /tmp/s1d && gh release download v1.1.0 --repo cdarnell/qukaizen-arail --pattern '*.tar.gz' && tar -xzf aerollm-api-v1.1.0-macos-arm64.tar.gz aerollm_api.abi3.so && cp aerollm_api.abi3.so "$(/tmp/s1d/bin/python -c 'import sysconfig; print(sysconfig.get_path("platlib"))')/"
```

```bash
cd "$ARAIL" && HOME="$(mktemp -d)" PYTHON=/tmp/s1d/bin/python ./arailctl deep probe
```

Expected: **fails** with `Failed to load the default metallib`. If so,
`deep install` does not work for outside users today, and WP6 is the fix.

### 1e. Optional: do mismatched kernels explain "call 2 fails"?

ARCHITECTURE.md §10.2 says this is unproven. Point MLX at the 1.2.0
build's own kernels and compare with the normal-`HOME` run in 1a:

```bash
cd "$ARAIL" && PMETAL_METALLIB_PATH="$(find /tmp/qllm-120/target/release/build -path '*/pmetal-mlx-sys-*/out/build/lib/mlx.metallib' | head -n1)" PYTHON=/tmp/s1a/bin/python ./arailctl deep probe
```

### S1 decision

| 1a, empty HOME | 1b, empty HOME | Meaning | Next |
|---|---|---|---|
| fails on metallib | 5/5 | As §10 predicts: the package layout is required | Build WP5/WP6 to ruling R5 |
| 5/5 | 5/5 | Something else supplies the kernels (check `PMETAL_METALLIB_PATH` in your shell) | Report it. R5 still applies, since the package layout works either way |
| fails on anything else | fails | A 1.2.0 runtime problem, not a packaging one | Report it to QueueLLM. WP5/WP6 hold |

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

## 3. WP5 and WP6 on the Mac (built in loop 4; ruling R5 = a + R5-k)

> **Before §3 (loop 5):** QueueLLM must include cdarnell/qukaizen-queuellm#401.
> On macOS 27.2, a 1.2.0 build without it does not load (`mis-aligned
> LINKEDIT string pool`: Rust's release strip drops the string pool's
> padding). Once #401 merges, use a worktree of QueueLLM `main`
> in place of `/tmp/qllm-120` below:
> `git -C "$QLLM" fetch origin main && git -C "$QLLM" worktree add /tmp/qllm-main origin/main`.
> Use that commit as `QUEUELLM_COMMIT`. Run `deep probe` with the lab
> stopped: it needs about 18 GiB free.

### 3a. WP5: `deep rebuild` builds the 1.2.0 wheel

- [ ] Build from a 1.2.0 checkout. `$QLLM` on `main` will do; the
  `/tmp/qllm-120` worktree from step 1 is pinned to 1.2.0 exactly:

```bash
cd "$ARAIL" && ARAIL_AEROLLM_REPO=/tmp/qllm-120 ./arailctl deep rebuild
```

Expected: `QueueLLM installed (source build 1.2.0, sha256 …)`.

- [ ] Status. Expect `channel: source build — QueueLLM commit feae2a9`,
  and `kernels: …/queuellm_api/mlx.metallib (beside the module; ARAIL set
  PMETAL_METALLIB_PATH)`:

```bash
cd "$ARAIL" && ./arailctl deep status
```

- [ ] Probe as an outside user. Expect 5/5. The kernels come from the
  module, not `~/.cache/pmetal`:

```bash
cd "$ARAIL" && HOME="$(mktemp -d)" ./arailctl deep probe
```

### 3b. WP6: cut and publish the `v1.2.0` bundle

- [ ] Package the exact wheel from the index (from step 0), byte for byte:

```bash
cd "$ARAIL" && ARAIL_RELEASE_TAG=v1.2.0 QUEUELLM_WHEEL="$(ls /tmp/g1/queuellm_api-1.2.0-*.whl)" QUEUELLM_COMMIT=feae2a9b08b111fbbd7971041fd5eb2502a978fd bash scripts/package-aerollm-bundle.sh
```

(If `SECURITY.md` on QueueLLM `main` names a different upload commit, use
that as `QUEUELLM_COMMIT`. Without G1, drop `QUEUELLM_WHEEL` and
`QUEUELLM_COMMIT` and set `ARAIL_AEROLLM_REPO=/tmp/qllm-120` to build it
instead.)

- [ ] Publish the release and upload both files under the names the
  producer wrote:

```bash
cd "$ARAIL" && gh release create v1.2.0 --repo cdarnell/qukaizen-arail --title "ARAIL v1.2.0" --notes "Bundled QueueLLM 1.2.0 (queuellm_api wheel)."
```

```bash
cd "$ARAIL" && gh release upload v1.2.0 dist/aerollm-bundle/aerollm-api-v1.2.0-macos-arm64.tar.gz dist/aerollm-bundle/aerollm-api-v1.2.0-macos-arm64.tar.gz.sha256 --repo cdarnell/qukaizen-arail
```

- [ ] Paste the `.sha256` line and `dist/aerollm-bundle/stage/MANIFEST.json`
  into the session:

```bash
cat "$ARAIL/dist/aerollm-bundle/aerollm-api-v1.2.0-macos-arm64.tar.gz.sha256" "$ARAIL/dist/aerollm-bundle/stage/MANIFEST.json"
```

The cloud session then opens the pin PR:
- `pyproject.toml`: `aerollm_bundle_tag = "v1.2.0"`, the new
  `aerollm_bundle_sha256`, and `aerollm_bundle_format = "wheel"`;
- `THIRD-PARTY-LICENSES/aerollm/BUNDLE.json` from that MANIFEST;
- the NOTICE refresh;
- the frozen-surface test values that go with them.

- [ ] After that PR merges: a real-download install as an outside user,
  then a probe (the post-publish check of `docs/releasing.md` step 7):

```bash
python3 -m venv /tmp/s3 && /tmp/s3/bin/pip install -q -e "$ARAIL" && cd "$ARAIL" && HOME="$(mktemp -d)" PYTHON=/tmp/s3/bin/python ARAIL_AEROLLM_REPO=/nonexistent ./arailctl deep install && HOME="$(mktemp -d)" PYTHON=/tmp/s3/bin/python ./arailctl deep probe
```

## Cleanup

```bash
rm -rf /tmp/g1 /tmp/s1a /tmp/s1b /tmp/s1c /tmp/s1d /tmp/s3 && git -C "$QLLM" worktree remove /tmp/qllm-120
```
