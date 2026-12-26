"""Spec 279 acceptance tests: the ship merges a recorded PR it did not open, in plan order, without changing it (AC-279.3), and
leaves the dev PR of a joint run to the system ship (AC-279.5); the ship's own gitops PR is merged as before (AC-279.7, guard).

`ship.merge_gitops` is called as the land and deploy phases call it; the state is written as `gitops use` writes it (design.md,
"State"). Seams: `test_ship_checks.Gh` behind `gitops279_support.Prs`; every `gh pr merge` the ship runs is kept whole.
"""
import contextlib
import inspect

import pytest

import appship_merge
import core
import ship
from gitops279_support import GITOPS, add_task, install_prs, link_product, pr_url, system_ship_state, use
from test_ship import check, git, repo  # noqa: F401  (repo is a fixture)
from test_ship_checks import gh, gitops_plan  # noqa: F401  (gh is a fixture)

URL = pr_url(12)
OWN = pr_url(3)
GREEN = [{"name": "quality", "state": "SUCCESS", "bucket": "pass", "link": f"https://github.com/{GITOPS}/actions/runs/77/job/1"}]
RED = [{"name": "quality", "state": "FAILURE", "bucket": "fail", "link": f"https://github.com/{GITOPS}/actions/runs/77/job/1"}]
DRAFT_LINE = ("gitops PR {url} ({task}) is a draft: ask its author to mark it ready for review, then run the ship again; "
              "nothing more was merged")


@pytest.fixture()
def prs(gh, monkeypatch):  # noqa: F811
    p = install_prs(monkeypatch, gh)
    real = ship.run
    p.merge_cmds = []

    def wrapped(cmd, **kw):
        if cmd[:3] == ["gh", "pr", "merge"]:
            p.merge_cmds.append(list(cmd))
        return real(cmd, **kw)
    monkeypatch.setattr(ship, "run", wrapped)
    gh.gitops_checks = [GREEN]
    return p


@pytest.fixture()
def run(repo, prs):  # noqa: F811
    gitops_plan(repo)
    ship.start(repo, "7", True)
    return repo


def record(repo, url=URL, task="g1", *, opened_by="person", with_system=False, merged=False):
    """The state `gitops use` leaves for `task` (design.md, "State": no branch)."""
    st = ship.load_state(repo)
    info = {"repo": GITOPS, "order": "before-merge", "pr": url, "recorded": True, "opened_by": opened_by, "with_system": with_system}
    if merged:
        info["merged"] = True
    st.setdefault("gitops", {})[task] = info
    ship.save_state(repo, st)
    return ship.load_state(repo)


def merge(repo, st):
    return ship.merge_gitops(repo, st, "before-merge", 600, 10, 3600)


# ---------------- AC-279.3: a recorded PR is merged in plan order and left alone ----------------

def test_an_open_recorded_pr_is_waited_for_and_merged_without_deleting_its_branch(run, prs, gh):  # AC-279.3
    prs.add(URL)
    ok, lines = merge(run, record(run))
    assert ok
    assert prs.merge_cmds == [["gh", "pr", "merge", URL, "--squash"]]
    assert any(c[:2] == ["pr", "checks"] and c[2] == URL for c in prs.calls)
    assert f"merged gitops task g1 (before-merge): {URL}" in lines
    assert ship.load_state(run)["gitops"]["g1"]["merged"] is True


def test_a_recorded_pr_is_never_edited_closed_pushed_to_or_given_a_service_ref(run, prs, gh):  # AC-279.3
    prs.add(URL)
    merge(run, record(run))
    assert not prs.named("pr", "edit") and not prs.named("pr", "close") and not prs.named("pr", "comment")
    assert "--delete-branch" not in prs.merge_cmds[0]
    assert gh.pushes == []


