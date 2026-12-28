"""Spec 279, t3 unit tests: `merge_gitops` for a recorded PR and `appship_merge.merge(delete_branch=...)`.

The acceptance tests are in `test_279_merge_recorded.py`; these pin the edges of the code: a recorded PR is never edited or pushed to,
a person's draft stops the merge before any check, and the ship's own PR still deletes its branch.
"""
import pytest

import appship_merge
import ship
from gitops279_support import add_task, install_prs, pr_url
from test_279_merge_recorded import GREEN, OWN, URL, merge, prs, record, run  # noqa: F401  (fixtures)
from test_ship import repo  # noqa: F401
from test_ship_checks import gh  # noqa: F401


def test_a_recorded_pr_gets_no_edit_no_push_and_no_delete_branch(run, prs, gh):
    prs.add(URL)
    ok, _ = merge(run, record(run))
    assert ok
    assert not prs.named("pr", "edit") and gh.pushes == []
    assert prs.merge_cmds == [["gh", "pr", "merge", URL, "--squash"]]


def test_a_persons_draft_stops_before_any_check_or_merge(run, prs):
    prs.add(URL, draft=True)
    ok, lines = merge(run, record(run, opened_by="person"))
    assert not ok and "is a draft" in lines[-1]
    assert not prs.named("pr", "checks") and prs.merge_cmds == []


def test_the_system_ships_draft_is_readied(run, prs):
    prs.add(URL, draft=True)
    ok, _ = merge(run, record(run, opened_by="system-ship"))
    assert ok and ["pr", "ready", URL] in prs.calls


def test_a_with_system_pr_is_left_alone(run, prs):
    prs.add(URL)
    ok, lines = merge(run, record(run, opened_by="system-ship", with_system=True))
    assert ok and prs.merge_cmds == [] and not prs.named("pr", "checks")
    assert any("lands with the system ship (spec 144)" in ln for ln in lines)


def test_one_pr_over_two_tasks_is_merged_once(run, prs):
    add_task(run, "g2", files=[])
    prs.add(URL)
    record(run)
    ok, lines = merge(run, record(run, task="g2"))
    assert ok and len(prs.merge_cmds) == 1
    assert f"gitops task g2 (before-merge): {URL} merged with g1" in lines


def test_the_ships_own_pr_still_deletes_its_branch(run, prs):
    prs.add(OWN)
    st = ship.load_state(run)
    st["gitops"] = {"g1": {"repo": "acme/shop-gitops", "order": "before-merge", "branch": "spec/x-g1", "pr": OWN}}
    ship.save_state(run, st)
    ok, _ = merge(run, ship.load_state(run))
    assert ok and prs.merge_cmds == [["gh", "pr", "merge", OWN, "--squash", "--delete-branch"]]


def test_slot_merge_delete_branch_defaults_to_true(monkeypatch, tmp_path):
    calls = []
    monkeypatch.setattr(ship, "gh", lambda args, *, cwd, check=True: calls.append(list(args)) or
                        ('{"mergeable": "MERGEABLE", "state": "OPEN"}' if args[:2] == ["pr", "view"] else ""))
    monkeypatch.setattr(appship_merge.state, "update", lambda *a, **k: None)
    appship_merge.merge(tmp_path, URL, "shop-api", cwd=tmp_path)
    appship_merge.merge(tmp_path, URL, "shop-api", cwd=tmp_path, delete_branch=False)
    merges = [c for c in calls if c[:2] == ["pr", "merge"]]
    assert merges == [["pr", "merge", URL, "--squash", "--delete-branch"], ["pr", "merge", URL, "--squash"]]
