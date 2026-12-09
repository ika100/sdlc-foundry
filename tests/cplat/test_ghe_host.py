"""#1338, #1348: a repo whose origin is on a GitHub Enterprise host. cplat reads owner/name and the host from origin, gh
reaches that host, and the links it prints point at it, not at github.com."""
import json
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


# ---------------- #1358: PR and issue URLs on any host ----------------

@pytest.mark.parametrize("url, want", [
    ("https://ghe.example.com/acme/lib/pull/3", ("ghe.example.com", "acme/lib")),
    ("https://sub.ghe.com/acme/lib/issues/7#c1", ("sub.ghe.com", "acme/lib")),
    ("https://github.com/acme/lib/actions/runs/9/job/1", ("github.com", "acme/lib")),
    ("https://ghe.example.com/acme/lib", ("ghe.example.com", "acme/lib")),
    ("not a url", None),
    ("", None),
])
def test_a_web_url_gives_its_host_and_owner_name(url, want):
    assert core.parse_web_url(url) == want


class _Gh:
    """A scripted `milestones.gh`: the PR view answers `pr`, every call is recorded with the GH_HOST it saw."""

    def __init__(self, pr: dict | None):
        self.pr, self.calls = pr, []

    def __call__(self, args, *, cwd, timeout):
        self.calls.append((args, os.environ.get("GH_HOST")))
        if args[:2] == ["pr", "view"]:
            return (0, json.dumps(self.pr), "") if self.pr else (1, "", "HTTP 502")
        if args[0] == "api" and args[-1].endswith("/issues/42"):
            return 0, "{}", ""
        return 0, "", ""


def test_pr_merged_on_a_ghe_host_without_linked_issues_says_nothing(tmp_path, monkeypatch):
    repo = _repo(tmp_path, HTTPS)
    fake = _Gh({"number": 3, "url": "https://ghe.example.com/acme/lib/pull/3", "title": "t", "body": "no issue"})
    monkeypatch.setattr(milestones, "gh", fake)
    milestones.reset()
    assert milestones.pr_merged(repo, "https://ghe.example.com/acme/lib/pull/3") == []


def test_pr_merged_on_a_ghe_host_comments_on_the_linked_issue_there(tmp_path, monkeypatch):
    repo = _repo(tmp_path, HTTPS)
    fake = _Gh({"number": 3, "url": "https://ghe.example.com/acme/lib/pull/3", "title": "t", "body": "Fixes #42"})
    monkeypatch.setattr(milestones, "gh", fake)
    milestones.reset()
    assert milestones.pr_merged(repo, "3") == ["issue #42: pr-merged comment posted"]
    posted = [(a, host) for a, host in fake.calls if "POST" in a]
    assert posted and posted[0][0][3] == "repos/acme/lib/issues/42/comments" and posted[0][1] == "ghe.example.com"


def test_an_unreadable_pr_is_named_as_a_pr_not_as_an_issue(tmp_path, monkeypatch):
    monkeypatch.setattr(milestones, "gh", _Gh(None))
    milestones.reset()
    [note] = milestones.pr_merged(_repo(tmp_path, HTTPS), "https://ghe.example.com/acme/lib/pull/3")
    assert note.startswith("note: issue comment skipped: PR 3 pr-merged:") and "#3" not in note


def test_pr_and_run_urls_on_a_ghe_host_are_read():
    import e2e_gate
    import journey_timeline
    from console import actions
    assert ship.run_of({"link": "https://ghe.example.com/acme/lib/actions/runs/9/job/1"}) == ("acme/lib", "9")
    assert e2e_gate._parse("https://ghe.example.com/acme/lib/pull/4") == ("acme/lib", 4)
    assert journey_timeline._MERGED.search("merged https://ghe.example.com/acme/lib/pull/4").group(1).endswith("/pull/4")
    assert actions._PR_RE.search("opened https://ghe.example.com/acme/lib/pull/4")
    assert actions._normalise_remote(SSH) == actions._normalise_remote(HTTPS) == "acme/lib"


@pytest.mark.parametrize("url", [SSH, HTTPS])
def test_origin_parsers_read_a_ghe_origin(tmp_path, url):
    import adopt
    import appship_state
    import budget
    import smoke
    import tokens
    repo = _repo(tmp_path, url)
    assert adopt.origin(repo) == ("acme", "lib")
    assert appship_state.slug(repo) == budget.repo_key(repo) == tokens._origin_slug(repo) == smoke._slug(repo) == "acme/lib"
    assert ship.service_name(repo) == "lib"


