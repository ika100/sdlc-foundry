"""Alert notify delivery (spec 257): the poll's issue actions become messages, undelivered ones are retried for an hour.

`run()` takes the actions `alertissues.reconcile` did for one application and sends what they call for (design.md, "Which
action sends what"). The notify state of the application records which targets got a firing (so the resolved message goes
to the same ones) and what is still to be retried. No line holds an address, a recipient or a secret value."""
from __future__ import annotations

import datetime
from dataclasses import dataclass, field

import alertissues
import alertsend
import autoissue
from alertnotify import SEVERITIES, Target
from alertsend import Message

DROP_AFTER_POLLS = 4
DROP_AFTER = datetime.timedelta(minutes=60)
FIRING_VERBS = ("file", "reopen", "fired-again")
OLD_WORKFLOW = "ERROR: notify needs the current alerts workflow: run /platform:update"


@dataclass
class NotifyResult:
    lines: list[str]
    red: bool
    state: dict
    old_workflow: bool = False      # the old-workflow line was printed by this call


def _stamp(at: datetime.datetime) -> str:
    return at.astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _rank(severity: str) -> int:
    return SEVERITIES.index(severity) if severity in SEVERITIES else len(SEVERITIES)


def _parse(ts: object) -> datetime.datetime | None:
    return alertissues._parse(ts) if isinstance(ts, str) else None


