"""Spec 265 acceptance tests: the build command on the slot (AC-265.3, AC-265.4, AC-265.6, AC-265.13 slot side).

Seam: `cplat dispatch build-claim <claim file> --out FILE --workdir DIR` on a machine that has no checkout of the repo and a state
directory of its own (`support_265.slot`), against the world's bare origin as GitHub and the fake gh. The model is `support_265.FAKE_SLOT`
(`$CPLAT_DISPATCH_HEADLESS`): it really commits, opens pull requests and leaves a ship state. The claims are written by hand from the
design's table, so the build command is tested alone.
"""
import datetime as dt
import json
import subprocess

import pytest

import support_265 as s
from dispatch_world import git, world  # noqa: F401  (fixture)

RESET = dt.datetime(2026, 11, 10, 20, 0).astimezone().isoformat(timespec="seconds")


@pytest.fixture()
def slot_world(world):
    s.route_clones(world)
    return world


def args_after(call, flag):
    return [call["argv"][i + 1] for i, a in enumerate(call["argv"][:-1]) if a == flag]


# ---------------------------------------------------------------- AC-265.3

def test_the_build_runs_the_task_pushes_the_branch_stops_before_the_merge_and_writes_the_outcome_ac_265_3(slot_world):  # AC-265.3
    world = slot_world
    s.install_slot(world, {"then": "done"})
    doc = s.fix_claim_doc(world, admission_value="grant-1", budget={"minutes": 90, "invocations": 12},
                          loop_guard={"calls": 7, "minutes": 3})
    r, out = s.build(world, doc)
    assert r.rc == 0, r
    o = s.load(out)
    assert o["schema"] == 1 and o["claim_id"] == doc["claim_id"] and o["admission_value"] == "grant-1"
    assert o["outcome"] == "ready-to-land" and o["pull_request"].endswith("/pull/100")
    head = s.origin_head(world, "fix/issue-42")
    assert head and o["head_commit"] == head
    assert s.pr_state(world, 100) == "OPEN" and ["pr", "merge"] not in [a[:2] for a in world.gh_calls()]      # stops before any merge
    [call] = s.slot_calls(world)
    assert call["argv"][-1] == doc["task"]
    assert {"minutes=90", "invocations=12"} <= set(args_after(call, "--budget")) and args_after(call, "--loop-guard") == ["7/3"]
    env = call["env"]
    assert env["CPLAT_NO_MERGE"] == "1" and env["CPLAT_USAGE_LIMIT_END"] == "1" and env["CPLAT_RUNS_REPO"] is None
    assert env["CPLAT_RUN_PARENT"] == "dispatch-run-1" and env["CPLAT_DISPATCH_UNIT"] == "issue-42.1"
    assert not (world.tmp / "slot-work").exists() and not world.dispatch_dir().exists()      # no checkout, no dispatcher state needed


def test_the_outcome_has_every_field_and_conforms_to_the_public_page_ac_265_3(slot_world):  # AC-265.3
    import json_outputs
    world = slot_world
    s.install_slot(world, {"then": "done"})
    r, out = s.build(world, s.fix_claim_doc(world))
    assert r.rc == 0, r
    o = s.load(out)
    assert {"schema", "claim_id", "admission_value", "head_commit", "outcome", "pull_request", "usage", "readings", "reset_at",
            "escalation", "run_record"} <= set(o)
    assert o["outcome"] in ("ready-to-land", "done", "escalated", "unfinished", "usage-limit")
    assert set(o["usage"]) >= {"tokens", "by_model", "model", "cost_usd", "complete"} and isinstance(o["run_record"], list)
    page = json_outputs.parse_page((s.Path(json_outputs.__file__).resolve().parents[2] / json_outputs.PAGE).read_text(),
                                   names=json_outputs.PUBLIC)
    assert json_outputs.check_output(page["cplat dispatch build-claim"], o) == []


