"""Spec 244 acceptance tests: the system ship opens its completion PR (`docs(spec): <id> done`) during `land`'s dev wait,
`complete` merges it on green, a red end closes it, a resume reuses or rebuilds it (design.md "Contract").

Seams: the worlds of spec 097 (`World`) and spec 144 (`JointWorld`): real git on a local bare origin, fake `gh`, `kubectl`
and `devbox`. The fake `gh` here also closes PRs (`--delete-branch` removes the branch on the origin), takes `pr comment`
and can report a number of polls of a PR's checks as pending (`pending: {<pr number>: <polls>}` in its config).
"""
import importlib
import json
import re
import subprocess
import sys

import pytest

import envwait
import ship
from test_144_joint_pr import GH_144, WEB_SHA, JointWorld
from test_appship_097 import FAKE_GH, GITOPS, SHA, SPEC, World, all_passed, git
from waiting import with_prelude

GH = FAKE_GH.replace(
    'elif args[:2] == ["pr", "checks"]:\n    n = num(args[2])\n    if n in cfg.get("red", [])',
    'elif args[:2] == ["pr", "checks"]:\n    n = num(args[2])\n'
    '    if cfg.get("pending", {}).get(n, 0) > 0:\n'
    '        cfg["pending"][n] -= 1\n'
    '        save()\n'
    '        print(json.dumps([{"name": "validate", "state": "IN_PROGRESS", "bucket": "pending", "link": "https://github.com/acme/shop-gitops/actions/runs/9/job/2"}]))\n'
    '    elif n in cfg.get("red", [])',
).replace(
    'elif args[:2] == ["pr", "ready"]:',
    'elif args[:2] == ["pr", "close"]:\n'
    '    n = num(args[2])\n'
    '    cfg["prs"][n]["state"] = "CLOSED"\n'
    '    save()\n'
    '    if "--delete-branch" in args:\n'
    '        subprocess.run(["git", "--git-dir", cfg["origin"], "update-ref", "-d", "refs/heads/" + cfg["prs"][n]["branch"]])\n'
    'elif args[:2] == ["pr", "comment"]:\n'
    '    pass\n'
    'elif args[:2] == ["pr", "ready"]:',
).replace(
    'elif args[:2] == ["run", "list"] or args[:1] == ["api"]',
    'elif args[:2] == ["run", "list"]:\n'
    '    print(json.dumps(cfg.get("runs", [])))\n'
    'elif args[:1] == ["api"]',
)
assert GH != FAKE_GH and "pending" in GH and "--delete-branch" in GH and GH_144


def install_gh(world):
    f = world.bin / "gh"
    f.write_text(with_prelude(GH % {"py": sys.executable, "sha": SHA}))


class PlainWorld(World):
    def __init__(self, tmp_path, monkeypatch, capsys):
        super().__init__(tmp_path, monkeypatch, capsys)
        install_gh(self)


class JointWorld244(JointWorld):
    def __init__(self, tmp_path, monkeypatch, capsys):
        super().__init__(tmp_path, monkeypatch, capsys)
        install_gh(self)


@pytest.fixture()
def w(tmp_path, monkeypatch, capsys):
    return PlainWorld(tmp_path, monkeypatch, capsys)


@pytest.fixture()
def j(tmp_path, monkeypatch, capsys):
    return JointWorld244(tmp_path, monkeypatch, capsys)


def done_prs(world):
    return {n: p for n, p in world.cfg()["prs"].items() if p["branch"] == f"docs/done-{SPEC}"}


def the_done_pr(world):
    prs = done_prs(world)
    assert len(prs) == 1, f"expected one docs/done-{SPEC} PR, found {len(prs)}"
    return next(iter(prs.values()))


def completion_url(world):
    url = world.state().get("completion_pr")
    assert url, "the run state records no completion_pr"
    return url


def spec_status(world):
    return re.search(r"^status: (\w+)", world.origin_file(f"docs/specs/{SPEC}/spec.md"), re.M).group(1)


# ---------------- t1: appship_done, complete, escalate (plain world, no dev PR) ----------------

