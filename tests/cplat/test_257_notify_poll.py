"""Spec 257 acceptance tests, sending side: the alert poll posts a message per firing/resolved change (AC-257.3 to AC-257.8).

Transports are the seams `alertsend.http_post`, `alertsend.smtp_send` and `alertsend._sleep`; GitHub and the metrics are the fakes of
`alerts_fakes`. Nothing reaches a network. Every URL, address and credential is a fake."""
import datetime as dt
import json

import pytest
import yaml

import autoissue
from alerts_fakes import APP, GITOPS, NOW, iso, mkalert, resolved_comment, seed
from test_alerts_poll import API, FIRING, Q, RULE, TITLE, World

SLACK_URL = "https://hooks.example.test/services/T0/B0/fake-slack"
TEAMS_URL = "https://flow.example.test/workflows/fake-teams"
HOOK_URL = "https://pager.example.test/hook/fake-token"
SMTP_URL = "smtps://bot:fake-pw@smtp.example.test:465?from=alerts@example.test"
SECRETS = {"ALERTS_NOTIFY_PROD_SLACK": SLACK_URL, "ALERTS_NOTIFY_PROD_TEAMS": TEAMS_URL, "ALERTS_NOTIFY_PAGER": HOOK_URL,
           "ALERTS_NOTIFY_SMTP": SMTP_URL}
ADDRESS = "oncall@example.test"
T_SLACK = {"to": "slack", "secret": "ALERTS_NOTIFY_PROD_SLACK"}
T_TEAMS = {"to": "teams", "secret": "ALERTS_NOTIFY_PROD_TEAMS"}
T_HOOK = {"to": "webhook", "secret": "ALERTS_NOTIFY_PAGER", "severity": "info"}
T_MAIL = {"to": "email", "secret": "ALERTS_NOTIFY_SMTP", "address": ADDRESS}
FIELDS = {"event", "alert", "severity", "system", "environment", "component", "summary", "issue", "signature", "at"}


class NWorld(World):
    def __init__(self, tmp_path, monkeypatch, capsys):
        super().__init__(tmp_path, monkeypatch, capsys)
        self.posts: list[dict] = []
        self.mails: list[dict] = []
        self.sleeps: list[float] = []
        self.answers: list = []            # scripted (status, reason) answers; empty: 200
        self.clock = NOW
        monkeypatch.setattr(autoissue, "now", lambda: self.clock)
        for name in ("ALERTS_NOTIFY_WORKFLOW", *[f"ALERTS_NOTIFY_SLOT_{n}{s}" for n in range(1, 10) for s in ("", "_NAME")]):
            monkeypatch.delenv(name, raising=False)
        try:
            import alertsend
        except ImportError:        # not built yet: the tests then fail on the missing messages, the guard tests still run
            return
        monkeypatch.setattr(alertsend, "http_post", self._post)
        monkeypatch.setattr(alertsend, "smtp_send", self._mail)
        monkeypatch.setattr(alertsend, "_sleep", lambda s: self.sleeps.append(s))

    def _post(self, url, body, headers, timeout):
        self.posts.append({"url": url, "body": json.loads(body), "headers": dict(headers), "timeout": timeout})
        return self.answers.pop(0) if self.answers else (200, "")

    def _mail(self, url, msg, timeout):
        self.mails.append({"url": url, "msg": msg, "timeout": timeout})
        return None

    def secrets(self, **given):
        """The workflow's slots for these secrets (default: every fake one); `workflow=False` is an old workflow."""
        workflow = given.pop("workflow", True)
        values = given or SECRETS
        if workflow:
            self.mp.setenv("ALERTS_NOTIFY_WORKFLOW", "1")
        for n, (name, value) in enumerate(values.items(), 1):
            self.mp.setenv(f"ALERTS_NOTIFY_SLOT_{n}_NAME", name)
            self.mp.setenv(f"ALERTS_NOTIFY_SLOT_{n}", value)

    def notify_app(self, targets, addon="default", env="prod"):
        d = self.app(addon)
        f = d / "system.yaml"
        doc = yaml.safe_load(f.read_text())
        doc["environments"][env]["observability"]["notify"] = targets
        f.write_text(yaml.safe_dump(doc, sort_keys=False))
        return d

    def at(self, minutes):
        self.clock = NOW + dt.timedelta(minutes=minutes)

    def fire(self):
        self.net.rules.clear()
        self.net.on(Q, FIRING)

    def stop(self):
        self.net.rules.clear()

    def bodies(self, url=None):
        return [p["body"] for p in self.posts if url is None or p["url"] == url]


