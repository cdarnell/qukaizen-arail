# Sprint backlog — named revisits

Items filed here are deliberate deferrals from a completed sprint: known,
scoped, not forgotten. Each entry names the sprint that found the gap and
the tech-debt tradeoff that justified deferring it. Pull from this list
when scoping the next sprint in the relevant area — don't let it become a
second, competing TODO list.

---

## Unify blueprint instances with runtime instances (+ decide `ARAIL_HOME`)

**Filed by:** `sprints/2026-07-28-concurrent-worlds/` (WP8), per
ARCHITECTURE.md §12 "Tech debt assessment — Added #1".

**The gap.** This sprint introduced `lab/instances/` as the real,
gitignored runtime home for concurrently-running World instances
(registry, per-instance data/pkb/env-pack — see
`docs/concurrent-worlds.md`). The repo also already has a repo-root
`instances/` directory that `./arailctl blueprint create` scaffolds
(`instances/<name>/{.env,lab.conf,log/,blueprint.toml}`) — config-only,
never itself instantiated into a running process, and nothing under
`src/arail/` reads it. Two directories both named "instances", meaning
different things, is a real future-confusion cost — flagged explicitly
in `docs/concurrent-worlds.md`'s naming note so it isn't silently
stumbled into.

**Why it wasn't done now.** VISION.md scoped this sprint against
unifying with `blueprint create`'s namespace or the
`docs/REPOSITORY_LAYOUT.md:34-78` `ARAIL_HOME` proposal explicitly — both
are separate, load-bearing design questions (does a "blueprint instance"
become a runtime instance? does `ARAIL_HOME` replace `REPO_ROOT`-relative
`lab/` entirely, and if so what happens to every existing path resolver
in `config.py`/`reset.sh`/`scripts/lib/instances.sh`?) that deserve their
own VISION pass, not a rider on this one.

**What a future sprint needs to decide:**
1. Does `blueprint create` start producing REAL runtime instances (i.e.
   converge on `lab/instances/`), or stay a pure scaffolding/config tool
   with a renamed directory to stop the collision?
2. Does `ARAIL_HOME` (an env var naming where "the lab" lives,
   independent of the checkout) get adopted, and if so, does
   `lab/instances/<slug>/` move under it too, or stay checkout-relative
   the way this sprint left it?
3. Whatever is decided, `scripts/lib/instances.sh`'s `inst_root_dir()` is
   the single choke point that would need to change — by design, nothing
   else re-derives that path.

**Mitigation until this is scheduled:** the naming distinction is
documented in `docs/concurrent-worlds.md`'s "Naming note" section and in
`scripts/blueprint.sh`'s own header comment.

---

## `./arailctl reset` should be instance-aware

**Filed by:** `sprints/2026-07-28-concurrent-worlds/REVIEW.md` finding
M6 (architect-review pass).

**The gap.** `reset pkb`, `reset data`, `reset env`, and `reset full` all
operate on the ROOT lab's `config.py`-resolved paths (`lab/pkb/`,
`lab/data/`, `.env`/`lab.conf`). `lab/instances/<slug>/{pkb,data}/` —
which holds a World instance's own knowledge base, chat memory, LanceDB
index, and `secrets.env` — is untouched by every one of them. CLAUDE.md
states the privacy contract flatly ("wipe the PKB = wipe memory");
that contract is not yet true for a World instance. Minimum mitigation
shipped this sprint: documented loudly in `docs/concurrent-worlds.md`
and `CHANGELOG.md`, with a manual `rm -rf lab/instances/<slug>` workaround
named. No code change to `reset.sh`'s destructive paths — REVIEW.md M6
ruled that in scope for documentation only, not a redesign, this pass.

**What a future sprint needs to decide:**
1. Does `reset pkb`/`reset data`/`reset env` grow a `--world <slug>` flag
   that targets one instance's tree instead of (or in addition to) the
   root lab's?
2. Should `reset full`/`reset pkb` at minimum REFUSE and list the
   untouched instance roots when any exist, rather than silently
   completing as if the whole lab were wiped?
3. Whatever is decided must not let a reset command delete instance data
   for a WORLD THAT IS CURRENTLY RUNNING out from under a live process —
   the same "verify before touching" discipline `stop_instance()` already
   applies to killing PIDs should extend to any future data-deleting path.

**Mitigation until this is scheduled:** documented in
`docs/concurrent-worlds.md`'s "`./arailctl reset` does NOT touch instance
data — yet" section, with the manual two-command workaround.

---

## Canonicalize the mount record's `bundle_dir` on adopted Worlds

**Filed by:** `sprints/2026-07-28-worlds-select-removal/REVIEW.md` ASK-1.

