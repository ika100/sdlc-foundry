"""Spec 236 (#1263), AC-236.4: runs are read by the commit's full 40-character SHA (from a short SHA, a branch or a tag), and a
queued or running job never gives GREEN, ready or published; `release wait` at its time limit with a job still running says
UNKNOWN naming the job and the run link.

Contract: design.md, "`cplat component release wait`" and "`cplat next` dev state"."""
import json

import pytest

from gates236_support import ReleaseWorld


@pytest.fixture()
def world(tmp_path, monkeypatch):
    return ReleaseWorld(tmp_path, monkeypatch)


@pytest.mark.parametrize("ref", ["short", "branch", "tag"])
def test_any_ref_is_read_by_the_full_sha_and_the_output_names_it_ac_236_4(world, capsys, ref):  # AC-236.4
    given = {"short": world.sha[:7], "branch": "feature", "tag": "v0.1.0"}[ref]
    rc, out = world.wait(capsys, "--commit", given)
    assert rc == 0 and out.splitlines()[0] == f"Commit: {world.sha}"
    listed = [c for c in world.calls if c[:2] == ["run", "list"]]
    assert listed and all(c[c.index("--commit") + 1] == world.sha for c in listed)
    assert f"on {world.sha}" in out


def test_resolve_commit_returns_the_full_sha_for_branch_and_tag_ac_236_4(world):  # AC-236.4
    import comprelease
    for ref in (world.sha[:7], "feature", "v0.1.0", world.sha):
        assert comprelease.resolve_commit(world.repo, ref) == world.sha


def test_a_ref_nobody_knows_is_refused_at_once_ac_236_4(world, capsys):  # AC-236.4
    rc, out = world.wait(capsys, "--commit", "no-such-ref", "--json")
    d = json.loads(out)
    assert rc == 1 and d["verdict"] == "no_commit" and "UNKNOWN" not in " ".join(d["lines"])


def test_a_failed_commit_lookup_is_unknown_not_a_missing_commit_ac_236_4(world, capsys):  # AC-236.4
    world.fail["api"] = "dial tcp: i/o timeout"
    rc, out = world.wait(capsys, "--commit", "bbbbbbb")
    lines = out.splitlines()
    assert rc == 3 and any(ln.startswith("UNKNOWN: the commit bbbbbbb in acme/web: ") for ln in lines)
    assert "NO COMMIT" not in out


def test_a_job_still_running_is_no_green_and_unknown_at_the_time_limit_ac_236_4(world, capsys):  # AC-236.4
    world.runs = [{"databaseId": 42, "status": "in_progress", "conclusion": ""}]
    world.jobs = [{"databaseId": 7, "name": "docker (amd64, ubuntu-latest)", "status": "in_progress", "conclusion": None}]
    rc, out = world.wait(capsys, "--commit", world.sha, "--timeout", "60", "--json")
    d = json.loads(out)
    assert rc == 3 and d["verdict"] == "unknown"
    assert "docker (amd64, ubuntu-latest)" in d["reason"] and "in_progress" in d["reason"]
    assert "https://github.com/acme/web/actions/runs/42" in d["reason"]
    assert d["recheck"].startswith("cplat component release wait --commit " + world.sha)  # interface: the command line a caller runs to re-check
    assert not any(ln.startswith(("GREEN", "ready")) for ln in d["lines"])


def test_a_completed_run_with_a_job_still_queued_is_no_green_ac_236_4(world, capsys):  # AC-236.4
    world.jobs = [{"databaseId": 7, "name": "docker (amd64, ubuntu-latest)", "status": "queued", "conclusion": None}]
    rc, out = world.wait(capsys, "--commit", world.sha, "--timeout", "30")
    assert rc == 3 and "GREEN" not in out and "queued" in out


def test_the_tags_release_image_job_still_running_is_not_published_ac_236_4(world, capsys):  # AC-236.4
    world.tag_runs = [{"databaseId": 43, "status": "in_progress", "conclusion": ""}]
    world.jobs = [{"databaseId": 9, "name": "release-image (ubuntu-latest)", "status": "in_progress", "conclusion": None}]
    rc, out = world.wait(capsys, "--tag", "v0.1.0", "--timeout", "60")
    assert rc == 3 and "UNKNOWN: " in out and "release-image" in out
    assert "published" not in out and "ready for prod" not in out and "GREEN" not in out


def test_a_tag_run_without_a_successful_release_image_job_is_not_green_ac_236_4(world, capsys):  # AC-236.4
    world.jobs = [{"databaseId": 6, "name": "test", "status": "completed", "conclusion": "success"}]
    rc, out = world.wait(capsys, "--tag", "v0.1.0")
    assert rc == 1 and "RED:" in out and "GREEN" not in out


def test_the_tag_wait_reads_the_tag_run_by_the_full_sha_ac_236_4(world, capsys):  # AC-236.4
    world.jobs = [{"databaseId": 9, "name": "release-image (ubuntu-latest)", "status": "completed", "conclusion": "success"}]
    rc, out = world.wait(capsys, "--tag", "v0.1.0")
    assert rc == 0 and out.splitlines()[0] == "Tag: v0.1.0" and "GREEN:" in out
    listed = [c for c in world.calls if c[:2] == ["run", "list"]]
    assert listed and all("--commit" in c and c[c.index("--commit") + 1] == world.sha for c in listed)


def test_wait_json_has_the_documented_keys_ac_236_4(world, capsys):  # AC-236.4
    rc, out = world.wait(capsys, "--commit", world.sha, "--json")
    d = json.loads(out)
    assert rc == 0 and set(d) >= {"verdict", "commit", "tag", "run", "lines", "reason", "recheck", "what", "findings"}
    assert d["commit"] == world.sha and d["tag"] is None and d["run"]["id"] == 42 and d["findings"] == []