def test_the_outcome_carries_the_usage_readings_and_run_record_of_the_slot_ac_265_3(slot_world):  # AC-265.3
    world = slot_world
    usage = {"input": 40000, "output": 2000, "cache_read": 5000, "cache_write": 300, "cost": 0.5, "model": "claude-sonnet-5-5"}
    s.install_slot(world, {"then": "done", "usage": usage, "readings": {"used": 37}})
    r, out = s.build(world, s.fix_claim_doc(world))
    assert r.rc == 0, r
    o = s.load(out)
    tokens = {k: usage[k] for k in ("input", "output", "cache_read", "cache_write")}
    assert o["usage"]["tokens"] == tokens and o["usage"]["model"] == "claude-sonnet-5-5"
    assert o["usage"]["cost_usd"] == 0.5 and o["usage"]["complete"] is True
    assert o["usage"]["by_model"] == {"claude-sonnet-5-5": tokens}
    at = int((world.tmp / "fake265" / "reading-at.txt").read_text())
    [point] = o["readings"]["five_hour"]
    assert (point["at"], point["used"], point["resets_at"]) == (at, 37, at + 3600) and o["readings"].get("seven_day", []) == []
    [record] = o["run_record"]
    assert record["run_id"] == "fake-run-issue-42.1" and record["kind"] == "headless"


def test_without_readings_or_usage_the_outcome_says_so_ac_265_3(slot_world):  # AC-265.3
    world = slot_world
    s.install_slot(world, {"then": "done"})
    r, out = s.build(world, s.fix_claim_doc(world))
    assert r.rc == 0, r
    o = s.load(out)
    assert o["readings"] is None and o["usage"]["tokens"] == {"input": 0, "output": 0, "cache_read": 0, "cache_write": 0}


def test_a_team_claim_runs_the_session_with_three_parallel_tasks_ac_265_3(slot_world):  # AC-265.3
    world = slot_world
    s.install_slot(world, {"then": "done"})
    r, out = s.build(world, s.ship_claim_doc(world, mode="team"))
    assert r.rc == 0, r
    assert args_after(s.slot_calls(world)[0], "--parallel") == ["3"]


def test_a_new_unit_branch_starts_from_the_default_branch_ac_265_3(slot_world):  # AC-265.3
    world = slot_world
    main = git(world.bare, "rev-parse", "main")
    s.install_slot(world, {"then": "done"})
    r, out = s.build(world, s.fix_claim_doc(world))
    assert r.rc == 0, r
    [call] = s.slot_calls(world)
    assert call["branch"] == "fix/issue-42" and call["head"] == main


def test_a_resume_checks_out_exactly_the_resume_commit_on_the_branch_ac_265_3(slot_world):  # AC-265.3
    world = slot_world
    head = s.push_branch(world, "fix/issue-42", "first.txt", "second.txt")
    s.install_slot(world, {"then": "done"})
    r, out = s.build(world, s.fix_claim_doc(world, resume=True, resume_commit=head))
    assert r.rc == 0, r
    [call] = s.slot_calls(world)
    assert call["branch"] == "fix/issue-42" and call["head"] == head and {"first.txt", "second.txt"} <= set(call["tree"])
    new = s.origin_head(world, "fix/issue-42")
    assert new != head and git(world.bare, "merge-base", "--is-ancestor", head, new) == ""      # pushed on top, no force
    assert s.load(out)["head_commit"] == new


def test_the_branch_is_pushed_while_the_session_runs_ac_265_3(slot_world, monkeypatch):  # AC-265.3
    import dispatch_build_claim
    world = slot_world
    monkeypatch.setattr(dispatch_build_claim, "PUSH_EVERY", 0.05)
    s.install_slot(world, {"tasks": ["t1"], "sleep": 1.0, "then": "done"})
    r, out = s.build(world, s.ship_claim_doc(world))
    assert r.rc == 0, r
    remote, local = (world.tmp / "fake265" / "mid.txt").read_text().split("\n")
    assert remote.split()[0] == local                                    # at the checkpoint the branch on GitHub had the commit


@pytest.mark.parametrize("missing, var", [(("GH_TOKEN", "GITHUB_TOKEN"), "GH_TOKEN"),
                                          (("CLAUDE_CODE_OAUTH_TOKEN", "ANTHROPIC_API_KEY"), "CLAUDE_CODE_OAUTH_TOKEN")])
