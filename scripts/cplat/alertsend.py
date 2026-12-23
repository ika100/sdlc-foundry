"""Alert notify senders (spec 257): one message per target type, delivered with a 10 s timeout and one retry.

The secret is the target's URL. A failure reason is only `HTTP <code>`, `timeout`, `connection failed` or a scheme
reason; never exception text, because that can carry the host or the URL."""
from __future__ import annotations

import json
import smtplib
import socket
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import asdict, dataclass
from email.message import EmailMessage

TIMEOUT = 10
RETRY_AFTER = 2
USER_AGENT = "sdlc-foundry-alert-poll"
_TEAMS_SCHEMA = "http://adaptivecards.io/schemas/adaptive-card.json"


@dataclass
class Message:
    event: str                    # "firing" | "resolved"
    alert: str
    severity: str
    system: str
    environment: str
    component: str
    summary: str
    issue: str | None
    signature: str
    at: str
    duration_s: int | None = None

    def to_json(self) -> dict:
        d = asdict(self)
        if d["duration_s"] is None:
            del d["duration_s"]
        return d

    @classmethod
    def from_json(cls, d: dict) -> Message:
        fields = {k: d.get(k) for k in cls.__dataclass_fields__ if k in d}
        return cls(**fields)


def duration_text(seconds: int | None) -> str:
    minutes = max(0, int(seconds or 0)) // 60
    return f"{minutes // 60}h {minutes % 60:02d}m"


def webhook_body(m: Message) -> dict:
    return m.to_json()


def _slack_escape(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def slack_body(m: Message) -> dict:
    where = f"{_slack_escape(m.system)}/{_slack_escape(m.environment)}/{_slack_escape(m.component)}"
    head = f"{_slack_escape(m.alert)} ({_slack_escape(m.severity)}) in {where}"
    link = f"\n<{m.issue}|issue>" if m.issue else ""
    if m.event == "resolved":
        text = f"RESOLVED {head}, fired for {duration_text(m.duration_s)}{link}"
    else:
        text = f"FIRING {head}\n{_slack_escape(m.summary)}{link}"
    return {"text": text}


def teams_body(m: Message) -> dict:
    last = ("fired for", duration_text(m.duration_s)) if m.event == "resolved" else ("summary", m.summary)
    facts = [{"title": k, "value": v} for k, v in
             (("severity", m.severity), ("system", m.system), ("environment", m.environment),
              ("component", m.component), last)]
    content: dict = {
        "$schema": _TEAMS_SCHEMA, "type": "AdaptiveCard", "version": "1.4",
        "body": [{"type": "TextBlock", "weight": "Bolder", "text": f"{m.event.upper()} {m.alert}"},
                 {"type": "FactSet", "facts": facts}],
    }
    if m.issue:
        content["actions"] = [{"type": "Action.OpenUrl", "title": "Issue", "url": m.issue}]
    return {"type": "message",
            "attachments": [{"contentType": "application/vnd.microsoft.card.adaptive", "content": content}]}


def _smtp_parts(url: str) -> tuple[str, int, str | None, str | None, str | None]:
    p = urllib.parse.urlsplit(url)
    user = urllib.parse.unquote(p.username) if p.username else None
    password = urllib.parse.unquote(p.password) if p.password else None
    sender = (urllib.parse.parse_qs(p.query).get("from") or [None])[0]
    return p.hostname or "", p.port or 465, user, password, sender


def email_message(m: Message, to: str, sender: str) -> EmailMessage:
    msg = EmailMessage()
    msg["To"] = to
    msg["From"] = sender
    msg["Subject"] = f"[{m.event.upper()}] {m.alert} in {m.system}/{m.environment} ({m.severity})"
    msg.set_content("\n".join(f"{k}: {v}" for k, v in m.to_json().items()))
    return msg


def email_sender(url: str) -> str:
    host, _port, user, _pw, sender = _smtp_parts(url)
    if sender:
        return sender
    if user and "@" in user:
        return user
    return f"alert-poll@{host}"


def http_post(url: str, body: bytes, headers: dict[str, str], timeout: float) -> tuple[int, str]:
    """POST; (status, "") or (0, reason). Never raises, and no reason holds the URL."""
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:      # noqa: S310  # the scheme is checked in send()
            return resp.status, ""
    except urllib.error.HTTPError as e:
        return e.code, f"HTTP {e.code}"
    except (TimeoutError, socket.timeout):
        return 0, "timeout"
    except urllib.error.URLError as e:
        return (0, "timeout") if isinstance(e.reason, (TimeoutError, socket.timeout)) else (0, "connection failed")
    except Exception:  # noqa: BLE001  # the reason must not carry exception text
        return 0, "connection failed"


def smtp_send(url: str, msg: EmailMessage, timeout: float) -> str | None:
    """None on success, else a reason. Never raises, and no reason holds the URL."""
    host, port, user, password, _sender = _smtp_parts(url)
    try:
        with smtplib.SMTP_SSL(host, port, timeout=timeout) as smtp:
            if user:
                smtp.login(user, password or "")
            smtp.send_message(msg)
        return None
    except (TimeoutError, socket.timeout):
        return "timeout"
    except Exception:  # noqa: BLE001
        return "connection failed"


def _sleep(seconds: float) -> None:
    time.sleep(seconds)


def _once(to: str, secret: str, m: Message, address: str | None) -> str | None:
    if to == "email":
        msg = email_message(m, address or "", email_sender(secret))
        return smtp_send(secret, msg, TIMEOUT)
    body = {"slack": slack_body, "teams": teams_body}.get(to, webhook_body)(m)
    headers = {"Content-Type": "application/json", "User-Agent": USER_AGENT}
    status, reason = http_post(secret, json.dumps(body).encode(), headers, TIMEOUT)
    if 200 <= status < 300:
        return None
    return reason or (f"HTTP {status}" if status else "connection failed")


def send(to: str, secret: str, m: Message, address: str | None = None) -> str | None:
    """Deliver `m`; None on success, else the reason (retried once after 2 s). Never holds the secret."""
    scheme = "smtps://" if to == "email" else "https://"
    if not secret.startswith(scheme):
        return f"the secret is not an {scheme} URL"
    reason = _once(to, secret, m, address)
    if reason is None:
        return None
    _sleep(RETRY_AFTER)
    return _once(to, secret, m, address)
