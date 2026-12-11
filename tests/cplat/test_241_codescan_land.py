"""Spec 241 acceptance tests of the land's handling of code-scanning alerts: the restructure round (AC-241.3, AC-241.4),
dismissal (AC-241.5), its record and undo (AC-241.6), escalation (AC-241.7, AC-241.2) and the frozen acceptance tests (AC-241.8).

`codescan_land.handle(repo, st, pr, failed)` is driven with the ship state, the red checks (alerts already read: `_code_scanning`)
and a fake `ship.gh`; `ship.escalate`, `ship.save_state`, `runs.mutate` and `testdiff_select.frozen_set` are replaced.
The dispatcher's fix-unit land is `dispatch_units.codescan_verdict` (AC-241.7).
"""
import importlib

import pytest

import ship
from support_241 import (BRIEF, CLEAR_TEXT, COND_B, PR_URL, RUN, SLUG, STORAGE, URL_SUBSTRING, FakeGh, alert, dismiss_args, kind, raw,
                         red_check, reopen_args)

FROZEN_TEST = "tests/test_alerts.py"
READ_REASON = (f"code scanning: the gh login cannot {{verb}} alerts of {SLUG}: it needs the security_events scope (classic token) or "
               "Code scanning alerts: read and write (fine-grained token)")


class World:
    def __init__(self, repo, monkeypatch):
        self.repo = repo
        self.gh = FakeGh()
        self.escalations: list[dict] = []
        self.record: dict = {"code_scanning": {"reopened": [{"repo": SLUG, "number": 1, "at": "t"}]}}
        self.frozen: set[str] = set()
        self.followups: list[tuple] = []
        monkeypatch.setattr(ship, "gh", self.gh)
        monkeypatch.setattr(ship, "save_state", lambda r, st: None)
        monkeypatch.setattr(ship, "escalate", self._escalate)
        import runs
        import testdiff_select
        monkeypatch.setattr(runs, "mutate", self._mutate)
        monkeypatch.setattr(testdiff_select, "frozen_set", lambda root: set(self.frozen), raising=False)
        monkeypatch.setattr(runs, "code_scanning_followup", lambda *a, **k: self.followups.append((a, k)) or "x", raising=False)
        self.finished = False

    def _escalate(self, repo, reason, cause=None, **kw):
        self.escalations.append({"reason": reason, "cause": cause, **kw})
        return {}

    def _mutate(self, run_id, change):
        if self.finished:
            return "none"
        assert run_id == RUN
        change(self.record)
        return "ok"

    def state(self, restructured=(), dismissed=(), rewaits=0):
        return {"run_id": RUN, "pr": PR_URL, "fix_rounds": 1, "spec": "007-price-alerts",
                "code_scanning": {"restructured": list(restructured), "dismissed": list(dismissed), "rewaits": rewaits}}

    def handle(self, st, alerts, name="CodeQL"):
        land = importlib.import_module("codescan_land")
        check = {**red_check(name), "_code_scanning": alerts}
        return land.handle(self.repo, st, PR_URL, [check])


@pytest.fixture()
def w(tmp_path, monkeypatch):
    repo = tmp_path / "shop-api"
    repo.mkdir()
    return World(repo, monkeypatch)


def entry(**kw):
    return {"number": 1, "repo": SLUG, "url": "u", "tool": "CodeQL", "rule": CLEAR_TEXT, "severity": "high", "path": "a.py", "line": 1,
            "reason": "false positive", "condition": "b", "condition_text": "b: x", "at": "t", "reopen": "c", **kw}


# ---------------- AC-241.3: the restructure round ----------------

