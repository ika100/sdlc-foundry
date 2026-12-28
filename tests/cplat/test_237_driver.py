"""Spec 237 acceptance tests: the release driver (AC-237.5) and its simulation (AC-237.7).

The driver's single seam is `sysrelease_driver.run_cmd(component, cwd, argv)`; `support237.Fake` answers it from a world of local clones
(no `gh`, no network, no process). Every scenario compares the steps each component took, in order, with the steps of AC-237.5, and
checks that no command ran outside its own component's clone. The whole file runs in a few seconds (AC-237.7: under 60).
"""
import pytest

from support237 import COMMIT, Fake, World, kind, mod, norm

BEFORE_TAG = ["target", "gates", "wait-commit"]
TAG = ["tag", "tag-push"]
RELEASED = [*BEFORE_TAG, *TAG, "wait-tag"]


@pytest.fixture()
def w(tmp_path):
    return World(tmp_path)


def start(w, monkeypatch, names=("shop-api", "shop-worker"), skipped=()):
    d = mod("sysrelease_driver")
    w.write_state([w.entry(n) for n in names], skipped=skipped)
    return d, Fake(w, d, monkeypatch)


def collapse(kinds):
    """The follow-up's git/gh/devbox commands are one step, `follow-up`, whatever their number."""
    out = []
    for k in kinds:
        k = "follow-up" if k in ("followup", "followup-merge") else k
        if not (k == "follow-up" and out and out[-1] == "follow-up"):
            out.append(k)
    return out


def steps(f, name):
    return collapse(f.names(name))


def test_every_step_of_a_release_runs_in_order_in_its_own_clone_ac_237_5(w, monkeypatch):  # AC-237.5
    d, f = start(w, monkeypatch, names=("shop-api",))
    assert d.loop(w.gitops) == 0
    assert steps(f, "shop-api") == [*RELEASED, "follow-up", "issues"]
    assert not f.misplaced
    clone = str(w.clones["shop-api"])
    assert all(place == clone or place.startswith(clone + "/") for _, place, _ in f.calls)


def test_the_tag_is_made_on_the_target_commit_and_pushed_before_the_follow_up_merges_ac_237_5(w, monkeypatch):  # AC-237.5
    d, f = start(w, monkeypatch, names=("shop-api",))
    d.loop(w.gitops)
    cmds = [a for _, _, a in f.calls]
    tag = [a for a in cmds if a[:3] == ("git", "tag", "-a")]
    assert len(tag) == 1 and tag[0][3:5] == ("v0.4.0", COMMIT["shop-api"])
    assert ("git", "push", "origin", "v0.4.0") in cmds
    push = cmds.index(("git", "push", "origin", "v0.4.0"))
    assert f.spawned and f.names("shop-api").index("tag-push") == push and not any(kind(a) == "followup-merge" for a in cmds)
    assert [i for i, a in enumerate(cmds) if a[:3] == ("gh", "pr", "create")][0] > push     # the waiter starts after the PR is opened
    green = [i for i, a in enumerate(cmds) if kind(a) == "wait-commit"]
    assert green and green[0] < cmds.index(("git", "push", "origin", "v0.4.0"))


def test_the_waits_and_gates_name_the_commit_and_the_tag_ac_237_5(w, monkeypatch):  # AC-237.5
    d, f = start(w, monkeypatch, names=("shop-api",))
    d.loop(w.gitops)
    cmds = [a for _, _, a in f.calls]
    c = COMMIT["shop-api"]
    gates = [a for a in cmds if kind(a) == "gates"]
    assert gates and "--commit" in gates[0] and c in gates[0]
    assert any(kind(a) == "wait-commit" and c in a for a in cmds)
    assert any(kind(a) == "wait-tag" and "v0.4.0" in a for a in cmds)
    assert any(kind(a) == "issues" and "v0.4.0" in a and "v0.3.1" in a for a in cmds)


def test_the_follow_up_pr_carries_the_changelog_entry_and_is_merged_after_green_ci_ac_237_5(w, monkeypatch):  # AC-237.5
    d, f = start(w, monkeypatch, names=("shop-api",))
    d.loop(w.gitops)
    cmds = [a for _, _, a in f.calls]
    assert any(a[:3] == ("gh", "pr", "create") for a in cmds)
    assert len(f.spawned) == 1
    argv = f.spawned[0][0]
    assert argv[:3] == ["cplat", "pr", "wait"] and "--merge" in argv and "acme/shop-api" in argv
    assert any(a[:2] == ("git", "commit") for a in cmds)
    last_create = max(i for i, a in enumerate(cmds) if a[:3] == ("gh", "pr", "create"))
    assert not any(a[:3] == ("git", "worktree", "remove") for a in cmds[last_create:])    # the waiter runs in the worktree


