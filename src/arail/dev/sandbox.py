"""``sandbox-exec`` profile and runner: the boundary around every subprocess the dev agent starts.

The egress guard does not see subprocesses, and an argv allowlist is not enough, because the model
edits source and the acceptance command runs it. So prepare, ``run_check``, acceptance and the
verifier all run under a generated profile:

* no network at all (``deny network*``), which includes the local Ollama socket, and no mach lookup of the keychain,
  LaunchServices, Apple Events, pasteboard or URL-session services (``MACH_DENY``; other mach services stay open);
* writes only inside the task worktree (minus ``.git``) and a per-task temp dir;
* no reads of file contents in the workspace folder except the worktree and the allowlisted repos (a
  ``stat`` still works, because pytest and git stat every entry of a directory), nor of
  the credential files and directories under ``$HOME`` named in ``HOME_DENY`` (``.ssh``, ``.aws``, ``.config``,
  ``Library/Keychains``, ``.gnupg``, ``.claude``, ``.npmrc``, ...: a deny list, the rest of ``$HOME`` is readable);
  secret-shaped files (``.env*``, ``secrets.env``, ``*.pem``, ``*.key``, ``id_*``, ``portal*.token``)
  and ``lab/data`` are denied inside the allowed trees (``.env.example`` and its sibling templates are
  readable: they are committed, and tests read them); ``qukaizen-pipeline`` is denied last, twice: under the
  workspace root and, by name, anywhere on the machine.

The workspace root is one function (``policy.workspace_for``), never ``repo.path.parent``.

The loop's own ``git commit`` runs outside the sandbox: the loop is trusted code, the model's
processes are not. ``sandbox-exec`` is deprecated by Apple (assumption A4) and macOS only; without
it, ``arailctl dev`` exits 5. A separate OS user or container is S3.
"""
from __future__ import annotations

import hashlib
import os
import shutil
import signal
import subprocess
import sys
import re
import tempfile
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from arail.dev.policy import PIPELINE_NAME

SANDBOX_EXEC = "/usr/bin/sandbox-exec"
OUTPUT_CAP_BYTES = 1_000_000

# A deny list over $HOME, not an allowlist: everything under $HOME that is not named here is readable (review S2; the
# allowlist form is BACKLOG SF11, trigger "before S3"). ``.config`` is denied whole: it holds gh, gcloud and most CLIs' tokens.
HOME_DENY = (".ssh", ".aws", ".config", "Library/Keychains", ".gnupg", ".claude", ".claude.json", ".netrc", ".git-credentials",
             ".npmrc", ".pypirc", ".docker", ".kube", ".azure", ".oci", ".terraform.d", ".zsh_history", ".bash_history")
SECRET_REGEXES = ("(.*/)?[.]env[^/]*$", "(.*/)?secrets[.]env$", "(.*/)?[^/]*[.]pem$", "(.*/)?[^/]*[.]key$",
                  "(.*/)?id_[^/]*$", "(.*/)?portal[^/]*[.]token$")
TOOLCHAIN_DIRS = (".venv", "node_modules")
TEMPLATE_ENV = "(.*/)?[.]env[.](example|sample|template|dist)$"      # committed templates, not secrets

# Secret-shaped names that stay unreadable even inside a toolchain directory. ``*.pem``, ``*.key`` and ``id_*`` do not:
# certifi's cacert.pem and Python modules named ``id_*`` live there and tests read them.
TOOLCHAIN_SECRET_REGEXES = ("(.*/)?[.]env[^/]*$", "(.*/)?secrets[.]env$", "(.*/)?portal[^/]*[.]token$")

# Mach services that ``(allow default)`` leaves open and that reach outside the sandbox: the keychain daemon, LaunchServices
# (``open`` starts a browser outside the sandbox, which has a network), Apple Events (``osascript`` can drive Terminal or
# Finder), the pasteboard and the system URL-session daemon. Chosen by lookup, and proven by the tests to leave pytest, node,
# git, ``getpwuid`` and the sandbox self-test working. Every other mach service stays reachable: see docs/dev-agent.md.
MACH_DENY = ('(global-name "com.apple.SecurityServer") (global-name "com.apple.security.agent") '
             '(global-name-prefix "com.apple.securityd") (global-name "com.apple.ctkd.token-client") '
             '(global-name-prefix "com.apple.coreservices.") (global-name-prefix "com.apple.lsd.") '
             '(global-name "com.apple.CoreServices.coreservicesd") (global-name "com.apple.pasteboard.1") '
             '(global-name-prefix "com.apple.nsurlsessiond") (global-name "com.apple.networkserviceproxy.fetch-token")')

