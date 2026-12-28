"""The accepted vulnerabilities of a component repo (spec 232, #1224): `.trivyignore.yaml` in Trivy's YAML ignore format.

The repo owns the file (copier never overwrites it). Both image scans read it: main's build and the release tag's
`release-image` job. An entry accepts one reviewed CVE or GHSA id with a `statement` (the reason) and an `expired_at`
date at most 30 days ahead; Trivy stops ignoring an entry on that date, and the check here and in CI
(`scripts/accepted-cves.sh` of the template) refuses an expired, unreasoned or too-long entry, so a build fails instead
of a finding being hidden for good. `cplat component release wait` and the prod promotion evidence name the accepted ids.
"""
from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass

FILE = ".trivyignore.yaml"
MAX_DAYS = 30
ID = re.compile(r"^(CVE-\d{4}-\d{4,}|GHSA(?:-[0-9a-z]{4}){3})$")
DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def today() -> dt.date:      # tests replace this
    return dt.datetime.now(dt.timezone.utc).date()


@dataclass(frozen=True)
class Entry:
    id: str
    statement: str
    expires: str          # YYYY-MM-DD

    def text(self) -> str:
        return f"{self.id} (until {self.expires}: {self.statement})"

    def data(self) -> dict:
        return {"id": self.id, "statement": self.statement, "expired_at": self.expires}


def parse(text: str | None, today: dt.date) -> tuple[list[Entry], list[str]]:
    """(valid entries, problems) of the file's text; None or an empty text has neither. Every problem is one line naming
    the entry; an entry with a problem is not accepted."""
    import yaml
    if not (text or "").strip():
        return [], []
    try:
        doc = yaml.safe_load(text)
    except yaml.YAMLError as e:
        return [], [f"{FILE} is not valid YAML: {str(e).splitlines()[0]}"]
    if doc is None:
        return [], []
    if not isinstance(doc, dict):
        return [], [f"{FILE}: expected a mapping with `vulnerabilities:`"]
    problems = [f"{FILE}: `{k}:` is not supported; only `vulnerabilities:` entries are accepted" for k in doc
                if k != "vulnerabilities"]
    items = doc.get("vulnerabilities") or []
    if not isinstance(items, list):
        return [], [*problems, f"{FILE}: `vulnerabilities:` must be a list"]
    limit = today + dt.timedelta(days=MAX_DAYS)
    out: list[Entry] = []
    for n, item in enumerate(items, 1):
        if not isinstance(item, dict):
            problems.append(f"{FILE}: entry {n} is not a mapping with id, statement and expired_at")
            continue
        vid = str(item.get("id") or "").strip()
        name = vid or f"entry {n}"
        statement = str(item.get("statement") or "").strip()
        raw = item.get("expired_at")
        before = len(problems)
        if not ID.match(vid):
            problems.append(f"{name}: id must be a CVE-YYYY-N or GHSA-xxxx-xxxx-xxxx id")
        if not statement:
            problems.append(f"{name}: no statement: say why the finding is accepted")
        when: dt.date | None = None
        if isinstance(raw, dt.datetime):
            when = raw.date()
        elif isinstance(raw, dt.date):
            when = raw
        if when is None:
            problems.append(f"{name}: expired_at must be an unquoted date YYYY-MM-DD at most {MAX_DAYS} days ahead")
        elif when <= today:
            problems.append(f"{name}: expired on {when.isoformat()}: fix the finding, or review it again and set a new "
                            f"expired_at at most {MAX_DAYS} days ahead")
        elif when > limit:
            problems.append(f"{name}: expired_at {when.isoformat()} is more than {MAX_DAYS} days ahead (latest "
                            f"{limit.isoformat()})")
        if len(problems) == before and when is not None:
            out.append(Entry(vid, " ".join(statement.split()), when.isoformat()))
    return out, problems


def lines(entries: list[Entry], problems: list[str]) -> list[str]:
    out = [f"INVALID: {p}" for p in problems]
    out += [f"accepted: {e.text()}" for e in entries]
    return out or [f"no accepted vulnerabilities ({FILE} lists none)"]


def summary(entries: list[Entry]) -> str:
    """The one line `release wait` prints and the release notes copy."""
    return "ACCEPTED: " + "; ".join(e.text() for e in entries) + f" (reviewed in {FILE}; not blocking)"


def at_commit(repo, sha: str | None) -> str | None:
    """The file's text at `sha` (or the working tree when None) of the local clone `repo`; None when it has none."""
    from pathlib import Path

    from core import run
    if sha is None:
        f = Path(repo) / FILE
        return f.read_text() if f.is_file() else None
    r = run(["git", "show", f"{sha}:{FILE}"], cwd=Path(repo), check=False)
    return r.stdout if r.returncode == 0 else None
