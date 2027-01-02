"""`cplat notify [--once | --loop] [--repo-dir DIR]`: the notifier of a system (spec 122, AC-122.2, AC-122.23 - AC-122.26).

It turns events (needs items, open alert/smoke/retro issues, runs newly done) into one notification per `instant` channel,
resolves them everywhere when the event leaves its source, holds them during quiet hours and sends the digest.
State: `${XDG_STATE_HOME:-~/.local/state}/sdlc-foundry/notify/<system>.json`. Traffic goes only to `gh`, the configured Slack
webhooks and the configured SMTP host. The clock, `gh`, HTTP, SMTP and the desktop are module-level functions the tests replace.
"""
from __future__ import annotations

import argparse
import datetime as dt
import fcntl
import hashlib
import json
import os
import re
import shutil
import smtplib
import subprocess
import sys
import time
import urllib.request
from email.message import EmailMessage
from pathlib import Path

import notify_config
from core import PlatformError, run

INTERVAL = 60
DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
REVIEW_REQUEST = ("approve", "answer")           # GitHub already asks for a review
ASSIGN = ("alert", "smoke", "retro", "signal")           # GitHub: assign the user to the existing issue
ISSUE_LABELS = {"alert": "alert", "smoke-failure": "smoke", "signal": "signal"}
HELD = "held"
NOTIFIER_KINDS = ("approve", "answer", "escalation", "promote", "review")      # the needs kinds the system's notifier sends
STALE_AFTER = dt.timedelta(hours=72)    # an escalation not sent by then is not news any more (#355)
FINISHED = ("done", "superseded")       # spec statuses after which an escalation of the spec is stale (#355)


# ---------------- replaceable seams ----------------

def now() -> dt.datetime:
    """The local wall clock (tests replace this)."""
    return dt.datetime.now()


def gh(args: list[str]) -> str:
    """`gh` wrapper (tests replace this)."""
    return run(["gh", *args]).stdout


def http_post(url: str, payload: dict) -> None:
    """POST JSON to a Slack webhook (tests replace this)."""
    req = urllib.request.Request(url, data=json.dumps(payload).encode(), headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=15) as resp:  # noqa: S310 - the URL is the user's own webhook
        resp.read()


def send_mail(cfg: notify_config.Config, subject: str, body: str) -> None:
    """Send one e-mail over SMTP with STARTTLS (tests replace this)."""
    mail = cfg.email
    msg = EmailMessage()
    msg["Subject"], msg["From"], msg["To"] = subject, mail["from"], mail["to"]
    msg.set_content(body)
    with smtplib.SMTP(mail["host"], int(mail.get("port") or 587), timeout=20) as smtp:
        if mail.get("starttls", True):
            smtp.starttls()
        password = notify_config.secret("CPLAT_SMTP_PASSWORD", notify_config.smtp_account(mail))
        if mail.get("user") and password:
            smtp.login(mail["user"], password)
        smtp.send_message(msg)


def desktop_send(title: str, text: str) -> str:
    """Show a desktop notification; the returned reference is what `desktop_withdraw` needs (tests replace this)."""
    if sys.platform == "darwin" and shutil.which("osascript"):
        script = "on run argv\ndisplay notification (item 2 of argv) with title (item 1 of argv)\nend run"
        subprocess.run(["osascript", "-e", script, title, text], check=False, capture_output=True, timeout=10)  # noqa: S603, S607
        return ""
    if shutil.which("notify-send"):
        p = subprocess.run(["notify-send", "-p", title, text], check=False, capture_output=True, text=True, timeout=10)  # noqa: S603, S607
        return p.stdout.strip()
    return ""


def desktop_withdraw(ref: str) -> None:
    """Withdraw a desktop notification where the OS allows it (Linux only; macOS cannot) (tests replace this)."""
    if not ref or not sys.platform.startswith("linux") or not shutil.which("gdbus"):
        return
    subprocess.run(["gdbus", "call", "--session", "--dest", "org.freedesktop.Notifications",  # noqa: S603, S607
                    "--object-path", "/org/freedesktop/Notifications", "--method", "org.freedesktop.Notifications.CloseNotification",
                    ref], check=False, capture_output=True, timeout=10)


