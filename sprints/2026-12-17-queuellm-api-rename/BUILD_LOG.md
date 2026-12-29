# BUILD_LOG — queuellm-api-rename

**Sprint:** `sprints/2026-12-17-queuellm-api-rename/`
**Branch:** `qukaizen/upbeat-clarke-k1z975`, base `02fc621` (plan commits on top)
**Built:** 2026-12-20, in a Linux cloud container (Python 3.11 venv, matching CI)
**Scope of this loop:** the work packages that need neither spike S1 nor gate G1:
WP1, WP2, WP3, WP4, WP7 (partial) and WP8 (docs). WP0 (S1), WP5 (source
channel) and WP6 (bundle cut) are not started. They need the maintainer Mac,
and WP6 also needs G1.

## What was built

### WP1 — the loader (`src/arail/deep_module.py`, new)

Built to ARCHITECTURE.md §4.1. It imports only the standard library.
- **Names:** `MODULE_NAMES = ("queuellm_api", "aerollm_api")`, `DIST_NAMES`,
  and the `ARAIL_DEEP_MODULE` override.
- **Functions:** `find()` and `is_available()` (import nothing),
  `module_name()`, `installed()`, `candidates()`, `loaded_name()`, `load()`,
  `dist_name()`.
- **Error type:** `DeepModuleError(ImportError)`, so every existing
  `except ImportError` keeps working.
- **CLI for shell scripts:** `python -m arail.deep_module
  find|installed|import|version`.

All four rules hold and are tested:
1. Preference, with an override.
2. One runtime per process: an already-loaded module wins and nothing else
   is imported.
3. No silent fallback when `queuellm_api` is present but broken.
4. `find()` imports nothing.

`REMEDY` (the "how to install" text) lives here now. Its `deep rebuild`
wording still says the pre-rename crate, because that is still true until
WP5. A comment marks it to change with WP5.

### WP2 — call sites (ARCHITECTURE.md §4.2)

| Site | Change |
|---|---|
| `router/backends.py` `AeroLLMBackend.__init__` | `deep_module.load()`; a module with no `Runtime` still raises `ImportError` (the old `from … import Runtime` did) |
| `agents/deep_policy.py` `_aerollm_importable` | `deep_module.load()` (it imported before; it still does) |
| `model_resolve.py`, `registry/store.py`, `portal/app.py:10497` | `deep_module.is_available()` (they used `find_spec` before) |
| `portal/app.py` default deep backend (2 sites) | `deep_module.load()` (they imported before) |
| `registry/health.py` | `is_available()`. The detail text now reads "QueueLLM wheel not installed (queuellm_api or aerollm_api) (./arailctl deep install)", because the old text pointed users at the wrong module. The unused `importlib.util` import was removed |
| `deep_probe.py` | `deep_module.load()`; messages name the module loaded |
| `nucleus/runtime_names.py` | `PY_MODULE = "queuellm_api"` (preferred), `PY_MODULES`, `load_runtime_module()`; provenance `module` = the loaded module's `__name__` (R4) |
| `nucleus/providers/queuellm.py`, `nucleus/preflight.py` | through `runtime_names.load_runtime_module()`; the preflight row reports the loaded name |
| `scripts/deep_honest_win.py` | `deep_module.find()` |
| `scripts/setup.sh:677` | `python3 -m arail.deep_module import`. arail is installed at step 3/11, before `install_accel_deps`. It still imports rather than just finds, so a broken install is reinstalled, as before |

**API check (risk in ARCHITECTURE.md §7).** ARAIL passes `backend`,
`ring_depth`, `draft_model` and `kv_memory_budget` to `Runtime(...)` and
`**gen_kwargs` to `generate`. QueueLLM 1.2.0's `#[pyo3(signature…)]`
(`crates/queuellm-api/src/lib.rs:694-701, 795-806`) accepts all of them;
`generate` takes `**kwargs`. No drift.

### WP3 — `deep_verdict`

- **Constants:** `FROZEN_MODULE` is kept as the legacy name, for old
  verdict records with no `module` field. `NATIVE_MODULE_NAMES` is
  `deep_module.MODULE_NAMES`.
- **New helpers:** `module_name()` and `_not_importable()`. Messages now
  read "QueueLLM's module (queuellm_api, else aerollm_api) is not
  importable by …".
- **Identity:** `_find_spec_safe()` with no name asks `deep_module.find()`.
  `_identity` imports through `deep_module.load()`. `Binary.module`
  records the name the module loaded under.
- **pip records:** `_pip_record` and `_owner_of` search both distributions.
  With both installed, `_pip_record` picks the one whose RECORD lists the
  file, and reports its real name. It used to hard-code `aerollm-api`.