def test_complete_merges_an_earlier_opened_completion_pr_without_a_check_wait_ac_244_2(w, monkeypatch):  # AC-244.2
    all_passed(w)
    appship_done = importlib.import_module("appship_done")
    url, _ = appship_done.ensure(w.gitops)
    assert w.state()["completion_pr"] == url
    sleeps = []
    monkeypatch.setattr(ship, "sleep", sleeps.append)
    r = w.app("complete")
    assert r.rc == 0, r.out
    assert sleeps == []                                       # every check had finished: no wait before the merge
    prs = done_prs(w)
    assert len(prs) == 1 and next(iter(prs.values()))["url"] == url and next(iter(prs.values()))["state"] == "MERGED"
    assert len(w.made("pr", "create")) == 1                   # complete reused the PR
    merge = w.made("pr", "merge")
    assert len(merge) == 1 and merge[0][2] == url and "--admin" not in merge[0]
    assert "status: done" in w.origin_file(f"docs/specs/{SPEC}/spec.md")
    assert "status: completed" in w.origin_file(f"docs/plan/{SPEC}.md")
    assert w.state()["phase"] == "done"


def test_complete_waits_only_for_the_checks_still_running_ac_244_3(w, monkeypatch):  # AC-244.3
    all_passed(w)
    appship_done = importlib.import_module("appship_done")
    url, _ = appship_done.ensure(w.gitops)
    n = url.rsplit("/", 1)[-1]
    w.cfg(pending={n: 2})
    sleeps = []
    monkeypatch.setattr(ship, "sleep", sleeps.append)
    r = w.app("complete")
    assert r.rc == 0, r.out
    assert sleeps                                             # it waited for the remaining checks ...
    assert len(w.made("pr", "checks")) >= 3                   # ... through the check watch ...
    assert len(w.made("pr", "create")) == 1                   # ... on the PR opened earlier
    merge = w.made("pr", "merge")
    assert len(merge) == 1 and merge[0][2] == url
    assert w.cfg()["prs"][n]["state"] == "MERGED"
    assert w.state()["phase"] == "done"


def test_ensure_reuses_an_open_completion_pr_ac_244_5(w):  # AC-244.5
    w.started()
    appship_done = importlib.import_module("appship_done")
    url, _ = appship_done.ensure(w.gitops)
    again, _ = appship_done.ensure(w.gitops)
    assert again == url
    assert len(done_prs(w)) == 1 and len(w.made("pr", "create")) == 1
    assert w.state()["completion_pr"] == url


def test_ensure_rebuilds_a_conflicting_completion_pr_on_the_same_pr_ac_244_5(w):  # AC-244.5
    w.started()
    appship_done = importlib.import_module("appship_done")
    url, _ = appship_done.ensure(w.gitops)
    n = url.rsplit("/", 1)[-1]
    (w.gitops / "NOTES.md").write_text("a person's change on main\n")
    git(w.gitops, "add", "-A")
    git(w.gitops, "commit", "-qm", "docs: notes")
    git(w.gitops, "push", "-q", "origin", "main")
    git(w.gitops, "fetch", "-q", "origin")
    cfg = w.cfg()
    cfg["prs"][n]["mergeable"] = "CONFLICTING"
    w.cfg(prs=cfg["prs"])
    again, lines = appship_done.ensure(w.gitops)
    assert again == url                                       # the same PR, no second one
    assert len(done_prs(w)) == 1 and len(w.made("pr", "create")) == 1
    assert any(ln.startswith(f"completion PR {url} rebuilt on main ") and ln.endswith("it conflicted with main; its checks run again")
               for ln in lines)
    main = git(w.gitops, "--git-dir", str(w.origin), "rev-parse", "main")
    assert git(w.gitops, "--git-dir", str(w.origin), "rev-parse", f"docs/done-{SPEC}~1") == main     # cut from the current main
    assert "status: done" in git(w.gitops, "--git-dir", str(w.origin), "show", f"docs/done-{SPEC}:docs/specs/{SPEC}/spec.md")


def test_ensure_opens_a_new_pr_when_the_old_one_was_closed_ac_244_5(w):  # AC-244.5
    w.started()
    appship_done = importlib.import_module("appship_done")
    url, _ = appship_done.ensure(w.gitops)
    cfg = w.cfg()
    cfg["prs"][url.rsplit("/", 1)[-1]]["state"] = "CLOSED"
    w.cfg(prs=cfg["prs"])
    git(w.gitops, "push", "-q", "origin", "--delete", f"docs/done-{SPEC}")
    new, _ = appship_done.ensure(w.gitops)
    assert new != url                                         # a closed PR is not reopened
    assert w.state()["completion_pr"] == new
    assert w.cfg()["prs"][new.rsplit("/", 1)[-1]]["state"] == "OPEN"


