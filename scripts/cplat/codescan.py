"""Spec 241: code-scanning alerts of a PR: recognise the check, read the open alerts, dismiss, reopen, and show them.

Every GitHub call is `ship.gh(args, cwd=repo, check=False)` (imported inside the functions: ship imports this module, and
tests replace `ship.gh`). A failed call leaves its stderr in `ship.GH_ERRORS[" ".join(args[:2])]`; `HTTP 403` or `HTTP 404`
there is a denial (AC-241.2), any other failure a `PlatformError`, never a denial and never a dismissal.
"""
from __future__ import annotations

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

    def key(self) -> str:
        return f"{self.rule}|{self.path}"

    def line_text(self) -> str:
        return f"alert #{self.number} {self.rule} {self.severity} {self.path}:{self.line}: {self.message}"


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