- **`import_target(dest)`:** now name-aware. It takes the module from
  *dest*'s file name, and refuses when a module ahead of it in the loader's
  order (override included) is installed. It also returns `module` (the
  winner's name).
- **`deep status`:** adds an `also:` line when another QueueLLM module is
  installed but not loaded.

### WP4 — pin, `setup.sh`, `build-aerollm.sh`

- **`pyproject.toml`:** new key `queuellm = "queuellm-api>=1.2,<2.0"`.
  `aerollm` stays as the legacy key, and the comments were rewritten. The
  bundle keys are untouched.
- **`setup.sh`:** reads `queuellm`, then `aerollm`. The stale fallback
  `aerollm-api>=0.1,<0.2` (F6) is now `queuellm-api>=1.2,<2.0`.
- **`build-aerollm.sh`, pin:** the spec reads `queuellm`, then `aerollm`,
  from pyproject when run standalone, then falls back to
  `queuellm-api>=1.2,<2.0`.
- **`build-aerollm.sh`, imports:** `import_ok`, `aerollm_version` and
  `verify_or_die` go through `python -m arail.deep_module`, with the same
  PYTHONPATH trick as `verdict_py`.
- **`build-aerollm.sh`, messages:**
  - `check_import_target` keeps the exact old message when the module in
    the way has the same name.
  - A new message covers a preferred module in the way: "ARAIL loads
    queuellm_api before aerollm_api …; to load aerollm_api instead, set
    ARAIL_DEEP_MODULE".
  - `verify_loaded` names the module of the destination file.
- **`build-aerollm.sh`, channels:** the bundle and source channels are
  unchanged (they install `aerollm_api` 1.0.0 until WP5/WP6). Their new
  behaviour is only that they refuse to copy an `aerollm_api` that a
  present `queuellm_api` would shadow.

### WP7 (partial) — frozen-surface tests

`tests/test_queuellm_rename_frozen_surface.py`:
- **`SPRINT_ALLOWED`:** an explicit, per-file count of the `aerollm_api` /
  `aerollm-api` tokens this sprint removes, plus `ARAIL_AEROLLM_REPO`, which
  moved from the backend error text into `deep_module.REMEDY`. It was
  computed from the actual diff against `02fc621`.
- **The display-rename token test** subtracts that allowance and nothing
  more.
- **New, checked against this sprint's own base `02fc621`:**
  - `test_qar_removes_only_module_and_dist_names_within_the_allowance`
  - `test_qar_frozen_paths_change_only_the_pin_and_the_changelog`: frozen
    paths may change only in `pyproject.toml` (exactly one non-comment
    line, the `queuellm` key) and `CHANGELOG.md` (additions only).
  - `test_r4_machine_data_names_stay_frozen`
- **Pin assertion:** moved to the new `AEROLLM_PIP_SPEC` lines.
- **Unchanged:** the NOTICE/BUNDLE.json sha256 assertions. That is WP6.

### WP8 — docs

- **`CLAUDE.md` § Naming:** the module moves out of the frozen list,
  `deep_module` is named as the only import site, and the R4 names are
  listed as frozen.
- **`docs/cli.md`:** a "Which module ARAIL imports" section, the RELEASE row
  names the pin, and three lines that named `aerollm_api` alone were fixed.
- **`CHANGELOG.md`:** a `[Unreleased]` entry.
- **Unchanged:** `docs/releasing.md` waits for WP6.

## Tests deliberately changed (each carries a comment saying why)

| Test | Why |
|---|---|
| `tests/test_deep_verdict.py::test_u1_identity_shim_over_queuellm_layout` | It asserted "the frozen name is what ARAIL imports". R1 lifted that. With both names loaded, the identity is `queuellm_api`. A sibling test, `test_u1b`, covers a legacy-only lab |
| `tests/nucleus/test_runtime_names.py` (3 asserts + 2 new tests) | `PY_MODULE` is now `queuellm_api`; provenance `module` reports the loaded name (R4) |
| `tests/registry/test_deep_verdict_overlay.py::test_h11` | Its "wheel-less lab" faked `find_spec` but left the module that the `env` fixture had already imported. The loader counts a loaded module as present (rule 2), so the test now also unloads it. The expected detail text is the new one |
| `tests/test_install_hints_honest.py` (2 asserts) | New health-detail text; the `setup.sh` "already present" line now names the module found |
| `tests/test_deep_probe.py::test_q6`, `tests/test_build_aerollm_honest.py::test_s9`, `tests/test_qa_deep_honest_setup.py` (1 assert) | The "not importable" line names both modules |
| `tests/test_deep_verdict_cli.py::test_import_target_is_free…` | `import_target` gained an additive `module` key; the whole-dict comparison now includes it |
| `tests/test_queuellm_rename_frozen_surface.py` | See WP7 |

## New tests

- **`tests/test_deep_module.py`, 23 tests:**
  - T-LOAD-1..8 plus edge cases, each in a fresh interpreter with stub
    packages.
  - The CLI.
  - A check that the module imports only the standard library.
  - **T-GREP:** no file in `src/`, `scripts/` or `arailctl` imports or
    probes either module except `deep_module.py`, with a self-test of the
    pattern.
- **`tests/test_queuellm_api_rename.py`, 19 tests:**
  - **T-VERDICT:** the pip record for `queuellm-api`, two dists side by
    side, three `import_target` cases plus the override, identity of the
    package layout, the `also:` status line, status with nothing installed,
    and old records.
  - **T-PIN:** the pyproject keys; `setup.sh` reads `queuellm` first, else
    `aerollm`; the stale default is gone; the standalone build script reads
    the pin in three variants.
  - **T-INSTALL-1:** `build-aerollm.sh update` against a local PEP 503 index
    (stub wheels; public PyPI made unreachable) installs `queuellm-api`
    1.2.0. The loader reports 1.2.0 and the channel is "pip (… queuellm-api
    1.2.0 …)".
  - **T-INSTALL-2:** the same, over a venv that already has `aerollm-api`
    1.0.0:
    - before: the fallback loads;
    - after: both dists are installed, `queuellm_api` loads, and
      `ARAIL_DEEP_MODULE=aerollm_api` loads 1.0.0 again (the rollback
      rehearsal);
    - `deep status` shows the `also:` line and "never tested".

## Checks run

- **`shellcheck -S warning` (0.12.0, via `shellcheck-py`)** gives the same
  counts at base and now: `build-aerollm.sh` 0, `setup.sh` 15 (all
  pre-existing). `bash -n` passes on both.
- **Full suite:** see the next section.

## Full suite vs base

Same container and venv; `pytest -q --continue-on-collection-errors`, about
9,040 tests.

| Run | Result |
|---|---|
| Base `2596f0f` (plan only; code = `02fc621`), from a separate worktree, shallow clone | 254 failed, 8,521 passed, 220 skipped, 35 xfailed, 10 errors |
| Branch, loop 1, same checkout, full history | 266 failed, 8,574 passed, 203 skipped, 35 xfailed, 10 errors |

**Every base failure still fails, and none was fixed by accident.** The
branch run had 12 extra ids. Each was traced:

| Extra id(s) | Cause | Verdict |
|---|---|---|
| `test_queuellm_rename_frozen_surface.py` ×2 (`…modified_file`, `…byte_identical_to_base`) | Skipped in the base run (the shallow clone lacked `5f775f1c`); the history was fetched mid-loop. Run on the base with full history, both fail with the same pre-existing drift (see below) | pre-existing |
| `test_cli_{qa_edge,restart,root_start,status,verbs}`, `test_instance_{qa_start,start}` driver scenarios, `test_qa6…::test_perf_gate_state_cheap_under_5ms` (8) | The base run used a worktree with no `.venv` at its root. Re-run on the base **in this same checkout** (changes stashed): all 8 fail there too | pre-existing (environment) |
| `test_deep_verdict_cli.py::test_import_target_is_free…` | Real: it compared `import_target`'s whole dict, and this sprint adds a `module` key | **fixed**: the assertion now expects the additive key (commented) |
| `test_cli_picker.py::test_picker_driver_scenarios` | Failed once in the full run, at scenario S4 (World-mount labelling in the start picker, which this sprint does not touch). It passes when run alone on the branch (247 s) and passed in the base run | intermittent; not caused by this change; noted, not claimed as fixed |

