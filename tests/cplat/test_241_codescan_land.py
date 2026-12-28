"""Spec 241 acceptance tests of the ship land with code-scanning alerts: the restructure round (AC-241.3, AC-241.4), dismissal
(AC-241.5), its record and undo (AC-241.6), escalation (AC-241.7, AC-241.2) and the frozen acceptance tests (AC-241.8).

The land is driven through `ship.land` (the fake `gh` of test_ship plus the code-scanning calls of `support_241.FakeGh`; the
code-scanning check is red until the run dismisses an alert, when `green_after_dismissal` is set) and judged by what it returns, the
ship state, the run record and the calls made. The dispatcher's fix-unit land is `dispatch_units.codescan_verdict` and
`dispatch_units.land` (AC-241.7).
"""
import importlib
import json

import pytest

import ship
from support_241 import (BRIEF, CLEAR_TEXT, COND_B, PR_URL, RUN, SLUG, STORAGE, URL_SUBSTRING, FakeGh, alert, dismiss_args, raw,
                         red_check, reopen_args)
from test_budget import snapshot_file
from test_ship import check as other_check
from test_ship import gh, repo, to_land  # noqa: F401  (fixtures)

FROZEN_TEST = "tests/test_alerts.py"
CMD = "cplat component ship reopen-alert {slug} {n} --run {run}"
DENIED_REASON = (f"code scanning: the gh login cannot {{verb}} alerts of {SLUG}: it needs the security_events scope (classic token) or "
                 "Code scanning alerts: read and write (fine-grained token)")
NO_ALERT = "code scanning: check red, but no open alert on the PR"


class World:
    def __init__(self, repo, gh_fake, monkeypatch):
        self.repo = repo
        self.cs = FakeGh()
        self.green_after_dismissal = False
        self.record: dict = {"code_scanning": {"reopened": [{"repo": SLUG, "number": 1, "at": "t"}]}}
        self.finished = False
        self.followups: list[tuple] = []
        self.attempts: list[tuple] = []
        self.frozen: set[str] = set()
        real = gh_fake

        def wrapper(args, *, cwd, check=True):
            if (args[0] == "api" and len(args) > 1 and "code-scanning" in args[1]) or args[:2] == ["pr", "edit"]:
                return self.cs(args, cwd=cwd, check=check)
            if args[:2] == ["pr", "checks"]:
                green = self.green_after_dismissal and bool(self.cs.patches)
                return json.dumps([{**red_check(), "state": "SUCCESS" if green else "FAILURE", "bucket": "pass" if green else "fail"},
                                   other_check("test", "pass")])
            return real(args, cwd=cwd, check=check)
        monkeypatch.setattr(ship, "gh", wrapper)
        import budget
        import runs
        import testdiff_select
        monkeypatch.setattr(runs, "mutate", self._mutate)
        monkeypatch.setattr(runs, "code_scanning_followup", lambda *a, **k: self.followups.append((a, k)) or "x", raising=False)
        monkeypatch.setattr(testdiff_select, "frozen_set", lambda root: set(self.frozen), raising=False)
        real_attempt = budget.attempt
        monkeypatch.setattr(budget, "attempt", lambda *a, **k: self.attempts.append((a, k)) or real_attempt(*a, **k))
        to_land(repo, gh_fake)
        (repo / ".pr-body.md").write_text("## Summary\n")

    def _mutate(self, run_id, change):
        if self.finished or run_id != RUN:      # any other run (the ship's own) is not the one under test
            return "none"
        change(self.record)
        return "ok"

    def prime(self, restructured=(), dismissed=()):
        st = ship.load_state(self.repo)
        st["run_id"] = RUN
        st["code_scanning"] = {"restructured": list(restructured), "dismissed": list(dismissed), "rewaits": 0}
        ship.save_state(self.repo, st)

    def land(self):
        ok, lines = ship.land(self.repo, timeout=600, interval=10)
        return ok, lines, ship.load_state(self.repo)

    def patches(self):
        return [c for c in self.cs.calls if "PATCH" in c]


