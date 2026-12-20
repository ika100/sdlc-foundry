"""Unit tests of `alertdeliver.run` (spec 257): actions to messages, the retry rules and the notify state. No network: `alertsend.send`
is replaced by a recorder."""
import datetime as dt

import pytest

import alertdeliver
import alertsend
from alertissues import Action
from alertnotify import Target
from alertsources import Alert

NOW = dt.datetime(2026, 1, 1, 12, 0, tzinfo=dt.timezone.utc)
HOOK = Target("prod", "webhook", "ALERTS_NOTIFY_PAGER", "info")
SLACK = Target("prod", "slack", "ALERTS_NOTIFY_SLACK", "warning")
SECRETS = (True, {"ALERTS_NOTIFY_PAGER": "https://p.example.test/x", "ALERTS_NOTIFY_SLACK": "https://s.example.test/x"})


def alert(severity="warning", env="prod", name="HighErrorRate"):
    return Alert(app="shop", name=name, severity=severity, environment=env, service="api", repo=None, started_at=NOW,
                 summary="boom", source="rule", query="up == 0", series=[])


@pytest.fixture()
def sent(monkeypatch):
    calls: list[tuple[str, str, str]] = []
    answers: list = []

    def fake(to, secret, m, address=None):
        calls.append((to, m.event, m.alert))
        return answers.pop(0) if answers else None
    monkeypatch.setattr(alertsend, "send", fake)
    fake.calls, fake.answers = calls, answers      # type: ignore[attr-defined]
    return fake


def go(actions, state, *, targets=None, now=NOW, secrets=SECRETS, dry_run=False):
    targets = {"prod": [HOOK, SLACK]} if targets is None else targets
    return alertdeliver.run(actions, app="shop", targets=targets, state=state, secrets=secrets, gitops_repo="acme/shop-gitops",
                            now=now, dry_run=dry_run)


def test_no_targets_and_no_state_does_nothing(sent):
    r = go([Action("file", "r", "t", alert=alert())], {}, targets={})
    assert (r.lines, r.red, r.state) == ([], False, {}) and sent.calls == []


def test_severity_filters_per_target(sent):
    r = go([Action("file", "r", "t", 1, "https://x/issues/1", alert=alert("info"))], {})
    assert [c[0] for c in sent.calls] == ["webhook"] and r.state["firing"]


def test_resolved_goes_only_to_the_targets_that_got_the_firing(sent):
    sent.answers.extend(["HTTP 500", "HTTP 500", None])           # the webhook fails (retry included inside send), slack passes
    first = go([Action("file", "r", "t", 1, "u", alert=alert())], {})
    sig = alert().signature
    assert first.state["firing"][sig]["delivered"] == []
    state = {"firing": {sig: {**first.state["firing"][sig], "delivered": ["prod/slack/ALERTS_NOTIFY_SLACK"]}}}
    sent.calls.clear()
    r = go([Action("resolve", "r", "t", 1, "u", signature=sig)], state)
    assert [c[:2] for c in sent.calls] == [("slack", "resolved")] and "firing" not in r.state


def test_resolve_without_a_record_sends_nothing(sent):
    r = go([Action("resolve", "r", "t", 1, "u", signature="alert:0123456789abcdef")], {"pending": []}, targets={"prod": [HOOK]})
    assert sent.calls == [] and r.state == {}


def test_a_pending_message_is_dropped_after_four_failed_polls(sent):
    sent.answers.extend(["HTTP 500"] * 20)
    state = go([Action("file", "r", "t", alert=alert())], {}, targets={"prod": [SLACK]}).state
    assert state["pending"][0]["polls"] == 0
    lines: list[str] = []
    for n in range(1, 5):
        r = go([], state, targets={"prod": [SLACK]}, now=NOW + dt.timedelta(minutes=5 * n))
        lines += r.lines
        state = r.state
    assert sum("dropped" in ln for ln in lines) == 1 and "pending" not in state


def test_a_pending_message_is_dropped_after_an_hour(sent):
    sent.answers.extend(["timeout"] * 20)
    state = go([Action("file", "r", "t", alert=alert())], {}, targets={"prod": [SLACK]}).state
    r = go([], state, targets={"prod": [SLACK]}, now=NOW + dt.timedelta(minutes=61))
    assert any("dropped HighErrorRate firing" in ln for ln in r.lines) and "pending" not in r.state


def test_a_pending_message_of_a_removed_target_is_dropped(sent):
    sent.answers.append("HTTP 500")
    state = go([Action("file", "r", "t", alert=alert())], {}, targets={"prod": [SLACK]}).state
    r = go([], state, targets={"prod": [HOOK]})
    assert any("notify prod slack: dropped" in ln for ln in r.lines)


def test_a_missing_secret_is_one_error_and_a_failed_attempt(sent):
    r = go([Action("file", "r", "t", alert=alert())], {}, targets={"prod": [SLACK]}, secrets=(True, {}))
    assert r.red and sent.calls == [] and r.state["pending"][0]["polls"] == 0
    assert r.lines == ["ERROR: notify prod slack: secret ALERTS_NOTIFY_SLACK is not set (gh secret set ALERTS_NOTIFY_SLACK -R acme/shop-gitops)"]


def test_the_dry_run_keeps_the_state_and_sends_nothing(sent):
    state = {"firing": {}}
    r = go([Action("file", "r", "t", alert=alert())], state, targets={"prod": [SLACK]}, dry_run=True)
    assert r.lines == ["would notify prod slack: HighErrorRate firing"] and r.state is state and sent.calls == []


def test_the_cap_summary_counts_the_deferred_alerts_of_the_environment(sent):
    acts = [Action("defer", "r", "t", alert=alert(name=f"A{n}")) for n in range(2)] + [Action("defer", "r", "t", alert=alert(env="dev"))]
    r = go(acts, {}, targets={"prod": [SLACK]})
    assert sent.calls == [("slack", "firing", "AlertsDeferred")] and "firing" not in r.state