class _Delivery:
    def __init__(self, *, app: str, targets: dict[str, list[Target]], state: dict, secrets: tuple[bool, dict[str, str]],
                 gitops_repo: str, now: datetime.datetime, dry_run: bool, left_out: frozenset[str]):
        self.app, self.gitops, self.now, self.dry = app, gitops_repo, now, dry_run
        self.workflow_ok, self.values = secrets
        self.left_out = left_out
        self.by_key = {t.key: t for ts in targets.values() for t in ts}
        self.targets = targets
        self.firing: dict[str, dict] = {k: dict(v) for k, v in (state.get("firing") or {}).items() if isinstance(v, dict)}
        self.pending: list[dict] = [dict(p) for p in (state.get("pending") or []) if isinstance(p, dict)]
        self.lines: list[str] = []
        self.red = False
        self.old_workflow = False
        self.blocked: set[str] = set()

    # ----- output
    def _say(self, text: str) -> None:
        self.lines.append(autoissue.scrub(text))

    def _error(self, text: str) -> None:
        line = autoissue.scrub(f"ERROR: {text}")
        if line not in self.lines:
            self.lines.append(line)
        self.red = True

    # ----- preflight
    def preflight(self, announce: bool) -> None:
        if not self.by_key:
            return
        if not self.workflow_ok:
            self.blocked = set(self.by_key)
            if announce:
                self.lines.append(OLD_WORKFLOW)
                self.old_workflow = True
            self.red = True
            return
        for key, t in sorted(self.by_key.items()):
            if self.values.get(t.secret):
                continue
            self.blocked.add(key)
            if t.secret in self.left_out:
                self._error(f"notify {t.env} {t.to}: secret {t.secret} does not reach the poll: at most 9 notify secrets per repo")
            else:
                self._error(f"notify {t.env} {t.to}: secret {t.secret} is not set (gh secret set {t.secret} -R {self.gitops})")

    # ----- one attempt
    def _try(self, t: Target, m: Message) -> bool:
        """True: delivered. Prints the error line of a failure the preflight did not already report."""
        if t.key in self.blocked:
            return False
        reason = alertsend.send(t.to, self.values[t.secret], m, t.address)
        if reason is None:
            return True
        reason = reason.replace("the secret is not", f"the secret {t.secret} is not")
        self._error(f"notify {t.env} {t.to}: {reason}")
        return False

    def _deliver(self, t: Target, m: Message) -> bool:
        if self.dry:
            self._say(f"would notify {t.env} {t.to}: {m.alert} {m.event}")
            return True
        if not self._try(t, m):
            self.pending.append({"target": t.key, "message": m.to_json(), "since": _stamp(self.now), "polls": 0})
            return False
        self._say(f"notified {t.env} {t.to}: {m.alert} {m.event}")
        return True

    # ----- pending
    def retry_pending(self) -> None:
        if self.dry:
            return
        keep: list[dict] = []
        for p in sorted(self.pending, key=lambda p: str(p.get("since") or "")):
            m = Message.from_json(p.get("message") or {})
            t = self.by_key.get(str(p.get("target")))
            key = str(p.get("target"))
            env, to = (key.split("/") + ["", ""])[:2]
            if t is not None and self._try(t, m):
                self._say(f"notified {t.env} {t.to}: {m.alert} {m.event} (retried)")
                rec = self.firing.get(m.signature)
                if m.event == "firing" and rec is not None and key not in rec.setdefault("delivered", []):
                    rec["delivered"].append(key)
                continue
            polls = int(p.get("polls") or 0) + 1
            since = _parse(p.get("since")) or self.now
            if t is None or polls >= DROP_AFTER_POLLS or self.now - since >= DROP_AFTER:
                self._say(f"notify {env} {to}: dropped {m.alert} {m.event}: undelivered for one hour")
                continue
            keep.append({**p, "polls": polls})
        self.pending = keep

    # ----- messages
    def _message(self, event: str, alert: alertissues.Alert, issue: str | None) -> Message:
        return Message(event=event, alert=alert.name, severity=alert.severity, system=self.app, environment=alert.environment,
                       component=alert.service, summary=autoissue.scrub(alert.summary.strip()), issue=issue,
                       signature=alert.signature, at=_stamp(self.now))

    def firing_message(self, action: alertissues.Action) -> None:
        alert = action.alert
        if alert is None or alert.environment == "*":
            return
        due = [t for t in self.targets.get(alert.environment, []) if _rank(alert.severity) <= _rank(t.severity)]
        if not due:
            return
        m = self._message("firing", alert, action.url)
        delivered = [t.key for t in due if self._deliver(t, m)]
        if not self.dry:
            self.firing[alert.signature] = {"message": m.to_json(), "started": _stamp(alert.started_at), "delivered": delivered}

    def resolved_message(self, action: alertissues.Action) -> None:
        rec = self.firing.get(action.signature)
        if rec is None:
            return
        first = Message.from_json(rec.get("message") or {})
        started = _parse(rec.get("started")) or self.now
        m = Message(**{**first.__dict__, "event": "resolved", "at": _stamp(self.now),
                       "issue": action.url or first.issue, "duration_s": max(0, int((self.now - started).total_seconds()))})
        for key in rec.get("delivered") or []:
            t = self.by_key.get(key)
            if t is not None:
                self._deliver(t, m)
        if not self.dry:
            del self.firing[action.signature]

    def cap_summary(self, actions: list[alertissues.Action]) -> None:
        deferred = [a.alert for a in actions if a.verb == "defer" and a.alert is not None]
        if not deferred:
            return
        url = next((a.url for a in actions if a.verb in ("file", "summary-comment") and a.alert is not None
                    and a.alert.name == alertissues.DEFERRED_NAME and a.url), None)
        sig = alertissues.Alert(app=self.app, name=alertissues.DEFERRED_NAME, severity="info", environment="*",
                                service=alertissues.META_SERVICE, repo=None, started_at=self.now, summary="", source="rule",
                                query="", series=[]).signature
        for env, ts in sorted(self.targets.items()):
            for t in ts:
                mine = [a for a in deferred if a.environment == env and _rank(a.severity) <= _rank(t.severity)]
                if not mine:
                    continue
                names = ", ".join(sorted({a.name for a in mine}))
                top = min((a.severity for a in mine), key=_rank)
                m = Message(event="firing", alert=alertissues.DEFERRED_NAME, severity=top, system=self.app, environment=env,
                            component=alertissues.META_SERVICE,
                            summary=autoissue.scrub(f"{len(mine)} new alerts wait for the next poll: {names}"), issue=url,
                            signature=sig, at=_stamp(self.now))
                self._deliver(t, m)

    def state(self) -> dict:
        out: dict = {}
        if self.firing:
            out["firing"] = self.firing
        if self.pending:
            out["pending"] = self.pending
        return out


def run(actions: list[alertissues.Action], *, app: str, targets: dict[str, list[Target]], state: dict,
        secrets: tuple[bool, dict[str, str]], gitops_repo: str, now: datetime.datetime, dry_run: bool,
        left_out: frozenset[str] = frozenset(), announce_old_workflow: bool = True) -> NotifyResult:
    """The lines to print, whether the run is red, and the new notify state of `app` (empty: nothing to keep).

    No targets and nothing recorded: no work at all (AC-257.8)."""
    state = state if isinstance(state, dict) else {}
    if not targets and not state:
        return NotifyResult([], False, state)
    d = _Delivery(app=app, targets=targets, state=state, secrets=secrets, gitops_repo=gitops_repo, now=now, dry_run=dry_run,
                  left_out=left_out)
    d.preflight(announce_old_workflow)
    d.retry_pending()
    for a in actions:
        if a.verb in FIRING_VERBS:
            d.firing_message(a)
        elif a.verb == "resolve":
            d.resolved_message(a)
    d.cap_summary(actions)
    return NotifyResult(d.lines, d.red, state if dry_run else d.state(), d.old_workflow)