**After the fix:** every test file this sprint touched (11 files)
re-run together: 482 collected, 442 passed, 9 failed, 28 skipped, 3 xfailed.
All 9 failures are in the base failure set.

## Pre-existing issues found (not fixed here; recorded for BACKLOG)

1. **`tests/test_queuellm_rename_frozen_surface.py` is red on `main` with
   full history.** Both base-commit tests fail at `02fc621`. Other sprints
   left drift: `aerollm_version` ×2 in `build-aerollm.sh`; `AEROLLM_MODEL`
   ×3 and `AeroLLMBackend` ×1 in `portal/app.py`; the
   `THIRD-PARTY-LICENSES/mastra/*` files; 8 lines in `pyproject.toml`. CI
   clones shallow, so these tests always skip there and nobody saw it.
   This sprint leaves both failures exactly as they were, apart from adding
   its own CHANGELOG entry to the frozen-paths diff stat.
2. **`tests/test_no_user_visible_aerollm.py` fails at base** on
   `model_resolve.py`'s "aerollm runtime is not installed". The string sits
   in a function this sprint touched, but changing it is display-rename
   work, so it was left alone.
3. **About 254 failures and 10 errors at base in this container.** They are
   environment-specific: no macOS, no Ollama, no models, no network. The
   comparison below is id-for-id.

## Security finding raised to the maintainer (not changed here)

**Dependency confusion on `deep update`.** `pip_install` passes
`--extra-index-url https://pypi.org/simple/`. On 2026-12-20,
`https://pypi.org/pypi/queuellm-api/json` returned **404**: nobody has
registered `queuellm-api` on public PyPI. Anyone could register it and
publish a 1.x wheel above 1.2.0, and pip would pick it from public PyPI,
because pip takes the highest version across both indexes. The old name,
`aerollm-api`, does exist on public PyPI (200; its stale rcs were yanked).
Moving the pin to a new, unregistered name opens this gap. Options:

- (a) drop the public PyPI fallback for this one install;
- (b) register a placeholder `queuellm-api` on PyPI;
- (c) both.

This changes install behaviour beyond the approved plan, so it is the
maintainer's call.

---

# Loop 2 — 2026-12-21 (cloud; after PR #217 merged)

The maintainer said "finish it up". The Mac (M5MB36) is listed for Remote
Control but offers no folders to cloud sessions, so S1, WP5, WP6 and T-ACC
cannot run from here. This loop does what can:

1. **The dependency-confusion gap is closed (option (a)).** `pip_install`
   in `scripts/build-aerollm.sh` no longer passes `--extra-index-url
   https://pypi.org/simple/`: it asks the private index only.
   - Checked first: the real `queuellm-api` wheel declares no dependencies
     (`crates/queuellm-api/pyproject.toml` has no `dependencies`), so
     public PyPI gave nothing but the risk.
   - The header comment and the `pyproject.toml` comment no longer say
     "public PyPI as fallback".
   - New test `test_deep_update_never_adds_public_pypi` captures pip's argv
     through a wrapper interpreter and asserts: only `--index-url
     https://pypi.qukaizen.com/simple/`, no `--extra-index-url`, no
     `pypi.org`, and spec `queuellm-api>=1.2,<2.0`.
   - `shellcheck -S warning` on `build-aerollm.sh`: still 0.
   - Option (b), registering a placeholder `queuellm-api` on PyPI, stays
     the maintainer's choice. It would also protect anyone who installs the
     name by hand.
2. **Found while checking (a):** `aerollm-api` 0.1.0rc1 and rc2 are still
   live on public PyPI. The 2026-08-05 sprint recorded a decision to yank
   them. Filed as BACKLOG QAR-3.
3. **`MAC_RUNSHEET.md`:** a tick-box sheet with copy-paste commands. It
   covers G1, S1 (cargo bare `.so` vs the wheel, each in a scratch venv,
   with the decision table), T-ACC (`deep update`, status, probe, portal,
   preflight, rollback) and the inputs WP5/WP6 need. The preflight command
   in it was run here: it prints the `Requirement` row (absent here, as
   expected).
4. **`sprints/BACKLOG.md`:** QAR-1 to QAR-5 (the pre-existing frozen-surface
   drift, the `model_resolve` display string, the unyanked rcs, the
   intermittent picker scenario, and the eventual removal of the fallback).
5. **Tests run:** `tests/test_queuellm_api_rename.py` (now 20),
   `test_build_aerollm_honest.py`, `test_queuellm_rename_frozen_surface.py`
   and `test_aerollm_bundle_qa_hardening.py`: 61 passed, 42 skipped and 3
   failed. All 3 failures are the known base failures
   (`frozen_surface` ×2, QAR-1, and `test_standalone_route_self_serves_pyproject_pin`).

---

# Loop 3 — 2026-12-21 (cloud; S1 from evidence)

The maintainer said "do as much as you can". M5MB36 still offers no folders
to cloud sessions, so S1 could not run. It was answered from evidence that
is reachable from here. Full write-up: ARCHITECTURE.md §10.

- **The v1.1.0 bundle asset**, downloaded through the GitHub REST API (`gh
  release download` uses GraphQL, which this session refuses). Its sha256,
  `57f30364…`, equals the pyproject pin. Contents: `aerollm_api.abi3.so`,
  `MANIFEST.json`, `LICENSE`, `NOTICE`, plus macOS `._*` resource forks.
  **No `mlx.metallib`.**
- **`strings` on that `.so`** (read only, never executed):
  `PMETAL_METALLIB_PATH`, `/.cache/pmetal/lib/mlx.metallib`, `Failed to
  load the default metallib.`, and a compile-time path inside a
  `/private/tmp/claude-501/…/pmetal-mlx-sys-…` build folder.
