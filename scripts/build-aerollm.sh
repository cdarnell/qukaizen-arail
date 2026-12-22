#!/usr/bin/env bash
# build-aerollm.sh — install ARAIL's 2nd (deep) inference, QueueLLM's Python module:
# queuellm_api (queuellm-api 1.2.0+), with aerollm_api (aerollm-api 1.0.0) as the loader's
# fallback. arail.deep_module decides which one a process imports.
#
# Three install channels:
#   • DEV (local sibling repo present): build from source via cargo so your
#     in-progress aerollm changes flow straight into the lab.
#   • RELEASE: pip install the published wheel from the self-hosted index
#     (https://pypi.qukaizen.com/simple/) only, never public PyPI as well.
#     Wheels are macOS-arm64-only; off-Mac pip reports "no matching
#     distribution" (expected — there's no Linux/CUDA build yet). Needs
#     private-index credentials in practice.
#   • BUNDLED (no sibling repo, no index credentials): fetch a prebuilt,
#     checksummed aerollm_api.abi3.so from an ARAIL GitHub Release asset and
#     install it directly — the channel an outside user actually gets.
#
# Modes:
#   auto    (default)  a checkout with crates/queuellm-api → its wheel, built and pip-installed;
#                       a pre-rename or unrecognised checkout → refuse (it never switches channel on
#                       its own); no checkout → AEROLLM_CHANNEL=release or index creds
#                       configured → pip; else → bundle
#   build              build QueueLLM's wheel in $ARAIL_AEROLLM_REPO (its scripts/build-wheel.sh) and pip-install it
#   update             pip install --upgrade from the index (release channel)
#   bundle             force the BUNDLED channel (see bundle_install() below)
#   status             report what the QueueLLM import loads, where it came from (only
#                       when that can be proven) and what the last deep probe found
#
# AEROLLM_CHANNEL=dev|release|bundle forces a channel from any mode.
#
# This script never says QueueLLM is "ready". An import is not a generation test;
# every install ends with "Generation is not tested yet: run ./arailctl deep probe"
# (sprints/2026-10-29-arail-deep-honest). Every install is verified by the sha256 of
# the file the QueueLLM import actually loads, and a copy the import would never
# load (a package directory or a PYTHONPATH entry wins) is refused before it is made.
#
# IMPORTANT: the source build uses `cargo build`, NOT `maturin develop`. maturin
# perturbs the cargo fingerprint (PYO3_ENVIRONMENT_SIGNATURE /
# CARGO_ENCODED_RUSTFLAGS), forcing a fresh Metal kernel compile that fails on
# macOS arm64 (mlx-sys program-scope device variables, Metal Toolchain cryptexd).
set -euo pipefail

