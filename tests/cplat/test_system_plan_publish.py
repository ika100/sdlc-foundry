"""/system:plan merges its plan PR on green CI (`cplat system plan publish`), so that the next `/system:ship` does not wait.

Journey 40: the system ship waited on `pr wait --merge` of the open plan PR at its start. Seams: `sysplan.git`,
`appship.open_pr` and `pr.wait` are replaced; the spec and plan are real files.
"""
import pytest

import appship
import cplat
import pr as prmod
import structure
import sysplan
from core import PlatformError
from test_spec import make

SID = "007-price-alerts"
PLAN = """---
plan_id: 007-price-alerts
spec: 007-price-alerts
repos:
  - id: shop-gitops
    shape: gitops-app
  - id: alerts-svc
    shape: service-python
---

# Plan
"""


@pytest.fixture
def world(tmp_path, monkeypatch):
    make(tmp_path, status="approved", plan=False)
    (tmp_path / "docs" / "plan").mkdir(parents=True)
    (tmp_path / "docs" / "plan" / f"{SID}.md").write_text(PLAN)
    calls = {"git": [], "open": [], "wait": [], "branch": f"docs/spec-{SID}", "dirty": "", "green": True}

    def git(repo, *args):
        calls["git"].append(args)
        if args[:1] == ("rev-parse",):
            return calls["branch"]
        if args[:1] == ("status",):
            return calls["dirty"]
        return ""

    def open_pr(repo, branch, title, body, *, spec):
        calls["open"].append((branch, title, body, spec))
        return "https://github.com/acme/shop-gitops/pull/9"

    def wait(repo, pr, merge, timeout, interval, queue_timeout, *a, **kw):
        calls["wait"].append((pr, merge))
        return (True, [f"merged {pr}"]) if calls["green"] else (False, ["check ci failed on 9: lint"])

    monkeypatch.setattr(sysplan, "git", git)
    monkeypatch.setattr(appship, "open_pr", open_pr)
    monkeypatch.setattr(prmod, "wait", wait)
    return tmp_path, calls


def test_publish_pushes_opens_and_merges_the_plan_pr_then_lands_on_main(world):
    root, calls = world
    ok, lines = sysplan.publish(root, "007", True, 60)
    assert ok
    assert ("push", "-q", "-u", "origin", f"docs/spec-{SID}") in calls["git"]
    branch, title, body, spec = calls["open"][0]
    assert branch == f"docs/spec-{SID}" and spec == SID and SID in title
    assert "alerts-svc" in body and "2 acceptance criteria" in body
    assert calls["wait"] == [("https://github.com/acme/shop-gitops/pull/9", True)]
    assert calls["git"][-2:] == [("switch", "-q", "main"), ("pull", "-q", "--ff-only", "origin", "main")]


def test_no_merge_opens_the_pr_for_review_and_waits_for_nothing(world):
    root, calls = world
    ok, lines = sysplan.publish(root, SID, False, 60)
    assert ok and calls["open"] and calls["wait"] == []
    assert ("switch", "-q", "main") not in calls["git"]
    assert any("--no-merge" in ln for ln in lines)


def test_a_red_check_fails_and_stays_on_the_plan_branch(world):
    root, calls = world
    calls["green"] = False
    assert sysplan.main(["--repo", str(root), "publish", SID]) == 1
    assert ("switch", "-q", "main") not in calls["git"]


def test_refuses_another_branch_or_an_uncommitted_plan_before_pushing(world):
    root, calls = world
    calls["branch"] = "main"
    with pytest.raises(PlatformError, match="not the plan's branch"):
        sysplan.publish(root, SID, True, 60)
    calls["branch"], calls["dirty"] = f"docs/spec-{SID}", f" M docs/plan/{SID}.md"
    with pytest.raises(PlatformError, match="uncommitted"):
        sysplan.publish(root, SID, True, 60)
    assert not any(a[:1] == ("push",) for a in calls["git"]) and calls["open"] == []


def test_the_command_is_wired_and_the_prompt_runs_it():
    assert cplat.NOUNS["system"]["plan"] == ("sysplan", [])
    assert structure.points_to("plugins/system/commands/plan.md", "cplat system plan")