@pytest.fixture()
def w(tmp_path, monkeypatch, capsys):
    return NWorld(tmp_path, monkeypatch, capsys)


# ---------------- AC-257.3 ----------------

def test_a_new_issue_posts_a_webhook_message_with_the_contract_fields_ac_257_3(w):  # AC-257.3
    w.notify_app([T_HOOK])
    w.secrets()
    w.fire()
    code, out = w.poll()
    assert code == 0 and "notified prod webhook: HighErrorRate firing" in out
    (post,) = w.posts
    body = post["body"]
    assert post["url"] == HOOK_URL and set(body) == FIELDS
    assert body["event"] == "firing" and body["alert"] == "HighErrorRate" and body["severity"] == "warning"
    assert body["system"] == APP and body["environment"] == "prod" and body["component"] == "shop-api"
    assert body["summary"] == RULE["summary"] and body["issue"] == f"https://github.com/{API}/issues/1"
    assert body["signature"].startswith("alert:") and len(body["signature"]) == len("alert:") + 16
    assert post["headers"]["Content-Type"] == "application/json" and post["timeout"] <= 10
    assert HOOK_URL not in out


def test_a_slack_target_gets_an_incoming_webhook_text_ac_257_3(w):  # AC-257.3
    w.notify_app([T_SLACK])
    w.secrets()
    w.fire()
    code, out = w.poll()
    assert code == 0
    assert len(w.posts) == 1
    (post,) = w.posts
    assert post["url"] == SLACK_URL and list(post["body"]) == ["text"]
    text = post["body"]["text"]
    assert text.startswith("FIRING HighErrorRate (warning) in shop/prod/shop-api")
    assert RULE["summary"] in text and f"https://github.com/{API}/issues/1" in text


def test_a_teams_target_gets_an_adaptive_card_ac_257_3(w):  # AC-257.3
    w.notify_app([T_TEAMS])
    w.secrets()
    w.fire()
    assert w.poll()[0] == 0
    assert len(w.posts) == 1
    (post,) = w.posts
    body = post["body"]
    assert post["url"] == TEAMS_URL and body["type"] == "message"
    (att,) = body["attachments"]
    card = att["content"]
    assert att["contentType"] == "application/vnd.microsoft.card.adaptive" and card["type"] == "AdaptiveCard"
    assert card["body"][0]["text"] == "FIRING HighErrorRate"
    assert card["actions"][0]["url"] == f"https://github.com/{API}/issues/1"
    assert RULE["summary"] in json.dumps(card["body"][1])


def test_an_email_target_sends_one_mail_through_the_smtp_url_ac_257_3(w):  # AC-257.3
    w.notify_app([T_MAIL])
    w.secrets()
    w.fire()
    code, out = w.poll()
    assert code == 0 and "notified prod email: HighErrorRate firing" in out
    (mail,) = w.mails
    msg = mail["msg"]
    assert mail["url"] == SMTP_URL and w.posts == []
    assert msg["To"] == ADDRESS and msg["Subject"] == "[FIRING] HighErrorRate in shop/prod (warning)"
    body = msg.get_content()
    assert "alert: HighErrorRate" in body and f"https://github.com/{API}/issues/1" in body
    assert ADDRESS not in out and "fake-pw" not in out


def test_a_reopened_or_fired_again_alert_posts_a_new_firing_ac_257_3(w):  # AC-257.3
    w.notify_app([T_HOOK])
    w.secrets()
    w.fire()
    w.poll()
    w.stop()
    w.at(15)
    w.poll()
    w.fire()
    w.at(30)
    code, out = w.poll()
    assert code == 0 and [b["event"] for b in w.bodies()] == ["firing", "resolved", "firing"]