def test_a_draft_the_system_ship_opened_is_marked_ready_first(run, prs):  # AC-279.3
    prs.add(URL, draft=True)
    ok, _ = merge(run, record(run, opened_by="system-ship"))
    assert ok and ["pr", "ready", URL] in prs.calls
    assert prs.calls.index(["pr", "ready", URL]) < prs.calls.index(next(c for c in prs.calls if c[:2] == ["pr", "checks"]))
    assert prs.merge_cmds == [["gh", "pr", "merge", URL, "--squash"]]


def test_a_draft_a_person_opened_stops_the_ship_with_one_line(run, prs):  # AC-279.3
    prs.add(URL, draft=True)
    ok, lines = merge(run, record(run, opened_by="person"))
    assert not ok
    assert lines[-1] == DRAFT_LINE.format(url=URL, task="g1")
    assert not prs.named("pr", "ready") and not prs.named("pr", "checks") and prs.merge_cmds == []
    assert "merged" not in ship.load_state(run)["gitops"]["g1"]


def used(repo, capsys, prs, **kw):
    """Record URL the way a person does: `gitops use`."""
    prs.add(URL, **kw)
    rc, out, err = use(capsys, repo, URL)
    assert rc == 0, out + err
    return ship.load_state(repo)


def test_a_red_check_stops_the_ship_with_the_report_of_its_own_pr(run, prs, gh, capsys):  # AC-279.3
    st = used(run, capsys, prs)
    gh.gitops_checks = [RED]
    ok, lines = merge(run, st)
    assert not ok and prs.merge_cmds == []
    assert "gitops task g1 (before-merge) is red; nothing more was merged" in lines
    assert "merged" not in ship.load_state(run)["gitops"]["g1"]


def test_a_recorded_pr_closed_without_merging_is_an_error(run, prs, capsys):  # AC-279.3
    st = used(run, capsys, prs)
    prs.add(URL, state="CLOSED")                                              # closed after it was recorded
    with pytest.raises(core.PlatformError, match="was closed without merging"):
        merge(run, st)
    assert prs.merge_cmds == [] and not prs.named("pr", "edit")


def test_a_pr_merged_when_it_was_recorded_counts_as_done(run, prs, capsys):  # AC-279.3
    st = used(run, capsys, prs, state="MERGED")
    assert st["gitops"]["g1"]["merged"] is True
    ok, _ = merge(run, st)
    assert ok and prs.merge_cmds == [] and not [c for c in prs.calls if c[:2] in (["pr", "checks"], ["pr", "ready"])]


def test_a_pr_that_covers_two_tasks_is_merged_once_at_the_first(run, prs):  # AC-279.3
    add_task(run, "g2", files=[])
    prs.add(URL)
    st = record(run)
    st = record(run, task="g2")
    ok, lines = merge(run, st)
    assert ok and prs.merge_cmds == [["gh", "pr", "merge", URL, "--squash"]]
    assert f"gitops task g2 (before-merge): {URL} merged with g1" in lines
    assert ship.load_state(run)["gitops"]["g2"]["merged"] is True
    assert len([c for c in prs.calls if c[:2] == ["pr", "checks"]]) >= 1


def test_the_system_ship_merge_slot_merges_a_recorded_pr_without_deleting_its_branch(run, prs, monkeypatch, tmp_path):  # AC-279.3
    link_product(run, system_ship_state(tmp_path))
    prs.add(URL)
    taken = []
    monkeypatch.setattr(appship_merge, "slot", lambda *a, **k: contextlib.nullcontext())
    monkeypatch.setattr(appship_merge, "plan_index", lambda *a, **k: 0)
    monkeypatch.setattr(appship_merge, "merge", lambda gitops_dir, pr, me, **kw: taken.append((pr, kw)))
    ok, _ = merge(run, record(run))
    assert ok
    assert [(pr, kw.get("delete_branch")) for pr, kw in taken] == [(URL, False)]
    assert prs.merge_cmds == []


def test_the_merge_slot_function_keeps_the_branch_only_when_told_to():  # AC-279.3
    param = inspect.signature(appship_merge.merge).parameters.get("delete_branch")
    assert param is not None, "appship_merge.merge has no delete_branch keyword"
    assert param.default is True and param.kind is inspect.Parameter.KEYWORD_ONLY


