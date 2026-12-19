"""Spec 241: helpers of the code-scanning acceptance tests (not a test file).

`codescan`, `codescan_decide`, `codescan_land` and `codescan_pr` do not exist yet, so every helper imports them inside the
function: the tests collect and each fails until the module is there. The GitHub seam is `ship.gh(args, cwd=repo, check=False)`
with the exact `args` of design.md, section Contract; `FakeGh` answers them and records every call.
"""
from __future__ import annotations

import json
import re

import ship

SLUG = "acme/shop-api"
PR_URL = f"https://github.com/{SLUG}/pull/7"
RUN = "20261211T100000Z-abcd1234"
CHECK_LINK = f"https://github.com/{SLUG}/security/code-scanning/47"
ALERTS_URL = f"repos/{SLUG}/code-scanning/alerts?pr=7&state=open&tool_name=CodeQL&per_page=100"
CLEAR_TEXT = "py/clear-text-logging-sensitive-data"
STORAGE = "py/clear-text-storage-sensitive-data"
URL_SUBSTRING = "py/incomplete-url-substring-sanitization"
BRIEF = ("restructure brief: make one change per alert above so the flagged pattern no longer applies; no suppression comment, "
         "no change to code-scanning configuration; never dismiss an alert: commit, push and land again")
COND_B = "b: production code, restructured once, rule on the platform's false-positive list, severity {sev}"


def raw(number, rule, path, line=10, *, sev="high", level=True, text=None, classes=(), tool="CodeQL"):
    """One alert as `gh api … --jq '.[]'` prints it."""
    return {"number": number, "html_url": f"https://github.com/{SLUG}/security/code-scanning/{number}", "state": "open",
            "rule": {"id": rule, "security_severity_level": sev if level else None, "severity": "error" if level else sev},
            "tool": {"name": tool},
            "most_recent_instance": {"location": {"path": path, "start_line": line},
                                     "message": {"text": text or f"Message of {number}.\nSecond line."},
                                     "classifications": list(classes)}}


def alert(number=12, rule=CLEAR_TEXT, path="src/app/settings.py", line=31, *, sev="high", text=None, classes=(), tool="CodeQL"):
    import codescan
    return codescan.Alert(number=number, url=f"https://github.com/{SLUG}/security/code-scanning/{number}", rule=rule, severity=sev,
                          path=path, line=line, message=text or f"Message of {number}.", tool=tool, classes=tuple(classes))


def red_check(name="CodeQL", link=CHECK_LINK):
    return {"name": name, "state": "FAILURE", "bucket": "fail", "link": link}


def dismiss_args(number, reason, comment):
    return ["api", f"repos/{SLUG}/code-scanning/alerts/{number}", "-X", "PATCH", "-f", "state=dismissed",
            "-f", f"dismissed_reason={reason}", "-f", f"dismissed_comment={comment}"]


def reopen_args(number):
    return ["api", f"repos/{SLUG}/code-scanning/alerts/{number}", "-X", "PATCH", "-f", "state=open"]


class FakeGh:
    """`ship.gh` for the code-scanning calls. `deny` maps "read" / "dismiss" / "reopen" to the stderr GitHub answers with."""

    def __init__(self, alerts=()):
        self.alerts = list(alerts)
        self.calls: list[list[str]] = []
        self.deny: dict[str, str] = {}
        self.patches: list[dict] = []
        self.pr_edits: list[list[str]] = []
        self.pr_bodies: list[str] = []                 # the text of the file each `gh pr edit --body-file` was given, read at the call
        self.deny_numbers: dict[int, str] = {}         # a dismissal of this alert number is refused with this stderr
        self.main_alerts: list[dict] = []              # #1493: the alerts open on main (`ref=refs/heads/main`)
        self.empty_reads = 0                           # #1493: this many PR reads answer empty first (GitHub not caught up)
        self.annotations: list[dict] = []              # #1493: the check run's annotations

    def __call__(self, args, *, cwd, check=True):
        self.calls.append(list(args))
        key = " ".join(args[:2])
        ship.GH_ERRORS.pop(key, None)
        path = args[1] if args[0] == "api" and len(args) > 1 else ""
        if "code-scanning/alerts?" in path:
            if "read" in self.deny:
                ship.GH_ERRORS[key] = self.deny["read"]
                return ""
            if "ref=refs/heads/" in path:
                return "".join(json.dumps(a) + "\n" for a in self.main_alerts)
            if self.empty_reads > 0:
                self.empty_reads -= 1
                return ""
            return "".join(json.dumps(a) + "\n" for a in self.alerts)
        if "/check-runs/" in path and path.endswith("/annotations"):
            return "".join(json.dumps(a) + "\n" for a in self.annotations)
        if "/code-scanning/alerts/" in path and "PATCH" in args:
            fields = dict(a.split("=", 1) for a in args if re.match(r"^(state|dismissed_reason|dismissed_comment)=", a))
            verb = "reopen" if fields.get("state") == "open" else "dismiss"
            if verb in self.deny:
                ship.GH_ERRORS[key] = self.deny[verb]
                return ""
            number = int(path.rsplit("/", 1)[1])
            if verb == "dismiss" and number in self.deny_numbers:
                ship.GH_ERRORS[key] = self.deny_numbers[number]
                return ""
            self.patches.append({"number": number, **fields})
            if verb == "dismiss":
                self.alerts = [a for a in self.alerts if a["number"] != number]
            return "{}"
        if args[:2] == ["pr", "edit"]:
            self.pr_edits.append(list(args))
            if "--body-file" in args:
                from pathlib import Path
                self.pr_bodies.append((Path(cwd) / args[args.index("--body-file") + 1]).read_text())
            return ""
        return ""

    def patched(self, verb=None):
        return [p for p in self.patches if verb is None or p["state"] == verb]


def kind(outcome) -> str:
    """The kind of a `codescan_land.Outcome` as upper-case text, whether the module uses strings or an enum."""
    k = outcome.kind
    return str(getattr(k, "name", k)).upper()
