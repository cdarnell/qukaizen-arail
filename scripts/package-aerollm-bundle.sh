#!/usr/bin/env bash
# package-aerollm-bundle.sh — maintainer-only producer for the BUNDLED
# install channel (scripts/build-aerollm.sh bundle).
#
# Packages QueueLLM's own wheel (ruling R5-a: queuellm_api/{__init__.py,
# queuellm_api.abi3.so, mlx.metallib}) plus the Apache-2.0 compliance material
# into a tarball + sha256 sidecar, ready for
# `gh release upload <arail-tag> dist/aerollm-bundle/*.tar.gz{,.sha256}`.
# The wheel is either built from the sibling checkout by its own
# scripts/build-wheel.sh, or given as QUEUELLM_WHEEL (for example the exact
# file the private index serves, which keeps the bundle byte-identical to it).
# A bare .so is not enough: MLX finds its kernels beside the binary only
# (sprints/2026-12-17-queuellm-api-rename/ARCHITECTURE.md §10).
#
# This script is NEVER run in CI (see ARCHITECTURE.md §10 — CI has no
# access to the private aeroLLM source). It is a manual, documented
# maintainer step, run from ~/ProJects/arail against a sibling checkout of
# ~/ProJects/qukaizen-queuellm.
#
# Usage:
#   bash scripts/package-aerollm-bundle.sh
#   ALLOW_DIRTY=1 bash scripts/package-aerollm-bundle.sh   # dirty worktree override
#
# Env:
#   ARAIL_AEROLLM_REPO   sibling aeroLLM checkout (default ~/ProJects/qukaizen-queuellm)
#   OUT_DIR              output directory for the tarball + sidecar (default
#                         $REPO_ROOT/dist/aerollm-bundle). Override in tests
#                         so the regression suite NEVER touches the real
#                         release output directory — this script `rm -rf`s
#                         OUT_DIR on every run (REVIEW.md round-2 B3).
#   ARAIL_RELEASE_TAG    the ARAIL GitHub Release tag this bundle is built for
#                         (e.g. v1.1.0). REQUIRED — this is also the tag the
#                         consumer (scripts/build-aerollm.sh resolve_bundle_url)
#                         requests, so the two MUST match at publish time. The
#                         output filename is derived from this tag, not from
#                         aeroLLM's own version/commit, so a rebuild at the same
#                         ARAIL release always produces the same asset name.
#   ALLOW_DIRTY          "1" to package from a dirty QueueLLM worktree anyway;
#                         MANIFEST.json.aerollm_dirty is stamped true and a
#                         modification note is appended.
#   QUEUELLM_WHEEL       package this existing queuellm_api-*.whl instead of
#                         building one. Requires QUEUELLM_COMMIT.
#   QUEUELLM_COMMIT      the full QueueLLM commit that wheel was built from
#                         (recorded as aerollm_commit; the licence claim names it).
#                         It must exist in ARAIL_AEROLLM_REPO: NOTICE and
#                         LICENSES-THIRD-PARTY.md are read from that commit,
#                         whatever the checkout has on disk.
set -euo pipefail

if [[ -t 1 && -z "${NO_COLOR:-}" ]]; then
    BOLD=$'\033[1m'; RED=$'\033[31m'; GRN=$'\033[32m'; YLW=$'\033[33m'; RST=$'\033[0m'
else
    BOLD=""; RED=""; GRN=""; YLW=""; RST=""
fi
info() { printf '%s\n' "${GRN}•${RST} $*"; }
warn() { printf '%s\n' "${YLW}!${RST} $*" >&2; }
err()  { printf '%s\n' "${RED}✗${RST} $*" >&2; }

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
AEROLLM_REPO="${ARAIL_AEROLLM_REPO:-$HOME/ProJects/qukaizen-queuellm}"
CRATE_DIR="$AEROLLM_REPO/crates/queuellm-api"
OUT_DIR="${OUT_DIR:-$REPO_ROOT/dist/aerollm-bundle}"
PY="${PYTHON:-python3}"

if [[ -z "${ARAIL_RELEASE_TAG:-}" ]]; then
    err "ARAIL_RELEASE_TAG is required — it names the GitHub Release this bundle"
    err "publishes to, and the output filename is derived from it so it matches"
    err "what scripts/build-aerollm.sh's resolve_bundle_url() requests."
    warn "Example: ARAIL_RELEASE_TAG=v1.2.0 bash scripts/package-aerollm-bundle.sh"
    exit 1
