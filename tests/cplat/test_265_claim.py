"""Spec 265 acceptance tests: the claim command (AC-265.1, AC-265.2, AC-265.12, AC-265.13 claim side) and the guard AC-265.9.

Seam: `cplat dispatch claim [--lease MINUTES] [--admit CMD]` on the dispatcher's machine, in the world of spec 167 (`dispatch_world`):
fake `gh`, fake model calls, a bare origin. The admission step is a plain script (`support_265.install_admit`). Every document is
read as parsed JSON.
"""
import datetime as dt
import re

import pytest

import support_265 as s
from dispatch_world import world  # noqa: F401  (fixture)


def test_a_ready_fix_is_handed_out_as_a_claim_with_every_field_ac_265_1(world):  # AC-265.1
    s.fix_world(world, budget={"tokens_per_day": 20_000_000, "per_unit": {"minutes": 90, "invocations": 12}},
                guard={"loop_calls": 7, "loop_minutes": 3})
    r = world.run("claim")
    assert r.rc == 0, r
    doc = r.json()
    assert doc["schema"] == 1 and doc["repo"] == "acme/shop-api"
    assert re.fullmatch(r"issue-42\.1-[0-9a-f]{8}", doc["claim_id"]) and doc["unit"] == "issue-42.1"
    assert (doc["item"], doc["kind"], doc["branch"]) == ("#42", "fix", "fix/issue-42")
    assert doc["budget"] == {"minutes": 90, "invocations": 12} and doc["loop_guard"] == {"calls": 7, "minutes": 3}
    assert (doc["resume"], doc["resume_commit"], doc["admission_value"]) == (False, None, None)
    lease = dt.datetime.fromisoformat(doc["lease_expires_at"])
    assert lease.utcoffset() is not None and lease.replace(tzinfo=None) == world.now + dt.timedelta(minutes=360)
    assert isinstance(doc["task"], str) and doc["task"].startswith("/component:fix")
    assert doc["issue"] == {"number": 42, "title": s.TITLE, "body": s.BODY, "sha256": s.sha(s.TITLE, s.BODY)}


def test_the_claim_command_documents_conform_to_the_public_page_ac_265_1(world):  # AC-265.1
    import json_outputs
    s.fix_world(world)
    page = json_outputs.parse_page((s.Path(json_outputs.__file__).resolve().parents[2] / json_outputs.PAGE).read_text(),
                                   names=json_outputs.PUBLIC)
    assert json_outputs.check_output(page["cplat dispatch claim"], s.claim(world)) == []


def test_a_claim_starts_nothing_on_the_dispatchers_machine_and_claims_the_item_on_github_ac_265_1(world):  # AC-265.1
    s.fix_world(world)
    doc = s.claim(world)
    assert world.calls() == [] and not world.worktree("issue-42").exists()
    assert any("<!-- cplat-claim -->" in c for c in world.comments_of(42))          # claimed as a local unit is (AC-167.6)
    status = world.run("status")
    assert re.search(rf"remote: {doc['claim_id']} #42 \(lease until \d\d:\d\d\)", status.out), status
    assert world.run("status", "--json").json()["slots"]["remote"][0]["claim_id"] == doc["claim_id"]


def test_the_claim_takes_one_of_the_slots_and_the_item_is_held_claimed_ac_265_1(world):  # AC-265.1
    s.fix_world(world, slots=2)
    s.claim(world)
    plan = world.plan()
    assert plan["slots"]["running"] == 1 and plan["slots"]["free"] == 1
    c = world.cand(plan, "#42")
    assert c["verdict"] == "held" and c["reason"] == "claimed"
    second = s.claim(world)                                     # a second claim sees `held: claimed`
    assert second["claim"] is None and second["reason"] == "no ready item"
    assert world.run("start", "--once").rc == 0 and world.calls() == []      # and a local cycle starts nothing