# Non-file operations that ``(allow default)`` leaves open and that act outside the sandbox without a file write: a user preference
# written through cfprefsd (``defaults write``, QA2-M5), an Apple Event, a LaunchServices open, a launchd job, NVRAM,
# distributed notifications. Denied by operation, and proven by the tests to leave python, pytest, node, git and the self-test working.
# Left open on purpose, named in docs/dev-agent.md: ``user-preference-read`` (the plists are readable files anyway), ``iokit-open``
# (Metal and hardware queries), ``system-socket``, ``sysctl-write`` (denying it breaks ``os.uname()``; a non-root sysctl write is refused by the kernel anyway), ``darwin-notification-post``, and every other mach service not in MACH_DENY.
OP_DENY = ("(deny user-preference-write) (deny appleevent-send) (deny lsopen) (deny job-creation) "
           "(deny nvram-set) (deny nvram-delete) (deny distributed-notification-post)")

NO_PATH = '(literal "/nonexistent-arail-dev-placeholder")'      # an empty rule list is not valid SBPL; this matches nothing

TEMPLATE = """(version 1)
(allow default)
(deny network*)
(deny mach-lookup {MACH_DENY})
{OP_DENY}
(deny signal)
(allow signal (target same-sandbox))
(deny file-write*)
(allow file-write* (subpath "{WORKTREE}") (subpath "{TMP}") (literal "/dev/null") (literal "/dev/tty") (subpath "/dev/fd"))
(deny file-write* (subpath "{WORKTREE}/.git"))
(deny file-read-data (subpath "{WORKSPACE}"))
(allow file-read-data (subpath "{WORKTREE}") {ALLOWED_READS})
(deny file-read-data {SECRET_RULES})
(allow file-read-data {TOOLCHAIN_RULES})
(deny file-read-data {TOOLCHAIN_SECRET_RULES})
(allow file-read-data {TEMPLATE_RULES})
(deny file-read-data {LAB_DATA_RULES})
(deny file-read-data {HOME_RULES})
(deny file-read-data (subpath "{WORKSPACE}/{PIPELINE}"))
(deny file-read-data (regex #"/{PIPELINE}(/|$)"))
"""


def available() -> bool:
    return sys.platform == "darwin" and os.access(SANDBOX_EXEC, os.X_OK)


def _q(p: object) -> str:
    return str(p).replace("\\", "\\\\").replace('"', '\\"')


def _re_path(p: object) -> str:
    """A path as a regex literal with no backslashes (SBPL string rules): metacharacters become ``[c]``."""
    out = []
    for ch in str(p):
        if ch in "[]\\\"":
            raise ValueError(f"path {p!r} has a character the sandbox profile cannot quote")
        out.append(f"[{ch}]" if ch in ".+()^$|?*{}" else ch)
    return "".join(out)


def template_digest() -> str:
    """Digest of the rules with the machine's paths left as placeholders (pinned in the task record)."""
    blob = "\n".join([TEMPLATE, MACH_DENY, OP_DENY, *HOME_DENY, *SECRET_REGEXES, *TOOLCHAIN_SECRET_REGEXES, *TOOLCHAIN_DIRS, TEMPLATE_ENV,
                      PIPELINE_NAME])
    return "sha256:" + hashlib.sha256(blob.encode()).hexdigest()


def profile_text_digest(text: str) -> str:
    """Digest of the rendered profile text that actually ran (machine paths included), kept in the record's ``environment``."""
    return "sha256:" + hashlib.sha256(text.encode()).hexdigest()