**The gap.** `mount()` records the SOURCE path a World was mounted/imported
from (`world_mount.py`), then `_adopt_into_catalog()` copies it into
`WORLDS_DIR/<slug>`. For an externally-imported World those are two
different strings for the same World, so the `in_place_switch_removed`
guard's `cur.bundle_dir != str(bundle_dir)` comparison alone would wrongly
refuse that World re-binding to itself via its catalog slug. This sprint
shipped the narrow fix: the guard also allows when `cur.world ==
target_slug`. That is correct but is a second, string-slug-based notion of
"same World" living alongside the path-based one — a future path/slug
divergence (two dirs sharing a slug, ASK-1's own F7 fixture pattern) could
reintroduce an asymmetry.

**The real fix (not done this sprint):** have `mount()` write the ADOPTED
catalog dir into the mount record when `_adopt_into_catalog()` succeeds, so
one World has exactly one canonical `bundle_dir` regardless of which door
(select/import/import-zip) it arrived through. Touches mount-record
semantics — deserves its own sprint, not a rider fix.

---

## Extract `_refuse_in_place_switch()` — third guard-body copy

**Filed by:** `sprints/2026-07-28-worlds-select-removal/REVIEW.md` INFO.

**The gap.** The `in_place_switch_removed` refusal body is now duplicated
three times (`api_worlds_select`, `api_worlds_import`,
`api_worlds_import_zip`) — ARCHITECTURE.md accepted two copies and named
three as the threshold for extracting a shared helper
(`_refuse_in_place_switch(cur, target_slug) -> Optional[JSONResponse]`).
Not done this pass to keep the review-fix commits minimal and reviewable;
worth doing the next time any of these three endpoints is touched.

---

## De-duplicate `showLaunchCommand()` (welcome.html / worlds.js)

**Filed by:** `sprints/2026-07-28-worlds-select-removal/BUILD_LOG.md` /
`REVIEW.md` INFO.

**The gap.** `welcome.html` and `src/arail/portal/static/js/worlds.js` each
carry their own copy of `showLaunchCommand(slug)` (copy the `./arailctl
start --world <slug>` command to the clipboard + alert). The two templates
don't currently share a JS module, so extracting a common helper means
introducing that sharing mechanism first — out of scope for a UI-removal
sprint. Worth doing if a third copy appears (`nav.js`'s `reveal()` posture
is close but not identical).

---

## `status.sh`'s deliberate `set -e` omission

**Filed by:** `sprints/2026-07-29-elite-cli/REVIEW.md` m4 / §8 unanticipated
debt #2 / re-review §R6.1 item 1 (required action #9).

**The gap.** `scripts/status.sh` runs under `set -uo pipefail` — no `-e` —
unlike every other `scripts/*.sh` in this repo, which all run under
`set -euo pipefail`. This is deliberate: the probe helpers this file calls
(`scripts/lib/services.sh`'s `svc_listening`/`svc_http_status`/etc., and
this file's own instance-record readers) use a nonzero return as DATA
("down"/"unreadable"/"unknown" are legitimate outcomes on the way to
building the status document), not a failure that should abort the
collector. Running the whole file under `-e` would turn every one of those
expected-degraded states into an immediate, undiagnosed exit — the same
class of bug F20 already names for `while read` loops. Documented as a
20-line LANDMINE note in the file header (`status.sh:12`) during the
review-fix pass, but the file's error-handling posture itself was not
changed.

**Why it wasn't done now.** The narrower alternative — scope `set +e`/
`set -e` tightly around just the probe-calling block, rather than omitting
`-e` for the whole 782-line file — was considered during the review-fix
pass and rejected as out of scope: no numbered test currently pins where
that boundary should sit, and retrofitting it means auditing every one of
this file's ~15 probe call sites for what CURRENTLY relies on `-e` being
off globally (a materially larger, riskier change than a documentation
fix).

**What a future sprint needs to decide:**
1. Is the `set +e`/`set -e` scoped-block form worth building, or does the
   file-level `set -uo pipefail` posture stay permanent (matching the
   comment's own "next maintainer" framing)?
2. If scoped, what is the exact boundary — one block per probe, or one
   block wrapping the whole collector phase?
3. A numbered test (`status --json` under a probe helper forced to return
   an unexpected nonzero) should pin whichever boundary is chosen, so this
   doesn't regress silently a second time.

**Mitigation until this is scheduled:** the landmine comment at
`status.sh:12` explains the omission and the road not taken, so the next
maintainer does not have to rediscover the reasoning from scratch.

---

## `install`'s preflight silently mutates the registry

**Filed by:** `sprints/2026-07-29-elite-cli/REVIEW.md` §8 unanticipated debt
#4 / re-review §R6.1 item 2 (required action #9).

**The gap.** `install.sh`'s live-lab preflight (F21/F22) shells out to
`scripts/status.sh --json=full --no-probe` to check whether anything is
running before allowing a mutating phase (`--rebuild-venv`, `deps`). As a
side effect of that read, `status.sh`'s collector calls
`inst_list_slugs`/`inst_prune_all`, which deletes any registry record whose
liveness predicate fails — so a preflight an operator would reasonably
expect to be read-only actually mutates `lab/instances/registry.d/` on
every `install` invocation.

**Why it wasn't done now.** The mutation is correct-ish on its own terms
(`inst_prune`'s documented contract is "remove a record iff it is
provably stale" — never live data, never a data directory, ARCHITECTURE.md
§2.5) and reusing WP5's status collector rather than growing a fourth
liveness check was itself an explicit architecture instruction
(§17: "use WP5's status collector for the liveness preflight — do NOT
grow a new liveness check"). Making the preflight genuinely read-only would
mean either a `status.sh --no-prune` flag (a new flag on a protected file,
with its own test surface) or duplicating the liveness read without the
prune — both larger than a review-fix-pass rider.

**What a future sprint needs to decide:**
1. Is a silent prune during an unrelated verb's preflight actually
   surprising enough to fix, or is "stale records get cleaned up
   opportunistically" an acceptable, even desirable, side effect worth
   documenting explicitly instead (in `docs/cli.md`'s `install` section)?
2. If it should be read-only, does `status.sh` gain a `--no-prune` flag
   that `install`'s preflight passes, or does `install.sh` grow its own
   narrower liveness check (re-opening the "one liveness check" mandate
   this sprint's architecture explicitly closed)?

**Mitigation until this is scheduled:** the mutation is confined to
pruning genuinely-dead records (never live data), and is the same prune
`status`'s own bare invocation already performs on every call — `install`
does not introduce a NEW kind of mutation, just an additional trigger for
an existing, narrowly-scoped one.

---

## `services.sh`/`setup.sh`: hard dependency or a real degrade

**Filed by:** `sprints/2026-07-29-elite-cli/REVIEW.md` n6 / re-review §R6.1
item 3 (required action #9, accepted "on condition it is filed").

**The gap.** `scripts/start.sh`'s root path calls
`inst_load_port_helpers` (which extracts `_port_in_use` from
`scripts/setup.sh` via `awk`) under `set -e` with no guard — if
`scripts/setup.sh` is absent (a copied-out fixture, or a corrupted
checkout), the root path aborts with no message rather than degrading.
Separately, `scripts/lib/services.sh`'s `[[ -f ]]`-guarded `source` (used
by `start.sh`, `status.sh`, and `arailctl`) does NOT crash when
`services.sh` is missing (F4 holds — confirmed by this sprint's own driver
extension, `tests/shell_source_safety_driver.sh` cases #7/#8), but the
degrade it produces is not USEFUL: every root start still fails, just with
a worse message ("✗ Portal did not come up" instead of a named "readiness
probes unavailable" warning).

**Why it wasn't done now.** This is a genuine hard-dependency-vs-honest-
degrade DESIGN decision — not a fix-if-trivial line change. Two real
options exist (make the dependency hard and say so plainly in an error
message, or make the degrade real by having the root path continue with
readiness detection disabled and a loud warning), and picking between them
changes user-facing failure behavior for a case (a `setup.sh`/`services.sh`
missing from an otherwise-checked-out repo) that has no existing numbered
test either way.

**What a future sprint needs to decide:**
1. Is `scripts/setup.sh` / `scripts/lib/services.sh` presence a hard
   precondition for `start`/`status` to run at all (in which case both
   should fail loudly and immediately, naming the missing file), or should
   the root path degrade to "readiness detection unavailable" and continue?
2. Whichever is chosen needs a numbered test (a fresh-checkout-with-a-file-
   deleted scenario) so the choice is pinned, not just documented in
   prose.

**Mitigation until this is scheduled:** none beyond the current (silent
but non-corrupting) failure modes — a missing `setup.sh`/`services.sh` is
an unusual-enough checkout state that it has not been reported in
practice.

---

## `install --json`'s early-exit paths emit no JSON

**Filed by:** `sprints/2026-07-29-elite-cli/REVIEW.md` n4 / re-review §R6.1
item 4 (required action #9).

**The gap.** `status --json` follows F18's doctrine: the document is
ALWAYS emitted, even on a collector failure (an unreadable
`registry.d`, a corrupt record) — errors land in `warnings[]` /
`verdict.code`, never as a bare non-JSON error line. `install --json` does
not follow the same doctrine: its three early exits (unprovisioned lab,
lab live without `--allow-running`, a bad flag) print a plain human error
line to stderr and exit, with no JSON on stdout at all. A caller piping
`install --json | jq` through one of those three paths gets a `jq` parse
error instead of a machine-readable verdict.

**Why it wasn't done now.** This is a documented scope trim, not an
oversight: §5.1 names `arail.install/v1`'s schema (`{"schema", "check",
"verdict": {"code", "state"}}`) but no numbered test (T24-T28, F5-F7,
F21/F22, F28, F32) requires early-exit JSON, and `install`'s own stderr
narration already carries the same information for an operator running
`--json` interactively (§14.1: "no human decoration on stdout" moves it to
stderr, it doesn't delete it). Adding early-exit JSON emission is a small
but real behavior change across three distinct refusal paths, each needing
its own test.

**What a future sprint needs to decide:**
1. Should all three early exits gain a minimal `arail.install/v1` JSON
   emission (`verdict.code` + a `reason` field), matching `status --json`'s
   F18 doctrine?
2. If so, does the schema need a version bump, or is a new optional
   `reason` field additive enough to stay `v1`?

**Mitigation until this is scheduled:** the three early-exit paths are
narrow and well-named on stderr; a caller that checks the exit code before
parsing stdout (the documented, correct usage) is unaffected.

---

## `ARAIL_TIER0_BOOT_WARM`'s export blast radius

**Filed by:** `sprints/2026-07-29-elite-cli/REVIEW.md` n7 (accepted as-is).

**The gap.** `scripts/start.sh:801` and `:1050`'s `export
ARAIL_TIER0_BOOT_WARM=1` (set when `--warm` is passed to `start`/`restart`)
leaks into every subsequently spawned child process on that path — the
memory service, ttyd, jupyter, code-server — not just the portal process
that actually reads it.

**Why it wasn't done now.** Harmless today: nothing besides the portal's
own `_warm_primary_router()` reads `ARAIL_TIER0_BOOT_WARM`, so the leak has
no observable effect. Fixing it means replacing the blanket `export` with
an inline per-invocation env prefix on the ONE `uvicorn` spawn line that
needs it — a small change in isolation, but one that touches a spawn call
site shared with several other env vars, for a purely cosmetic tightening
with no bug behind it.

**What a future sprint needs to decide:** worth doing opportunistically the
next time `start.sh`'s spawn block is touched for an unrelated reason; not
worth a dedicated pass on its own.

**Mitigation until this is scheduled:** the `export` choice and its blast
radius are explained in an inline comment at both call sites.

---

## B2's residual: `stop --root` during a same-port World's boot window

**Filed by:** `sprints/2026-07-29-elite-cli/REVIEW.md` re-review §R6.3
(required action #9).

**The gap.** The review-fix pass's B2 fix
(`scripts/reset.sh`'s `stop_services()`) excludes a live World instance's
portal/memory pids from the QA-17 fallback match by consulting
`lab/instances/registry.d/`'s WRITTEN records
(`inst_list_slugs`/`inst_alive`/`inst_read_record`). But `_instance_start`
spawns the portal at stage `[6/8]` (`start.sh:807`) and does not WRITE the
registry record until stage `[8/8]` (`start.sh:948`) — write-after-ready is
a protected invariant from the Concurrent-Worlds sprint and must not
change. Consequence: a `stop --root`/`restart --root` fired while another
World is mid-boot, on the SAME port as the root lab's configured
`PORTAL_PORT`, can still take it via the fallback — the exclusion set
simply doesn't know about an instance that hasn't finished registering
yet.

**Why it wasn't done now.** Much narrower than the shipped B2 bug (which
fired unconditionally on any same-port collision, live or not): this
residual needs a same-port collision AND a concurrent boot, a much smaller
window. The cheap close the re-reviewer named — `stop_services` refusing
the fallback while any FRESH `.claim` file exists
(`lab/instances/registry.d/<slug>.claim`, written with the launcher pid at
`start.sh:658`, i.e. before the spawn, so it IS available during the
`[6/8]`→`[8/8]` window) — is real, but touches code adjacent to the
protected write-ordering invariant and was explicitly filed as a follow-up
by the reviewer, not implemented in the same review-fix pass that found it
(deliberately — it deserves its own review cycle, not a rider commit).

**What a future sprint needs to decide:**
1. Confirm the `.claim`-file read in `stop_services` cannot itself
   introduce a new hazard (e.g. a stale/orphaned claim file from a crashed
   boot blocking a legitimate `stop --root` indefinitely — needs a TTL or
   a liveness check on the claim's own launcher pid).
2. Add a numbered test that reproduces this exact residual (a live claim,
   no registry record yet, same-port collision) failing before the fix and
   passing after.

**Mitigation until this is scheduled:** the window is narrow (a same-port
collision during the ~1-2 second `[6/8]`→`[8/8]` boot span) and requires an
operator to have already chosen to run a World on the root lab's own
configured port — an unusual, non-default configuration.

**Addendum (QA pass, `sprints/2026-07-29-elite-cli/TEST_REPORT.md` §8):**
the residual has a SECOND, non-timing route to the same outcome. The
exclusion set `stop_services` builds is populated only from **readable**
live registry records (`inst_read_record` succeeding). A **corrupt**
registry record — the same "unreadable/truncated JSON" shape `status
--json` already has to tolerate elsewhere in this sprint (QA-4) — makes
`inst_read_record` fail for that slug, so the record's pids are silently
absent from the exclusion set even though the instance itself may be
genuinely alive and matched by the fallback pattern. No concurrent boot or
same-port timing is required to hit this route — a corrupt-on-disk record
is sufficient by itself. Same narrow blast radius as the boot-window
residual above (still requires the fallback's other preconditions: a
same-port collision and no `--app-dir` in the process's argv), and the
same `.claim`-file-based remedy proposed above would not close this second
route on its own — a corrupt *record* is a different failure shape than a
*missing* one, and the fix would need to treat "registry entry exists but
is unreadable" as itself grounds to withhold the fallback (fail closed)
rather than silently proceeding as if no instance were there at all. Filed
here rather than as a new entry since it shares the same root component,
the same fallback mechanism, and the same recommended review-cycle
treatment as the timing residual above.

---

## `test_reset_stop_scope.py`'s pre-existing failure leaves B2 unit-untested

**Filed by:** `sprints/2026-07-29-elite-cli/REVIEW.md` re-review §R6.4
(required action #9).

**The gap.** `tests/test_reset_stop_scope.py::test_foreign_uvicorn_survives`
and `::test_port_scoped_helpers` fail with
`_ollama_pid_if_we_started_it: command not found` — the test's own awk-based
extraction of `stop_services()`'s body does not pull in
`_ollama_pid_if_we_started_it` (a separately-defined helper `stop_services`
calls), so the extracted, re-sourced copy the test drives aborts before
reaching any assertion. This predates the `2026-07-29-elite-cli` sprint
entirely (reproduced identically at `42e87f4`, before the sprint's own
first commit) and is unrelated to the sprint's `reset.sh` changes — the
review-fix pass's new `_stop_services_pid_is_instance_owned` exclusion
clause is confirmed to sit correctly OUTSIDE the awk-extracted range (its
closing brace is indented, never at column 0), so it isn't the cause.

Consequence: this file is the natural home for a *unit*-level test of
`stop_services`'s scoping (real fixtures, no real processes, fast), but
because it's broken, `stop_services`'s new instance-exclusion logic (B2)
is exercised ONLY at the driver level
(`tests/cli/restart_driver.sh`'s two sibling-survival scenarios, which spawn
real processes and are confirmed to fail without the fix). That coverage is
real, just not doubled at the faster, more isolated unit level a maintainer
would normally reach for first when touching this function again.

**Why it wasn't done now.** Fixing the awk extraction is a small, focused
change, but it is to a PRE-EXISTING test bug entirely unrelated to the
BLOCK/minor findings this review-fix pass was scoped to address — fixing
it here would be scope drift into a different, older gap.

**What a future sprint needs to decide:** extend the awk range (or switch
to a smarter extraction, e.g. pulling every function `stop_services`
transitively calls) so `_ollama_pid_if_we_started_it` is included, then
add a unit-level scenario for B2's exclusion clause (a fabricated live
instance record, no real process, asserting the fallback pattern match is
suppressed) alongside the existing `test_foreign_uvicorn_survives`/
`test_port_scoped_helpers` cases.

**Mitigation until this is scheduled:** the driver-level B2 coverage
(`tests/cli/restart_driver.sh`) is real and independently confirmed to
fail without the fix — this gap is about test-pyramid shape (missing the
faster, more isolated layer), not about missing coverage entirely.

---

## agenda_watch.py — 4 non-blocking follow-ups from round-11 review

**Filed by:** `sprints/2026-07-26-world-of-debt-finance/` (deals/education/
tracking capability upgrade), REVIEW.md addendum 10, round 11, verdict
WEAK_PASS. None of these are reachable from the World as shipped (the
shipped `scout-patterns.json` has tightly numeric patterns), which is why
round 11 didn't block on them — but a future World author with a looser
pattern could reach all four.

**ASK-19 — candidate-value markdown injection risk in the finding
document.** `src/arail/research/agenda_watch.py` (near the "Candidate
values" section writer) wraps each matched value in a single backtick with
no length cap, while the excerpt directly above it in the same finding is
deliberately fenced as untrusted content. A candidate value containing a
backtick or a newline could break out of that inline-code wrapping and
inject markdown into a document a human reviews and approves. Needs an
operator-authored loose pattern (not any of the shipped ones) to reach.
**Fix shape:** fence candidate values the same way the excerpt above them
already is, plus a length cap consistent with `_MAX_PATTERN_MATCHES`'s
spirit.

**ASK-20 — candidate-extraction result payload has no size cap.**
Round 10 (BLOCK-12's neighborhood) fixed the *misdiagnosis* of a large
result as a killed backtracking pattern (queue-then-join reordering), but
never capped how large a result can actually be. A pattern with a huge
`max_matches` × long per-match text could still produce an very large
payload — no longer misreported as a hang, but still a large read/write
and a large "Candidate values" section in the finding document.
**Fix shape:** cap total serialized candidate bytes in
`_extract_candidates`, truncate with a "(truncated)" marker, same spirit
as the existing per-pattern `max_matches` cap.

**ASK-21 — a slow-but-successful child can be misreported as
backtracking.** In `_extract_candidates_bounded`, if the child is slow to
exit after writing its result (but not stuck matching), the current logic
can discard a valid result and log a "possible catastrophic-backtracking
pattern" warning that doesn't match what actually happened.
**Fix shape:** once `queue.get()` has returned a real result, treat exit
lag as a benign reap-timing detail, not a backtracking signal — only log
the backtracking warning on the path where `queue.get()` itself timed out.

**INFO-23 — BLOCK-12's empty-extraction guard is warn-only, not a
fallback (deliberate, not a gap).** When visible-text extraction empties a
genuinely non-empty fetch, the fix added a loud `_log.warning` rather than
falling back to hashing `raw_text` directly. This is a considered
divergence, not an oversight: falling back to raw bytes would reintroduce
BLOCK-11/BLOCK-9's original problem (a rotating CSRF token or analytics ID
buried in markup counting as "the page changed" on every tick) for the one
World whose extractor happens to have a residual gap, silently
reintroducing noise instead of loudly surfacing a parser bug to fix.
Recorded here so a future reader doesn't "fix" this into a regression.

**Why not done now:** none of the four is reachable from the debt-finance
World's shipped `scout-patterns.json` (tightly numeric APR/percent
patterns), and this sprint's scope was the deals/education/tracking
capability upgrade, not a general hardening pass on `agenda_watch.py`'s
scouting internals for hypothetical future Worlds with looser patterns.

**What a future sprint needs to decide:** whether to fix ASK-19/20/21
proactively (cheap, isolated, no behavior change for existing Worlds) the
next time `agenda_watch.py` is touched, or wait for a concrete World that
actually needs a loose extraction pattern to force the issue.

---

## agenda_watch.py — 2 non-blocking follow-ups from round-13 QA re-verification

**Filed by:** `sprints/2026-07-26-world-of-debt-finance/` (deals/education/
tracking capability upgrade), TEST_REPORT.md "QA round 13", verdict PASS.
Found while adversarially re-verifying the QA-1/QA-2/QA-3 fixes from round
12 (commit `0cdadf1`).

**INFO-24 — the QA-2 slug-hashing fix is an un-migrated rename for a lab
that already ran the pre-fix code.** `_slugish`'s new content-hash suffix
changes every snapshot filename and finding stem. A lab that ran the old
code has `state.json` entries keyed by the old sha with an orphaned
snapshot file under the old name — `_read_snapshot` returns `None` on the
first post-upgrade change. Confirmed non-broken, just non-ideal: the
finding degrades honestly to an **Excerpt** section instead of a unified
diff (not silent, not a crash), and the `Change: <old> → <new>` line stays
correct. The orphaned old-named `.txt` files under
`DATA_DIR/agenda-watch/` are inert residue, never cleaned up.
**Fix shape:** either a one-time migration pass that renames existing
snapshot files to the new slug scheme on first tick after upgrade, or
accept the one-time diff-quality degradation as the cost of the fix (it
self-heals on the very next change per feed) and just clean up the
orphaned files opportunistically.

**INFO-26 — `_safe_write_atomic`'s tmp-file name is fixed per destination,
which is a concurrency assumption, not yet a rule.** The ``.tmp`` staging
name is derived deterministically from the destination path
(``path.with_suffix(".tmp")``), so two concurrent writers to the same
destination could in principle interleave and corrupt each other's write.
Checked and confirmed safe *today*: `agenda_watch.tick()` has exactly one
caller in `src/` (the Librarian's `watch_horizon`, awaited via
`asyncio.to_thread`), so writes are serialized by construction, not by
this file's own locking.
**What a future sprint needs to decide:** if a future feature ever calls
`tick()` from a second call site (e.g. an on-demand "run this watch now"
portal action), either add real locking around the tmp-file write or
derive the tmp name per-call (e.g. a pid/uuid suffix) before that second
caller ships — this is a load-bearing assumption to revisit, not
something to rediscover the hard way.

**Why not done now:** neither is reachable under this sprint's actual
shape (single caller, in-place upgrades are the exception not degrading
unsafely) — filed so a future sprint that changes either assumption
(adds a second `tick()` caller, or needs snapshot continuity across an
upgrade) finds this written down instead of rediscovering it.

---

## PDF text extraction → PKB → librarian scout

**Filed by:** `sprints/2026-08-06-deep-research-world-forge/VISION.md`
(reject-as-scoped verdict on a proposed "Deep Research World Forge"
source mode).

**The gap, independent of the rejected feature.** A PDF dropped into
`lab/pkb/inbox` (the Knowledge tab's drag-drop zone) is filed by `pkb.py`
under the `"papers"` category and then **never read by anything.**
`_PKB_TEXT_SUFFIXES` (`pkb.py:376`) is `.md/.txt/.rst/.csv/.json/.html`;
`librarian_scout._TEXT_SUFFIXES` (line 53) is narrower still —
`.md/.txt/.markdown`. `grep` for `pypdf|PyPDF|pdfminer|fitz|pdftotext`
across `src/` and `pyproject.toml` returns nothing — there is zero PDF
text extraction anywhere in ARAIL. The user-visible surface (a drag-drop
zone, a folder-reveal button, a `"papers"` filing category) implies PDFs
are used. They are not. This is arguably already a defect, not just a
missing feature.

**Why it surfaced now.** An operator asked for a "Deep Research World
Forge" mode (live web research via the Browser agent, feeding a new
World's starting term base) to build a "Quantum" World with current
post-quantum cryptography jargon. VISION.md rejected that proposal — the
Browser agent is a `subprocess.run(["agent-browser", ...])` call the
egress guard structurally cannot see (it patches `requests`/`urllib`/
`httpx`, all in-process), so routing forge through it would make the
existing forge banner's audit promise (`worlds.html:92`) false. Separately,
the actual motivating sources (NIST FIPS 203/204/205, the PQC standards)
are PDFs — so a web-research mode wouldn't have reached the right content
anyway.

**The better wedge, once (if) the need is confirmed.** Add a PDF-to-text
step at PKB ingest (`pypdf` — pure Python, no system deps, no network),
extend both text-suffix allowlists above to cover the extracted text, and
let the existing machinery do the rest: `librarian_scout.mine_candidates()`
already scans `pkb/inbox`/`pkb/sources` for capitalized multi-word phrases
and standalone acronyms — precisely the shape of `ML-KEM`, `SLH-DSA`,
`Module-Lattice-Based Key-Encapsulation Mechanism` — and already routes
mined candidates through evidence accumulation, the ubiquity threshold,
and the Compiled-KB approval gate. No new egress surface (the operator
downloads the PDF themselves), no new consent gate, no Node/npm/Chromium
dependency, and it generalizes past one World: every future World forged
from a specialized corpus (a standards body, a textbook, a paper set) is
served, not just Quantum.

**Why not done now.** VISION.md's reject verdict was contingent on a
pre-registered, falsifiable experiment (three-arm forge coverage test —
local dream / frontier-brain dream / Wikipedia fetch — against a
~20-term PQC checklist) that had not yet been run at time of filing. If
Arm B (frontier brain) scores ≥70% coverage, the existing "Frontier API"
forge-brain toggle already solves the operator's stated problem and this
item drops in priority to "fix the PDF-ingest defect" without the
World-forge framing. Revisit alongside that experiment's result — see
`sprints/2026-08-06-deep-research-world-forge/VISION.md` for the full
decision tree and thresholds.

---

## `pkb._iter_pkb_files` indexes dot-directory contents as ordinary PKB rows

**Filed by:** `sprints/2026-08-08-arail2-tier1-integration/BUILD_LOG.md`
(W1), confirmed and required for filing by REVIEW.md's tech-debt section.

**The gap.** `pkb._iter_pkb_files` (`pkb.py:391-411`) skips a file only if
`p.name.startswith(".")` — it does not skip files whose *ancestor
directory* starts with a dot. `.wiki-cache/manifest.json`, the
machine-generated wiki index (1.15 MB in the `ai` world, ~230 KB in
`debt-finance`, present in every world), is therefore indexed as an
ordinary PKB row alongside real user/agent content. Confirmed live: of the
889-row corpus measured in this sprint, 19 rows come from
`.wiki-cache/manifest.json` files (5 worlds, 1 each — actually one per
world where the wiki has been built).

**Why it wasn't fixed here.** `pkb.py` is on this sprint's explicit
"must NOT touch" list (ARCHITECTURE.md §"What the builder must NOT touch"
#6) — it stays byte-identical to baseline `8cb5760` unless and until the
embedding-provider gate passed, and even then the architecture scopes the
allowed `pkb.py` edits to the C1 error contract, C2's lazy-index removal,
and the C4/W9 embed-call-site swap specifically, not general bug fixes
picked up along the way. This is a genuine, independent production defect
that predates this sprint and is orthogonal to embeddings.

**Impact today:** neutral to search *quality* under `hash_embedding`
(both arms in this sprint's A/B saw the same distractor rows, so it did
not bias the measurement — confirmed in REVIEW.md's tech-debt section).
It does waste embedding calls once nomic is live (a 1 MB JSON blob costs
one more embed call per world, capped at 4096 chars like everything else,
so the cost is bounded but non-zero and pointless) and it pollutes
`source_kind="user"` search results with an internal cache artifact that
was never meant to be searchable.

**What a future sprint needs to do:** exclude any path with a
dot-prefixed *directory component* (not just a dot-prefixed filename) in
`_iter_pkb_files`, or explicitly denylist `.wiki-cache/` and
`.cache/` by name (both already exist as sibling exclusions for other
reasons — `.cache/` holds the LanceDB table itself). Needs a regression
test asserting `.wiki-cache/manifest.json` is absent from `index_all()`'s
row count before and after the fix, since silently changing row counts
without a test would make the next embedder-migration measurement
non-reproducible against this sprint's baseline.

---

## Docs-registry corpus slice is unmeasured by the Tier 1.2 A/B, but is re-embedded by the swap

**Filed by:** `sprints/2026-08-08-arail2-tier1-integration/BUILD_LOG.md`
(W1 design decision), required for filing by REVIEW.md's spec-adherence
section (acknowledged drift #2) and required action 1.

**The gap.** `pkb.index_all()` appends `pkb._build_docs_rows()` — a
*global*, non-world-scoped set of rows drawn from `docs_registry.all_docs()`
— to every world's PKB rows before writing the vector table
(`pkb.py:529-530`). The Tier 1.2 A/B harness
(`scripts/eval/retrieval_ab.py`) deliberately excludes this slice: since
`_build_docs_rows()` takes no `root` parameter, the same docs rows would
appear identically in all five worlds' harness corpora, making "recall@5
per world" incoherent (a docs page would simultaneously count as "in"
`ai`, `qukaizen`, `debt-finance`, etc.). REVIEW.md agreed with this call.

**Consequence, carried forward explicitly (not silently):** the published
recall@5 numbers (hash 50.0% / nomic 90.6%, Δ +40.6pp) say nothing about
retrieval quality over the docs-registry slice specifically. When W9 swaps
the embedding provider at the `index_all`/`_build_docs_rows` call sites,
it will re-embed this slice too, on the strength of the *general* result
(nomic beats hash on prose-and-glossary content of the same rough shape:
markdown pages with titles, short bodies, procedural or definitional
prose) rather than a slice-specific measurement. Risk is assessed as low
— same embedder, same embed-input construction, same document shape — but
it is an unmeasured extrapolation and should be named as such wherever
W9's rationale is written up, not treated as directly covered by the A/B.

**What a future sprint could do, if this matters in practice:** extend
`scripts/eval/retrieval_ab.py` with a `--include-docs` mode that scores
the docs-registry rows as their own pseudo-world (or folds them into
`root`, since `docs_registry` content is root-scoped conceptually) so the
docs slice gets its own recall@5 number rather than inheriting the
PKB-only result by assumption.

---

## `pkb_provenance.py`'s JSON sidecar is a second-best `content_refs`

**Filed by:** ARCHITECTURE.md §"Tech debt assessment" (conditional),
required to be filed "at build time" — this is that filing, from
`sprints/2026-08-08-arail2-tier1-integration/BUILD_LOG.md` W7/W9.

**The gap.** The rejected 2.0 consolidated store's `content_refs` table
records `embedding_model`/`embedding_dim` per row, transactionally, as
part of the same write. The 1.x per-instance `pkb_pages` tables have no
such column, so `pkb_provenance.py` (new this sprint) is a JSON file
sitting next to the LanceDB table instead: written last, read on load,
compared against the current spec. It does the job (C4: no query served
from a table whose provenance disagrees with the spec), but it is a
second-best solution to a problem the 2.0 store already solves properly,
and it is one more piece of on-disk state that can theoretically drift
from the table it describes (e.g. a `pkb_pages.lance` directory copied
without its sidecar).

**What a future sprint should do:** retire `pkb_provenance.py` if/when
the consolidated 2.0 store cutover is revisited (see
`sprints/2026-08-08-arail2-declarative-persistence/INTEGRATION.md` and
VISION.md's rejection rationale for that cutover) — `content_refs`
subsumes it. Until then, `pkb_provenance.py`'s three functions
(`write`/`read`/`agrees_with_spec`) are the whole surface; a future
migration only needs to reimplement `agrees_with_spec`'s semantics
against `content_refs` rows.

---

## Two vector spaces in one lab: `pkb_pages` (nomic) vs `wiki_nodes` / `agent_workflows` / `experiments` (hash)

**Filed by:** ARCHITECTURE.md §"Tech debt assessment" (conditional,
"Also filed") and REVIEW.md's amendment 1 — required to be filed at
build time. This is that filing, from
`sprints/2026-08-08-arail2-tier1-integration/BUILD_LOG.md` W9.

**The gap.** After the Tier 1.2 embedder swap, `pkb_pages` is embedded
with nomic-embed-text (768-dim, real semantic vectors). `wiki_nodes.py`'s
own hash table, `agent_workflows`, and `experiments` all still use
`vector_index.hash_embedding` (128-dim, a SHA1 token-hash projection).
This is safe today — the tables are physically separate LanceDB tables/
directories, so nothing cross-contaminates — but it means "semantic
search" now means two different, incompatible things depending on which
surface of the lab you're searching, and only one of them (`pkb_pages`)
carries a provenance sidecar (C4) recording what it actually is.

**Corrected framing (REVIEW.md amendment 1, measured, not assumed):**
`hash_embedding` is not kept around because it is competitive on any
retrieval axis this sprint measured (see
`sprints/2026-08-08-arail2-tier1-integration/RESULTS.md`'s exact-token
collision diagnostic — hash lost even the class it was assumed to win).
It is kept **only** because `wiki_nodes`/`agent_workflows`/`experiments`
still call it directly and swapping those three call sites was
explicitly out of scope for this sprint (A5 in ARCHITECTURE.md).

**What a future sprint should do:** if `wiki_nodes`/`agent_workflows`/
`experiments` search quality becomes a live complaint, measure them the
same way this sprint measured `pkb_pages` — a fixture, an A/B, a
15-point-or-larger bar — rather than assuming the `pkb_pages` result
transfers. Their content shape (wiki term pages, workflow logs,
experiment records) differs enough from PKB prose that the `pkb_pages`
number is not strong evidence either way. Extend each with its own
`pkb_provenance`-style sidecar (or the shared module, generalized past
"pkb_pages" as a hardcoded table name) if/when they are swapped, so "two
vector spaces in one lab" stays a recorded, provenance-checkable fact
instead of reverting to being an undocumented discovery.

---

## `pkb_index`'s degraded state is a module global; PKB roots are per-World

**Filed by:** REVIEW2.md's tech-debt section (required to be filed before
PASS), `sprints/2026-08-08-arail2-tier1-integration/BUILD_LOG.md` build3.

**The gap.** `pkb_index._degraded_codes` (and, before build3's reason-
scoping fix, the single `_degraded`/`_degraded_reason` pair) is one dict
shared by the whole process, but `ensure_ready` caches `_pkb_root_cache`
and early-returns on `_initialized` — meaning in a process that touches
more than one PKB root, one World's degraded status can describe another
World's table. Concurrent-Worlds usage (`./arailctl start --world <slug>`)
runs each World as its own OS process today (per
`docs/concurrent-worlds.md`), which is what makes this survivable right
now — one process, one root, one meaningful global. Per the operator's
own recorded usage pattern (serial, not concurrent Worlds — see
`learnings/` cross-product memory), this has not bitten anyone yet.

**What a future sprint needs to do, if concurrent in-process multi-root
access is ever introduced:** key `_degraded_codes` (and `_pending`,
`_timer`, `_pkb_root_cache`) by `pkb_root` instead of being process-global
singletons. This is a real refactor (the debounce timer machinery assumes
one root too), not a one-line fix — scope it as its own sprint if/when the
concurrent-Worlds architecture starts sharing a process.

---

## `tests/conftest.py`'s suite-wide embedding stub hides a hash-vector regression

**Filed by:** REVIEW2.md's tech-debt section (required to be filed before
PASS), `sprints/2026-08-08-arail2-tier1-integration/BUILD_LOG.md` build3.

**The gap.** The autouse `_stub_embedding_provider` fixture (added W6,
`tests/conftest.py`) replaces `arail.dbspec.embed.embed_documents`/
`embed_query`/`embed` with a deterministic `hash_embedding`-based fake for
every test not marked `@pytest.mark.requires_ollama`. This is the right
call for FM18 (a CI runner with no Ollama must not turn every pkb test
into an integration test) — but it means a hypothetical future regression
where production code silently falls back to `hash_embedding` instead of
calling the real `embed_documents` symbol would be **invisible** to the
entire test suite: the stub's own output looks identical in shape to what
a real accidental hash-vector fallback would produce.

**Mitigation already shipped, build3:** one non-stubbed guard test
(`tests/test_w9_embedder_swap.py::test_index_all_calls_the_real_embed_documents_symbol`)
asserts `index_all` calls the actual `arail.dbspec.embed.embed_documents`
function object (via `unittest.mock.patch`'s call-target identity, not the
stub), so a regression that swapped the call site back to
`hash_embedding` would fail this one test even though every other
pkb-related test in the suite would stay green.

**What a future sprint could do, if this matters more:** extend the guard
pattern to `_build_row`/`pkb_reembed.run` (the other two production call
sites), or add a suite-wide post-run assertion that greps the coverage
report for the `hash_embedding` symbol's call sites and fails if any of
the three production embed call sites show up.

---

## `pkb reembed`'s `.bak-<ts>` backups accumulate with no pruning

**Filed by:** REVIEW2.md's tech-debt section (required to be filed before
PASS), `sprints/2026-08-08-arail2-tier1-integration/BUILD_LOG.md` build3.

**The gap.** Every successful `./arailctl pkb reembed` that replaces an
existing live table renames the old `pkb_pages.lance` to
`pkb_pages.lance.bak-<unix-ts>` rather than deleting it — the documented
rollback path (`docs/cli.md`'s `reembed` section: "move the `.bak-<ts>`
dir back over `pkb_pages.lance`"). Nothing prunes these. A World that gets
re-embedded repeatedly (e.g. after several spec/model changes, or after
an operator scripts periodic reembeds) accumulates one full-size backup
directory per run, unbounded, with no CLI surface to list or clean them
and no mention of the accumulation in `docs/cli.md` beyond the rollback
instructions.

**What a future sprint should do:** either (a) a `--keep-backups N` flag
defaulting to something like 1–2, pruning older `.bak-<ts>` dirs after a
successful swap, or (b) fold pruning into `./arailctl db optimize`
(ARCHITECTURE.md's rollback plan already floats this: "`db optimize` may
claim them later"), whichever surface makes more sense once the
consolidated-store question is revisited. Until then, an operator running
`pkb reembed` repeatedly should expect disk usage proportional to run
count × corpus size, and should manually `rm -rf` old `.bak-<ts>` dirs
once they've confirmed a reembed succeeded.

---

## C1's `/knowledge` banner and Buddy context-header wiring — deferred

**Filed by:** REVIEW2.md required action 4 (explicit-deferral option),
`sprints/2026-08-08-arail2-tier1-integration/SPRINT.md` build3 decisions
log, `sprints/2026-08-08-arail2-tier1-integration/BUILD_LOG.md` build3.

**The gap.** C1 in ARCHITECTURE.md named three surfaces for
`retrieval_status()`: the search API payload, the `/knowledge` banner, and
Buddy's context-header line ("an agent must not be handed keyword-only
results while the UI claims semantic retrieval"). Build3 wired the first
(`/api/pkb/search` now sets `X-Retrieval-Status`/`X-Retrieval-Reason`
response headers when degraded — see
`tests/test_pkb_search_api_status.py`). The other two were not: `/knowledge`
is itself a 307 redirect to `/dac` today (the surface moved since C1 was
written), and Buddy's system-prompt/context-builder wiring is a separate
code path (`search_for_agents` → whatever assembles Buddy's LLM context)
that needs its own read-and-scope pass rather than a same-commit addition
alongside two BLOCK fixes.

**What a future sprint needs to do:** (a) find the current DaC/`/dac`
knowledge surface's template and add a degraded banner there, reading
`pkb.retrieval_status()` the same way the search endpoint now does; (b)
find where Buddy's (and any other agent's) system prompt is assembled
from `search_for_agents()` results and prepend a one-line honesty note
("semantic search is degraded: <reason>; results below are keyword-only")
when `retrieval_status()` reports not-ok. Both are small once located —
the backend primitive (`pkb.retrieval_status()`) already exists and is
tested; this is purely "find the two remaining call sites and read one
tuple."

**Hard constraint added by QA (TEST_REPORT.md QA-6, 2026-08-08):** (b)
must NOT be built as a naive read of `retrieval_status()` on its own. The
Compiled-KB gate ships on by default with nothing approved on all six of
the operator's real PKB roots (pre-existing, Phase 1 audit A36,
`compiled_kb.py:109` failing closed) — so `search_for_agents` /
`pkb.search(approved_only=True)` returns `[]` **before**
`_semantic_search` ever runs, and no degraded code is ever set.
`retrieval_status()` therefore reports `(True, "")` — healthy — on
exactly the same legacy World where Buddy gets zero hits. A context
header built exactly as C1 specifies, wired straight to
`retrieval_status()`, would print a **false "retrieval healthy"** right
next to zero results. Whoever builds (b) must first make the agent path
itself consult the gate/approved-count state (not just the embedding
degraded-codes) before trusting `retrieval_status()` for this surface —
see `tests/test_qa_tier1_buddy_retrieval.py::test_agent_retrieval_returns_nothing_and_reports_healthy_on_a_legacy_world`,
which pins the hazard.

---

## `VectorIndex._table()` is re-opened three times per PKB query

**Filed by:** REVIEW3.md's performance assessment, per the coordinator's
explicit "do not optimize now" instruction —
`sprints/2026-08-08-arail2-tier1-integration/BUILD_LOG.md` build4.

**The gap.** `pkb._semantic_search` now calls `idx.count()`, then
`idx._table()` directly for the read-path health check, then
`idx.search_vector()` opens the table a third time internally
(`VectorIndex._table()` is not memoised — it re-resolves the table handle
on every call, by design, since `VectorIndex` instances are typically
short-lived per-call wrappers). The health check itself is not the cost
(measured at 0.105 ms, one small provenance-sidecar JSON read).

**Correction (QA, TEST_REPORT.md, 2026-08-08):** REVIEW3's original
measurement of `_table()` at 7.5 ms of a 20.8 ms `pkb.search()` call was
overstated — QA measured the real call directly and got **0.39–1.21 ms**
per `_table()` open on realistic corpora, roughly an order of magnitude
lower. The triple-open shape described below is still real and still
worth fixing eventually, but it is not the hot-path emergency the
original number implied; treat this entry as lower urgency than its
original framing.

**Why it wasn't fixed now.** The coordinator ruled explicitly: measure
and file, don't optimize this sprint — the fix (passing the
already-opened `table` object into `search_vector`, or memoising
`VectorIndex._table()`) is a real change to a hot path that deserves its
own focused pass with its own before/after measurement, not a
reflexive addition to an already-large integration sprint's diff.

**What a future sprint should do:** either (a) give `_semantic_search`
a variant that opens the table once and threads it through
`check_read_path_health` and `search_vector` explicitly, or (b) add a
small opt-in cache to `VectorIndex` (e.g. `_table_cache: Any | None`,
invalidated by a generation counter or simply never reused across
`VectorIndex` instances, since each call site already constructs a fresh
one). `open_table` cost is expected to grow with LanceDB fragment count,
so this gets worse, not better, as a World's PKB grows — worth doing
before a World's corpus gets large enough for it to matter in practice.

---

## `pkb_reembed`'s shadow-build verification is cardinality-only, not content-aware

**Filed by:** REVIEW3.md's "also fix" #3 (coverage half implemented; the
underlying check itself was explicitly not upgraded) —
`sprints/2026-08-08-arail2-tier1-integration/BUILD_LOG.md` build4.

**The gap.** Both shadow-completeness checks BLOCK-2 added
(`pkb_reembed.py`'s pre-swap check and its `--resume` checkpoint check)
compare ROW COUNTS — `shadow_row_count == total` and `shadow_row_count ==
len(completed_paths)` — never the actual path *identity* or row
*content*. `tests/test_pkb_reembed.py::
test_shadow_verification_is_cardinality_only_documented_limitation` pins
the concrete, reproduced blind spot: a `--resume` checkpoint that
correctly names some real corpus paths as already-completed, backed by a
shadow table that genuinely has rows at those same paths but with a
**stale vector** (as if embedded from old file content and never
re-verified), is trusted verbatim into the swapped-in live table. The
counts are satisfied, so nothing discards it. (A related but already-
closed scenario: a checkpoint naming entirely WRONG paths as completed is
actually still caught today — `remaining` is computed by path-set
membership against the real corpus, not by subtracting a count, so wrong
paths cause every real row to be re-embedded and the final
`shadow_row_count != total` check trips correctly. The surviving gap is
narrower: matching paths, unverified content.)

**What a future sprint should do:** add a
`set(shadow_table.to_pandas()["path"]) == set(completed_paths)` check
alongside the existing count checks (cheap — one more `to_pandas()`
column read), and/or re-embed and diff a sample of "already completed"
rows on `--resume` rather than trusting them unconditionally. The
narrowest fully-correct fix would key resumption on a hash of each row's
`embed_input` rather than path alone, so a file whose *content* changed
between the interrupted run and the resume is also caught — currently
neither the count check nor a hypothetical path-set check would catch
that case either.

---

## Chat tab compute-source pills: honest-disabled, not send-path wired

**Filed by:** `sprints/2026-08-11-two-slot-chat-models/` (explicit
operator scope decision, made before implementation via AskUserQuestion
— "Honest-disable" over building full multi-provider chat send in the
same sprint).

**The gap.** The Resident/Deep pickers' "Provider · run on" pills
(Claude, NVIDIA, OpenRouter, HF, Custom) are real UI with a real,
truthful disabled state (`sources[].wired`) — clicking a non-`my_machine`
pill shows "not wired to chat send yet" instead of silently failing at
send time the way it used to. But the send path itself
(`/api/chat/stream` and friends) still only really talks to `my_machine`
in practice; wiring an actual cloud round-trip through the two-slot chips
was explicitly out of scope for this sprint.

**What a future sprint should do:** wire at least one non-local source
(Claude is the obvious first target — token-paste UX and
`_provider_token`/`_fetch_provider_models` plumbing already exist for the
gallery view) through to a real `/api/chat/stream` call, then flip that
one source's `wired` flag. No owner or target date assigned yet.

---

## `arail.dbspec.ensure`'s Atlas-free replay has no CI job proving it stays in sync with `atlas schema diff`

**Filed by:** `sprints/2026-08-10-arail2-persistence-instantiated/ARCHITECTURE.md`
§8 "Tech debt" — required follow-up ticket #1 before merge.

**The gap.** `arail.dbspec.ensure` is a second, hand-written schema-
application path alongside the existing Atlas-driven `./arailctl db
apply`. ARCHITECTURE.md test 4 ("after `ensure_db(apply=True)`, `atlas
schema diff` reports no statements") is the proof that the two paths
never diverge — but it is dev-only and skipped whenever the `atlas`
binary is absent, which is every CI runner and every user machine
(Assumption 1: atlas is a developer tool, not a user dependency). So the
one test that would catch `ensure.py`'s replay logic drifting from a
future `schema.hcl` change never actually runs in CI today.

**What a future sprint should do:** add an `atlas`-bearing CI job
(install the binary the way a maintainer would, `brew install
ariga/tap/atlas` or the Linux equivalent) that runs `pytest -k
test_schema_fidelity_atlas_diff` (or whatever the test ends up named)
specifically, separate from the main test matrix so a missing `atlas`
binary elsewhere doesn't silently skip real coverage.

---

## `start`'s DB readiness check warns-and-continues; promote to a hard gate once `arail.db` has a runtime reader

**Filed by:** `sprints/2026-08-10-arail2-persistence-instantiated/ARCHITECTURE.md`
§4.5 and §8 "Tech debt" — required follow-up ticket #2 before merge.

**The gap.** `./arailctl start` calls `ensure_db(this_instance_data_dir,
apply=True)` and, on `blocked`/`ahead`/`diverged`/`unavailable`, warns,
names the exact fixing verb, and **continues booting** rather than
refusing. This is deliberate for now: as of this sprint, nothing outside
`src/arail/dbspec/` reads `arail.db` at runtime (verified by grep —
`repo.py`, 500 lines, has zero runtime consumers), so gating boot on an
inert store would trade a real outage for a theoretical one.

**What a future sprint should do:** the moment any runtime code path
starts reading `arail.db` (the first `repo.py` consumer, or any future
feature built on the relational store), revisit `start`'s behavior on a
non-`ok` DB state: it must become a hard readiness gate — `start` exits
non-zero rather than booting a lab whose dependent service is broken.
Until then, this warn-and-continue is the correct, disclosed call, not
an oversight.

---

## `status --json=instances`'s byte-compatibility guard is self-referential, not a committed golden

**Filed by:** `sprints/2026-08-10-arail2-persistence-instantiated/REVIEW.md`
round 1, ASK-3 — non-blocking, filed per the review's own instruction.

**The gap.** ARCHITECTURE.md's F7/test 27 called for `--json=instances`
compared against a **committed golden file**, byte-for-byte. What shipped
instead (`tests/cli/status_driver.sh`'s T12/T27 scenario) is an
internal-consistency check: (a) no `db`/`origin` key ever appears in a
`--json=instances` row, and (b) stripping those same keys back out of
`--json`'s (full-mode) `.instances` reproduces `--json=instances`
exactly. That's a real, useful property — it does catch this sprint's
actual risk (the db/origin augmentation leaking into the byte-compatible
mode) — but it's self-referential: a change that broke both modes
**identically** (e.g. renamed `slug` to `id` in both renderers at once)
would pass this check while still breaking every external script that
parses `--json=instances`.

**What a future sprint should do:** add a small committed golden file
(a fixed instances-array fixture, or a snapshot of a known scenario's
`--json=instances` output) and assert byte-for-byte equality against it,
the way F7 originally specified — independent of whatever `--json=full`
happens to produce in the same run.

---

## `tests/cli/status_driver.sh` (and the whole CLI-contract driver layer) cannot run in CI or any worktree without a real `.venv`

**Filed by:** `sprints/2026-08-10-arail2-persistence-instantiated/REVIEW2.md`
round 2 — "the meta-pattern... this is the second consecutive round where
the shell layer's only real test hid something, and both times I found
it by hand-running the driver against an external venv." Required action
4 (partial — the other half is the `make_fake_venv` hardening entry
below).

**The gap.** `tests/cli/status_driver.sh` (and its siblings —
`install_driver.sh`, `root_start_driver.sh`, etc.) self-skip entirely
whenever no `.venv` with `arail` importable is found — which is every CI
runner today and every builder worktree in this sprint's two rounds so
far. That means the entire CLI-contract layer — the shell control flow
that actually wires `ensure_db` into `install`/`start`/`status`, the
exit-code contract, the byte-compatibility guarantees — has never once
run in an automated, repeatable way. Both round 1 and round 2 of this
sprint's review only caught real regressions (two broken test
assertions in round 1; a live exit-code regression, T10/BLOCK-5, in
round 2) because the architect hand-ran the driver against an external
venv on their own machine. That is not a repeatable safety net.

**What a future sprint should do:** give CI (or at minimum, the
project's provisioned-checkout workflow) a real path to actually
`pip install -e .` and run these drivers — not `pytest -k` skip-detection,
an actual `.venv` build step ahead of the CLI-driver suite, gated behind
whatever's cheapest (a dedicated CI job, a pre-commit hook on a
provisioned machine, or at minimum a documented "run this before every
merge" step in `docs/cli.md`/`AGENTS.md`). Until this exists, treat every
change to `install.sh`/`start.sh`/`status.sh`/`scripts/lib/instances.sh`
as unverified by CI regardless of how many unit tests pass.

---

## `tests/cli/lib.sh`'s `make_fake_venv` symlinks straight into the real venv's site-packages — no isolation

**Filed by:** `sprints/2026-08-10-arail2-persistence-instantiated/REVIEW2.md`
round 2, "The `make_fake_venv` footgun" section. Recommended follow-up,
not required before merge — a prominent warning was added at the
symlink site instead (`tests/cli/lib.sh:make_fake_venv`) as the
required-before-merge mitigation.

**The gap.** `make_fake_venv` does `ln -s "$REAL_VENV/lib" "$fake/.venv/lib"`
— the ENTIRE `lib/` directory (site-packages and all) is one symlink
into the real, operator-installed venv. Any test scenario that renames,
edits, or writes through a path reached via that symlink mutates the
real installation, not a fixture. A draft scenario during this sprint's
round 2 did exactly this (renaming `ensure.py` to simulate an import
failure) — caught and discarded before it ran, but the mistake is one
`git blame`-invisible edit away from happening for real, and the fix
(a comment) only helps someone who reads it.

**What a future sprint should do (either, whichever is cheaper when
someone can actually test it against a real venv):**
1. **Per-package symlinks** — instead of symlinking the whole `lib/`
   dir, create `$fake/.venv/lib/.../site-packages` as a REAL directory
   and symlink each top-level package/module inside it individually.
   A scenario that renames `arail/dbspec/ensure.py` inside the FAKE
   tree only ever touches the fake symlink to that one file, never the
   real `arail/` package directory itself, IF the scenario is careful
   to `readlink` before renaming — still needs care, but shrinks the
   blast radius from "the whole real venv" to "one file."
2. **Read-only tree** — mount or `chmod`-protect the real venv's
   `site-packages` (or a copy of it) so any write through the symlink
   fails loudly (permission denied) instead of silently succeeding.
   Simpler, but chmod'ing a symlink's target has surprising semantics
   across platforms and needs verifying against a real venv before
   shipping — not done in this round for exactly that reason (no
   `.venv` available to test against safely).

Not implemented this round because it touches shared test-harness
infrastructure used by every CLI driver, and verifying it doesn't break
anything requires a real `.venv` to run against — unavailable in this
worktree, and the coordinator's constraints for this sprint explicitly
forbid experimenting against the operator's real installation.

---

## `provisioning.evaluate_all` — a predicate can return an `Assertion` under another mechanism's key

**Filed by:** `sprints/2026-08-10-arail2-persistence-instantiated/TEST_REPORT.md`
round 4, QA-11 (LOW, cosmetic) — explicit coordinator ruling "file, do not
fix" in round 5.

**The gap.** QA-7 (round 4) closed the front door: `register()` now
refuses a duplicate key. The back door is still open — a predicate
registered under its own key may *return* an `Assertion` object whose
`.key` field names a *different*, already-registered mechanism (e.g. a
plugin registered as `"my_plugin"` whose predicate returns
`Assertion("relational_store", "required", True, True, "all good", "")`).
`evaluate_all` does not check that a returned `Assertion.key` matches
the key it was registered under, so this produces two rows for one
mechanism in `arail.provisioning/v1` and `doctor`'s printed table — one
of them potentially a fabricated "healthy" row masking the real one.

**Why this stays LOW / non-blocking:** it cannot flip an exit code.
`doctor._FINDINGS` is a list and the degrade decision is `any(not
f.ok and ...)` over all of them — the genuine failing row (registered
under its real key) still degrades the run even if a duplicate,
healthy-looking row also exists under the same key. It is a
reporting-integrity wart (confusing output), not a silencing mask.

**What a future sprint should do:** in `evaluate_all`, after confirming
`isinstance(result, Assertion)` (QA-10's fix), also check
`result.key == key` (the key it was registered under) and, on mismatch,
either substitute a "key mismatch" finding (mirroring QA-10's
non-Assertion handling) or force `result.key` back to the registered
key before appending. `tests/test_qa_provisioning_generalize.py::test_a_predicate_cannot_impersonate_another_mechanisms_key`
is already written against the correct behavior and is left failing on
purpose — it will pass once this lands.

---

## `status.sh`'s human render gates the `db:` line on liveness only — ASK-6's remaining half

**Filed by:** `sprints/2026-08-10-arail2-persistence-instantiated/TEST_REPORT.md`
round 4, QA-13 (MEDIUM) — explicit coordinator ruling "file, do not fix"
in round 5. Mitigated, not blocking.

**The gap.** ASK-6's `--json`/`--json=full` half is fixed (round 4,
`59947f4`): a tampered migration ledger (`diverged`) survives the
missing-data-root suppression and correctly degrades a *live* lab to
exit 3 with the reason present. What QA verified still doesn't match
ARCHITECTURE.md §4.4's own contract text is the **human render**: on a
tampered checkout with **nothing running** —

```
--json : root.db.state = "diverged", detail names the hash mismatch
human  : nothing.  "root lab: not running — ./arailctl start"
```

`status.sh` gates the human `db:` line on `state == "live"` /
`root_is_live`, but §4.4 says the line should print "only when the lab
is up **or the state is not `ok`**" — i.e. a non-`ok` db state should be
visible in the human view even for a lab that isn't currently running,
which the code does not do. Verified in an independent topology (not
just the ledger driver's own killed-PID scenario) so the finding isn't
an artifact of driver plumbing.

**Why this is mitigated, not a live safety hole:** `start` itself warns
on `diverged` at boot (`start.sh`'s db-ensure step, `_instance_db_ensure`)
— the moment the tampered SQL would actually be considered for replay,
the operator sees a warning naming the exact verb. And the exit code
`status` gives when nothing is running (`4`, "nothing running") is
truthful on its own terms — it is not lying about liveness, it is simply
not surfacing a fact about a stopped lab's database that ARCHITECTURE.md's
own text says it should.

**What a future sprint should do:** either (a) change `status.sh`'s
human renderer to match §4.4's literal text — print the `db:` line
whenever `state != "ok"`, regardless of liveness — and re-verify this
doesn't reintroduce chatter on the many legitimate non-live, `pending`/
`unavailable` (now correctly non-degrading) states this sprint's own
BLOCK-5/ASK-6 work spent two rounds getting quiet; or (b) narrow
ARCHITECTURE.md §4.4's contract text to match the code's actual,
considered behavior (report non-`ok` db states in the human view only
for a currently-live lab) and document why "nothing running" is treated
as softer than "up but degraded" for this specific line. Either is
defensible; shipping without choosing is not — same discipline BLOCK-5
already established for the sibling suppression decision.

---

## `daemon_active()`'s Darwin-only guard makes `status` misreport a genuinely-supervised Gentoo/OpenRC lab as "foreground"

**Filed by:** `sprints/2026-08-10-arail2-persistence-instantiated/ARCHITECTURE.md`
§10, finding 1 (PR #181 CI, 2026-08-10) — required filing alongside the
platform gate on `tests/cli/status_driver.sh`'s `T3/daemon-a`/
`T3/daemon-b` scenarios.

**The gap.** `scripts/lib/instances.sh:464`'s `daemon_active()` opens
with `[[ "$(uname -s)" == "Darwin" ]] || return 1` — a guard installed
because `scripts/install-daemon.sh:35` genuinely refuses to install
launchd supervision on non-Darwin ("launchd supervision is macOS-only").
That guard is correct for launchd specifically. But
`scripts/gentoo-bootstrap.sh:182` installs OpenRC services
(`rc-update add arail-portal default`) — so a Gentoo lab CAN be, and
often IS, supervised, just not via launchd. `daemon_active()`'s
Darwin-only early-return means `status` reports
`supervision.mode: "foreground"` for such a lab regardless of whether
OpenRC is actually running it — a genuine, pre-existing observability
defect, unrelated to and out of scope for this sprint (persistence, not
supervision).

**Why this doesn't invalidate the platform gate on the test:** the gate
on `T3/daemon-a`/`T3/daemon-b` is scoped narrowly to "launchd supervision
cannot exist on Linux, so a scenario that plants a `LaunchAgents` plist
and stubs `launchctl` cannot represent a reachable state there" — that
claim is true regardless of this OpenRC gap. The gate is NOT "Linux has
no supervision," and no comment or code in this sprint's changes asserts
that; this ticket exists specifically so nobody mistakes the narrow gate
for the broader (false) claim.

**What a future sprint should do:** extend `daemon_active()` (or add a
sibling check) to detect OpenRC supervision on Linux
(`rc-service arail-portal status`, or equivalent — mirroring
`gentoo-bootstrap.sh`'s own install path) and report `supervision.mode`
accurately for that case, the same way the Darwin path already does for
launchd. Any new CLI driver scenario for this should follow this
episode's own lesson: gate the scenario on the platform the mechanism
actually requires, and say so loudly if the test is skipped elsewhere
(see `status_driver.sh`'s `skip_scenario()` helper, added for exactly
this pattern).

---

## The CLI driver suite's CI coverage is narrower than "all of `tests/cli/*.sh`"

**Filed by:** `sprints/2026-08-10-arail2-persistence-instantiated/ARCHITECTURE.md`
§10 — "the still-open CI-runnable driver path from REVIEW3," which this
sprint's PR #181 CI episode is itself the argument for.

**What's already done:** `.github/workflows/db-ensure-ci.yml` (this
sprint) wires four sprint-specific drivers into CI —
`status_driver.sh`, `qa_db_collector_driver.sh`,
`qa_db_seamless_driver.sh` (hard gates) and `qa_db_ledger_driver.sh`
(`continue-on-error`, QA-13's one filed gap) — plus the sprint's Python
QA suite, against a real `.venv` created in-job via `pip install -e
".[dev]"`. That closes the specific, merge-blocking instance of this gap
(QA-8: a driver run from the wrong source tree can report green while
testing entirely different code).

**What's still open.** The rest of `tests/cli/*.sh` —
`install_driver.sh`, `root_start_driver.sh`, `restart_driver.sh`,
`picker_driver.sh`, `warmup_driver.sh`, `verbs_driver.sh`,
`color_driver.sh`, `reset_full_models_driver.sh`, `qa_edge_driver.sh`,
and any future addition to this directory — has never run in CI at all.
Every one of them self-skips silently without a `.venv` (the same
`_cli_test_find_venv` pattern `status_driver.sh` uses), so a contributor
who never happens to hand-run them locally against a real venv gets zero
signal, on every PR, forever.

**This episode is the argument for closing it.** PR #181's CI run
surfaced a genuine, previously-undetected platform assumption
(`T3/daemon-a`/`T3/daemon-b` encoding a macOS-only fixture with no
gate) the moment the driver ran somewhere other than a macOS
developer's own machine — exactly the class of defect a CI-invisible
test layer cannot catch, on any driver, indefinitely. The four drivers
now in CI are the ones this sprint happened to touch; the other nine are
exposed to the identical risk and nothing currently guards them.

**What a future sprint should do:** extend `.github/workflows/
db-ensure-ci.yml` (or add a sibling workflow, matching its established
`pip install -e ".[dev]"` + real-`.venv` shape) to run the remaining
`tests/cli/*.sh` drivers, and audit each one for the same class of
platform assumption `T3/daemon-a` had — a scenario is legitimate to gate
on a platform only when the PRODUCT is gated at the same boundary and
says so (this sprint's own standing rule, ARCHITECTURE.md §10); anything
gated merely to make CI green needs fixing, not skipping.

## Delete the boot-model deprecation shims (filed 2026-10-20, boot-model-autoresolve)

`POST /api/models/settle` (alias for two pin writes, `Deprecation: true`
header) and `model_defaults.write_defaults()` (shim to `write_pin`, emits
`DeprecationWarning`) ship for one release only. Delete both in the
release after the one that carries sprint 2026-10-20-boot-model-autoresolve,
along with `tests/test_models_settle_endpoint.py`. Also: the chat gallery's
`arail.chat._ollama_installed_models` still hardcodes port 11434 (the boot
resolver honours `OLLAMA_PORT`); route it through the same helper.

Also delete, in the same change (unforeseen debts recorded in the sprint's
BUILD_LOG.md round 2 and REVIEW.md round 2):

- **Two writers of tier0/tier1 seed state.** `store._seed_from_env`'s "env
  wins only when env moved" fingerprint survives beside
  `reconcile_from_resolution`. The latter keeps `seed_state` in step so the
  former is inert after boot, but it is a second path that must stay
  consistent. Remove the fingerprint for tier0/tier1 (and rewrite
  `tests/registry/test_env_write_through.py` accordingly).
- **Two locks instead of one.** `model_resolve.LOCK` and
  `model_defaults._WRITE_LOCK` are always taken in that order, but nothing
  enforces it (ARCHITECTURE.md FM13 specified one lock). Collapse to a single
  lock once `write_defaults` is gone.

## Boot-model sentinel and strip follow-ups (filed 2026-10-21, boot-model-autoresolve REVIEW round 2 ASKs)

1. **`SENTINEL_MAX_AGE_S` (600 s) can mislabel a slow live deep load as a
   crash.** A second instance booting while a >600 s load is still running
   skips B with a false "crashed last boot" note (no double load). Measure a
   cold 7B aerollm load on the slowest supported disk and set the bound to at
   least 2x that, or refresh `started_at` as a heartbeat during the load.
   (`src/arail/portal/model_warmth.py`)
2. **macOS boot id includes a localtime-rendered ctime.** `sysctl -n
   kern.boottime` returns `{ sec = N, usec = M } <ctime>`; a TZ/DST change
   between `write_sentinel` and the check makes a live load read as stale
   (inside the 10-minute window only). Compare only `sec`/`usec`.
3. **`_warm_slot_b` appends `warm_deferred` to `last_resolution()["degraded"]`
   without `model_resolve.LOCK`.** A concurrent pin re-resolve can replace
   `_LAST` and the note is lost from the strip (nothing is corrupted). Append
   under the lock or route the note through `resolve_and_apply` state.

---

## Autoresearch durability — the Tuning loop's git ledger over the long term

**Filed by:** `docs/plans/autoresearch-integration.md` (2026-08-16 audit,
branch `qukaizen/autoresearch-integration-plan-e1a5c3`), prompted by the
operator question "is this really working for someone long term?"

**The gap.** The Tuning loop (`src/arail/experiments/autoresearch.py` +
`git_ops.py`) writes a branch-per-experiment ledger into the ARAIL
checkout itself. Every safety rail on the *individual* operation is in
place — 4-file whitelist, clean-tree gate, env flag, explicit staging,
no push, no force, no reset. What is missing is any notion of the ledger
as something that **accumulates**. Five hazards, all structural rather
than observed (the loop has never been run end-to-end on the operator's
machine — `git branch --list 'autoresearch/*'` returns 0 and no bench
`.jsonl` exists):

- ~~**H1 — baseline commit lands on the user's current branch.**~~
  **FIXED 2026-08-16.** Baseline now commits on its own
  `autoresearch/baseline-<ts>` branch; variants branch from that; the
  loop restores the user's original branch in a `finally`. Guarded by a
  `restore_to` sentinel so the restore (which runs `git checkout -- .`)
  can never fire on the dirty-tree abort and eat the user's work. Four
  regression tests in `tests/test_experiments.py`.
- ~~**H2 — `./arailctl update` breaks after H1.**~~ **Resolved by the
  H1 fix.** Remaining nicety: `./arailctl update` could detect and
  explain pre-existing local commits instead of surfacing a raw
  `git pull --ff-only` refusal.
- ~~**H3 — `autoresearch/*` branches accumulate forever.**~~ **FIXED
  2026-08-17** — `./arailctl autoresearch prune`, dry-run by default,
  keep-gated (wins/current/unclassifiable/newest-N/young all survive),
  re-validated at delete time, receipt-with-SHA written before each
  deletion.
- ~~**H4 — committed bench files grow without bound.**~~ **FIXED
  2026-08-17** — `./arailctl autoresearch rotate`, dry-run by default,
  archive-append + atomic replace, nothing discarded. Deliberately NOT
  automatic inside the loop; see the plan doc for why, and for the cost.
- **H5 — clean-tree gate vs. a blueprint people fork.**
  `assert_clean_tree()` blocks the loop on any in-progress user edit.

Plus a packaging note: `git_ops._repo_root()` walks four parents from
`__file__`, which is correct for a checkout and for `pip install -e`, but
lands outside any git repo under a non-editable install.

**H0, found 2026-08-17 while building the H4 fix and more serious than
any of the above: the loop could not complete a single pass.** Two of the
four whitelisted paths live under `lab/data/`, which `.gitignore:42`
excludes wholesale; `commit_experiment` ran a plain `git add` on them,
which exits 1 and stages nothing, and `_run` uses `check=True`. That
raised `CalledProcessError` from the baseline commit — the first commit
of every pass, whose caller catches only `GitSafetyError`. Fixed by
force-adding (safe because `-f` can only reach `ALLOWED_WRITABLE_FILES`;
the membership check runs first). New `tests/test_git_ops_real_repo.py`
drives real git and reproduces the original error if the `-f` is
removed.

**What's left.** H1/H2 were decided and fixed on 2026-08-16 (operator
call: the loop writes only inside `autoresearch/`). H3, H4, H5 and the
packaging note remain, and each is still gated on an operator decision
that the audit could not make — §4 of the plan doc: branch/bench
retention policy, whether the Researcher ever gets a git ledger (the
never-created follow-up from
`sprints/2026-05-11-experiment-branches/SPRINT.md:30`), whether
`lab/data/experiments/` moves under the PKB root (clean-experience Gap 8,
still unfiled elsewhere), and whether "no sharing story" is the intended
end state for a local-first blueprint.

**The highest-value remaining item is not on this list, and now has its
own record: `docs/plans/test-suite-triage.md`.** H0 (the loop could not
commit at all) survived because every git seam was stubbed and nobody was
watching the red. Triage found 33 of 54 failures are cross-test
pollution — they pass standalone — and that no CI job runs the full
suite, which is the actual defect. The polluter is not yet identified;
the triage records the reproduction and what is ruled out.

**Also worth knowing.** The doc drift this audit found — README calling
the Researcher a code-writing committer, `agent-loop.md` saying `git
reset`, `tuning-loop.md` listing two whitelisted files — was fixed in the
same branch. The remaining prose risk is that "autoresearch" still names
two unrelated engines.

---

## Portal authentication

**Filed by:** `sprints/2026-09-20-buddy-front-and-center/ARCHITECTURE.md`
("The portal has no authentication — stated plainly").

**The gap.** `onboarding_gate` middleware (`app.py:395`) is not auth: it
blocks every surface only until a passphrase exists, then every request
passes with no per-request credential check — no `Depends(`, no token
compare, anywhere in `portal/app.py`. Default bind is `127.0.0.1`;
`BIND_ADDR=0.0.0.0` is supported and explicitly accepted as an
operator-opted-in exposure. `local_trust_boundary` gives DNS-rebinding and
cross-site protection for *mutating* methods only. **Any process running
as any user on the machine — and, on a widened bind, any host on the
LAN — can read every portal GET.**

**Why it wasn't done now.** The buddy-front-and-center sprint reduces the
*amount of sensitive content* behind that surface (flight-recorder bodies
off by default, redacted, capped, admin-gated) but does not add
authentication — a materially larger, cross-cutting change (session
tokens or equivalent, every route, every existing integration that assumes
no auth) that deserves its own VISION/ARCHITECTURE pass, not a rider on an
observability sprint.

**What a future sprint needs to decide:** session-based auth vs. a
bearer-token model; whether `LAB_MODE=hybrid` cloud-key flows need a
different trust boundary than local-only; how a forked/renamed lab
(`examples/peanut_farmer/`) inherits whatever the answer is without a
hardcoded assumption about the product name.

---

## Seventeen `/api/admin/*` endpoints are not tier-gated at the API layer

**Filed by:** `sprints/2026-09-20-buddy-front-and-center/BUILD_LOG.md`
(S5's deviation #1), discovered while wiring the sprint's own new admin
endpoints.

**The gap.** `ARCHITECTURE.md`'s contract #6 cites `/api/admin/security`
as existing precedent for "gated by `_require_surface('admin')`, which
404s on minimalist." That citation does not match the code: grepping every
`@app.get("/api/admin/...")` / `@app.post("/api/admin/...")` route in
`portal/app.py` (17 of them, predating this sprint — components,
check-updates, perf, cleanup, security, scheduler, models, ...) finds zero
calls to `_require_surface("admin")`. Only the `/admin` **page** route
itself is gated; its JSON API siblings are wide open regardless of tier.
A minimalist user who knows or guesses a URL can call any of them.

**Why it wasn't done now.** Out of this sprint's scope — this sprint's
job was to instrument the chokepoint and gate its *own* four new
endpoints correctly (done: `agent-lanes`, `agent-trace-stream`,
`agent-trace/{id}`, `agents/hold`, `flight-recorder`, plus the three
legacy-bodies endpoints), not to retrofit 17 unrelated, already-shipped
endpoints. Fixing it now would have been exactly the scope expansion the
sprint's own ledger warns against.

**What a future sprint needs to decide:** whether all 17 get
`_require_surface("admin")` in one pass (likely low-risk — they're
already conceptually admin-only, just not enforced) or whether some are
deliberately meant to be readable pre-tier-check for a reason not
currently documented; a regression test parameterised over the full
existing list (mirroring this sprint's own F13 pattern) would catch any
future admin endpoint shipped without the gate too.

---

## The agent-inference gateway — gated on this sprint's own overlap measurement

**Filed by:** `sprints/2026-09-20-buddy-front-and-center/VISION.md` (DE1),
cut from P1's scope per the ledger.

**The gap.** Agent calls never enter `inference_slot` — they run outside
the queue that serialises chat/world-forge/etc. work. The brief originally
asked for a single admission gateway that would also *order* agent calls
behind interactive chat. VISION.md's V8 finding showed the real blast
radius is ~11 sites (not ~5), 4 of them non-agent, 1 cross-process — the
riskiest refactor in the whole three-phase programme — and cut it in favor
of first building the read-only overlap counter this sprint actually
shipped (`slot.overlap_pct`/`slot.samples` in
`GET /api/admin/agent-lanes`, fed by `held_by_other` recorded at every
agent call).

**Why it wasn't done now.** Building the gateway before the
instrumentation that tells you whether it's needed inverts D18 (the whole
reason this sprint was ordered first). The overlap counter is that
instrumentation; it now exists.

**What a future sprint needs to decide, using DE1's pre-committed
thresholds** (from a week of the operator's ordinary use, once
`overlap_pct` has real samples): **< 5%** → defer the gateway indefinitely,
the contention risk was theoretical; **5-25%** → build it after P2's brain
bake-off, as originally planned; **> 25%** → promote it ahead of the
Buddy panel (P3) and revisit the deferral itself as having been wrong.

---

## Pre-existing, flagged not fixed by the buddy-front-and-center sprint

**Filed by:** `sprints/2026-09-20-buddy-front-and-center/ARCHITECTURE.md`
("Where the spec is wrong or unbuildable as scoped", items 7 and 8) —
found while reading the router/backend and cost-tracking code this sprint
touched, explicitly not fixed because each is a behaviour change on a path
this sprint does not otherwise touch.

- **`MLXBackend.stream_complete` signature bug** (`router/backends.py:
  330-332`): does not accept `system=`/`messages=`, but
  `ModelRouter.stream_complete` (`router/core.py`) always passes both →
  `TypeError` on any MLX streaming call through the router. Currently
  unreachable in production (chat resolves through the registry to
  Ollama/OpenAICompat), but this sprint's own S3 work
  (`ARAIL_AGENT_STREAM_FAST`) makes agent-path streaming a live feature
  for the first time — worth fixing before an MLX-backed agent path is
  ever wired to stream.
- **Concurrent `costs.json` write race**: the goal-parser child process
  runs its own `cost_tracker` singleton against the *same* `costs.json`
  as the parent, and `CostTracker._save()` is a non-atomic `write_text`.
  Parent and child can race. Not introduced by this sprint and not
  widened by it — `agent_trace.jsonl`'s append-only, one-writer-per-
  process design (contract #9) is strictly safer than what `costs.json`
  already does, which is why the trace store didn't repeat the mistake
  rather than a reason to leave `costs.json` unfixed forever.

**What a future sprint needs to decide:** whether the MLX signature bug
gets a defensive fix now (cheap: accept and ignore the two kwargs, or
route them through) or waits for an actual MLX-backed streaming caller to
surface it; whether `costs.json`'s write path moves to the same
temp-file-plus-`os.replace` pattern `agent_trace.py`/`activity.py`
already use.

---

## `/api/agents/status`'s deprecated `tokens` alias — removal window

**Filed by:** `sprints/2026-09-20-buddy-front-and-center/ARCHITECTURE.md`
(contract #8, the V7 fix) and `BUILD_LOG.md` (S6).

**The gap.** `GET /api/agents/status` now emits both `tokens_out` (new,
correct — real usage from the trace ring) and `tokens` (deprecated alias,
now carrying the *same corrected* value) because `agents.html` still reads
`.tokens` in four places. The alias is meant to live for **one release**,
not indefinitely.

**What a future sprint needs to do:** once `agents.html` is confirmed to
read `tokens_out` everywhere `tokens` was read (four `fmtTokens(...)`
call sites plus the Researcher meta-line, already switched to prefer
`tokens_out` this sprint but still falling back to `tokens`), drop the
`tokens` key from the endpoint response and the fallback reads in the
template.

---

## Buddy-front-and-center's BLOCK-review fix loop — filed as debt, not fixed

**Filed by:** `sprints/2026-09-20-buddy-front-and-center/REVIEW.md`
("Required actions before merge" → "File as debt (BACKLOG, not this
sprint)"), during the fix loop that resolved B1–B6, D6, D8, F9, F13, and
S1 (S1 was explicitly promoted to must-fix by the operator; the rest
below were not).

- **S2 — RESOLVED, see below.** ~~`src/arail/skills/goal_parser/__init__.py:250`:
  `error_class=str(payload.get("error", "unknown"))[:80]` persists up to 80
  chars of arbitrary child-process exception text to `agent_traces.jsonl`,
  outside `redact.capture_body`'s reach, regardless of the flight recorder.~~
  QA's TEST_REPORT.md demonstrated this live (an `Authorization: Bearer …`
  fragment reaching disk with the recorder off, its finding **F2**) and it
  was fixed, not filed again, in the QA fix loop that followed: an
  allow-list on the parent (`_sanitize_error_class`,
  `^[A-Za-z_][A-Za-z0-9_]*$`) plus a real `error_class` on the child for
  every failure branch. See that sprint's BUILD_LOG.md Re-review index
  for the commit and proving tests. Left here, struck through, so this
  entry's own history is legible rather than silently deleted.
- **S3** — Buddy's dream announcement (`_builtin_buddy.py`'s `dream()`)
  puts up to 160 chars of raw model output into `activity.jsonl` via
  `data={"preview": reflection[:160]}`, ungated by redaction and
  independent of the flight recorder. **This is now LIVE, not merely
  gated.** REVIEW.md R5 (re-review): the fix loop's own `dream()`
  NameError fix (adding the missing `from arail.activity import
  activity_log` import) was correct and in scope, but it activates a
  path that had never once run to completion in production — on
  pristine main, every call to `dream()` raised `NameError` before
  reaching this emit, and `dream_daemon._dream_once` caught that
  exception and logged a warn instead. After the fix loop, on an
  unheld lab, `dream()` reaches this line and writes the preview every
  night. The speech_gate added this same fix loop only silences it
  while **held** — an unheld lab (the default) now has this line firing
  for the first time ever. Not a `prompt_trace` body, so
  `_has_legacy_body`/the legacy-bodies purge will never find it.
  **QA must be told this directly, and must exercise the dream path
  specifically**: (1) a "grep the whole DATA_DIR tree" pass can
  legitimately hit a planted string here, and that is a real, now-live
  finding, not a false positive; (2) everything in `dream()` after the
  emit (`_recent_actions.append`, `_sync_workflow`, `return reflection`)
  is also newly-reachable code that has never executed in production
  and is therefore untested in practice, independent of this specific
  leak.
- **D1** — `ARAIL_AGENT_STREAM_FAST` removes the 120s total-generation
  ceiling from Buddy's fast streamed calls (a `requests` per-read socket
  timeout, not a total-duration timeout, once `stream=True`); undocumented.
  Needs a bound plus a doc note on the behaviour change.
- **D2** — no structural test asserts Ollama's streamed vs non-streamed
  request bodies agree on everything except `stream`; add one so a future
  edit to one path can't silently diverge from the other.
- **D3** — `lanes_snapshot()` returns `user_defined`, `dropped_writes`,
  `overlap_pct` that `admin.html` never renders; the trace drill-in
  (`GET /api/admin/agent-trace/{id}`) has no UI entry point; `SYS_LANES`
  is defined but neither emitted nor deleted.
- **D5** — `_builtin_presence.py:127`'s thread should use whatever
  `spawn_thread`/context-carrying helper the rest of the agents use (F3's
  static guard would have caught this); document in `docs/agents.md` and
  the Admin copy that a call which lost its attribution context is
  visible in the trace but **not** covered by Hold.
- **D7** — the admin SSE stream (`agent-trace-stream`) has no
  backpressure/debounce behaviour defined for a fast-emitting lane; decide
  how DE4's "kill line" number is measured against it.
- **F2** — a disk-rotation failure in `_append_disk` is silently dropped;
  should increment `dropped_writes` the same way a write failure does.
- **W1's wall-clock SSE test** — promote the "within 2s" structural guard
  (no `setInterval` near the lanes markup, pinned this fix loop) to an
  actual timed `@pytest.mark.timing` test, plus a stronger `q.qsize()`
  assertion on the subscriber queue than currently exists.
- **conftest split** — the shared fixture doing both hermeticity
  (DATA_DIR redirection) and ambient defaults (tier, etc.) should split
  into two, so a test that only needs one doesn't have to reason about
  the other.
- **D8's remainder** — the `/api/agents/status` fallback loop bug, the
  `calls_by_source` cardinality cap, streamed-response `model` provenance,
  a missing trace on an abandoned stream, the purged-event UI string, and
  registering `pytest.mark.perf` in `pyproject.toml` (currently an
  unregistered marker warning).

**What a future sprint needs to do:** S2 is resolved (see above); pick
the rest up in order of the security/exposure gradient — S3 first (no
code fix required, but it is a live leak, not a theoretical one — see
above), then D1 (undocumented timeout-semantics change, already
shipped), then the rest as capacity allows. QA must be briefed on S3
before the next sprint's QA pass (both that the leak is real and now
live, and that the dream path itself is newly-reachable and untested in
practice), or a planted-string hit there will keep looking like a false
positive.

---

## QA fix loop (TEST_REPORT.md, commit `9d0e083f`) — filed as debt, not fixed

**Filed by:** `sprints/2026-09-20-buddy-front-and-center/TEST_REPORT.md`
("Fix or file as debt (builder's call, not ship-blocking)"), during the
fix loop that resolved F7, F8, F2 (TEST_REPORT.md's own numbering — a
different finding from REVIEW.md's F2 above; disambiguated as "QA F2" in
that fix loop's commits), F4, F5, F9 and, as a judgment call, F3. Three
of TEST_REPORT.md's four "fix or file" items are filed here; F3 was
fixed instead (see BUILD_LOG.md for why).

- **QA F1** — `src/arail/redact.py:52-54`: a JSON-quoted
  `{"api_key": "<16 chars>"}` value is not redacted. The assignment
  pattern requires the key name to be followed by optional whitespace
  then `:`/`=`; a quoted JSON key never is. A spec gap, not a build
  defect — ARCHITECTURE.md #5's pattern list is implemented exactly as
  specified. Fix: one `["']?` in the pattern.
- **QA F6** — `src/arail/portal/app.py:6326`, `:6344`: malformed JSON on
  `POST /api/admin/agents/hold` (and the recorder toggle) is a 500 —
  `await request.json()` is unguarded. Curl-only, after the tier gate,
  no information disclosed. Low severity. Fix: wrap the parse and
  return 400 on `json.JSONDecodeError`.
- **QA F10** — `config.PKB_ROOT` is not isolated by the conftest, so
  tests write the developer's real `lab/pkb`, and
  `dream_daemon._dream_once`'s "already dreamed today" check reads it —
  meaning any test of `_dream_once` that does not patch
  `_dream_file_for` silently no-ops on a machine that has dreamed today.
  Same class of bug as `cost_tracker` (QA F9, fixed) and `activity_log`
  — a process-global singleton/module constant bound before any fixture
  runs. QA's own tests isolate it locally; the shared conftest fixture
  should too.

**What a future sprint needs to do:** QA F1 first (it is the only
remaining redaction gap with a recorder-on, disk-write consequence — one
regex character), then QA F10 (the next candidate in the same
un-isolated-singleton family `_isolated_agent_observability_data_root`'s
own docstring already names as recurring), then QA F6 (low severity,
curl-only). QA's own TEST_REPORT.md notes worth carrying forward
regardless of which item is picked up first: "un-isolated process-global
singletons are this repo's recurring defect class" (three found in one
sprint: `DATA_DIR`, `cost_tracker._data_path`, `PKB_ROOT`) and
"'never raises' docstrings are a claim" (grep for the phrase, test each
one with a non-`OSError` exception — this is exactly how QA F3 was
found).

---

## Model Forge's logit path needs a non-bundled `unstable-api` runtime build

**Filed by:** `sprints/2026-09-23-nucleus-sprint-1/ARCHITECTURE.md` §9
"Added" #1 (F1).

**The gap.** The pinned QueueLLM bundle ARAIL ships
(`THIRD-PARTY-LICENSES/aerollm/BUNDLE.json`, `arail_release: v1.1.0`) is
built with `--features extension-module` only — `Runtime.generate(logprobs=…)`
and `Runtime.score()` are both `#[cfg(feature = "unstable-api")]` and raise
`ValueError: logprobs is unstable per STABILITY.md` on the shipped binary.
Logit-mode distillation (`nucleus build`'s Phase A) therefore cannot run
against the default install at all; it needs a maintainer-local rebuild
with `--features unstable-api` (ARCHITECTURE.md §10 commit 28, gated on
operator decision Q1 = yes, out of this builder's scope per the task
instructions).

**What a future sprint needs to do:** either (a) re-pin ARAIL's bundle
with `unstable-api` once QueueLLM promotes the R.2 logprobs path to
stable — an outward-facing QueueLLM stability decision, not an ARAIL-side
one — or (b) ship a second "forge" bundle alongside the default one,
built with `unstable-api`, so `nucleus build` works out of the box
without a maintainer-local cargo build. Until either lands, Gate B and
item 10 (the real `qkz-linux-kernel` build) require commit 28's opt-in
`ARAIL_AEROLLM_FEATURES=unstable-api ./arailctl deep rebuild` step.

---

## Nucleus's legacy-5 seal payload has no schema_version and is not JCS; the Python signer and Rust verifier already disagree

**Filed by:** `sprints/2026-09-23-nucleus-sprint-1/ARCHITECTURE.md` §9
"Added" #2 (F3) — also filed in `qukaizen-nucleus` per that doc's
instruction.

**The gap.** `arail.nucleus.cards.seal` signs exactly the 5-field legacy
payload (`dna_id`, `pipeline_run_id`, `chain_hash`, `gate_results`,
`timestamp`) because that's what the Nucleus Rust `qkz isotope verify`
binary actually checks (confirmed live against the real binary at
`qukaizen-nucleus/qkz/target/release/qkz`, T-SEAL-8). But Nucleus's OWN
current Python signer (`NucleusDNAGenerator._build_signed_payload`,
`nucleus/certifier/dna.py`) signs a **10-field** payload
(`schema_version`, `lineage_id`, `model_version`, `base_model`,
`regression_gate` added on top of the 5), so Nucleus's own current seals
already fail its own Rust verifier — this is a pre-existing upstream
defect, not something introduced by ARAIL's build against the contract.
Neither payload format carries an RFC-8785 JCS guarantee; the Rust side's
`PythonJsonFormatter` is a byte-for-byte reimplementation of CPython's
`json.dumps(..., sort_keys=True)` default whitespace, which is fragile
(any future change to either language's default JSON serialization
breaks compatibility silently).

**What a future sprint needs to do (in `qukaizen-nucleus`, per the
architecture's own instruction):** move both the Python signer and the
Rust verifier to a versioned payload (bump `SEAL_SCHEMA_VERSION`, have
the verifier branch on it) using RFC-8785 JSON Canonicalization Scheme
instead of a hand-matched formatter, then re-point ARAIL's `seal.py` at
the new version once it's stable. Until then, ARAIL intentionally signs
the narrower 5-field payload and does not attempt to also satisfy
Nucleus's own 10-field Python verifier.

---

## Model Forge's worker duplicates a slice of the deep-runtime backend's init (thread pinning, KV budget)

**Filed by:** `sprints/2026-09-23-nucleus-sprint-1/ARCHITECTURE.md` §9
"Added" #3.

**The gap.** `arail.nucleus.providers.queuellm.QueueLLMProvider`
constructs `aerollm_api.Runtime(model_path, **kwargs)` directly, on a
dedicated one-worker `ThreadPoolExecutor`, in a phase subprocess — the
same "pin the unsendable Metal-backed handle to one worker thread"
pattern the portal's own deep-mode backend
(`src/arail/router/backends.py::AeroLLMBackend`) already implements, but
duplicated rather than shared, because `AeroLLMBackend` is a process-wide
singleton keyed by the `AEROLLM_MODEL` env var with no model parameter
(F9) — it structurally cannot serve three different models (teacher,
judge, student) in one Model Forge build.

**What a future sprint should do:** extract a shared
`queuellm_runtime_factory(model_path, **kw)` (thread-pinning + KV-budget
construction logic only, no env-var-keyed singleton state) that both
`AeroLLMBackend.__init__` and `QueueLLMProvider.__init__` call into, so
the "unsendable handle, one pinned worker thread" invariant has one
implementation instead of two that could drift.

---

## Model Forge real-runtime wiring (umbrella: MLX training cycle, teacher select, logprob probe, residency, judge, executable checks, hashes, provenance, Gate B preconditions)

**Filed by:** builder session, sprints/2026-09-23-nucleus-sprint-1
(BUILD_LOG.md deviation 8, the MLX training cycle, commit 18), expanded
by REVIEW.md rounds 1–3. It is ARCHITECTURE.md §9 "Added" items 9 and 10.
**Refreshed 2026-09-23 by QA** (REVIEW.md round 3, ASK A10 / R3-A10):
stale lines were dropped, round-3 tickets were added, and each open item
carries its QA test reference from TEST_REPORT.md where one exists.

**Status as of the refresh.** Gate A (stub pipeline) is proven. Every
item below is required before Gate B / item 10 unless marked otherwise.
While B7 stands, `build.run()` refuses any non-stub build up front, so
none of these gaps can produce a signed real card today. That is the
only reason they are not merge-blocking.

### Resolved since the original filing (removed from the list)

- `tokenizer_parity` is now called from `certify.py` whenever both the
  student and a concretely named teacher resolve. It defaults to `False`
  with a reason for `teacher: auto`.
- `pipeline_hash()` is now called from `certify.py`.
- `training_hash` is a real content hash of the fuse output dir.
- The LC judge is wired into PC for the stub path, with the judge ≠
  teacher/student-base identity check before generation.

### Still unwired for a real (non-stub) build

- **Teacher auto-select.** `build.py` never calls
  `models.select_teacher()`. `PA`/`PA2` resolve
  `context.get("teacher_name", "")`, which is never written.
- **Logprob capability probe.** `providers/queuellm.py`'s
  `probe_logprobs_capability` is never called outside its own tests.
- **MLX training cycle.** Detailed in the subsection below.
- **Residency sampler.** The `residency.py` classifier is real, but no
  sampler runs during a build, and `certify.py` hardcodes
  `residency_status="unmeasured"`. See the decision item below: today
  `unmeasured` does not block any decision.
- **Real judge path.** `_score_open_lc` returns `not_run` when not stub.
  Also: `fused_student_identity` is not passed to
  `assert_judge_identity_distinct`.
- **Executable checks.** No patch-generation task exists, so
  `patch_applies`/`checkpatch_clean` are always `not_run`, and
  `composite/v1-open` is auto-selected (capped at COMPATIBLE, §4.9).
  Retire `v1-open` once patch generation exists. Also fix the `not_run`
  reason text (round-2 **A7**): today it reads "not available in this
  generic certify path"; it should say "no patch-generation task in
  sprint 1; see BACKLOG".
- **Open eval on cert items.** The LC judge runs on the 10 eyeball
  prompts only. Move it onto cert items before a `patch_explanation`
  entry is published (round-2 A10 list).
- **Runtime provenance.** `runtime_names.runtime_provenance()` is never
  called. It also hashes `aerollm_api/__init__.py` instead of the
  extension `.so`, so `source` always reads `local-build` (round 1).
- **`teacher_hash`.** It is still `best_effort_identity` (a cheap
  identity or `unresolved:<name>`). Wire `models.content_hash()`.

### Hash and yardstick precision (round-2 A4/A5)

- **A4, `pipeline_hash`:** `training_hyperparams={"target":
  fidelity_target}` is not a training hyperparameter. Record LoRA rank,
  lr, cycles, and stop rule. `distill_params` lacks `renorm` and teacher
  decoding.
- **A4, `training_hash`:** it omits the adapter. `_dir_content_hash`
  reads every file fully into memory; switch to the streaming, cached
  `models.content_hash` before real fused weights exist.
- **A5:** the `decoding` recorded in `eval_hash` is `Decoding()` at
  certify time, not what the phases actually used. Record it in the
  phase outputs and hash that. The existing decoding test perturbs only
  the recorded side.
- **Eyeball bytes read at certify time** (round-3 INFO). They are
  hashed at certify, but PC judged them at PC time, so an edit in
  between makes `eval_hash` describe prompts PC never judged. Hash them
  into `metrics.json` at PC. QA pins the current behaviour:
  `test_eval_hash_follows_eyeball_file_edited_between_pc_and_certify`
  (xfail).
- `decision_rule_id` stays `decision_rule/v1` even though `decide()`
  gained the v1-open cap. That is acceptable because the cap keys on the
  hashed `composite_formula_id`; say so in the §4.9 text.

### Round-3 tickets

- **R3-A3, LC estimator degenerate cases** (§9 item 10).
  - `open_lc_judge.score` returns **0.5** whenever Δlen has zero
    variance: all equal lengths, or a constant delta, including 10/10
    wins. The 2×2 Hessian is singular on iteration 1.
  - It returns **1.0** under quasi-separation at n = 10.
  - Fix: fall back to the intercept-only fit (= raw win rate) when
    `std(Δlen) == 0`, and add Firth/ridge regularisation or an explicit
    `unreliable` flag under separation.
  - QA pins all four probe cases as strict xfails in
    `tests/nucleus/test_qa_round3.py` (`test_lc_*_degenerate_*`).
- **R3-A4, preflight's protected-Buddy source mismatch** (§9 item 10).
  - `runtime_names.buddy_deep_model_env_value()` prefers
    `QUEUELLM_MODEL`, but `router/backends.py`'s `AeroLLMBackend` reads
    only `AEROLLM_MODEL`.
  - With `QUEUELLM_MODEL=<other>` and `AEROLLM_MODEL=<Buddy>`, preflight
    advises dropping Buddy's actual model.
  - With both unset, the backend default `Qwen2.5-7B-Instruct-4bit`
    (also the `ai-engineer` judge target) is unprotected.
  - Both are advisory text only (`nucleus plan` "WOULD REFUSE — Drop:
    …"); nothing is evicted.
  - Fix: protect both env values, plus the backend default when the
    configured tier's deep backend is live.
  - Also: `PreflightRefusal.__init__` still asserts the invariant on
    display names against raw env strings. Check it by identity or
    remove it.
  - QA strict xfails: `test_preflight_protects_aerollm_model_when_queuellm_model_differs`,
    `test_preflight_protects_backend_default_when_env_unset`,
    `test_plan_output_never_advises_dropping_buddy_under_env_mismatch`.
- **R3-A5, stub-laundering residuals.**
  - Certify's stamp cross-check `continue`s past a missing
    `phase_output/<phase>.json`. With `context.json` forged to
    `stub: false` and every stamp deleted except a forged `fuse.json`,
    the card is signed with the lab key and ledgered.
  - Fix: refuse any missing `_WORKER_PHASES` stamp, and refuse
    `stub: false` outright while B7 stands.
  - Variant (b), all stamps forged, is the key-owner-can-sign-anything
    case, not a key boundary, but the B7 refusal closes it too.
  - QA strict xfails: `test_certify_refuses_when_phase_stamps_deleted`,
    `test_certify_refuses_stub_false_while_b7_stands`.
- **`run_certify` length.** 428 lines after three loops (§9 item 10).
  Extract `_eval_hash_inputs`, `_assemble_card`, `_provenance_hashes`.

### Decision and evaluation honesty

- **`residency: unmeasured` permits CERTIFIED.** `decide()` caps only on
  `violated`. Until the sampler runs, a non-v1-open card reaches
  CERTIFIED with residency never measured. Decide whether `unmeasured`
  caps at COMPATIBLE. QA pins current behaviour in
  `test_decide_unmeasured_residency_does_not_cap`.
- **Spike harness has no real provider** (round 1). `spike.py`'s real
  path refuses, so the Gate B harness can't run on the M5 as-is. B3
  "passes" via `classify([])` = `unmeasured`. B3 must never read "pass"
  when residency was unmeasured on a real run.
- **Contamination scope** (round 1):
  - `certify.py` feeds only raw train corpus items; §4.9 requires
    prompts + teacher outputs (`extract/*.npz` and teacher text).
  - `contamination.py` holds every train doc's n-gram set in memory:
    O(train), not O(cert), which misses the "1 M lines < 1 GB" target.
  - Boundary: QA added `test_contamination_exactly_one_percent_blocks`
    (8/800 blocks, as designed).
  - Dates are compared as strings, so a timestamped date on the cutoff
    day counts as a leak. Strict xfail:
    `test_contamination_timestamp_on_cutoff_day_is_not_a_leak`.

### Docs and UX (not Gate-B-blocking)

- **A9:** non-fast `verify` can never exit 0 while `chain` is
  `not_checked`, including for a trusted, untampered card. Document
  this in `docs/nucleus.md` and print a one-line explanation under
  `chain: not_checked`. Give the `tampered` badge a style in
  `forge.html`. QA pins the exit code in
  `test_cli_verify_non_fast_exits_3_even_when_everything_checkable_matches`.
- **`--new-cert-version`** is undocumented in `docs/nucleus.md`, and
  there is no preflight "cert set present" row, so a first build fails
  at PA2, after Phase A.
- **`/forge` on minimalist:** without `cryptography`, every badge reads
  `invalid`. Render a neutral `unchecked` badge instead.
- **`seal.py`:**
  - The key file's owner is not checked (§6 #35 says "0600, owner").
  - A malformed `public_key_hex` raises outside the `try`, so it
    becomes exit 1 "internal error" instead of `signature: invalid`.
    QA narrowed this: a malformed `signature_hex` is already handled.
    Strict xfail: `test_malformed_public_key_hex_reports_invalid_exit_3`.
- **Round-2 A6:** remove the false "score IDENTICALLY" comments in
  `tests/nucleus/test_certify.py`. The fused and base stubs differ;
  KNOWN_ISSUE there is fused 0.0625 < base 0.4167 mean F1.
- **`baselines.base_student."closed.mean_f1"`** is written unrounded,
  while every other card float has 6 dp. This is cosmetic (round-3 INFO).

### Found by QA (2026-09-23, TEST_REPORT.md), all LOW

- **F-QA-3, `$`-anchored validators accept a trailing newline.**
  - Affected: `paths._BUILD_ID_RE`/`_SHARD_RE`/`_SEMVER_RE`,
    `domain._SLUG_RE`, and `forge_api`'s copies. All use `re.match(r"^…$")`.
  - No traversal is possible, but newline-bearing dir names can be minted.
  - Fix: use `re.fullmatch` or `\Z`.
  - Strict xfail: `test_validators_reject_trailing_newline`.
- **F-QA-4, `build-report.md` is not covered by the seal.** `/forge`
  renders it under the card's badge, so a hand-edited report still
  shows `trusted`. Hash it into the card (or gate_results), or label it
  "unsigned" in the viewer. Pinned by
  `test_edited_build_report_is_not_covered_by_the_seal`.
- **F-QA-5, `nucleus verify` never reads `seal.json`.** It checks only
  the card's embedded `signed:` block, so a corrupted `seal.json` (the
  file `qkz isotope verify` reads) goes unnoticed. Compare the two, or
  verify both. Pinned by
  `test_nucleus_verify_reads_the_card_seal_not_seal_json`.
- **F-QA-6, `verify <shard>@<ver>` skips shard/semver validation**, so
  `../../x@y` resolves outside FORGE_ROOT. It's read-only and
  operator-supplied today, but must be fixed before the deferred MCP
  tools pass model-chosen targets. Strict xfail:
  `test_verify_shard_at_version_rejects_traversal`.
- **F-QA-7, failure-mode grace.** Both cases fail closed with no card,
  but neither names the fix the way a refusal would:
  - `certify` on a well-formed but unknown build id prints
    `internal error: [Errno 2] … context.json` with exit 1, where
    `status` gives a plain "no such build" with exit 3.
  - A missing `eval/metrics.json` likewise exits 1.

  Pinned by `test_certify_unknown_but_well_formed_build_id_fails_without_traceback`
  and `test_certify_missing_metrics_json_fails_closed_without_a_card`.

### What a future sprint should do

Wire the items above into `build.py`'s real-mode phase bodies and
`certify.py`'s card assembly, in this order:

1. Teacher auto-select, which unblocks a real Phase A.
2. The logprob probe as a preflight row.
3. The MLX training cycle (below).
4. Residency sampling during PB/PC.
5. The real judge and the LC estimator fix (R3-A3).
6. Patch generation and executable checks, then retire v1-open.
7. The A4/A5 hash precision fixes and runtime provenance.
8. Close R3-A4 and R3-A5 before B7 is lifted.

Verify each piece on the M5 alongside the `requires_mlx` markers. Flip
the corresponding QA xfails to plain tests as each item lands, since
they are strict and will fail loudly when fixed.

---

### The MLX training-cycle stub, specifically

`train/mlx_kd.py` (commit 17) implements the per-step MLX loss/grad
computation (`kd_train_step`) and model loading
(`load_student_for_training`), matching `train/kd_loss.py`'s numpy
reference.

`build.py`'s `_phase_train` wires `arbitrage.run()` to a real trainer
only for the stub path (`providers.stub.StubTrainer`). The real branch,
`_mlx_train_cycle_fn`, always refuses with a clear message. That was a
deliberate scope decision (Gate A needs only the stub path), not an
oversight.

**What a future sprint needs to do:** complete `_mlx_train_cycle_fn`:

1. Read train shards from `run_dir/extract/*.npz` in batches.
2. Call `train.mlx_kd.load_student_for_training` once per build, not
   once per cycle.
3. Run `kd_train_step` plus an `mlx.optimizers.Adam` (or similar) step
   per batch.
4. Checkpoint the adapter each cycle.
5. Run a lightweight MLX-served, dev-only proxy eval (ARCHITECTURE.md
   §3, `arbitrage.dev_eval_runtime: mlx`) to produce a real
   `dev_proxy_composite`.

Required before Gate B / item 10. Verify on the M5 alongside the
`requires_mlx` markers.

---

## `tests/nucleus` combined with the full root test suite in one pytest process is order-dependent

**Filed by:** builder session, `sprints/2026-09-23-nucleus-sprint-1/BUILD_LOG.md` "Review loop 4 (F3)",
2026-09-24. Originally reported as TEST_REPORT.md finding F3 (round 1, `90fa766d`); this entry carries the
follow-up root-cause evidence and the fallback taken (`ARCHITECTURE.md` §7.2).

**The symptom.** Running `pytest tests -q` (the whole repo, ~350 root `tests/test_*.py` files plus
`tests/dbspec tests/eval tests/nucleus tests/portal tests/registry tests/router tests/setup_ladder`, one
process) fails 18 tests that pass in isolation and pass when run alone: `test_r1_r3_chat_models.py` ×4,
`test_aerollm_model_ready.py` ×3, `test_deep_default_and_tier.py` ×2, `test_model_ux_phase0_warmth_probe.py`
×2, `test_qa_model_ux_memory_and_eject_fidelity.py` ×2, `test_qa_provider_dropdown_paranoid.py` ×2,
`test_b1_cloud_gallery_contract.py` ×1, `test_runtime_profile_api.py::test_post_emits_activity_event` ×1,
plus `test_cli_qa_edge.py::test_q1_restart_…` in one of two paired runs. They pass when the same list runs
without `tests/nucleus` present, and `tests/nucleus` + all 18 victim files together (582 items) also pass —
the trigger needs `tests/nucleus` **and** the full ~350-file root prefix at the same time.

**What this loop confirmed, precisely (evidence a future session can start from):**

1. **The actual exception**, captured by wrapping `arail.portal.app._get_primary_router` with a scratch
   pytest plugin and running the exact failing ordering once: `ModelRouter.__init__` picks the `mlx` backend
   (Apple Silicon auto-detect) and `AeroLLMBackend.__init__`-equivalent MLX loader calls
   `os.getenv("MODEL_NAME", "mlx-community/Qwen2.5-3B-Instruct-4bit")`, which returns the live string
   `"ai-engineer:latest"` — an Ollama tag, not a HuggingFace repo id — so `mlx_lm.utils._download` raises
   `HFValidationError: Repo id must use alphanumeric chars, '-', '_' or '.' ...`. `api_chat_models`'s
   `except Exception` fallback then returns a 3-key payload, and every victim test's assertion on the missing
   keys (`deep`, `gallery`, `optional_backends`, ...) is what actually fails.
2. **`tests/nucleus` does not do this.** `grep -rn "arail.portal\|arail.registry\|arail.router" src/arail/nucleus
   tests/nucleus` → zero hits (one unrelated docstring mention), and neither `arail.nucleus` nor
   `tests/nucleus` sets `MODEL_NAME`/`MODEL_BACKEND`/`AEROLLM_MODEL` anywhere (grep confirmed). A
   `pytest_runtest_setup` hookwrapper plugin that snapshots `MODEL_NAME`/`MODEL_BACKEND`/`AEROLLM_MODEL`/
   `QUEUELLM_MODEL`/`ARAIL_MODELS_DIR`/`ARAIL_DATA_DIR` **before each test's own fixtures run** (i.e., only a
   real leak from the *previous* test would show up) found **zero** leaks anywhere across a full
   `tests/nucleus`-only run (443 passed, 4 skipped, 14 xfailed).
3. **The two real, non-monkeypatch writers of `MODEL_NAME`/`AEROLLM_MODEL` are both outside `arail.nucleus`,
   in `arail.model_defaults.apply()` (`src/arail/model_defaults.py:76,82,85`) and
   `arail.portal.app._export_registry_env()` (`src/arail/portal/app.py:6899,6903`, called from the FastAPI
   startup handler, i.e. on every `TestClient(app)` lifespan start) — both are **intentional, documented bare
   `os.environ[...] =` writes that bypass `monkeypatch`** ("`apply()` writes MODEL_NAME/AEROLLM_MODEL straight
   to os.environ — by design... monkeypatch's own teardown can't undo it", `tests/test_model_defaults.py`'s
   own `_clean_env` docstring, which documents this exact failure signature happening once before, fixed by a
   restore-by-hand fixture in that one file only). `_export_registry_env()` stamps `MODEL_NAME` from the
   process-lifetime `arail.registry` singleton's tier0 entry — if that singleton is ever left holding
   `model_id="ai-engineer:latest"`/`backend="ollama_native"` (the fixture default several `tests/registry/*`
   tests set up) at the moment some *other* test's `TestClient(app)` triggers a fresh startup event, the next
   `MODEL_NAME` env write is unconditional and untracked by that test's own `monkeypatch`.
4. **Given (2) and (3), the likely mechanism is not a leak owned by `tests/nucleus`.** It is a pre-existing
   test-isolation gap in `arail.portal.app`/`arail.model_defaults`/`arail.registry`'s bare-`os.environ`/
   process-singleton pattern, which `tests/nucleus`'s ~40 real-subprocess-spawning tests only *expose* by
   shifting wall-clock/thread/GC scheduling enough for the race to land badly — matching TEST_REPORT.md F3's
   own characterization ("a resource-class interaction... not a state leak I can attribute to a specific line
   in `tests/nucleus`").

**Why not fixed this session.** The actual fix belongs in `arail.portal.app`/`arail.registry`/
`arail.model_defaults` (restore-by-hand cleanup around every bare `os.environ` write and/or a reliable
per-test registry-singleton reset, mirroring `tests/test_model_defaults.py`'s own `_clean_env` fixture) — files
outside this sprint's scope (`sprints/2026-09-23-nucleus-sprint-1/BUILD_LOG.md`'s plan). Landing that fix here
would be scope drift into a pre-existing, cross-cutting test-hygiene defect that predates and is independent of
Model Forge.

**Fallback landed instead:** `ARCHITECTURE.md` §7.2 documents that `tests/nucleus` must always run as its own
pytest invocation (which `.github/workflows/nucleus-tests.yml` already does — there is no CI job anywhere that
runs the combined full suite as one process) and that `pytest tests -q` is a local diagnostic only, not a merge
gate.

**What a future sprint should do:** reproduce step 1's failing ordering with the scratch diagnostic plugin
above (`_get_primary_router` wrapped to print the real exception) and step 3's leads; add a `monkeypatch`-safe
or restore-by-hand-cleaned wrapper around `arail.model_defaults.apply()` and
`arail.portal.app._export_registry_env()`'s env writes, and/or a `reset_registry()` autouse fixture at the
root `tests/conftest.py` level (not just `tests/registry/`), so the registry singleton can never survive
between tests regardless of which file touches it.

**QA round 2 correction (2026-09-24, TEST_REPORT.md "Round 2"). Point 4 above is wrong: there *is* a
nucleus-owned trigger. It is a module, not an env var.** Step 2's snapshot covered env vars only. A
`sys.modules` snapshot finds it:

- **Nucleus imports `mlx_lm` in-process.** In the failing ordering, `mlx_lm` enters `sys.modules` during
  `tests/nucleus/test_build_phases.py::test_build_run_end_to_end`. `build.run()` →
  `preflight.run_preflight()`'s default capability probes → `preflight._probe_mlx_lm_version()` does a real
  `import mlx_lm`, and it stays imported for the rest of the process. In the non-nucleus ordering, `mlx_lm`
  is **not** in `sys.modules` when the first victim starts.
- **The `MODEL_NAME` leak is not the differentiator.** The stray `MODEL_NAME="ai-engineer:latest"` write
  happens **identically in both orderings**, after
  `tests/test_aerollm_compute_source.py::test_select_aerollm_allowed_airgapped_when_built`.
  `tests/test_models_boot_endpoint.py` resets it to `llama-ai-eng` before `test_r1_r3_chat_models.py` runs, so
  at the r1_r3 victims `MODEL_NAME` is `llama-ai-eng` in both orderings.
- **Decisive experiment.** Take the non-nucleus prefix (which passes) plus the victim file:
  - put a no-op test first → **0/4** r1_r3 victims fail;
  - put a single test that only calls `arail.nucleus.preflight._probe_mlx_lm_version()` first → **4/4** fail.

So the nucleus-side condition is the preloaded `mlx_lm`, not scheduling or GC.

**Mechanism:**

1. With `mlx_lm` already in `sys.modules`, `router.core._is_importable("mlx_lm")` is a no-op success.
2. `ModelRouter._auto_detect()` then returns `mlx`.
3. The MLX backend is constructed from whatever `MODEL_NAME` holds (an Ollama tag either way) and raises.
4. `api_chat_models` falls back to its 3-key payload.

**Still undetermined:** why a *fresh* `import mlx_lm` at that point in the non-nucleus ordering does not lead
to the same outcome. Most likely something in the root prefix makes the fresh import fail, or caches an
earlier router. Either way it is outside nucleus.

**Pinned by** `tests/nucleus/test_qa_round3.py::test_mlx_lm_version_probe_does_not_import_mlx_lm_into_the_process`
(strict xfail; skipped where `mlx_lm` is absent, e.g. CI's ubuntu runner).

**Two fixes, either sufficient for the nucleus half:**

- **(a) production:** probe the version without importing: `importlib.util.find_spec("mlx_lm")` plus
  `importlib.metadata.version("mlx_lm")`. This is also cheaper for `nucleus plan` on minimalist, since a real
  `import mlx_lm` costs ~1.5 s and initialises Metal.
- **(b) tests:** have `build.run` tests pass `capability_probes` or monkeypatch the probe.

The fallback in §7.2 remains valid for CI: CI runs `tests/nucleus` alone, on ubuntu, where `_auto_detect`
never picks `mlx`.

---

## Buddy always-on (S1): tech debt D1 to D14

**Filed by:** `sprints/2026-10-20-buddy-always-on/` (ARCHITECTURE.md §10, filed at build step A9).
Fourteen deliberate deferrals the design accepted knowingly. Each row names the trigger that pays it down.

| # | Debt | Trigger that pays it down |
|---|---|---|
| D1 | **No OS boundary.** Buddy runs as the operator. S1 limits what the model can do, not what Buddy's own code can do. | The first tool that runs a command or writes outside Buddy's home: a container sprint. |
| D2 | **Two hold flags** (Buddy's `<home>/state/hold.json` and ARAIL's `halt.json`); resume needs two desk actions. | S2's paperagents `arail-agent` runtime with `haltPath`, or one desk "resume Buddy and lab" control. |
| D3 | **Unauthenticated portal routes** stay reachable by any local process, including a compromised Buddy. The edge is the portal's first per-request credential and closes none of that. | Any Buddy tool, or the container, or the portal-auth sprint, whichever comes first. |
| D4 | **Fast-changing upstream seam.** Patches to nanobot plus a seam lock over the files Buddy depends on; every upstream release needs a review. | Disconfirming #5 (a rebase takes more than a day): re-evaluate the base. Upstream PRs shrink the patch set. |
| D5 | **Private-method overrides** in `BuddyTelegramChannel`. | Upstream accepts a channel intake hook. |
| D6 | **Turn metadata rides in a system-message header**, because nanobot's provider has no per-request metadata. | Upstream per-request headers or `extra_body`. |
| D7 | **The edge flattens the conversation into one user prompt**; ARAIL's Ollama backend ignores `messages` and `temperature`. **Paid for the system message only (review round 1, R1-4c, 2026-10-20):** `OllamaNativeBackend` takes `system_as_message`, which the edge sets, so Buddy's persona is the model's `system` message and the Modelfile's own `SYSTEM` is no longer substituted (about 50 prompt tokens). History roles are still `### <role>` blocks in one user message, and `temperature` is still the Modelfile's 0.7. | An ARAIL backend task to send real chat messages and options. |
| D8 | **Two Buddy loops** (the desk `BuddyAgent` and the phone) in one lane. | Disconfirming #6, or S2's "desk as a channel". |
| D9 | **`agent_trace` v2**; 3D.EVAL reads v1 by name. | 3D.EVAL sprint 2: its adapter accepts v1 and v2. (Notice to 3D.EVAL is relayed by the orchestrator, not made from this repo.) |
| D10 | **ARAIL's own `halt.json` fails open when corrupt**; only the Buddy edge compensates (`scheduler.halt_load_failed()`). | The next ARAIL hardening sprint. |
| D11 | **`api.telegram.org` on the shared consent allowlist**; other ARAIL agents could auto-approve fetches there. | Per-agent consent scoping. |
| D12 | **launchd logs in `~/.nanobot/logs/`** (nanobot's installer hard-codes the path). | Upstream log-path option, or Buddy's own plist writer. |
| D13 | **Lanes `recent` is 50 records inside a 500-record ring.** Long sessions evict. | The W5-driven lanes rewrite. |
| D14 | **Sleep detection relies on macOS clock semantics.** | Linux becomes a tested platform. |

**Added during the build (BUILD_LOG.md "Architect feedback required"):**

| # | Debt | Trigger |
|---|---|---|
| D15 | **Closed 2026-10-20.** The turn header could not be written by a `before_iteration` hook at nanobot v0.3.5 (the runner sends the compaction state's accepted copy of the system message). ARCHITECTURE Addendum A section A1 resolved it with no nanobot patch: `install()` (R8) wraps `agent.context.build_system_prompt` and `agent._build_transcript_input` on the live agent. | Closed by Addendum A section A1; proved by U-HDR-03 to 07 in qukaizen-buddy. |
| D16 | **Buddy's `link.json` is a second cross-repo file shape** (`qukaizen-buddy.link/v1`), written by ARAIL and read by Buddy, outside the contract. | Move it into the contract the next time the contract version changes. |
| D17 | **Admission-level refusals are coalesced** to one `edge_refused` event per code per 5 s, so a flood cannot flush the trace ring; the count is in `attrs`. | Per-caller rate limiting once the portal has real auth (D3). |
| D18 | **The vendored contract is not declared as package data.** `pyproject.toml` is a frozen path of the QueueLLM rename sprint (`tests/test_queuellm_rename_frozen_surface.py`), so the `arail.buddy_host` JSON files are not listed there. ARAIL runs from a checkout (`pip install -e .`), where they are present; a built wheel would lack them and the portal would then start without the edge (it fails closed). | The first time ARAIL ships a wheel: add `"arail.buddy_host" = ["contract/*.json", "contract/conformance/*.json"]` to `[tool.setuptools.package-data]` and update that test's frozen list in the same change. |

**Added by ARCHITECTURE Addendum A (2026-10-20), filed at the resumed build:**

| # | Debt | Trigger that pays it down |
|---|---|---|
| D4 (grows) | **Sixteen seam-locked nanobot files** (was ten), two instance-level wraps, one of them on a private method (`AgentLoop._build_transcript_input`), and four more private overrides in the channel. | Unchanged, plus the two upstream-PR candidates in qukaizen-buddy's `UPSTREAM.md` (a per-request system-prompt provider; a caller-owned history window). |
| D6 (same kind) | **The header still rides in the system message**; a wrapped `build_system_prompt` now composes it. | Upstream per-request metadata, or a system-prompt provider. |
| D23 | **Three upstream WebUI gateway smoke tests are deselected under P0** (`tests/webui/test_gateway_webui_smoke.py`): P0 makes `python -m nanobot` Buddy-only and the tests spawn it. Coverage of nanobot's WebUI gateway path stays upstream's, not Buddy's. | Any sprint that enables the WebUI, the websocket channel or a second channel in Buddy (P0 then gets a narrower, tested form); and every pin move, where `UPSTREAM.md` records that the three passed at the bare new tag before P0 is re-applied. |
| D24 | **`contextWindowTokens` is a switch, not a context size.** Buddy's nanobot is configured with 200,000 so that its model-calling compaction can never start; the edge's 24,000-character cap is the only real prompt limit, and the history window is sized to it. | ARAIL reports the brain's context size in the handshake; both limits are then derived from it. |
| D25 | **nanobot's session store keeps every message until `/new`**; only replay is windowed (at most 8 messages and the character budget). | A retention policy in S2, or a session-size alarm. |
| D26 | **The edge reports `finish_reason: stop` for token-capped answers**, a deviation from OpenAI: nanobot reads `length` as "continue" and calls again on a prompt it wrote (`runner.py:631-655`). A capped answer stays visible as `tokens_out == max_tokens`, and Buddy's parser turns truncated JSON into an abstain. | nanobot makes length recovery configurable. |
| D27 | **Trace lines carry no hash**; only the approvals ledger does, so "a ledger line with a hash" (the harness page) holds for the action but not for turns. | Adopting the harness Loop module, or 3D.EVAL treating lanes as evidence. |

**Found by the first run against a real server (I1, 2026-10-20):**

| # | Debt | Trigger |
|---|---|---|
| D28 | **A lab that has not been onboarded answers every `/api` route, the edge's included, with `401 lab_not_onboarded`**, a body that is not a contract error, so Buddy cannot tell it from an unreachable lab and reports "The lab is not reachable". The TestClient tests never see it. It is correct (an un-onboarded lab is not usable) but unhelpful. | An `edge` error code for it in the next contract version, or an exemption of `/api/host/v1/` from the onboarding gate (a decision for the portal's owner). |

**Found by the architect's review, round 1 (2026-10-20); the Buddy-side rows are D33 to D40 in `qukaizen-buddy/buddy/docs/DEBT.md`:**

| # | Debt | Trigger that pays it down |
|---|---|---|
| D29 | **Retrieval is lexical** (Buddy's `world.py`); on the 20 dev questions the right card ranks first for 12, which is what bounds template mode. Filed in Buddy's DEBT.md; named here because the fix may be an edge route (embeddings), which is a contract change and so ARAIL's. | An embedding ranking, or the World authors' `aka` fields; scheduled with disconfirming #2's bake-off, not after it. |
| D30 | **A model-using run varies by about two cases** because `temperature` is ignored (D7 above): `llama-ai-eng` answers at its Modelfile's 0.7. QA runs each mode at least twice. | The backend forwards options. |
| D34 | **The contract's `gate_change` reasons have no "poller died".** Buddy closes its gate without a record. | The next contract version; re-vendor here with equal sha256. |
| D35 | **The launchd log holds phone text, Telegram ids and usernames** (Buddy's `~/.nanobot/logs/`). The operator decides before S2 adds people. | See Buddy's DEBT.md. |
| D36 | **Buddy's exec guard misses `_posixsubprocess.fork_exec`; `ctypes` bypasses its socket guard.** Not ARAIL's, but it is the layer under G1/G9 on the Mac. | Buddy's container sprint (D1). |
| D41 | **The vendored contract's `PROVENANCE.json` names a Buddy commit that exists only on the builder's Mac** until `qukaizen/buddy-always-on` is pushed (review finding 7). Re-run `scripts/sync-buddy-contract.py --check` against the pushed ref. | **Before the ARAIL PR merges:** push the Buddy branch (or merge it) and re-check. Not done in build round 2: the instruction was to push nothing. |

---

## D-S4-1: the model's shell can read the portal credentials

**Filed by:** `sprints/2026-10-25-buddy-s4-gateway-in-box/REVIEW.md` (ASK), after portal auth landed.

opencode's model drives a shell that runs as the lab user. `lab/data/portal.token`, `portal.shim-token`
and `.env` are 0600, which stops other users, not that shell. So Addendum A's "no portal credential in the
model's reach" is true of what the lab *hands* opencode (only the `arl1s_` shim token), not of what the
shell can *read*. Not a regression (the shell could always read `ARAIL_PASSWORD`).

**Pay it by:** an OS-level boundary for the model shell: a separate user or a container with only the
files it needs, the pattern Buddy's box uses (Buddy S3/S5).
**Trigger:** opencode enabled on a shared or family machine outside the owner's own account, or any
change that widens the shell's reach (new tools, network). Documented for users in `docs/PRIVACY.md`.

---

## QA-S4-2: the edge can co-bind next to a wildcard listener on its port

**Filed by:** `sprints/2026-10-25-buddy-s4-gateway-in-box/TEST_REPORT.md` (low).

`EdgeListener.start` sets `SO_REUSEADDR`. On macOS/BSD that lets it bind `127.0.0.1:P` while another process holds
`0.0.0.0:P`, and it reports `listening`, not `port_in_use`. Loopback traffic goes to the edge, so Buddy is not misrouted
today; the LAN address of the Mac reaches the other process. **Not a one-line fix:** dropping `SO_REUSEADDR` makes a
launchd restart fail to rebind for about 60 s (TIME_WAIT), which would turn a normal restart into "edge off".
**Pay it by:** a pre-flight `connect()` to `127.0.0.1:P` before binding (a listener that answers means port in use) or
binding without REUSEADDR and retrying for 5 s. **Trigger:** S5 (the box dials this port, so a squatter matters), or any
report of a second service on 8089. Pinned by a strict xfail in `tests/test_s4_qa_paranoid.py`.

## S5: the edge has no server identity

**Filed by:** TEST_REPORT.md (Network I/O row). A same-user process that pre-binds `127.0.0.1:8089` before ARAIL starts
would receive Buddy's `bhc1_` credential; ARAIL logs `port_in_use` but Buddy does not authenticate the server.
**Pay it by:** a server proof in the handshake (for example the lab signs a nonce with a key only ARAIL holds, pinned in
`link.json`). **Trigger:** S5 start, because the box then routes to this port through a proxy.


---

## ARAIL deep, honest (2026-10-29): TD1 to TD12 and one find from the build

**Filed by:** `sprints/2026-10-29-arail-deep-honest/` (ARCHITECTURE.md, "Tech debt: Added"; BUILD_LOG.md for TD13).
The sprint closed five silent paths: agents that fell back without a word, a Check that erased the one failure
record, a Curator that said "All clear" and resealed after failed calls, a build script that said "QueueLLM ready"
for a binary that answers once per process, and `deep status` lines that guessed the channel. What it left open is
small, and each row has the event that should pull it.

| # | Debt | Trigger that pays it down |
|---|---|---|
| TD1 | **The verdict is keyed by binary only**, not binary + model + ring depth. A pass with one model vouches for another. | The 2026-11-19 model question, or a bug that depends on depth. |
| TD2 | **nucleus builds its own `Runtime`**, so its failures do not feed the verdict (A5). | nucleus becomes a regular deep consumer. |
| TD3 | **`explain()` has `deep_failing`, but Buddy's contract has no `/deep`.** When `/deep` reopens (D-S6-8) the contract must carry the code (S6 route, step 4). | `/deep` reopens. |
| TD4 | **One failure keeps deep failing until a probe passes (D1).** A one-off error locks deep out until `./arailctl deep probe` passes 5/5. | The operator reports a lockout after a one-off error. |
| TD5 | **`deep rebuild` still cannot build QueueLLM main.** D-S6-10 stays open but narrower: the false lines and the shadowed install are fixed, and a build is moot while main fails the probe. | A QueueLLM build passes the probe 5/5. |
| TD6 | **The old-crate source path is reachable only with a pre-rename checkout.** | Drop it in TD5's sprint. |
| TD7 | **The win harness drives the portal in process, with no lifespan** (an ASGI client on one event loop; the architecture said `TestClient`). Boot paths (boot warm, preload, the registry resolver) are covered by unit tests only. | A boot-path regression the unit tests missed. |
| TD8 | **The probe tests one ring depth:** the one the runtime profile gives when it runs. | A depth-specific failure. |
| TD9 | **A judge answer that does not parse still counts as judged** (pre-existing; the bar is "returned"). | The Curator needs "judged and understood". |
| TD10 | **`deferred_now` and the other non-failing codes are still not stamped on traces**, only `deep_failing` is. Also (re-review M3): when ARAIL closed the model (`_DeepBackendClosed`, or `CancelledError` from a queued call), `complete_preferring_deep` (`agents/deep_policy.py:343-352`) still stamps the fast call `deep_failing` and calls `report_failure`. The trace then says `deep_failing` while the verdict says untested, and the registry state stays until the next probe erases it. Give that case its own code, for example `deep_closed`. And (re-review M8): `CancelledError()` has no text, so a Chat turn cancelled by an Eject replies "Inference failed: " with no reason (`portal/app.py:8134`, and `:8259` on the streaming path). | 3D.EVAL or QA asks why an agent call ran on the fast model for another reason, or a trace says `deep_failing` after an Eject. |
| TD11 | **The World Terms notice has only a static test.** The portal has no JS harness. | A JS harness exists for any portal page. |
| TD12 | **Twenty empty grow passes remain in three Worlds' `evolution.json`**, and those bundles were resealed twenty times. They are records of what happened and changed no terms. | An operator asks for them to be cleaned, or a World's history is audited. |
| TD13 | **REPAID in the fix pass (review B2).** Four hints said "run ./arailctl deep rebuild" (`portal/app.py` three times and `portal/templates/chat.html`), a command that refuses every current QueueLLM clone. They now say `./arailctl deep install`, as do the no-checkout hint in `scripts/build-aerollm.sh` and the maximus-upgrade hint in `scripts/upgrade.sh`. | none: closed. |
| TD14 | **The source and bundle installs overwrite the site-packages `.so` in place, and a failure mid-copy is not undone** (review W2; pre-existing). (a) If the disk fills during `cp -f`, `set -e` exits and a truncated `.so` stays where `import aerollm_api` loads it, with the backup left in `$TMPDIR`. (b) A running lab has that file mapped; `cp -f` writes the same inode, and macOS can kill the lab on the next page-in of changed signed code. Fix: copy to `"$dest.tmp-$$"` in the same folder, then `mv -f` (atomic, a new inode), and restore from the backup in a trap until verification passes. | The next change to an install path in `scripts/build-aerollm.sh`. |
| TD15 | **The Curator sets its terminal state one statement before it writes the activity line** (review N1). `_run_review` and `_run_grow` in `portal/world_routes.py` set `_review_state` / `_grow_state`, then emit. A reader that sees `done` and reads the process-wide ring can miss the line: that was the source of the flake in the C3 test, and the 6d change fixed the test, not the order. Optional: emit first, then set the state. | The next change to `_run_review` or `_run_grow`, or a second reader of the activity ring after a Curator state change. |
| TD16 | **`record_probe` compares wall-clock times to decide that a failure arrived during a probe** (review N2). `deep_verdict.py` keeps a failure when `failure.last_ts` is later than the probe's `started_ts`. If the clock steps back during a probe, a failure recorded mid-probe can be cleared. Low risk. Fix: also keep the failure when its `count` grew since the probe started. | Any report of a failure cleared by a probe, or the next change to `record_probe`. |
| TD17 | **The verdict writer holds the process lock across the file write** (review N5). `deep_verdict.py` holds `_lock` across `_locked_update` (a flock wait of up to 2 s, plus an fsync), and `current()` on the portal's event loop waits behind it. Fix: do the file write outside `_lock`. | The portal stalls while a deep call fails, or the next change to the writer. |
| TD18 | **The probe handles SIGINT only** (review N6). `deep_probe.py`: SIGTERM or SIGHUP (a closed terminal) kills the supervisor, and a child stuck in a hung call, which runs in its own session, keeps a model copy until someone kills it. Fix: the same handler for all three. | An orphaned probe child seen after a closed terminal, or the next change to the probe's signal handling. |
| TD19 | **A writer killed before `os.replace` leaves `verdict.json.tmp-<pid>-<tid>`** (review N7). `_write_atomic` in `deep_verdict.py`; nothing sweeps them. Harmless: the real file is intact. | More than a handful of stale temp files in the state folder, or the next change to `_write_atomic`. |
| TD20 | **Identity comes from `module.__file__`, not from the image the loader mapped** (review N9). A fake `aerollm_api` on `PYTHONPATH` can claim the real path and record 5/5 for its sha256. Same user only, and that user can edit `verdict.json` anyway. Recorded as known. | A lab that more than one user can write to, or a check of the mapped image (`lsof`, `vmmap`). |
| TD21 | **`./arailctl status` prints "deep Qwen… (auto, warm ok)" while generation fails** (review N10). `scripts/status.sh`: literally true, the weights are warm, and not in the vision's list of surfaces. Consider adding the verdict state. | The next change to `scripts/status.sh`, or an operator who reads that line as "deep works". |
| TD22 | **The live check's fast stand-in cannot show a fast answer that is stored or labelled as deep** (review N11). W2 points the fast tier at a model that does not exist, so no fast answer is produced. Acceptable today: no agent labels its output as deep (ARCHITECTURE F3). | An agent that stores or labels its output by the model that wrote it. |
| TD23 | **`tests/conftest.py`'s bearer patch (`TestClient.send`) applies only when Starlette's TestClient is built on `httpx`** (review N12; pre-existing). A fresh venv that resolves FastAPI 0.162 and Starlette 1.10 gets a TestClient built on `httpx2`; the patch then does nothing and every request without a header gets 401. H2 and the truth-strip tests failed this way in the review's first run. | The next FastAPI or Starlette bump in the lab venv. |
| TD24 | **A native panic leaves no router trace** (re-review, item 4a). `ModelRouter.complete` (`src/arail/router/core.py:306`) records an error outcome only for `Exception`, and so does its streaming twin (`:464`). A `BaseException` such as PyO3's `PanicException` passes the chokepoint with no trace record. Fix: record an error trace for a `BaseException` too, then re-raise it; exclude `KeyboardInterrupt`, `SystemExit` and `GeneratorExit`. One-site alternative (it also closes TD25 and the Chat 500): after filing a panic, `AeroLLMBackend.complete` re-raises `RuntimeError(...) from exc`, as `_CountedRouter` does. It breaks the "same object" contract that the B7 test pins. Decide when this is pulled. | Before the first QueueLLM build that passes `./arailctl deep probe` 5/5 is installed in a lab (TD5's sprint). |
| TD25 | **A native panic in a background call kills that agent's loop with no activity line** (re-review, item 4b). `complete_preferring_deep` (`src/arail/agents/deep_policy.py:343`), the `llm_complete` hosts (`ArailHost.llm_complete` in `agents/_builtin_buddy.py`, and the debt advisor's and the consolidation analyzer's), `_dream_once` (`agents/dream_daemon.py:102`) and the loops (`agents/dream_daemon.py:158`; the debt advisor's, `agents/_builtin_debt_advisor.py:682`) catch only `Exception`. A panic ends the asyncio task, and that agent's loop, or the dream daemon, stops until the lab restarts. Fix: treat a non-`Exception` `BaseException` (same exclusions as TD24) as a failed deep call: `report_failure`, the stamp, the fast fallback. The one-site alternative in TD24 closes this too. Decide when this is pulled. | Before the first QueueLLM build that passes `./arailctl deep probe` 5/5 is installed in a lab (TD5's sprint). |

### From QA (fix pass 3): notes, pre-existing behaviours and one hygiene item, filed 2026-10-31

**Filed by:** `sprints/2026-10-29-arail-deep-honest/TEST_REPORT.md`: QA notes N1 to N9, N11 and N12 (N10 is by
design and has no row), the four pre-existing behaviours QA pinned with `xfail(strict=True)`, and QA's
suite-hygiene note. The eleven defects in the sprint's own code (QA-1 to QA-8 and QA-11 to QA-13) were fixed in the
same pass and are not debt. Grouped by area; each row has the event that should pull it. Where a test pins the
behaviour, remove its `xfail` marker with the fix: it is strict and fails the day the debt is paid.

#### Curator: World review and growth

| # | Debt | Trigger that pays it down |
|---|---|---|
| TD26 | **A partial review that found a flag never mentions it** (QA note N1). "5 of 6 terms judged ... QueueLLM failed on 1 call" says nothing about a flag the judged terms did raise; the flag is in `review.json` and on World Terms. The grammar is off too: "the 1 unjudged term have no flags, so their silence means nothing" (`world_routes._review_report`). Fix: say how many flags were raised in that sentence, and agree the verb with the count. | The next change to `_review_report`, or an operator who misses a flag in a partial review. |
| TD27 | **A review of a World with 0 terms says "Curator reviewed all 0 of 0 terms ... All clear."** (QA note N2). Vacuously true, and nothing was judged. Fix: say there was nothing to review. | The next change to `_review_report`, or the first 0-term World in a real lab. |
| TD28 | **An asyncio-cancelled review task leaves the Curator at `running`** (pre-existing; QA). `world_routes._run_review` catches `Exception`, and `CancelledError` is a `BaseException`, so `_review_state` stays `running` and every later review gets 409 `review_busy` until the lab restarts. The portal cancels these tasks only at shutdown, so the impact today is low. Pinned by `test_qa_preexisting_a_cancelled_review_task_does_not_leave_the_curator_running`. Fix: set the terminal state in a `finally`, or catch `CancelledError` and re-raise it. Related: TD15. | A change to how the portal cancels background tasks (shutdown, a Cancel button for reviews), or a `review_busy` report that a restart cleared. |
| TD29 | **A growth pass the operator cancels is still resealed, swapped and logged as an evolution** (pre-existing; QA). "+0 new terms ... (all N model calls answered)": `dac_world` breaks out of its loops on cancel without raising, so the Curator reads it as an empty pass. It is TD12's empty-pass pattern reached by Cancel instead of by failure; the review path handles cancel (F18) and grow does not. Pinned by `test_qa_preexisting_a_cancelled_grow_pass_does_not_reseal_the_world`. Fix: check the cancel flag after `dac_world` returns and skip the reseal and the swap. Related: TD12. | The next change to `_run_grow`, or a World whose `evolution.json` shows an empty pass the operator remembers cancelling. |

#### `deep status` and `deep probe`

| # | Debt | Trigger that pays it down |
|---|---|---|
| TD30 | **`deep status` hides why a wheel will not import** (QA note N3). For a wheel whose import raises it says "aerollm_api -> no native QueueLLM module is loaded" and drops the `ImportError` text, which `deep probe` shows. The base said "not installed", so this is not a regression. Fix: carry the exception text into `_P.ident_reason`. | A report of "deep status says nothing is loaded but the wheel is installed", or the next change to `identity`. |
| TD31 | **`deep probe --json` interrupted by SIGINT prints nothing** (QA note N5). Exit 130 and no object on stdout, while docs/cli.md promises one JSON object. A probe that did not run still creates `probe.lock` in the state folder (nothing is recorded in the verdict, as documented). Fix: print an `interrupted` document, as the text mode prints its line. | A script that reads `--json` and sees an empty stdout after Ctrl-C, or the work on TD18. |
| TD32 | **The holder check can name the OrbStack VM as a second copy of the model** (QA note N7). `_lsof_holders` runs `lsof -t -- <native file>` and sees the VM's pid, which holds a handle through a shared folder and cannot have the model loaded; the probe then prints "pid N (...) already has this binary loaded; if it holds the model ...". Fix: skip processes that are not Python, or word the line as a possibility. | An operator who reads that line as a real second copy, or the next change to `_lsof_holders`. |
| TD33 | **The W5 teaching text in the live check uses gate wording that cannot apply to the probe** (QA note N8). The `out_of_range` entry in `scripts/deep_honest_win.py` says "ARAIL kept calling a build it already knew was failing, so a gate did not close", but the probe has no gate and always makes 5 calls. Fix: give W5 its own out-of-range sentence. | The next change to the live check's teaching text. |
| TD34 | **Each process that ends through `os._exit` leaves a 1 KB `__KMP_REGISTERED_LIB_<pid>` file in `/tmp`** (QA note N12). The LLVM OpenMP runtime registers there; the probe child (`deep_probe.py`) and the live-check rows (`scripts/deep_honest_win.py`) end with `os._exit` on purpose, which skips its cleanup. Harmless as files; a stale registration that matches a reused pid is a known trigger of OpenMP's "Error #15 ... already initialized" abort (not verified here). Fix: unlink `/tmp/__KMP_REGISTERED_LIB_<own pid>` just before `os._exit`. | An OpenMP "Error #15" abort in a probe or a live-check row, or more than a few dozen of those files in `/tmp`. |
| TD35 | **The verdict store caps entries at 32 but not their size** (QA note N4). A 50 MB valid `verdict.json` (hostile or edited; same user only) takes 32 ms to read the first time, and each failed-call write takes 0.53 s because the whole file is rewritten under the lock; a same-process reader waits up to 94 ms (TD17). Fix: refuse to read a file past a size cap and treat it as unreadable. | A verdict file larger than a few hundred KB in a real lab, or the work on TD17. |
| TD42 | **A state folder another user owns is refused for writes but still read** (fix pass 3, QA-4's residual read path; BUILD_LOG "Choices the message left to me", point 3). The writer checks the folder with `lstat`, `O_NOFOLLOW|O_DIRECTORY` and `fstat` before it writes; `verdict.json` is read by path, because a read writes nowhere. So on a checkout that two accounts share, `deep status` shows what the other account's folder holds as this lab's verdict, while this account's own failures are kept in memory only and `deep status` says NOT SAVED. Whoever can edit that file can already say "passing" (TD20's same-user assumption), so this is a gap between the reader and the writer, not a new way out of `lab/data/deep`. Fix: read through the same checked descriptor, or say whose verdict it is. | A checkout or an `ARAIL_DEEP_STATE_DIR` shared between two accounts on one machine, or the work on TD20. |

#### `scripts/build-aerollm.sh`

| # | Debt | Trigger that pays it down |
|---|---|---|
| TD36 | **Paths go inside `python -c "...open('$dest_marker')..."`** (QA note N9; pre-existing; widened by the QA re-test of fix pass 3). A site-packages or `TMPDIR` path with an apostrophe breaks the idempotence check and the version line (it fails safe). Also, `AEROLLM_BUNDLE_FILE` pointing at a directory says "does not exist". **A third site, and a false reason:** `bundle_install` reads `MANIFEST.json` with `"$PY" -c "...open('$extract_dir/MANIFEST.json')..."`. With a `TMPDIR` that holds an apostrophe, a backslash that forms a Python escape (`\t`, `\b`, `\n`, `\x...`) or a newline, that read returns nothing and a correct bundle is refused with "aerollm_api.abi3.so does not match MANIFEST.json's recorded sha256", which is false: nothing is wrong with the bundle and the person cannot act on the reason. Nothing is installed, so it is safe, but it is not "fails safe" in the sense the first sentence implies. QA-11 (fix pass 3) moved the three digests onto stdin and did not touch this read. Pinned by three strict xfails, `test_qa_deep_honest_retest.py::test_qa_td36_a_bundle_installs_under_a_tmpdir_with_an_apostrophe_an_escape_or_a_newline[apostrophe]`, `[backslash-t (a Python escape)]` and `[newline]`; remove the markers with the fix. Fix: pass paths to python as arguments, as `build_record_commit` does, at every site, and test `-f` and `-e` apart. | The next change to the bundle path's idempotence check, its version line or its MANIFEST read, or a bundle refused with "does not match MANIFEST.json" on a machine whose `TMPDIR` has an apostrophe, a backslash or a newline. |
| TD37 | **`build-aerollm.sh update` is not exercised by any test** (QA note N11). It is a pip install from the network and the rules forbid `deep update`. Fix: a harness test with a fake pip, like the fake cargo. | The first time `update` runs against a real index, or the next change to `pip_install`. |
| TD38 | **With `HOME` unset and no `ARAIL_AEROLLM_REPO`, `set -u` stops every mode of `build-aerollm.sh`, `status` included** (pre-existing; QA). `HOME: unbound variable`, so `deep status` cannot report from a launchd or `env -i` context. Pinned by `test_qa_preexisting_deep_status_runs_without_HOME`. Fix: default the checkout path with `${HOME:-}` and report "no checkout" when it is empty. | A launchd job or CI step that runs `deep status` and fails with `HOME: unbound variable`, or the next change to the script's defaults. |
| TD39 | **`deep status` echoes `AEROLLM_INDEX_URL` verbatim, so credentials written into that URL are printed** (pre-existing; QA). A pip-style `https://user:pass@...` URL reaches the terminal and any log it is copied into. The `index:` line predates the sprint. Pinned by `test_qa_preexisting_deep_status_does_not_print_credentials_from_the_index_url`. Fix: strip the userinfo before printing. | Anyone who sets credentials in that URL, or the next change to the `index:` line of `status`. |

#### Packaging and the test suite

| # | Debt | Trigger that pays it down |
|---|---|---|
| TD40 | **`package-data` (`static/*`) does not reach `static/js/`, so a built wheel ships no JavaScript, `world-terms.js` included** (QA note N6; pre-existing). ARAIL runs from a checkout, so it is moot today. Fix: add a recursive pattern for `static/js` to `package-data`. | ARAIL is installed from a wheel anywhere. |
| TD41 | **A full test run leaves other tests' `aerollm-rt` worker threads alive** (QA's suite-hygiene note). One way, read and not traced: `tests/fakes/fake_deep_runtime.py` `FakeDeep.backend()` resets `AeroLLMBackend._shared` without closing what it held. Any test that counts threads by name is order-dependent until that closes them. | A test that counts threads by name fails only in a full run, or the next change to `FakeDeep.backend()`. |

### From the QA re-test (fix pass 4): one finding filed as debt, and four rows the builder found, filed 2026-10-31

**Filed by:** `sprints/2026-10-29-arail-deep-honest/TEST_REPORT.md`, "Re-test after fix pass 3" (QA-19, and the widening of
TD36 above), and BUILD_LOG "Fix pass 4 (after the QA re-test)" (TD44 and TD45, which the builder verified before writing
them; TD46 and TD47, which the builder measured and the orchestrator re-read in the code before filing). QA-14 to QA-18
were fixed in the same pass and are not debt. Where a test pins the behaviour, remove its `xfail`
marker with the fix: it is strict and fails the day the debt is paid.

#### `deep status` and `deep probe`

| # | Debt | Trigger that pays it down |
|---|---|---|
| TD43 | **The writer decides by a path-based read and writes through the folder's descriptor** (QA-19). `_locked_update` writes through `dir_fd` (QA-4) but reads `verdict.json` with `_read_store(use_cache=False)`, by path, and that read decides what to write. If the state folder is swapped for a link at that moment, the read sees another folder ("missing", or an error) and the writer replaces the real record with a fresh document (the count starts again) or moves a valid store aside as corrupt. Nothing is ever written into the link's target, so QA-4's promise holds; the record itself is what is lost. It takes an active adversary with write access to `lab/data`. Measured on macOS with an atomic swap loop and 8 writers for 4 s: 34 valid stores moved aside, and a count of 10 where about 9,000 failures were recorded. Fix: in `_locked_update`, read `verdict.json` through the same `dir_fd` (`os.open("verdict.json", O_RDONLY\|O_NOFOLLOW\|O_NONBLOCK, dir_fd=dir_fd)`, then an `fstat` regular-file check), so the decision and the write see one folder. It is the same fix as TD42, which is about the reader. Pinned by `test_qa_deep_honest_retest.py::test_qa19_a_folder_swapped_at_the_writers_read_does_not_cost_the_stored_record` (macOS only), now a strict xfail naming this row. | The work on TD42 (one change closes both), the work on TD20, or a report of a valid store moved aside as corrupt. |
| TD47 | **`deep status` hangs on a FIFO named `aerollm_api.build.json` or `aerollm_api.bundle.json`** (found by the builder in fix pass 4; this sprint's own read). `_read_json` (`src/arail/deep_verdict.py`) reads the two provenance records in site-packages with `Path.read_text`, which waits for a writer on a FIFO; the builder measured no return in 8 s, the same hang QA-14 closed for `verdict.json`. Only `channel()` calls it, and `channel()` is reached only from a command line (`deep status` and `python -m arail.deep_verdict channel`); nothing in the portal imports it. The precondition is write access to the lab venv's site-packages. Whoever has that can already replace the native library the process loads, so the hang is the weakest thing they can do; that is why it was filed and not fixed in a pass that already had five fixes. Fix: the QA-14 shape in `_read_json` (`lstat` for a regular file, `O_NONBLOCK`, an `fstat` check) and one test per record. | The next change to `_read_json` or `channel()`, or the work on TD20 (the same-user assumption). |

#### `arailctl`

| # | Debt | Trigger that pays it down |
|---|---|---|
| TD44 | **A mistyped `deep <op>` exits 1 through `die()`, while `docs/cli.md` gives a usage error exit 2.** `./arailctl deep bogus` prints "deep op must be one of: install \| rebuild \| update \| status \| probe" and exits 1; the exit-code table (`docs/cli.md`, the `2` row) says "Usage error". An unknown top-level verb (`./arailctl bogus`) also exits 1. Pre-existing: the same `die` arm is in `arailctl` at `62d5ebdf`, before this sprint. QA-13 (fix pass 3) kept 1 on purpose, so that moving the check ahead of the venv check did not change a code. Verified before writing this row. Fix: a `usage_error` helper that exits 2, used for an unknown op and an unknown verb, and a test for each. | The next change to `arailctl`'s verb dispatch, or a script that tells a typo from a failure by its exit code. |
| TD45 | **`arailctl logs` prints activity messages raw, so a control character in any message acts on the terminal.** The `logs` verb has five print sites that put `e['message']` on the terminal unchanged: the `--since` window, the tail, the live tail, and the same two for one component. An ESC or C1 sequence in a message can erase the line and move the cursor; `logs --since` is the form Buddy uses (`src/arail/ops/buddy_floor.py` lists `arailctl logs --since {since}`; `docs/cli.md` says "It is the form Buddy uses"). Pre-existing. QA-16 (fix pass 4) cleaned the strings this sprint puts into the activity log where they are made; every other writer of the log, and every future one, is still unprotected. Fix at the sink: pass each message through one printable-text step before it is printed (the same rule as `deep_verdict._printable`: C0, DEL and C1 become `?`). | The next change to the `logs` verb, a new writer of the activity log, or Buddy showing a log line to its operator. |

#### The model registry

| # | Debt | Trigger that pays it down |
|---|---|---|
| TD46 | **`registry.report_failure` puts the runtime's error text into the tier-1 health and the activity log as raised** (found by the builder in fix pass 4; pre-existing, not in this sprint's diff). It stores `f"{type(exc).__name__}: {str(exc)[:160]}"` in `HealthState.detail` and repeats it in the `Model '…' failed: …` activity line, so an ESC or BEL in a runtime error reaches `./arailctl logs`, which prints it raw (TD45). The builder measured it with ESC and BEL in the exception: both reached `health.detail` and the activity line. It has four callers (`agents/deep_policy.py:349`, `registry/core.py:118`, `registry/binding.py:42` and `:54`), so the Curator's reports and `explain()` are clean after QA-16 and the Agents and Chat path is not. Today's wheel says `[rms_norm] (*weight) must have the same size…`, which holds no control character; the harm needs a runtime or a dependency whose errors echo bytes it was given. `docs/cli.md` says this line is not cleaned yet. Fix: one `deep_verdict._clip(…, 160)` in `report_failure`, or the sink fix of TD45, with a test that plants ESC and BEL in the exception. | The next change to `report_failure`, the work on TD45, or a runtime that echoes input in its error text. |

#### CI

| # | Debt | Trigger that pays it down |
|---|---|---|
| TD48 | **Closed 2026-11-01.** Three CI workflows were red on main from the portal auth change (#205, 2026-10-26): `DB-Ensure CLI Drivers` failed 3 ids in `tests/test_qa_retrieval_honesty.py` (`assert 401 == 200`); `DaC Feature Tests` failed 52 ids (`{'error': 'auth_required', 'login': '/login'}`, or a login page where a World page was expected); `Blueprint Smoke`'s golden path ended after 10 minutes with `health checks timed out: HTTP Error 401: Unauthorized`. Cause: CI resolves `httpx2` and has no `httpx` module, so the test harness's `import httpx` raised, #206 turned that into a silent skip, and every portal test then reached the portal with no credential; the golden path's inline health script never sent one. Portal auth was correct throughout and is unchanged. Fix: the bearer wrapper wraps the `send` that `TestClient` inherits, a five-test canary (`tests/test_conftest_portal_bearer.py`) fails first and names the cause, and the health script presents `portal.token` to the protected checks only, with a negative control. Full account: `sprints/2026-11-01-arail-ci-auth-repair/SPRINT.md`. | Closed by arail #211; proved by the three workflows green on that PR. |
| TD49 | **CI resolves dependencies fresh while local development follows `uv.lock`, and the two have drifted a long way** (found by TD48's repair; it is why that red passed locally). On 2026-11-01 the lock pins starlette 1.3.1, fastapi 0.140.7, huggingface-hub 1.25.1 and `httpx` 0.28.1; an unpinned `pip install -e ".[dev]"` resolved starlette 1.10.0, fastapi 0.162.0, huggingface-hub 2.4.0 and `httpx2` 2.16.0, with no `httpx` module at all. The operator's venv matches the lock, so anything that depends on the drift cannot be reproduced there without rebuilding a venv the way CI does (`python3.11 -m venv .venv && .venv/bin/pip install -e ".[dev]"`). Cost: a CI-only red is invisible locally until someone does that. | The next dependency refresh (`uv lock --upgrade`, then the full suite on the refreshed set), or any new red that passes locally. Decide then whether CI should install from the lock instead of floating. |
| TD50 | **Closed 2026-11-06.** The egress guard patched `httpx` only, so `httpx2` (huggingface-hub 2.x, anthropic 2.x, openai 3.x, starlette 1.x) ran unguarded on a fresh install and the tests that pinned the guard skipped themselves. Fix: the guard patches every installed library in `arail.httpx_family.FAMILY` (`httpx2`, `httpx`) at class level, keyed by class so an alias is wrapped once, and the lab's callers use the same family list. A library that is installed but cannot be patched is no longer silent: `install_guard()` patches everything else, then raises `EgressGuardIncomplete`; the doctor fails its required check, the Model Forge worker exits with one readable line, and the portal says so in the Network Policy modal (pill, definition, gap list), the nav badge and the activity log. The portal and the agent loader still keep serving with that library open until TD56 makes the guard fail closed. The tests run per installed library with no skip, plus a sentinel that fails when neither library is installed, and `.github/workflows/egress-guard.yml` proves it in five library states, daily. Full account: `sprints/2026-11-01-arail-egress-httpx2/`. | Closed by arail #212; the proof is the five `Egress guard` legs on that PR. |
| TD51 | **Runtime half closed 2026-11-06; the test half is TD52.** `src/arail/open_notebook_seed.py` and `src/arail/doctor.py` resolve the library through `arail.httpx_family` (`httpx2` preferred, as starlette does). | Runtime closed by arail #212; tests: TD52. |
| TD52 | **Test modules import `httpx` by name, so they break where only `httpx2` is installed (TD51's test half).** Measured 2026-11-01 in a venv built as CI builds its own, on untouched main: `tests/test_host_edge.py`, `tests/test_host_edge_brain.py` and `tests/portal/test_opencode_routes.py` fail to collect (module-level `import httpx`). `tests/buddy_conformance.py:346` (`socket_edge_client`) raises `ModuleNotFoundError` in 132 of `tests/test_host_edge_conformance.py`'s cases. `tests/test_portal_login.py:235` filters the test client's request log by the logger name `httpx`, but httpx2 logs as `httpx2`, so `test_token_never_appears_in_logs_or_activity` fails on the client's own log line (the portal's redaction is not at fault). `tests/test_host_edge_brain.py` also needs `openai`, and must build its client on the library `openai` itself uses, not on `httpx_family.preferred()`. No workflow runs these files. Fix: `httpx = arail.httpx_family.preferred()` for the ASGI-transport users; filter the log on `httpx_family.FAMILY`; build the brain test's client from `openai`'s own library. Three more `import httpx` sites outside `src/arail` and `tests`: `core/knowledge-canvas/backend/app/services/llm_router.py:32` (inside `_ollama_fallback`; the portal mounts the canvas backend in-process at `portal/app.py:760-766`, and on an httpx2-only venv the fallback raises `ModuleNotFoundError: No module named 'httpx'`, run), `core/knowledge-canvas/client.py:25` (module level; not importable under its documented path `core.knowledge_canvas`, the directory is hyphenated), `scripts/deep_honest_win.py:717` (an in-process ASGI harness). None is an egress hole; the canvas's own `requirements.txt` declares `httpx>=0.27`. Fix: `try: import httpx2 as httpx` / `except ImportError: import httpx` in the canvas (no `arail` import), `arail.httpx_family.preferred()` in the script. | Any of these files added to a workflow; the next change to `tests/buddy_conformance.py` or the host edge tests; or TD49's decision. |
| TD53 | **Direct `urllib3`, `httpcore` or `httpcore2` use is outside the egress guard** (B4 of TD50's baseline). The guard sits in `requests` and the httpx family, one layer up. Verified 2026-11-01: with `LAB_MODE=airgapped`, `urllib3.PoolManager().request(...)` and `httpcore2.request(...)` to a reserved name end in `NameResolutionError` and `ConnectError`, never `EgressBlocked`. Nothing in `src/arail/` calls them directly; lancedb's `lance-namespace-urllib3-client` is installed and is a direct `urllib3` client (whether a lab path reaches it was not checked). Documented in `docs/PRIVACY.md`, the modal and `airgap.KNOWN_GAPS`; pinned by documented-gap tripwires. Fix: patch the pool layer (`urllib3.connectionpool.HTTPConnectionPool.urlopen`; `httpcore(2).ConnectionPool.handle_request` and the async pool) with the same decision. The same gap exists one layer lower, in the standard library (found by QA, run on CPython 3.10 and 3.11): `urlopen(url, context=...)` (and, before Python 3.13, `cafile=`, `capath=` and `cadefault=`) builds an opener of its own, `http.client` used directly (and `xmlrpc.client`, which is built on it) is the layer under `urllib`, and a later `urllib.request.install_opener(...)` by any library replaces the guard's opener. Each ends in the library's own error (`URLError` or `gaierror`), never `EgressBlocked`, and writes no audit line. Documented in `docs/PRIVACY.md`, `README.md`, the modal and `airgap.KNOWN_GAPS`, and pinned by `TestQaWhereTheGuardsViewEnds`; nothing in `src/arail/` does any of them, and a test scans for it. QA's prototype of the fix, a guard on `http.client.HTTPConnection.connect`, closed all four shapes; it was not built here, and when it is, the gap pins turn into guard pins. | Lab code, or a dependency running in a lab process, calls `urllib3` or `httpcore` directly for a non-local host; or a release note claims that every HTTP client is guarded. Or the next change to anything that talks to the network through the standard library. |
| TD54 | **The egress guard decides on the destination, not on a configured proxy.** Verified 2026-11-01 (airgapped, guard installed): a request to `127.0.0.1` through a proxy at a public name (`proxy=`/`proxies=` or `HTTP_PROXY`) reaches the network for the proxy with `requests` (`ProxyError`) and with `httpx2` (`ConnectError`), never `EgressBlocked`. So a request body meant for a local service can be sent to a public proxy. The reverse (a loopback proxy and a public destination) is refused. Documented and pinned (BY-4). Fix: in `GuardedHTTPAdapter.send`, check the proxy that `requests.utils.select_proxy` picks; in the httpx-family wrapper, check the transport's proxy URL (needs a supported way to read it). | A user report with `HTTP(S)_PROXY` set, or the next change to the decision functions in `egress.py`. |
| TD55 | **Hybrid mode's audit claim is not true.** `docs/PRIVACY.md` ("What hybrid mode sends") says the egress log records every outbound call with `reason: "hybrid"`. The portal's hybrid definition (`/api/airgap/status`) says it "still records all outbound calls". No code writes a `hybrid` line: in hybrid, requests and the httpx family pass calls through unrecorded. Only `allow_egress` and bootstrap scopes write `allow:` lines, and urllib's `allow_egress` path writes none. This was read from the code on 2026-11-01 (every `record_*` call site), not run. Fix: either record hybrid pass-throughs (rate-capped) or say what is recorded. | The next change to the modal, the definitions or the egress log; before any release that repeats the claim. |
| TD56 | **The egress guard does not fail closed when it is incomplete.** With a family member installed but unpatchable, the portal and the agent loader keep serving in airgapped mode with that library unguarded (REVIEW.md B1 makes the UI say so; it does not close the hole). Fix: refuse to start in airgapped mode, and refuse the toggle to airgapped, while `egress.uncovered()` names a library whose import succeeded; a readable message (no traceback) that names the library and the fix. The architect and the orchestrator recommend it; it is the operator's call, because it changes whether a lab starts. No supported version of either library reaches this state today (the guard's tests simulate it). What exists instead of failing closed: the Network Policy modal (pill, definition, gap list), the nav badge, the activity log, the doctor, `/api/system/mode` and Buddy's note on a switch back to airgapped all name the library that is open, each pinned by a test. | Before any release whose pins allow an httpx or httpx2 major that renames a transport; or the first daily leg that goes red on `EgressGuardIncomplete`. |
| TD57 | **A family member installed after `install_guard()` is unguarded until restart.** `coverage()` keeps saying `absent` and a second `install_guard()` is a no-op (run: lock venv, httpx2 made importable after the guard, `ConnectError`). Reachable through `/api/plugins/install`, which pip-installs into the running portal. Fix: a `sys.meta_path` hook, registered for the members that were absent at install time, that patches the module in its loader's `exec_module` before any importer sees it; a fresh-interpreter test. | The next change to the plugin installer or the tier switch; a plugin whose requirements pull huggingface-hub 2.x, anthropic 2.x or openai 3.x into a lock-based lab. |
| TD58 | **Lab-spawned Python subprocesses run without the guard.** `arail.skills.goal_parser._subprocess_runner` (runs the ModelRouter) and `arail.router.airllm_worker` (`airllm_worker.py:74` falls back to the hub repo id when the local model directory is missing) never call `install_guard()`. Read, not run. Fix: install the guard first thing in each, or document each as outside it. | The next change to either subprocess; any report of a download in airgapped mode. |
| TD59 | **`airgap.is_local_host` sets the process-wide default socket timeout around each DNS lookup** (`airgap.py:136-144`). The timeout does not bound `gethostbyname`, and another thread that opens a socket in that window inherits 1.5 s. Pre-existing; since TD50's fix every httpx2 request to a hostname takes this path. Fix: drop the `setdefaulttimeout` dance, or resolve with a bounded `getaddrinfo` in a worker. | The next change to `airgap.is_local_host`; any flaky socket timeout seen in the portal. |
| TD60 | **An `allow_egress` scope opened in hybrid keeps allowing after the lab flips to airgapped** (found by QA in the egress-guard sprint; pre-existing for `requests` and `urllib`, extended to `httpx2` by TD50's fix). In `egress.py`, `_check_egress_or_raise`, `GuardedHTTPAdapter.send` and `_check_httpx_url` run the allow check before `is_airgapped()` and ignore the mode, and `allow_egress` refuses only on entry. Run: open the scope in hybrid, then flip `LAB_MODE` to airgapped (what `POST /api/airgap/toggle` does); a request inside the scope passes (audit line `reason: allow:..., lab_mode: airgapped`), and so does a task created inside the scope that requests after the scope has exited. `docs/PRIVACY.md` says the change takes effect immediately. The in-tree callers are inline provider save, test and models calls, so the window is one provider call, but a task spawned inside a scope (the documented `create_task` leak) keeps it open indefinitely. Not fixed in TD50's PR on purpose: it changes a decision (not coverage) at three sites of the airgap invariant, and that PR's job is to make the guard cover the library the lab already runs on. Fix, validated by QA against that PR's tests (the 13 egress files stayed green; the wider suite was not run with it): at the three sites, `if active is not None and not is_airgapped():`, with QA's test in `sprints/2026-11-01-arail-egress-httpx2/TEST_REPORT.md` (a hybrid scope, a flip, one request inside and one from a task: both refused). | The next change to `egress.py`'s decision functions or to `allow_egress`; before any release that repeats "takes effect immediately". |
| TD61 | **FIXED (row sink only; the node-harness-in-CI part remains open).** **The Network Policy modal builds its Recent-activity rows with `innerHTML` from the audit log's `url_host` and `caller`, so a stored string acts as markup** (found by QA in the egress-guard sprint; pre-existing, security, not in that PR's diff). `src/arail/portal/static/nav.js` builds each row with `row.innerHTML = ...`. A refused `urllib.request.urlopen("http://<img src=x onerror=alert(document.cookie)>/")` stores `url_host` verbatim and the row renders as `<code><img src=x onerror=...></code>` (run, with a DOM stub under node). `requests`, `httpx` and `httpx2` percent-encode the host, so only the `urllib` path reaches it, and reaching the sink needs code in a guarded process that passes a host containing whitespace to `urllib.request`; the in-tree `urlopen` calls use fixed or loopback URLs. Script running in the portal's origin would pass the toggle's same-origin gates and could `POST /api/airgap/toggle` (reasoned, not run). Fix: build each row with `createElement` and `textContent`, as the known-gaps list next to it already does (about six lines), with a test that renders a hostile host under the node harness or pins the source. The same harness is what the badge and the pill need: in CI their incomplete-guard behaviour is pinned only by regexes over `nav.js` (the architect's R-N4), and the only behavioural run is a node DOM stub run by hand; it belongs in CI, skipped only when `node` is absent and declared in the egress legs so that the skip is red. | High priority: the next change to `nav.js`, or any change that lets a user-chosen string reach `urlopen`. |
| TD62 | **Two older paragraphs describe a two-step confirmation of the airgap toggle that was removed.** `docs/PRIVACY.md` ("Toggling LAB_MODE from the UI": "deliberately two-step ... wait 3 seconds for the confirm button to enable") and `README.md` ("Toggling LAB_MODE from the UI") still describe it; `post_airgap_toggle`'s docstring says the confirm-token two-step was removed (sprint 2026-05-14-airgap-onetap-toggle) and that the same-origin and loopback-bind gates cover what the token did. Pre-existing; found while aligning the other airgap paragraphs in TD50's PR, left alone there. Fix: say what the toggle does now (one click, the gates, the audit line). | The next change to either paragraph or to the toggle. |
| TD63 | **Loose ends of the incomplete-guard wording, from the architect's re-review of TD50's PR** (all in a state no supported library version reaches; the tests simulate it). (1) `./arailctl doctor` prints the incomplete message twice: the guard's own log line reaches stderr through logging's last-resort handler (the Model Forge worker had the same fault, fixed with a `NullHandler` around its `install_guard()`), and the doctor's `lab mode : airgapped (airgapped — no cloud egress)` line sits two lines above its own `INCOMPLETE` line. Fix: the same `NullHandler` around the doctor's `install_guard()` (move `_guard_log_kept_off_stderr` into `egress`), and a mode suffix that says "except the libraries below" when `egress.uncovered()` is non-empty; test: a fresh-interpreter doctor run, in the style of the worker's. (2) The remedy calls a ceiling "a version the lab was tested with" (`_TESTED_RANGES`, `docs/PRIVACY.md`): a release inside `httpx2<3` that renamed its transport classes satisfies the pin, so `pip install 'httpx2<3'` reports "already satisfied" and changes nothing. Say "the range the lab supports; if a release inside it is the one that broke, pin the previous release", or record the last versions the daily legs saw. (3) `get_airgap_status` qualifies the airgapped definition from `uncovered()` and not from `guard_installed`, so an `install_guard()` failure other than `EgressGuardIncomplete`, before coverage is recorded, would leave "Cloud-provider APIs are blocked" beside an amber pill (no reachable path was found); also qualify it when `not _INSTALLED`. (4) The static help text at `src/arail/portal/templates/admin.html:923`, "Airgapped: zero network calls, fully local.", is pre-existing and over-claims in every state. | TD56's work, or the next change to the doctor's environment section, `_incomplete_message` or the status definition. |

## Software factory S1 (`arailctl dev`, 2026-12-02): SF1 to SF19

Filed by the builder at the end of S1 (`sprints/2026-12-01-software-factory/`). The first five are the debt ARCHITECTURE.md
"Tech debt" lists as added by S1; SF6 to SF10 were found while building and measuring; SF11 to SF15 were added in fix round 1 after the architect's review; SF16 to SF19 in fix round 4 (SF16 to SF18 as the round-4 review names them).

| # | Debt | Trigger that pays it down |
|---|---|---|
| SF1 | **A second call path, `ModelRouter.chat`, sits beside `complete`.** Only `OllamaNativeBackend` and `OpenAICompatBackend` implement it; every other backend raises `NotImplementedError`. `complete()` still drops `temperature` and `messages` on local backends (D7 above stays open for chat and Buddy). `chat()` forwards them and reports the server's input-token count with its source, so it repays the part of D7 that `dev` needs and nothing else. | An ARAIL backend task that fixes D7 for `complete()`: then decide whether `chat` becomes the one path. Or a third consumer of `chat`. |
| SF2 | **A third model-config surface: dev slots** (`config/dev-slots.yaml` plus `lab/data/dev/slots.yaml`) beside the registry and `model_defaults.yaml`. Deliberate: the chat resolver's `model_registry.json` is rewritten at boot. Two copies of "which Ollama model" can now disagree. | S2's router (it adds tiers to the same file), or any change to how boot picks models. |
| SF3 | **`dev` relies on `sandbox-exec`, which Apple marks deprecated, and which exists only on macOS.** Without it `arailctl dev` exits 5. The profile is a deny-network, write-only-in-worktree boundary, not an OS user or container. Verified here only on macOS 27 / Darwin 27.2. | A macOS release that removes or breaks `sandbox-exec` (the self-test fails and `dev` exits 5), a Linux port, or before any unattended run (S3: separate OS user or container; D-S4-1). |
| SF4 | **The bench depends on six sibling repos at pinned commits** (`bench/dev/tasks.yaml`: paperagents, arail, 3d-eval, ddac, buddy, site), read through `git clone --shared` from `~/ProJects/<repo>` (override `ARAIL_DEV_WORKSPACE`). A repo that is absent, or lacks a pinned commit, makes its task `invalid`, never failed. Three more candidates are kept as `dropped` with a revival rule (paperagents `9a7e8ae` and `5c2a5ca` need an offline `dist/` build; nucleus `133afacd` needs Python 3.11). | A sibling repo rewriting history (force-push, squash) past a pinned commit; the first rerun on another machine; a candidate whose revival rule is met. |
| SF5 | **`claude -p` JSON fields are unverified** (`total_cost_usd`, `usage`; A6). Nothing in S1 calls it: S1 refuses a frontier slot in code. | The start of S2, before `FrontierGate` is written: one owner-approved call to read the fields. |
| SF6 | **Ollama cuts a prompt that overflows `num_ctx` to about half of it, and the first probe mistook that for the window.** Measured 2026-12-02 on Ollama with `gemma-4-26b-a4b` (direct `/api/chat`, `think: false`): with `num_ctx` 65536, a 105,000-character prompt gave `prompt_eval_count` 39,076 and a 175,000-character one 65,061 (both fit), while 245,000 and 420,000 characters both gave 32,771; with `num_ctx` 32768 the 105,000-character prompt gave 16,387. The filler tokenises at about 2.7 characters per token, not the 3.5 the first probe assumed, so its 24,576-token target was really about 33,000 tokens, overflowed 32768, and was cut to 16,387; the rescale then grew the prompt and was cut to the same number. `dev probe` stored 16,387 as the measured window and trigger T4 (75%) fired at 12,290 for the whole first bench. Fixed in `probe.py` (first guess 2.5 characters per token, and a count that stops growing with the prompt is reported as a cut prompt that measures nothing). The first bench is kept as run, with this cause. | A model or Ollama change (rerun `dev probe`; stored per model digest), or T4 firing in a real task. |
| SF7 | **`arail-doctor` (arail `2eb75e65`) is dropped from the bench: its acceptance test binds and connects a loopback HTTP server, and the sandbox denies all network, loopback included.** Review round 1 ruled: do not open loopback (it is where the Buddy gateway, the portal with its provider keys, Ollama, QueueLLM and any local proxy to a paid API listen; SBPL cannot say "only sockets this process tree bound"). Replaced by `arail-mode-toggle` (arail `7e62265f`), chosen by the mechanical rule in `bench/dev/select_replacement.py` before any model ran on it. The S1 bar stays 3 of 7. | The S3 OS-user or container boundary gives the task a private network namespace: then revive `arail-doctor` (its entry is kept in `bench/dev/tasks.yaml` as `dropped`). |
| SF8 | **Trigger T1 (3 consecutive failed iterations) makes the 6-iteration cap unreachable by acceptance failures.** In S1 a trigger ends the task, so a task that keeps failing ends at iteration 3 at the latest (T2 usually fires at 2). The cap is only a backstop; the turn and wall caps are the ones that bind. | Retune after the owner-model bench (decision 13), or S2, when a trigger moves a task up a tier instead of ending it. The caps were set for that case ("per tier: 4, total: 10"). |
| SF9 | **`dev` defaults its repo allowlist to this checkout when `lab/data/dev/repos.yaml` is absent**, so a worktree such as this one allowlists itself. The spec says the file holds one entry, `qukaizen-arail`. Not a loosening (it is one repo, and `qukaizen-pipeline` is refused by code), but it is an implicit allowlist. | Setup writing `repos.yaml` explicitly; or the first request to allowlist a second repo. |
| SF10 | **An acceptance command may set only `PYTHONPATH`, `CI`, `NO_COLOR`, `PYTHONDONTWRITEBYTECODE` and `TZ`** (a field the spec did not list: the benchmark's commands carry `PYTHONPATH=src`). The bare interpreter name `python` resolves to the repo's configured interpreter (`tools.python` in `repos.yaml`), else the one running `dev`. | Any task that needs another variable, or a second interpreter in one command. |
| SF11 | **The sandbox's read boundary outside the workspace is a deny list over `$HOME`** (`sandbox.HOME_DENY`: `.ssh`, `.aws`, `.config`, `Library/Keychains`, `.gnupg`, `.claude`, `.claude.json`, `.netrc`, `.git-credentials`, `.npmrc`, `.pypirc`, `.docker`, `.kube`, `.azure`, `.oci`, `.terraform.d`, two shell histories). Everything else under `$HOME` is readable by model-edited code, and its output reaches the model and the record's `failure_tail` (redaction catches only known key shapes). The allowlist form (deny `$HOME`, allow back `~/.npm`, `~/.cache`, `~/.pyenv`, `~/.nvm`, `~/Library/Caches` and the interpreters' prefixes) was not built: it needs the bench validity check on every toolchain a repo uses. | Before S3 (any unattended run), or the first credential file found outside the list. |
| SF12 | **`(allow default)` leaves every mach service not named in `sandbox.MACH_DENY` reachable** (found by lookup: the keychain, LaunchServices, Apple Events, pasteboard and the URL-session daemon are denied; window server, Dock, `tccd`, `cfprefsd`, `opendirectoryd`, `trustd` and the rest are not). A mach service that reaches the network on the process's behalf, or acts for it, outside the sandbox is therefore still possible in principle; a process can reach one with stock binaries (no ctypes or compiled helper is needed: `defaults write` reached `cfprefsd` until `OP_DENY` denied the write by operation, QA2-M5). | S3's OS user or container (it replaces the profile), or any task found to call a service outside the list. |
| SF13 | **The bench's "false passes" measures two things only:** a protected test file that differs from the fixture's hash, and the out-of-band rerun (the model's changes alone, minus protected, test-tree and denied files, on a fresh parent plus the pinned tests; since round 3 the verifier reruns on that same tree, so this repeats it as a cross-check). It does not measure a fix that passes the pinned tests for the wrong reason, or test gaming by a change the checks cannot see. The summary line says so. | A second independent check (mutation testing of the pinned tests, or a held-out test written by the owner for one task), or any false pass found by reading a branch. |
| SF14 | **The loop depends on Ollama's truncation behaviour being visible in its input count** (a prompt over `num_ctx` is cut and `prompt_eval_count` reports the cut size). `dev` now estimates the prompt before each call and treats a count under 0.6 of the estimate as a cut (T4, "server truncated"); the estimate uses the probe's measured density, so a model with a very different density on code than on log filler can read as a false cut. The wider inference-layer hazard (Buddy, chat, any consumer of `complete`/`chat`) is not addressed here. | A false "server truncated" in a real task, a new backend, or the owner scheduling the inference-layer item. |
| SF15 | **Two nits left open:** (a) `dev` has no post-edit check for `.ts` files (an `npx tsc --noEmit` through `run_check syntax` when the repo allowlists it); (b) `search`'s regex deadline uses `SIGALRM` and so applies only in the main thread (in another thread the 2,000-character line cap is the only bound). | A TypeScript task that fails on a syntax error the model could have seen; `dev` running the loop off the main thread (S3's supervisor). |
| SF16 | **Out-of-process test result.** The count floor reads the runner's summary from its own stdout, and code under test runs inside the runner, so it can print a summary line and exit, or rewrite the runner's report. Fix: pytest `--junitxml` or the vitest JSON reporter written to a sandbox path the worktree cannot name, read by the verifier instead of stdout. | Before S3 (unattended queue). |
| SF17 | **Test-input pinning.** A source edit can hardcode the tested inputs (`if (a, b) == (2, 3): return 5`), and an oracle outside the test tree and the protected set (a data file, a `src/` helper the test reads) can be edited; the PASS line now lists changed non-source files, but nothing reads which files the run opened. Fix: trace the files the acceptance run opens at base (an audit hook in a protected bootstrap, or `fs_usage`) and protect every one the fix did not need. | Before S3, or the first PASS found to rest on an edited oracle. |
| SF18 | **New-file extension allowlist.** The refusals for new files are a deny list that has grown each round (config files, `*.dist-info`, `node_modules`, shadowed names). The right long-term shape is an allowlist of source extensions for new files, with an owner-declared exception. It is design work, not built. | Before S3, or before a repo with a new runner type joins `repos.yaml`. |
| SF19 | **The count floor reads pytest, `node --test`, vitest, jest and mocha; only pytest and `node --test` were run through the loop.** vitest, jest and mocha are parsed from fixture text. unittest prints its count to a line the harness does not read, so a unittest command is `count_floor: not checked`. | The first task on a vitest, jest, mocha or unittest repo. |
| SF20 | **The `dev` process installs no egress guard.** The slot loader now accepts one strict loopback URL shape and checks the host the HTTP client's own parser reports (QA-M1), so the known parser differential is closed, but nothing stops a different future mistake in the loader from sending prompts off the machine. ARAIL's guard decides by `urlparse(url).hostname` too (`src/arail/egress.py:314`, `:396`; pre-existing), so installing it in `dev` would repeat the differential; it must be fixed there first, and an airgapped-default guard installed in the dev process changes what `dev` can reach. Not done in S1: it touches ARAIL's airgap code, outside this sprint. | Any change to `slots.py`'s endpoint rule, a non-loopback slot (S2), or the egress module's own parser fix. |
| SF21 | **Always-equal return value (QA-L2) and the rest of the "code under test fakes the result" class.** An `int` subclass whose `__eq__` is always true, `assert.strictEqual = () => {}` and a hardcoded input are all PASS today by design: the tests run genuinely against source that is wrong. Strict xfail `test_qa_l2_an_always_equal_return_value_is_not_a_pass` pins it. SF16 (out-of-process result) and SF17 (test-input pinning) are the planned answers; neither catches an `__eq__` override, which needs a second oracle (a held-out test, mutation testing). | Before S3, or the first PASS found to rest on a faked comparison. |
| SF22 | **`dev verify` reruns with `links: []`.** The record does not store the worktree's toolchain links (`node_modules` clone), so a re-verify of a task that needed one is FLAKY. `dev` itself creates no links today (only the bench does). Storing them means a record field and so a schema and digest change; not small. | The first `dev` task on a JS repo that needs a cloned `node_modules`. |
| SF23 | **The compiled-module rule (QA-H2) reads the blobs of files the verdict tree takes, not the test tree.** A symlink (mode 120000) or gitlink (160000) among those files is refused outright (QA2-M8). A binary under `tests/` is listed as `ignored_test_tree` and never applied, so it cannot decide the verifier's PASS, but the branch keeps it for the owner. A text `.pth`, or a `pythonpath` ini key, is a protected-file question, not this rule. Any binary in a diff is a FAIL, so a legitimate fix that a test turns into a binary side effect (a sqlite file, a `.coverage` data file) would be a false FAIL; none has been seen. | The first false FAIL from it, or SF18's allowlist of source extensions, which would replace the rule. |
| SF24 | **A detached process the sweep cannot identify survives the run.** After each run the harness kills the process group and sweeps `ps -E` for the run token (`ARAIL_DEV_RUN_TOKEN`, in the environment only; QA2-M6, QA3-L3), killing each hit with its group. The token is the only ground for a kill; an orphan rule that killed on circumstance was built in fix round 7 and removed by the orchestrator, because it could kill an unrelated process of the owner's. Survives: a grandchild that does `setsid` and then `execve` with an empty environment (no token), a detached fork-without-exec hopper (QA3-L1: `ps` shows it as `(Python)` with no visible environment), and any forker `ps` lists readably but faster than a scan. The reported survivor count is the last scan's hits, not a proof of none. Bounded: the verdict reads git objects committed before; a late write to a tracked, untracked or git-ignored path leaves the worktree dirty (`is_clean` treats a file outside the committed tree that the harness did not link as dirty), which `dev verify` (FAIL) and `dev continue` (refuses) detect; ignored files model code left before hand-back are removed by the harness (QA3-L2). Strict xfails `test_residual_a_detached_process_that_scrubs_its_env_survives_the_run` and `test_r3_m6_a_pid_hopping_grandchild_with_its_token_intact_does_not_outlive_the_run` pin the two cases. | S3's OS user or container (kill by uid, or a PID namespace), or any late write seen after a record. |
| SF25 | **The sandbox's environment is a deny list (`policy._SCRUB`), and it keeps growing** (QA-L6, QA2-L10). An allowlist (`PATH`, `HOME`, `USER`, `LOGNAME`, `SHELL`, `LANG`, `LC_*`, `TMPDIR`, `TERM`, `TZ`, plus the spec's `env_extra`) ends it. Not done: `scrub_env` also feeds the harness's own `git` calls, and pinned tests keep `NODE_ENV`, `PIP_INDEX_URL`, `PYTHONPATH` and `TERM_PROGRAM` through; toolchains outside the seven bench tasks (nvm, pyenv, corepack, a private registry) may need names this list would drop, which only a bench run per toolchain shows. | A credential found in a run's environment under a name the list missed, or before S3. |
| SF26 | **The count floor can be met by trading a skip (QA2-L8).** Base: the real test fails and a second test is skipped by `pytest.importorskip` of a module that does not exist yet. The change adds that module (so the skipped test passes) and skips the real test: `1 passed, 1 skipped` against base `1 failed, 1 skipped` holds `passed >= base total` and `skipped <= base skipped`. It needs a base test that already skips on a `src` import, and a source edit that special-cases the test run, so it is inside the class SF16 and SF17 answer. Strict xfail `test_r2_l8_trading_a_skip_for_the_real_test_is_not_a_pass` pins it. | SF16 (out-of-process result), or a PASS found to rest on it. |
