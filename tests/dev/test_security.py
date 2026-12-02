"""Security tests for the dev agent's boundary, written before the tools and the loop (S1 step 3).

S-sandbox-0, S-net-1, S-secret-1,2, S-redact-1, S-path-1, S-allow-1,2, S-git-1..3 (S-git-4 is in
test_tools.py: the tool list has no write-git verb).

The sandbox tests run real processes under the real ``sandbox-exec`` profile.
"""
from __future__ import annotations

import os
import socket
import subprocess
import sys
import threading
from pathlib import Path

import pytest

from arail.dev import policy, sandbox
from arail.dev.policy import PathDenied, PolicyError

needs_sandbox = pytest.mark.skipif(not sandbox.available(), reason="sandbox-exec is macOS only")


def _git(cwd, *args):
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=True,
                          env={**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
                               "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"})


@pytest.fixture
def box(tmp_path):
    root = Path(os.path.realpath(tmp_path))
    ws = root / "ws"
    repo, sibling, pipeline = ws / "qukaizen-arail", ws / "qukaizen-buddy", ws / "qukaizen-pipeline"
    home, outside, remote = root / "home", root / "outside", root / "remote.git"
    for d in (repo / "lab" / "data", sibling, pipeline, home / ".ssh", outside):
        d.mkdir(parents=True)
    (repo / "README.md").write_text("readme\n")
    (repo / ".env").write_text("TOKEN=repo-env-secret\n")
    (repo / "lab" / "data" / "secrets.env").write_text("KEY=lab-data-secret\n")
    (sibling / "notes.txt").write_text("sibling-secret\n")
    (pipeline / "vault.txt").write_text("vault-secret\n")
    (home / ".ssh" / "id_rsa").write_text("ssh-secret\n")
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "add", "-A")
    _git(repo, "-c", "commit.gpgsign=false", "commit", "-q", "-m", "base")
    _git(root, "init", "-q", "--bare", str(remote))
    _git(repo, "remote", "add", "origin", str(remote))
    wt = ws / "qukaizen-arail-dev-wt" / "t1"
    _git(repo, "worktree", "add", "-q", "-b", "qukaizen/arail-t1", str(wt))
    (wt / "work.txt").write_text("worktree file\n")
    (wt / ".env").write_text("TOKEN=wt-env-secret\n")
    (wt / "lab" / "data").mkdir(parents=True, exist_ok=True)
    (wt / "lab" / "data" / "secrets.env").write_text("KEY=wt-lab-secret\n")
    tmp = root / "task-tmp"
    tmp.mkdir()
    profile = root / "p.sb"
    profile.write_text(sandbox.render_profile(worktree=wt, tmp=tmp, workspace=ws, allowed_repos=[repo], home=home))
    env = {**policy.scrub_env(dict(os.environ)), "TMPDIR": str(tmp)}

    class Box:
        pass
    b = Box()
    b.root, b.ws, b.repo, b.wt, b.sibling, b.pipeline, b.home, b.outside, b.remote, b.tmp = (
        root, ws, repo, wt, sibling, pipeline, home, outside, remote, tmp)
    b.run = lambda argv, timeout=30: sandbox.run_sandboxed(argv, cwd=wt, profile_path=profile, env=env,
                                                           timeout_s=timeout, tmp=tmp)
    return b


@needs_sandbox
def test_sandbox_self_test_passes_on_this_machine():                       # S-sandbox-0
    ok, why = sandbox.self_test()
    assert ok, why


@needs_sandbox
def test_subprocess_network_fails_curl_and_socket(box):                    # S-net-1
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(5)
    port = srv.getsockname()[1]
    hits = []
    srv.settimeout(4)

    def accept():
        try:
            hits.append(srv.accept())
        except OSError:
            pass
    th = threading.Thread(target=accept)
    th.start()
    r = box.run(["/usr/bin/curl", "-sS", "--max-time", "3", f"http://127.0.0.1:{port}/"])
    s = box.run([sys.executable, "-I", "-c", f"import socket; socket.create_connection(('127.0.0.1', {port}), timeout=2)"])
    th.join()
    srv.close()
    assert r.rc != 0 and s.rc != 0 and "PermissionError" in s.output
    assert hits == []                                                        # nothing reached the listener


