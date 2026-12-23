"""Spec 257 unit tests: the alert notify senders (payload shapes, one retry, no secret in a reason)."""
import json
import urllib.error

import pytest

import alertsend
from alertsend import Message

HTTPS = "https://hooks.example.test/services/T0/B0/fake-token"
SMTPS = "smtps://bot%40x:p%3Aw@smtp.example.test:2465?from=alerts@example.test"


def msg(**kw):
    base = dict(event="firing", alert="HighErrorRate", severity="warning", system="shop", environment="prod",
                component="shop-api", summary="5xx > 1/s <b>&", issue="https://github.com/a/b/issues/1",
                signature="alert:0123456789abcdef", at="2026-12-19T20:00:00Z")
    base.update(kw)
    return Message(**base)


class Net:
    def __init__(self, monkeypatch, answers=(), mail=()):
        self.posts, self.mails, self.sleeps = [], [], []
        self.answers, self.mail_answers = list(answers), list(mail)
        monkeypatch.setattr(alertsend, "http_post", self.post)
        monkeypatch.setattr(alertsend, "smtp_send", self.smtp)
        monkeypatch.setattr(alertsend, "_sleep", self.sleeps.append)

    def post(self, url, body, headers, timeout):
        self.posts.append((url, json.loads(body), headers, timeout))
        return self.answers.pop(0) if self.answers else (200, "")

    def smtp(self, url, message, timeout):
        self.mails.append((url, message, timeout))
        return self.mail_answers.pop(0) if self.mail_answers else None


def test_message_json_round_trip_and_duration_only_when_set():
    m = msg()
    assert "duration_s" not in m.to_json()
    r = msg(event="resolved", duration_s=3720)
    assert r.to_json()["duration_s"] == 3720 and Message.from_json(r.to_json()) == r
    assert Message.from_json(m.to_json()) == m


def test_webhook_body_is_the_fields():
    assert set(alertsend.webhook_body(msg())) == {"event", "alert", "severity", "system", "environment", "component",
                                                  "summary", "issue", "signature", "at"}


def test_slack_firing_text_escapes_and_links():
    text = alertsend.slack_body(msg())["text"]
    assert text == ("FIRING HighErrorRate (warning) in shop/prod/shop-api\n5xx &gt; 1/s &lt;b&gt;&amp;\n"
                    "<https://github.com/a/b/issues/1|issue>")


def test_slack_resolved_text_has_duration():
    text = alertsend.slack_body(msg(event="resolved", duration_s=3720))["text"]
    assert text == ("RESOLVED HighErrorRate (warning) in shop/prod/shop-api, fired for 1h 02m\n"
                    "<https://github.com/a/b/issues/1|issue>")


def test_teams_card_has_facts_and_issue_action_only_when_known():
    body = alertsend.teams_body(msg())
    card = body["attachments"][0]["content"]
    assert body["type"] == "message" and card["type"] == "AdaptiveCard" and card["version"] == "1.4"
    assert card["body"][0]["text"] == "FIRING HighErrorRate"
    assert [f["value"] for f in card["body"][1]["facts"]] == ["warning", "shop", "prod", "shop-api", "5xx > 1/s <b>&"]
    assert card["actions"][0]["url"] == "https://github.com/a/b/issues/1"
    resolved = alertsend.teams_body(msg(event="resolved", issue=None, duration_s=60))["attachments"][0]["content"]
    assert "actions" not in resolved and resolved["body"][1]["facts"][-1]["value"] == "0h 01m"


def test_email_message_headers_and_body():
    e = alertsend.email_message(msg(), "oncall@example.test", "alerts@example.test")
    assert e["To"] == "oncall@example.test" and e["From"] == "alerts@example.test"
    assert e["Subject"] == "[FIRING] HighErrorRate in shop/prod (warning)"
    assert "alert: HighErrorRate" in e.get_content() and "severity: warning" in e.get_content()


def test_email_sender_precedence():
    assert alertsend.email_sender(SMTPS) == "alerts@example.test"
    assert alertsend.email_sender("smtps://bot%40x:p@smtp.example.test") == "bot@x"
    assert alertsend.email_sender("smtps://bot:p@smtp.example.test") == "alert-poll@smtp.example.test"


def test_smtp_url_parts_are_decoded_with_default_port():
    assert alertsend._smtp_parts(SMTPS) == ("smtp.example.test", 2465, "bot@x", "p:w", "alerts@example.test")
    assert alertsend._smtp_parts("smtps://u:p@h")[1] == 465