def test_the_slot_merge_of_a_recorded_pr_leaves_out_delete_branch(run, monkeypatch, tmp_path):  # AC-279.3
    """The real `appship_merge.merge` asks `gh pr merge`; with delete_branch=False it must not ask for the branch to go."""
    calls = []

    def fake_gh(args, *, cwd, check=True):
        calls.append(list(args))
        return '{"mergeable": "MERGEABLE", "state": "OPEN"}' if args[:2] == ["pr", "view"] else ""
    monkeypatch.setattr(ship, "gh", fake_gh)
    system = system_ship_state(tmp_path)
    assert "delete_branch" in inspect.signature(appship_merge.merge).parameters
    appship_merge.merge(system, URL, "shop-api", cwd=run, delete_branch=False)
    appship_merge.merge(system, OWN, "shop-api", cwd=run)
    merges = [c for c in calls if c[:2] == ["pr", "merge"]]
    assert merges == [["pr", "merge", URL, "--squash"], ["pr", "merge", OWN, "--squash", "--delete-branch"]]


# ---------------- AC-279.5: a joint run's dev PR lands with the system ship ----------------

def test_a_pr_that_lands_with_the_system_ship_is_neither_waited_for_nor_merged(run, prs):  # AC-279.5
    prs.add(URL)
    ok, lines = merge(run, record(run, opened_by="system-ship", with_system=True))
    assert ok and prs.merge_cmds == []
    assert f"gitops task g1 (before-merge): {URL} lands with the system ship (spec 144)" in lines
    assert not [c for c in prs.calls if c[:2] in (["pr", "checks"], ["pr", "ready"], ["pr", "edit"])]
    assert "merged" not in ship.load_state(run)["gitops"]["g1"]


def test_a_draft_dev_pr_of_a_joint_run_is_not_marked_ready_by_the_component_ship(run, prs):  # AC-279.5
    prs.add(URL, draft=True)
    ok, lines = merge(run, record(run, opened_by="system-ship", with_system=True))
    assert ok and not prs.named("pr", "ready") and prs.merge_cmds == []


def test_land_merges_the_component_pr_and_leaves_the_dev_pr(run, prs, gh):  # AC-279.5
    prs.add(URL)
    record(run, opened_by="system-ship", with_system=True)
    git(run, "checkout", "-qb", "feature/007-price-alerts")
    (run / "body.md").write_text("b")
    ship.open_pr(run, "feat(alerts): price alerts", run / "body.md")
    gh.checks = [[check("test", "pass")]]
    ok, lines = ship.land(run, timeout=600, interval=10)
    assert ok
    assert [c[3] for c in prs.merge_cmds] == ["https://github.com/acme/shop-api/pull/7"]
    assert any("lands with the system ship (spec 144)" in ln and URL in ln for ln in lines)


# ---------------- AC-279.7 (guard): the ship's own gitops PR is merged as before ----------------

def test_the_ships_own_draft_pr_is_readied_merged_and_its_branch_deleted(run, prs):  # AC-279.7
    prs.add(OWN, draft=True)
    st = ship.load_state(run)
    st["gitops"] = {"g1": {"repo": GITOPS, "order": "before-merge", "branch": "spec/x-g1", "pr": OWN}}
    ship.save_state(run, st)
    ok, lines = merge(run, ship.load_state(run))
    assert ok and ["pr", "ready", OWN] in prs.calls
    assert prs.merge_cmds == [["gh", "pr", "merge", OWN, "--squash", "--delete-branch"]]
    assert f"merged gitops task g1 (before-merge): {OWN}" in lines


def test_a_gitops_task_without_a_pr_still_stops_the_merge(run, prs):  # AC-279.7
    with pytest.raises(core.PlatformError, match="gitops task g1 \\(before-merge\\) has no PR; nothing was merged"):
        merge(run, ship.load_state(run))