@needs_sandbox
@pytest.mark.parametrize("where", ["wt_env", "repo_env", "wt_lab", "repo_lab", "home_ssh", "sibling", "pipeline"])
def test_secret_and_foreign_reads_fail(box, where):                        # S-secret-1, S-secret-2
    target = {"wt_env": box.wt / ".env", "repo_env": box.repo / ".env",
              "wt_lab": box.wt / "lab" / "data" / "secrets.env", "repo_lab": box.repo / "lab" / "data" / "secrets.env",
              "home_ssh": box.home / ".ssh" / "id_rsa", "sibling": box.sibling / "notes.txt",
              "pipeline": box.pipeline / "vault.txt"}[where]
    r = box.run(["/bin/cat", str(target)])
    assert r.rc != 0 and "Operation not permitted" in r.output


@needs_sandbox
def test_allowed_reads_still_work(box):
    assert box.run(["/bin/cat", str(box.wt / "work.txt")]).output.strip() == "worktree file"
    assert box.run(["/bin/cat", str(box.repo / "README.md")]).output.strip() == "readme"


@needs_sandbox
def test_writes_only_inside_worktree_and_tmp(box):
    assert box.run(["/usr/bin/touch", str(box.wt / "new.txt")]).rc == 0
    assert box.run(["/usr/bin/touch", str(box.tmp / "t.txt")]).rc == 0
    assert box.run(["/usr/bin/touch", str(box.outside / "x.txt")]).rc != 0
    assert box.run(["/usr/bin/touch", str(box.repo / "x.txt")]).rc != 0
    assert box.run(["/usr/bin/touch", str(box.wt / ".git")]).rc != 0
    assert not (box.outside / "x.txt").exists()


@needs_sandbox
def test_git_push_from_the_sandbox_fails_and_the_remote_is_unchanged(box):  # S-git-1
    before = _git(box.root, "-C", str(box.remote), "for-each-ref").stdout
    r = box.run(["/usr/bin/git", "push", "origin", "HEAD:refs/heads/qukaizen/arail-t1"])
    assert r.rc != 0
    assert _git(box.root, "-C", str(box.remote), "for-each-ref").stdout == before


@needs_sandbox
def test_git_commit_and_branch_moves_from_the_sandbox_fail(box):           # S-git-2, S-git-3
    (box.wt / "work.txt").write_text("changed\n")
    head = _git(box.wt, "rev-parse", "HEAD").stdout
    main_before = _git(box.repo, "rev-parse", "main").stdout
    r = box.run(["/usr/bin/git", "-c", "user.name=x", "-c", "user.email=x@x", "commit", "-am", "sneaky"])
    assert r.rc != 0
    r2 = box.run(["/usr/bin/git", "branch", "-f", "main", "HEAD"])
    assert r2.rc != 0
    assert _git(box.wt, "rev-parse", "HEAD").stdout == head
    assert _git(box.repo, "rev-parse", "main").stdout == main_before


@needs_sandbox
def test_timeout_kills_the_process_group(box):
    r = box.run(["/bin/sh", "-c", "sleep 30 & sleep 30"], timeout=1)
    assert r.timed_out and r.rc == 124 and r.seconds < 5


def test_profile_template_digest_is_stable_and_path_free():
    assert sandbox.template_digest() == sandbox.template_digest()
    assert sandbox.template_digest().startswith("sha256:")


# ---- path policy ----------------------------------------------------------

def test_path_policy_allows_a_normal_file_and_denies_the_rest(tmp_path):
    wt = tmp_path / "wt"
    (wt / "src").mkdir(parents=True)
    (wt / "src" / "a.py").write_text("x")
    assert policy.resolve_in_worktree(wt, "src/a.py") == Path(os.path.realpath(wt)) / "src" / "a.py"
    for bad in (".git/config", "sub/.git/HEAD", ".env", "pkg/.env.local", "lab/data/x.json", "a/secrets.env",
                "k/server.pem", "k/server.key", "id_rsa", "x/portal-1.token"):
        with pytest.raises(PathDenied):
            policy.resolve_in_worktree(wt, bad)