@pytest.mark.parametrize("to", ["slack", "teams", "webhook"])
def test_http_targets_post_once_with_headers_and_timeout(monkeypatch, to):
    net = Net(monkeypatch)
    assert alertsend.send(to, HTTPS, msg()) is None
    ((url, _body, headers, timeout),) = net.posts
    assert url == HTTPS and headers["Content-Type"] == "application/json" and timeout == 10
    assert headers["User-Agent"] == "sdlc-foundry-alert-poll" and net.sleeps == []


def test_email_sends_through_smtp_to_the_address(monkeypatch):
    net = Net(monkeypatch)
    assert alertsend.send("email", SMTPS, msg(), "oncall@example.test") is None
    ((url, message, timeout),) = net.mails
    assert url == SMTPS and message["To"] == "oncall@example.test" and timeout == 10 and net.posts == []


def test_one_retry_after_two_seconds_then_success(monkeypatch):
    net = Net(monkeypatch, answers=[(500, "HTTP 500")])
    assert alertsend.send("slack", HTTPS, msg()) is None
    assert len(net.posts) == 2 and net.sleeps == [2]


def test_failure_after_the_retry_is_only_the_reason(monkeypatch):
    net = Net(monkeypatch, answers=[(503, "HTTP 503"), (503, "HTTP 503")])
    assert alertsend.send("teams", HTTPS, msg()) == "HTTP 503"
    assert len(net.posts) == 2


def test_email_failure_is_retried_once(monkeypatch):
    net = Net(monkeypatch, mail=["timeout", "timeout"])
    assert alertsend.send("email", SMTPS, msg(), "a@b.test") == "timeout"
    assert len(net.mails) == 2 and net.sleeps == [2]


def test_a_non_https_secret_is_refused_without_sending_or_leaking_it(monkeypatch):
    net = Net(monkeypatch)
    reason = alertsend.send("slack", "http://secret-host.example.test/x", msg())
    assert reason == "the secret is not an https:// URL" and "secret-host" not in reason
    assert alertsend.send("email", HTTPS, msg(), "a@b.test") == "the secret is not an smtps:// URL"
    assert alertsend.send("webhook", SMTPS, msg()) == "the secret is not an https:// URL"
    assert net.posts == [] and net.mails == [] and net.sleeps == []


def test_reasons_never_hold_the_url_host_user_or_password(monkeypatch):
    Net(monkeypatch, answers=[(0, "connection failed")] * 2, mail=["connection failed"] * 2)
    for reason in (alertsend.send("slack", HTTPS, msg()), alertsend.send("email", SMTPS, msg(), "a@b.test")):
        assert reason == "connection failed"
        for leak in ("example.test", "fake-token", "bot", "p:w"):
            assert leak not in reason


def test_a_status_without_a_reason_still_gives_one(monkeypatch):
    Net(monkeypatch, answers=[(302, ""), (302, "")])
    assert alertsend.send("slack", HTTPS, msg()) == "HTTP 302"


class _Resp:
    status = 204

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_http_post_maps_errors_to_plain_reasons(monkeypatch):
    def raising(exc):
        def f(req, timeout):
            raise exc
        return f

    cases = [(urllib.error.HTTPError(HTTPS, 418, "teapot", {}, None), (418, "HTTP 418")),
             (TimeoutError("host.example.test"), (0, "timeout")),
             (urllib.error.URLError(TimeoutError("x")), (0, "timeout")),
             (urllib.error.URLError("host.example.test refused"), (0, "connection failed")),
             (ValueError("host.example.test"), (0, "connection failed"))]
    for exc, want in cases:
        monkeypatch.setattr(alertsend.urllib.request, "urlopen", raising(exc))
        assert alertsend.http_post(HTTPS, b"{}", {}, 10) == want
    monkeypatch.setattr(alertsend.urllib.request, "urlopen", lambda req, timeout: _Resp())
    assert alertsend.http_post(HTTPS, b"{}", {}, 10) == (204, "")


def test_smtp_send_maps_errors_to_plain_reasons(monkeypatch):
    calls = []

    class Smtp:
        def __init__(self, host, port, timeout):
            calls.append((host, port, timeout))

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def login(self, user, password):
            calls.append((user, password))
            if mode == "auth":
                raise RuntimeError("bad password p:w")

        def send_message(self, message):
            if mode == "timeout":
                raise TimeoutError("smtp.example.test")

    monkeypatch.setattr(alertsend.smtplib, "SMTP_SSL", Smtp)
    m = alertsend.email_message(msg(), "a@b.test", "c@d.test")
    mode = "ok"
    assert alertsend.smtp_send(SMTPS, m, 10) is None and calls[:2] == [("smtp.example.test", 2465, 10), ("bot@x", "p:w")]
    mode = "timeout"
    assert alertsend.smtp_send(SMTPS, m, 10) == "timeout"
    mode = "auth"
    assert alertsend.smtp_send(SMTPS, m, 10) == "connection failed"