def test_a_reopened_issue_posts_a_new_firing_ac_257_3(w):  # AC-257.3
    w.notify_app([T_HOOK])
    w.secrets()
    alert = mkalert()
    two_days_ago = NOW - dt.timedelta(days=2)
    seed(w.tr, alert, state="closed", closed_at=iso(two_days_ago), comments=[resolved_comment(alert, two_days_ago, closed=True)])
    w.fire()
    code, out = w.poll()
    assert code == 0 and "reopened " in out and [c for c in w.tr.calls if c[0] == "reopen"]
    hooks = [b for b in w.bodies(HOOK_URL) if b["alert"] == "HighErrorRate"]
    assert [b["event"] for b in hooks] == ["firing"] and hooks[0]["issue"] == f"https://github.com/{API}/issues/1"


def test_a_target_of_another_environment_gets_nothing_ac_257_3(w):  # AC-257.3
    d = w.notify_app([T_HOOK], env="dev")
    doc = yaml.safe_load((d / "system.yaml").read_text())
    doc["environments"]["prod"]["observability"]["notify"] = [T_SLACK]
    (d / "system.yaml").write_text(yaml.safe_dump(doc, sort_keys=False))
    w.secrets()
    w.fire()
    assert w.poll()[0] == 0
    assert [p["url"] for p in w.posts] == [SLACK_URL]


# ---------------- AC-257.4 ----------------

def test_a_resolved_alert_sends_one_resolved_message_with_issue_and_duration_ac_257_4(w):  # AC-257.4
    w.notify_app([T_HOOK, T_SLACK])
    w.secrets()
    w.fire()
    w.poll()
    w.posts.clear()
    w.stop()
    w.at(30)
    code, out = w.poll()
    assert code == 0 and "notified prod webhook: HighErrorRate resolved" in out
    by_url = {p["url"]: p["body"] for p in w.posts}
    assert sorted(by_url) == sorted([HOOK_URL, SLACK_URL])
    hook = by_url[HOOK_URL]
    assert set(hook) == FIELDS | {"duration_s"} and hook["event"] == "resolved" and hook["issue"].endswith("/issues/1")
    assert isinstance(hook["duration_s"], int) and hook["duration_s"] >= 1800 - 60
    assert by_url[SLACK_URL]["text"].startswith("RESOLVED HighErrorRate (warning) in shop/prod/shop-api, fired for ")
    assert "/issues/1" in by_url[SLACK_URL]["text"]


def test_an_email_resolved_message_has_a_resolved_subject_ac_257_4(w):  # AC-257.4
    w.notify_app([T_MAIL])
    w.secrets()
    w.fire()
    w.poll()
    w.stop()
    w.at(30)
    assert w.poll()[0] == 0
    assert [m["msg"]["Subject"] for m in w.mails] == ["[FIRING] HighErrorRate in shop/prod (warning)",
                                                       "[RESOLVED] HighErrorRate in shop/prod (warning)"]


# ---------------- AC-257.5 ----------------

def test_an_alert_that_keeps_firing_sends_one_message_until_it_resolves_ac_257_5(w):  # AC-257.5
    w.notify_app([T_HOOK])
    w.secrets()
    w.fire()
    for minutes in (0, 15, 30):
        w.at(minutes)
        assert w.poll()[0] == 0
    assert [b["event"] for b in w.bodies()] == ["firing"]
    w.stop()
    w.at(45)
    w.poll()
    w.at(60)
    w.poll()
    assert [b["event"] for b in w.bodies()] == ["firing", "resolved"]


@pytest.mark.parametrize("target_severity, rule_severity, sends", [
    ("critical", "warning", False), (None, "info", False), ("info", "warning", True), ("warning", "critical", True),
], ids=["below-critical", "info-under-default-warning", "info-target-gets-warning", "critical-reaches-warning"])
def test_only_alerts_at_or_above_the_target_severity_are_sent_ac_257_5(w, target_severity, rule_severity, sends):  # AC-257.5
    target = {"to": "webhook", "secret": "ALERTS_NOTIFY_PAGER", **({"severity": target_severity} if target_severity else {})}
    w.notify_app([target, {**T_SLACK, "severity": "info"}], addon={"ui": "lgtm", "rules": [{**RULE, "severity": rule_severity}]})
    w.secrets()
    w.fire()
    w.poll()
    w.stop()
    w.at(15)
    w.poll()
    assert [b["event"] for b in w.bodies(HOOK_URL)] == (["firing", "resolved"] if sends else [])
    assert [b["text"].split()[0] for b in w.bodies(SLACK_URL)] == ["FIRING", "RESOLVED"]      # the control target gets both