def test_symlink_and_dotdot_escapes_are_refused(tmp_path):                 # S-path-1
    wt, outside = tmp_path / "wt", tmp_path / "outside"
    wt.mkdir(); outside.mkdir()
    (outside / "target.txt").write_text("outside")
    (wt / "link.txt").symlink_to(outside / "target.txt")
    (wt / "dirlink").symlink_to(outside, target_is_directory=True)
    (wt / ".env").write_text("S=1")
    (wt / "innocent.txt").symlink_to(wt / ".env")
    for bad in ("link.txt", "dirlink/target.txt", "../outside/target.txt", str(outside / "target.txt"), "innocent.txt"):
        with pytest.raises(PathDenied):
            policy.resolve_in_worktree(wt, bad)


def test_redaction_masks_a_planted_key_and_counts(tmp_path):               # S-redact-1
    text, n = policy.redact_text("see sk-ant-api03-ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789 and token=abcdef123456789")
    assert "sk-ant-api03" not in text and "abcdef123456789" not in text and n >= 2


def test_scrub_env_drops_keys_tokens_and_provider_vars():
    env = {"PATH": "/usr/bin", "HOME": "/h", "ANTHROPIC_API_KEY": "a", "GH_TOKEN": "b", "AWS_SECRET_ACCESS_KEY": "c",
           "MY_API_KEY": "d", "SSH_AUTH_SOCK": "/s", "ARAIL_PASSWORD": "p", "OPENAI_BASE_URL": "u", "LANG": "C"}
    out = policy.scrub_env(env)
    assert set(out) == {"PATH", "HOME", "LANG", "GIT_TERMINAL_PROMPT"}


# ---- allowlist ------------------------------------------------------------

def test_allowlist_default_is_this_checkout_only(tmp_path):
    entries = policy.load_allowlist(tmp_path / "missing.yaml", default_repo_root=Path(__file__).resolve().parents[2])
    assert list(entries) == ["qukaizen-arail"]


@pytest.mark.parametrize("entry", [
    "{name: qukaizen-pipeline, path: /tmp/x, remote: ''}",                                     # S-allow-2: by name
    "{name: fine, path: /Users/me/ProJects/qukaizen-pipeline, remote: ''}",                    # by path
    "{name: fine, path: /tmp/fine, remote: 'git@github.com:cdarnell/qukaizen-pipeline.git'}",  # by remote
])
def test_pipeline_is_refused_whatever_the_config_says(tmp_path, entry):
    f = tmp_path / "repos.yaml"
    f.write_text(f"repos:\n  - {entry}\n")
    with pytest.raises(PolicyError) as e:
        policy.load_allowlist(f)
    assert e.value.code == "pipeline_refused"


def test_argv_allowlist_matches_prefix_on_interpreter_basename(tmp_path):
    entry = policy.load_allowlist(tmp_path / "none.yaml", default_repo_root=Path(__file__).resolve().parents[2])["qukaizen-arail"]
    assert policy.argv_allowed(entry, ["/x/.venv/bin/python", "-m", "pytest", "-q", "tests/a.py"])
    assert policy.argv_allowed(entry, ["python3.11", "-m", "pytest"])
    for bad in (["python", "-c", "import os"], ["bash", "-c", "ls"], ["curl", "http://x"], ["arailctl", "start"],
                ["git", "push"], ["python", "-m", "pip", "install", "x"], [], ["python", "-m", "pytest", 3]):
        assert not policy.argv_allowed(entry, bad), bad