- **`pmetal-mlx-sys` 0.2.4** from crates.io (sha256 `8ed70541…`, the same
  as QueueLLM's `Cargo.lock`):
  - `patches/metallib-search-path.patch` makes MLX v0.30.6 try the
    environment variable, then **`$HOME/.cache/pmetal/lib`**, then the
    colocated file.
  - `build.rs` (lines 212–250) copies each build's metallib into that
    cache, and replaces the copy whenever a newer build comes along.
- **QueueLLM's `scripts/build-wheel.sh`** builds with cargo and packages
  `queuellm_api/{__init__.py, queuellm_api.abi3.so, mlx.metallib}`, noting
  "a wheel without it is broken at runtime".

**Conclusions:**
- A bare `.so` works only where `~/.cache/pmetal` exists, which means
  machines that have built pmetal.
- The shipped bundle very likely fails for outside users (BACKLOG QAR-6,
  HIGH).
- On the maintainer's Mac the cache shadows every build's own kernels.
  That is an unproven candidate for the call-2 fault.
- WP5/WP6 must install the package layout. As §7 requires, the design goes
  back to the maintainer as **ruling R5** (§10.3): (a) install QueueLLM's
  own wheel, recommended, or (b) hand-install the layout. There is also
  the R5-k add-on, which sets `PMETAL_METALLIB_PATH` to the colocated
  metallib before import.

**MAC_RUNSHEET.md step 1 rewritten.** Every probe runs with an empty
`HOME`:
- 1a: the bare `.so`, expected to fail as an outside user and pass as the
  maintainer.
- 1b: the package layout assembled from the cargo build, expected 5/5.
  No index needed.
- 1c: the wheel (needs G1).
- 1d: the current v1.1.0 bundle as an outside user.
- 1e: optional, the mismatched-kernel hypothesis.

The decision table and the WP5/WP6 inputs (now including R5) were updated
to match.

**Not done:** WP5/WP6 code. It waits on R5.

---

# Loop 4 — 2026-12-22 (cloud; ruling R5 = a + R5-k)

The maintainer answered "ok, keep going" to "install QueueLLM's own wheel,
with the R5-k kernel pin?". The design is in ARCHITECTURE.md §10.4.

## Built

- **R5-k, `src/arail/deep_module.py` rule 5.**
  - Before `load()` imports a module, `PMETAL_METALLIB_PATH` is set to the
    `mlx.metallib` beside that module, when the variable is unset and the
    file exists. A value that is already set is left alone.
  - New helpers: `colocated_metallib()`, `kernel_pin()` and
    `planned_kernels()`. The last one answers without importing.
  - `deep status` prints a `kernels:` line: beside the module / from the
    variable / "not pinned …" with the consequence.
- **Provenance:** `runtime_names.runtime_provenance` now hashes the single
  extension inside a package (`__file__` is `__init__.py` in the wheel
  layout). Before, a bundle install could never read as `bundle`.
- **WP5, `scripts/build-aerollm.sh` `build` / `auto` (R3-a, R5-a).**
  - `crates/queuellm-api` builds; the pre-rename crate and "neither" are
    refused.
  - It runs the checkout's own `scripts/build-wheel.sh`, reads the
    `Packaged:` line, and copies the wheel into the script's own `mktemp`
    folder. That way pip never sees a checkout path with spaces, quotes, a
    backslash or a newline in it.
  - `wheel_facts` reads the wheel with `python -I`: unsafe member paths are
    rejected; `__init__.py`, the `.so` and `mlx.metallib` must all be
    there. The script then checks the `.so` for the poison marker and runs
    `pip install --no-index --no-deps --force-reinstall`.
  - It proves the loaded file is the wheel's `.so`. On a mismatch it runs
    `pip uninstall` and says that an earlier queuellm-api is gone too.
  - It writes the build marker under its frozen name, with
    `crate: crates/queuellm-api` and `wheel`.
  - Status `crate:` lines and the refusal messages were rewritten.
- **WP6, `scripts/package-aerollm-bundle.sh`.**
  - It packages QueueLLM's wheel, either built by the checkout's
    `build-wheel.sh` or given as `QUEUELLM_WHEEL`, which needs
    `QUEUELLM_COMMIT`. It refuses a wheel without `mlx.metallib` or with
    the poison marker.
  - MANIFEST keeps `schema` and every key, with `sha256` still the `.so`
    digest, and adds `format`, `wheel` and `wheel_sha256`. Values go to
    Python as argv; no bash-4-only syntax.
  - The tarball keeps its frozen name and holds exactly four members.
    `COPYFILE_DISABLE=1` stops macOS `._*` members.
- **WP6, `scripts/build-aerollm.sh bundle`.**
  - New pin key `aerollm_bundle_format`: absent means `so`, the v1.1.0
    bundle. Since the format is known before the download, each format's
    guards still run before the tarball is read. The Mac-only S11/F7 tests
    require that order.
  - The download/verify/extract block moved, unchanged, into
    `fetch_bundle`, and both formats call it.
  - `bundle_install_wheel` runs, in order:
    - the import-target check on the package directory;
    - idempotence (same tag, the marker names the installed `.so`);
    - F7 (never replace a `queuellm_api` this channel did not install; it
      names a source build when the build marker matches);
    - `fetch_bundle`;
    - the MANIFEST checks (format, wheel name, `wheel_sha256`);
    - `wheel_facts` (`.so` vs MANIFEST `sha256`, `mlx.metallib` present,
      Mach-O magic);
    - the pip install, with the marker backed up and restored on failure;
    - the marker written from MANIFEST, and the quarantine attribute
      stripped.
  - A wheel tarball under an `so` pin gets a plain message naming the key.
- **`deep_verdict.import_target(dest, package=True)`** and the CLI form
  `target --package <dir>`, for the package layout.
- **Docs:** `docs/cli.md` (the channel table, auto, the new
  `AEROLLM_BUNDLE_FORMAT` knob, "every channel installs the wheel layout",
  kernels, wheel-bundle checks), `docs/releasing.md` (the wheel producer,
  both modes, the format pin, post-publish as an outside user),
  `README.md`, `CHANGELOG.md`, and the comment on the portal backend
  config. `deep_module.REMEDY`, the `deep_verdict` status hint and the
  `setup.sh` failure hint now say `deep rebuild` needs a QueueLLM
  checkout.
- **`MAC_RUNSHEET.md` §3** has the WP5 acceptance run and the WP6
  cut/publish/pin steps, with the exact commands.

## Not done (maintainer, on the Mac)

The `v1.2.0` release and its asset; then the pin PR
(`aerollm_bundle_tag`, `aerollm_bundle_sha256`,
`aerollm_bundle_format = "wheel"`, `BUNDLE.json`, NOTICE, the
frozen-surface values), which the cloud session opens once it has the
sidecar line and the MANIFEST; then the post-publish check as an outside
user.

## Tests

**New:**
- `tests/test_deep_module.py`: 6 R5-k tests (pinned, preset respected, no
  metallib, the module actually imported, set before import, a bare
  extension).
- `tests/nucleus/test_runtime_names.py`: provenance inside a package.
- `tests/test_queuellm_api_rename.py`: the stub wheel carries
  `mlx.metallib`; the `kernels:` line, end to end.
- **`tests/test_queuellm_wheel_bundle.py`, 21 tests:** the producer (four
  members, MANIFEST, refuses a wheel without kernels, the given-wheel mode
  needs a commit and stays byte-identical, refuses the pre-rename
  checkout); the installer (happy path, idempotent and `--force`, keeps the
  v1.1.0 `.so` for rollback, F7, the source-build refusal, the shadowing
  guard before the tarball is read, 7 tamper cases, a wheel under an `so`
  pin, an unknown format, an import failure restoring the marker, the
  format read from pyproject). The macOS-only installer runs here by
  putting a stub `uname` on PATH.
- **`tests/fakes/fake_queuellm_checkout.py`:** a checkout with
  `crates/queuellm-api` whose stub `scripts/build-wheel.sh` writes a real,
  pip-installable wheel in QueueLLM's layout.

**Migrated, because the contract changed by ruling** (same property, new
mechanism; each has a comment):

| Old test | Now |
|---|---|
| S1 no checkout | new clone hint (crates/queuellm-api) |
| S2 renamed crate refused | S2 **pre-rename** crate refused |
| S3 neither | same, crates named in the new order; + S3b no `build-wheel.sh` |
| S4 pip aerollm package shadows; owner as far as provable | S4 a PYTHONPATH `queuellm_api` shadows the package (owner named); + a pip install in the same site is replaced, not refused |
| S5 poison marker | same on the wheel's `.so`; + S5b no `mlx.metallib`; + S5c failed build / no `Packaged:` line |
| N3 artifact unreadable by grep (root-skipped) | removed: the checked `.so` is one this script writes and reads; `refuse_poisoned` keeps the fail-closed branch |
| N4, M4 ×2 (marker commit honesty) | same, on the wheel build |
| S6 good build, dirty, auto with old crate | same with pip + wheel, `crate`/`wheel` in the marker, a `kernels:` line; auto with the **renamed** crate; + both crates build the renamed one |
| S7 mismatch removes copy; previous file put back | mismatch → `pip uninstall`, no marker; import failure → removed, says the earlier one is gone (pip cannot restore it) |
| S8 auto refuses renamed crate / neither; forced dev | auto refuses the **pre-rename** crate / neither; forced dev refuses the pre-rename crate |
| S9 crate lines, maintainer hint | new wording |
| docs test (cli.md, README) | new sentences |
| temp backups left behind | no temp files after two builds |
| qa_deep_honest_setup: hostile paths ×5, backslash/newline ×2, both crates, marker detached/no git ×2, leading dash, read-only site | same scenarios on the wheel build |
| local_sibling_build ×2 | new hint; dev channel = `build-wheel.sh` + local pip install |
| bundle producer filename, dirty worktree, release tag | fake checkout with `build-wheel.sh`; the consumer half of the filename test still needs macOS, as at base |
| install hints ×2, deep_verdict_cli status | rebuild hint "needs a QueueLLM checkout" |
| frozen surface | `SPRINT_ALLOWED` extended for the removed pre-rename build commands (counts computed from the diff); the allowed token set gains `libaerollm_api` |

**Unchanged and still Mac-only:** S11, W1, F7 and QA-8 cover the bare-`.so`
bundle. Its code path is unchanged apart from moving into `fetch_bundle`
(called at the same point) and a new check that a wheel tarball under an
`so` pin is refused.

`shellcheck -S warning`: 0 on `build-aerollm.sh` and
`package-aerollm-bundle.sh`. `bash -n` passes on all three scripts.

## Full suite (loop 4 vs loop 1, the same container, venv and checkout)

| Run | Result |
|---|---|
| Loop 1 (≈ `main` before loop 4) | 266 failed, 8,574 passed, 203 skipped, 35 xfailed, 10 errors |
| Loop 4 | 267 failed, 8,606 passed, 202 skipped, 35 xfailed, 10 errors |

The 32 more passing tests are this loop's new ones. Four ids failed in
loop 4 that did not in loop 1:

| Id | Cause | Verdict |
|---|---|---|
| `test_qa_deep_honest_retest.py::…glob_characters_builds_and_verifies` | Still built the pre-rename checkout | **migrated** to the wheel build; passes |
| `test_qa_deep_honest_setup.py::…no_user_facing_text_sends_…deep_rebuild…` | A new `cli.md` bullet named `deep rebuild` without saying who it is for | **fixed**: "(maintainers, with a QueueLLM checkout)" |
| `test_docs_routes.py::test_viewer_renders_largest_doc_under_perf_budget` | Timing under full-suite load | passes alone (with the longer `cli.md`) |
| `portal/test_opencode_lifecycle.py::…test_concurrent_restart_serializes` | Timing under load, in an area this sprint does not touch; its sibling `test_restart_picks_up_new_env` went the other way | passes alone |

Three loop-1 failures no longer fail: the `import_target` dict test, fixed
in loop 1; the opencode sibling; and the perf gate, which is timing.

---

# Loop 5 — 2026-12-23 (on the maintainer's Mac via Remote Control)

The maintainer allowed this cloud session to use `~/ProJects` on M5MB36 (an
M5 Max, macOS 27.2.1 build 26B131, Xcode 27.3, Rust 1.95.0). Everything below
ran there. The scratch locations were `/tmp/qllm-120` (a worktree at 1.2.0,
`feae2a9b`), `/tmp/qar-align`, `/tmp/s1b`, and the test lab
`~/ProJects/arail-qar-wt`, a worktree of `main` at `8a834c9f` with its own
`.venv`. The live lab `arail-buddy-wt` was only read, never changed.

1. **G1 fails.** The private index lists no version of `queuellm-api`
   (`from versions: none`), so 1.2.0 is not uploaded.
2. **QueueLLM's `build-wheel.sh` at 1.2.0 fails its own smoke test**:
   `dlopen … mis-aligned LINKEDIT string pool, fileOffset=0x012D4584`. The
   dylib itself will not load (`ctypes.CDLL`).
3. **Diagnosis:**

   | Finding | Evidence |
   |---|---|
   | Not stale artifacts | `CARGO_TARGET_DIR` unset; the dylib (Dec 22 22:16) came from a cold build, and the pmetal cache was written at 22:15 |
   | The string pool is misaligned | `LC_SYMTAB stroff` 19,744,132 = 0x12D4584 (4 mod 8) |
   | ~~Not Rust's strip~~ (wrong, see step 6) | a tiny cdylib with default strip and with strip off: both load (its count was even); re-running Xcode `strip -S` / `-x` on copies keeps it misaligned (the pad was already gone) |
   | Both Xcode 27 linkers do it | relinked with the CLT `ld-27106.1` (`LC_BUILD_VERSION` tool ld 27106.1): same offset. The original was `ld-27200`, linker-signed |
   | The old linker did not | the live lab's `aerollm_api.abi3.so` (Sep 24, ld **1267.0**): stroff 0x122D2E0 (aligned), loads |
   | Same fixup format | both use `LC_DYLD_INFO_ONLY` |
   | ~~Chained fixups fix it~~ (luck, see step 6) | `cargo rustc -p queuellm-api --features extension-module --lib -- -C link-arg=-Wl,-fixup_chains`: `LC_DYLD_CHAINED_FIXUPS`, stroff 0x12D5998 (aligned), loads |

   Things that did not work and were reverted: building with
   `DEVELOPER_DIR` set to the CLT (QueueLLM's build script requires Xcode's
   `metal`), and a linker wrapper applied to the whole workspace (it broke
   the proc-macro dylibs, E0463).
4. **Generation, as an outside user:** `/tmp/s1b` is a fresh venv with the
   relinked `.so`, `__init__.py` and `mlx.metallib` as QueueLLM's wheel lays
   them out.
   - `import queuellm_api`: 1.2.0, `Runtime` present; ARAIL's loader picks
     `queuellm_api`.
   - `HOME=$(mktemp -d) PYTHON=/tmp/s1b/bin/python
     ARAIL_MODELS_DIR=…/arail-buddy-wt/lab/models ./arailctl deep probe`:
     **5/5**, median 11.2 s (Qwen3-30B-A3B-Instruct-2507-4bit, 16.0 GiB,
     ring depth 4). The verdict was recorded in the test lab only.
5. **The first fix in QueueLLM** (superseded by step 6):
   cdarnell/qukaizen-queuellm#401, first commit.
   - `build.rs` emits `cargo:rustc-link-arg-cdylib=-Wl,-fixup_chains` on
     macOS.
   - The wheel is tagged `cp39-abi3-macosx_12_0_arm64`.
   - Verified with the PR's exact diff on `/tmp/qllm-120` (patch sha256
     `ab8b09a0…` on both ends). `bash scripts/build-wheel.sh` exits 0 with
     `smoke OK: 1.2.0`, wheel sha256 `f51e3914…`. The build-script output
     shows the flag, and the wheel's `.so` has chained fixups and is
     aligned.
   - The wheel's `.so` (`03fede67…`) and `mlx.metallib` (`5e40e7c5…`) are
     byte-identical to the ones that passed 5/5 in step 4.
   - Linux: fmt, check and clippy `-D warnings` on `queuellm-api` are
     clean.