def test_a_ready_spec_is_handed_out_as_a_ship_claim_ac_265_1(world):  # AC-265.1
    s.ship_world(world)
    doc = s.claim(world)
    assert (doc["kind"], doc["unit"], doc["spec"]) == ("ship", "spec-007.1", "007-price-alerts")
    assert doc["item"].startswith("spec-") and doc["branch"] == "feature/007-price-alerts" and doc["base"] == "main"
    assert doc["task"].startswith("/component:ship") and doc["issue"] is None and doc["mode"] in ("single", "team")


def test_the_claim_resumes_from_the_branch_on_github_ac_265_1(world):  # AC-265.1
    s.fix_world(world)
    head = s.push_branch(world, "fix/issue-42", "first.txt")
    doc = s.claim(world)
    assert doc["resume"] is True and doc["resume_commit"] == head


def test_the_resume_commit_is_the_head_the_last_outcome_reported_ac_265_1(world):  # AC-265.1
    s.fix_world(world, slots=1)
    first = s.claim(world)
    reported = s.push_branch(world, "fix/issue-42", "a.txt")
    assert s.report(world, s.outcome(first, "unfinished", head_commit=reported)).rc == 0
    newer = s.push_branch(world, "fix/issue-42", "b.txt")                       # the branch moved on after the report
    second = s.claim(world)
    assert second["resume"] is True and second["resume_commit"] == reported != newer


def test_a_reported_head_the_branch_does_not_contain_falls_back_to_the_branch_head_ac_265_1(world):  # AC-265.1
    s.fix_world(world, slots=1)
    first = s.claim(world)
    head = s.push_branch(world, "fix/issue-42", "a.txt")
    stray = s.push_branch(world, "other/branch", "stray.txt")
    assert s.report(world, s.outcome(first, "usage-limit", head_commit=stray)).rc == 0
    import usage_readings
    (usage_readings.us.usage_dir() / "limit.json").unlink()                      # the reset has passed
    second = s.claim(world)
    assert second["resume_commit"] == head


def test_the_resume_commit_of_a_lost_unit_is_the_branch_head_ac_265_1(world):  # AC-265.1
    s.fix_world(world, slots=1)
    s.claim(world, "--lease", "30")
    head = s.push_branch(world, "fix/issue-42", "a.txt")
    s.later(world, 31)
    second = s.claim(world)
    assert second["resume"] is True and second["resume_commit"] == head


def test_the_lease_defaults_to_360_minutes_and_is_set_per_claim_ac_265_1(world):  # AC-265.1
    s.fix_world(world, slots=3)
    world.issue(43, title="other", labels=["triaged", "bug"])
    short = s.claim(world, "--lease", "30")
    assert dt.datetime.fromisoformat(short["lease_expires_at"]).replace(tzinfo=None) == world.now + dt.timedelta(minutes=30)
    for bad in ("29", "1441"):
        r = world.run("claim", "--lease", bad)
        assert r.rc == 2 and f"lease {bad} is not allowed (allowed: 30..1440 minutes)" in r.err, r
    assert world.run("claim", "--lease", "abc").rc != 0


# ---------------------------------------------------------------- AC-265.2

def test_with_nothing_ready_the_claim_is_null_with_a_reason_and_nothing_is_written_ac_265_2(world):  # AC-265.2
    world.policy(slots=2)
    r = world.run("claim")
    assert r.rc == 0, r
    doc = r.json()
    assert doc == {"schema": 1, "claim": None, "reason": "no ready item"}
    assert world.gh_writes() == [] and world.calls() == []


@pytest.mark.parametrize("steer, expected", [(["pause"], "paused"), (["pause", "--drain"], "drain")])
def test_a_paused_or_draining_dispatcher_hands_out_nothing_with_the_reason_of_start_ac_265_2(world, steer, expected):  # AC-265.2
    s.fix_world(world)
    assert world.run(*steer).rc == 0
    start = world.run("start", "--once")
    reason = re.search(r"no starts: (.+)", start.out).group(1).strip()
    doc = s.claim(world)
    assert doc["claim"] is None and doc["reason"] == reason == expected
    assert world.comments_of(42) == []


