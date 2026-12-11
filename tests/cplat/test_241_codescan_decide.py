"""Spec 241 acceptance tests of the pure decision (design.md, Contract, "Decision"): one restructure per alert key (AC-241.3,
AC-241.4), dismissal under the fixed conditions (AC-241.5), escalation (AC-241.7) and the frozen acceptance tests (AC-241.8).
No GitHub, no git: `codescan_decide.decide` takes alerts and returns restructure / dismiss / escalate."""
import importlib

import pytest

from support_241 import CLEAR_TEXT, PR_URL, RUN, STORAGE, URL_SUBSTRING, alert

ABC = "src/app/settings.py"
FROZEN_TEST = "tests/test_alerts.py"


def d():
    return importlib.import_module("codescan_decide")


def decide(alerts, restructured=(), dismissed=0, frozen=(), kind="ship"):
    return d().decide(list(alerts), set(restructured), dismissed, set(frozen), kind)


def numbers(items):
    return [getattr(i, "alert", i).number for i in items]


# ---------------- the facts the rules stand on ----------------

def test_the_false_positive_list_is_the_four_clear_text_rules_of_the_platform_ac_241_5():  # AC-241.5
    assert tuple(d().FALSE_POSITIVE_RULES) == ("py/clear-text-logging-sensitive-data", "py/clear-text-storage-sensitive-data",
                                               "js/clear-text-logging", "js/clear-text-storage-of-sensitive-data")
    assert URL_SUBSTRING not in d().FALSE_POSITIVE_RULES
    assert d().MAX_DISMISSALS == 5


@pytest.mark.parametrize("path, classes, expected", [
    ("tests/test_x.py", (), True), ("src/x_test.go", (), True), ("web/a.test.ts", (), True), ("src/app/main.py", ("test",), True),
    ("src/app/main.py", (), False), ("src/app/contest.py", (), False), ("src/app/main.py", ("generated",), False)])
def test_a_test_file_is_the_platform_pattern_or_githubs_test_classification_ac_241_5(path, classes, expected):  # AC-241.5
    assert d().is_test(alert(path=path, classes=classes)) is expected


# ---------------- AC-241.3: one restructure per key ----------------

def test_an_alert_without_a_round_gets_a_restructure_round_ac_241_3():  # AC-241.3
    got = decide([alert(12, path="src/app/x.py"), alert(13, rule="py/sql-injection", path="src/app/y.py", sev="critical")])
    assert numbers(got.restructure) == [12, 13] and got.dismiss == [] and got.escalate == []


def test_an_alert_in_a_test_file_has_a_round_before_anything_else_ac_241_3():  # AC-241.3
    got = decide([alert(12, URL_SUBSTRING, "tests/test_x.py")])
    assert numbers(got.restructure) == [12] and got.dismiss == [] and got.escalate == []


# ---------------- AC-241.4: the key ignores the line, and its round happens once ----------------

def test_the_key_of_an_alert_is_rule_and_path_so_a_moved_line_is_the_same_alert_ac_241_4():  # AC-241.4
    assert alert(1, line=10).key() == alert(2, line=99).key() == f"{CLEAR_TEXT}|{ABC}"
    assert alert(1).key() != alert(1, path="src/other.py").key() != alert(1, rule=STORAGE).key()


def test_a_key_that_had_its_round_gets_no_second_one_and_goes_on_to_escalation_ac_241_4():  # AC-241.4
    a = alert(12, "py/sql-injection", "src/app/x.py", 55, sev="high")
    got = decide([a], restructured={a.key()})
    assert got.restructure == [] and numbers(got.escalate) == [12] and got.dismiss == []


def test_a_key_that_had_its_round_goes_on_to_dismissal_when_eligible_ac_241_4():  # AC-241.4
    a = alert(12, CLEAR_TEXT, ABC, 77, sev="high")            # the line moved from 31 to 77
    got = decide([a], restructured={f"{CLEAR_TEXT}|{ABC}"})
    assert got.restructure == [] and got.escalate == [] and numbers(got.dismiss) == [12]