@pytest.fixture()
def w(repo, gh, monkeypatch, tmp_path):  # noqa: F811
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    return World(repo, gh, monkeypatch)


def given(w, *alerts):
    w.cs.alerts = [raw(a.number, a.rule, a.path, a.line, sev=a.severity, text=a.message, classes=a.classes) for a in alerts]
    return alerts


def entry(**kw):
    return {"number": 1, "repo": SLUG, "url": "u", "tool": "CodeQL", "rule": CLEAR_TEXT, "severity": "high", "path": "a.py", "line": 1,
            "reason": "false positive", "condition": "b", "condition_text": "b: x", "at": "t", "reopen": "c", **kw}


# ---------------- AC-241.3: the restructure round ----------------

def test_a_new_alert_is_named_under_restructure_with_the_brief_and_the_round_counts_ac_241_3(w):  # AC-241.3
    a, = given(w, alert(12, CLEAR_TEXT, "src/app/settings.py", 31, sev="high", text="Logs a secret."))
    w.prime()
    ok, lines, st = w.land()
    assert not ok
    assert f"restructure: alert #12 {CLEAR_TEXT} high src/app/settings.py:31: Logs a secret." in lines and BRIEF in lines
    assert st["code_scanning"]["restructured"] == [a.key()]
    assert st["fix_rounds"] == 1, "the round counts toward the 3 fix rounds"
    assert not st.get("escalated") and w.patches() == []


def test_each_new_alert_is_named_on_its_own_restructure_line_ac_241_3(w):  # AC-241.3
    given(w, alert(12, path="src/a.py"), alert(13, "py/path-injection", "src/b.py", sev="medium"))
    w.prime()
    _, lines, _ = w.land()
    assert [ln for ln in lines if ln.startswith("restructure: ")] == [
        f"restructure: alert #12 {CLEAR_TEXT} high src/a.py:31: Message of 12.",
        "restructure: alert #13 py/path-injection medium src/b.py:31: Message of 13."]


def test_the_brief_forbids_a_suppression_comment_and_a_configuration_change_ac_241_3(w):  # AC-241.3
    given(w, alert(12))
    w.prime()
    _, lines, _ = w.land()
    (brief,) = [ln for ln in lines if ln.startswith("restructure brief: ")]
    assert "no suppression comment" in brief and "no change to code-scanning configuration" in brief


def test_an_alert_in_a_test_file_that_is_not_frozen_gets_its_round_first_ac_241_3(w):  # AC-241.3
    given(w, alert(12, URL_SUBSTRING, "tests/test_other.py"))
    w.prime()
    ok, lines, _ = w.land()
    assert not ok and any(ln.startswith("restructure: alert #12 ") for ln in lines) and w.patches() == []


# ---------------- AC-241.4: the second red of the same key ----------------

def test_the_same_key_after_its_round_gets_no_second_restructure_and_escalates_ac_241_4(w):  # AC-241.4
    a, = given(w, alert(12, "py/sql-injection", "src/app/x.py", 55, sev="high"))
    w.prime(restructured=[a.key()])
    ok, lines, st = w.land()
    assert not ok and not any(ln.startswith("restructure: ") for ln in lines)
    assert st.get("cause") == "decision" and st["fix_rounds"] == 0, "no further fix round starts"
    assert st.get("escalated") == ("no progress: ci: code scanning: 1 alert(s) need a decision: #12 py/sql-injection high "
                               "src/app/x.py:55; restructured once")


def test_a_key_that_is_gone_counts_as_progress_a_new_one_is_restructured_ac_241_4(w):  # AC-241.4
    gone = alert(12, CLEAR_TEXT, "src/app/settings.py")
    given(w, alert(20, "py/path-injection", "src/app/z.py"))
    w.prime(restructured=[gone.key()])
    ok, lines, st = w.land()
    assert not ok and any(ln.startswith("restructure: alert #20 ") for ln in lines) and not st.get("escalated")


# ---------------- AC-241.5: dismissal ----------------

