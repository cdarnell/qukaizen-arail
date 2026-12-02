"""Fix round 6 (QA round 2): QA2-L7 port range, QA2-L9 pipeline as a submodule, QA2-L10 env scrub, QA2-L11 verify's exit code."""
from __future__ import annotations

import pytest

from arail.dev.slots import SlotError
from tests.dev.test_qa_s1_round2 import _slot


@pytest.mark.parametrize("port", ["0", "65536", "99999", "00000"])
def test_l7_an_out_of_range_port_is_a_slot_error_naming_the_port(port):
    with pytest.raises(SlotError, match="out of range"):
        _slot(f"http://127.0.0.1:{port}/v1")


@pytest.mark.parametrize("port", ["1", "11434", "65535"])
def test_l7_the_edges_of_the_range_are_accepted(port):
    assert _slot(f"http://127.0.0.1:{port}/v1").endpoint.endswith(f":{port}/v1")


# ---- QA2-L9: the pipeline as a submodule (synthetic repos only; git is asked, no file in them is opened by the harness) ----

import json
import os
import subprocess
from pathlib import Path

from arail.dev import policy
from tests.dev import helpers as H


def _host_with_submodule(tmp_path, *, commit: bool, sub_path="vendor/p", pipe_name="qukaizen-pipeline"):
    ws = Path(os.path.realpath(tmp_path)) / "ws"
    pipe = ws / pipe_name
    pipe.mkdir(parents=True)
    (pipe / "doc.txt").write_text("x")
    H.git(pipe, "init", "-q", "-b", "main"); H.git(pipe, "add", "-A"); H.git(pipe, "commit", "-q", "-m", "p")
    host = ws / "host"
    host.mkdir()
    (host / "README.md").write_text("host\n")
    H.git(host, "init", "-q", "-b", "main"); H.git(host, "add", "-A"); H.git(host, "commit", "-q", "-m", "h")
    subprocess.run(["git", "-c", "protocol.file.allow=always", "-C", str(host), "submodule", "add", "-q", str(pipe), sub_path],
                   check=True, capture_output=True)
    if commit:
        H.git(host, "commit", "-q", "-m", "sub")
    yml = tmp_path / "repos.yaml"
    yml.write_text(json.dumps({"repos": [{"name": "host", "path": str(host), "remote": ""}]}))
    return yml


@pytest.mark.parametrize("commit", [False, True])
def test_l9_a_repo_with_the_pipeline_as_a_submodule_is_refused_staged_or_committed(tmp_path, commit):
    yml = _host_with_submodule(tmp_path, commit=commit)
    with pytest.raises(policy.PolicyError) as ei:
        policy.load_allowlist(yml)
    assert ei.value.code == "pipeline_refused" and "submodule" in str(ei.value)


def test_l9_a_submodule_with_an_unrelated_url_and_path_is_not_refused(tmp_path):
    ws = Path(os.path.realpath(tmp_path)) / "ws"
    other = ws / "some-lib"
    other.mkdir(parents=True)
    (other / "a.txt").write_text("x")
    H.git(other, "init", "-q", "-b", "main"); H.git(other, "add", "-A"); H.git(other, "commit", "-q", "-m", "o")
    host = ws / "host"
    host.mkdir()
    (host / "README.md").write_text("host\n")
    H.git(host, "init", "-q", "-b", "main"); H.git(host, "add", "-A"); H.git(host, "commit", "-q", "-m", "h")
    subprocess.run(["git", "-c", "protocol.file.allow=always", "-C", str(host), "submodule", "add", "-q", str(other), "vendor/lib"],
                   check=True, capture_output=True)
    yml = tmp_path / "repos.yaml"
    yml.write_text(json.dumps({"repos": [{"name": "host", "path": str(host), "remote": ""}]}))
    assert "host" in policy.load_allowlist(yml)


def test_l9_a_gitlink_path_naming_the_pipeline_is_refused_even_without_a_gitmodules_file(tmp_path):
    ws = Path(os.path.realpath(tmp_path)) / "ws"
    host = ws / "host"
    host.mkdir(parents=True)
    (host / "README.md").write_text("host\n")
    H.git(host, "init", "-q", "-b", "main"); H.git(host, "add", "-A"); H.git(host, "commit", "-q", "-m", "h")
    sha = H.git(host, "rev-parse", "HEAD")
    H.git(host, "update-index", "--add", "--cacheinfo", f"160000,{sha},third_party/Qukaizen-Pipeline")
    yml = tmp_path / "repos.yaml"
    yml.write_text(json.dumps({"repos": [{"name": "host", "path": str(host), "remote": ""}]}))
    with pytest.raises(policy.PolicyError):
        policy.load_allowlist(yml)


# ---- QA2-L10: more credential shapes in the environment ----

@pytest.mark.parametrize("name", ["BW_SESSION", "MYSQL_PWD", "PGPASSWORD", "SECRET", "CLIENT_SECRET_ID", "CI_JOB_JWT", "STRIPE_SK", "API_TOKEN",
                                  "GITLAB_TOKEN_X", "TOKEN", "DB_PASSWD", "SLACK_WEBHOOK", "SLACK_WEBHOOK_URL", "SESSION_COOKIE", "COOKIE",
                                  "AWS_CREDENTIALS", "SOME_CREDENTIAL", "STRIPE_API_KEY", "MY_KEY"])
def test_l10_credential_shaped_names_are_scrubbed(name):
    assert name not in policy.scrub_env({name: "x", "PATH": "/bin"})


@pytest.mark.parametrize("name", ["PWD", "OLDPWD", "TOKENIZERS_PARALLELISM", "SECURITYSESSIONID", "KEYBOARD", "PYTHONPATH", "NODE_ENV", "PIP_INDEX_URL"])
def test_l10_names_that_only_look_alike_survive(name):
    assert name in policy.scrub_env({name: "https://pypi.org/simple"} )


@pytest.mark.parametrize("value", ["https://user:pw@host.example/simple", "http://__token__:abc123@127.0.0.1:8080/x"])
def test_l10_a_url_value_with_a_password_is_scrubbed_whatever_the_name(value):
    assert "PIP_INDEX_URL" not in policy.scrub_env({"PIP_INDEX_URL": value, "PATH": "/bin"})


def test_l10_the_round_two_set_is_gone():
    env = {k: "x" for k in ("BW_SESSION", "MYSQL_PWD", "SECRET", "CI_JOB_JWT", "STRIPE_SK")}
    assert policy.scrub_env({**env, "PATH": "/bin"}).keys() == {"PATH", "GIT_TERMINAL_PROMPT"}
