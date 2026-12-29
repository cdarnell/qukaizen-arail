# ARCHITECTURE — queuellm-api-rename (plan phase, APPROVED)

**Sprint:** `sprints/2026-12-17-queuellm-api-rename/`
**Base:** origin/main `02fc621`
**Status:** approved by the maintainer 2026-12-20. Rulings R1–R4 were each
taken as option **a** (the recommendation), and §3 records them. §4 is
the design to build. The rejected options stay in §3 for the record.
Build opens with spike S1 (§7), whose result can send §4.4/§4.5 back to the
maintainer.

---

## 1. Context

QueueLLM renamed its Python surface. From 1.2.0 the wheel is published to the
private index only as `queuellm-api` (module `queuellm_api`). `aerollm-api`
(module `aerollm_api`) stays on the index at 1.0.0 with no new releases, and
1.1.0 will never exist (qukaizen-queuellm `CHANGELOG.md` `[1.2.0]`, #368).

ARAIL today is wired to the old name in four layers:

| Layer | Where | Today |
|---|---|---|
| Install pin | `pyproject.toml` `[tool.arail.package-sources]` | `aerollm = "aerollm-api>=1.0,<2.0"`, `aerollm_index`, `aerollm_bundle_tag = "v1.1.0"`, `aerollm_bundle_sha256 = "57f30364…"` |
| Bundle | `THIRD-PARTY-LICENSES/aerollm/BUNDLE.json`; GitHub Release `v1.1.0` asset `aerollm-api-v1.1.0-macos-arm64.tar.gz` | QueueLLM 1.0.0 @ `2ae56afb`, bare `aerollm_api.abi3.so` |
| Installer | `scripts/build-aerollm.sh` (bundle / index / source), `scripts/package-aerollm-bundle.sh` (producer) | Installs `aerollm_api.abi3.so`; refuses a checkout with `crates/queuellm-api` |
| Import | 14 Python/shell sites (§4.2) | Each spells `aerollm_api` itself, except the two "frozen name" constants |

Two constants claim to be the single home of the name, and neither is:
`deep_verdict.FROZEN_MODULE = "aerollm_api"` ("frozen surface: never rename";
`NATIVE_MODULE_NAMES` already lists both names) and
`nucleus/runtime_names.PY_MODULE = "aerollm_api"` (enforced only inside
`arail.nucleus` by T-RT-2's grep test).

## 2. Findings that change the brief

These came out of reading both repos. Each one changes something in the plan.

**F1. The native module cannot keep the old name.** `crates/queuellm-api`
builds `#[pymodule] fn queuellm_api` (`src/lib.rs:1431`), so the extension
exports `PyInit_queuellm_api`. Python finds that symbol from the file name, so
a 1.2.0 binary renamed to `aerollm_api.abi3.so` fails to import. Any 1.2.0
install, from any channel, therefore puts a `queuellm_api` file or package on
the path. A loader is required; a file rename is not an option.

**F2. The 1.2.0 wheel is a package, not a bare `.so`.** The wheel uses
maturin's `python-source = "python"` layout:
`queuellm_api/__init__.py` re-exports `queuellm_api/queuellm_api.abi3.so`. Its
comment says the layout exists to ship `mlx.metallib` next to the `.so`,
"without [which] the MLX runtime errors with 'Failed to load the default
metallib'". ARAIL's bundle and source channels install a bare top-level
`.so` built with `cargo build`, not maturin (`build-aerollm.sh:35` explains
why: maturin breaks the Metal kernel compile on macOS arm64). The 1.0.0 bare
`.so` generates today, so cargo builds presumably find their metallib another
way, but nobody has checked this on 1.2.0 (pyo3 0.22 → 0.30, newer MLX). This
is spike S1 (§7), and it must pass before R2 or R3 can be built.
`deep_verdict` already separates `resolves_to` (package `__init__.py`) from
`native_path` (the `.so`), so identity works for both layouts.

**F3. 1.2.0 may not be on the index yet.** qukaizen-queuellm `main`
(`60760ae`) has no upload record in `SECURITY.md`, and its CHANGELOG still
reads "Not uploaded yet". This session cannot reach `pypi.qukaizen.com`. This
is entry gate G1 in SPRINT.md.

**F4. There are more import sites than the brief lists.** In addition to
the eight it names, these also spell the name: `deep_probe.py:366,827-832`,
`nucleus/preflight.py:226-232`, `nucleus/providers/queuellm.py:65`,
`scripts/setup.sh:677`, `scripts/deep_honest_win.py:917`, five helpers in
`build-aerollm.sh` (`import_ok`, `aerollm_version`, `check_import_target`,
`verify_loaded`, `verify_or_die`), and the pip-distribution lookups in
`deep_verdict._pip_record` / `_owner_of`, which search only for `"aerollm-api"`.
§4.2 has the full table.

**F5. Two tests pin the exact bytes this sprint must change.**
`tests/test_queuellm_rename_frozen_surface.py`, from the 2026-10-07 display
rename, asserts the pyproject pin, the build-script pin lines (including
`AEROLLM_PIP_SPEC="${AEROLLM_PIP_SPEC:-aerollm-api}"`), the NOTICE and
BUNDLE.json sha256, and that no `aerollm[_-]api` token disappears from any
file modified since `5f775f1c`. Its own docstring hands the NOTICE/BUNDLE
change to "the bundle re-pin sprint (A4)"; this sprint is that one if R2 is
yes. The test is amended on purpose, with the reason recorded in its
docstring (§6, T-FROZEN). It is not deleted.
`tests/test_aerollm_bundle_compliance.py` checks that BUNDLE.json matches the
pinned tag, and keeps doing so.

**F6. setup.sh carries a stale fallback pin.** `scripts/setup.sh:145` has
`AEROLLM_PIP_SPEC="aerollm-api>=0.1,<0.2"` for the case where pyproject can't
be read. It is fixed while that block is open.

**F7. `deep install` is the bundle channel.** `arailctl:819-821`:
`install → build-aerollm.sh bundle`, `update → … update` (index),
`rebuild → … build` (source). So "`deep install` picks up 1.2.0" holds only if
a 1.2.0 bundle is cut (R2). Without one, the 1.2.0 path is `deep update`, and
T-INSTALL tests that verb instead.

**F8. Two runtimes in one process is a new hazard.** Once both modules can be
installed side by side, a process that imports `queuellm_api` in one place and
`aerollm_api` in another loads two MLX/Metal runtimes. The loader therefore
returns whichever module is already in `sys.modules` and never imports the
second one. A grep test bans direct imports everywhere else.

**F9. A pip pin cannot say "A or else B".** "`queuellm-api>=1.2,<2.0` with
`aerollm-api` kept as a fallback" cannot be written as one requirement
specifier. The fallback belongs in the loader, at import time. The install pin
names only `queuellm-api`. An existing `aerollm-api` 1.0.0 install is left in
place by pip (different distribution) and keeps working through the loader.

## 3. Maintainer rulings (recorded 2026-12-20)

### R1 — Lift the "never rename" freeze?

**Ruling (2026-12-20): a.** Lifted for the module and distribution name only.

The freeze is stated in three places: `deep_verdict.py:54` ("frozen surface:
never rename"), `runtime_names.py:29`, and ARAIL `CLAUDE.md` § Naming (lines
43-53), which lists the `aerollm-api` package / `aerollm_api` module as frozen.

| Option | What changes | Trade-off |
|---|---|---|
| **a. Lift for module + distribution only (recommended)** | `queuellm_api` is the preferred import and `queuellm-api` the pin. `aerollm_api` stays a supported fallback. Every other frozen id (§4.6) is unchanged | Matches upstream: the old name gets no releases, so keeping it primary would pin ARAIL to 1.0.0 forever. Small blast radius |
| b. Lift broadly (full `aerollm` sweep) | Also backend id, registry id, `AeroLLMBackend`, env vars, scripts, dirs | About 3,000 references outside `sprints/`/`docs/`; breaks users' `.env` files and archived-run comparisons. Against CLAUDE.md's "not a sweep" |
| c. Keep the freeze; add `queuellm_api` only as a fallback | `aerollm_api` stays primary | A lab with both installed keeps running 1.0.0, which lacks 1.2.0's pyo3/rusqlite/tokio security fixes |

### R2 — Cut a new Release bundle from QueueLLM 1.2.0? *(gated on S1)*

**Ruling (2026-12-20): a.** Cut a new bundle under the proposed ARAIL tag
`v1.2.0`. The asset name stays `aerollm-api-<tag>-macos-arm64.tar.gz` (R4-a).

| Option | What changes | Trade-off |
|---|---|---|
| **a. Yes (recommended)** | Next ARAIL release tag (proposed `v1.2.0`; the tag is ARAIL's, not QueueLLM's, so it is the maintainer's to name), built from the qukaizen-queuellm commit the 1.2.0 wheel was built from. New tarball sha256 pin; BUNDLE.json and root NOTICE refreshed (the deferred "A4") | `deep install` is the outside-user default (`setup.sh:665`). Without a new bundle, outside users stay on 1.0.0 indefinitely. Costs a maintainer build + upload + post-publish E2E |
| b. Not this sprint | Bundle stays `v1.1.0` (1.0.0). Only the index and source channels reach 1.2.0 | Smaller sprint. Outside users keep a pre-security-fix binary; file a backlog entry |

If yes: does the tarball asset keep the name `aerollm-api-<tag>-macos-arm64.tar.gz`
(frozen, per R4-a) or become `queuellm-api-<tag>-…`? Renaming is safe, because
each ARAIL checkout builds the asset name from its own pinned tag, so old
checkouts still fetch `v1.1.0`'s old name. But it is churn. Recommend keeping
it (R4-a).

### R3 — Source channel (`./arailctl deep rebuild`)

**Ruling (2026-12-20): a.** Build `crates/queuellm-api`; refuse the pre-rename crate.

Today it builds only `crates/aerollm-api` and refuses `crates/queuellm-api`
(`build-aerollm.sh:55-56,155-163`). That refusal means QueueLLM `main` cannot
be built at all.

| Option | What changes | Trade-off |
|---|---|---|
| **a. Build the renamed crate; refuse the old one (recommended)** | `cargo build --release -p queuellm-api --features extension-module` → `queuellm_api.abi3.so`. The refusal flips to the pre-rename checkout | Keeps the maintainer dev loop, including the BACKLOG's `ARAIL_AEROLLM_FEATURES=unstable-api ./arailctl deep rebuild` step for Model Forge's logit path. Gated on S1 |
| b. Build either crate | Detect which crate is present and build it under its own module name | More branches to test, for checkouts nobody should still be using |
| c. Drop the source channel | `deep rebuild` removed or made an alias with a message | Breaks the Nucleus `unstable-api` workaround (BACKLOG, "Model Forge's logit path…") until QueueLLM stabilises logprobs |

`package-aerollm-bundle.sh` follows whatever R3 decides: it builds the same
crate with the same command.

### R4 — Which machine-data names stay frozen?

**Ruling (2026-12-20): a.** Keys, schema ids and file/dir/asset names stay
frozen. Values report what was actually loaded.

| Option | What changes | Trade-off |
|---|---|---|
| **a. Keys, schema ids and file/dir names frozen; values tell the truth (recommended)** | Table §4.6. A field whose value names *what was loaded* (`verdict.json` `module`, DNA-card provenance `module`, `deep status` text) reports `queuellm_api` when that is what loaded | Archived runs and old markers still parse. Readers see the real module |
| b. Also rename marker files and asset names, with dual-read | `queuellm_api.bundle.json` / `.build.json` written; readers accept both | Cleaner names, but two code paths for every marker read, and old-marker tests to keep |

## 4. Design *(per rulings R1–R4 = a)*

### 4.1 One loader, outside `arail.nucleus`

The brief suggests `runtime_names.py`. That module lives in `arail.nucleus`
(Model Forge), and the callers include `router/backends.py`, `portal/app.py`,
`registry/*` and `deep_verdict.py`. `deep_verdict.py` must stay stdlib-only at
module level because `build-aerollm.sh` runs `python -m arail.deep_verdict`
under whatever interpreter it is given. Making core modules import the Model
Forge package inverts the layering.

**Decision (approved 2026-12-20):** a new stdlib-only module,
`src/arail/deep_module.py`. It owns the names and the loader:

```python
MODULE_NAMES = ("queuellm_api", "aerollm_api")          # preference order
DIST_NAMES   = {"queuellm_api": "queuellm-api", "aerollm_api": "aerollm-api"}
OVERRIDE_ENV = "ARAIL_DEEP_MODULE"                       # optional: force one name (rollback / A-B)

def find() -> Optional[tuple[str, ModuleSpec]]   # imports nothing
def load() -> ModuleType                          # cached; the only import site
def loaded_name() -> Optional[str]                # which name this process loaded, or None
```

Rules:

1. **Preference.** `queuellm_api` first, `aerollm_api` second, unless
   `ARAIL_DEEP_MODULE` names one. An unknown value is an error, not a silent
   default.
2. **One runtime per process (F8).** If either name is already in
   `sys.modules`, `load()` returns that module and imports nothing else.
3. **No silent fallback on a broken install.** Fallback to `aerollm_api`
   happens only when `queuellm_api` is *absent* (`find_spec` is `None`). If
   `queuellm_api` is present but fails to import, that error is raised. The
   message also says that `aerollm_api` is installed and that
   `ARAIL_DEEP_MODULE=aerollm_api` selects it. This follows the deep-honest
   rule that a failure is shown, never masked.
4. **Absent.** The `ImportError` names both modules and the remedies in order:
   `deep install`, `deep update`, `deep rebuild`.
5. `find()` never imports. `registry`, `model_resolve` and the portal use it
   for "is it installed?" checks.

`runtime_names.PY_MODULE` and `deep_verdict.FROZEN_MODULE` become aliases
derived from the loader. They are kept so external readers and tests don't
break. `runtime_names` stays the only `arail.nucleus` file that spells either
name, so T-RT-2 holds unchanged.

### 4.2 Call-site migration

| Site | Today | After |
|---|---|---|
| `router/backends.py:1614-1615` (`AeroLLMBackend.__init__`) | `import aerollm_api`, `from aerollm_api import Runtime` | `mod = deep_module.load(); Runtime = mod.Runtime`. ImportError text rewritten (it still describes the pre-rename crate refusal) |
| `agents/deep_policy.py:72` | `import aerollm_api` | `deep_module.find()` (it only checks presence) |
| `model_resolve.py:289` | `find_spec("aerollm_api")` | `deep_module.find()` |
| `portal/app.py:9084, 9092` | `import aerollm_api` | `deep_module.find()` / `load()`, depending on whether the site needs the module |
| `portal/app.py:10497` | `find_spec("aerollm_api")` | `deep_module.find()` |
| `registry/health.py:123` | `find_spec("aerollm_api")` | `deep_module.find()` |
| `registry/store.py:168` | `find_spec("aerollm_api")` | `deep_module.find()` |
| `deep_verdict.py` (`FROZEN_MODULE` uses at 289, 303, 314-329, 379-385, 784, 1466-1483; help text 1538-1539) | Hard-coded frozen name | Loader name; `Binary.module` records the name actually loaded |
| `deep_verdict.py:1292, 1364` (`_pip_record`, `_owner_of`) | Search dist `aerollm-api` only | Search both `DIST_NAMES` values |
| `deep_probe.py:366, 827-832` | `importlib.import_module(dv.FROZEN_MODULE)` | `deep_module.load()` |
| `nucleus/providers/queuellm.py:65` | `import_module(runtime_names.PY_MODULE)` | Through `runtime_names`, which delegates to the loader |
| `nucleus/preflight.py:226-232` | `__import__(PY_MODULE)` | Same delegation; the requirement row reports the loaded name |
| `scripts/setup.sh:677` | `python3 -c "import aerollm_api"` | `python3 -m arail.deep_verdict …` presence check (the script already uses that entry point) |
| `scripts/deep_honest_win.py:917` | `find_spec("aerollm_api")` | `deep_module.find()` |
| `scripts/build-aerollm.sh` `import_ok`, `aerollm_version`, `check_import_target`, `verify_loaded`, `verify_or_die`, user-facing `import aerollm_api` text | Old name | Through `verdict_py` (already the script's Python seam). Messages say "the QueueLLM module" and name the module actually loaded |

The ~2,700 other `aerollm` references (backend id, env vars, test names,
`research/aerollm/`, `lab/worlds/` sealed files) are **not** touched (R1-a).

### 4.3 Install pin

```toml
[tool.arail.package-sources]
queuellm       = "queuellm-api>=1.2,<2.0"   # what `deep update` installs (new key)
aerollm        = "aerollm-api>=1.0,<2.0"    # legacy key: read only if `queuellm` is missing
aerollm_index  = "https://pypi.qukaizen.com/simple/"   # unchanged (same index)
aerollm_bundle_tag    = "<R2>"              # unchanged key names (R4-a)
aerollm_bundle_sha256 = "<R2>"
```

- `setup.sh load_pyproject_metadata` and `build-aerollm.sh _read_bundle_pin`
  read `queuellm` first, then `aerollm`. The shell variable keeps its frozen
  name `AEROLLM_PIP_SPEC`, so users' overrides still apply.
- `setup.sh:145` fallback → `queuellm-api>=1.2,<2.0` (F6).
- `build-aerollm.sh`'s own default `AEROLLM_PIP_SPEC:-aerollm-api` →
  `queuellm-api`.
- The long comment blocks in `pyproject.toml` (lines 78-105, 259-284) are
  rewritten to describe the new state.

**Fallback for existing installs** happens at import time (F9). `deep update`
installs `queuellm-api` next to any `aerollm-api` 1.0.0; pip removes neither.
The loader prefers the new one, and `deep status` lists both.

### 4.4 `build-aerollm.sh` *(R3)*

R3-a:

- `CRATE_DIR=$AEROLLM_REPO/crates/queuellm-api`. Artifact
  `target/release/libqueuellm_api.{dylib,so}` → `<site>/queuellm_api.abi3.so`.
- `repo_state`: `new` becomes buildable; `old` (only `crates/aerollm-api`) is
  refused with the mirror of today's message.
- Build marker: `write_build_marker` records `"crate": "crates/queuellm-api"`
  (a value, per R4-a). The file name stays `aerollm_api.build.json`.
- `check_import_target` / `verify_loaded` run against the module the loader
  will pick. They also refuse when an `aerollm_api` package or `PYTHONPATH`
  entry would shadow nothing but a `queuellm_api` package would win the
  import. Same rule as today: refuse before copying.
- `status` reports both modules, which one loads, and each one's channel.

Under R3-c, the `build` mode and `deep rebuild` become a message that points
to `deep install` / `deep update`.

### 4.5 Bundle *(R2-a; gated on S1)*

- `package-aerollm-bundle.sh` builds `crates/queuellm-api`, packages
  `queuellm_api.abi3.so` (plus `mlx.metallib` if S1 shows it is needed, which
  changes the in-tarball layout and `MANIFEST.json`), LICENSE, NOTICE.
- `bundle_install` installs `queuellm_api.abi3.so` and marker
  `aerollm_api.bundle.json` (name frozen; `module` field added to its value).
  It leaves an existing `aerollm_api.abi3.so` alone as the rollback path.
- `BUNDLE.json`: `aerollm_version: "1.2.0"`, `aerollm_commit`, `sha256`,
  `arail_release` refreshed. Key names and `schema: arail.aerollm-bundle/v1`
  stay. Root `NOTICE` refreshed (the deferred A4).
- `docs/releasing.md` steps updated; drift test unchanged in intent.
- Ship: the maintainer creates the release and uploads, then runs the
  post-publish real-download E2E exactly as in `2026-08-05-arail-bundled-aerollm`
  SPRINT.md "Post-publish verification".

### 4.6 Machine data that stays frozen *(R4-a)*

| Name | Kind | Why frozen |
|---|---|---|
| Backend id `"aerollm"`, registry id `tier1-aerollm`, `AeroLLMBackend` | ids | Persisted in registry/model_defaults, compared by tests and archived runs |
| `AEROLLM_*` / `AERO_*` env vars | env | Live in users' `.env` files (CLAUDE.md § Naming) |
| `aerollm_api.build.json`, `aerollm_api.bundle.json` | marker file names | Read by name by `deep_verdict` / `build-aerollm.sh`; existing installs have them |
| `arail.aerollm-bundle/v1`, `arail.aerollm-build/v1`, `arail.deep-verdict/v1` | schema ids | Schemas are unchanged, so the ids are too |
| JSON keys `aerollm_version`, `aerollm_commit`, `queuellm_commit`, `module`, `backend_id` … | keys | Archived runs and DNA cards are compared against them |
| `[tool.arail.package-sources]` keys `aerollm_index`, `aerollm_bundle_tag`, `aerollm_bundle_sha256` | config keys | Read by released scripts; new `queuellm` key is additive |
| `THIRD-PARTY-LICENSES/aerollm/`, `scripts/*-aerollm*.sh`, `research/aerollm/`, `aerollm` CLI alias | paths | CLAUDE.md § Naming |
| Release asset name `aerollm-api-<tag>-macos-arm64.tar.gz` | URL | Convention in `resolve_bundle_url` and `docs/releasing.md` |

Values that change because they *describe what loaded*: `Binary.module`,
`verdict.json` entries' `module`, `runtime_provenance()["module"]`, the
`deep status` / `deep probe` "import" line, and the preflight requirement row.

### 4.7 Docs and orientation

- `CLAUDE.md` § Naming (lines 43-53): the module/distribution move out of the
  frozen list; the loader is named as the one import site.
- `docs/cli.md` (`deep install|update|rebuild|status`), `docs/releasing.md`,
  setup/troubleshooting mentions, the `AeroLLMBackend` ImportError text.
- `CHANGELOG.md` entry, including an "upgrading an existing lab" note: after
  `deep update`/`deep install` to 1.2.0, `deep status` shows the new binary
  as "never tested", by design (the verdict is keyed by sha256), and
  `deep probe` is the next step.
- `sprints/BACKLOG.md`: new entries for anything deferred (§8).

## 5. Work packages and commit order

| WP | Content | Depends on |
|---|---|---|
| WP0 | Spike S1 on the maintainer Mac (§7). Result recorded in BUILD_LOG.md | G1 for the wheel half; none for the cargo half |
| WP1 | `deep_module.py` + T-LOAD tests | R1 |
| WP2 | Python call sites (§4.2 rows 1-13) + T-GREP | WP1 |
| WP3 | `deep_verdict` dist lookup + identity with a package layout + T-VERDICT | WP1 |
| WP4 | Pin (§4.3), setup.sh, build-aerollm.sh `update` + T-PIN, T-INSTALL-1 | WP1 |
| WP5 | build-aerollm.sh source channel + producer script (§4.4) | R3, S1 |
| WP6 | Bundle cut (§4.5): code + BUNDLE.json/NOTICE + docs. Assets uploaded by the maintainer | R2, S1, G1 |
| WP7 | Amend the frozen-surface tests (T-FROZEN); add the R4 freeze test | WP2-WP6 |
| WP8 | Docs, CLAUDE.md, CHANGELOG, BACKLOG | all |

The full-suite failing/erroring test ids must be identical to the base
(`02fc621`), the convention from `2026-10-07-queuellm-display-rename`.

## 6. Test plan

Linux-runnable unless marked **[Mac]**. Bundle happy paths are Mac-only
because `bundle_install` is platform-guarded (`build-aerollm.sh:373`).

**T-LOAD: the loader.** Fixtures are pure-Python stub packages named
`queuellm_api` / `aerollm_api` (each with `__version__` and a `Runtime`
class) on a tmp `sys.path`. Each case runs in a subprocess so `sys.modules`
starts clean.

| Id | Setup | Expect |
|---|---|---|
| T-LOAD-1 | only `queuellm_api` | `load()` returns it; `loaded_name() == "queuellm_api"` |
| T-LOAD-2 | only `aerollm_api` | Falls back; `loaded_name() == "aerollm_api"` |
| T-LOAD-3 | both | `queuellm_api` wins; `"aerollm_api" not in sys.modules` afterwards |
| T-LOAD-4 | neither | `ImportError` names both modules and the three remedies |
| T-LOAD-5 | `queuellm_api` raises on import, `aerollm_api` fine | The original error surfaces, mentions `ARAIL_DEEP_MODULE=aerollm_api`; no fallback |
| T-LOAD-6 | `aerollm_api` pre-imported, both installed | `load()` returns `aerollm_api`; `queuellm_api` never imported (F8) |
| T-LOAD-7 | `ARAIL_DEEP_MODULE=aerollm_api` with both; `=bogus` | Forces the named module; bogus value raises |
| T-LOAD-8 | both | `find()` leaves `sys.modules` unchanged |

**T-GREP: one import site.** Scan `src/`, `scripts/`, `arailctl` for
`import (aerollm|queuellm)_api`, `from (aerollm|queuellm)_api`,
`find_spec\(["'](aerollm|queuellm)_api`, `import_module\(["'](aerollm|queuellm)_api`,
and shell `-c "import (aerollm|queuellm)_api`. Allowlist: `deep_module.py`
only. The existing T-RT-2 nucleus grep stays green unchanged.

**T-PIN: the install pin.**
- `pyproject.toml` has `queuellm = "queuellm-api>=1.2,<2.0"`.
- `setup.sh load_pyproject_metadata` prefers `queuellm` over `aerollm`
  (two tmp pyprojects: both keys; legacy key only).
- `setup.sh:145` fallback no longer reads `aerollm-api>=0.1,<0.2`.

**T-INSTALL: the channels pick up 1.2.0.**
- **T-INSTALL-1 (`deep update`).** A local PEP 503 index in tmp (a directory
  served with `--index-url file://…`) holding stub wheels `queuellm-api 1.2.0`
  and `aerollm-api 1.0.0`. Run `build-aerollm.sh update` in a fresh tmp venv
  with `AEROLLM_INDEX_URL` pointing at it. A stub `pip` wrapper on PATH
  blocks the `--extra-index-url` public fallback so the test makes no network
  calls. Assert: pip resolved `queuellm-api==1.2.0`; the loader reports
  `queuellm_api 1.2.0`; `deep status` names the pip channel.
- **T-INSTALL-2 (upgrade over 1.0.0).** Same venv, pre-seeded with
  `aerollm-api 1.0.0`. After `update`, both dists are installed, the loader
  picks `queuellm_api`, and `deep_verdict` lists the new binary as untested
  and the old binary's verdict as unchanged.
- **T-INSTALL-3 (`deep install`, R2-a)** **[Mac for the happy path]**.
  Extend `tests/test_aerollm_bundle_install.py`'s tarball fixture to a
  `queuellm_api.abi3.so` bundle pinned to the new tag. Assert the installed
  file name, the marker (frozen name, new `module` value), that a pre-existing
  `aerollm_api.abi3.so` is untouched, and that the loader picks the new
  module. The Linux run keeps the existing platform-guard refusal test.
- **T-INSTALL-4 (`deep rebuild`, R3-a).** Fake sibling repo (the pattern at
  `test_aerollm_bundle_install.py:182`) with `crates/queuellm-api` → accepted.
  With `crates/aerollm-api` only → refused, with the message, and nothing
  installed. Cargo stubbed on PATH.

**T-VERDICT.** `identity()` on a `queuellm_api/` package layout: `resolves_to`
is `__init__.py` and `native_path` is the `.so`. `_pip_record` / `_owner_of`
find a `queuellm-api` dist. Verdicts for the old sha256 are preserved across
the switch.

**T-FROZEN.**
- Amend `tests/test_queuellm_rename_frozen_surface.py`. Add a base for this
  sprint, and an explicit, per-file allowlist of the `aerollm[_-]api` tokens
  this sprint removes (the migrated sites in §4.2). Move the pin assertions to
  the new values. Update the NOTICE/BUNDLE sha256 values if R2-a. The
  docstring records why.
- Add a test asserting every §4.6 name is still present where it is defined.

**T-ACC: acceptance on the maintainer Mac** (recorded in TEST_REPORT.md).
1. G1: `queuellm-api==1.2.0` downloads from the index.
2. Fresh clone + venv: `./arailctl deep update` → `deep status` shows
   `queuellm_api 1.2.0` via pip → `./arailctl deep probe` passes 5/5 → one
   deep chat answer through the portal → `arailctl nucleus` preflight row green.
3. Existing lab with `aerollm_api` 1.0.0 only, no action: deep still works
   (fallback).
4. Same lab after `deep update`: switches to 1.2.0;
   `ARAIL_DEEP_MODULE=aerollm_api` switches back (rollback rehearsal).
5. R2-a, after upload: the post-publish real-download E2E from the 2026-08-05
   sprint, against the new tag and pin.

## 7. Entry gates, spike, risks

- **G1:** 1.2.0 on the index (F3). Blocks T-ACC and WP6 only.
- **S1 (spike, first thing in build):** on the Mac, (a) `cargo build --release
  -p queuellm-api --features extension-module` from the 1.2.0 commit. Copy the
  dylib to `<site>/queuellm_api.abi3.so` and run `deep probe`: does it
  generate without a colocated `mlx.metallib`? (b) `pip install
  queuellm-api==1.2.0` and run `deep probe`. If (a) fails on metallib, the
  bundle and source channels must ship the package layout. That changes §4.4,
  §4.5 and `check_import_target`, and the plan returns to the maintainer
  before WP5/WP6.
- **Risk: API drift.** `AeroLLMBackend` uses `Runtime` and `__version__`.
  1.2.0 still exports `Runtime`, `generate`, `default_backend`, `__version__`
  (`lib.rs:1432-1436`) and its CHANGELOG says "no breaking changes to the
  stable tier". The constructor kwargs ARAIL passes are rechecked against
  1.2.0's `#[pyo3(signature…)]` in WP2.
- **Risk: gpt-oss output changes.** 1.2.0 includes #364/#367, which change
  gpt-oss replies. Any ARAIL test or golden that pins gpt-oss text via the
  real runtime will move. None is known; the T-ACC run checks for it.
- **Risk: upstream env-var deprecation.** QueueLLM 1.2.0 still reads `AERO_*`
  during its deprecation window. ARAIL sets no `AERO_*` runtime knobs today
  (only a comment at `portal/app.py:10230`), so there is no exposure now.
  Noted for the env-var sprint.

## 8. Out of scope (BACKLOG candidates)

- Renaming any §4.6 name (backend id, env vars, scripts, dirs, markers).
- Shipping an `unstable-api` "forge" bundle (existing BACKLOG entry).
- Removing the `aerollm_api` fallback. Proposed trigger: one ARAIL release
  after the 1.2.0 bundle ships, as a separate sprint with its own deprecation
  notice.
- CUDA/Linux wheels (none published upstream).

## 9. Rollback

- Per lab, no code change: `ARAIL_DEEP_MODULE=aerollm_api` (with
  `aerollm-api` 1.0.0 still installed, which neither `deep update` nor
  `deep install` removes).
- Per release: revert the PR. The pin and the bundle tag return to `v1.1.0`,
  whose assets are untouched by R2-a (a new tag, not `--clobber`).

## 10. Addendum (2026-12-21): S1 answered by reading the source; ruling R5 needed

The Mac is unreachable from the cloud session, so S1's question was
answered from the code and from the shipped artifact instead. The answer
is the plan's "fails on metallib" branch. As §7 says for that branch, the
WP5/WP6 design comes back to the maintainer before it is built.

### 10.1 Evidence

1. **The shipped v1.1.0 bundle has no metallib.** The asset
   `aerollm-api-v1.1.0-macos-arm64.tar.gz` was downloaded through the
   GitHub REST API; its sha256 `57f30364…` matches the pyproject pin. It
   contains `aerollm_api.abi3.so` (22 MB, Mach-O arm64), `MANIFEST.json`,
   `LICENSE` and `NOTICE`, and no `mlx.metallib`.
2. **The binary was built with `pmetal-mlx-sys`, which patches where MLX
   looks for its kernels.** `strings` on that `.so` shows
   `PMETAL_METALLIB_PATH`, `/.cache/pmetal/lib/mlx.metallib`,
   `Failed to load the default metallib`, and a compile-time absolute path
   inside a temporary build folder on the maintainer's Mac
   (`/private/tmp/claude-501/…/pmetal-mlx-sys-…/mlx.metallib`).
3. **The same crate family is used by 1.2.0.** `pmetal-mlx-sys` 0.2.4
   (crates.io, sha256 `8ed70541…`, matching QueueLLM's `Cargo.lock`)
   patches MLX v0.30.6's `load_default_library`
   (`patches/metallib-search-path.patch`). It tries, in order:
   1. `$PMETAL_METALLIB_PATH`
   2. **`$HOME/.cache/pmetal/lib/mlx.metallib`**
   3. `mlx.metallib` colocated with the binary
   4. `Resources/mlx.metallib`
   5. a SwiftPM bundle
   6. `Resources/default`
   7. the compile-time build path
4. **`build.rs` fills that cache on whatever machine builds it.** It copies
   the freshly built `mlx.metallib` to `$HOME/.cache/pmetal/lib/`, and
   replaces the copy whenever a newer build comes along (lines 212–250).
5. **QueueLLM's own wheel ships the colocated layout.**
   `scripts/build-wheel.sh` builds with plain cargo, not maturin, copies
   `target/release/build/pmetal-mlx-sys-*/out/build/lib/mlx.metallib`, and
   packages `queuellm_api/{__init__.py, queuellm_api.abi3.so, mlx.metallib}`.
   Its comment: "a wheel without it is broken at runtime".

### 10.2 What follows

- **Outside users of today's bundle.** On a Mac that has never built
  pmetal, step 2 finds no cache and step 3 finds nothing next to the
  binary. So the v1.1.0 bundle that `./arailctl deep install` gives
  outside users very likely fails at the first GPU kernel with "Failed to
  load the default metallib". Its 2026-08-05 post-publish check ran on the
  maintainer's Mac, where the cache exists, so it could not have shown
  this. This is pre-existing and not caused by this sprint (BACKLOG
  QAR-6).
- **S1 as first written would pass on the maintainer's Mac whatever the
  layout**, because the cache answers first. Run-sheet step 1 now runs
  each probe with an empty `HOME` to reproduce an outside user.
- **On the maintainer's Mac, the cache shadows every build, wheels
  included.** Whatever pmetal build ran last supplies the kernels, even
  for a wheel that carries its own `mlx.metallib`. Mismatched kernels are
  a plausible, **unproven** contributor to the "answers call 1, fails
  call 2" fault recorded in `sprints/2026-10-29-arail-deep-honest`. It is
  worth one probe with `PMETAL_METALLIB_PATH` pointing at the binary's
  own metallib (run sheet, optional step 1e).
- **A single bare `.so` is not enough** for WP5 (source build) or WP6
  (bundle). Each must install the metallib next to the binary.

### 10.3 Ruling R5: how WP5/WP6 install the package layout

**Ruling (2026-12-22): a, plus R5-k.** The maintainer answered "ok, keep going" to "install QueueLLM's own wheel, with the R5-k kernel pin?". The design is in §10.4.

| Option | WP6 `deep install` | WP5 `deep rebuild` | Trade-off |
|---|---|---|---|
| **a. Install QueueLLM's own wheel (recommended)** | The ARAIL release `v1.2.0` carries QueueLLM's 1.2.0 wheel file (byte-identical to the private index's) plus its sha256. `deep install` downloads it, verifies the pin, then runs `pip install --no-index --no-deps <wheel>` | Run the sibling checkout's `scripts/build-wheel.sh`, then `pip install --force-reinstall --no-deps dist/<wheel>` | One layout on every channel, the one QueueLLM already tests. pip's RECORD gives provenance for free (`deep_verdict`'s pip channel). `package-aerollm-bundle.sh` shrinks to "attach the wheel plus LICENSE/NOTICE/BUNDLE.json". `deep status` would say "pip" for a bundle install unless the bundle marker is kept as well (keep it: R4-a) |
| b. Hand-install the layout | The bundle tarball gains `__init__.py` and `mlx.metallib`; `bundle_install` writes `<site>/queuellm_api/{__init__.py, queuellm_api.abi3.so, mlx.metallib}`; MANIFEST records three sha256s | Copy the same three files from the cargo build | Keeps today's marker and channel machinery, but re-implements QueueLLM's packaging inside ARAIL, so there are two things to keep in step |

**Recommended add-on for either option, R5-k ("pin the kernels"):** before
importing `queuellm_api`, `arail.deep_module` sets `PMETAL_METALLIB_PATH`
to the `mlx.metallib` beside the module, when the variable is unset and
that file exists. A stale `~/.cache/pmetal` from another build can then
never supply the kernels. This is a few lines and can be unit-tested
(`find()` gives the package directory without importing). It must happen
before the first import, because MLX reads the variable when it first
loads its library.

Nothing in §4.4/§4.5 is built until R5 is decided. Step 1 of the run sheet
confirms §10.2 on real hardware, but R5 does not have to wait for it.

### 10.4 Design under R5-a + R5-k (built in loop 4)

- **R5-k, in `arail.deep_module`.** Before `load()` imports a module, if
  `PMETAL_METALLIB_PATH` is unset and an `mlx.metallib` sits next to that
  module, the variable is set to that file's path. The module's directory
  is found with `find_spec`, without importing. A value that is already
  set is left alone: the user's choice wins. `kernel_pin()` reports what
  happened, and `deep status` prints it on a `kernels:` line.
- **WP5: `deep rebuild` (and `auto` with a checkout).**
  - It now builds a checkout that has `crates/queuellm-api`, and refuses
    the pre-rename crate (R3-a).
  - It runs the checkout's own `scripts/build-wheel.sh` (cargo plus
    `mlx.metallib`, the same wheel the index carries), checks the dylib for
    the Metal-toolchain poison marker as before, then
    `pip install --no-index --no-deps --force-reinstall <wheel>`.
  - It checks that the file that loads is the wheel's `.so`, then writes
    the build marker under its frozen name, `aerollm_api.build.json`, with
    `crate: crates/queuellm-api` and the wheel's name.
- **WP6: the bundle carries the wheel.**
  - The tarball keeps its frozen name, `aerollm-api-<tag>-macos-arm64.tar.gz`
    (R4-a). It holds `MANIFEST.json`, `LICENSE`, `NOTICE` and one
    `queuellm_api-*.whl`.
  - `MANIFEST.json` keeps `schema: arail.aerollm-bundle/v1` and its
    existing keys. `sha256` is still the native `.so` digest, so
    `runtime_provenance` and `deep_verdict` compare like with like. It adds
    `format: "wheel"`, `wheel` and `wheel_sha256`.
  - The producer (`package-aerollm-bundle.sh`) either runs the sibling's
    `build-wheel.sh` or takes `QUEUELLM_WHEEL=<path>` (for example the
    exact file from the private index, which keeps it byte-identical).
  - The installer checks the tarball pin, then the wheel's digest against
    MANIFEST, then the `.so` member inside the wheel against MANIFEST
    `sha256`, then that the wheel contains `mlx.metallib`, `__init__.py`
    and a Mach-O `.so`. Only then does it pip-install the wheel and write
    the bundle marker.
  - An older tarball without `format` (the v1.1.0 bare `.so`) still
    installs the old way. The pin moves to `v1.2.0` only after the
    maintainer uploads the asset, so `main` keeps working in between.

### 10.5 S1 on the Mac (2026-12-23): the kernels finding holds; Rust's strip blocked the build

These were run on the maintainer's M5 Max (macOS 27.2.1, Xcode 27.3) from this
cloud session, through Remote Control. The full log is in BUILD_LOG loop 5.

- **The design holds.** A QueueLLM 1.2.0 build in the wheel layout passed
  `deep probe` **5/5 with an empty `HOME`**, so `~/.cache/pmetal` could not
  help: `mlx.metallib` beside the binary is enough. That run included
  call 2, where every known broken build has failed.
- **A blocker outside ARAIL.** On that toolchain, QueueLLM's own
  `build-wheel.sh` produced a `.so` that dyld refuses: `mis-aligned LINKEDIT
  string pool`.
  - Cause: Rust's release default, `strip = "debuginfo"`. rustc's
    post-link `strip -S` drops the 4-byte pad the linker puts before the
    LINKEDIT string pool. A build whose indirect symbol table has an odd
    number of entries (1.2.0: 943) then has a misaligned pool. A build with
    an even count loads either way; the September binary has 930.
  - Fix: `strip = "none"` for `queuellm-api` only. The wheel tag stays
    `macosx_11_0`. This is cdarnell/qukaizen-queuellm#401, and it also
    blocks the 1.2.0 upload to the private index.
  - The first version of #401 linked with chained fixups. That passed
    here only because it happened to give an even count (940). The PR's
    own `install-smoke` CI job then failed with an odd count, which is how
    the real cause was found (BUILD_LOG loop 5, step 6).
  - With the fix, `build-wheel.sh` passes its smoke test, and the wheel
    pip-installs and imports in a fresh venv.
  - Generation on the final wheel: `deep probe` **5/5** with
    `gpt-oss-20b` and an empty `HOME`, on 2026-12-24. The 30B lab model
    needs 18 GiB free and the Mac had 17.5, so it ran on the same code
    with the chained-fixups link in step 4 instead.
- **Consequence for WP5/WP6.** No ARAIL code change. `deep rebuild` and the
  bundle producer both run QueueLLM's `build-wheel.sh`, so they need a
  QueueLLM checkout that includes #401. The `v1.2.0` bundle must be built
  from such a commit.