def test_a_reached_budget_hands_out_nothing_with_the_reason_of_start_ac_265_2(world):  # AC-265.2
    s.fix_world(world)
    world.write_state(ledger={"2026-11-10": {"units": {}, "agent": 20_000_000}}, counted={})
    reason = re.search(r"no starts: (.+)", world.run("start", "--once").out).group(1).strip()
    doc = s.claim(world)
    assert doc["claim"] is None and doc["reason"] == reason and reason.startswith("daily budget reached")
    assert world.gh_writes() == []


def hold_plan(world):
    from support_210 import fresh, plan_mode
    plan_mode(world, slots=2)
    world.issue(42, labels=["triaged", "bug"])
    fresh(world, five=83, week=30)


def hold_usage_limit(world):
    from support_210 import H, fresh, plan_mode, put_limit
    plan_mode(world, slots=2)
    world.issue(42, labels=["triaged", "bug"])
    fresh(world, five=5, week=5)
    put_limit(world, until=world.now + 3 * H)


def hold_monthly(world):
    from support_210 import ledger
    world.policy(slots=2, budget={"usd_per_day": 50, "usd_per_month": 100})
    world.issue(42, labels=["triaged", "bug"])
    ledger(world, day="2026-11-03", usd={"a": 60.0})
    ledger(world, day="2026-11-04", usd={"b": 40.0})


@pytest.mark.parametrize("setup, prefix", [(hold_plan, "plan-window 83"), (hold_usage_limit, "usage limit until"),
                                           (hold_monthly, "monthly budget reached: $100.00 of $100.00")])
def test_a_plan_usage_limit_or_monthly_hold_gives_the_reason_of_start_ac_265_2(world, setup, prefix):  # AC-265.2
    setup(world)
    reason = re.search(r"no starts: (.+)", world.run("start", "--once").out).group(1).strip()
    assert reason.startswith(prefix)
    doc = s.claim(world)
    assert doc == {"schema": 1, "claim": None, "reason": reason}
    assert world.gh_writes() == [] and world.calls() == [] and world.comments_of(42) == []


def test_without_a_free_slot_local_units_and_remote_slots_counted_together_ac_265_2(world):  # AC-265.2
    s.fix_world(world, slots=2)
    world.issue(43, title="other", labels=["triaged", "bug"])
    world.issue(44, title="third", labels=["triaged", "bug"])
    world.behave(mode="wait")
    s.claim(world)
    assert world.run("start", "--once").rc == 0
    world.wait_until(lambda: len(world.calls()) == 1)
    doc = s.claim(world)
    assert doc["claim"] is None and doc["reason"] == "no free slot"
    assert world.comments_of(44) == []


def test_a_repo_without_a_policy_and_mode_cost_without_a_limit_fail_as_start_does_ac_265_2(world):  # AC-265.2
    world.issue(42, labels=["triaged", "bug"])
    start = world.run("start", "--once")
    r = world.run("claim")
    assert start.rc == 1 and r.rc == 1 and "invalid choice" not in r.err and r.err.strip(), r
    world.policy(budget={"mode": "cost"})
    start = world.run("start", "--once")
    r = world.run("claim")
    assert start.rc == 1 and r.rc == 1 and r.out.strip() == "" and "invalid choice" not in r.err and r.err.strip(), r
    assert world.gh_writes() == []
    world.policy()
    assert world.run("claim").rc == 0                      # the same repo with a valid policy is claimed from


# ---------------------------------------------------------------- AC-265.12: the admission step

