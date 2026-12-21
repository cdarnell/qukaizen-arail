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