def test_a_new_alert_is_named_under_restructure_with_the_brief_and_counts_as_a_fix_round_ac_241_3(w):  # AC-241.3
    a = alert(12, CLEAR_TEXT, "src/app/settings.py", 31, sev="high", text="Logs a secret.")
    st = w.state()
    out = w.handle(st, [a])
    assert kind(out) == "RED"
    assert f"restructure: alert #12 {CLEAR_TEXT} high src/app/settings.py:31: Logs a secret." in out.lines
    assert BRIEF in out.lines
    assert st["code_scanning"]["restructured"] == [a.key()]
    assert w.escalations == [] and w.gh.patches == [] and st["fix_rounds"] == 1, "no dismissal, no stop; the land counts the round"


def test_each_new_alert_is_named_on_its_own_restructure_line_ac_241_3(w):  # AC-241.3
    out = w.handle(w.state(), [alert(12, path="src/a.py"), alert(13, "py/path-injection", "src/b.py", sev="medium")])
    assert [ln for ln in out.lines if ln.startswith("restructure: ")] == [
        f"restructure: alert #12 {CLEAR_TEXT} high src/a.py:31: Message of 12.",
        "restructure: alert #13 py/path-injection medium src/b.py:31: Message of 13."]


def test_the_brief_forbids_a_suppression_comment_and_a_configuration_change_ac_241_3(w):  # AC-241.3
    out = w.handle(w.state(), [alert(12)])
    (brief,) = [ln for ln in out.lines if ln.startswith("restructure brief: ")]
    assert "no suppression comment" in brief and "no change to code-scanning configuration" in brief


def test_an_alert_in_a_test_file_that_is_not_frozen_gets_its_round_first_ac_241_3(w):  # AC-241.3
    a = alert(12, URL_SUBSTRING, "tests/test_other.py")
    out = w.handle(w.state(), [a])
    assert kind(out) == "RED" and any(ln.startswith("restructure: alert #12 ") for ln in out.lines) and w.gh.patches == []


# ---------------- AC-241.4: the second red of the same key ----------------

def test_the_same_key_after_its_round_gets_no_second_restructure_and_escalates_ac_241_4(w):  # AC-241.4
    a = alert(12, "py/sql-injection", "src/app/x.py", 55, sev="high")
    st = w.state(restructured=[a.key()])
    out = w.handle(st, [a])
    assert kind(out) == "STOP" and not any(ln.startswith("restructure: ") for ln in out.lines)
    (esc,) = w.escalations
    assert esc["cause"] == "decision" and esc["stage"] == "ci"
    assert esc["reason"] == ("no progress: ci: code scanning: 1 alert(s) need a decision: #12 py/sql-injection high "
                             "src/app/x.py:55; restructured once")


def test_a_key_that_is_gone_counts_as_progress_a_new_one_is_restructured_ac_241_4(w):  # AC-241.4
    gone = alert(12, CLEAR_TEXT, "src/app/settings.py")
    new = alert(20, "py/path-injection", "src/app/z.py")
    out = w.handle(w.state(restructured=[gone.key()]), [new])
    assert kind(out) == "RED" and any(ln.startswith("restructure: alert #20 ") for ln in out.lines) and w.escalations == []


# ---------------- AC-241.5: dismissal ----------------

def test_a_listed_rule_past_its_round_is_dismissed_false_positive_with_the_comment_ac_241_5(w):  # AC-241.5
    a = alert(47, CLEAR_TEXT, "src/app/settings.py", 31, sev="high")
    st = w.state(restructured=[a.key()])
    out = w.handle(st, [a])
    comment = f"dismissed by cplat in run {RUN} for {PR_URL}: " + COND_B.format(sev="high")
    assert w.gh.calls[0] == dismiss_args(47, "false positive", comment)
    assert len(w.gh.calls) >= 1 and len(comment) <= 280
    assert all(p.get("dismissed_reason") != "won't fix" for p in w.gh.patches)
    assert kind(out) == "REWAIT" and w.escalations == [], "the land waits for the code-scanning check again"
    assert st["fix_rounds"] == 1, "no fix round and no failed attempt"