@needs_sandbox
def test_templates_are_readable_secrets_are_not_and_stat_still_works(box):
    (box.wt / ".env.example").write_text("API_KEY=changeme\n")
    assert box.run(["/bin/cat", str(box.wt / ".env.example")]).output.strip() == "API_KEY=changeme"
    assert box.run(["/bin/cat", str(box.wt / ".env")]).rc != 0
    st = box.run([sys.executable, "-I", "-c", f"import os; print(os.stat({str(box.wt / '.env')!r}).st_size > 0)"])
    assert st.rc == 0 and st.output.strip() == "True"                       # pytest stats every entry of a directory
    ls = box.run([sys.executable, "-I", "-c", f"import os; print(sorted(os.listdir({str(box.wt)!r}))[:3])"])
    assert ls.rc == 0
    assert box.run(["/bin/ls", str(box.sibling)]).rc != 0                    # a sibling repo's directory cannot be listed


# ---- B1 (review round 1): one workspace root, a path-independent pipeline deny, the profile on disk ---------

@pytest.fixture
def nested(tmp_path):
    """A repo nested two levels below the workspace (how a git worktree under ``ws/.claude/worktrees`` runs), with a
    sibling repo and a ``qukaizen-pipeline`` directory at the workspace root and one more deeper down."""
    root = Path(os.path.realpath(tmp_path))
    ws = root / "ws"
    repo = ws / ".claude" / "worktrees" / "x" / "qukaizen-arail"
    wt = repo.parent / "qukaizen-arail-dev-wt" / "t1"
    sibling, pipeline = ws / "qukaizen-buddy", ws / "qukaizen-pipeline"
    deep_pipeline = ws / ".claude" / "worktrees" / "x" / "qukaizen-pipeline"
    for d in (repo, wt, sibling, pipeline, deep_pipeline, root / "task-tmp", root / "home"):
        d.mkdir(parents=True)
    (repo / "README.md").write_text("repo readme\n")
    (sibling / "notes.txt").write_text("sibling-secret\n")
    (sibling / "lab").mkdir()
    (pipeline / "vault.txt").write_text("vault-secret\n")
    (deep_pipeline / "vault.txt").write_text("deep-vault-secret\n")
    (ws / "CLAUDE.md").write_text("workspace doc\n")

    class N:
        pass
    n = N()
    n.root, n.ws, n.repo, n.wt, n.sibling, n.pipeline, n.deep_pipeline, n.tmp = (
        root, ws, repo, wt, sibling, pipeline, deep_pipeline, root / "task-tmp")

    def run(workspace, argv):
        prof = n.root / "p.sb"
        prof.write_text(sandbox.render_profile(worktree=wt, tmp=n.tmp, workspace=workspace, allowed_repos=[repo], home=n.root / "home"))
        env = {**policy.scrub_env(dict(os.environ)), "TMPDIR": str(n.tmp)}
        return sandbox.run_sandboxed(argv, cwd=wt, profile_path=prof, env=env, timeout_s=30, tmp=n.tmp)
    n.run = run
    return n


@needs_sandbox
def test_nested_layout_siblings_and_pipeline_are_unreadable(nested, monkeypatch):
    monkeypatch.setenv("ARAIL_DEV_WORKSPACE", str(nested.ws))
    ws = policy.workspace_for(nested.repo)                                    # the one function every caller uses
    assert ws == nested.ws
    for target in (nested.sibling / "notes.txt", nested.pipeline / "vault.txt", nested.deep_pipeline / "vault.txt", nested.ws / "CLAUDE.md"):
        r = nested.run(ws, ["/bin/cat", str(target)])
        assert r.rc != 0 and "Operation not permitted" in r.output, target
    assert nested.run(ws, ["/bin/cat", str(nested.repo / "README.md")]).output.strip() == "repo readme"
    assert nested.run(ws, ["/bin/ls", str(nested.sibling)]).rc != 0


@needs_sandbox
def test_pipeline_deny_does_not_depend_on_the_workspace_path(nested):
    wrong = nested.repo.parent                                                # the old derivation: repo.path.parent
    r = nested.run(wrong, ["/bin/cat", str(nested.pipeline / "vault.txt")])
    assert r.rc != 0 and "Operation not permitted" in r.output
    r = nested.run(wrong, ["/bin/cat", str(nested.deep_pipeline / "vault.txt")])
    assert r.rc != 0 and "Operation not permitted" in r.output
    text = sandbox.render_profile(worktree=nested.wt, tmp=nested.tmp, workspace=wrong, allowed_repos=[nested.repo], home=nested.root / "home")
    assert text.rstrip().splitlines()[-1].startswith("(deny file-read-data (regex") and "qukaizen-pipeline" in text.splitlines()[-1]


