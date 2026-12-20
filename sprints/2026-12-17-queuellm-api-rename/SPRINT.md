# Sprint: queuellm-api-rename

**ID:** 2026-12-17-queuellm-api-rename
**Started:** 2026-12-17
**Product:** arail
**Branch:** qukaizen/upbeat-clarke-k1z975 (cut from origin/main 02fc621)
**Status:** PLAN APPROVED 2026-12-20 (rulings R1–R4 taken as recommended). Build not started; it opens with spike S1, and the index-dependent work waits on gate G1.

## Task

Move ARAIL's deep-mode integration from QueueLLM's pre-rename Python
distribution (`aerollm-api` / `import aerollm_api`, frozen at 1.0.0) to the
renamed one (`queuellm-api` / `import queuellm_api`, 1.2.0 onwards), without
breaking labs that still have only `aerollm_api` installed.

Upstream record: qukaizen-queuellm `CHANGELOG.md` `[1.2.0]`, PR
cdarnell/qukaizen-queuellm#368 (2026-12-12 decisions):

- From 1.2.0 the wheel is published to `https://pypi.qukaizen.com/simple/`
  only as `queuellm-api` (module `queuellm_api`). It is a new project on the
  index, not a new version of `aerollm-api`.
- `aerollm-api` 1.0.0 stays on the index and gets no new releases.
- 1.1.0 was never uploaded and will not be backfilled.
- The maintainer chose to publish 1.2.0 first and move ARAIL later, as its own
  sprint. This is that sprint. ARAIL `CLAUDE.md` § Naming already says the
  integration-surface rename is "a coordinated release with deprecation
  aliases … its own sprint, not a sweep".

**Ship = PR opened, not merged.** If R2 = cut a bundle, the GitHub Release
upload is a maintainer step, as in `2026-08-05-arail-bundled-aerollm`.

## Entry gates (before build starts)

| Gate | How it is checked | State on 2026-12-17 |
|---|---|---|
| G1. `queuellm-api` 1.2.0 resolves from the private index | `pip download --no-deps --index-url https://pypi.qukaizen.com/simple/ "queuellm-api==1.2.0"` on the maintainer Mac | **Not verified.** qukaizen-queuellm `main` (60760ae) has no upload record in `SECURITY.md`, and its CHANGELOG `[1.2.0]` still reads "Not uploaded yet". This session cannot reach the index. |
| G2. Maintainer rulings R1–R4 recorded below | Decisions log | **Met 2026-12-20** |
| G3. Plan approved | Decisions log | **Met 2026-12-20** |

G1 blocks only the index-channel acceptance run (T-ACC-1) and the bundle cut.
The loader, call-site migration and Linux test suite do not need it.

## Maintainer rulings (recorded 2026-12-20)

Full options and trade-offs: `ARCHITECTURE.md` §3. The maintainer accepted
all four recommendations.

| # | Question | Ruling |
|---|---|---|
| R1 | Lift the "never rename" freeze? | **a.** Lifted for the **module and distribution name only**; every other frozen id stays frozen |
| R2 | Cut a new Release bundle from QueueLLM 1.2.0? | **a. Yes**, as a new ARAIL release tag (proposed `v1.2.0`) with a new sha256 pin; `v1.1.0` untouched. Gated on S1 and G1 |
| R3 | Source channel (`deep rebuild`)? | **a. Build the renamed crate** `crates/queuellm-api`; refuse the pre-rename crate. Gated on S1 |
| R4 | Which machine-data names stay frozen? | **a.** Keys, schema ids and file/dir/asset names stay frozen; values report what was actually loaded |

## Phases

| Phase | Subagent | Artifact | Status | Started | Finished | Verdict |
|---|---|---|---|---|---|---|
| think | visionary | VISION.md | skipped | — | — | — |
| plan | architect (design) | ARCHITECTURE.md | done | 2026-12-17 | 2026-12-20 | approved by maintainer; R1–R4 = a |
| build | builder | BUILD_LOG.md | not started | — | — | — |
| review | architect (review) | REVIEW.md | not started | — | — | — |
| test | qa | TEST_REPORT.md | not started | — | — | — |
| ship | — | PR (+ Release assets if R2 = yes) | not started | — | — | — |

## Skipped phases

| Phase | Reason |
|---|---|
| think | The win condition is fixed by the maintainer's 2026-12-12 decision: ARAIL installs and imports `queuellm-api` 1.2.0, and labs with only `aerollm_api` keep working. |

## Decisions log

| Date | Decision | Rationale |
|---|---|---|
| 2026-12-12 | (upstream) 1.2.0 ships only as `queuellm-api`; `aerollm-api` frozen at 1.0.0; 1.1.0 not backfilled | qukaizen-queuellm CHANGELOG `[1.2.0]`, #368 |
| 2026-12-12 | (upstream) Publish 1.2.0 first, move ARAIL in its own sprint | Same record |
| 2026-12-17 | Plan drafted; recommends a stdlib-only loader module outside `arail.nucleus` rather than inside `runtime_names.py` | Core modules (router, portal, registry, `deep_verdict`) should not import the Model Forge package; `runtime_names` re-exports from the loader, so the T-RT-2 grep invariant is unchanged. See ARCHITECTURE.md §4.1. |
| 2026-12-20 | Maintainer accepted R1–R4 as recommended (all option **a**) and approved the plan | Recorded in this table and in ARCHITECTURE.md §3. With the recommendations, the maintainer also accepted the loader at `src/arail/deep_module.py`, the `ARAIL_DEEP_MODULE` override, and the proposed bundle tag `v1.2.0` |
| 2026-12-20 | Build starts with spike S1 on the maintainer Mac; WP5/WP6 wait for its result, and T-ACC/WP6 wait for G1 | ARCHITECTURE.md §5, §7. If S1 shows a bare cargo-built `.so` needs a colocated `mlx.metallib`, the plan returns to the maintainer before WP5/WP6 |