def test_a_test_file_alert_past_its_round_is_dismissed_used_in_tests_ac_241_5(w):  # AC-241.5
    a = alert(48, URL_SUBSTRING, "tests/test_other.py", 5, sev="high")
    out = w.handle(w.state(restructured=[a.key()]), [a])
    comment = f"dismissed by cplat in run {RUN} for {PR_URL}: a: test file, restructured once"
    assert w.gh.calls[0] == dismiss_args(48, "used in tests", comment)
    assert kind(out) == "REWAIT"


def test_a_critical_alert_is_never_dismissed_in_production_code_ac_241_5(w):  # AC-241.5
    a = alert(47, CLEAR_TEXT, "src/app/settings.py", sev="critical")
    out = w.handle(w.state(restructured=[a.key()]), [a])
    assert kind(out) == "STOP" and w.gh.patches == [] and [c for c in w.gh.calls if "PATCH" in c] == []


def test_one_alert_to_escalate_means_nothing_is_dismissed_ac_241_5(w):  # AC-241.5
    ok = alert(46, STORAGE, "src/app/store.py")
    bad = alert(47, URL_SUBSTRING, "src/app/url.py")
    out = w.handle(w.state(restructured=[ok.key(), bad.key()]), [ok, bad])
    assert kind(out) == "STOP" and [c for c in w.gh.calls if "PATCH" in c] == []
    (esc,) = w.escalations
    assert esc["reason"].startswith("no progress: ci: code scanning: 2 alert(s) need a decision: ")
    assert f"#46 {STORAGE} high src/app/store.py:31" in esc["reason"] and f"#47 {URL_SUBSTRING} high src/app/url.py:31" in esc["reason"]


def test_a_sixth_dismissal_in_a_run_escalates_ac_241_5(w):  # AC-241.5
    a = alert(47, CLEAR_TEXT, "src/app/settings.py")
    prior = [entry(number=n) for n in range(1, 6)]
    out = w.handle(w.state(restructured=[a.key()], dismissed=prior), [a])
    assert kind(out) == "STOP" and w.gh.patches == [] and w.escalations[0]["cause"] == "decision"


def test_an_eligible_alert_is_dismissed_while_another_waits_for_its_round_ac_241_5(w):  # AC-241.5
    done = alert(47, CLEAR_TEXT, "src/app/settings.py")
    due = alert(49, "py/path-injection", "src/app/z.py")
    out = w.handle(w.state(restructured=[done.key()]), [done, due])
    assert [p["number"] for p in w.gh.patches] == [47] and kind(out) == "RED"
    assert any(ln.startswith("restructure: alert #49 ") for ln in out.lines) and w.escalations == []


def test_after_two_waits_the_same_red_is_a_red_like_any_other_ac_241_5(w):  # AC-241.5
    a = alert(47, CLEAR_TEXT, "src/app/settings.py")
    out = w.handle(w.state(restructured=[a.key()], rewaits=2), [a])
    assert kind(out) == "RED"


def test_a_refused_dismissal_escalates_environment_after_recording_the_done_ones_ac_241_2(w):  # AC-241.2
    first, second = alert(46, STORAGE, "src/app/store.py"), alert(47, CLEAR_TEXT, "src/app/settings.py")
    w.gh.deny["dismiss"] = "gh: Forbidden (HTTP 403)"
    out = w.handle(w.state(restructured=[first.key(), second.key()]), [first, second])
    assert kind(out) == "STOP"
    (esc,) = w.escalations
    assert esc["cause"] == "environment" and esc["stage"] == "ci" and esc["reason"] == READ_REASON.format(verb="dismiss")


# ---------------- AC-241.2: a refused read ----------------

def test_a_check_whose_alerts_could_not_be_read_stops_the_run_as_an_environment_problem_ac_241_2(w):  # AC-241.2
    import codescan
    out = w.handle(w.state(), codescan.Denied("read", SLUG))
    assert kind(out) == "STOP" and w.gh.calls == []
    (esc,) = w.escalations
    assert (esc["cause"], esc["stage"], esc["reason"]) == ("environment", "ci", READ_REASON.format(verb="read"))