def test_a_first_release_leaves_out_previous_in_the_issues_step_ac_237_5(w, monkeypatch):  # AC-237.5
    d = mod("sysrelease_driver")
    w.write_state([w.entry("shop-api", previous=None, version="v0.1.0")])
    f = Fake(w, d, monkeypatch)
    f.answer("shop-api", "target", (0, __import__("json").dumps({"ok": True, "commit": COMMIT["shop-api"], "version": "v0.1.0",
                                                                "previous": None, "subjects": ["feat: x"], "version_file": None,
                                                                "source": "main", "main": COMMIT["shop-api"], "after": [],
                                                                "staging": None, "why": "main", "shape": "service-python"}), ""))
    d.loop(w.gitops)
    issues = [a for _, _, a in f.calls if kind(a) == "issues"]
    assert issues and "--previous" not in issues[0]


def test_a_changed_target_stops_the_component_before_any_other_step_ac_237_5(w, monkeypatch):  # AC-237.5
    d, f = start(w, monkeypatch, names=("shop-api",))
    f.answer("shop-api", "target", (0, __import__("json").dumps({"ok": True, "commit": "d" * 40, "version": "v0.5.0", "previous": "v0.3.1",
                                                                "subjects": ["feat: x"], "version_file": None, "source": "main",
                                                                "main": "d" * 40, "after": [], "staging": None, "why": "main",
                                                                "shape": "service-python"}), ""))
    d.loop(w.gitops)
    assert steps(f, "shop-api") == ["target"]
    stopped = w.progress()["components"]["shop-api"]["stopped"]
    assert stopped["step"] == "target" and "v0.5.0" in stopped["reason"]


# ---------------- AC-237.7: the simulated releases ----------------

def test_two_components_are_released_each_in_its_own_clone_ac_237_7(w, monkeypatch):  # AC-237.7
    d, f = start(w, monkeypatch)
    assert d.loop(w.gitops) == 0
    for n in ("shop-api", "shop-worker"):
        assert steps(f, n) == [*RELEASED, "follow-up", "issues"], n
    assert not f.misplaced
    p = w.progress()
    assert p["end"]["kind"] == "done"
    for n in ("shop-api", "shop-worker"):
        c = p["components"][n]
        assert c["state"] == "released" and c["stopped"] is None
        assert c["result"]["version"] == "v0.4.0" and c["result"]["commit"] == COMMIT[n]
        assert c["result"]["tag_job"] == "release-image"          # the job id, not a name cut inside its parentheses (#1384)
        assert c["result"]["follow_up"] == f"https://github.com/acme/{n}/pull/9"
        assert c["result"]["follow_up_pid"] == 7001 and c["result"]["follow_up_log"].endswith(".log")     # the waiter merges it (252)
        assert [s["step"] for s in c["steps"]][:4] == ["target", "gates", "wait-commit", "tag"]


def test_one_component_red_at_the_commit_wait_never_tags_while_the_other_is_released_ac_237_7(w, monkeypatch):  # AC-237.7
    d, f = start(w, monkeypatch)
    f.answer("shop-worker", "wait-commit", (1, f"RED: ci failed on {COMMIT['shop-worker'][:7]}\n"))
    assert d.loop(w.gitops) == 0
    assert steps(f, "shop-worker") == BEFORE_TAG
    assert steps(f, "shop-api") == [*RELEASED, "follow-up", "issues"]
    p = w.progress()["components"]
    assert p["shop-worker"]["state"] == "stopped" and p["shop-worker"]["stopped"]["step"] == "wait-commit"
    assert p["shop-worker"]["stopped"]["reason"].startswith("RED:")
    assert p["shop-api"]["state"] == "released"
    assert w.progress()["end"]["kind"] == "done"           # a stopped component is still a finished driver
    assert not f.misplaced


def test_a_component_with_nothing_new_is_skipped_and_never_run_ac_237_7(w, monkeypatch):  # AC-237.7
    d, f = start(w, monkeypatch, names=("shop-api",), skipped=[{"name": "shop-worker", "reason": "nothing new since v0.2.0"}])
    assert d.loop(w.gitops) == 0
    assert f.names("shop-worker") == []
    assert set(w.progress()["components"]) == {"shop-api"}