def test_close_closes_the_pr_unmerged_with_a_comment_and_records_it_ac_244_4(w):  # AC-244.4
    w.started()
    appship_done = importlib.import_module("appship_done")
    url, _ = appship_done.ensure(w.gitops)
    lines = appship_done.close(w.gitops, "dev smoke red")
    assert f"completion PR {url} closed unmerged: dev smoke red" in lines
    assert w.cfg()["prs"][url.rsplit("/", 1)[-1]]["state"] == "CLOSED"
    close = w.made("pr", "close")[0]
    assert close[2] == url and "--delete-branch" in close
    comment = close[close.index("--comment") + 1]
    assert comment.startswith("Closed unmerged by /system:ship: dev smoke red. The spec stays '")
    assert comment.endswith("' on main; a resumed run opens a new completion PR (spec 244).")
    assert f"refs/heads/docs/done-{SPEC}" not in git(w.gitops, "ls-remote", "--heads", "origin")
    st = w.state()
    assert "completion_pr" not in st and st["completion_closed"] == {"pr": url, "reason": "dev smoke red"}
    assert appship_done.close(w.gitops, "again") == []        # nothing open: a no-op


def test_a_red_completion_pr_escalates_and_stays_open_ac_244_6(w):  # AC-244.6 (guard)
    all_passed(w)
    w.cfg(red_all=True)
    r = w.app("complete")
    assert r.rc == 1
    st = w.state()
    pr = the_done_pr(w)
    assert f"completion PR {pr['url']}" in st["escalated"] and "red" in st["escalated"] and "lint" in st["escalated"]
    assert pr["state"] == "OPEN" and w.made("pr", "merge") == [] and w.made("pr", "close") == []


def test_complete_without_a_dev_wait_opens_the_pr_itself_ac_244_7(w):  # AC-244.7 (guard)
    all_passed(w)                                             # no dev PR: `land` opens no completion PR
    landed = w.app("land")
    assert done_prs(w) == {} and "completion PR" not in landed.out
    assert "completion_pr" not in w.state()
    r = w.app("complete")
    assert r.rc == 0, r.out
    assert "closed unmerged" not in r.out
    assert len(done_prs(w)) == 1 and len(w.made("pr", "create")) == 1
    assert w.state()["phase"] == "done" and "completion_closed" not in w.state()


# ---------------- t2: land opens the completion PR during the dev wait and closes it on a red end ----------------

def test_land_opens_the_completion_pr_before_the_argo_wait_ac_244_1(j):  # AC-244.1
    j.to_land()
    seen = []
    real = j.kubectl

    def spy(args, context=None, check=False):
        if not seen:                                     # the first look at Argo CD: the dev wait has begun
            seen.append({"prs": json.loads(json.dumps(j.cfg()["prs"])), "heads": j.heads(),
                         "diff": subprocess.run(["git", "--git-dir", str(j.origin), "diff", "--name-only", "main", f"docs/done-{SPEC}"],
                                                capture_output=True, text=True).stdout.split()})
        return real(args, context=context, check=check)

    j.mp.setattr(envwait, "kubectl", spy)
    r = j.app("land")
    assert r.rc == 0, r.out
    assert seen, "land never waited for Argo CD"
    prs = {n: p for n, p in seen[0]["prs"].items() if p["branch"] == f"docs/done-{SPEC}"}
    assert len(prs) == 1
    pr = next(iter(prs.values()))
    assert pr["state"] == "OPEN"                                                # open, its checks running, before dev is proven
    assert f"refs/heads/docs/done-{SPEC}" in seen[0]["heads"]
    assert sorted(seen[0]["diff"]) == sorted(["docs/backlog.md", f"docs/plan/{SPEC}.md", f"docs/specs/{SPEC}/spec.md"])
    assert f"completion PR {pr['url']} opened; its checks run during the dev wait" in r.out.splitlines()
    assert completion_url(j) == pr["url"]
    assert the_done_pr(j)["state"] == "OPEN"                  # land leaves it open: complete merges it