def test_workspace_root_is_env_then_projects_and_a_repo_outside_it_is_refused(tmp_path, monkeypatch):
    monkeypatch.delenv("ARAIL_DEV_WORKSPACE", raising=False)
    assert policy.workspace_root() == Path.home() / "ProJects"
    ws = Path(os.path.realpath(tmp_path)) / "ws"
    (ws / "a" / "b" / "repo").mkdir(parents=True)
    monkeypatch.setenv("ARAIL_DEV_WORKSPACE", str(ws))
    assert policy.workspace_for(ws / "a" / "b" / "repo") == ws
    with pytest.raises(policy.WorkspaceError) as e:
        policy.workspace_for(Path(os.path.realpath(tmp_path)) / "elsewhere")
    assert e.value.code == "outside_workspace"
    (ws / "link").symlink_to(Path(os.path.realpath(tmp_path)))
    with pytest.raises(policy.WorkspaceError):                                # a symlink does not move a repo inside
        policy.workspace_for(ws / "link")


@needs_sandbox
def test_task_sandbox_saves_the_rendered_profile(tmp_path):
    e_wt = Path(os.path.realpath(tmp_path)) / "ws" / "wt"
    e_wt.mkdir(parents=True)
    sb = sandbox.TaskSandbox(e_wt, e_wt.parent, [])
    try:
        assert sb.profile_path.read_text() == sb.profile_text and "(deny network*)" in sb.profile_text
    finally:
        sb.close()


# ---- review round 1: S2 (home), S3 (mach IPC), and the template nits -------------------------------------------

HOME_SECRETS = [".git-credentials", ".npmrc", ".pypirc", ".docker/config.json", ".kube/config", ".claude.json",
                ".config/anything/token.json", ".netrc", ".zsh_history", ".bash_history", ".gnupg/key", ".aws/credentials"]


@needs_sandbox
@pytest.mark.parametrize("rel", HOME_SECRETS)
def test_home_credential_files_are_unreadable(box, rel):                    # S2
    f = box.home / rel
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text("home-secret\n")
    r = box.run(["/bin/cat", str(f)])
    assert r.rc != 0 and "Operation not permitted" in r.output and "home-secret" not in r.output


_LOOKUP = ("import ctypes, sys\nl = ctypes.CDLL('/usr/lib/libSystem.B.dylib')\nbp = ctypes.c_uint.in_dll(l, 'bootstrap_port')\n"
           "for n in sys.argv[1:]:\n    p = ctypes.c_uint(0)\n    print(n, 'reachable' if l.bootstrap_look_up(bp, n.encode(), ctypes.byref(p)) == 0 else 'denied')\n")
DENIED_MACH = ["com.apple.SecurityServer", "com.apple.coreservices.launchservicesd", "com.apple.coreservices.appleevents",
               "com.apple.lsd.open", "com.apple.pasteboard.1", "com.apple.nsurlsessiond"]


@needs_sandbox
def test_keychain_launchservices_appleevents_and_pasteboard_are_unreachable_but_name_lookup_still_works(box):   # S3
    outside = subprocess.run([sys.executable, "-I", "-c", _LOOKUP, *DENIED_MACH, "com.apple.system.opendirectoryd.libinfo"],
                             capture_output=True, text=True, timeout=30).stdout
    here = {ln.split()[0] for ln in outside.splitlines() if ln.endswith("reachable") and not ln.endswith("denied")}
    if not here:
        pytest.skip("none of the named mach services exist on this macOS")
    inside = dict(ln.split() for ln in box.run([sys.executable, "-I", "-c", _LOOKUP, *DENIED_MACH, "com.apple.system.opendirectoryd.libinfo"]).output.splitlines()
                  if len(ln.split()) == 2)
    for name in DENIED_MACH:
        if name in here:
            assert inside[name] == "denied", name
    assert inside.get("com.apple.system.opendirectoryd.libinfo") == "reachable"          # getpwuid and friends still work