MODE="${1:-auto}"
[[ $# -gt 0 ]] && shift || true

# ── minimal logging (no dep on setup.sh's helpers) ───────────────────────────
if [[ -t 1 && -z "${NO_COLOR:-}" ]]; then
    BOLD=$'\033[1m'; RED=$'\033[31m'; GRN=$'\033[32m'; YLW=$'\033[33m'; RST=$'\033[0m'
else
    BOLD=""; RED=""; GRN=""; YLW=""; RST=""
fi
info() { printf '%s\n' "${GRN}•${RST} $*"; }
warn() { printf '%s\n' "${YLW}!${RST} $*" >&2; }
err()  { printf '%s\n' "${RED}✗${RST} $*" >&2; }

AEROLLM_REPO="${ARAIL_AEROLLM_REPO:-$HOME/ProJects/qukaizen-queuellm}"
CRATE_DIR="$AEROLLM_REPO/crates/queuellm-api"         # the crate this script builds, through the checkout's own
                                                      # scripts/build-wheel.sh (rulings R3-a, R5-a)
OLD_CRATE_DIR="$AEROLLM_REPO/crates/aerollm-api"      # the pre-rename crate (QueueLLM 1.0.x): detected, refused
PY="${PYTHON:-python3}"
SCRIPT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# Release channel — setup.sh forwards these from pyproject [tool.arail.package-sources]
# (queuellm = pin, aerollm_index = URL); standalone runs read the pin below, after
# _read_bundle_pin. From QueueLLM 1.2.0 the wheel is queuellm-api (import queuellm_api);
# aerollm-api stays at 1.0.0 (sprints/2026-12-17-queuellm-api-rename).
AEROLLM_INDEX_URL="${AEROLLM_INDEX_URL:-https://pypi.qukaizen.com/simple/}"

# Bundled channel — tag + sha256 pin come from pyproject
# [tool.arail.package-sources] (aerollm_bundle_tag / aerollm_bundle_sha256).
# setup.sh forwards them as env vars; when invoked standalone (`arailctl deep
# install` → `bash scripts/build-aerollm.sh bundle`) we read pyproject
# ourselves so the standalone route gets the same pinned digest instead of an
# unpinned download (QA R2-1). Env vars always win; the literals below are
# last-resort fallbacks for a checkout whose Python lacks tomllib.
# Resolve the repo's pyproject.toml relative to this script, not $PWD.
# AEROLLM_PYPROJECT overrides the location (tests point it at a nonexistent
# path to exercise the genuinely-no-pin fallback behavior).
_ARAIL_PYPROJECT="${AEROLLM_PYPROJECT:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/pyproject.toml}"
_read_bundle_pin() {  # $1 = pyproject key; empty output on any failure
    # shellcheck disable=SC2016  # single quotes are deliberate: Python source, not shell expansion
    "$PY" -c '
import sys
try:
    import tomllib
except ModuleNotFoundError:
    try:
        import tomli as tomllib
    except ModuleNotFoundError:
        # Pre-3.11 interpreter without tomli (e.g. macOS system python3):
        # fall back to a line parse. The pins are simple `key = "value"`
        # lines in [tool.arail.package-sources]; first match wins.
        import re
        with open(sys.argv[2], encoding="utf-8") as fh:
            for line in fh:
                m = re.match(
                    r"^\s*" + re.escape(sys.argv[1]) + r"\s*=\s*\"([^\"]*)\"", line
                )
                if m:
                    print(m.group(1))
                    break
        sys.exit(0)
from pathlib import Path
data = tomllib.loads(Path(sys.argv[2]).read_text())
print(str(data.get("tool", {}).get("arail", {}).get("package-sources", {}).get(sys.argv[1], "")))
' "$1" "$_ARAIL_PYPROJECT" 2>/dev/null || true
}
# The release pin: `queuellm` first, the legacy `aerollm` key for an older pyproject.
AEROLLM_PIP_SPEC="${AEROLLM_PIP_SPEC:-$(_read_bundle_pin queuellm)}"
AEROLLM_PIP_SPEC="${AEROLLM_PIP_SPEC:-$(_read_bundle_pin aerollm)}"
AEROLLM_PIP_SPEC="${AEROLLM_PIP_SPEC:-queuellm-api>=1.2,<2.0}"
AEROLLM_BUNDLE_REPO="${AEROLLM_BUNDLE_REPO:-cdarnell/qukaizen-arail}"
AEROLLM_BUNDLE_TAG="${AEROLLM_BUNDLE_TAG:-$(_read_bundle_pin aerollm_bundle_tag)}"
AEROLLM_BUNDLE_TAG="${AEROLLM_BUNDLE_TAG:-v1.1.0}"
AEROLLM_BUNDLE_URL="${AEROLLM_BUNDLE_URL:-}"        # full override (mirrors, forks)
AEROLLM_BUNDLE_FILE="${AEROLLM_BUNDLE_FILE:-}"      # local tarball — the offline path
AEROLLM_BUNDLE_SHA256="${AEROLLM_BUNDLE_SHA256:-$(_read_bundle_pin aerollm_bundle_sha256)}"
# What the pinned bundle holds: "wheel" (QueueLLM's own wheel, QueueLLM 1.2.0+, ruling R5-a) or "so" (one bare
# aerollm_api.abi3.so, the v1.1.0 bundle). Known before the download, so each format's guards run before the
# tarball is fetched or opened. Absent from pyproject means the bundle that predates the key: "so".
AEROLLM_BUNDLE_FORMAT="${AEROLLM_BUNDLE_FORMAT:-$(_read_bundle_pin aerollm_bundle_format)}"
AEROLLM_BUNDLE_FORMAT="${AEROLLM_BUNDLE_FORMAT:-so}"
FORCE=0
for _arg in "$@"; do
    [[ "$_arg" == "--force" ]] && FORCE=1
done
unset _arg

site_dir()  { "$PY" -c "import sysconfig; print(sysconfig.get_path('platlib'))"; }
# The interpreter's platlib can be missing or read-only (macOS system
# Python: /Library/Python/3.9/site-packages). Fail with a route, not a raw
# cp error (observed on a fresh machine, 2026-08-06).
require_writable_site_dir() {  # $1 = dir
    if [[ ! -d "$1" || ! -w "$1" ]]; then
        err "Cannot install into ${BOLD}$1${RST} — directory is missing or not writable."
        warn "This usually means \$PYTHON resolved to the macOS system interpreter."
        warn "Run via ${BOLD}./arailctl deep install${RST} (targets the lab's .venv), or set"
        warn "PYTHON to the interpreter ARAIL actually runs."
        exit 1
    fi
}
# arail.deep_module is the one QueueLLM import site: queuellm_api (1.2.0+), else aerollm_api.
deep_mod_py() {  # $* = arguments for `python -m arail.deep_module`
    PYTHONPATH="$SCRIPT_ROOT/src${PYTHONPATH:+:$PYTHONPATH}" "$PY" -m arail.deep_module "$@"
}
import_ok() { deep_mod_py import >/dev/null 2>&1; }
aerollm_version() {
    deep_mod_py version 2>/dev/null || echo "unknown"
}
# The module a file at $1 would load as: its name up to the first dot (aerollm_api.abi3.so → aerollm_api).
module_of() { local b; b="$(basename -- "$1")"; printf '%s\n' "${b%%.*}"; }

clone_hint() {
    err "No QueueLLM checkout at ${BOLD}${AEROLLM_REPO}${RST}."
    warn "A checkout elsewhere: set ARAIL_AEROLLM_REPO."
    warn "A source build here needs a QueueLLM checkout with crates/queuellm-api (QueueLLM 1.2.0 or later). Nothing was built or installed."
    warn "For the prebuilt QueueLLM: ./arailctl deep install."
}

# arail.deep_verdict is stdlib only; PYTHONPATH makes it importable under any $PY.
verdict_py() {  # $* = arguments for `python -m arail.deep_verdict`
    PYTHONPATH="$SCRIPT_ROOT/src${PYTHONPATH:+:$PYTHONPATH}" "$PY" -m arail.deep_verdict "$@"
}

# What is at $ARAIL_AEROLLM_REPO: no-repo | new (crates/queuellm-api: builds here) | old (pre-rename crate) | none
repo_state() {
    if [[ ! -d "$AEROLLM_REPO" ]]; then printf 'no-repo\n'
    elif [[ -f "$CRATE_DIR/Cargo.toml" ]]; then printf 'new\n'
    elif [[ -f "$OLD_CRATE_DIR/Cargo.toml" ]]; then printf 'old\n'
    else printf 'none\n'
    fi
}

# The true reason a checkout cannot be built here. Prints nothing and builds nothing.
refuse_repo() {  # $1 = state (no-repo | old | none)
    case "$1" in
        no-repo) clone_hint ;;
        old)
            err "${AEROLLM_REPO} has only the pre-rename crate crates/aerollm-api (QueueLLM 1.0.x). This ARAIL builds crates/queuellm-api (QueueLLM 1.2.0 or later), so deep rebuild stops here. Nothing was built or installed."
            warn "Update that checkout (git -C ${AEROLLM_REPO} pull), or for the prebuilt QueueLLM: ./arailctl deep install."
            ;;
        none)
            err "${AEROLLM_REPO} has neither crates/queuellm-api nor crates/aerollm-api, so it is not a QueueLLM checkout this ARAIL can build. Nothing was built or installed."
            ;;
    esac
}

# The digest is taken from the file's CONTENT on stdin, never from its name: given a name with a backslash or a
# newline in it, `shasum -a 256 <name>` escapes the output line and puts a "\" in front of the digest, and
# then no digest ever matches.
sha256_of() {  # $1 = file
    if command -v shasum >/dev/null 2>&1; then
        shasum -a 256 < "$1" | awk '{print $1}'
    else
        "$PY" -c "import hashlib,sys; print(hashlib.sha256(open(sys.argv[1],'rb').read()).hexdigest())" "$1"
    fi
}