def test_a_red_check_with_no_open_alert_takes_the_ordinary_red_path_ac_241_1(w):  # AC-241.1
    out = w.handle(w.state(), [])
    assert kind(out) == "NONE" and w.escalations == [] and w.gh.patches == []


# ---------------- AC-241.6: the record in the run and the PR ----------------

def test_a_dismissal_is_recorded_in_the_state_the_run_record_and_the_output_ac_241_6(w):  # AC-241.6
    a = alert(47, CLEAR_TEXT, "src/app/settings.py", 31, sev="high")
    st = w.state(restructured=[a.key()])
    out = w.handle(st, [a])
    (rec,) = st["code_scanning"]["dismissed"]
    cmd = f"cplat component ship reopen-alert {SLUG} 47 --run {RUN}"
    assert rec["number"] == 47 and rec["repo"] == SLUG and rec["tool"] == "CodeQL" and rec["rule"] == CLEAR_TEXT
    assert (rec["severity"], rec["path"], rec["line"]) == ("high", "src/app/settings.py", 31)
    assert (rec["reason"], rec["condition"], rec["reopen"]) == ("false positive", "b", cmd)
    assert rec["condition_text"] == COND_B.format(sev="high") and rec["url"].endswith("/code-scanning/47") and rec["at"]
    block = w.record["code_scanning"]
    assert block["dismissed"] == [rec] and block["restructured"] == [a.key()]
    assert block["reopened"] == [{"repo": SLUG, "number": 1, "at": "t"}], "reopened is only ever appended"
    line = (f"dismissed: alert #47 {CLEAR_TEXT} high src/app/settings.py:31 (false positive, {COND_B.format(sev='high')}): "
            f"reopen with {cmd}")
    assert line in out.lines


def test_the_pr_body_is_updated_with_the_dismissed_alerts_ac_241_6(w):  # AC-241.6
    a = alert(47, CLEAR_TEXT, "src/app/settings.py")
    (w.repo / ".pr-body.md").write_text("## Summary\n")
    w.handle(w.state(restructured=[a.key()]), [a])
    assert [c[:3] for c in w.gh.pr_edits] == [["pr", "edit", PR_URL]] and "--body-file" in w.gh.pr_edits[0]


def entries():
    return [entry(number=47, url=f"https://github.com/{SLUG}/security/code-scanning/47", rule=CLEAR_TEXT, severity="high",
                  path="src/app/settings.py", line=31, condition_text="b: production code, restructured once",
                  reopen=f"cplat component ship reopen-alert {SLUG} 47 --run {RUN}")]


def test_the_pr_block_has_one_line_per_dismissed_alert_with_the_reopen_command_ac_241_6():  # AC-241.6
    pr = importlib.import_module("codescan_pr")
    block = pr.section(entries())
    assert block == "\n".join([
        "<!-- cplat:code-scanning -->", "## Code-scanning alerts dismissed by the run", "",
        f"- [#47](https://github.com/{SLUG}/security/code-scanning/47) `{CLEAR_TEXT}` high `src/app/settings.py:31` — "
        "false positive (b: production code, restructured once) — reopen: "
        f"`cplat component ship reopen-alert {SLUG} 47 --run {RUN}`", "<!-- /cplat:code-scanning -->"])
    assert pr.section([]) is None


def test_the_block_replaces_an_earlier_one_or_is_appended_ac_241_6():  # AC-241.6
    pr = importlib.import_module("codescan_pr")
    block = pr.section(entries())
    body = "## Summary\n\ntext\n"
    once = pr.apply(body, block)
    assert once.startswith(body) and once.count("<!-- cplat:code-scanning -->") == 1
    twice = pr.apply(once, pr.section(entries() + [entry(number=48)]))
    assert twice.count("<!-- cplat:code-scanning -->") == 1 and "#48" in twice and twice.startswith(body)
    assert pr.apply(twice, block) == once