def test_a_listed_rule_past_its_round_is_dismissed_false_positive_and_the_land_waits_again_ac_241_5(w):  # AC-241.5
    a, = given(w, alert(47, CLEAR_TEXT, "src/app/settings.py", 31, sev="high"))
    w.green_after_dismissal = True
    w.prime(restructured=[a.key()])
    ok, lines, st = w.land()
    comment = f"dismissed by cplat in run {RUN} for {PR_URL}: " + COND_B.format(sev="high")
    assert w.patches() == [dismiss_args(47, "false positive", comment)] and len(comment) <= 280
    assert ok, "the check went green after the dismissal and the same land merged"
    assert st["fix_rounds"] == 0 and w.attempts == [], "no fix round and no failed attempt recorded"


def test_a_red_that_is_only_dismissed_alerts_is_not_a_failed_attempt_ac_241_5(w):  # AC-241.5
    a, = given(w, alert(47, CLEAR_TEXT, "src/app/settings.py"))
    w.green_after_dismissal = True
    w.prime(restructured=[a.key()])
    w.land()
    assert not any(args[1] == "ci" for args, _ in w.attempts)


def test_a_restructure_round_is_a_failed_attempt_but_a_dismissal_wait_is_not_ac_241_5(w):  # AC-241.5
    given(w, alert(12, "py/path-injection", "src/app/z.py"))
    w.prime()
    w.land()
    assert len([1 for args, _ in w.attempts if args[1] == "ci"]) == 1


def test_a_test_file_alert_past_its_round_is_dismissed_used_in_tests_ac_241_5(w):  # AC-241.5
    a, = given(w, alert(48, URL_SUBSTRING, "tests/test_other.py", 5, sev="high"))
    w.green_after_dismissal = True
    w.prime(restructured=[a.key()])
    w.land()
    comment = f"dismissed by cplat in run {RUN} for {PR_URL}: a: test file, restructured once"
    assert w.patches() == [dismiss_args(48, "used in tests", comment)]


def test_a_critical_alert_is_never_dismissed_in_production_code_ac_241_5(w):  # AC-241.5
    a, = given(w, alert(47, CLEAR_TEXT, "src/app/settings.py", sev="critical"))
    w.prime(restructured=[a.key()])
    ok, _, st = w.land()
    assert not ok and w.patches() == [] and st.get("cause") == "decision"


def test_one_alert_to_escalate_means_nothing_is_dismissed_ac_241_5(w):  # AC-241.5
    ok_a, bad = given(w, alert(46, STORAGE, "src/app/store.py"), alert(47, URL_SUBSTRING, "src/app/url.py"))
    w.prime(restructured=[ok_a.key(), bad.key()])
    ok, _, st = w.land()
    assert not ok and w.patches() == []
    said = st.get("escalated") or ""
    assert said.startswith("no progress: ci: code scanning: 2 alert(s) need a decision: ")
    assert f"#46 {STORAGE} high src/app/store.py:31" in said and f"#47 {URL_SUBSTRING} high src/app/url.py:31" in said


def test_a_sixth_dismissal_in_a_run_escalates_ac_241_5(w):  # AC-241.5
    a, = given(w, alert(47, CLEAR_TEXT, "src/app/settings.py"))
    w.prime(restructured=[a.key()], dismissed=[entry(number=n) for n in range(1, 6)])
    ok, _, st = w.land()
    assert not ok and w.patches() == [] and st.get("cause") == "decision"


def test_an_eligible_alert_is_dismissed_while_another_waits_for_its_round_ac_241_5(w):  # AC-241.5
    done, _due = given(w, alert(47, CLEAR_TEXT, "src/app/settings.py"), alert(49, "py/path-injection", "src/app/z.py"))
    w.prime(restructured=[done.key()])
    ok, lines, st = w.land()
    assert [p[1].rsplit("/", 1)[1] for p in w.patches()] == ["47"]
    assert not ok and any(ln.startswith("restructure: alert #49 ") for ln in lines) and not st.get("escalated")
    assert st["fix_rounds"] == 1


