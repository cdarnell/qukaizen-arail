"""A fake QueueLLM checkout for the source channel (sprints/2026-12-17-queuellm-api-rename, WP5).

``deep rebuild`` runs the checkout's own ``scripts/build-wheel.sh`` and pip-installs the wheel it names
(rulings R3-a, R5-a). The fake checkout has ``crates/queuellm-api`` and a stub ``scripts/build-wheel.sh``
that writes ``target/release/libqueuellm_api.dylib`` and a real, pip-installable wheel laid out like
QueueLLM's: ``queuellm_api/{__init__.py, queuellm_api.abi3.so, mlx.metallib}``. The ``.so`` is whatever bytes
``FAKE_CARGO_ARTIFACT`` holds; the package's ``__init__`` registers it as the native module, so
``arail.deep_verdict`` identifies it by sha256 with no compiled code.

Knobs, read from the environment at build time (B) or import time (I):

* ``FAKE_CARGO_LOG`` (B): the stub appends one line per run (``cargo_ran``-style checks).
* ``FAKE_CARGO_ARTIFACT`` (B): the bytes of the native module.
* ``FAKE_WHEEL_FAIL`` (B): the build exits 1.
* ``FAKE_WHEEL_NO_METALLIB`` (B): the wheel lacks ``mlx.metallib``.
* ``FAKE_WHEEL_SILENT`` (B): no ``Packaged:`` line.
* ``FAKE_NATIVE_FILE`` (I): the native module claims to be this file instead (a different binary loads).
* ``FAKE_IMPORT_FAILS`` (I): importing the package raises.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

INIT = '''\
import os, sys, types
__version__ = "{version}"
if os.environ.get("FAKE_IMPORT_FAILS"):
    raise ImportError("fake native module refused to load")
class Runtime:
    pass
_n = types.ModuleType(__name__ + ".queuellm_api")
_n.__file__ = os.environ.get("FAKE_NATIVE_FILE") or os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "queuellm_api.abi3.so")
sys.modules[_n.__name__] = _n
'''

BUILDER = '''\
import base64, hashlib, os, sys, zipfile
INIT = {init!r}
art = open(os.environ["FAKE_CARGO_ARTIFACT"], "rb").read()
os.makedirs("target/release", exist_ok=True)
with open("target/release/libqueuellm_api.dylib", "wb") as fh:
    fh.write(art)
if os.environ.get("FAKE_WHEEL_FAIL"):
    print("x cargo build failed (fake)", file=sys.stderr)
    sys.exit(1)
ver = "{version}"
di = "queuellm_api-%s.dist-info" % ver
members = {{"queuellm_api/__init__.py": INIT.format(version=ver).encode(), "queuellm_api/queuellm_api.abi3.so": art}}
if not os.environ.get("FAKE_WHEEL_NO_METALLIB"):
    members["queuellm_api/mlx.metallib"] = b"kernels-" + ver.encode()
members[di + "/METADATA"] = ("Metadata-Version: 2.1\\nName: queuellm_api\\nVersion: %s\\n" % ver).encode()
members[di + "/WHEEL"] = b"Wheel-Version: 1.0\\nGenerator: fake\\nRoot-Is-Purelib: false\\nTag: py3-none-any\\n"
def rec(n, b):
    d = base64.urlsafe_b64encode(hashlib.sha256(b).digest()).rstrip(b"=").decode()
    return "%s,sha256=%s,%d" % (n, d, len(b))
members[di + "/RECORD"] = ("\\n".join([rec(n, b) for n, b in members.items()] + [di + "/RECORD,,"]) + "\\n").encode()
os.makedirs("dist", exist_ok=True)
name = "dist/queuellm_api-%s-py3-none-any.whl" % ver
with zipfile.ZipFile(name, "w") as z:
    for n, b in members.items():
        z.writestr(n, b)
if not os.environ.get("FAKE_WHEEL_SILENT"):
    print("Packaged: " + name)
'''

BUILD_WHEEL_SH = '''#!/usr/bin/env bash
set -euo pipefail
echo "$PWD :: build-wheel.sh $*" >> "${{FAKE_CARGO_LOG:?}}"
exec "{python}" "$(dirname "$0")/_fake_build_wheel.py"
'''


def make_checkout(repo: Path, crate: "str | None", *, git: bool = True, dirty: bool = False,
                  version: str = "1.2.0", build_script: bool = True) -> Path:
    """A QueueLLM checkout at *repo*. *crate* is ``queuellm-api``, ``aerollm-api``, both (``"both"``) or None."""
    repo.mkdir(parents=True)
    (repo / ".gitignore").write_text("target/\ndist/\n")
    crates = {"both": ["queuellm-api", "aerollm-api"], None: []}.get(crate, [crate])
    for c in crates:
        (repo / "crates" / c).mkdir(parents=True)
        (repo / "crates" / c / "Cargo.toml").write_text('[package]\nname = "x"\n')
    (repo / "NOTICE").write_text("QueueLLM NOTICE\n")
    if build_script and "queuellm-api" in crates:
        scripts = repo / "scripts"
        scripts.mkdir()
        (scripts / "_fake_build_wheel.py").write_text(BUILDER.format(init=INIT, version=version))
        sh = scripts / "build-wheel.sh"
        sh.write_text(BUILD_WHEEL_SH.format(python=sys.executable))
        sh.chmod(0o755)
    if git:
        for cmd in (["init", "-q"], ["add", "-A"],
                    ["-c", "user.email=t@t.test", "-c", "user.name=t", "commit", "-q", "--allow-empty", "-m", "i"]):
            subprocess.run(["git", *cmd], cwd=repo, check=True, capture_output=True)
        if dirty:
            (repo / "uncommitted.txt").write_text("x\n")
    return repo