def test_complete_after_land_merges_the_pr_land_opened_ac_244_2(j):  # AC-244.2
    j.to_land()
    assert j.app("land").rc == 0
    url = completion_url(j)
    created = len(j.made("pr", "create"))
    r = j.app("complete")
    assert r.rc == 0, r.out
    assert len(j.made("pr", "create")) == created             # complete opened nothing
    assert [c for c in j.made("pr", "merge") if c[2] == url] != []
    assert the_done_pr(j)["state"] == "MERGED"
    assert spec_status(j) == "done"
    assert j.state()["phase"] == "done"


def test_a_red_dev_argo_closes_the_completion_pr_ac_244_4(j):  # AC-244.4
    j.to_land()
    before = spec_status(j)
    j.argo["degraded"] = ["shop-web-dev"]
    r = j.app("land")
    assert r.rc == 1, r.out
    url = the_done_pr(j)["url"]
    assert the_done_pr(j)["state"] == "CLOSED"
    assert f"completion PR {url} closed unmerged: " in r.out
    st = j.state()
    assert "completion_pr" not in st and st["completion_closed"]["pr"] == url
    assert st["completion_closed"]["reason"] == st["escalated"]
    assert f"refs/heads/docs/done-{SPEC}" not in j.heads()
    assert spec_status(j) == before                          # the spec on main is unchanged
    close = j.made("pr", "close")[-1]
    assert close[2] == url and "--delete-branch" in close
    comment = close[close.index("--comment") + 1]
    assert comment == (f"Closed unmerged by /system:ship: {st['escalated']}. The spec stays '{before}' on main; "
                       "a resumed run opens a new completion PR (spec 244).")
    block = importlib.import_module("appship_wait").escalated_lines(st)           # the report names the closed PR
    assert block[0].startswith("ESCALATED:")
    assert block[1] == f"completion PR {url} closed unmerged: {st['escalated']}"


def test_a_red_dev_smoke_closes_the_completion_pr_ac_244_4(j):  # AC-244.4
    j.to_land()
    j.red.add(("shop-api", "dev"))
    r = j.app("land")
    assert r.rc == 1, r.out
    pr = the_done_pr(j)
    assert pr["state"] == "CLOSED"
    assert j.state()["completion_closed"]["pr"] == pr["url"]
    assert not [c for c in j.made("pr", "merge") if c[2] == pr["url"]]


def test_escalate_closes_an_open_completion_pr_ac_244_4(j):  # AC-244.4
    j.to_land()
    j.argo["stale"] = True
    assert j.app("land", "--wait-timeout", "0").rc == 2
    url = completion_url(j)
    r = j.app("escalate", "three land timeouts", "--cause", "environment")
    assert r.rc == 0, r.out
    assert f"completion PR {url} closed unmerged: three land timeouts" in r.out
    assert the_done_pr(j)["state"] == "CLOSED"
    assert j.state()["completion_closed"] == {"pr": url, "reason": "three land timeouts"}


def test_a_land_timeout_leaves_the_pr_open_and_the_rerun_reuses_it_ac_244_5(j):  # AC-244.5
    j.to_land()
    j.argo["stale"] = True
    r = j.app("land", "--wait-timeout", "0")
    assert r.rc == 2, r.out
    url = completion_url(j)
    assert the_done_pr(j)["state"] == "OPEN" and j.made("pr", "close") == []
    j.argo["stale"] = False
    r = j.app("land")
    assert r.rc == 0, r.out
    assert f"completion PR {url} reused; its checks run during the dev wait" in r.out.splitlines()
    assert the_done_pr(j)["url"] == url and completion_url(j) == url            # no second PR


def test_until_repos_opens_no_completion_pr_ac_244_7(j):  # AC-244.7 (guard)
    assert j.app("start", SPEC, "--context", "kind-shop", "--until", "repos").rc == 0
    j.entry()
    j.deliver("shop-api")
    j.deliver("shop-web", WEB_SHA)
    landed = j.app("land")                                    # land does not run in this mode: it opens no completion PR
    assert done_prs(j) == {} and "completion PR" not in landed.out
    assert "completion_pr" not in j.state()
    r = j.app("complete")
    assert r.rc == 0, r.out
    assert done_prs(j) == {} and "completion PR" not in r.out
    assert "completion_pr" not in j.state() and "completion_closed" not in j.state()