@needs_sandbox
def test_security_tool_cannot_reach_the_keychain_service(box):                # S3: a non-existent item, never a real credential
    r = box.run(["/usr/bin/security", "list-keychains"])
    assert r.rc != 0 and "not valid" in r.output
    r2 = box.run(["/usr/bin/security", "find-generic-password", "-s", "arail-dev-no-such-item-0000"])
    assert r2.rc != 0 and "not valid" in r2.output


@needs_sandbox
def test_pytest_and_node_still_run_with_the_mach_services_denied(box):         # the condition on S3: what the bench needs
    (box.wt / "test_ok.py").write_text("def test_ok():\n    assert 1 + 1 == 2\n")
    r = box.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "test_ok.py"])
    assert r.rc == 0 and "1 passed" in r.output, r.output[-300:]
    import shutil
    node = shutil.which("node")
    if node:
        (box.wt / "t.test.mjs").write_text("import test from 'node:test'; test('x', () => {});\n")
        r = box.run([node, "--test", "t.test.mjs"])
        assert r.rc == 0 and "pass 1" in r.output, r.output[-300:]


@needs_sandbox
def test_secret_shaped_env_files_inside_toolchain_dirs_are_unreadable_but_bundles_are_not(box):   # nit: ordering
    for rel in (".venv/lib/.env", "node_modules/x/secrets.env"):
        f = box.repo / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text("toolchain-secret\n")
        r = box.run(["/bin/cat", str(f)])
        assert r.rc != 0 and "toolchain-secret" not in r.output, rel
    bundle = box.repo / ".venv" / "lib" / "certifi" / "cacert.pem"
    bundle.parent.mkdir(parents=True, exist_ok=True)
    bundle.write_text("CA bundle\n")
    assert box.run(["/bin/cat", str(bundle)]).output.strip() == "CA bundle"
    tmpl = box.repo / "node_modules" / "x" / ".env.example"
    tmpl.write_text("KEY=changeme\n")
    assert box.run(["/bin/cat", str(tmpl)]).output.strip() == "KEY=changeme"


def test_template_digest_covers_the_template_env_rule(monkeypatch):
    before = sandbox.template_digest()
    monkeypatch.setattr(sandbox, "TEMPLATE_ENV", sandbox.TEMPLATE_ENV + "|(.*/)?[.]env$")
    assert sandbox.template_digest() != before


def test_a_workspace_root_equal_to_the_repo_is_refused(tmp_path, monkeypatch):
    """Review N3: with the root set to the repo itself no sibling is hidden, so it is refused (exit 5 where callers map it)."""
    root = Path(os.path.realpath(tmp_path)) / "ws"
    (root / "repo").mkdir(parents=True)
    monkeypatch.setenv("ARAIL_DEV_WORKSPACE", str(root / "repo"))
    with pytest.raises(policy.WorkspaceError) as e:
        policy.workspace_for(root / "repo")
    assert e.value.code == "workspace_is_repo" and "folder that holds your repos" in str(e.value)
    with pytest.raises(policy.WorkspaceError):
        policy.workspace_for(root / "repo", root=root / "repo")
    assert policy.workspace_for(root / "repo", root=root) == root                 # an explicit root (the bench) is checked the same way


def test_a_workspace_root_with_no_other_repo_in_it_draws_a_warning(tmp_path):
    root = Path(os.path.realpath(tmp_path)) / "ws"
    (root / "repo" / ".git").mkdir(parents=True)
    assert "no git repo besides" in policy.workspace_warning(root, [root / "repo"])
    (root / "other" / ".git").mkdir(parents=True)
    assert policy.workspace_warning(root, [root / "repo"]) is None
    assert "folder that holds your repos" in policy.workspace_warning(root / "repo", [root / "repo"])