# Refuse before any copy if the QueueLLM import would not load a file at $1.
# With --package, $1 is a package directory (<site>/queuellm_api, the wheel's layout) instead of a file.
check_import_target() {  # [--package] $1 = destination <site>/<module>.abi3.so, or the package directory
    local verdict fields free winner owner wmod dmod pkg=0
    if [[ "${1:-}" == "--package" ]]; then pkg=1; shift; fi
    if [[ "$pkg" == "1" ]]; then
        dmod="$(basename -- "$1")"
        verdict="$(verdict_py target --package "$1" 2>/dev/null)" || verdict=""
    else
        dmod="$(module_of "$1")"
        verdict="$(verdict_py target "$1" 2>/dev/null)" || verdict=""
    fi
    if [[ -z "$verdict" ]]; then
        err "Could not tell what \`import ${dmod}\` loads in ${PY}. Nothing was installed."
        exit 1
    fi
    # one JSON object in, four tab-separated fields out
    fields="$("$PY" -c 'import json,sys; d=json.loads(sys.argv[1]); print("\t".join([str(d.get("free")), str(d.get("winner")), str(d.get("owner")), str(d.get("module") or "")]))' "$verdict")"
    IFS=$'\t' read -r free winner owner wmod <<<"$fields"
    if [[ "$free" != "True" ]]; then
        if [[ -n "$wmod" && "$wmod" != "$dmod" ]]; then
            # A preferred module is installed: ARAIL loads it first, never this copy.
            err "ARAIL loads ${wmod} before ${dmod}, and ${PY} has ${wmod} at ${winner} (${owner}). A copy at ${1} would never load. Nothing was installed."
            warn "That ${wmod} is the newer QueueLLM; nothing needs installing. To load ${dmod} instead, set ARAIL_DEEP_MODULE=${dmod}."
        else
            err "import ${dmod} in ${PY} loads ${winner} (${owner}). A copy at ${1} would never load. Nothing was installed."
            warn "To use this build, remove that first, for example: ${PY} -m pip uninstall ${dmod//_/-} (this changes your venv)."
        fi
        exit 1
    fi
}

# After an install: the file the QueueLLM import loads must be the file we put there.
# $1 = dest, $2 = expected sha256, $3 = backup of the previous file (may be empty/missing),
# $4 = the install-record marker we wrote (may be empty), $5 = backup of the previous marker.
# On a mismatch the previous state is put back and the temp backups are removed.
verify_loaded() {
    local ident loaded_sha loaded_path
    ident="$(verdict_py identity --json 2>/dev/null)" || ident=""
    [[ -n "$ident" ]] || ident='{}'
    loaded_sha="$("$PY" -c 'import json,sys; print(json.loads(sys.argv[1]).get("sha256",""))' "$ident" 2>/dev/null || true)"
    loaded_path="$("$PY" -c 'import json,sys; print(json.loads(sys.argv[1]).get("native_path",""))' "$ident" 2>/dev/null || true)"
    if [[ "$loaded_sha" != "$2" ]]; then
        rm -f -- "$1"
        if [[ -n "${3:-}" && -f "$3" ]]; then cp -f -- "$3" "$1"; fi
        if [[ -n "${4:-}" ]]; then
            rm -f -- "$4"
            if [[ -n "${5:-}" && -f "$5" ]]; then cp -f -- "$5" "$4"; fi
        fi
        if [[ -z "$loaded_sha" ]]; then
            err "Installed ${1}, but \`import $(module_of "$1")\` fails in ${PY}. Removed the copy."
        else
            err "Installed ${1}, but import $(module_of "$1") loads ${loaded_path} (sha256 ${loaded_sha:0:12}…). Removed the copy."
        fi
        [[ -n "${3:-}" && -f "$3" ]] && warn "The file that was there before was put back."
        rm -f -- "${3:-}" "${5:-}"
        exit 1
    fi
}

GENERATION_HINT="Generation is not tested yet: run ./arailctl deep probe."

# One field of a JSON object given on the command line; empty when absent or unreadable.
json_field() {  # $1 = JSON text, $2 = key
    "$PY" -c 'import json,sys
try: v = json.loads(sys.argv[1]).get(sys.argv[2], "")
except Exception: v = ""
print("" if v is None else v)' "$1" "$2" 2>/dev/null || true
}

# Look inside a QueueLLM wheel without installing it. Untrusted input: read with an isolated interpreter, never
# extracted wholesale. Prints one JSON object: {"error": ...} or {so_sha256, version, wheel_sha256}, and writes
# the wheel's native module to $2/queuellm_api.abi3.so for the format checks that follow.
wheel_facts() {  # $1 = wheel file, $2 = directory for the extracted .so
    "$PY" -I - "$1" "$2" <<'PYWHEEL'
import hashlib, json, re, sys, zipfile
whl, out = sys.argv[1], sys.argv[2]
need = ("queuellm_api/__init__.py", "queuellm_api/queuellm_api.abi3.so", "queuellm_api/mlx.metallib")
try:
    z = zipfile.ZipFile(whl)
    names = z.namelist()
except Exception as e:
    print(json.dumps({"error": "not a wheel (zip archive): %s" % e})); sys.exit(0)
bad = [n for n in names if n.startswith("/") or ".." in n.split("/")]
if bad:
    print(json.dumps({"error": "unsafe member path in the wheel: %s" % bad[0]})); sys.exit(0)
missing = [n for n in need if n not in names]
if missing:
    print(json.dumps({"error": "the wheel lacks " + ", ".join(missing)})); sys.exit(0)
so = z.read("queuellm_api/queuellm_api.abi3.so")
with open(out + "/queuellm_api.abi3.so", "wb") as fh:
    fh.write(so)
version = "unknown"
meta = [n for n in names if n.endswith(".dist-info/METADATA")]
if meta:
    m = re.search(r"(?m)^Version:\s*(\S+)", z.read(meta[0]).decode("utf-8", "replace"))
    version = m.group(1) if m else version
h = hashlib.sha256()
with open(whl, "rb") as fh:
    for block in iter(lambda: fh.read(1 << 20), b""):
        h.update(block)
print(json.dumps({"so_sha256": hashlib.sha256(so).hexdigest(), "version": version, "wheel_sha256": h.hexdigest()}))
PYWHEEL
}

# QueueLLM's own preamble check: a build made while the Metal toolchain was down can exit 0 and still fail at
# runtime. The marker string must not be in the artifact.
refuse_poisoned() {  # $1 = native file
    local poison; poison="$(LC_ALL=C grep -a -c downloadComponent "$1" || true)"
    if [[ -z "$poison" ]]; then
        # grep prints a count even for zero matches; no output at all means it could not read the file.
        err "Could not read ${1} to check it for the Metal toolchain error marker (downloadComponent). Not installed."
        exit 1
    fi
    if [[ "$poison" != "0" ]]; then
        err "The build carries the Metal toolchain error marker (downloadComponent). It would fail at runtime. Not installed. See QueueLLM docs/self-hosted-runner-setup.md."
        exit 1
    fi
}