def test_a_missing_credential_fails_naming_it_and_pushes_nothing_ac_265_3(slot_world, monkeypatch, missing, var):  # AC-265.3
    world = slot_world
    s.install_slot(world)
    for name in missing:
        monkeypatch.delenv(name, raising=False)
    before = s.origin_refs(world)
    r, out = s.build(world, s.fix_claim_doc(world))
    assert r.rc == 1 and f"missing credential: {var}" in r.err, r
    assert not out.exists() and s.origin_refs(world) == before and s.slot_calls(world) == []


def refused(world, doc, text, **kw):
    s.install_slot(world)
    before = s.origin_refs(world)
    r, out = s.build(world, doc, **kw)
    assert r.rc == 1 and text in r.err, r
    assert not out.exists() and s.origin_refs(world) == before and s.slot_calls(world) == []
    assert not any(a[:2] == ["pr", "create"] for a in world.gh_calls())


def test_a_claim_with_another_schema_number_is_refused_ac_265_3(slot_world):  # AC-265.3
    refused(slot_world, s.fix_claim_doc(slot_world, schema=2), "schema 2 is not supported (expected 1)")


def test_a_malformed_claim_is_refused_ac_265_3(slot_world):  # AC-265.3
    broken = s.fix_claim_doc(slot_world)
    del broken["task"]
    refused(slot_world, broken, "malformed claim")
    refused(slot_world, "this is not json", "malformed claim")
    refused(slot_world, s.fix_claim_doc(slot_world, kind="deploy"), "malformed claim")


def test_a_resume_commit_the_branch_does_not_contain_is_refused_ac_265_3(slot_world):  # AC-265.3
    world = slot_world
    s.push_branch(world, "fix/issue-42", "first.txt")
    stray = s.push_branch(world, "other/branch", "stray.txt")
    refused(world, s.fix_claim_doc(world, resume=True, resume_commit=stray), f"resume commit {stray} is not on origin/fix/issue-42")


# ---------------------------------------------------------------- AC-265.13 (slot side)

def test_the_build_refuses_text_that_does_not_match_its_hash_and_never_reads_the_live_issue_ac_265_13(slot_world):  # AC-265.13
    world = slot_world
    world.issue(42, title="live title", body="live body", labels=["triaged"])
    doc = s.fix_claim_doc(world)
    doc["issue"]["body"] = "edited after the hash was made"
    refused(world, doc, "does not match its sha256")
    assert not (world.tmp / "slot-work").exists()


def test_a_build_works_from_the_claims_text_alone_ac_265_13(slot_world):  # AC-265.13
    world = slot_world
    world.issue(42, title="live title", body="live body", labels=["triaged"])
    s.install_slot(world, {"then": "done"})
    r, out = s.build(world, s.fix_claim_doc(world))
    assert r.rc == 0, r
    assert s.BODY.splitlines()[0] in s.slot_calls(world)[0]["argv"][-1] and "live body" not in " ".join(s.slot_calls(world)[0]["argv"])
    assert not [a for a in world.gh_calls() if a[:2] in (["issue", "view"], ["issue", "list"]) or a[:1] == ["api"] and "issues" in a[1]]


# ---------------------------------------------------------------- AC-265.6

def test_a_usage_limit_ends_the_build_with_the_reset_time_and_the_branch_pushed_ac_265_6(slot_world):  # AC-265.6
    world = slot_world
    s.install_slot(world, {"tasks": ["t1"], "then": "usage-limit", "reset": RESET})
    r, out = s.build(world, s.ship_claim_doc(world))
    assert r.rc == 0, r
    o = s.load(out)
    assert o["outcome"] == "usage-limit" and dt.datetime.fromisoformat(o["reset_at"]) == dt.datetime.fromisoformat(RESET)
    head = s.origin_head(world, "feature/007-price-alerts")
    assert head and o["head_commit"] == head and s.origin_file(world, head, "task-t1.txt")          # pushed, not lost with the slot
    assert len(s.slot_calls(world)) == 1                                                            # it did not pause and run again


def test_a_usage_limit_without_a_reset_time_has_none_ac_265_6(slot_world):  # AC-265.6
    world = slot_world
    s.install_slot(world, {"then": "usage-limit"})
    r, out = s.build(world, s.fix_claim_doc(world))
    assert r.rc == 0, r
    o = s.load(out)
    assert o["outcome"] == "usage-limit" and o["reset_at"] is None