# ---------------- AC-241.6: reopen ----------------

def reopen(w, number=47, run=RUN):
    land = importlib.import_module("codescan_land")
    return land.reopen_command(SLUG, number, run)


def test_reopening_sets_the_alert_open_and_adds_a_reopened_entry_to_the_run_record_ac_241_6(w, capsys):  # AC-241.6
    assert reopen(w) == 0
    assert w.gh.calls == [reopen_args(47)]
    assert capsys.readouterr().out.strip() == f"reopened alert #47 of {SLUG} (run {RUN})"
    *_, last = w.record["code_scanning"]["reopened"]
    assert last["repo"] == SLUG and last["number"] == 47 and last["at"] and len(w.record["code_scanning"]["reopened"]) == 2


def test_reopening_after_the_run_finished_writes_a_follow_up_line_ac_241_6(w, capsys):  # AC-241.6
    w.finished = True
    assert reopen(w) == 0
    ((args, _),) = w.followups
    assert args[0] == RUN and SLUG in args and 47 in args


def test_a_failed_reopen_prints_the_github_error_records_nothing_and_exits_1_ac_241_6(w, capsys):  # AC-241.6
    w.gh.deny["reopen"] = "gh: Resource not accessible (HTTP 403)\nmore"
    assert reopen(w) == 1
    cap = capsys.readouterr()
    assert f"ERROR: GitHub refused to reopen alert #47 of {SLUG}: gh: Resource not accessible (HTTP 403)" in cap.err
    assert len(w.record["code_scanning"]["reopened"]) == 1 and w.followups == []


def test_the_ship_command_reopen_alert_exists_ac_241_6(w, capsys):  # AC-241.6
    assert ship.main(["--repo", str(w.repo), "reopen-alert", SLUG, "47", "--run", RUN]) == 0
    assert w.gh.calls == [reopen_args(47)]
    with pytest.raises(SystemExit):
        ship.main(["--repo", str(w.repo), "reopen-alert", SLUG, "47"])      # --run is required


def test_the_run_store_has_a_follow_up_for_a_reopen_after_the_run_ac_241_6(monkeypatch):  # AC-241.6
    import runs
    seen = []
    monkeypatch.setattr(runs, "_buffer_followups", lambda items: seen.extend(items) or "ok")
    runs.code_scanning_followup(RUN, SLUG, 47, "2026-12-11T10:00:00Z")
    (item,) = seen
    assert item["followup"] == "code-scanning-reopened" and item["signature"] == f"code-scanning-reopened:{SLUG}#47"
    assert (item["run_id"], item["at"], item["repo"], item["number"]) == (RUN, "2026-12-11T10:00:00Z", SLUG, 47)


# ---------------- AC-241.8: the frozen acceptance tests ----------------

def test_a_frozen_test_file_alert_gets_no_round_and_is_dismissed_used_in_tests_ac_241_8(w):  # AC-241.8
    w.frozen = {FROZEN_TEST}
    a = alert(48, URL_SUBSTRING, FROZEN_TEST, 12, sev="high")
    st = w.state()
    out = w.handle(st, [a])
    comment = f"dismissed by cplat in run {RUN} for {PR_URL}: a: test file, frozen acceptance test"
    assert w.gh.calls[0] == dismiss_args(48, "used in tests", comment)
    assert not any(ln.startswith("restructure: ") for ln in out.lines) and st["code_scanning"]["restructured"] == []
    assert kind(out) == "REWAIT"


