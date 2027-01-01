"""Spec 282 acceptance tests: a merge `cplat` made writes `pr-merged` (AC-282.9) and a failed write changes nothing (AC-282.10).

Seam: the land of spec 171 in `land171_world` (a bare repository stands for GitHub, a `gh` stub answers from its state), through
both entries (`cplat component ship land` and `cplat pr wait --merge`). Contract: design.md "Writers", row `pr-merged`.
"""
import json

import pytest

import support_282 as s
from gitops279_support import GITOPS
from land171_world import PR_URL, make_world
from test_279_merge_recorded import URL, merge, prs, record, run  # noqa: F401  (fixtures and helpers of spec 279)
from test_ship import repo  # noqa: F401  (fixture)
from test_ship_checks import gh  # noqa: F401  (fixture)

GITOPS_PR = f"https://github.com/{GITOPS}/pull/12"

ENTRIES = ["ship", "pr"]
NUMBER = PR_URL.rsplit("/", 1)[1]


@pytest.fixture()
def world(tmp_path, monkeypatch):
    return make_world(tmp_path, monkeypatch)


def merged_events():
    return [e for e in s.retained() if e["kind"] == "pr-merged"]


@pytest.mark.parametrize("entry", ENTRIES)
def test_a_merge_cplat_made_writes_one_pr_merged_ac_282_9(world, entry):  # AC-282.9
    assert world.land(entry) == 0
    [e] = merged_events()
    assert (e["repo"], e["ref"], e["outcome"], e["run_kind"]) == ("acme/shop-api", NUMBER, "merged", None)


def test_a_pull_request_found_merged_already_writes_none_ac_282_9(world):  # AC-282.9
    world.configure(pr={"state": "MERGED", "mergeCommit": {"oid": world.main_tip()}})
    assert world.land("ship") == 0
    assert merged_events() == []


def test_a_merge_refused_by_github_writes_none_ac_282_9(world):  # AC-282.9
    world.configure(merge_fail="Pull request is not mergeable: the base branch policy prohibits the merge.")
    assert world.land("ship") != 0
    assert merged_events() == []


# ---------------------------------------------------------------- the system repo's merge (appship_merge.merge)

def fake_gitops_merge(monkeypatch, view):
    """`ship.gh` answers the PR view with `view` and the merge with nothing; the ship state of the system repo is not needed."""
    import appship_merge
    import ship
    calls = []

    def gh(args, *, cwd, check=True):
        calls.append(list(args))
        return json.dumps(view) if args[:2] == ["pr", "view"] else ""

    monkeypatch.setattr(ship, "gh", gh)
    monkeypatch.setattr(appship_merge.state, "update", lambda gitops_dir, change: None)
    monkeypatch.setattr(appship_merge, "sleep", lambda seconds: None)
    return calls


def test_a_gitops_pr_merged_through_the_slot_writes_pr_merged_ac_282_9(tmp_path, monkeypatch):  # AC-282.9
    import appship_merge
    calls = fake_gitops_merge(monkeypatch, {"mergeable": "MERGEABLE", "state": "OPEN"})
    appship_merge.merge(tmp_path, GITOPS_PR, "shop-api", cwd=tmp_path)
    assert any(c[:3] == ["pr", "merge", GITOPS_PR] for c in calls)
    [e] = merged_events()
    assert (e["repo"], e["ref"], e["outcome"], e["run_kind"]) == (GITOPS, "12", "merged", None)


def test_a_gitops_pr_found_merged_already_writes_none_ac_282_9(tmp_path, monkeypatch):  # AC-282.9
    import appship_merge
    calls = fake_gitops_merge(monkeypatch, {"mergeable": "UNKNOWN", "state": "MERGED"})
    appship_merge.merge(tmp_path, GITOPS_PR, "shop-api", cwd=tmp_path)
    assert not any(c[:2] == ["pr", "merge"] for c in calls)
    assert merged_events() == []


# ---------------------------------------------------------------- the ship's gitops merge (ship.merge_gitops, spec 279 world)

def test_the_ship_merging_a_gitops_pr_writes_pr_merged_ac_282_9(run, prs):  # AC-282.9
    prs.add(URL)
    ok, _ = merge(run, record(run))
    assert ok and prs.merge_cmds == [["gh", "pr", "merge", URL, "--squash"]]
    [e] = merged_events()
    assert (e["repo"], e["ref"], e["outcome"]) == (GITOPS, "12", "merged")


def test_the_ship_writes_nothing_for_a_gitops_pr_it_left_to_the_system_ship_ac_282_9(run, prs):  # AC-282.9
    prs.add(URL)
    ok, _ = merge(run, record(run, opened_by="system-ship", with_system=True))
    assert ok and prs.merge_cmds == []
    assert merged_events() == []


def test_a_merge_ends_the_same_when_its_event_cannot_be_written_ac_282_10(world, capsys):  # AC-282.10
    s.block_events()
    capsys.readouterr()
    rc = world.land("pr")
    cap = capsys.readouterr()
    assert rc == 0 and "already merged" not in cap.out
    assert world.events("merged"), "the merge itself happened"
    assert len(s.notes(cap.err)) == 1
    assert not [ln for ln in cap.out.splitlines() if ln.startswith(s.NOTE)]    # the note goes to stderr only