def test_an_alert_suppressed_by_wontfix_sends_nothing_ac_257_5(w):  # AC-257.5
    other = {**RULE, "name": "Other", "query": "up == 0"}
    w.notify_app([T_HOOK], addon={"ui": "lgtm", "rules": [RULE, other]})
    w.secrets()
    w.net.on(lambda q: True, FIRING)
    seed(w.tr, mkalert(), state="closed", closed_at=iso(NOW - dt.timedelta(days=30)), labels=["auto-filed", "alert", "wontfix"])
    code, out = w.poll()
    assert "suppressed by #" in out
    assert [b["alert"] for b in w.bodies() if b["alert"] in ("HighErrorRate", "Other")] == ["Other"]


def test_a_dry_run_prints_would_notify_without_the_address_and_sends_nothing_ac_257_5(w):  # AC-257.5
    w.notify_app([T_MAIL, T_SLACK])
    w.secrets()
    w.fire()
    code, out = w.poll("--dry-run")
    assert "would notify prod email: HighErrorRate firing" in out and "would notify prod slack: HighErrorRate firing" in out
    assert ADDRESS not in out and SLACK_URL not in out
    assert w.posts == [] and w.mails == [] and not w.state.exists()


def test_alerts_beyond_the_issue_cap_send_one_summary_message_per_target_ac_257_5(w):  # AC-257.5
    rules = [{**RULE, "name": f"Rule{n:02d}", "query": f"up{n} == 0"} for n in range(12)]
    w.notify_app([T_HOOK], addon={"ui": "lgtm", "rules": rules})
    w.secrets()
    w.net.on(lambda q: q.startswith("up"), FIRING)
    code, out = w.poll()
    summaries = [b for b in w.bodies() if b["alert"] == "AlertsDeferred"]
    assert len(summaries) == 1
    (summary,) = summaries
    assert summary["event"] == "firing" and summary["component"] == "alert-poll" and summary["environment"] == "prod"
    assert summary["summary"].startswith("2 new alerts wait for the next poll: ")
    assert len(w.bodies()) == 11 and sum(b["alert"].startswith("Rule") for b in w.bodies()) == 10


def test_the_issue_cap_sends_exactly_one_summary_to_each_of_two_targets_ac_257_5(w):  # AC-257.5
    rules = [{**RULE, "name": f"Rule{n:02d}", "query": f"up{n} == 0"} for n in range(12)]
    w.notify_app([T_HOOK, T_SLACK], addon={"ui": "lgtm", "rules": rules})
    w.secrets()
    w.net.on(lambda q: q.startswith("up"), FIRING)
    assert w.poll()[0] == 0
    hook = [b for b in w.bodies(HOOK_URL) if b["alert"] == "AlertsDeferred"]
    slack = [b for b in w.bodies(SLACK_URL) if "AlertsDeferred" in b["text"]]
    assert len(hook) == 1 and len(slack) == 1
    assert hook[0]["summary"].startswith("2 new alerts wait for the next poll: ")
    assert len(w.bodies(HOOK_URL)) == 11 and len(w.bodies(SLACK_URL)) == 11


# ---------------- AC-257.6 ----------------

@pytest.mark.parametrize("answer, reason", [((500, "HTTP 500"), "HTTP 500"), ((0, "timeout"), "timeout")], ids=["http-500", "timeout"])
def test_a_failing_target_is_retried_once_then_reported_while_the_issue_is_filed_ac_257_6(w, answer, reason):  # AC-257.6
    w.notify_app([T_SLACK])
    w.secrets()
    w.fire()
    w.answers = [answer, answer, answer, answer]
    code, out = w.poll()
    assert code == 1 and f"ERROR: notify prod slack: {reason}" in out
    assert len(w.posts) == 2 and all(p["timeout"] <= 10 for p in w.posts) and w.sleeps
    assert [c[2] for c in w.tr.created()] == [TITLE]
    assert SLACK_URL not in out and "fake-slack" not in out and not w.summary_text().count("fake-slack")


def test_a_failed_message_is_retried_by_the_next_poll_and_then_not_again_ac_257_6(w):  # AC-257.6
    w.notify_app([T_HOOK])
    w.secrets()
    w.fire()
    w.answers = [(500, "HTTP 500"), (500, "HTTP 500")]
    assert w.poll()[0] == 1
    w.posts.clear()
    w.at(15)
    code, out = w.poll()
    assert code == 0 and "notified prod webhook: HighErrorRate firing (retried)" in out and [b["event"] for b in w.bodies()] == ["firing"]
    w.posts.clear()
    w.at(30)
    w.poll()
    assert w.posts == []