# pip-install a QueueLLM wheel from a local file, then prove the file that loads is the wheel's .so. On a mismatch
# the new install is removed and 1 is returned; the caller says what else to undo.
pip_install_wheel() {  # $1 = wheel file, $2 = sha256 of the wheel's queuellm_api.abi3.so
    if ! "$PY" -m pip install --no-index --no-deps --force-reinstall "$1"; then
        err "pip could not install $(basename -- "$1") into ${PY}. Nothing changed."
        exit 1
    fi
    local ident loaded_sha loaded_path
    ident="$(verdict_py identity --json 2>/dev/null)" || ident=""
    [[ -n "$ident" ]] || ident='{}'
    loaded_sha="$(json_field "$ident" sha256)"
    loaded_path="$(json_field "$ident" native_path)"
    if [[ "$loaded_sha" == "$2" ]]; then return 0; fi
    "$PY" -m pip uninstall -y queuellm-api >/dev/null 2>&1 || true
    if [[ -z "$loaded_sha" ]]; then
        err "Installed $(basename -- "$1"), but \`import queuellm_api\` fails in ${PY}. Removed it."
    else
        err "Installed $(basename -- "$1"), but the QueueLLM import loads ${loaded_path} (sha256 ${loaded_sha:0:12}…). Removed it."
    fi
    warn "An earlier queuellm-api in this environment was replaced and is gone too; ./arailctl deep update reinstalls the published one."
    return 1
}