6. **CI disproved step 5; the real cause is Rust's strip.**
   - **The CI failure.** #401's `install-smoke` job, on the same Mac's
     runner, built the merge commit with the chained-fixups flag. The
     import still failed, at `fileOffset=0x012D59D4`.
   - **The layout.** In every Rust build here, the string pool starts right
     after the indirect symbol table (`stroff = indirectsymoff +
     4·nindirectsyms`). So its alignment is the parity of that count:
     - 1.2.0 without chained fixups: 943 entries, misaligned;
     - with chained fixups: 940, aligned;
     - the September binary: 930, aligned.
   - **Plain C pads.** Plain C dylibs from the same `ld-27200`, with odd
     counts (3 to 11), keep a 4-byte pad, so the linker pads. Xcode's
     `strip -S` / `-x` keep that pad.
   - **The proof.** Relinking 1.2.0 with `cargo rustc … -- -C strip=none`
     gave 943 entries, a 4-byte pad, an aligned pool, and `dlopen OK`.
     With `-C strip=debuginfo` (the release default): 943 entries, no pad,
     misaligned. rustc's own post-link strip drops the pad.
   - **What else was ruled out:**
     - `ld -ld_classic` is gone in `ld-27200`;
     - `rust-objcopy` copies LINKEDIT as it is;
     - `rust-lld` can't read the Xcode 27.3 SDK's `.tbd` files ("unknown
       architecture").
     - On the way, lld reported that `onig_sys` objects target macOS 27.3
       and `pmetal-mlx-sys` 14.0, so the `macosx_11_0` wheel tag likely
       overstates what the wheel supports. That is a QueueLLM finding,
       noted on #401.
   - **The fix.** #401's second commit sets
     `[profile.release.package.queuellm-api] strip = "none"` and reverts
     the flag and the tag.
   - **Verified on `/tmp/qllm-120`** (patch sha256 `6879ad04…` on both
     ends, plus main's `queuellm-api/src/lib.rs`):
     - CI's exact `cargo build --locked --release -p queuellm-api --features
       extension-module` gives 943 entries, aligned, `dlopen OK`;
     - `build-wheel.sh` gives `smoke OK: 1.2.0`, wheel sha256 `ec75be78…`;
     - `pip install` into a fresh venv `/tmp/s1c`, then `import
       queuellm_api`: 1.2.0.
   - **`deep probe` on the final wheel (2026-12-24): 5/5.**
     - With the lab model it refused to start twice (15.7, then 17.5 GiB
       free, of 18.0 needed), and it was not forced.
     - So it ran with `gpt-oss-20b-MXFP4-Q4` (10.4 GiB, MoE) from
       `/Users/Shared/models`, by calling the module directly:
       `env -i PATH=/usr/bin:/bin HOME=$(mktemp -d)
       ARAIL_MODELS_DIR=/Users/Shared/models
       AEROLLM_MODEL=gpt-oss-20b-MXFP4-Q4 /tmp/s1c/bin/python -m
       arail.deep_probe`. `arailctl` re-reads `.env` after the
       environment, so it ignores an `AEROLLM_MODEL` set on the command
       line.
     - Result: **5/5**, median 59.8 s, ring depth 2, load 0.3 s. Call 2
       passed (66.8 s, 145 words).
     - So the final wheel generates. The 30B lab model has not run on it
       yet, but the same code passed with it in step 4.
7. **ARAIL changes in this loop:** docs only:
   - `docs/releasing.md`: a wheel built with #401;
   - ARCHITECTURE §10.5, SPRINT.md and MAC_RUNSHEET.md.

---

# Loop 6 — 2026-12-24 (§3a and the §3b rehearsal, on the Mac)

QueueLLM #401 was squash-merged at the maintainer's request, so `main` is now
`0ee4939caba922a754ccd230aa301de4b7a6815d`. That commit was fetched into the
Mac's QueueLLM checkout. The maintainer approved checking it out after seeing
the raw diff against the checkout's `HEAD`: 439 paths, of which only
`CLAUDE.md` is on the highlight list; no submodules, no
`.gitattributes`/`.lfsconfig`. It was checked out, detached, in
`/tmp/qllm-120`.

1. **Wheel from `main`.** `scripts/build-wheel.sh` gave `smoke OK: 1.2.0`.
   - Wheel `queuellm_api-1.2.0-cp39-abi3-macosx_11_0_arm64.whl`, sha256
     `ebb4c160…98ec`.
   - The `.so` (sha256 `a1bd543d…e965`) has 942 indirect symbols and an
     aligned string pool.
   - `mlx.metallib` (`5e40e7c5…`) matches the build's own pmetal output.
   - Its own `deep probe`, in fresh venv `/tmp/s1d` with an empty `HOME` and
     the lab's 30B model (19.5 GiB free): **5/5**, median 11.6 s.
2. **§3a `deep rebuild`** in the test lab (`arail-qar-wt`,
   `ARAIL_AEROLLM_REPO=/tmp/qllm-120`):
   - It ran QueueLLM's `build-wheel.sh` and `pip`-installed the wheel:
     `QueueLLM installed (source build 1.2.0, sha256 a1bd543d4d26…)`.
   - `deep status`: `channel: source build — QueueLLM commit 0ee4939`, and
     `kernels: …/queuellm_api/mlx.metallib (beside the module; ARAIL set
     PMETAL_METALLIB_PATH)`.
   - `HOME=$(mktemp -d) ./arailctl deep probe`: **5/5**, median 8.5 s.
3. **§3b packaged, not published.**
   - The wheel was copied to `/tmp/qar-align/release/` and packaged from
     there, so the same bytes can go to the index:
     `ARAIL_RELEASE_TAG=v1.2.0
     QUEUELLM_WHEEL=/tmp/qar-align/release/queuellm_api-1.2.0-cp39-abi3-macosx_11_0_arm64.whl
     QUEUELLM_COMMIT=0ee4939caba922a754ccd230aa301de4b7a6815d
     scripts/package-aerollm-bundle.sh`.
   - `aerollm-api-v1.2.0-macos-arm64.tar.gz`, sha256
     `944812f5ca6fa2f46d1cb4b6cd10c2196519022c48b81c3de9d692a3a345253f`.
   - The tarball holds the wheel, `MANIFEST.json` (`format: wheel`,
     `wheel_sha256 ebb4c160…`, `sha256 a1bd543d…`, `aerollm_commit
     0ee4939c…`, `dirty false`), `LICENSE` and `NOTICE`.
4. **The bundle install path, rehearsed from the local tarball.**
   - The command:
     `PYTHON=/tmp/s3pre/bin/python ARAIL_AEROLLM_REPO=/nonexistent
     AEROLLM_BUNDLE_FILE=… AEROLLM_BUNDLE_TAG=v1.2.0
     AEROLLM_BUNDLE_SHA256=944812f5… AEROLLM_BUNDLE_FORMAT=wheel
     ./arailctl deep install`, with an empty `HOME`.
   - The checksum verified, and `pip` installed the wheel:
     `installed (bundled 1.2.0, sha256 a1bd543d4d26…)`. `import
     queuellm_api` gives 1.2.0, with `mlx.metallib` beside the module.
   - Its probe refused for memory (14.4 of 18 GiB free). The installed
     `.so` and `mlx.metallib` are byte-identical to step 2's, which passed
     5/5.
5. **Not done, publishing:** the 1.2.0 upload to the private index, and the
   `v1.2.0` GitHub release with its two assets. Both are the maintainer's
   steps. The pin PR waits for the release.

---

# Loop 7 — 2026-12-24 to 2026-12-28 (publish, a NOTICE defect, the pin)

1. **QueueLLM 1.2.0 on the private index** (2026-12-24, at the maintainer's
   "Publish both"). `twine upload --repository qukaizen` put
   `queuellm_api-1.2.0-cp39-abi3-macosx_11_0_arm64.whl` on
   `https://pypi.qukaizen.com/simple/queuellm-api/`, which lists it with
   sha256 `ebb4c160…98ec`, the same file as loop 6.
2. **ARAIL release `v1.2.0`** (2026-12-28, once the Mac reconnected). It was
   created on `main` (`8a834c9f`) and the loop-6 bundle uploaded (sha256
   `944812f5…253f`). A REST re-download matched the digest.
3. **The defect, found while preparing the pin.**
   - The bundle's `NOTICE` (566 bytes) is not QueueLLM's NOTICE at the wheel's
     commit `0ee4939c`. It is byte-identical to the Mac checkout's `NOTICE` at
     `a90d1133`, 48 commits behind.
   - At `0ee4939c`, the NOTICE credits mlx-examples/mlx-lm (Apple, MIT),
     mlx-vlm (Prince Canuma, MIT) and mlx-rs (MIT or Apache-2.0), and points to
     `LICENSES-THIRD-PARTY.md` for their texts. The bundle had neither.
   - The wheel itself has no licence files (only `queuellm_api/*` and
     `dist-info/{WHEEL,METADATA,RECORD}`), so the tarball's files are the
     outside user's only attribution.
   - Cause: `package-aerollm-bundle.sh` ran `cp "$AEROLLM_REPO/NOTICE"`, which
     reads the working tree. With `QUEUELLM_WHEEL` + `QUEUELLM_COMMIT`, nothing
     tied the checkout to the commit.
4. **Ruling:** the maintainer chose "Fix and replace asset" over pinning as is.
5. **The fix** (`55b67133`).
   - The producer reads `NOTICE`, and `LICENSES-THIRD-PARTY.md` when present,
     with `git show <commit>:<file>`, and ships both.
   - It refuses when the commit is not in the checkout, when the commit has no
     NOTICE, or when NOTICE names a third-party file the commit lacks.
   - Five new tests in `tests/test_queuellm_wheel_bundle.py`. The four producer
     tests fail on the old script; the fifth (the installer accepts the extra
     member) passes on both, as intended. 26/26 pass.
6. **Repackaged and replaced.**
   - The script at `55b67133` (sha256 `18a0abfb…`, extracted with `git show`
     into `/tmp/qar-align/pkg`; nothing checked out on the Mac) was run on the
     same wheel (`ebb4c160…`, recovered from the loop-6 stage directory after a
     reboot cleared `/tmp`), with `QUEUELLM_COMMIT=0ee4939c…`.
   - The new tarball (sha256 `2451df2a2daba060ef610f7d2456c5c8dca6d06c78b96b36a594317c216e01b6`)
     holds the wheel, `MANIFEST.json`, `LICENSE`, `NOTICE` (1255 bytes) and
     `LICENSES-THIRD-PARTY.md` (21098 bytes). Both licence files `cmp`-match
     `0ee4939c`.
   - Offline install with `main`'s installer, empty `HOME`: checksum verified,
     `installed (bundled 1.2.0, sha256 a1bd543d4d26…)`, `import queuellm_api`
     gives 1.2.0. The `.so` is byte-identical to the one that passed 5/5 in
     loop 6, so no new probe was run.
   - `gh release upload v1.2.0 … --clobber` replaced both assets. A REST
     re-download gives `2451df2a…01b6` and the five members.
7. **The pin** (this branch).
   - `pyproject.toml`: `aerollm_bundle_tag = "v1.2.0"`,
     `aerollm_bundle_sha256 = "2451df2a…01b6"`, `aerollm_bundle_format = "wheel"`.
   - `THIRD-PARTY-LICENSES/aerollm/`: `BUNDLE.json` from the tarball's
     MANIFEST; `NOTICE` and the new `LICENSES-THIRD-PARTY.md` from the tarball;
     README rewritten for the wheel bundle. `LICENSE` unchanged.
   - Root `NOTICE`: the QueueLLM section, with the MIT credits (A4).
   - Tests: the frozen-surface pins moved to the new values, and the T-QAR
     frozen-path test admits exactly these files and pin lines. The compliance
     test compares against the bundle commit, not the sibling's working tree,
     and checks the MIT text travels with a NOTICE that points to it.
   - The three known base failures stay failing (`frozen_surface` ×2,
     `test_standalone_route_self_serves_pyproject_pin`). The token-drift output
     is identical before and after; the path list gains only the re-pinned
     files.
8. **Full suite vs loop 4** (same container and venv, `pytest -q
   --continue-on-collection-errors -rfE`):

   | Run | Result |
   |---|---|
   | Loop 4 | 267 failed, 8,606 passed, 202 skipped, 35 xfailed, 10 errors |
   | Loop 7, before the guard fix below | 266 failed, 8,823 passed, 204 skipped, 41 xfailed, 10 errors |

   Three ids failed that did not in loop 4:

   | Id | Cause | Verdict |
   |---|---|---|
   | `test_mastra_qa.py::test_setup_path_untouched_by_branch` | The Mastra spike's guard allows only mastra-related additions or comments in `pyproject.toml` against `origin/main`. The re-pin moves three keys and rewords their comment | **amended**: it now ignores the three `aerollm_bundle_*` keys and comment-only or blank lines; everything else it checks is unchanged. Passes |
   | `test_qa_aiml_slm_engine.py::test_sigterm_to_the_parent_does_not_orphan_the_child` | "harness child never started" | pre-existing: fails twice on plain `main` (`8a834c9f`) in a worktree in this container |
   | `portal/test_opencode_lifecycle.py::TestRestartEnv::test_restart_picks_up_new_env` | Timing under full-suite load (its sibling did the same in loop 4) | passes alone, on the branch and on `main` |

   Four loop-4 ids no longer fail. Two are the timing tests loop 4 already
   recorded. The other two (`test_qa_deep_honest_retest` glob, `test_qa_deep_honest_setup`
   `deep rebuild` wording) were fixed in loop 4 after its run.
9. **Merged** as #220 (`57fdbe32`, 2026-12-29), after one CI fix: the Buddy
   floor job lacked `fastapi`, which `tests/conftest.py` imports since
   `852e72ae`. It was red on `main` too (`45d88e09`).
10. **Post-publish check** (`MAC_RUNSHEET.md` §3b, last box), on the Mac:
    - **Setup:** `main` at `57fdbe32` was extracted with `git archive` into a
      fresh folder, and a Python 3.12 venv was made. `HOME` was empty, and
      `ARAIL_AEROLLM_REPO=/nonexistent`.
    - **`deep install`: passed.** It downloaded the `v1.2.0` asset from GitHub,
      checksum `2451df2a…` verified, and installed bundled 1.2.0 with the `.so`
      at `a1bd543d…`. `import queuellm_api` gives 1.2.0 from the venv's
      site-packages.
    - **Python 3.15 fails.** A venv on the Mac's default `python3` (3.15) can't
      install arail itself (`pip` `ResolutionImpossible`). The deep install
      still succeeds on it. That's a separate issue about Python version
      support, not this sprint's.
    - **`deep probe`: not run.**
      - With no `AEROLLM_MODEL`, it stops on "model dir missing", as an outside
        user without weights should.
      - Pointed at the lab's `Qwen3-30B-A3B-Instruct-2507-4bit`, it refuses
        with 15.3 GiB available against 18.0 GiB needed, because the lab was
        running. It was not forced, and the lab was not stopped.
      - The same `.so` passed 5/5 in loop 6.
      - **Run on 2026-12-29 with the lab stopped: 5/5 passed, median 10.3 s**
        (calls 10.3 / 28.5 / 9.8 / 35.0 / 8.0 s), with the outside-user venv
        and that model.
        - **Why `--force`:** even with the lab stopped, the probe counted 15.4
          GiB available against its 18.0 GiB bar. Its figure leaves out file
          cache that macOS reclaims on demand: `memory_pressure` reported 83%
          free, and no process was over 1.4 GiB. The bar exists to stop a
          second copy pushing the Mac into swap, and no other copy was loaded.
          So it was run with `--force`, which then reported 16.2 GiB available.
        - Swap stayed at 3,052 MB before and after.
        - **Follow-up, not in this sprint:** the probe's memory bar undercounts
          reclaimable memory on macOS, so it refuses on an idle Mac.

**Sprint closed 2026-12-29.** Every channel installs QueueLLM's
`queuellm_api` wheel; `deep install` pins ARAIL `v1.2.0` (QueueLLM 1.2.0,
built from `0ee4939c`), and an outside user's real download installs it and
passes the probe.