def test_a_frozen_file_alert_beside_an_escalation_is_escalated_not_restructured_ac_241_8(w):  # AC-241.8
    w.frozen = {FROZEN_TEST}
    frozen = alert(48, URL_SUBSTRING, FROZEN_TEST)
    bad = alert(49, "py/sql-injection", "src/app/y.py", sev="critical")
    out = w.handle(w.state(restructured=[bad.key()]), [frozen, bad])
    assert kind(out) == "STOP" and w.gh.patches == []
    assert not any(FROZEN_TEST in ln for ln in out.lines if ln.startswith("restructure: "))
    assert "#48 " in w.escalations[0]["reason"] and "#49 " in w.escalations[0]["reason"]


def test_the_evidence_of_an_escalation_has_every_alert_link_ac_241_7(w):  # AC-241.7
    bad = [alert(49, "py/sql-injection", "src/app/y.py", sev="critical"), alert(50, "py/path-injection", "src/app/z.py")]
    w.handle(w.state(restructured=[a.key() for a in bad]), bad)
    ev = w.escalations[0]["evidence"]
    assert all(f"https://github.com/{SLUG}/security/code-scanning/{n}" in ev for n in (49, 50))


# ---------------- AC-241.7: the dispatcher's fix-unit land ----------------

@pytest.fixture()
def unit(monkeypatch, tmp_path):
    fake = FakeGh()
    monkeypatch.setattr(ship, "gh", fake)
    monkeypatch.setattr(ship, "checks", lambda repo, pr: [red_check(), {"name": "test", "state": "SUCCESS", "bucket": "pass", "link": ""}])
    fake.wt = tmp_path / "wt"
    fake.wt.mkdir()
    return fake


def test_a_fix_unit_with_an_open_alert_escalates_decision_without_dismissing_ac_241_7(unit):  # AC-241.7
    import dispatch_units
    unit.alerts = [raw(12, CLEAR_TEXT, "src/app/settings.py", 31)]
    got = dispatch_units.codescan_verdict(unit.wt, "7")
    cause, reason, evidence = got
    assert cause == "decision"
    assert reason == f"no progress: ci: code scanning: 1 alert(s) need a decision: #12 {CLEAR_TEXT} high src/app/settings.py:31"
    assert "restructured once" not in reason and f"/code-scanning/12" in evidence and unit.patches == []


def test_a_fix_unit_dismisses_nothing_even_a_test_file_alert_ac_241_7(unit):  # AC-241.7
    import dispatch_units
    unit.alerts = [raw(12, URL_SUBSTRING, "tests/test_x.py", 5, classes=["test"])]
    got = dispatch_units.codescan_verdict(unit.wt, "7")
    assert got and got[0] == "decision" and unit.patches == [] and [c for c in unit.calls if "PATCH" in c] == []


def test_a_fix_unit_whose_alerts_cannot_be_read_escalates_environment_ac_241_2(unit):  # AC-241.2
    import dispatch_units
    unit.deny["read"] = "gh: Not Found (HTTP 404)"
    cause, reason, _ = dispatch_units.codescan_verdict(unit.wt, "7")
    assert cause == "environment" and reason == READ_REASON.format(verb="read")


def test_a_fix_unit_with_a_red_check_without_alerts_is_the_ordinary_red_ac_241_7(unit):  # AC-241.7
    import dispatch_units
    assert dispatch_units.codescan_verdict(unit.wt, "7") is None


def test_the_land_of_a_fix_unit_escalates_with_the_cause_the_verdict_gave_ac_241_7():  # AC-241.7
    import dispatch_units
    reason = f"no progress: ci: code scanning: 1 alert(s) need a decision: #12 {CLEAR_TEXT} high src/app/settings.py:31"
    obs = dispatch_units._observe_land({"landed": "red", "landed_cause": "decision", "landed_summary": reason, "pr": PR_URL})
    assert (obs.state, obs.cause, obs.reason) == ("escalate", "decision", reason)
    plain = dispatch_units._observe_land({"landed": "red", "landed_summary": "check test is red", "pr": PR_URL})
    assert plain.cause == "code"