def test_the_end_mode_stops_the_pause_at_the_first_hit_and_only_when_asked_ac_265_6(monkeypatch):  # AC-265.6
    import headless
    import usagelimit
    now = dt.datetime(2026, 11, 11, 10, 0)
    hit = usagelimit.Hit(reset=now + dt.timedelta(hours=2))
    monkeypatch.delenv(usagelimit.END_ENV, raising=False)
    waits = usagelimit.Pauser().pause(hit, now)
    assert waits.stop is None and waits.seconds > 0                                     # AC-184.1 stays
    monkeypatch.setenv(usagelimit.END_ENV, "1")
    ended = usagelimit.Pauser().pause(hit, now)
    assert ended.seconds == 0 and ended.stop.startswith(usagelimit.END_PREFIX) and usagelimit.END_PREFIX == "usage limit: resets at "
    assert usagelimit.Pauser().pause(usagelimit.Hit(reset=None), now).stop == usagelimit.END_PREFIX + "unknown"
    assert headless.stop_of(ended.stop, 1) == ("usage-limit", "abandoned")


# ---------------------------------------------------------------- AC-265.4 (the slot side: a fresh slot resumes from GitHub)

CHECKPOINT = ".platform/dispatch-checkpoint.json"


@pytest.mark.parametrize("stop, outcome_name", [("escalate", "escalated"), ("die", "unfinished"), ("usage-limit", "usage-limit")])
def test_a_stopped_unit_resumes_on_a_fresh_slot_from_the_branch_alone_ac_265_4(slot_world, stop, outcome_name):  # AC-265.4
    world = slot_world
    s.install_slot(world, {"tasks": ["t1", "t2"], "stop_after": 1, "then": stop}, {"tasks": ["t1", "t2"], "then": "done"})
    first, out1 = s.build(world, s.ship_claim_doc(world), name="slot-a")
    assert first.rc == 0, first
    o1 = s.load(out1)
    assert o1["outcome"] == outcome_name
    if stop == "escalate":
        assert o1["escalation"]["cause"] == "decision" and o1["escalation"]["reason"]
    head = o1["head_commit"]
    assert head and head == s.origin_head(world, "feature/007-price-alerts")
    checkpoint = json.loads(s.origin_file(world, head, CHECKPOINT))                                  # the checkpoint is on the branch
    assert checkpoint["ship"]["tasks"] == {"t1": "done"}
    assert bool(checkpoint["ship"].get("questions")) is (stop == "escalate")
    assert not (world.tmp / "slot-a-work").exists()                                                  # nothing of machine one is kept
    second_claim = s.ship_claim_doc(world, claim_id="spec-007.2-0a1b2c3d", unit="spec-007.2", resume=True, resume_commit=head, answer="EUR")
    second, out2 = s.build(world, second_claim, name="slot-b")
    assert second.rc == 0, second
    call = s.slot_calls(world)[1]
    # the build restores the checkpoint and removes the file in a commit of its own before the session: the session starts on top of `head`
    assert subprocess.run(["git", "merge-base", "--is-ancestor", head, call["head"]], cwd=world.bare).returncode == 0
    in_head = set(git(world.bare, "ls-tree", "-r", "--name-only", head).split())
    assert set(call["tree"]) == in_head - {CHECKPOINT} and CHECKPOINT in in_head
    assert call["ship_before"]["tasks"] == {"t1": "done"}                                         # restored from the branch
    assert s.tasks_run(world) == ["t1", "t2"]                                                      # no checkpoint task run twice
    assert CHECKPOINT not in call["tree"]
    assert call["env"]["CPLAT_SHIP_ANSWER"] == "EUR" and call["env"]["CPLAT_RUNS_REPO"] is None  # reads nothing from the run store
    o2 = s.load(out2)
    assert o2["outcome"] == "ready-to-land" and o2["head_commit"] == s.origin_head(world, "feature/007-price-alerts")
    assert s.origin_file(world, o2["head_commit"], CHECKPOINT) is None                             # never reaches a landed pull request
    assert subprocess.run(["git", "merge-base", "--is-ancestor", head, o2["head_commit"]], cwd=world.bare).returncode == 0