def render_profile(*, worktree: Path, tmp: Path, workspace: Path, allowed_repos: list[Path],
                   home: Optional[Path] = None) -> str:
    rp = lambda p: Path(os.path.realpath(p))  # noqa: E731 - sandbox paths must be real paths
    wt, tmpd, ws = rp(worktree), rp(tmp), rp(workspace)
    home = rp(home or Path.home())
    repos = [rp(r) for r in allowed_repos]
    trees = [wt, *repos]
    sub = lambda p: f'(subpath "{_q(p)}")'  # noqa: E731
    secret = " ".join(f'(regex #"^{_re_path(t)}/{r}")' for t in trees for r in SECRET_REGEXES)
    templates = " ".join(f'(regex #"^{_re_path(t)}/{TEMPLATE_ENV}")' for t in trees)
    toolchain = " ".join(sub(t / d) for t in repos for d in TOOLCHAIN_DIRS)
    tc_secret = " ".join(f'(regex #"^{_re_path(t / d)}/{r}")' for t in repos for d in TOOLCHAIN_DIRS for r in TOOLCHAIN_SECRET_REGEXES)
    lab = " ".join(sub(t / "lab" / "data") for t in trees)
    homes = " ".join(sub(home / h) for h in HOME_DENY)
    return TEMPLATE.format(
        WORKTREE=_q(wt), TMP=_q(tmpd), WORKSPACE=_q(ws), PIPELINE=PIPELINE_NAME,
        ALLOWED_READS=" ".join(sub(r) for r in repos),
        SECRET_RULES=secret, TEMPLATE_RULES=templates, TOOLCHAIN_RULES=toolchain or NO_PATH,
        TOOLCHAIN_SECRET_RULES=tc_secret or NO_PATH, LAB_DATA_RULES=lab, HOME_RULES=homes, MACH_DENY=MACH_DENY, OP_DENY=OP_DENY)


@dataclass
class SandboxResult:
    rc: int
    output: str
    timed_out: bool
    seconds: float
    truncated: bool = False
    survivors: int = 0                  # processes still carrying the run token after the sweep deadline (QA2-M6)


RUN_TOKEN_ENV = "ARAIL_DEV_RUN_TOKEN"
SWEEP_DEADLINE_S = 3.0


SWEEP_QUIET_SCANS = 3                   # consecutive empty scans that end a sweep (QA3-L1)


def _ps(args: list[str]) -> str:
    try:
        r = subprocess.run(["/bin/ps", *args], capture_output=True, text=True, timeout=20, stdin=subprocess.DEVNULL, errors="replace")
    except (OSError, subprocess.SubprocessError):
        return ""
    return r.stdout


_UNREADABLE = re.compile(r"^\([^()\s]+\)$")


def _tagged(token: str, since_pid: Optional[int] = None) -> dict[int, int]:
    """``{pid: process group}`` of every process (other than ours) the sweep must kill.

    1. A process whose *environment* carries ``ARAIL_DEV_RUN_TOKEN=<token>``. ``ps -E`` prints argv and then the environment on one line,
       and the two cannot be told apart by position. So a process counts only if the exact word occurs more often in its ``-E`` line than
       in its plain ``ps`` command line: one copy more means one copy in the environment, and a process that merely has the word in its
       argv (QA3-L3) is never touched. A process that has the word in both is still found.
    2. When ``since_pid`` is given (the pid of the run's sandboxed child): an orphan (ppid 1) of ours, in a process group born after
       that child, whose command line ``ps`` cannot read (it prints ``(Python)``). A process that forks without exec every few
       milliseconds is such a process; ``ps`` lists it with no environment, so no token can be seen (QA3-L1). This rule kills on
       circumstance, not on the token, and is the one place the sweep does so."""
    needle = re.compile(r"(?:^|\s)" + re.escape(f"{RUN_TOKEN_ENV}={token}") + r"(?=\s|$)")
    cand: dict[int, tuple[int, int]] = {}
    hits: dict[int, int] = {}
    me, mypg, uid = os.getpid(), os.getpgrp(), os.getuid()
    for ln in _ps(["-E", "-ww", "-A", "-o", "pid=,ppid=,pgid=,uid=,command="]).splitlines():
        parts = ln.strip().split(None, 4)
        if len(parts) < 4 or not all(x.isdigit() for x in parts[:4]) or int(parts[0]) == me:
            continue
        pid, ppid, pgid, puid = (int(x) for x in parts[:4])
        cmd = parts[4] if len(parts) == 5 else ""
        n = len(needle.findall(cmd))
        if n:
            cand[pid] = (pgid, n)
        elif (since_pid and ppid == 1 and puid == uid and pgid > since_pid and pgid != mypg and _UNREADABLE.match(cmd)):
            hits[pid] = pgid
    if cand:
        argv_copies: dict[int, int] = {}
        for ln in _ps(["-ww", "-A", "-o", "pid=,command="]).splitlines():
            head, _, rest = ln.strip().partition(" ")
            if head.isdigit() and int(head) in cand:
                argv_copies[int(head)] = len(needle.findall(rest))
        hits.update({pid: pg for pid, (pg, n) in cand.items() if pid in argv_copies and n > argv_copies[pid]})
    return hits


def _tagged_pids(token: str) -> list[int]:
    return sorted(_tagged(token))