fi
if [[ ! -d "$CRATE_DIR" ]]; then
    err "No QueueLLM checkout with crates/queuellm-api at ${BOLD}${AEROLLM_REPO}${RST} — this is a maintainer-only script."
    warn "Its NOTICE ships in the bundle, and without QUEUELLM_WHEEL it builds the wheel."
    exit 1
fi

DIRTY="false"
if [[ -n "${QUEUELLM_WHEEL:-}" ]]; then
    # A given wheel: its bytes are the claim, and the commit it came from must be named, not guessed.
    if [[ ! -f "$QUEUELLM_WHEEL" ]]; then
        err "QUEUELLM_WHEEL=${QUEUELLM_WHEEL} does not exist."
        exit 1
    fi
    if [[ ! "${QUEUELLM_COMMIT:-}" =~ ^[0-9a-f]{40}$ ]]; then
        err "QUEUELLM_WHEEL needs QUEUELLM_COMMIT, the full 40-character QueueLLM commit the wheel was built from."
        exit 1
    fi
    COMMIT="$QUEUELLM_COMMIT"
    WHEEL="$QUEUELLM_WHEEL"
    MODIFICATIONS="none — QueueLLM's own wheel, packaged unmodified"
else
    if ! command -v cargo >/dev/null 2>&1; then
        err "cargo not found — install the Rust toolchain (https://rustup.rs) and retry."
        exit 1
    fi
    if [[ ! -f "$AEROLLM_REPO/scripts/build-wheel.sh" ]]; then
        err "${AEROLLM_REPO} has no scripts/build-wheel.sh to build the wheel with."
        exit 1
    fi
    # ── dirty-worktree refusal (§4.3, F11) — an unattributable build is a
    # licence problem, not just a hygiene one. Apache-2.0 §4(b) requires ARAIL
    # to state any modifications; "verbatim build of commit X" is only true if
    # X is exactly what's on disk.
    if [[ -n "$(git -C "$AEROLLM_REPO" status --porcelain)" ]]; then
        if [[ "${ALLOW_DIRTY:-0}" != "1" ]]; then
            err "QueueLLM worktree at ${BOLD}${AEROLLM_REPO}${RST} is dirty."
            warn "A dirty bundle can't honestly claim 'verbatim build of commit X'."
            warn "Commit or stash first, or override with ALLOW_DIRTY=1 (stamps aerollm_dirty: true)."
            exit 1
        fi
        warn "Worktree is dirty — packaging anyway (ALLOW_DIRTY=1). MANIFEST.json.aerollm_dirty=true."
        DIRTY="true"
    fi
    COMMIT="$(git -C "$AEROLLM_REPO" rev-parse HEAD)"
    info "Building QueueLLM's wheel in ${BOLD}${AEROLLM_REPO}${RST} @ ${COMMIT:0:9} (its scripts/build-wheel.sh)…"
    LOG="$(mktemp "${TMPDIR:-/tmp}/arail-wheel-build.XXXXXX")"
    if ! ( cd "$AEROLLM_REPO" && bash scripts/build-wheel.sh ) 2>&1 | tee "$LOG"; then
        rm -f -- "$LOG"
        err "QueueLLM's scripts/build-wheel.sh failed (output above)."
        exit 1
    fi
    WHEEL="$(sed -n 's/^Packaged: //p' "$LOG" | tail -n 1)"
    rm -f -- "$LOG"
    [[ -n "$WHEEL" && "$WHEEL" != /* ]] && WHEEL="$AEROLLM_REPO/$WHEEL"
    if [[ -z "$WHEEL" || ! -f "$WHEEL" ]]; then
        err "scripts/build-wheel.sh finished but named no wheel file (expected a 'Packaged: <path>' line)."
        exit 1
    fi
    MODIFICATIONS="none — QueueLLM's own scripts/build-wheel.sh at the named commit, unmodified"
    if [[ "$DIRTY" == "true" ]]; then
        MODIFICATIONS="worktree was dirty at build time (ALLOW_DIRTY=1) — not a strictly verbatim build of the named commit; see aerollm_commit for the base"
    fi
fi

# The licence material ships from the named commit's git objects, never from the checkout's working tree.
# The checkout can sit at another commit than the wheel came from: the first v1.2.0 bundle took NOTICE from a
# checkout 48 commits behind its wheel's commit, and so shipped a NOTICE without the attributions that commit
# makes (sprints/2026-12-17-queuellm-api-rename/BUILD_LOG.md, loop 7). Checked before OUT_DIR is touched.
if ! git -C "$AEROLLM_REPO" cat-file -e "${COMMIT}^{commit}" 2>/dev/null; then
    err "QueueLLM commit ${COMMIT} is not in ${BOLD}${AEROLLM_REPO}${RST}; the bundle's NOTICE has to come from that commit."
    warn "Fetch it there first (git fetch origin ${COMMIT}), or point ARAIL_AEROLLM_REPO at a checkout that has it."
    exit 1
fi
if ! git -C "$AEROLLM_REPO" cat-file -e "${COMMIT}:NOTICE" 2>/dev/null; then
    err "QueueLLM commit ${COMMIT:0:9} has no NOTICE file. Apache-2.0 §4(d) needs it in the bundle; not packaged."
    exit 1
fi
# NOTICE names the third-party works parts of QueueLLM were translated from, and says their licence texts are in
# LICENSES-THIRD-PARTY.md. Their MIT licences need that text to travel with the binary, so the file ships too.
LICENCE_FILES=(LICENSE NOTICE)
if git -C "$AEROLLM_REPO" cat-file -e "${COMMIT}:LICENSES-THIRD-PARTY.md" 2>/dev/null; then
    LICENCE_FILES+=(LICENSES-THIRD-PARTY.md)
elif git -C "$AEROLLM_REPO" show "${COMMIT}:NOTICE" | grep -q 'LICENSES-THIRD-PARTY\.md'; then
    err "QueueLLM's NOTICE at ${COMMIT:0:9} points to LICENSES-THIRD-PARTY.md, which that commit does not have. Not packaged."
    exit 1
fi

rm -rf "$OUT_DIR"
mkdir -p "$OUT_DIR/stage"
STAGE="$OUT_DIR/stage"
WNAME="$(basename -- "$WHEEL")"
cp -f -- "$WHEEL" "$STAGE/$WNAME"

# What is inside the wheel: the native .so's digest (MANIFEST.json's `sha256`, as for every bundle before it),
# its version, and proof that mlx.metallib and __init__.py ride along. Read with an isolated interpreter.
FACTS="$("$PY" -I - "$STAGE/$WNAME" "$STAGE" <<'PYEOF'
import hashlib, json, re, sys, zipfile
whl, stage = sys.argv[1], sys.argv[2]
need = ("queuellm_api/__init__.py", "queuellm_api/queuellm_api.abi3.so", "queuellm_api/mlx.metallib")
z = zipfile.ZipFile(whl)
names = z.namelist()
missing = [n for n in need if n not in names]
if missing:
    print(json.dumps({"error": "the wheel lacks " + ", ".join(missing)})); sys.exit(0)
so = z.read("queuellm_api/queuellm_api.abi3.so")
with open(stage + "/.so-check", "wb") as fh:
    fh.write(so)
meta = [n for n in names if n.endswith(".dist-info/METADATA")]
m = re.search(r"(?m)^Version:\s*(\S+)", z.read(meta[0]).decode("utf-8", "replace")) if meta else None
print(json.dumps({"so_sha256": hashlib.sha256(so).hexdigest(), "version": m.group(1) if m else "unknown",
                  "wheel_sha256": hashlib.sha256(open(whl, "rb").read()).hexdigest()}))
PYEOF
)"
field() { "$PY" -c 'import json,sys; print(json.loads(sys.argv[1]).get(sys.argv[2], ""))' "$FACTS" "$1"; }
if [[ -n "$(field error)" ]]; then
    err "${WNAME}: $(field error). A bundle without it is broken at runtime."
    exit 1
fi
# QueueLLM's own preamble check: a build made while the Metal toolchain was down can exit 0 and still fail.
if [[ "$(LC_ALL=C grep -a -c downloadComponent "$STAGE/.so-check" || true)" != "0" ]]; then
    err "The wheel's .so carries the Metal toolchain error marker (downloadComponent). Not packaged."
    exit 1
fi
rm -f -- "$STAGE/.so-check"
SHA256="$(field so_sha256)"
WHEEL_SHA256="$(field wheel_sha256)"
AEROLLM_VERSION="$(field version)"

# LICENSE ships from ARAIL's own THIRD-PARTY-LICENSES copy, NOT upstream's
# LICENSE file — upstream's is only the Apache-2.0 header boilerplate (17
# lines), not the full license text Apache-2.0 §4(a) requires redistributors
# to include. NOTICE and LICENSES-THIRD-PARTY.md are verbatim copies of
# upstream's at the named commit (checked above). See docs at
# THIRD-PARTY-LICENSES/aerollm/README.md.
cp -f "$REPO_ROOT/THIRD-PARTY-LICENSES/aerollm/LICENSE" "$STAGE/LICENSE"
git -C "$AEROLLM_REPO" show "${COMMIT}:NOTICE" > "$STAGE/NOTICE"
if [[ " ${LICENCE_FILES[*]} " == *" LICENSES-THIRD-PARTY.md "* ]]; then
    git -C "$AEROLLM_REPO" show "${COMMIT}:LICENSES-THIRD-PARTY.md" > "$STAGE/LICENSES-THIRD-PARTY.md"
fi

BUILT_AT="$("$PY" -c 'import datetime; print(datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))')"
"$PY" - "$STAGE/MANIFEST.json" "$AEROLLM_VERSION" "$COMMIT" "$DIRTY" "$BUILT_AT" "$SHA256" "$WNAME" \
    "$WHEEL_SHA256" "$MODIFICATIONS" "$ARAIL_RELEASE_TAG" <<'PYEOF'
import json, sys
path, version, commit, dirty, built_at, sha, wheel, wheel_sha, mods, tag = sys.argv[1:11]
json.dump({
    "schema": "arail.aerollm-bundle/v1",
    "format": "wheel",
    "aerollm_version": version,
    "aerollm_commit": commit,
    "aerollm_dirty": dirty == "true",
    "built_at": built_at,
    "built_by": "scripts/package-aerollm-bundle.sh",
    "platform": "macos-arm64",
    "python_abi": "abi3-cp39",
    "sha256": sha,
    "wheel": wheel,
    "wheel_sha256": wheel_sha,
    "license": "Apache-2.0",
    "modifications": mods,
    "arail_release": tag,
}, open(path, "w"), indent=2)
PYEOF

# Filename convention (must match resolve_bundle_url() in build-aerollm.sh):
# aerollm-api-<ARAIL release tag>-macos-arm64.tar.gz — tag-only, no QueueLLM
# version or commit hash (ruling R4-a keeps this name). A GitHub Release is
# already tagged by version; baking QueueLLM's commit into the filename too
# would produce a new, unresolvable filename on every rebuild at the same
# ARAIL release. The commit and version are recorded in MANIFEST.json.
TARBALL="$OUT_DIR/aerollm-api-${ARAIL_RELEASE_TAG}-macos-arm64.tar.gz"
# COPYFILE_DISABLE: no macOS ._* resource-fork members in the tarball.
( cd "$STAGE" && COPYFILE_DISABLE=1 tar czf "$TARBALL" "$WNAME" MANIFEST.json "${LICENCE_FILES[@]}" )
if command -v shasum >/dev/null 2>&1; then
    shasum -a 256 "$TARBALL" | awk -v f="$(basename "$TARBALL")" '{print $1"  "f}' > "${TARBALL}.sha256"
else
    "$PY" -c 'import hashlib,sys; print(hashlib.sha256(open(sys.argv[1],"rb").read()).hexdigest() + "  " + sys.argv[2])' \
        "$TARBALL" "$(basename "$TARBALL")" > "${TARBALL}.sha256"
fi

info "${GRN}Bundle packaged${RST}: ${TARBALL}"
info "  sha256:  $(cat "${TARBALL}.sha256")"
info "  wheel:   ${WNAME} (QueueLLM ${AEROLLM_VERSION}, commit ${COMMIT}, dirty=${DIRTY})"
info "Next: gh release upload <arail-tag> ${TARBALL} ${TARBALL}.sha256"
info "Then pin it (docs/releasing.md): aerollm_bundle_tag, aerollm_bundle_sha256, aerollm_bundle_format = \"wheel\"."