def test_a_key_that_is_no_longer_open_is_progress_a_new_key_gets_its_round_ac_241_4():  # AC-241.4
    new = alert(20, "py/path-injection", "src/app/z.py")
    got = decide([new], restructured={f"{CLEAR_TEXT}|{ABC}"})
    assert numbers(got.restructure) == [20] and got.escalate == [] and got.dismiss == []


# ---------------- AC-241.5: eligibility ----------------

def test_a_test_file_alert_past_its_round_is_dismissed_used_in_tests_at_any_severity_ac_241_5():  # AC-241.5
    a = alert(12, URL_SUBSTRING, "tests/test_x.py", sev="critical")
    got = decide([a], restructured={a.key()})
    (dis,) = got.dismiss
    assert (dis.alert.number, dis.reason, dis.condition) == (12, "used in tests", "a") and got.escalate == []


def test_a_github_test_classified_alert_in_production_path_is_a_test_alert_ac_241_5():  # AC-241.5
    a = alert(12, URL_SUBSTRING, "src/fixtures/data.py", classes=["test"])
    (dis,) = decide([a], restructured={a.key()}).dismiss
    assert (dis.reason, dis.condition) == ("used in tests", "a")


@pytest.mark.parametrize("rule", [CLEAR_TEXT, STORAGE, "js/clear-text-logging", "js/clear-text-storage-of-sensitive-data"])
@pytest.mark.parametrize("sev", ["high", "medium", "low", "warning"])
def test_a_listed_rule_in_production_code_past_its_round_is_a_false_positive_below_critical_ac_241_5(rule, sev):  # AC-241.5
    a = alert(12, rule, "src/app/settings.py", sev=sev)
    (dis,) = decide([a], restructured={a.key()}).dismiss
    assert (dis.reason, dis.condition) == ("false positive", "b")


def test_a_critical_listed_alert_in_production_code_is_not_eligible_ac_241_5():  # AC-241.5
    a = alert(12, CLEAR_TEXT, ABC, sev="critical")
    got = decide([a], restructured={a.key()})
    assert got.dismiss == [] and numbers(got.escalate) == [12]


def test_url_substring_sanitisation_in_production_code_is_never_dismissed_ac_241_5():  # AC-241.5
    a = alert(12, URL_SUBSTRING, "src/app/url.py", sev="high")
    got = decide([a], restructured={a.key()})
    assert got.dismiss == [] and numbers(got.escalate) == [12]


def test_an_alert_with_a_round_still_due_waits_while_another_is_dismissed_ac_241_5():  # AC-241.5
    done = alert(12, CLEAR_TEXT, ABC)
    due = alert(13, "py/path-injection", "src/app/z.py")
    got = decide([done, due], restructured={done.key()})
    assert numbers(got.dismiss) == [12] and numbers(got.restructure) == [13] and got.escalate == []


def test_the_texts_of_conditions_comment_and_reason_ac_241_5():  # AC-241.5
    a, t = alert(12, CLEAR_TEXT, ABC, sev="high"), alert(13, URL_SUBSTRING, "tests/test_x.py")
    got = decide([a, t], restructured={a.key(), t.key()})
    texts = {x.alert.number: d().condition_text(x, x.alert) for x in got.dismiss}
    assert texts[12] == "b: production code, restructured once, rule on the platform's false-positive list, severity high"
    assert texts[13] == "a: test file, restructured once"
    frozen = decide([alert(14, URL_SUBSTRING, FROZEN_TEST)], frozen={FROZEN_TEST}).dismiss[0]
    assert d().condition_text(frozen, frozen.alert) == "a: test file, frozen acceptance test"
    assert d().comment(RUN, PR_URL, texts[12]) == f"dismissed by cplat in run {RUN} for {PR_URL}: {texts[12]}"
    assert len(d().comment(RUN, PR_URL, "x" * 600)) == 280


def test_at_most_5_dismissals_per_run_a_sixth_alert_escalates_all_or_nothing_ac_241_5():  # AC-241.5
    alerts = [alert(n, CLEAR_TEXT, f"src/app/f{n}.py") for n in range(1, 4)]
    got = decide(alerts, restructured={a.key() for a in alerts}, dismissed=2)
    assert len(got.dismiss) == 3 and got.escalate == []
    got = decide(alerts, restructured={a.key() for a in alerts}, dismissed=3)
    assert got.dismiss == [] and numbers(got.escalate) == [3]