def test_gates_exit_1_stop_before_the_tag_naming_the_component_review_ac_237_7(w, monkeypatch):  # AC-237.7
    d, f = start(w, monkeypatch)
    f.answer("shop-api", "gates", (1, "ci run missing on the commit\n"))
    assert d.loop(w.gitops) == 0
    assert steps(f, "shop-api") == ["target", "gates"]
    stopped = w.progress()["components"]["shop-api"]["stopped"]
    assert stopped["step"] == "gates"
    assert stopped["reason"] == f"gates need agents: run /component:release in {w.clones['shop-api']}"
    assert steps(f, "shop-worker") == [*RELEASED, "follow-up", "issues"]


def test_a_red_tag_image_job_stops_before_the_follow_up_ac_237_7(w, monkeypatch):  # AC-237.7
    d, f = start(w, monkeypatch)
    f.answer("shop-api", "wait-tag", (1, "RED: release-image failed on v0.4.0\n"))
    assert d.loop(w.gitops) == 0
    assert steps(f, "shop-api") == RELEASED          # tagged, then stopped: no follow-up PR, no issues
    cmds = [a for c, _, a in f.calls if c == "shop-api"]
    assert not any(a[:3] == ("gh", "pr", "create") or kind(a) == "followup-merge" for a in cmds)
    stopped = w.progress()["components"]["shop-api"]["stopped"]
    assert stopped["step"] == "wait-tag" and stopped["reason"].startswith("RED:")
    assert steps(f, "shop-worker") == [*RELEASED, "follow-up", "issues"]


def test_a_commit_of_one_component_is_never_looked_up_in_the_others_repo_ac_237_7(w, monkeypatch):  # AC-237.7
    d, f = start(w, monkeypatch)
    d.loop(w.gitops)
    assert not f.misplaced
    for name, place, argv in f.calls:
        other = "shop-worker" if name == "shop-api" else "shop-api"
        assert str(w.clones[other]) not in place and COMMIT[other] not in " ".join(argv), (name, place, argv)


def test_a_timeout_on_the_commit_wait_is_retried_three_times_then_stops_as_environment_ac_237_5(w, monkeypatch):  # AC-237.5
    d, f = start(w, monkeypatch, names=("shop-api",))
    line = "TIMEOUT: main's ci run on the commit is still running"
    f.answer("shop-api", "wait-commit", (2, line + "\n"), (2, line + "\n"), (2, line + "\n"))
    d.loop(w.gitops)
    assert steps(f, "shop-api") == ["target", "gates", "wait-commit", "wait-commit", "wait-commit"]
    stopped = w.progress()["components"]["shop-api"]["stopped"]
    assert stopped["step"] == "wait-commit" and "(cause environment)" in stopped["reason"]


def test_each_command_is_logged_in_the_progress_file_with_its_cwd_and_code_ac_237_5(w, monkeypatch):  # AC-237.5
    d, f = start(w, monkeypatch, names=("shop-api",))
    d.loop(w.gitops)
    rec = w.progress()["components"]["shop-api"]
    assert rec["clone"] == str(w.clones["shop-api"])
    assert all(s["cwd"].startswith(rec["clone"]) and s["code"] == 0 and s["ended"] for s in rec["steps"])
    assert norm(rec["steps"][0]["cmds"][0])[:4] == ("cplat", "component", "release", "target")


def test_a_waiter_that_cannot_start_stops_the_component_at_the_follow_up_issue_1384(w, monkeypatch):  # issue #1384
    d, f = start(w, monkeypatch, names=("shop-api",))

    def refuse(argv, cwd, log):
        raise OSError("no launcher")
    monkeypatch.setattr(mod("sysrelease_waiter"), "spawn", refuse)
    d.loop(w.gitops)
    rec = w.progress()["components"]["shop-api"]
    assert rec["stopped"]["step"] == "follow-up" and "cannot start its merge waiter: no launcher" in rec["stopped"]["reason"]
    assert rec["result"]["follow_up"] is None and "issues" not in f.names("shop-api")


@pytest.mark.parametrize("line, job", [
    ("GREEN: v1's ci run 3 passed (release-image (re-tag the image main already built and tested): success); the 1 image", "release-image"),
    ("GREEN: v1's ci run 3 passed (publish: success); the 1 package", "publish"),
    ("GREEN: v1 passed", None),
])
def test_the_tag_image_job_is_the_job_id_issue_1384(line, job):  # issue #1384
    assert mod("sysrelease_driver").tag_job(line) == job