# ---------------- AC-241.2: a refused read or dismissal ----------------

def test_alerts_that_cannot_be_read_stop_the_run_as_an_environment_problem_without_a_fix_round_ac_241_2(w):  # AC-241.2
    w.cs.deny["read"] = "gh: Resource not accessible (HTTP 403)"
    w.prime()
    ok, _, st = w.land()
    assert not ok and st.get("cause") == "environment" and st.get("escalated") == DENIED_REASON.format(verb="read")
    assert st["fix_rounds"] == 0 and not any(args[1] == "ci" for args, _ in w.attempts)


def test_a_second_dismissal_that_is_refused_keeps_the_first_in_state_and_record_ac_241_2(w):  # AC-241.2
    first, second = given(w, alert(46, STORAGE, "src/a.py"), alert(47, CLEAR_TEXT, "src/b.py"))
    w.cs.deny_numbers[47] = "gh: Forbidden (HTTP 403)"
    w.prime(restructured=[first.key(), second.key()])
    ok, _, st = w.land()
    assert not ok and st.get("cause") == "environment" and st.get("escalated") == DENIED_REASON.format(verb="dismiss")
    assert [p["number"] for p in w.cs.patches] == [46]
    assert [e["number"] for e in st["code_scanning"]["dismissed"]] == [46]
    assert [e["number"] for e in w.record["code_scanning"]["dismissed"]] == [46]


def test_a_red_check_with_no_open_alert_takes_the_ordinary_red_path_ac_241_1(w):  # AC-241.1
    w.prime()
    ok, lines, st = w.land()
    assert not ok and NO_ALERT in lines and not st.get("escalated")
    assert st["fix_rounds"] == 1 and w.patches() == []


# ---------------- AC-241.6: the record in the run and the PR ----------------

def test_a_dismissal_is_recorded_in_the_state_the_run_record_and_the_output_ac_241_6(w):  # AC-241.6
    a, = given(w, alert(47, CLEAR_TEXT, "src/app/settings.py", 31, sev="high"))
    w.green_after_dismissal = True
    w.prime(restructured=[a.key()])
    _, lines, st = w.land()
    (rec,) = st["code_scanning"]["dismissed"]
    cmd = CMD.format(slug=SLUG, n=47, run=RUN)
    assert (rec["number"], rec["repo"], rec["tool"], rec["rule"]) == (47, SLUG, "CodeQL", CLEAR_TEXT)
    assert (rec["severity"], rec["path"], rec["line"]) == ("high", "src/app/settings.py", 31)
    assert (rec["reason"], rec["condition"], rec["reopen"]) == ("false positive", "b", cmd)
    assert rec["condition_text"] == COND_B.format(sev="high") and rec["url"].endswith("/code-scanning/47") and rec["at"]
    block = w.record["code_scanning"]
    assert block["dismissed"] == [rec] and block["restructured"] == [a.key()]
    assert block["reopened"] == [{"repo": SLUG, "number": 1, "at": "t"}], "reopened is only ever appended"
    line = (f"dismissed: alert #47 {CLEAR_TEXT} high src/app/settings.py:31 (false positive, {COND_B.format(sev='high')}): "
            f"reopen with {cmd}")
    assert line in lines


def test_the_pr_body_is_edited_to_hold_the_section_of_dismissed_alerts_ac_241_6(w):  # AC-241.6
    a, = given(w, alert(47, CLEAR_TEXT, "src/app/settings.py", 31))
    w.green_after_dismissal = True
    w.prime(restructured=[a.key()])
    w.land()
    assert w.cs.pr_edits and w.cs.pr_edits[0][:3] == ["pr", "edit", PR_URL]
    body = w.cs.pr_bodies[-1]
    assert body.startswith("## Summary") and "## Code-scanning alerts dismissed by the run" in body
    assert f"[#47](https://github.com/{SLUG}/security/code-scanning/47)" in body and CMD.format(slug=SLUG, n=47, run=RUN) in body


