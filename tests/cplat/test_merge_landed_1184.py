"""#1184: a merge GitHub reported as failed may have landed; it is found, never merged a second time."""
import json
import subprocess
from pathlib import Path

import pytest

import land_merge
import pr as prmod
import ship

URL = "https://github.com/acme/gitops/pull/18"


class World:
    """`gh pr view` answers from `views` (the last one repeats), the commits API from `commits` (a list per call, the last
    repeats; None is an unreadable answer); `gh pr merge` fails with a GraphQL error."""

    def __init__(self, views, commits):
        self.views, self.commits = list(views), list(commits)
        self.calls: list[list[str]] = []
        self.slept: list[float] = []

    @staticmethod
    def _next(seq):
        return seq.pop(0) if len(seq) > 1 else seq[0]

    def gh(self, args, *, cwd, check=True):
        self.calls.append(list(args))
        if args[:2] == ["pr", "view"]:
            view = {"number": 18, "baseRefName": "main", "url": URL, **self._next(self.views)}
            fields = args[args.index("--json") + 1].split(",")
            return json.dumps({f: view.get(f) for f in fields})
        if args[:1] == ["api"] and "/commits?" in args[1]:
            answer = self._next(self.commits)
            return "Not Found (HTTP 404)" if answer is None else json.dumps(answer)
        raise AssertionError(f"unexpected gh call: {args}")

    def run(self, cmd, *, cwd, check=True):
        self.calls.append(list(cmd))
        assert cmd[:3] == ["gh", "pr", "merge"]
        return subprocess.CompletedProcess(cmd, 1, "", "GraphQL: Something went wrong while executing your query")


def commit(sha, subject):
    return {"sha": sha, "commit": {"message": f"{subject}\n\nbody"}}


@pytest.fixture()
def world(monkeypatch):
    def make(views, commits):
        w = World(views, commits)
        monkeypatch.setattr(ship, "gh", w.gh)
        monkeypatch.setattr(ship, "sleep", w.slept.append)
        return w
    return make


OPEN = {"state": "OPEN", "mergeable": "UNKNOWN", "headRefOid": "h1"}


def test_a_failed_merge_whose_squash_shows_up_on_the_base_is_merged(world):
    w = world([OPEN], [[commit("c0", "chore: other (#17)")], [commit("cf6267a", "chore(promote): prod (#18)")]])
    assert land_merge.merge(Path("."), URL, "h1", w.run, polls=6, pause=5) == ("merged", "cf6267a")
    assert w.slept == [5]
    [api] = [c for c in w.calls if c[:1] == ["api"]][:1]
    assert api[1].startswith("repos/acme/gitops/commits?sha=main&")


def test_a_failed_merge_github_later_shows_merged_is_merged(world):
    w = world([OPEN, OPEN, {"state": "MERGED", "mergeCommit": {"oid": "m1"}}], [[]])
    assert land_merge.merge(Path("."), URL, "h1", w.run, polls=6, pause=5) == ("merged", "m1")
    assert len(w.slept) == 2


def test_another_prs_number_is_not_this_squash(world):
    w = world([OPEN], [[commit("x", "feat: thing (#180)"), commit("y", "fix: (#18) in the middle")]])
    with pytest.raises(land_merge.MergeFailed):
        land_merge.merge(Path("."), URL, "h1", w.run, polls=2, pause=0)


def test_a_failure_that_did_not_land_is_reread_over_the_polls_and_the_hint_says_check_first(world):
    w = world([OPEN], [[]])
    with pytest.raises(land_merge.MergeFailed) as e:
        land_merge.merge(Path("."), URL, "h1", w.run, polls=6, pause=5)
    assert len(w.slept) == 5 and sum(w.slept) == 25
    assert "check" in e.value.hint and "run the merge again" not in e.value.hint
    assert [c for c in w.calls if c[:3] == ["gh", "pr", "merge"]] == [w.calls[0]]


def test_an_unreadable_base_is_unknown_and_never_advises_a_second_merge(world):
    w = world([OPEN], [None])
    with pytest.raises(land_merge.MergeFailed) as e:
        land_merge.merge(Path("."), URL, "h1", w.run, polls=3, pause=0)
    assert "unknown" in e.value.hint and "(#18)" in e.value.hint and "before you merge again" in e.value.hint


def test_a_refused_merge_is_reported_at_once(world, monkeypatch):
    w = world([OPEN], [[]])
    monkeypatch.setattr(w, "run", lambda cmd, *, cwd, check=True: subprocess.CompletedProcess(cmd, 1, "", "Required status check \"test\" is expected."))
    kind, _ = land_merge.merge(Path("."), URL, "h1", w.run, polls=6, pause=5)
    assert kind == "refused" and w.slept == []


def test_pr_wait_merge_stops_when_the_squash_is_already_on_the_base(world, tmp_path):
    w = world([OPEN], [[commit("cf6267a", "chore(promote): prod (#18)")]])
    ok, lines, section = prmod._wait(tmp_path, URL, True, 60, 1, 60, None)
    assert ok and section == {"result": "merged"}
    assert "already landed on main as cf6267a" in lines[0] and "not merging it again" in lines[0]
    assert [c[:2] for c in w.calls] == [["pr", "view"], ["api", w.calls[1][1]]]


def test_pr_wait_without_merge_does_not_look_at_the_base(world, tmp_path, monkeypatch):
    w = world([OPEN], [[commit("cf6267a", "chore(promote): prod (#18)")]])
    monkeypatch.setattr(prmod, "_watch", lambda *a, **k: (True, ["GREEN"], {"result": "green"}))
    monkeypatch.setattr(prmod.dispatch_policy, "serialize", lambda repo: ())
    assert prmod._wait(tmp_path, URL, False, 60, 1, 60, None)[0]
    assert not [c for c in w.calls if c[:1] == ["api"]]
