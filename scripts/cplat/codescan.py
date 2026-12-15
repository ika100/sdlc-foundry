"""Spec 241: code-scanning alerts of a PR: recognise the check, read the open alerts, dismiss, reopen, and show them.

Every GitHub call is `ship.gh(args, cwd=repo, check=False)` (imported inside the functions: ship imports this module, and
tests replace `ship.gh`). A failed call leaves its stderr in `ship.GH_ERRORS[" ".join(args[:2])]`; `HTTP 403` or `HTTP 404`
there is a denial (AC-241.2), any other failure a `PlatformError`, never a denial and never a dismissal.
"""
from __future__ import annotations

import dataclasses
import json
import re
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote

import core
from core import PlatformError

REASONS = ("false positive", "used in tests")
COMMENT_MAX = 280
LINE_CAP = 20
RANK = ("critical", "high", "medium", "low", "error", "warning", "note")
TITLE_PREFIX = "Code scanning results / "
ALERT_TRIES = 6        # #1493: GitHub lists a new analysis's alerts by PR some time after its check turned red
ALERT_POLL = 30.0      # seconds between those reads
BASE = "main"


@dataclass(frozen=True)
class Alert:
    number: int
    url: str
    rule: str
    severity: str
    path: str
    line: int
    message: str
    tool: str
    classes: tuple[str, ...]
    on_main: bool | None = None     # #1493: the same rule+path is open on main too (None: not known)

    def key(self) -> str:
        return f"{self.rule}|{self.path}"

    def line_text(self) -> str:
        where = f" (open on {BASE} too)" if self.on_main else ""
        return f"alert #{self.number} {self.rule} {self.severity} {self.path}:{self.line}: {self.message}{where}"


class Denied(PlatformError):
    """The gh login may not read or dismiss alerts (HTTP 403/404)."""

    def __init__(self, verb: str, slug: str):
        self.verb = verb
        self.slug = slug
        super().__init__(denied_reason_of(verb, slug))


def denied_reason_of(verb: str, slug: str) -> str:
    return (f"code scanning: the gh login cannot {verb} alerts of {slug}: it needs the security_events scope (classic token) "
            "or Code scanning alerts: read and write (fine-grained token)")


def denied_reason(e: Denied) -> str:
    return denied_reason_of(e.verb, e.slug)


def _call(repo: Path, args: list[str]) -> tuple[str, str]:
    """(stdout, stderr of a failed call) of `ship.gh`."""
    import ship
    key = " ".join(args[:2])
    ship.GH_ERRORS.pop(key, None)
    out = ship.gh(args, cwd=repo, check=False)
    return out or "", ship.GH_ERRORS.get(key, "") if not out else ""


def _checked(repo: Path, args: list[str], verb: str, slug: str) -> str:
    out, err = _call(repo, args)
    if not out and err:
        if "HTTP 403" in err or "HTTP 404" in err:
            raise Denied(verb, slug)
        import ship
        raise PlatformError(f"GitHub API call failed: {ship.first_line(err)}",
                            hint="a GitHub API error, not a statement about the alerts; run the land again")
    return out


def tool_of(repo: Path, check: dict) -> str | None:
    """The tool of a code-scanning check, else None."""
    import ship
    if ship.run_of(check):
        return None
    link = check.get("link") or ""
    name = check.get("name") or ""
    if "/security/code-scanning" not in link:
        m = re.search(r"/runs/(\d+)(?:$|[/?#])", link)
        slug = core.url_slug(link)
        if not (m and slug):
            return None
        out, _ = _call(repo, ["api", f"repos/{slug}/check-runs/{m.group(1)}"])
        try:
            data = json.loads(out)
        except ValueError:
            return None
        if not isinstance(data, dict) or (data.get("app") or {}).get("slug") != "github-advanced-security":
            return None
    return name[len(TITLE_PREFIX):] if name.startswith(TITLE_PREFIX) else name


def _alert(d: dict) -> Alert:
    rule = d.get("rule") or {}
    inst = d.get("most_recent_instance") or {}
    loc = inst.get("location") or {}
    sev = rule.get("security_severity_level") or rule.get("severity") or ""
    text = ((inst.get("message") or {}).get("text") or "").strip()
    return Alert(number=int(d["number"]), url=d.get("html_url") or "", rule=rule.get("id") or "", severity=str(sev).lower(),
                 path=loc.get("path") or "", line=int(loc.get("start_line") or 0),
                 message=text.splitlines()[0] if text else "", tool=(d.get("tool") or {}).get("name") or "",
                 classes=tuple(inst.get("classifications") or ()))