# ---------------- collecting ----------------

def _label_names(issue: dict) -> set[str]:
    return {(x.get("name") if isinstance(x, dict) else x) for x in issue.get("labels") or []}


def _done_on_its_own(windows: dict[str, str] | None = None) -> list[dict]:
    """Engine audit events nobody undid yet and still inside their environment's `undoWindow` (default 24 h).

    `windows` maps an environment to its effective `undoWindow`; empty when the store cannot be read.
    """
    import audit
    import autonomy
    import runs
    try:
        spans = {env: autonomy.parse_duration(w) for env, w in (windows or {}).items()}
        default = autonomy.parse_duration(autonomy.DEFAULTS["undoWindow"])
        widest = max([default, *spans.values()])
        hours = max(24, -(-int(widest.total_seconds()) // 3600))
        events = audit.read(-(-hours // 24))
        undone = {e.get("undoes") for e in events if e.get("undoes")}
        now_ = runs.utcnow()
        out = []
        for e in audit.done_on_its_own(events, now_, hours):
            at = audit._ts(e.get("at"))
            span = spans.get(e.get("environment"), default)
            if e.get("event_id") not in undone and at is not None and now_ - at <= span:
                out.append(e)
        return out
    except Exception:  # noqa: BLE001
        return []


def collect(repo_dir: Path) -> dict:
    """{"needs", "runs", "issues", "shipped", "issues_failed"} read from the system's sources (tests replace this)."""
    import model
    import needs
    import runlist
    needs_doc = needs.collect(Path(repo_dir))
    try:
        rows = runlist.collect(30)["runs"]
    except Exception:  # noqa: BLE001
        rows = []
    runs_doc = {"schema": 1, "runs": rows}
    m = model.load_dir(needs.find_system(Path(repo_dir), None))
    _, repos = needs._repos(Path(repo_dir), m)
    issues: list[dict] = []
    failed = False
    from autoissue import DEFAULT_REPO
    for slug, labels in [(r, list(ISSUE_LABELS)) for r in repos] + [(DEFAULT_REPO, ["retro"])]:
        for label in labels:
            try:
                found = json.loads(gh(["issue", "list", "-R", slug, "--state", "open", "--label", label,
                                       "--json", "number,title,labels,createdAt"]) or "[]")
            except Exception:  # noqa: BLE001
                failed = True
                continue
            issues += [{**i, "repo": slug} for i in found]
    windows = {e.name: str((e.autonomy or {}).get("undoWindow")) for e in m.environments if (e.autonomy or {}).get("undoWindow")}
    return_audit = _done_on_its_own(windows)
    shipped = [{"what": f"{r.get('spec') or r['run_id']} shipped", "at": r.get("ended_at")} for r in rows if r.get("phase") == "done"]
    return {"needs": needs_doc, "runs": runs_doc, "issues": issues, "shipped": shipped, "audit": return_audit,
            "issues_failed": failed}


def events_of(doc: dict, kinds: tuple[str, ...] = NOTIFIER_KINDS) -> dict[str, dict]:
    """key -> event: `event`, `title`, `text`, `repo`, `number`, `prod`, `spec`; needs items of `kinds` only."""
    out: dict[str, dict] = {}
    for it in (doc.get("needs") or {}).get("items") or []:
        if it.get("kind") not in kinds:
            continue
        obj = it.get("object") or {}
        if it["kind"] in ("triage", "budget", "stuck", "hold"):
            what = (f"#{obj['issue']}" if obj.get("issue") else "") or obj.get("run_id") or obj.get("spec") or ""
            out[it["id"]] = {"event": it["kind"], "title": f"{it['kind']}: {what}".rstrip(": ") if what else it["kind"],
                             "text": it.get("reason") or "", "repo": obj.get("repo") or it.get("cwd_repo"), "number": None,
                             "prod": False, "spec": what, "stage": it.get("stage") or "", "since": it.get("since") or ""}
            continue
        if it["kind"] in ("idle", "slow", "reminder", "drained"):
            text = it.get("detail") or it.get("reason") or ""
            if it["kind"] == "reminder" and it.get("command"):
                text = f"{text}\n{it['command']}"
            out[it["id"]] = {"event": it["kind"], "title": it.get("reason") or it["kind"], "text": text,
                             "repo": obj.get("repo") or it.get("cwd_repo"), "number": None, "prod": False,
                             "spec": obj.get("spec") or obj.get("run_id") or "", "stage": it.get("stage") or "",
                             "since": it.get("since") or ""}
            continue
        if it["kind"] == "review":
            out[it["id"]] = {"event": "review", "title": f"review: {obj.get('repo')}#{obj.get('pr')}", "text": it.get("reason") or "",
                             "repo": obj.get("repo"), "number": obj.get("pr"), "prod": False, "spec": ""}
            continue
        what = obj.get("spec") or obj.get("version") or obj.get("run_id") or ""
        out[it["id"]] = {"event": it["kind"], "title": f"{it['kind']}: {what}", "text": it.get("reason") or "",
                         "repo": obj.get("repo") or it.get("cwd_repo"), "number": None, "prod": False, "spec": what,
                         "stage": it.get("stage") or "", "since": it.get("since") or "",
                         "shape": obj.get("shape") if it["kind"] == "escalation" else None}
    for i in doc.get("issues") or []:
        names = _label_names(i)
        event = next((ev for label, ev in {**ISSUE_LABELS, "retro": "retro"}.items() if label in names), None)
        if event is None or (event == "signal" and "triage" not in names):      # a routed signal issue leaves the event
            continue
        key = f"{event}:{i['repo']}#{i['number']}"
        out[key] = {"event": event, "title": f"{event}: {i.get('title') or ''}".strip(), "text": f"{i['repo']}#{i['number']}",
                    "repo": i["repo"], "number": i["number"], "prod": "env:prod" in names, "spec": i.get("title") or ""}
    for e in doc.get("audit") or []:
        obj = e.get("object") or {}
        what = f"{e.get('kind')} by {(e.get('actor') or {}).get('name') or 'engine'} in {e.get('environment')}"
        ref = f"{obj.get('repo')}#{obj.get('number')}" if obj.get("repo") and obj.get("number") else ""
        out[f"done-on-its-own:{e['event_id']}"] = {"event": "done-on-its-own", "title": f"done on its own: {what}",
                                                    "text": f"{what} {ref} at {e.get('at')}".strip(), "repo": obj.get("repo"),
                                                    "number": None, "prod": False, "spec": what}
    for r in (doc.get("runs") or {}).get("runs") or []:
        if r.get("phase") == "done":
            what = r.get("spec") or r["run_id"]
            out[f"run-done:{r['run_id']}"] = {"event": "run-done", "title": f"run done: {what}", "text": r.get("outcome") or "",
                                              "repo": r.get("repo"), "number": None, "prod": False, "spec": what}
    return out


# ---------------- state ----------------

def state_path(system: str) -> Path:
    base = os.environ.get("XDG_STATE_HOME") or str(Path.home() / ".local" / "state")
    return Path(base) / "sdlc-foundry" / "notify" / f"{system}.json"


def load_state(path: Path) -> dict | None:
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def save_state(path: Path, state: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, indent=2))
    tmp.replace(path)


def _iso(when: dt.datetime) -> str:
    return when.isoformat(timespec="seconds")


def _parse(text: str | None) -> dt.datetime | None:
    if not text:
        return None
    try:
        when = dt.datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    return when.astimezone().replace(tzinfo=None) if when.tzinfo else when


# ---------------- quiet hours and digest timing ----------------

def in_quiet_hours(cfg: notify_config.Config, when: dt.datetime) -> bool:
    if not cfg.quiet_hours:
        return False
    start, end = (dt.time.fromisoformat(p) for p in cfg.quiet_hours.split("-"))
    t = when.time()
    return start <= t < end if start <= end else (t >= start or t < end)


def digest_due(cfg: notify_config.Config, state: dict, when: dt.datetime, *, every_day: bool = False) -> bool:
    """Due at `digest.at` on the configured days, or on every day with `every_day`, once per day."""
    if (not every_day and DAYS[when.weekday()] not in cfg.digest["days"]) or when.time() < dt.time.fromisoformat(cfg.digest["at"]):
        return False
    last = _parse(state.get("last_digest"))
    return last is None or last.date() < when.date()


# ---------------- channels ----------------

def _signature_key(key: str, ev: dict) -> str:
    """What an event is signed by: an escalation by repo, spec, stage and its message without the volatile parts (run ids,
    times, counts, shas, durations), so identical escalations of different runs collapse (#355); other events by their key."""
    if ev.get("event") != "escalation":
        return key
    import autoissue
    return "\n".join(["escalation", str(ev.get("repo") or ""), str(ev.get("spec") or ""), str(ev.get("stage") or ""),
                      autoissue.normalise(str(ev.get("text") or ""))])


def _signature(key: str) -> str:
    return "Signature: notify:" + hashlib.sha256(key.encode()).hexdigest()[:16]


def _open_notify_issues(repo: str, cache: dict) -> dict[str, str]:
    """Signature line -> url of the open `notify` issues of a repo, read once per pass; empty when `gh` fails (#355)."""
    cache = cache.setdefault("issues", {})
    if repo not in cache:
        found: dict[str, str] = {}
        try:
            issues = json.loads(gh(["issue", "list", "-R", repo, "--state", "open", "--label", "notify", "--limit", "200",
                                    "--json", "url,body"]) or "[]")
        except Exception:  # noqa: BLE001
            issues = []
        for i in issues if isinstance(issues, list) else []:
            m = re.search(r"^Signature: notify:[0-9a-f]{16}$", str(i.get("body") or ""), re.M)
            if m and i.get("url"):
                found.setdefault(m.group(0), i["url"])
        cache[repo] = found
    return cache[repo]


def _send_github(key: str, ev: dict, cache: dict | None = None) -> str | None:
    """Returns the reference to resolve later, or None when there is nothing to send."""
    if ev["event"] in REVIEW_REQUEST:
        return "review-request"
    if ev["event"] == "review":
        if ev["number"] is None or not ev["repo"]:
            return None
        gh(["pr", "edit", str(ev["number"]), "-R", ev["repo"], "--add-reviewer", "@me"])
        return f"review:{ev['repo']}#{ev['number']}"
    if ev["event"] in ASSIGN:
        if ev["number"] is None:
            return None
        gh(["issue", "edit", str(ev["number"]), "-R", ev["repo"], "--add-assignee", "@me"])
        return f"assign:{ev['repo']}#{ev['number']}"
    if not ev["repo"]:
        return None
    try:
        gh(["api", f"repos/{ev['repo']}/labels", "-f", "name=notify"])
    except PlatformError:
        pass                                        # exists already
    sig = _signature(_signature_key(key, ev))
    existing = _open_notify_issues(ev["repo"], cache if cache is not None else {})
    if sig in existing:
        return existing[sig]                        # the same escalation is open already (#355)
    body = f"{ev['text']}\n\n{sig}\n"
    url = gh(["issue", "create", "-R", ev["repo"], "--title", ev["title"], "--body", body, "--label", "notify",
              "--assignee", "@me"]).strip().splitlines()[-1]
    existing[sig] = url
    return url


def _slack(cfg: notify_config.Config, text: str) -> bool:
    sent = False
    for ch in cfg.slack_channels:
        url = notify_config.secret(notify_config.slack_env_name(ch), notify_config.slack_account(ch))
        if url:
            http_post(url, {"text": text})
            sent = True
    return sent


def _deliver(cfg: notify_config.Config, channel: str, key: str, ev: dict, cache: dict | None = None) -> str | None:
    if channel == "github":
        return _send_github(key, ev, cache)
    if channel == "slack":
        return "slack" if _slack(cfg, f"*{ev['title']}*\n{ev['text']}") else None
    if channel == "email":
        if not (cfg.email.get("host") and cfg.email.get("to") and cfg.email.get("from")):
            return None
        send_mail(cfg, f"[sdlc-foundry] {ev['title']}", f"{ev['title']}\n\n{ev['text']}\n")
        return "email"
    return desktop_send(ev["title"], ev["text"]) or "desktop"


def _log(msg: str) -> None:
    print(json.dumps({"level": "warning", "component": "notify", "message": msg}), file=sys.stderr)


def _resolve(rec: dict, when: dt.datetime) -> None:
    for channel, sent in (rec.get("sent") or {}).items():
        ref = sent.get("ref") or ""
        try:
            if channel == "github" and ref.startswith("http"):
                gh(["issue", "close", ref])
            elif channel == "github" and ref.startswith("assign:"):
                repo, number = ref[len("assign:"):].rsplit("#", 1)
                gh(["issue", "edit", number, "-R", repo, "--remove-assignee", "@me"])
            elif channel == "desktop" and ref != HELD:
                desktop_withdraw("" if ref == "desktop" else ref)
        except Exception as e:  # noqa: BLE001
            _log(f"could not resolve {channel} notification {ref}: {e}")
    rec["resolved_at"] = _iso(when)


# ---------------- stale escalations (#355) ----------------

def _spec_status(repo: str, spec: str, cache: dict) -> str | None:
    """The status in `main`'s docs/specs/<spec>/spec.md, read once per pass; None when it cannot be read."""
    cache = cache.setdefault("specs", {})
    if (repo, spec) not in cache:
        status = None
        try:
            text = gh(["api", f"repos/{repo}/contents/docs/specs/{spec}/spec.md", "-H", "Accept: application/vnd.github.raw"])
            m = re.search(r"^status:\s*([\w-]+)", text.split("\n---", 1)[0], re.M) if text.lstrip().startswith("---") else None
            status = m.group(1) if m else None
        except Exception:  # noqa: BLE001
            pass
        cache[(repo, spec)] = status
    return cache[(repo, spec)]


def _why_dropped(ev: dict, doc: dict, when: dt.datetime, cache: dict) -> str | None:
    """`stale`, `finished` or None: an escalation that was not sent yet is dropped when it is older than STALE_AFTER, when a
    run of its spec finished after it, or when its spec is done in its repo. A notifier started late (the system's
    first start, a new state file) would otherwise post every escalation of the last 30 days at once (#355)."""
    if ev.get("event") != "escalation":
        return None
    since = _parse(ev.get("since"))
    if since is not None and when - since > STALE_AFTER:
        return "stale"
    repo, spec = ev.get("repo"), ev.get("spec")
    if not (repo and spec):
        return None
    for r in (doc.get("runs") or {}).get("runs") or []:
        ended = _parse(r.get("ended_at") or r.get("started_at"))
        if (r.get("phase") == "done" and r.get("repo") == repo and r.get("spec") == spec
                and (since is None or ended is None or ended >= since)):
            return "finished"
    return "finished" if _spec_status(repo, spec, cache) in FINISHED else None


# ---------------- digest ----------------

def _digest_lines(cfg: notify_config.Config, state: dict, channel: str, doc: dict, last: dt.datetime | None) -> list[str] | None:
    """Sections of the digest for one channel, or None when the channel takes part in no digest."""
    open_, done = [], []
    takes_part = any(cells[channel] == "digest" for cells in cfg.events.values())
    for key, rec in state["events"].items():
        value = cfg.events.get(rec.get("event"), {}).get(channel, "off")
        sent = (rec.get("sent") or {}).get(channel)
        held = bool(sent and sent.get("ref") == HELD)
        if held:
            takes_part = True
        if value != "digest" and not held and not sent:
            continue
        if rec.get("resolved_at"):
            when = _parse(rec["resolved_at"])
            if last is None or (when and when > last):
                done.append(rec.get("title") or key)
        elif value == "digest" or held:
            open_.append(rec.get("title") or key)
    if not takes_part:
        return None
    shipped = [s["what"] for s in doc.get("shipped") or [] if not (last and _parse(s.get("at")) and _parse(s.get("at")) <= last)]
    lines: list[str] = []
    for head, items in (("Open", open_), ("Done", done), ("Shipped", shipped)):
        if items:
            lines += [f"{head}:", *[f"- {i}" for i in items]]
    return lines or None


def _send_digest(cfg: notify_config.Config, state: dict, doc: dict, when: dt.datetime) -> None:
    last = _parse(state.get("last_digest"))
    sent = False
    for channel in ("slack", "email"):
        lines = _digest_lines(cfg, state, channel, doc, last)
        if not lines:
            continue
        text = "\n".join(lines)
        try:
            if channel == "slack":
                sent = _slack(cfg, f"*Digest*\n{text}") or sent
            elif cfg.email.get("host") and cfg.email.get("to") and cfg.email.get("from"):
                send_mail(cfg, "[sdlc-foundry] digest", text + "\n")
                sent = True
        except Exception as e:  # noqa: BLE001
            _log(f"digest on {channel} failed: {e}")
    if sent:
        state["last_digest"] = _iso(when)


# ---------------- the loop body ----------------

def run_once(repo_dir: Path) -> None:
    """One pass: detect events, send instant notifications, resolve gone events, send the digest when due."""
    cfg = notify_config.load()
    doc = collect(Path(repo_dir))
    process(cfg, doc, state_path((doc.get("needs") or {}).get("system") or "system"), kinds=NOTIFIER_KINDS,
            digest=_send_digest, every_day=False)


def process(cfg: notify_config.Config, doc: dict, path: Path, *, kinds: tuple[str, ...] = NOTIFIER_KINDS, digest=None,
            every_day: bool | None = None, scope: str | None = None, defer: tuple[str, ...] = ()) -> dict[str, dict]:
    """One pass over `doc` with the state at `path`: instant notifications for new events (needs items of `kinds`), quiet
    hours, resolving gone events, and `digest(cfg, state, doc, when)` when due and not quiet. `every_day` defaults to
    true when a custom `digest` is given only (the dispatcher's digest is daily, the system's notifier follows `digest.days`).

    `scope` limits the pass to the events and state records whose key starts with it, and skips the digest (spec 264).
    The result maps each handled key to what happened per channel: `sent`, `already`, `quiet`, `failed` ({channel: error})
    and `unconfigured`. A failed channel stays unsent, so a later pass retries it. The whole pass holds a file lock on
    `path` with the suffix `.lock`, so two passes never send one event twice. In quiet hours an instant cell of an event in
    `defer` records nothing and is reported under `quiet`, so the first pass after the window sends it; others are held."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path.with_suffix(".lock"), "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            return _process(cfg, doc, path, kinds, digest, every_day, scope, defer)
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)


def _close_reminder_issues(state: dict) -> None:
    """Close, once, the GitHub issues the dispatcher opened for reminders before they left GitHub (spec 271, ADR-192).

    A failed close is logged and the record stays, so the next pass retries.
    """
    for key, rec in state["events"].items():
        if rec.get("event") != "reminder":
            continue
        ref = ((rec.get("sent") or {}).get("github") or {}).get("ref")
        if not (isinstance(ref, str) and ref.startswith("http")):
            continue
        try:
            gh(["issue", "close", ref])
        except Exception as e:      # noqa: BLE001 - any failure leaves the record for the next pass
            _log(f"cannot close reminder issue {ref} ({key}): {e}")
            continue
        del rec["sent"]["github"]
        rec["github_closed"] = True


def _process(cfg: notify_config.Config, doc: dict, path: Path, kinds: tuple[str, ...], digest, every_day: bool | None,
             scope: str | None, defer: tuple[str, ...] = ()) -> dict[str, dict]:
    when = now()
    state = load_state(path)
    fresh = state is None
    state = state or {"events": {}, "last_digest": None}
    state.setdefault("events", {})
    _close_reminder_issues(state)
    current = events_of(doc, kinds)
    if scope is not None:
        current = {k: ev for k, ev in current.items() if k.startswith(scope)}
    outcomes: dict[str, dict] = {}
    hidden = {k for u in (doc.get("needs") or {}).get("unavailable") or [] for k in u.get("kinds") or []}
    quiet = in_quiet_hours(cfg, when)
    cache: dict = {}
    dropped = {"stale": 0, "finished": 0, "duplicate": 0}
    signed = {rec["signature"]: k for k, rec in state["events"].items()
              if rec.get("signature") and rec.get("sent") and not rec.get("resolved_at")}
    for key, ev in current.items():
        rec = state["events"].get(key)
        if rec is None:
            rec = state["events"][key] = {"first_seen": _iso(when), "sent": {}, "resolved_at": None,
                                          "event": ev["event"], "title": ev["title"]}
            if fresh and ev["event"] == "run-done":
                rec["resolved_at"] = _iso(when)     # baseline: runs finished before the notifier started are not news
        if rec.get("dropped"):
            continue                                # never sent, and it stays that way (#355)
        if rec.get("resolved_at") and key in current and ev["event"] != "run-done":
            rec["resolved_at"] = None               # came back
        if rec.get("resolved_at"):
            continue
        if ev["event"] == "escalation" and not rec["sent"]:
            sig = rec["signature"] = _signature(_signature_key(key, ev))
            why = _why_dropped(ev, doc, when, cache) or ("duplicate" if signed.get(sig, key) != key else None)
            if why:
                rec["dropped"], rec["resolved_at"] = why, _iso(when)
                dropped[why] += 1
                continue
            signed[sig] = key
        out = outcomes[key] = {"sent": [], "already": [], "quiet": [], "failed": {}, "unconfigured": []}
        for channel, value in notify_config.cells_for(cfg, ev["event"], ev.get("shape")).items():
            if value != "instant":
                continue
            if channel in rec["sent"]:
                out["quiet" if rec["sent"][channel].get("ref") == HELD else "already"].append(channel)
                continue
            if quiet and ev["event"] in defer:
                out["quiet"].append(channel)
                continue
            if quiet and not (ev["event"] in ("alert", "signal") and ev["prod"]):
                rec["sent"][channel] = {"at": _iso(when), "ref": HELD}
                out["quiet"].append(channel)
                continue
            try:
                ref = _deliver(cfg, channel, key, ev, cache)
            except Exception as e:  # noqa: BLE001
                _log(f"{channel} notification for {key} failed: {e}")
                text = str(e).strip()
                out["failed"][channel] = text.splitlines()[0] if text else type(e).__name__
                continue
            if ref is not None:
                rec["sent"][channel] = {"at": _iso(when), "ref": ref}
                out["sent"].append(channel)
            else:
                out["unconfigured"].append(channel)
    for key, rec in state["events"].items():
        if scope is not None and not key.startswith(scope):
            continue
        if key in current or rec.get("resolved_at") or rec.get("event") in hidden:
            continue
        if rec.get("event") in ("alert", "smoke", "retro", "signal") and doc.get("issues_failed"):
            continue
        _resolve(rec, when)
    if any(dropped.values()):
        print(json.dumps({"level": "info", "component": "notify", "dropped": dropped,
                          "message": f"dropped {sum(dropped.values())} escalations not sent yet: {dropped['stale']} older than "
                                     f"{int(STALE_AFTER.total_seconds() // 3600)} h, {dropped['finished']} of finished specs, "
                                     f"{dropped['duplicate']} duplicates"}), file=sys.stderr)
    daily = (digest is not None) if every_day is None else every_day
    if digest is not None and scope is None and not quiet and digest_due(cfg, state, when, every_day=daily):
        digest(cfg, state, doc, when)
    save_state(path, state)
    return outcomes


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="cplat notify", description="Send notifications and digests for a system (spec 122).")
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--once", action="store_true", help="one pass, then exit (default)")
    mode.add_argument("--loop", action="store_true", help=f"repeat every {INTERVAL} seconds")
    p.add_argument("--repo-dir", default=".", metavar="DIR", help="a system repo clone (default .)")
    return p


def main(argv: list[str]) -> int:
    try:
        ns = build_parser().parse_args(argv)
    except SystemExit as e:
        return 1 if e.code else 0
    repo = Path(ns.repo_dir)
    if not ns.loop:
        run_once(repo)
        return 0
    while True:
        try:
            run_once(repo)
        except (PlatformError, OSError, ValueError, re.error) as e:
            _log(str(e))
        time.sleep(INTERVAL)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
