"""Spec 236 (#1263), AC-236.1: `release target` and `release wait` answer UNKNOWN (exit 3) when a source cannot be read.

Contract: design.md, "verdict.py", "`cplat component release target`" and "`cplat component release wait`". The new module is
imported inside the tests, so a missing one fails the test that needs it and nothing else."""
import json
import subprocess

import pytest

import cplat
from gates236_support import ReleaseWorld, git


@pytest.fixture()
def world(tmp_path, monkeypatch):
    return ReleaseWorld(tmp_path, monkeypatch)


def test_the_unknown_verdict_has_the_two_lines_the_data_and_exit_3_ac_236_1():  # AC-236.1
    import verdict
    u = verdict.Unknown("the jobs of ci run 42", "HTTP 502", "cplat component release wait --commit abc")
    assert verdict.UNKNOWN_EXIT == 3 and verdict.SOURCE_TRIES == 3
    assert u.lines() == ["UNKNOWN: the jobs of ci run 42: HTTP 502", "Re-check: cplat component release wait --commit abc"]
    assert u.data() == {"verdict": "unknown", "what": "the jobs of ci run 42", "reason": "HTTP 502",
                        "recheck": "cplat component release wait --commit abc"}


def test_a_failed_read_is_unreadable_and_a_missing_thing_is_not_found_ac_236_1(world):  # AC-236.1
    import verdict
    world.fail["api"] = "gh: HTTP 502: Bad Gateway"
    with pytest.raises(verdict.Unreadable) as e:
        verdict.gh_json(["api", "repos/acme/web/commits/x"], cwd=world.repo, what="the commit x in acme/web")
    assert e.value.what == "the commit x in acme/web" and "502" in e.value.reason and "\n" not in e.value.reason
    world.fail["api"] = "gh: No commit found for SHA: x (HTTP 422)"
    with pytest.raises(verdict.NotFound):
        verdict.gh_json(["api", "repos/acme/web/commits/x"], cwd=world.repo, what="the commit x in acme/web")
    world.fail.clear()
    world.fail["run list"] = "dial tcp: i/o timeout"
    with pytest.raises(verdict.Unreadable):
        verdict.gh_json(["run", "list"], cwd=world.repo, what="runs")


def test_waits_knows_the_unknown_result_ac_236_1():  # AC-236.1
    import waits
    assert waits.UNKNOWN == 3 and waits.RESULTS[3] == "unknown"


def test_a_run_list_that_cannot_be_read_gives_unknown_exit_3_with_a_recheck_ac_236_1(world, capsys):  # AC-236.1
    world.fail["run list"] = "HTTP 502"
    rc, out = world.wait(capsys)
    lines = out.splitlines()
    assert rc == 3
    assert any(ln.startswith("UNKNOWN: ") and "502" in ln for ln in lines)
    assert any(ln.startswith("Re-check: ") and "cplat component release wait" in ln for ln in lines)  # interface: the command line a caller runs to re-check
    assert not any(ln.startswith(("GREEN:", "RED:", "NO RUN:")) for ln in lines)


def test_the_unknown_json_carries_verdict_reason_and_recheck_ac_236_1(world, capsys):  # AC-236.1
    world.fail["run list"] = "dial tcp: i/o timeout"
    rc, out = world.wait(capsys, "--commit", world.sha, "--json")
    d = json.loads(out)
    assert rc == 3 and d["verdict"] == "unknown" and "timeout" in d["reason"]
    assert d["recheck"].startswith("cplat component release wait") and d["what"]  # interface: the command line a caller runs to re-check


def test_a_polling_wait_asks_source_tries_times_before_it_says_unknown_ac_236_1(world, capsys):  # AC-236.1
    import verdict
    world.fail["run list"] = "HTTP 500"
    rc, _ = world.wait(capsys)
    assert rc == 3 and len([c for c in world.calls if c[:2] == ["run", "list"]]) == verdict.SOURCE_TRIES


def test_a_tag_run_list_that_cannot_be_read_gives_unknown_ac_236_1(world, capsys):  # AC-236.1
    world.fail["run list"] = "HTTP 503"
    rc, out = world.wait(capsys, "--tag", "v0.1.0")
    assert rc == 3 and out.startswith("Tag: v0.1.0") and "UNKNOWN: " in out and "Re-check: " in out
    assert "published" not in out and "GREEN" not in out


def test_a_read_that_worked_and_found_no_run_is_still_no_run_ac_236_1(world, capsys):  # AC-236.1
    world.runs = []
    rc, out = world.wait(capsys, "--commit", world.sha, "--json")
    d = json.loads(out)
    assert rc == 1 and d["verdict"] == "no_run" and any(ln.startswith("NO RUN:") for ln in d["lines"])

def test_the_jobs_of_a_run_that_cannot_be_read_give_unknown_ac_236_1(world, capsys):  # AC-236.1
    world.fail["run view"] = "HTTP 502"
    rc, out = world.wait(capsys)
    assert rc == 3 and "UNKNOWN: the jobs of ci run 42: " in out and "GREEN" not in out