def test_one_alert_to_escalate_drops_every_dismissal_a5_ac_241_5():  # AC-241.5
    ok = alert(12, CLEAR_TEXT, ABC)
    bad = alert(13, "py/sql-injection", "src/app/y.py", sev="critical")
    got = decide([ok, bad], restructured={ok.key(), bad.key()})
    assert got.dismiss == [] and numbers(got.escalate) == [13]


# ---------------- AC-241.7: escalation ----------------

def test_the_escalation_reason_lists_every_alert_in_order_and_notes_a_restructure_ac_241_7():  # AC-241.7
    alerts = [alert(13, "py/sql-injection", "src/app/y.py", 5, sev="critical"), alert(12, CLEAR_TEXT, ABC, 31, sev="high")]
    assert d().decision_reason(alerts, False) == ("no progress: ci: code scanning: 2 alert(s) need a decision: "
                                                  f"#13 py/sql-injection critical src/app/y.py:5, #12 {CLEAR_TEXT} high {ABC}:31")
    assert d().decision_reason(alerts, True).endswith(f"{ABC}:31; restructured once")


def test_the_escalation_reason_is_capped_at_20_alerts_ac_241_7():  # AC-241.7
    alerts = [alert(n, path=f"src/f{n:02d}.py", line=n) for n in range(1, 26)]
    reason = d().decision_reason(alerts, False)
    assert reason.startswith("no progress: ci: code scanning: 25 alert(s) need a decision: #1 ")
    assert reason.count("#") == 20 and reason.endswith(", … and 5 more")


def test_the_evidence_has_one_line_per_alert_with_its_link_ac_241_7():  # AC-241.7
    out = d().evidence([alert(12), alert(13, path="src/b.py")]).splitlines()
    assert len(out) == 2 and "https://github.com/acme/shop-api/security/code-scanning/12" in out[0]
    assert "https://github.com/acme/shop-api/security/code-scanning/13" in out[1]


def test_a_fix_unit_dismisses_nothing_and_escalates_every_alert_ac_241_7():  # AC-241.7
    ok = alert(12, URL_SUBSTRING, "tests/test_x.py")
    prod = alert(13, CLEAR_TEXT, ABC)
    got = decide([ok, prod], restructured={ok.key(), prod.key()}, frozen={"tests/test_x.py"}, kind="fix-unit")
    assert got.dismiss == [] and got.restructure == [] and sorted(numbers(got.escalate)) == [12, 13]


# ---------------- AC-241.8: the spec's frozen acceptance tests ----------------

def test_an_alert_in_a_frozen_test_file_gets_no_restructure_round_and_is_dismissed_ac_241_8():  # AC-241.8
    a = alert(12, URL_SUBSTRING, FROZEN_TEST, sev="high")
    got = decide([a], restructured=(), frozen={FROZEN_TEST})
    assert got.restructure == [] and got.escalate == []
    (dis,) = got.dismiss
    assert (dis.reason, dis.condition) == ("used in tests", "a")


def test_a_frozen_file_alert_never_needs_a_restructure_even_beside_production_alerts_ac_241_8():  # AC-241.8
    frozen = alert(12, URL_SUBSTRING, FROZEN_TEST)
    prod = alert(13, "py/path-injection", "src/app/z.py")
    got = decide([frozen, prod], frozen={FROZEN_TEST})
    assert numbers(got.dismiss) == [12] and numbers(got.restructure) == [13]


def test_an_alert_in_a_frozen_file_escalates_with_the_others_when_one_must_escalate_ac_241_8():  # AC-241.8
    frozen = alert(12, URL_SUBSTRING, FROZEN_TEST)
    bad = alert(13, "py/sql-injection", "src/app/y.py", sev="critical")
    got = decide([frozen, bad], restructured={bad.key()}, frozen={FROZEN_TEST})
    assert got.dismiss == [] and numbers(got.escalate) == [13]


def test_the_frozen_set_is_resolved_by_testdiff_select_and_never_raises_ac_241_8(tmp_path):  # AC-241.8
    import testdiff_select
    assert testdiff_select.frozen_set(tmp_path) == set()          # no git repository: the empty set, never an error

