"""#1338, #1348: a repo whose origin is on a GitHub Enterprise host. cplat reads owner/name and the host from origin, gh
reaches that host, and the links it prints point at it, not at github.com."""
import os
import subprocess
from pathlib import Path

import pytest

import comprelease
import core
import dispatch_state
import merge_lock
import milestones
import milestones_release
import needs
import newsvc
import nextstate
import ship

SSH = "git@ghe.example.com:acme/lib.git"
HTTPS = "https://ghe.example.com/acme/lib.git"


def _repo(tmp_path: Path, url: str | None, name: str = "lib") -> Path:
    repo = tmp_path / name
    repo.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    if url:
        subprocess.run(["git", "remote", "add", "origin", url], cwd=repo, check=True)
    return repo


@pytest.fixture(autouse=True)
def _no_gh_host(monkeypatch):
    monkeypatch.delenv("GH_HOST", raising=False)


@pytest.mark.parametrize("url, want", [
    (SSH, ("ghe.example.com", "acme/lib")),
    (HTTPS, ("ghe.example.com", "acme/lib")),
    ("https://ghe.example.com/acme/lib", ("ghe.example.com", "acme/lib")),
    ("ssh://git@ghe.example.com:2222/acme/lib.git", ("ghe.example.com", "acme/lib")),
    ("https://x-access-token:t0k@github.com/acme/lib.git", ("github.com", "acme/lib")),
    ("git@github.com:acme/lib.git", ("github.com", "acme/lib")),
    ("/srv/git/acme/lib.git", None),
    ("file:///srv/git/acme/lib.git", None),
    ("../acme/lib.git", None),
    ("acme/lib/x", None),
    ("", None),
])
def test_a_remote_url_gives_its_host_and_owner_name(url, want):
    assert core.parse_remote(url) == want


@pytest.mark.parametrize("url", [SSH, HTTPS])
def test_the_slug_of_a_ghe_origin_has_the_owner(tmp_path, url):
    repo = _repo(tmp_path, url)
    assert dispatch_state.slug_of(repo) == "acme/lib"
    assert ship.service_slug(repo) == "acme/lib"
    assert core.origin_remote(repo) == ("ghe.example.com", "acme/lib")


def test_without_a_host_remote_the_slug_stays_the_directory_name(tmp_path):
    assert dispatch_state.slug_of(_repo(tmp_path, "/srv/git/lib.git")) == "lib"


@pytest.mark.parametrize("url", [SSH, HTTPS])
def test_gh_reaches_the_ghe_host_of_origin_while_next_reads(tmp_path, monkeypatch, url):
    repo = _repo(tmp_path, url)
    seen = []
    monkeypatch.setattr(nextstate, "_collect", lambda r: seen.append(os.environ.get("GH_HOST")) or {})
    monkeypatch.setattr(needs, "_collect", lambda r, s, d: seen.append(os.environ.get("GH_HOST")) or {})
    nextstate.collect(repo)
    needs.collect(repo)
    assert seen == ["ghe.example.com", "ghe.example.com"]
    assert "GH_HOST" not in os.environ          # set only while reading


def test_a_github_com_origin_or_a_set_gh_host_is_left_alone(tmp_path, monkeypatch):
    with core.origin_gh_host(_repo(tmp_path, "git@github.com:acme/lib.git")):
        assert "GH_HOST" not in os.environ
    monkeypatch.setenv("GH_HOST", "other.example.com")
    with core.origin_gh_host(_repo(tmp_path, SSH, "lib2")):
        assert os.environ["GH_HOST"] == "other.example.com"
    assert os.environ["GH_HOST"] == "other.example.com"


def test_the_gh_calls_of_next_name_the_owner(tmp_path, monkeypatch):
    """#1348: `gh api repos/<owner>/<name>/...` and `-R <owner>/<name>`, not the bare repo name."""
    slug = dispatch_state.slug_of(_repo(tmp_path, SSH))
    calls = []
    monkeypatch.setattr(needs, "gh", lambda args: calls.append(args) or "[]")
    needs._spec_text(slug, "001-x")
    needs._triage(slug, all_triage=True)
    assert calls[0][1] == "repos/acme/lib/contents/docs/specs/001-x/spec.md"
    assert calls[1][:3] == ["issue", "list", "-R"] and calls[1][3] == "acme/lib"


def test_component_new_prints_the_url_on_the_ghe_host(tmp_path, monkeypatch):
    """#1338: the pushed repo's URL and the remote added after a create are on the host gh used."""
    repo = _repo(tmp_path, HTTPS)
    assert core.web_url("acme/lib", repo) == "https://ghe.example.com/acme/lib"
    monkeypatch.setenv("GH_HOST", "ghe.example.com")
    monkeypatch.setattr(newsvc, "bounded", lambda cmd, timeout, **kw: subprocess.CompletedProcess(cmd, 0, "https\n", ""))
    assert newsvc._clone_url("acme/lib") == "https://ghe.example.com/acme/lib.git"
    monkeypatch.setattr(newsvc, "bounded", lambda cmd, timeout, **kw: subprocess.CompletedProcess(cmd, 0, "ssh\n", ""))
    assert newsvc._clone_url("acme/lib") == "git@ghe.example.com:acme/lib.git"


def test_links_to_the_consumer_repo_use_its_host(tmp_path, monkeypatch):
    repo = _repo(tmp_path, SSH)
    assert milestones_release._how(repo, "acme/lib", "v1.2.0") == "https://ghe.example.com/acme/lib/releases/tag/v1.2.0"
    assert comprelease._run_info({"databaseId": 7}, "acme/lib", repo)["url"] == "https://ghe.example.com/acme/lib/actions/runs/7"

    class Spec:
        id = "001-x"
    assert milestones._spec_link(Spec, "acme/lib", "main", repo) == \
        "[001-x](https://ghe.example.com/acme/lib/blob/main/docs/specs/001-x/spec.md)"
    assert merge_lock.slug_of(repo, "https://ghe.example.com/acme/lib/pull/4") == "acme/lib"
    monkeypatch.setenv("GH_HOST", "ghe.example.com")
    assert merge_lock._pr_url("acme/lib", "pr 4") == "https://ghe.example.com/acme/lib/pull/4"