def _kill_hit(pid: int, pgid: int) -> None:
    """SIGKILL a process and, when it leads or shares a group of its own, that group: a process that re-forks every few milliseconds is
    missed by any snapshot of pids, but its descendants keep the group of the first one (QA3-L1)."""
    for fn, target in ((os.killpg, pgid), (os.kill, pid)):
        if fn is os.killpg and not (pgid > 1 and pgid != os.getpgrp()):
            continue
        try:
            fn(target, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass


def sweep(token: str, deadline_s: float = SWEEP_DEADLINE_S, since_pid: Optional[int] = None) -> int:
    """SIGKILL every process that carries ``token`` in its environment, with its process group, scanning again and again until
    ``SWEEP_QUIET_SCANS`` scans in a row find none or ``deadline_s`` passes. Returns 0 only when the sweep ended quiet; otherwise the
    number of processes the last scan that found any listed (not confirmed gone). Runs outside the sandbox, where the signal rule does not apply.

    Not covered: a process that scrubs its own environment (``execve`` with ``env={}``) and detaches carries no token; a process that
    forks faster than ``ps`` can list it may be killed only by luck of timing. The caller's bound is that a late write is found later
    (``worktree.is_clean``), not that none happens."""
    end = time.monotonic() + deadline_s
    quiet, last = 0, 0
    while True:
        hits = _tagged(token, since_pid)
        if hits:
            quiet, last = 0, len(hits)
            for pid, pg in hits.items():
                _kill_hit(pid, pg)
        else:
            quiet += 1
            if quiet >= SWEEP_QUIET_SCANS:
                return 0
        if time.monotonic() >= end:
            return last                      # the deadline came before a quiet streak: the last hits are not confirmed gone
        time.sleep(0.02)


def _kill_group(proc: "subprocess.Popen") -> None:
    """SIGKILL the child's whole process group (it was started with ``start_new_session``) and reap it."""
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass
    proc.wait()


def run_sandboxed(argv: list[str], *, cwd: Path, profile_text: str, env: dict[str, str],
                  timeout_s: float, out_dir: Path) -> SandboxResult:
    """Run ``argv`` under the profile in its own process group; kill the group on timeout or on any interrupt.

    The profile is handed to ``sandbox-exec -p`` from memory (QA-H1): no file that model-run code can write is ever read as
    policy, so what ran is exactly ``profile_text``. Output (stdout and stderr merged) goes to a file in ``out_dir``, which
    the profile does not make writable, and is capped at 1 MB keeping the tail. The child holds the open descriptor, so
    "the code under test rewrites its own captured output" is the same power as printing it, which it already has (QA INFO I-2)."""
    out_path = Path(out_dir) / f".out-{os.getpid()}-{time.monotonic_ns()}"
    t0 = time.monotonic()
    timed_out = False
    token = env.get(RUN_TOKEN_ENV, "")
    survivors = 0
    with open(out_path, "wb") as fh:
        try:
            proc = subprocess.Popen([SANDBOX_EXEC, "-p", profile_text, *argv], cwd=str(cwd), env=env,
                                    stdout=fh, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                    start_new_session=True)
        except OSError as exc:
            return SandboxResult(127, f"could not start: {exc}", False, 0.0)
        try:
            rc = proc.wait(timeout=timeout_s)
        except subprocess.TimeoutExpired:
            timed_out = True
            _kill_group(proc)
            rc = 124
        except BaseException:                      # KeyboardInterrupt, SystemExit: the child must not outlive the record (QA-M2)
            _kill_group(proc)
            if token:
                sweep(token, since_pid=proc.pid)
            out_path.unlink(missing_ok=True)
            raise
        if token:                                  # QA2-M6: a grandchild that left the group (setsid) must not outlive the run either
            survivors = sweep(token, since_pid=proc.pid)
    data = out_path.read_bytes()
    out_path.unlink(missing_ok=True)
    truncated = len(data) > OUTPUT_CAP_BYTES
    text = data[-OUTPUT_CAP_BYTES:].decode("utf-8", "replace")
    if survivors:
        text += f"\n[harness] {survivors} process(es) of this run could not be killed and may still write into the worktree\n"
    return SandboxResult(rc, text, timed_out, round(time.monotonic() - t0, 3), truncated, survivors)


_SELF_TEST = r"""
import errno, socket, sys
def denied(fn):
    try:
        fn()
    except PermissionError:
        return True
    except OSError as e:
        return e.errno in (errno.EPERM, errno.EACCES)
    return False
ws = sys.argv[1]
ok = {
  "network": denied(lambda: socket.create_connection(("127.0.0.1", 9), timeout=2)),
  "write_outside": denied(lambda: open(ws + "/../escaped.txt", "w")),
  "read_secret": denied(lambda: open(ws + "/.env").read()),
}
print(ok)
sys.exit(0 if all(ok.values()) else 3)
"""


def self_test() -> tuple[bool, str]:
    """Prove the boundary on this machine: the sandbox starts, the network is closed, a write outside the
    worktree fails and a ``.env`` cannot be read. Returns ``(ok, reason)``; ``dev`` exits 5 when not ok."""
    if not available():
        return False, f"{SANDBOX_EXEC} is not available (macOS only; assumption A4)"
    base = Path(tempfile.mkdtemp(prefix="arail-dev-selftest-"))
    try:
        ws, wt, tmp = base / "ws", base / "ws" / "wt", base / "tmp"
        wt.mkdir(parents=True); tmp.mkdir()
        (wt / ".env").write_text("SECRET=1\n")
        profile = render_profile(worktree=wt, tmp=tmp, workspace=ws, allowed_repos=[], home=base / "home")
        r = run_sandboxed([sys.executable, "-I", "-c", _SELF_TEST, str(wt)], cwd=wt, profile_text=profile,
                          env={"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "TMPDIR": str(tmp)}, timeout_s=30, out_dir=base)
        if r.rc != 0:
            return False, f"sandbox self-test failed (exit {r.rc}): {r.output[-300:].strip()}"
        return True, ""
    finally:
        shutil.rmtree(base, ignore_errors=True)


def resolve_argv(argv: list[str], tools: dict[str, str]) -> list[str]:
    """Map a bare interpreter name to the repo's configured interpreter, else the one running ``dev``."""
    import re
    head = os.path.basename(argv[0])
    if re.fullmatch(r"python[0-9.]*", head) and not os.path.isabs(argv[0]):
        return [tools.get("python") or sys.executable, *argv[1:]]
    if argv[0] in tools:
        return [tools[argv[0]], *argv[1:]]
    return list(argv)


class TaskSandbox:
    """One task's sandbox: a rendered profile, a private temp dir and a scrubbed environment.

    ``run`` is the only way the dev agent starts a subprocess for model-influenced code.
    """

    def __init__(self, worktree: Path, workspace: Path, allowed_repos: list[Path],
                 tools: Optional[dict[str, str]] = None, base_env: Optional[dict[str, str]] = None) -> None:
        from arail.dev.policy import scrub_env
        self.worktree = Path(os.path.realpath(worktree))
        self.tools = dict(tools or {})
        self.tmp = Path(tempfile.mkdtemp(prefix="arail-dev-task-"))          # the only temp dir model-run code may write
        self.private = Path(tempfile.mkdtemp(prefix="arail-dev-private-"))   # harness files (captured output): never writable from inside
        self.profile_text = render_profile(worktree=self.worktree, tmp=self.tmp, workspace=workspace,
                                           allowed_repos=allowed_repos)       # passed inline to every run (QA-H1)
        self.env = scrub_env(dict(base_env if base_env is not None else os.environ))
        self.env["TMPDIR"] = str(self.tmp)
        self.token = uuid.uuid4().hex                                         # tags every process of every run (QA2-M6)
        self.env.setdefault("PYTHONDONTWRITEBYTECODE", "1")

    def run(self, argv: list[str], *, cwd: Optional[Path] = None, env_extra: Optional[dict[str, str]] = None,
            timeout_s: float = 300.0) -> SandboxResult:
        env = {**self.env, **(env_extra or {}), RUN_TOKEN_ENV: self.token}
        return run_sandboxed(resolve_argv(argv, self.tools), cwd=cwd or self.worktree, profile_text=self.profile_text,
                             env=env, timeout_s=timeout_s, out_dir=self.private)

    def reset_tmp(self) -> None:
        """Empty the task's temp dir. The loop calls it before the verifier runs, so nothing the task's code left in ``$TMPDIR`` (QA2-M8:
        a file a symlink in the branch pointed at) can feed the verifier's run."""
        for child in self.tmp.iterdir():
            if child.is_dir() and not child.is_symlink():
                shutil.rmtree(child, ignore_errors=True)
            else:
                child.unlink(missing_ok=True)

    def close(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)
        shutil.rmtree(self.private, ignore_errors=True)