def test_a_declined_item_is_skipped_stays_ready_and_costs_nothing_ac_265_12(world):  # AC-265.12
    s.fix_world(world, 1)
    world.issue(2, title="second", labels=["triaged", "bug"], created="2026-11-02T08:00:00Z")
    cmd = s.install_admit(world, **{"#1": {"admit": False, "reason": "not today"}})
    doc = s.claim(world, "--admit", cmd)
    assert doc["item"] == "#2"                                              # it went on to the next ready candidate
    assert [q["item"] for q in s.admit_requests(world)] == ["#1", "#2"]
    assert not any("<!-- cplat-claim -->" in c for c in world.comments_of(1))   # no GitHub claim for the declined item
    plan = world.plan()
    assert world.cand(plan, "#1")["verdict"] == "ready" and plan["slots"]["running"] == 1


def test_when_every_candidate_is_declined_the_claim_is_null_and_names_the_item_ac_265_12(world):  # AC-265.12
    s.fix_world(world, 1)
    cmd = s.install_admit(world, default={"admit": False, "reason": "no"})
    r = world.run("claim", "--admit", cmd)
    assert r.rc == 0, r
    assert r.json() == {"schema": 1, "claim": None, "reason": "declined by admission: #1"}
    assert world.gh_writes() == [] and world.plan()["slots"]["free"] == 2
    assert world.state().get("history", []) == []                           # no attempt, no lost lease, no `stuck` count
    again = s.claim(world, "--admit", s.install_admit(world))               # still ready: a later approval hands it out
    assert again["item"] == "#1"


def test_the_step_gets_the_item_as_json_on_stdin_ac_265_12(world):  # AC-265.12
    s.fix_world(world)
    s.claim(world, "--admit", s.install_admit(world))
    [req] = s.admit_requests(world)
    assert req["schema"] == 1 and req["repo"] == "acme/shop-api" and req["item"] == "#42" and req["key"] == "issue-42"
    assert req["kind"] == "fix" and req["title"] == s.TITLE and req["issue"]["number"] == 42


def test_an_approval_value_travels_in_the_claim_and_the_step_can_come_from_the_environment_ac_265_12(world, monkeypatch):  # AC-265.12
    s.fix_world(world)
    monkeypatch.setenv("CPLAT_DISPATCH_ADMIT", s.install_admit(world, default={"admit": True, "value": "grant-123"}))
    assert s.claim(world)["admission_value"] == "grant-123"


def test_a_value_of_4096_characters_passes_and_a_longer_one_fails_the_command_ac_265_12(world):  # AC-265.12
    s.fix_world(world, 1)
    world.issue(2, title="second", labels=["triaged", "bug"], created="2026-11-02T08:00:00Z")
    ok = s.claim(world, "--admit", s.install_admit(world, default={"admit": True, "value": "v" * 4096}))
    assert ok["admission_value"] == "v" * 4096
    r = world.run("claim", "--admit", s.install_admit(world, default={"admit": True, "value": "v" * 4097}))
    assert r.rc == 1 and "admission step failed for #2" in r.err, r
    assert world.comments_of(2) == []


@pytest.mark.parametrize("answer", [{"exit": 3}, {"admit": "yes"}])
def test_a_broken_step_stops_the_command_before_any_github_write_ac_265_12(world, answer):  # AC-265.12
    s.fix_world(world)
    r = world.run("claim", "--admit", s.install_admit(world, default=answer))
    assert r.rc == 1 and "admission step failed for #42" in r.err, r
    assert world.gh_writes() == [] and world.comments_of(42) == []