def test_a_later_ship_pr_keeps_the_dismissed_block_in_the_body_ac_241_6(w):  # AC-241.6
    w.prime(dismissed=[entry(number=47, url=f"https://github.com/{SLUG}/security/code-scanning/47", path="src/app/settings.py",
                             line=31, reopen=CMD.format(slug=SLUG, n=47, run=RUN))])
    body_file = w.repo / ".pr-body.md"
    body_file.write_text("## Summary\n\nchanged again\n")
    ship.open_pr(w.repo, "feat(alerts): price alerts", body_file)
    texts = [c for c in w.cs.pr_bodies] + [body_file.read_text()]
    assert any("## Code-scanning alerts dismissed by the run" in t and "#47" in t for t in texts)


def entries():
    return [entry(number=47, url=f"https://github.com/{SLUG}/security/code-scanning/47", rule=CLEAR_TEXT, severity="high",
                  path="src/app/settings.py", line=31, condition_text="b: production code, restructured once",
                  reopen=CMD.format(slug=SLUG, n=47, run=RUN))]


def test_the_pr_block_has_one_line_per_dismissed_alert_with_the_reopen_command_ac_241_6():  # AC-241.6
    pr = importlib.import_module("codescan_pr")
    assert pr.section(entries()) == "\n".join([
        "<!-- cplat:code-scanning -->", "## Code-scanning alerts dismissed by the run", "",
        f"- [#47](https://github.com/{SLUG}/security/code-scanning/47) `{CLEAR_TEXT}` high `src/app/settings.py:31` — "
        f"false positive (b: production code, restructured once) — reopen: `{CMD.format(slug=SLUG, n=47, run=RUN)}`",
        "<!-- /cplat:code-scanning -->"])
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


# ---------------- AC-241.6: reopen (the ship command) ----------------

def reopen(w, number=47, run=RUN):
    return ship.main(["--repo", str(w.repo), "reopen-alert", SLUG, str(number), "--run", run])


def test_reopening_sets_the_alert_open_and_adds_a_reopened_entry_to_the_run_record_ac_241_6(w, capsys):  # AC-241.6
    assert reopen(w) == 0
    assert w.cs.calls == [reopen_args(47)]
    assert capsys.readouterr().out.strip() == f"reopened alert #47 of {SLUG} (run {RUN})"
    entries_ = w.record["code_scanning"]["reopened"]
    assert len(entries_) == 2 and entries_[-1]["repo"] == SLUG and entries_[-1]["number"] == 47 and entries_[-1]["at"]


def test_reopening_after_the_run_finished_writes_a_follow_up_line_ac_241_6(w):  # AC-241.6
    w.finished = True
    assert reopen(w) == 0
    ((args, _),) = w.followups
    assert args[0] == RUN and SLUG in args and 47 in args


def test_a_failed_reopen_prints_the_github_error_records_nothing_and_exits_1_ac_241_6(w, capsys):  # AC-241.6
    w.cs.deny["reopen"] = "gh: Resource not accessible (HTTP 403)\nmore"
    assert reopen(w) == 1
    assert f"ERROR: GitHub refused to reopen alert #47 of {SLUG}: gh: Resource not accessible (HTTP 403)" in capsys.readouterr().err
    assert len(w.record["code_scanning"]["reopened"]) == 1 and w.followups == []


def test_reopen_alert_needs_the_run_id_ac_241_6(w):  # AC-241.6
    assert reopen(w) == 0
    with pytest.raises(SystemExit):
        ship.main(["--repo", str(w.repo), "reopen-alert", SLUG, "47"])


def test_the_run_store_has_a_follow_up_for_a_reopen_after_the_run_ac_241_6(monkeypatch):  # AC-241.6
    import runs
    seen = []
    monkeypatch.setattr(runs, "_buffer_followups", lambda items: seen.extend(items) or "ok")
    runs.code_scanning_followup(RUN, SLUG, 47, "2026-12-11T10:00:00Z")
    (item,) = seen
    assert item["followup"] == "code-scanning-reopened" and item["signature"] == f"code-scanning-reopened:{SLUG}#47"
    assert (item["run_id"], item["at"], item["repo"], item["number"]) == (RUN, "2026-12-11T10:00:00Z", SLUG, 47)