# WP5 (rulings R3-a, R5-a): a source build is QueueLLM's own wheel, made by the checkout's scripts/build-wheel.sh
# (cargo --release plus mlx.metallib beside the .so), then pip-installed. A bare .so is not enough: MLX finds its
# kernels next to the binary only (sprints/2026-12-17-queuellm-api-rename/ARCHITECTURE.md §10).
cargo_build() {
    local state; state="$(repo_state)"
    if [[ "$state" != "new" ]]; then refuse_repo "$state"; exit 1; fi
    if ! command -v cargo >/dev/null 2>&1; then
        err "cargo not found — install the Rust toolchain (https://rustup.rs) and retry."
        exit 1
    fi
    if [[ ! -f "$AEROLLM_REPO/scripts/build-wheel.sh" ]]; then
        err "${AEROLLM_REPO} has crates/queuellm-api but no scripts/build-wheel.sh, which builds the wheel this ARAIL installs. Nothing was built or installed."
        exit 1
    fi
    local site; site="$(site_dir)"
    require_writable_site_dir "$site"
    # Fail before the (minutes-long) build if the package could never be the one that loads.
    check_import_target --package "$site/queuellm_api"
    info "Building QueueLLM's wheel in ${BOLD}${AEROLLM_REPO}${RST} (its scripts/build-wheel.sh: cargo --release + mlx.metallib)…"
    local log; log="$(mktemp "${TMPDIR:-/tmp}/arail-wheel-build.XXXXXX")"
    if ! ( cd "$AEROLLM_REPO" && bash scripts/build-wheel.sh ) 2>&1 | tee "$log"; then
        rm -f -- "$log"
        err "QueueLLM's scripts/build-wheel.sh failed (output above). Nothing was installed."
        exit 1
    fi
    local wheel; wheel="$(sed -n 's/^Packaged: //p' "$log" | tail -n 1)"
    rm -f -- "$log"
    [[ -n "$wheel" && "$wheel" != /* ]] && wheel="$AEROLLM_REPO/$wheel"
    if [[ -z "$wheel" || ! -f "$wheel" ]]; then
        err "scripts/build-wheel.sh finished but named no wheel file (expected a 'Packaged: <path>' line). Nothing was installed."
        exit 1
    fi
    BUILD_TMP="$(mktemp -d "${TMPDIR:-/tmp}/arail-wheel.XXXXXX")"
    trap 'rm -rf "$BUILD_TMP"' EXIT
    # pip gets a copy in a folder this script made, never a path inside the checkout: a checkout path may hold
    # spaces, quotes, a backslash or a newline (a stranger's ARAIL_AEROLLM_REPO), and pip turns paths into URLs.
    mkdir -p "$BUILD_TMP/wheel"
    cp -f -- "$wheel" "$BUILD_TMP/wheel/"
    wheel="$BUILD_TMP/wheel/$(basename -- "$wheel")"
    local facts; facts="$(wheel_facts "$wheel" "$BUILD_TMP")"
    if [[ -n "$(json_field "$facts" error)" ]]; then
        err "$(basename -- "$wheel"): $(json_field "$facts" error). Nothing was installed."
        exit 1
    fi
    local sha; sha="$(json_field "$facts" so_sha256)"
    refuse_poisoned "$BUILD_TMP/queuellm_api.abi3.so"
    info "Installing $(basename -- "$wheel") with pip…"
    pip_install_wheel "$wheel" "$sha" || exit 1
    write_build_marker "$site" "$sha" "$BUILD_TMP/queuellm_api.abi3.so" "crates/queuellm-api" "$(basename -- "$wheel")"
    info "QueueLLM installed (source build $(json_field "$facts" version), sha256 ${sha:0:12}…). ${GENERATION_HINT}"
}

# The same role as THIRD-PARTY-LICENSES/aerollm/BUNDLE.json: where this binary came from.
write_build_marker() {  # $1 = site dir, $2 = artifact sha256, $3 = artifact path, $4 = crate, $5 = wheel name (optional)
    local commit=unknown dirty=unknown status real top
    # git answers for the repository that CONTAINS the folder it is asked about. When $AEROLLM_REPO is a plain
    # folder inside another repository (the default path sits under ~/ProJects, which is one), that is the
    # parent's commit and the parent's tree state, and neither is this checkout's. Take git's answer only when
    # the repository's top level is this folder. pwd -P resolves a symlink (the compat symlink qukaizen-aerollm
    # points at qukaizen-queuellm), and git reports the real path too, so a symlink to a checkout still counts.
    real="$(cd "$AEROLLM_REPO" 2>/dev/null && pwd -P)" || real=""
    top="$(git -C "$AEROLLM_REPO" rev-parse --show-toplevel 2>/dev/null)" || top=""
    if [[ -n "$real" && "$top" == "$real" ]]; then
        commit="$(git -C "$AEROLLM_REPO" rev-parse HEAD 2>/dev/null || echo unknown)"
        # "clean" is a claim, and a git that fails (no git, an unreadable repository) is no evidence of it: unknown.
        if status="$(git -C "$AEROLLM_REPO" status --porcelain 2>/dev/null)"; then
            if [[ -n "$status" ]]; then dirty=true; else dirty=false; fi
        fi
    fi
    "$PY" - "$1/aerollm_api.build.json" "$commit" "$dirty" "$2" "$(wc -c < "$3" | tr -d ' ')" \
        "${4:-crates/queuellm-api}" "${5:-}" <<'PYMARK'
import json, sys, time
path, commit, dirty, sha, size, crate, wheel = sys.argv[1:8]
json.dump({
    "schema": "arail.aerollm-build/v1", "queuellm_commit": commit,
    "queuellm_dirty": None if dirty == "unknown" else dirty == "true",
    "crate": crate, "wheel": wheel or None, "artifact_sha256": sha, "artifact_bytes": int(size),
    "built_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "built_by": "scripts/build-aerollm.sh",
}, open(path, "w"), indent=2)
PYMARK
}

# What the F7 guard below needs to tell a source build from a binary nobody recorded: the first 7 characters of
# the QueueLLM commit in <site>/aerollm_api.build.json, printed only when that record names the file whose
# sha256 is $2. No record, not JSON, or a record of a different file prints nothing. Only 7 hex characters or
# "unknown" are ever printed, whatever the file holds, because the result goes to a terminal.
build_record_commit() {  # $1 = path of aerollm_api.build.json, $2 = sha256 of the installed file
    "$PY" -c '
import json, re, sys
try:
    m = json.load(open(sys.argv[1]))
    if m.get("artifact_sha256") == sys.argv[2]:
        c = str(m.get("queuellm_commit") or "")
        print(c[:7] if re.fullmatch("[0-9a-fA-F]{7,40}", c) else "unknown")
except Exception:
    pass
' "$1" "$2" 2>/dev/null
}

pip_install() {  # $* = extra pip args (e.g. --upgrade)
    info "Installing ${AEROLLM_PIP_SPEC} from index ${BOLD}${AEROLLM_INDEX_URL}${RST}…"
    # The private index only, never public PyPI as well: queuellm-api is not registered there,
    # so with an extra index anyone who registered it could publish a higher 1.x and pip would
    # take it (dependency confusion). The wheel declares no dependencies, so nothing else is
    # needed from PyPI (sprints/2026-12-17-queuellm-api-rename, BUILD_LOG "Security finding").
    if ! "$PY" -m pip install "$@" \
            --index-url "$AEROLLM_INDEX_URL" \
            "$AEROLLM_PIP_SPEC"; then
        err "pip could not install ${AEROLLM_PIP_SPEC} from the index."
        warn "QueueLLM wheels are macOS-arm64-only; on other platforms there's no"
        warn "matching wheel yet (CUDA backend pending). The lab runs without the"
        warn "2nd inference until then."
        exit 1
    fi
    verify_or_die
    # The file that loads must be the one pip's RECORD lists, not a different copy that wins the import.
    local ch; ch="$(verdict_py channel 2>/dev/null || true)"
    case "$ch" in
        "pip ("*) : ;;
        *)
            err "pip installed ${AEROLLM_PIP_SPEC}, but the QueueLLM import ($(deep_mod_py find 2>/dev/null || echo none)) does not load the file pip installed: ${ch:-unknown}."
            warn "Nothing here is a QueueLLM you can rely on yet. See ./arailctl deep status."
            exit 1
            ;;
    esac
    local ident sha
    ident="$(verdict_py identity --json 2>/dev/null || echo '{}')"
    sha="$("$PY" -c 'import json,sys; print(json.loads(sys.argv[1]).get("sha256",""))' "$ident")"
    info "QueueLLM installed (release wheel $(aerollm_version), sha256 ${sha:0:12}…). ${GENERATION_HINT}"
}

verify_or_die() {
    if ! import_ok; then
        err "Installed the extension but the QueueLLM import still fails: $(deep_mod_py import 2>&1 >/dev/null | tail -n 1)"
        warn "Check that $PY is the same interpreter ARAIL runs (venv mismatch?)."
        exit 1
    fi
}

# ── BUNDLED channel ───────────────────────────────────────────────────────
# Fetches a prebuilt, checksummed aerollm_api.abi3.so from an ARAIL GitHub
# Release asset (or a local tarball via AEROLLM_BUNDLE_FILE — the offline
# path) and installs it directly into platlib. No sibling source repo, no
# pip index credentials. See ARCHITECTURE.md §4.1 for the full contract.
resolve_bundle_url() {
    if [[ -n "$AEROLLM_BUNDLE_URL" ]]; then
        printf '%s\n' "$AEROLLM_BUNDLE_URL"
        return
    fi
    printf 'https://github.com/%s/releases/download/%s/aerollm-api-%s-macos-arm64.tar.gz\n' \
        "$AEROLLM_BUNDLE_REPO" "$AEROLLM_BUNDLE_TAG" "$AEROLLM_BUNDLE_TAG"
}

# WP6 (ruling R5-a): the bundle carries QueueLLM's own wheel, so the package lands exactly as the wheel lays it
# out, mlx.metallib beside the .so. The tarball, its pin and MANIFEST.json keep their names and keys (R4-a);
# MANIFEST adds format, wheel and wheel_sha256, and its sha256 stays the digest of the native .so.
bundle_install_wheel() {
    local dest_dir dest_pkg dest_marker
    dest_dir="$(site_dir)"
    require_writable_site_dir "$dest_dir"
    dest_pkg="$dest_dir/queuellm_api"
    dest_marker="$dest_dir/aerollm_api.bundle.json"

    # Guards before the tarball is fetched or opened, as for the bare-.so bundle.
    check_import_target --package "$dest_pkg"
    local have_so="$dest_pkg/queuellm_api.abi3.so" have recorded=""
    if [[ -f "$have_so" ]]; then
        have="$(sha256_of "$have_so")"
        [[ -f "$dest_marker" ]] && recorded="$("$PY" -c "import json,sys; print(json.load(open(sys.argv[1])).get('sha256',''))" "$dest_marker" 2>/dev/null || true)"
        # Idempotence: this release, installed by this channel, and it is what is there.
        if [[ "$have" == "$recorded" && "$FORCE" != "1" ]]; then
            local installed_tag
            installed_tag="$("$PY" -c "import json,sys; print(json.load(open(sys.argv[1])).get('arail_release','?'))" "$dest_marker" 2>/dev/null || echo '?')"
            if [[ "$installed_tag" == "$AEROLLM_BUNDLE_TAG" ]] && import_ok; then
                info "Bundled QueueLLM ${AEROLLM_BUNDLE_TAG} already installed (use --force to reinstall)."
                return 0
            fi
        fi
        # F7: never replace a queuellm_api this channel did not put there.
        if [[ "$have" != "$recorded" && "$FORCE" != "1" ]]; then
            local built_commit
            built_commit="$(build_record_commit "$dest_dir/aerollm_api.build.json" "$have")"
            if [[ -n "$built_commit" ]]; then
                err "a source build (QueueLLM commit ${built_commit}) is already at ${BOLD}${dest_pkg}${RST}."
            else
                err "a queuellm_api this channel did not install (for example by ./arailctl deep update) is already at ${BOLD}${dest_pkg}${RST}."
            fi
            warn "Refusing to replace it. Re-run with --force to install the bundled channel anyway."
            exit 1
        fi
    fi

    fetch_bundle
    for f in MANIFEST.json LICENSE NOTICE; do
        if [[ ! -f "$extract_dir/$f" ]]; then
            err "Bundle tarball is missing expected member: ${f}"
            exit 1
        fi
    done
    local manifest; manifest="$(cat "$extract_dir/MANIFEST.json")"
    if [[ "$(json_field "$manifest" format)" != "wheel" ]]; then
        err "The pin says this bundle holds QueueLLM's wheel, but its MANIFEST.json has no format \"wheel\". Refusing to install."
        exit 1
    fi
    local wname; wname="$(json_field "$manifest" wheel)"
    if [[ ! "$wname" =~ ^queuellm_api-[A-Za-z0-9_.+-]+\.whl$ || ! -f "$extract_dir/$wname" ]]; then
        err "MANIFEST.json names no wheel file in the bundle (wheel: \"${wname}\"). Refusing to install."
        exit 1
    fi
    local wheel="$extract_dir/$wname"
    # The wheel against MANIFEST, then the .so inside it against MANIFEST: each object digested on its own, so a
    # substituted member is caught even though the tarball as a whole matched its pin.
    local wsha; wsha="$(sha256_of "$wheel")"
    if [[ -z "$(json_field "$manifest" wheel_sha256)" || "$wsha" != "$(json_field "$manifest" wheel_sha256)" ]]; then
        err "${wname} does not match MANIFEST.json's wheel_sha256 — refusing to install."
        exit 1
    fi
    mkdir -p "$tmp/inspect"
    local facts; facts="$(wheel_facts "$wheel" "$tmp/inspect")"
    if [[ -n "$(json_field "$facts" error)" ]]; then
        err "${wname}: $(json_field "$facts" error). Refusing to install."
        exit 1
    fi
    local so_sha; so_sha="$(json_field "$facts" so_sha256)"
    if [[ -z "$(json_field "$manifest" sha256)" || "$so_sha" != "$(json_field "$manifest" sha256)" ]]; then
        err "The wheel's queuellm_api.abi3.so does not match MANIFEST.json's recorded sha256 — refusing to install."
        warn "  manifest:  $(json_field "$manifest" sha256)"
        warn "  in wheel:  ${so_sha}"
        exit 1
    fi
    # Format sanity only (Mach-O 64-bit magic), not authenticity: the binary is unsigned (docs/cli.md).
    local magic; magic="$(od -An -tx1 -N4 "$tmp/inspect/queuellm_api.abi3.so" | tr -d ' \n')"
    case "$magic" in
        cffaedfe|feedfacf) : ;;
        *)
            err "The wheel's queuellm_api.abi3.so is not a Mach-O arm64 binary (got magic bytes: ${magic}) — refusing to install."
            exit 1
            ;;
    esac

    info "Installing ${wname} → ${dest_pkg}"
    warn "queuellm_api is prebuilt native code, downloaded and executed on import. It is"
    warn "integrity-checked against the release manifest (same-origin trust), NOT"
    warn "signature-verified or sandboxed — see docs/cli.md."
    local mbackup=""
    if [[ -f "$dest_marker" ]]; then mbackup="$(mktemp "${TMPDIR:-/tmp}/arail-aerollm-prevm.XXXXXX")"; cp -f -- "$dest_marker" "$mbackup"; fi
    if ! pip_install_wheel "$wheel" "$so_sha"; then
        if [[ -n "$mbackup" ]]; then cp -f -- "$mbackup" "$dest_marker"; else rm -f -- "$dest_marker"; fi
        rm -f -- "$mbackup"
        exit 1
    fi
    cp -f "$extract_dir/MANIFEST.json" "$dest_marker"
    rm -f -- "$mbackup"
    # F5: a browser-downloaded tarball carries the quarantine attribute, and a quarantined .so fails dlopen.
    xattr -dr com.apple.quarantine "$dest_pkg" >/dev/null 2>&1 || true
    info "QueueLLM installed (bundled $(json_field "$manifest" aerollm_version), sha256 ${so_sha:0:12}…). ${GENERATION_HINT}"
}

# Download (or take AEROLLM_BUNDLE_FILE), verify the tarball against the pin, and extract it into $extract_dir.
# Shared by both bundle formats; runs only after each format's own guards.
fetch_bundle() {
    # Not `local` — an EXIT trap set inside this function still fires after
    # the function returns (bash's trap table is global), so the cleanup
    # target must still be a live variable at actual script-exit time.
    BUNDLE_TMP="$(mktemp -d "${TMPDIR:-/tmp}/arail-aerollm-bundle.XXXXXX")"
    tmp="$BUNDLE_TMP"
    trap 'rm -rf "$BUNDLE_TMP"' EXIT

    local tarball sha_expected
    if [[ -n "$AEROLLM_BUNDLE_FILE" ]]; then
        info "Using local bundle tarball: ${BOLD}${AEROLLM_BUNDLE_FILE}${RST} (offline path)."
        if [[ ! -f "$AEROLLM_BUNDLE_FILE" ]]; then
            err "AEROLLM_BUNDLE_FILE=${AEROLLM_BUNDLE_FILE} does not exist."
            exit 1
        fi
        tarball="$tmp/bundle.tar.gz"
        cp -f -- "$AEROLLM_BUNDLE_FILE" "$tarball"
        sha_expected="$AEROLLM_BUNDLE_SHA256"
        if [[ -z "$sha_expected" && -f "${AEROLLM_BUNDLE_FILE}.sha256" ]]; then
            sha_expected="$(awk '{print $1}' "${AEROLLM_BUNDLE_FILE}.sha256")"
        fi
    else
        local url; url="$(resolve_bundle_url)"
        # Security: reject any non-https scheme before curl ever runs.
        if [[ "$url" != https://* ]]; then
            err "Refusing a non-https bundle URL: ${url}"
            exit 1
        fi
        info "Downloading QueueLLM bundle from ${BOLD}${url}${RST}…"
        tarball="$tmp/bundle.tar.gz"
        if ! curl -fsSL --retry 2 -o "$tarball" -- "$url"; then
            err "Could not download the bundle asset: ${url}"
            warn "Either this ARAIL release has no bundled QueueLLM (run: ./arailctl deep status),"
            warn "or you're offline — set AEROLLM_BUNDLE_FILE to a local tarball instead."
            exit 1
        fi
        sha_expected="$AEROLLM_BUNDLE_SHA256"
        if [[ -z "$sha_expected" ]]; then
            local sha_url="${url}.sha256"
            if curl -fsSL -o "$tmp/bundle.tar.gz.sha256" -- "$sha_url" 2>/dev/null; then
                sha_expected="$(awk '{print $1}' "$tmp/bundle.tar.gz.sha256")"
            fi
        fi
    fi

    # F2: verify BEFORE any copy/install — never install unverified bytes.
    if [[ -z "$sha_expected" ]]; then
        err "No sha256 digest available (no .sha256 sidecar, no AEROLLM_BUNDLE_SHA256)."
        warn "Refusing to install an unverified artifact."
        exit 1
    fi
    local sha_actual
    sha_actual="$(sha256_of "$tarball")"
    if [[ "$sha_actual" != "$sha_expected" ]]; then
        err "Checksum mismatch — refusing to install."
        warn "  expected: ${sha_expected}"
        warn "  actual:   ${sha_actual}"
        warn "Retry, or set AEROLLM_BUNDLE_FILE to a known-good tarball."
        exit 1
    fi
    info "Checksum verified (sha256 ${sha_actual:0:12}…)."

    # Extract into a fresh dir; copy out only the four expected filenames so
    # a tarball with unexpected/`../` entries can't escape.
    extract_dir="$tmp/extract"
    mkdir -p "$extract_dir"
    if ! tar xzf "$tarball" -C "$extract_dir"; then
        err "Could not extract the bundle tarball (see tar output above)."
        warn "Likely a truncated/corrupt download or a disk-full mid-extract."
        warn "Retry, or set AEROLLM_BUNDLE_FILE to a known-good tarball."
        exit 1
    fi
}

bundle_install() {
    # F4: platform guard, before any network call.
    if [[ "$(uname -s)" != "Darwin" || "$(uname -m)" != "arm64" ]]; then
        err "The bundled QueueLLM channel is macOS-arm64-only."
        warn "The lab runs without the 2nd inference on this platform."
        exit 1
    fi

    case "$AEROLLM_BUNDLE_FORMAT" in
        wheel) bundle_install_wheel; return ;;
        so) : ;;
        *)
            err "aerollm_bundle_format must be \"wheel\" or \"so\" (got \"${AEROLLM_BUNDLE_FORMAT}\")."
            exit 2
            ;;
    esac

    local dest_dir dest_so dest_marker
    dest_dir="$(site_dir)"
    require_writable_site_dir "$dest_dir"
    dest_so="$dest_dir/aerollm_api.abi3.so"
    dest_marker="$dest_dir/aerollm_api.bundle.json"

    # A copy that `import aerollm_api` would never load is not an install. This comes first and
    # --force does not skip it: a package directory or a PYTHONPATH entry already wins.
    check_import_target "$dest_so"

    # F7: never shadow a maintainer's DEV/RELEASE install that got there by
    # some other channel — only a channel that left the provenance marker
    # (i.e. a previous bundled install) is safe to silently overwrite.
    if [[ -f "$dest_so" && ! -f "$dest_marker" && "$FORCE" != "1" ]]; then
        # A source build has a record of its own (aerollm_api.build.json). Say so when it names this very file,
        # so the refusal does not claim there is none.
        local built_commit
        built_commit="$(build_record_commit "$dest_dir/aerollm_api.build.json" "$(sha256_of "$dest_so")")"
        if [[ -n "$built_commit" ]]; then
            err "a source build (QueueLLM commit ${built_commit}) is already at ${BOLD}${dest_so}${RST}."
        else
            err "an aerollm_api.abi3.so with no install record is already at ${BOLD}${dest_so}${RST}."
        fi
        warn "Refusing to overwrite it. Re-run with --force to install the bundled channel anyway."
        exit 1
    fi

    # Idempotence: same release already installed via this channel → no-op.
    if [[ -f "$dest_marker" && "$FORCE" != "1" ]]; then
        local installed_tag
        installed_tag="$("$PY" -c "import json; print(json.load(open('$dest_marker')).get('arail_release','?'))" 2>/dev/null || echo '?')"
        if [[ "$installed_tag" == "$AEROLLM_BUNDLE_TAG" ]] && import_ok; then
            info "Bundled QueueLLM ${AEROLLM_BUNDLE_TAG} already installed (use --force to reinstall)."
            return 0
        fi
    fi

    fetch_bundle
    # A wheel bundle under a pin that says "so" (or none): say so plainly rather than "missing member".
    if [[ "$("$PY" -c "import json; print(json.load(open('$extract_dir/MANIFEST.json')).get('format',''))" 2>/dev/null)" == "wheel" ]]; then
        err "This bundle holds QueueLLM's wheel, but the pin says it is a bare .so (aerollm_bundle_format is not \"wheel\")."
        warn "Set [tool.arail.package-sources] aerollm_bundle_format = \"wheel\" with this tag, or AEROLLM_BUNDLE_FORMAT=wheel."
        exit 1
    fi
    for f in aerollm_api.abi3.so MANIFEST.json LICENSE NOTICE; do
        if [[ ! -f "$extract_dir/$f" ]]; then
            err "Bundle tarball is missing expected member: ${f}"
            exit 1
        fi
    done

    # Q1/Q5: verify the extracted .so against MANIFEST.json's own sha256
    # (travels inside the sha256-verified tarball, so this catches a
    # tarball-vs-member substitution the tarball-level checksum alone can't
    # — the two objects are digested independently). Fail closed if the
    # manifest doesn't carry one; a bundle producer must always emit it.
    local so_sha_expected so_sha_actual
    so_sha_expected="$("$PY" -c "import json; print(json.load(open('$extract_dir/MANIFEST.json')).get('sha256',''))" 2>/dev/null || echo '')"
    so_sha_actual="$(sha256_of "$extract_dir/aerollm_api.abi3.so")"
    if [[ -z "$so_sha_expected" || "$so_sha_actual" != "$so_sha_expected" ]]; then
        err "aerollm_api.abi3.so does not match MANIFEST.json's recorded sha256 — refusing to install."
        warn "  manifest:  ${so_sha_expected:-<missing>}"
        warn "  extracted: ${so_sha_actual}"
        exit 1
    fi

    # Q5: cheap format sanity check before copying into site-packages —
    # this is NOT an authenticity or codesign check (the binary is
    # unsigned; see docs/cli.md). It only catches a payload that isn't
    # even the right kind of file. Mach-O 64-bit magic, either byte order
    # (MH_MAGIC_64 / MH_CIGAM_64) — no `file`/`lipo` dependency required.
    local magic
    magic="$(od -An -tx1 -N4 "$extract_dir/aerollm_api.abi3.so" | tr -d ' \n')"
    case "$magic" in
        cffaedfe|feedfacf) : ;;  # Mach-O 64-bit, little/big-endian
        *)
            err "aerollm_api.abi3.so is not a Mach-O arm64 binary (got magic bytes: ${magic}) — refusing to install."
            exit 1
            ;;
    esac

    # F5: quarantine xattr (browser-downloaded tarball) — best-effort strip
    # before verify, since a quarantined .so fails dlopen under Gatekeeper.
    xattr -d com.apple.quarantine "$extract_dir/aerollm_api.abi3.so" >/dev/null 2>&1 || true

    info "Installing → ${dest_so}"
    warn "aerollm_api.abi3.so is prebuilt native code, downloaded and executed on"
    warn "import. It is integrity-checked against the release manifest (same-origin"
    warn "trust), NOT signature-verified or sandboxed — see docs/cli.md."
    local backup="" mbackup=""
    if [[ -f "$dest_so" ]]; then backup="$(mktemp "${TMPDIR:-/tmp}/arail-aerollm-prev.XXXXXX")"; cp -f -- "$dest_so" "$backup"; fi
    if [[ -f "$dest_marker" ]]; then mbackup="$(mktemp "${TMPDIR:-/tmp}/arail-aerollm-prevm.XXXXXX")"; cp -f -- "$dest_marker" "$mbackup"; fi
    cp -f "$extract_dir/aerollm_api.abi3.so" "$dest_so"
    cp -f "$extract_dir/MANIFEST.json" "$dest_marker"

    # The file that loads must be the file we verified against MANIFEST.json. A bundle that does not
    # import at all is the same case (nothing loads, so no sha256 matches): verify_loaded puts the
    # previous .so and its install record back, or removes the new ones when there was no previous
    # install. (A separate "if the import fails, delete both files" check used to sit here and ran
    # first, which left a user whose old bundle worked with no deep runtime at all.)
    verify_loaded "$dest_so" "$so_sha_actual" "$backup" "$dest_marker" "$mbackup"
    rm -f -- "$backup" "$mbackup"
    local ver; ver="$("$PY" -c "import json; print(json.load(open('$dest_marker')).get('aerollm_version','unknown'))" 2>/dev/null || echo unknown)"
    info "QueueLLM installed (bundled ${ver}, sha256 ${so_sha_actual:0:12}…). ${GENERATION_HINT}"
}

# ── channel detection (for auto's rule 2) ──────────────────────────────────
_release_creds_configured() {
    [[ -n "${PIP_INDEX_URL:-}" || -n "${PIP_EXTRA_INDEX_URL:-}" ]] && return 0
    [[ "$AEROLLM_INDEX_URL" != "https://pypi.qukaizen.com/simple/" ]] && return 0
    [[ -f "$HOME/.netrc" ]] && grep -q "pypi.qukaizen.com" "$HOME/.netrc" 2>/dev/null && return 0
    return 1
}

# The refusal an `auto` run prints for a checkout it cannot build: no silent switch of channel.
auto_refuse() {  # $1 = state (old | none)
    refuse_repo "$1"
    warn "Not switching to another channel on my own. Prebuilt instead: ./arailctl deep install (or AEROLLM_CHANNEL=bundle)."
    exit 1
}

case "$MODE" in
    status)
        state="$(repo_state)"
        info "QueueLLM (2nd inference) status"
        printf '    repo:         %s\n' "$AEROLLM_REPO"
        case "$state" in
            new)     printf '    crate:        crates/queuellm-api; deep rebuild builds its wheel (scripts/build-wheel.sh)\n' ;;
            old)     printf '    crate:        crates/aerollm-api, the pre-rename crate (QueueLLM 1.0.x); deep rebuild refuses it\n' ;;
            none)    printf '    crate:        neither crates/queuellm-api nor crates/aerollm-api; deep rebuild cannot build this checkout\n' ;;
            no-repo) printf '    crate:        no checkout at that path\n' ;;
        esac
        printf '    index:        %s\n' "$AEROLLM_INDEX_URL"
        printf '    python:       %s\n' "$PY"
        verdict_py status || printf '    import:       could not run arail.deep_verdict under %s\n' "$PY"
        pressure="${ARAIL_AEROLLM_BG_PRESSURE_PCT:-0.60 (default)}"
        printf '    bg pressure:  %s\n' "$pressure"
        # the number is taught: what it is, its bar and why, what out of range means, where the fault lives
        printf '                  %s: the Metal memory-pressure ceiling above which background deep work waits. Bar: below it background deep may run; ARAIL_AEROLLM_BG_PRESSURE_PCT changes it (clamped 0.30 to 0.75, because the hard chat guard sits at 0.75). Out of range: above it agents use the fast model (reason deferred_now). Fault lives in: memory pressure on this Mac, not QueueLLM.\n' "$pressure"
        exit 0
        ;;
    build)
        cargo_build
        ;;
    update)
        pip_install --upgrade
        ;;
    bundle)
        bundle_install
        ;;
    auto)
        case "${AEROLLM_CHANNEL:-}" in
            dev)     cargo_build ;;
            release) pip_install ;;
            bundle)  bundle_install ;;
            "")
                state="$(repo_state)"
                case "$state" in
                    new)
                        info "Local sibling repo found → building from source (dev channel)."
                        cargo_build
                        ;;
                    old|none)
                        auto_refuse "$state"
                        ;;
                    *)
                        if _release_creds_configured; then
                            info "Release-index credentials configured → installing the published wheel (release channel)."
                            pip_install
                        else
                            info "No QueueLLM checkout, no release credentials → installing the bundled binary (bundled channel)."
                            bundle_install
                        fi
                        ;;
                esac
                ;;
            *)
                err "AEROLLM_CHANNEL must be one of: dev | release | bundle"
                exit 2
                ;;
        esac
        ;;
    *)
        err "mode must be one of: auto | build | update | bundle | status"
        exit 2
        ;;
esac