def clone(tmp_path, origin_url=None):
    """A clone with a commit on main and an origin: a bare local one that works, or `origin_url` (one that fails to fetch)."""
    origin, repo = tmp_path / "o.git", tmp_path / "c"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(origin)], check=True)
    subprocess.run(["git", "clone", "-q", str(origin), str(repo)], check=True, capture_output=True)
    (repo / "pyproject.toml").write_text('[project]\nname = "shop"\nversion = "0.2.1.dev0"\n')
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "feat: orders")
    git(repo, "push", "-q", "origin", "main")
    if origin_url:
        git(repo, "remote", "set-url", "origin", origin_url)
    return repo


def target(repo, capsys):
    capsys.readouterr()
    rc = cplat.main(["component", "release", "target", "--repo", str(repo), "--json"])
    return rc, json.loads(capsys.readouterr().out)


def test_release_target_says_unknown_when_the_fetch_fails_ac_236_1(tmp_path, monkeypatch, capsys):  # AC-236.1
    import comprelease
    repo = clone(tmp_path, str(tmp_path / "gone.git"))
    monkeypatch.setattr(comprelease, "shape_of", lambda r: ("library-python", False))
    rc, d = target(repo, capsys)
    assert rc == 3 and d["verdict"] == "unknown" and d["ok"] is False
    assert d["recheck"] == "cplat component release target" and d["reason"] and d["what"].startswith("origin of ")  # interface: the command line a caller runs to re-check
    assert "commit" not in d and "version" not in d and d["lines"][0].startswith("UNKNOWN: ")


def test_an_unreadable_staging_pin_is_unknown_not_a_refusal_ac_236_1(tmp_path, monkeypatch, capsys):  # AC-236.1
    import comprelease
    import core
    repo = clone(tmp_path)
    (repo / ".platform-app.yml").write_text("apps:\n  - acme/shop-gitops\n")
    monkeypatch.setattr(comprelease, "shape_of", lambda r: ("service-python", True))

    def pin(repo, apps, service):
        raise core.PlatformError("gh: HTTP 502")
    monkeypatch.setattr(comprelease, "staging_pin", pin)
    rc, d = target(repo, capsys)
    assert rc == 3 and d["verdict"] == "unknown" and d["what"].startswith("the staging pin of ")


def target_text(repo, capsys):
    capsys.readouterr()
    rc = cplat.main(["component", "release", "target", "--repo", str(repo)])
    return rc, capsys.readouterr().out.splitlines()


def test_release_target_text_says_unknown_with_its_recheck_when_the_fetch_fails_ac_236_1(tmp_path, monkeypatch, capsys):  # AC-236.1
    import comprelease
    repo = clone(tmp_path, str(tmp_path / "gone.git"))
    monkeypatch.setattr(comprelease, "shape_of", lambda r: ("library-python", False))
    rc, lines = target_text(repo, capsys)
    assert rc == 3 and lines and lines[0].startswith("UNKNOWN: origin of ")
    assert "Re-check: cplat component release target" in lines
    assert not any(ln.startswith(("Release:", "REFUSED:")) for ln in lines)


@pytest.mark.parametrize("error", ["gh: HTTP 502", "gh: HTTP 503: Service Unavailable", "gh: i/o timeout"])
def test_release_target_text_says_unknown_when_the_staging_pin_read_fails_ac_236_1(tmp_path, monkeypatch, capsys, error):  # AC-236.1
    import comprelease
    import core
    repo = clone(tmp_path)
    (repo / ".platform-app.yml").write_text("apps:\n  - acme/shop-gitops\n")
    monkeypatch.setattr(comprelease, "shape_of", lambda r: ("service-python", True))

    def pin(repo, apps, service):
        raise core.PlatformError(error)
    monkeypatch.setattr(comprelease, "staging_pin", pin)
    rc, lines = target_text(repo, capsys)
    assert rc == 3 and lines and lines[0].startswith("UNKNOWN: the staging pin of ") and error.split("gh: ")[1].split(":")[0] in lines[0]
    assert "Re-check: cplat component release target" in lines
    assert not any(ln.startswith(("Release:", "REFUSED:")) for ln in lines)


def test_ready_carries_a_verdict_ac_236_1(tmp_path, monkeypatch, capsys):  # AC-236.1
    import comprelease
    repo = clone(tmp_path)
    monkeypatch.setattr(comprelease, "shape_of", lambda r: ("library-python", False))
    rc, d = target(repo, capsys)
    assert rc == 0 and d.get("verdict") == "ready"


def test_a_refusal_carries_the_refused_verdict_ac_236_1(tmp_path, monkeypatch, capsys):  # AC-236.1
    import comprelease
    repo = clone(tmp_path)
    (repo / ".platform-app.yml").write_text("apps:\n  - acme/shop-gitops\n")
    monkeypatch.setattr(comprelease, "shape_of", lambda r: ("service-python", True))
    monkeypatch.setattr(comprelease, "staging_pin", lambda r, apps, service: None)
    rc, d = target(repo, capsys)
    assert rc == 1 and d.get("verdict") == "refused"
