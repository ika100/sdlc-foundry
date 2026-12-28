"""#1444: the merged build's main CI is red, main moved on with a green fix forward: deploy takes the newer green commit."""
import json

import ship
from test_ship import git
from test_ship_checks import GITOPS, gh, repo, to_deploy  # noqa: F401  (gh and repo are fixtures)

RED = [{"databaseId": 5, "status": "completed", "conclusion": "failure"}]
GREEN = [{"databaseId": 6, "status": "completed", "conclusion": "success"}]


def commit(repo, msg):
    git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", msg)
    return git(repo, "rev-parse", "HEAD")


def world(repo, gh, monkeypatch, ci):
    """main: merged build, then the commits `ci` names (in order), each with its main CI; origin/main at the last."""
    to_deploy(repo)
    merged = commit(repo, "feat: the merged build")
    shas = {"merged": merged}
    for name in ci:
        if name != "merged":
            shas[name] = commit(repo, f"fix: {name}")
    git(repo, "update-ref", "refs/remotes/origin/main", "HEAD")
    st = ship.load_state(repo)
    st["merge_sha"] = merged
    ship.save_state(repo, st)
    runs = {shas[n]: r for n, r in ci.items()}
    inner = ship.gh

    def fake(args, *, cwd, check=True):
        if args[:2] == ["run", "list"] and "--commit" in args:
            return json.dumps(runs.get(args[args.index("--commit") + 1], []))
        return inner(args, cwd=cwd, check=check)
    monkeypatch.setattr(ship, "gh", fake)
    return shas


def test_a_green_fix_forward_on_main_is_deployed_instead_of_the_red_build(repo, gh, monkeypatch):
    shas = world(repo, gh, monkeypatch, {"merged": RED, "fix": GREEN})
    gh.pin_prs[GITOPS] = [{"number": 9, "state": "MERGED", "url": f"https://github.com/{GITOPS}/pull/9"}]
    ok, lines = ship.deploy(repo, timeout=1800, interval=20, context=None)
    fix = shas["fix"]
    assert any(fix[:7] in ln and shas["merged"][:7] in ln for ln in lines), lines   # one line says which build and why
    assert f"{GITOPS}: dev pinned to shop-api:sha-{fix} ({gh.pin_prs[GITOPS][0]['url']})" in lines
    st = ship.load_state(repo)
    assert st["merge_sha"] == fix and st["deployed"] == f"sha-{fix}"


def test_the_newest_green_descendant_wins_over_pending_ones(repo, gh, monkeypatch):
    shas = world(repo, gh, monkeypatch, {"merged": RED, "fix": GREEN, "docs": []})
    gh.pin_prs[GITOPS] = [{"number": 9, "state": "MERGED", "url": f"https://github.com/{GITOPS}/pull/9"}]
    ship.deploy(repo, timeout=1800, interval=20, context=None)
    assert ship.load_state(repo)["merge_sha"] == shas["fix"]       # the newer commit without a CI run has no image


def test_a_red_head_of_main_still_refuses(repo, gh, monkeypatch):
    shas = world(repo, gh, monkeypatch, {"merged": RED, "fix": GREEN, "broken": RED})
    ok, lines = ship.deploy(repo, timeout=1800, interval=20, context=None)
    assert not ok and f"CI on main is red for {shas['merged'][:7]}" in lines[0]
    assert ship.load_state(repo)["merge_sha"] == shas["merged"]


def test_no_newer_commit_on_main_still_refuses(repo, gh, monkeypatch):
    shas = world(repo, gh, monkeypatch, {"merged": RED})
    ok, lines = ship.deploy(repo, timeout=1800, interval=20, context=None)
    assert not ok and f"CI on main is red for {shas['merged'][:7]}" in lines[0]