def test_the_admission_module_reads_the_answer_through_its_run_seam_ac_265_12(tmp_path, monkeypatch):  # AC-265.12
    import dispatch_admission as da
    answers = []
    monkeypatch.setattr(da, "run", lambda cmd, stdin_text, cwd, timeout: answers.pop(0))
    req = {"schema": 1, "item": "#1"}

    def ask(code, text):
        answers.append((code, text))
        return da.ask(["admit"], req, tmp_path)

    assert ask(0, '{"admit": true}') == da.Verdict(True)
    assert ask(0, '{"admit": true, "value": "v", "issue": {"title": "t", "body": "b"}}') == da.Verdict(
        True, value="v", issue={"title": "t", "body": "b"})
    declined = ask(0, '{"admit": false, "reason": "r"}')
    assert declined.admit is False and declined.reason == "r"
    assert da.ask(None, req, tmp_path) == da.Verdict(True)
    for code, text in ((1, ""), (0, "not json"), (0, "[]"), (0, '{"admit": "x"}'), (0, '{"admit": true, "value": 5}'),
                       (0, '{"admit": true, "issue": {"title": "t"}}')):
        with pytest.raises(da.Failed):
            ask(code, text)
    assert da.command("x y") == ["x", "y"]
    monkeypatch.setenv("CPLAT_DISPATCH_ADMIT", "env cmd")
    assert da.command(None) == ["env", "cmd"]


# ---------------------------------------------------------------- AC-265.13 (claim side)

def test_an_issue_claim_freezes_title_and_body_with_their_hash_ac_265_13(world):  # AC-265.13
    s.fix_world(world)
    doc = s.claim(world)
    issue = doc["issue"]
    assert issue["sha256"] == s.sha(issue["title"], issue["body"]) and issue["number"] == 42
    assert s.BODY.splitlines()[0] in doc["task"] and "/component:fix #42" not in doc["task"]


def test_the_text_the_admission_step_supplies_is_the_frozen_text_ac_265_13(world):  # AC-265.13
    s.fix_world(world)
    cmd = s.install_admit(world, default={"admit": True, "issue": {"title": "frozen title", "body": "frozen body"}})
    doc = s.claim(world, "--admit", cmd)
    assert doc["issue"] == {"number": 42, "title": "frozen title", "body": "frozen body", "sha256": s.sha("frozen title", "frozen body")}
    assert "frozen body" in doc["task"] and s.BODY.splitlines()[0] not in doc["task"]


def test_a_ship_claim_has_no_issue_text_ac_265_13(world):  # AC-265.13
    s.ship_world(world)
    assert s.claim(world)["issue"] is None


# ---------------------------------------------------------------- AC-265.9 (guard)

def test_guard_local_units_and_the_two_json_outputs_are_as_before_when_no_claim_ran_ac_265_9(world):  # AC-265.9 (guard)
    s.fix_world(world, slots=1)
    world.behave(mode="wait")
    r = world.run("start", "--once")
    assert r.rc == 0 and [ln for ln in r.lines if ln.startswith("started issue-42.1 (fix, single, slot 1)")], r
    plan, status = world.run("plan", "--json").json(), world.run("status", "--json").json()
    assert plan["schema"] == 1 and status["schema"] == 1
    assert {"repo", "policy", "tokens", "starts", "slots", "candidates"} <= set(plan)
    assert {k: plan["slots"][k] for k in ("total", "running", "free", "manual")} == {"total": 1, "running": 1, "free": 0, "manual": []}
    assert plan["tokens"]["limit"] == 20_000_000 and plan["tokens"]["unknown"] == [] and plan["starts"]["allowed"] is True
    assert {"slots", "tokens", "paused"} <= set(status) and {"total", "manual", "units"} <= set(status["slots"])
    assert status["slots"]["total"] == 1 and status["slots"]["manual"] == []
    assert [(u["unit"], u["item"], u["kind"], u["phase"]) for u in status["slots"]["units"]][0][:3] == ("issue-42.1", "#42", "fix")
    assert status["tokens"]["limit"] == 20_000_000 and status["tokens"]["unknown"] == [] and status["paused"] is None
    world.release("issue-42.1")
    world.wait_ended("issue-42.1")
    outs = [world.run("start", "--once").out for _ in range(3)]
    assert any("landing issue-42.1" in o for o in outs)                            # a local unit lands as before
    assert world.desktop == [] and world.posts == [] and world.mails == []        # and is no notification
