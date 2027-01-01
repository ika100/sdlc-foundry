"""Unit tests of onesession_checks (spec 292, t5): the check list per shape, the recorded results, the cache, a changed tree.

The runner hook replaces `devbox`: no real check runs.
"""
import pytest

import onesession_checks as oc
import onesession_state as state
import spec
from support_292 import SID, build_commit, git, make_repo, mark


class Runner:
    def __init__(self, red=(), touch=None):
        self.red, self.touch, self.calls = set(red), touch, []

    def __call__(self, repo, recipe, log):
        self.calls.append(recipe)
        log.write_text(f"output of {recipe}\nlast line of {recipe}\n")
        if self.touch:
            self.touch(repo)
        return 1 if recipe in self.red else 0


def setup(tmp_path, monkeypatch, runner, shape="library-python", tests_for=None):
    repo = make_repo(tmp_path, monkeypatch, shape=shape)
    if shape == "service-python":           # shapecmd.route reads the deployable shape from the copier answers
        (repo / ".copier-answers.yml").write_text("_src_path: gh:ika100/sdlc-foundry/templates/service-python\nproject_name: work\n")
        git(repo, "add", "-A")
        git(repo, "commit", "-q", "-m", "chore: copier answers")
    mark(repo)
    build_commit(repo, tests_for=tests_for)
    monkeypatch.setattr(oc, "RUNNER", runner)
    return repo, git(repo, "rev-parse", "HEAD")


@pytest.mark.parametrize("shape,names", [
    ("library-python", ["lint", "typecheck", "test", "security", "trace"]),
    ("service-python", ["lint", "typecheck", "test", "security", "image-build", "trace"]),
    ("platform", ["ci", "trace"]),
])
def test_the_check_list_per_shape(tmp_path, monkeypatch, shape, names):
    runner = Runner()
    repo, sha = setup(tmp_path, monkeypatch, runner, shape=shape)
    res = oc.run(repo, spec.find(repo, SID), sha)
    assert [r.name for r in res] == names
    assert all(r.result == "green" and r.log for r in res)
    assert runner.calls == [n for n in names if n != "trace"]
    for n in names:
        assert state.cached_check(repo, SID, sha, n)["result"] == "green"


def test_a_cached_result_is_not_run_again(tmp_path, monkeypatch):
    runner = Runner()
    repo, sha = setup(tmp_path, monkeypatch, runner)
    sp = spec.find(repo, SID)
    oc.run(repo, sp, sha)
    runner.calls.clear()
    res = oc.run(repo, sp, sha)
    assert runner.calls == [] and [r.name for r in res][0] == "lint"


def test_red_security_carries_the_patch_hint_and_other_reds_do_not(tmp_path, monkeypatch):
    repo, sha = setup(tmp_path, monkeypatch, Runner(red=["security", "lint"]))
    by = {r.name: r for r in oc.run(repo, spec.find(repo, SID), sha)}
    assert by["security"].result == "red" and by["security"].summary.endswith("; try `cplat deps patch` first")
    assert by["lint"].result == "red" and "deps patch" not in by["lint"].summary


def test_a_red_trace_names_the_untested_criteria(tmp_path, monkeypatch):
    repo, sha = setup(tmp_path, monkeypatch, Runner(), tests_for=[1])
    trace = {r.name: r for r in oc.run(repo, spec.find(repo, SID), sha)}["trace"]
    assert trace.result == "red" and "AC-007.2" in trace.summary and "AC-007.1" not in trace.summary


def test_a_change_during_a_check_raises_tree_changed(tmp_path, monkeypatch):
    def touch(repo):
        (repo / "stray.txt").write_text("x")
    repo, sha = setup(tmp_path, monkeypatch, Runner(touch=touch))
    with pytest.raises(oc.TreeChanged, match="changed during the checks: submit again"):
        oc.run(repo, spec.find(repo, SID), sha)
    assert state.cached_check(repo, SID, sha, "lint") is None


def test_a_head_that_is_not_the_commit_raises_tree_changed(tmp_path, monkeypatch):
    runner = Runner()
    repo, sha = setup(tmp_path, monkeypatch, runner)
    build_commit(repo, 2)
    with pytest.raises(oc.TreeChanged):
        oc.run(repo, spec.find(repo, SID), sha)
    assert runner.calls == []