def test_links_to_consumer_repos_without_a_clone_use_gh_host(tmp_path, monkeypatch):
    import alertissues
    import pr
    from console import system_page
    monkeypatch.setenv("GH_HOST", "ghe.example.com")
    assert alertissues._url("acme/lib", 5) == "https://ghe.example.com/acme/lib/issues/5"
    assert pr.url_of("4", "acme/lib") == "https://ghe.example.com/acme/lib/pull/4"
    monkeypatch.setattr(needs, "_json", lambda args: [{"tagName": "v1.0.0", "publishedAt": "2999-01-01T00:00:00Z"}])
    assert needs._releases({"lib": "acme/lib"}, 7)[0]["url"] == "https://ghe.example.com/acme/lib/releases/tag/v1.0.0"
    monkeypatch.delenv("GH_HOST")

    class Ctx:
        repo_dir = _repo(tmp_path, SSH)
    assert 'href="https://ghe.example.com/acme/lib"' in system_page._repo_link("acme/lib", system_page._host(Ctx))
    assert pr.url_of("4", "acme/lib", Ctx.repo_dir) == "https://ghe.example.com/acme/lib/pull/4"


# ---------------- #1361: the platform's own repo and the run store stay on their host ----------------

def test_feedback_files_on_github_com_whatever_the_origin_host(tmp_path, monkeypatch):
    import feedback
    monkeypatch.setenv("GH_HOST", "ghe.example.com")
    calls = []
    monkeypatch.setattr(feedback, "run", lambda cmd, **kw: calls.append((cmd, kw.get("env"))) or
                        subprocess.CompletedProcess(cmd, 0, "https://github.com/ika100/sdlc-foundry/issues/9\n", ""))
    assert feedback.create_issue("t", "b", ["bug"]).endswith("/issues/9")
    create = next(cmd for cmd, _ in calls if cmd[1:3] == ["issue", "create"])
    assert create[create.index("-R") + 1] == f"github.com/{feedback.REPO}"
    assert {env["GH_HOST"] for _, env in calls} == {"github.com"}


def test_feedback_without_a_github_com_login_says_how_and_prints_the_link(tmp_path, monkeypatch, capsys):
    import feedback
    monkeypatch.setattr(core, "has_gh", lambda: True)
    monkeypatch.setattr(feedback, "run", lambda cmd, **kw: subprocess.CompletedProcess(cmd, 1, "", "not logged in"))
    assert feedback.main(["--title", "x", "--submit", "--repo-dir", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert "gh auth login -h github.com" in out and "https://github.com/ika100/sdlc-foundry/issues/new?title=x" in out


def test_the_run_store_keeps_its_host_while_next_reads_a_ghe_repo(tmp_path, monkeypatch):
    import runs_store
    seen = []
    with core.origin_gh_host(_repo(tmp_path, SSH)):
        monkeypatch.setattr(runs_store.subprocess, "run",
                            lambda cmd, **kw: seen.append(kw["env"]["GH_HOST"]) or subprocess.CompletedProcess(cmd, 0, "", ""))
        runs_store.gh(["api", "repos/acme/runs"])
        assert runs_store.web_url("acme/runs") == "https://github.com/acme/runs"
        monkeypatch.setenv("CPLAT_RUNS_HOST", "store.example.com")
        runs_store.gh(["api", "repos/acme/runs"])
    assert seen == ["github.com", "store.example.com"]
    monkeypatch.delenv("CPLAT_RUNS_HOST")
    monkeypatch.setenv("GH_HOST", "mine.example.com")     # the user's own GH_HOST still decides
    assert runs_store.store_host() == "mine.example.com"


def test_automatic_issues_for_the_platform_go_to_its_host(tmp_path, monkeypatch):
    import autoissue
    seen = []
    with core.origin_gh_host(_repo(tmp_path, SSH)):
        monkeypatch.setattr(autoissue.subprocess, "run",
                            lambda cmd, **kw: seen.append((kw.get("env") or os.environ).get("GH_HOST"))
                            or subprocess.CompletedProcess(cmd, 0, "", ""))
        token = autoissue._HOST.set(core.PLATFORM_HOST)
        try:
            autoissue.gh(["api", "repos/ika100/sdlc-foundry/issues"])
        finally:
            autoissue._HOST.reset(token)
        autoissue.gh(["api", "repos/acme/lib/issues"])
    assert seen == ["github.com", "ghe.example.com"]