# ---------------- AC-241.7: the reason, its cap and its evidence ----------------

def test_the_escalation_reason_lists_every_alert_in_order_ac_241_7(w):  # AC-241.7
    a, b = given(w, alert(12, CLEAR_TEXT, "src/app/settings.py", 31, sev="high"), alert(13, "py/sql-injection", "src/app/y.py", 5, sev="critical"))
    w.prime(restructured=[a.key(), b.key()])
    _, _, st = w.land()
    assert st.get("escalated") == ("no progress: ci: code scanning: 2 alert(s) need a decision: "
                               f"#13 py/sql-injection critical src/app/y.py:5, #12 {CLEAR_TEXT} high src/app/settings.py:31; restructured once")
    assert st.get("cause") == "decision"


def test_the_escalation_reason_is_capped_at_20_alerts_ac_241_7(w):  # AC-241.7
    alerts = given(w, *[alert(n, "py/sql-injection", f"src/f{n:02d}.py", n, sev="critical") for n in range(1, 26)])
    w.prime(restructured=[a.key() for a in alerts])
    _, _, st = w.land()
    reason = st.get("escalated") or ""
    assert reason.startswith("no progress: ci: code scanning: 25 alert(s) need a decision: #1 ")
    assert reason.count("#") == 20 and ", … and 5 more" in reason


def test_the_evidence_of_an_escalation_has_every_alert_link_ac_241_7(w):  # AC-241.7
    bad = given(w, alert(49, "py/sql-injection", "src/app/y.py", sev="critical"), alert(50, "py/path-injection", "src/app/z.py"))
    w.prime(restructured=[a.key() for a in bad])
    w.land()
    excerpt = json.loads(snapshot_file(w.repo).read_text())["excerpt"]
    assert all(f"https://github.com/{SLUG}/security/code-scanning/{n}" in excerpt for n in (49, 50))


# ---------------- AC-241.8: the frozen acceptance tests ----------------

def test_a_frozen_test_file_alert_gets_no_round_and_is_dismissed_used_in_tests_ac_241_8(w):  # AC-241.8
    w.frozen = {FROZEN_TEST}
    given(w, alert(48, URL_SUBSTRING, FROZEN_TEST, 12, sev="high"))
    w.green_after_dismissal = True
    w.prime()
    ok, lines, st = w.land()
    comment = f"dismissed by cplat in run {RUN} for {PR_URL}: a: test file, frozen acceptance test"
    assert w.patches() == [dismiss_args(48, "used in tests", comment)]
    assert not any(ln.startswith("restructure: ") for ln in lines) and st["code_scanning"]["restructured"] == []
    assert st["code_scanning"]["dismissed"][0]["condition_text"] == "a: test file, frozen acceptance test"


def test_a_frozen_file_alert_beside_an_escalation_is_escalated_not_restructured_ac_241_8(w):  # AC-241.8
    w.frozen = {FROZEN_TEST}
    _, bad = given(w, alert(48, URL_SUBSTRING, FROZEN_TEST), alert(49, "py/sql-injection", "src/app/y.py", sev="critical"))
    w.prime(restructured=[bad.key()])
    ok, lines, st = w.land()
    assert not ok and w.patches() == [] and not any(ln.startswith("restructure: ") for ln in lines)
    assert "#48 " in (st.get("escalated") or "") and "#49 " in (st.get("escalated") or "")


# ---------------- AC-241.7 and AC-241.2: the dispatcher's fix-unit land ----------------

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
    cause, reason, evidence = dispatch_units.codescan_verdict(unit.wt, "7")
    assert cause == "decision"
    assert reason == f"no progress: ci: code scanning: 1 alert(s) need a decision: #12 {CLEAR_TEXT} high src/app/settings.py:31"
    assert "restructured once" not in reason and "/code-scanning/12" in evidence and unit.patches == []