def open_alerts(repo: Path, slug: str, pr: int, tool: str) -> list[Alert]:
    url = f"repos/{slug}/code-scanning/alerts?pr={pr}&state=open&tool_name={quote(tool)}&per_page=100"
    out = _checked(repo, ["api", url, "--paginate", "--jq", ".[]"], "read", slug)
    return [_alert(json.loads(ln)) for ln in out.splitlines() if ln.strip()]


def open_keys_on(repo: Path, slug: str, branch: str, tool: str) -> set[str] | None:
    """#1493: rule|path of the alerts open on `branch`; None when GitHub does not answer (the PR's alerts are still shown)."""
    url = f"repos/{slug}/code-scanning/alerts?ref=refs/heads/{quote(branch)}&state=open&tool_name={quote(tool)}&per_page=100"
    try:
        out = _checked(repo, ["api", url, "--paginate", "--jq", ".[]"], "read", slug)
        return {_alert(json.loads(ln)).key() for ln in out.splitlines() if ln.strip()}
    except (PlatformError, ValueError, KeyError):
        return None


def red_check_alerts(repo: Path, slug: str, pr: int, tool: str) -> list[Alert]:
    """#1493: the open alerts of the PR of a red code-scanning check. The PR query answers empty for a while after the check
    turned red, so an empty answer is read again (`ALERT_TRIES` reads, `ALERT_POLL` apart); each alert found says whether
    its rule+path is open on main too. A `Denied` read raises at once."""
    import ship
    found = open_alerts(repo, slug, pr, tool)
    for _ in range(ALERT_TRIES - 1):
        if found:
            break
        ship.sleep(ALERT_POLL)
        found = open_alerts(repo, slug, pr, tool)
    on_main = open_keys_on(repo, slug, BASE, tool) if found else None
    return found if on_main is None else [dataclasses.replace(a, on_main=a.key() in on_main) for a in found]


def annotations(repo: Path, check: dict) -> list[str]:
    """#1493: the red check's own annotations (path:line, title, message) when the alerts API lists none; [] without them."""
    link = check.get("link") or ""
    m = re.search(r"/runs/(\d+)(?:$|[/?#])", link)
    slug = core.url_slug(link)
    if not (m and slug):
        return []
    out, _ = _call(repo, ["api", f"repos/{slug}/check-runs/{m.group(1)}/annotations", "--paginate", "--jq", ".[]"])
    rows: list[str] = []
    for ln in out.splitlines():
        try:
            d = json.loads(ln)
        except ValueError:
            continue
        if not isinstance(d, dict) or not d.get("path"):
            continue
        text = (d.get("message") or "").strip()
        rows.append(f"annotation {d['path']}:{d.get('start_line') or 0}: {d.get('title') or 'alert'}: "
                    f"{text.splitlines()[0] if text else ''}".rstrip(": "))
    return rows[:LINE_CAP] + ([f"… and {len(rows) - LINE_CAP} more"] if len(rows) > LINE_CAP else [])


def dismiss(repo: Path, slug: str, a: Alert, reason: str, comment: str) -> None:
    if reason not in REASONS:
        raise ValueError(f"a code-scanning alert is only dismissed as {' or '.join(REASONS)}, not {reason!r}")
    _checked(repo, ["api", f"repos/{slug}/code-scanning/alerts/{a.number}", "-X", "PATCH", "-f", "state=dismissed",
                    "-f", f"dismissed_reason={reason}", "-f", f"dismissed_comment={comment[:COMMENT_MAX]}"], "dismiss", slug)


def reopen(repo: Path, slug: str, number: int) -> str | None:
    import ship
    out, err = _call(repo, ["api", f"repos/{slug}/code-scanning/alerts/{number}", "-X", "PATCH", "-f", "state=open"])
    return ship.first_line(err) if not out and err else None


def _rank(severity: str) -> int:
    return RANK.index(severity) if severity in RANK else len(RANK)


def ordered(alerts: list[Alert]) -> list[Alert]:
    return sorted(alerts, key=lambda a: (_rank(a.severity), a.path, a.line))


def lines(alerts: list[Alert]) -> list[str]:
    ranked = ordered(alerts)
    out = [a.line_text() for a in ranked[:LINE_CAP]]
    if len(ranked) > LINE_CAP:
        out.append(f"… and {len(ranked) - LINE_CAP} more")
    return out
