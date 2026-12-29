"""Spec 282 acceptance tests: a merge `cplat` made writes `pr-merged` (AC-282.9) and a failed write changes nothing (AC-282.10).

Seam: the land of spec 171 in `land171_world` (a bare repository stands for GitHub, a `gh` stub answers from its state), through
both entries (`cplat component ship land` and `cplat pr wait --merge`). Contract: design.md "Writers", row `pr-merged`.
"""
import pytest

import support_282 as s
from land171_world import PR_URL, make_world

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


def test_a_merge_ends_the_same_when_its_event_cannot_be_written_ac_282_10(world, capsys):  # AC-282.10
    s.block_events()
    capsys.readouterr()
    rc = world.land("pr")
    cap = capsys.readouterr()
    assert rc == 0 and "already merged" not in cap.out
    assert world.events("merged"), "the merge itself happened"
    assert len(s.notes(cap.err)) == 1
    assert not [ln for ln in cap.out.splitlines() if ln.startswith(s.NOTE)]    # the note goes to stderr only