def test_a_fix_unit_dismisses_nothing_even_a_test_file_alert_ac_241_7(unit):  # AC-241.7
    import dispatch_units
    unit.alerts = [raw(12, URL_SUBSTRING, "tests/test_x.py", 5, classes=["test"])]
    got = dispatch_units.codescan_verdict(unit.wt, "7")
    assert got and got[0] == "decision" and unit.patches == [] and [c for c in unit.calls if "PATCH" in c] == []


def test_a_fix_unit_whose_alerts_cannot_be_read_escalates_environment_ac_241_2(unit):  # AC-241.2
    import dispatch_units
    unit.deny["read"] = "gh: Not Found (HTTP 404)"
    cause, reason, _ = dispatch_units.codescan_verdict(unit.wt, "7")
    assert cause == "environment" and reason == DENIED_REASON.format(verb="read")


def test_a_fix_unit_with_a_red_check_without_alerts_is_the_ordinary_red_ac_241_7(unit):  # AC-241.7
    import dispatch_units
    assert dispatch_units.codescan_verdict(unit.wt, "7") is None


def test_the_land_of_a_fix_unit_asks_the_verdict_after_a_red_wait_and_records_it_ac_241_7(monkeypatch, tmp_path):  # AC-241.7
    import dispatch_units as du
    reason = "no progress: ci: code scanning: 25 alert(s) need a decision: " + ", ".join(f"#{n} {CLEAR_TEXT} high src/f{n}.py:{n}" for n in range(20))
    assert len(reason) > 600, "longer than an excerpt: it is kept whole"
    unit = {"unit": "issue-1.1", "pr": PR_URL, "worktree": str(tmp_path)}
    asked = []
    monkeypatch.setattr(du.ds, "read_unit", lambda wt: unit)
    monkeypatch.setattr(du, "update_unit", lambda wt, fn: fn(unit))
    monkeypatch.setattr(du.prmod, "wait", lambda *a, **k: (False, ["RED: 1 of 2 check(s) failed on x: CodeQL", "log: none"]))
    monkeypatch.setattr(du, "codescan_verdict", lambda wt, pr: asked.append((str(wt), pr)) or ("decision", reason, "evidence"),
                        raising=False)
    assert du.land(tmp_path, SLUG, "issue-1.1") == 1
    assert len(asked) == 1 and asked[0][1] == PR_URL
    assert (unit["landed"], unit["landed_cause"], unit["landed_summary"]) == ("red", "decision", reason)


def test_a_fix_unit_land_without_a_verdict_keeps_the_ordinary_red_ac_241_7(monkeypatch, tmp_path):  # AC-241.7
    import dispatch_units as du
    unit = {"unit": "issue-1.1", "pr": PR_URL, "worktree": str(tmp_path)}
    monkeypatch.setattr(du.ds, "read_unit", lambda wt: unit)
    monkeypatch.setattr(du, "update_unit", lambda wt, fn: fn(unit))
    monkeypatch.setattr(du.prmod, "wait", lambda *a, **k: (False, ["RED: 1 of 2 check(s) failed on x: test"]))
    asked = []
    monkeypatch.setattr(du, "codescan_verdict", lambda wt, pr: asked.append(pr) or None, raising=False)
    assert du.land(tmp_path, SLUG, "issue-1.1") == 1
    assert asked == [PR_URL], "the verdict is asked after every red wait"
    assert unit["landed"] == "red" and not unit.get("landed_cause")


def test_a_fix_unit_observed_red_escalates_with_the_cause_the_land_wrote_ac_241_7():  # AC-241.7
    import dispatch_units
    reason = f"no progress: ci: code scanning: 1 alert(s) need a decision: #12 {CLEAR_TEXT} high src/app/settings.py:31"
    obs = dispatch_units._observe_land({"landed": "red", "landed_cause": "decision", "landed_summary": reason, "pr": PR_URL})
    assert (obs.state, obs.cause, obs.reason) == ("escalate", "decision", reason)
    plain = dispatch_units._observe_land({"landed": "red", "landed_summary": "check test is red", "pr": PR_URL})
    assert plain.cause == "code"
