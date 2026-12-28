# Third-party component: QueueLLM (formerly AeroLLM)

ARAIL's `deep` (maximus-tier) inference backend can be satisfied by a
prebuilt, checksummed QueueLLM Python extension published as a binary asset
on **ARAIL's own** GitHub Releases
(`https://github.com/cdarnell/qukaizen-arail/releases`). From ARAIL `v1.2.0`
the asset carries QueueLLM's own wheel (`queuellm_api`: the native
`queuellm_api.abi3.so`, its `mlx.metallib` kernels and `__init__.py`). The
`v1.1.0` asset carried the pre-rename bare `aerollm_api.abi3.so`. This
directory keeps its `aerollm` name (ruling R4-a of
`sprints/2026-12-17-queuellm-api-rename`) and carries the Apache-2.0
compliance material that redistribution requires.

- **Component:** QueueLLM Runtime (`queuellm-api` wheel; `aerollm-api`
  before the rename)
- **Upstream:** a private source repository (not publicly browsable at this
  time — the compiled binary is what's redistributed, not the source; the
  maintainer may open the source repository in the future)
- **License:** Apache License, Version 2.0 — see [`LICENSE`](./LICENSE).
  This is the full, standard Apache-2.0 license text (verbatim from
  `apache.org/licenses/LICENSE-2.0.txt`), not a copy of upstream's own
  `LICENSE` file — upstream's is only the header boilerplate + copyright
  line, not the full ~200-line license, so a byte-for-byte copy of it would
  not satisfy Apache-2.0 §4(a)'s "give recipients a copy of this License."
- **Notice:** see [`NOTICE`](./NOTICE), a verbatim copy of QueueLLM's NOTICE
  at the commit named in `BUNDLE.json`. It credits the MIT-licensed reference
  implementations parts of QueueLLM's model code were translated from
  (mlx-examples and mlx-lm, mlx-vlm, mlx-rs). Their licence texts are in
  [`LICENSES-THIRD-PARTY.md`](./LICENSES-THIRD-PARTY.md), a verbatim copy of
  QueueLLM's file at the same commit. Both ship inside the bundle tarball, read
  from that commit's git objects by `scripts/package-aerollm-bundle.sh`.
- **What's shipped:** QueueLLM's own wheel, built by its
  `scripts/build-wheel.sh` at a single named commit and packaged unmodified
  (byte-identical to the file QueueLLM's private index serves). `BUNDLE.json`
  in this directory records the commit, whether the build tree was clean, the
  wheel's sha256 and the native `.so`'s sha256, for the version currently
  pinned in `pyproject.toml`'s `[tool.arail.package-sources]
  aerollm_bundle_tag`.
- **Modifications:** none. ARAIL never rewrites the wheel or the `.so` bytes —
  the ad-hoc code signature embedded on macOS arm64 would not survive a
  rewrite, and doing so would also break the Apache-2.0 §4(b) "no
  modifications" claim.
- **Where source may be obtained:** Apache-2.0 imposes no source-provision
  obligation on Object-form redistribution. Source access, if and when it
  opens up, will be announced from the QueueLLM project itself, not from
  this file — do not assume a URL here is current.
- **Warranty / liability:** as with all Apache-2.0 software, QueueLLM is
  provided "AS IS", WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, express
  or implied. See `LICENSE` §7 and §8 for the full disclaimer and
  limitation of liability.

## How this material stays in sync with the shipped binary

`BUNDLE.json` in this directory must match the `MANIFEST.json` baked into
the tarball attached to the ARAIL release named by
`[tool.arail.package-sources] aerollm_bundle_tag` in `pyproject.toml`. A
repo-level test (`tests/test_aerollm_bundle_compliance.py`) asserts the two
agree on `aerollm_commit`; if a maintainer refreshes the binary without
refreshing this directory, that test fails the build rather than silently
drifting. See `docs/releasing.md` for the manual refresh checklist.

## Licence coexistence

ARAIL itself is MIT-licensed (see the repo root `LICENSE`). QueueLLM is
Apache-2.0. This directory is a clearly-delineated third-party component;
shipping it does not relicense ARAIL and the two licenses do not conflict.