def test_an_undelivered_message_is_dropped_after_four_polls_with_one_line_ac_257_6(w):  # AC-257.6
    w.notify_app([T_HOOK])
    w.secrets()
    w.fire()
    w.answers = [(500, "HTTP 500")] * 100
    drop = "notify prod webhook: dropped HighErrorRate firing: undelivered for one hour"
    outs = []
    for n in range(5):
        w.at(15 * n)
        outs.append(w.poll()[1])
    assert not any(drop in o for o in outs[:4]) and outs[4].count(drop) == 1
    w.posts.clear()
    w.at(75)
    code, out = w.poll()
    assert w.posts == [] and drop not in out


def test_a_failed_firing_does_not_stop_the_resolve_from_being_filed_ac_257_6(w):  # AC-257.6
    w.notify_app([T_HOOK])
    w.secrets()
    w.fire()
    w.answers = [(503, "HTTP 503")] * 2
    w.poll()
    w.stop()
    w.at(15)
    code, out = w.poll()
    assert any("Resolved" in c[3] for c in w.tr.commented()), w.tr.calls


# ---------------- AC-257.7 ----------------

def test_a_secret_that_is_not_set_is_reported_and_issues_are_still_filed_ac_257_7(w):  # AC-257.7
    w.notify_app([T_SLACK])
    w.secrets(ALERTS_NOTIFY_OTHER=SLACK_URL)
    w.fire()
    code, out = w.poll()
    line = "ERROR: notify prod slack: secret ALERTS_NOTIFY_PROD_SLACK is not set (gh secret set ALERTS_NOTIFY_PROD_SLACK -R acme/shop-gitops)"
    assert code == 1 and line in out and w.posts == []
    assert [c[2] for c in w.tr.created()] == [TITLE]


def test_an_old_workflow_is_reported_once_and_issues_are_still_filed_ac_257_7(w):  # AC-257.7
    w.notify_app([T_SLACK, T_HOOK])
    w.secrets(workflow=False, **SECRETS)
    w.fire()
    code, out = w.poll()
    assert code == 1 and out.count("ERROR: notify needs the current alerts workflow: run /platform:update") == 1
    assert [c[2] for c in w.tr.created()] == [TITLE] and w.posts == []


def test_a_secret_that_is_not_an_https_url_is_refused_without_printing_it_ac_257_7(w):  # AC-257.7
    w.notify_app([T_SLACK])
    w.secrets(ALERTS_NOTIFY_PROD_SLACK="http://hooks.example.test/fake-plain")
    w.fire()
    code, out = w.poll()
    assert code == 1 and "ERROR: notify prod slack: the secret ALERTS_NOTIFY_PROD_SLACK is not an https:// URL" in out
    assert "fake-plain" not in out and w.posts == [] and len(w.tr.created()) == 1


def test_an_invalid_notify_config_is_an_error_line_not_a_crash_ac_257_7(w):  # AC-257.7
    w.notify_app([{"to": "sms", "secret": "ALERTS_NOTIFY_X"}])
    w.secrets()
    w.fire()
    code, out = w.poll()
    assert code == 1 and "ERROR: notify: " in out and "Traceback" not in out
    assert len(w.tr.created()) == 1


# ---------------- AC-257.8 (guard) ----------------

def test_without_notify_the_poll_sends_nothing_and_writes_the_same_state_ac_257_8(w):  # AC-257.8
    w.app()
    w.secrets()
    w.fire()
    code, out = w.poll()
    assert code == 0 and "notify" not in out.lower() and [c[2] for c in w.tr.created()] == [TITLE]
    assert set(w.saved()) == {"version", "apps"} and w.saved()["version"] == 1
    w.stop()
    w.at(15)
    assert w.poll()[0] == 0 and "notify" not in w.saved()
    assert w.posts == [] and w.mails == []


def test_without_notify_the_old_workflow_is_no_error_ac_257_8(w):  # AC-257.8
    w.app()
    w.fire()
    code, out = w.poll()
    assert code == 0 and "platform:update" not in out
