"""One component's pin history in one environment, read from git (spec 256, design.md: Contract, Previous-version rule).

The history is the log of `overlays/<env>/<component>/kustomization.yaml`. A rollback is a forward pin PR that writes an older
value, so this module also knows which versions were rolled back from and must not be offered again as "the previous one"."""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

import yaml

import model
from core import run

ROLLBACK = re.compile(r"^chore\(rollback\):|^chore\(promote\): rollback\b")
LATEST = "latest"


@dataclass(frozen=True)
class PinChange:
    commit: str
    date: str
    tag: str
    before: str | None
    subject: str
    rollback: bool


def changes(repo: Path, app_dir: Path, env: str, component: str) -> list[PinChange]:
    """The pin changes of `component` in `env`, newest first; only revisions where the tag value changed."""
    rel = (app_dir / model.pin_path(env, component)).relative_to(repo)
    log = run(["git", "log", "--format=%H%x1f%cs%x1f%s", "--", str(rel)], cwd=repo).stdout.splitlines()
    revs: list[tuple[str, str, str, str]] = []  # (commit, date, subject, tag), newest first
    for line in log:
        commit, date, subject = (line.split("\x1f") + ["", ""])[:3]
        shown = run(["git", "show", f"{commit}:{rel}"], cwd=repo, check=False)
        if shown.returncode != 0:
            continue
        tag = model.pin_of(yaml.safe_load(shown.stdout))
        if tag:
            revs.append((commit, date, subject, tag))
    out: list[PinChange] = []
    for i, (commit, date, subject, tag) in enumerate(revs):
        before = revs[i + 1][3] if i + 1 < len(revs) else None
        if before == tag:
            continue  # a render-only commit leaves the tag as it was
        out.append(PinChange(commit, date, tag, before, subject, bool(ROLLBACK.search(subject))))
    return out


def previous(history: list[PinChange]) -> str | None:
    """The version to roll back to: the newest earlier tag that is not current, `latest`, or one a rollback moved away from."""
    if not history:
        return None
    current = history[0].tag
    skip = {c.before for c in history if c.rollback and c.before}
    for c in history:
        v = c.before
        if v and v != LATEST and v != current and v not in skip:
            return v
    return None


def ran(history: list[PinChange]) -> set[str]:
    """Every tag the environment pinned, except `latest`."""
    tags = {c.tag for c in history} | {c.before for c in history if c.before}
    return tags - {LATEST}


def ran_between(history: list[PinChange], tag: str) -> tuple[str, str] | None:
    """(from_date, to_date) of the most recent period `tag` was pinned: set by one change, replaced by the next one newer."""
    for i, c in enumerate(history):  # newest first
        if c.tag == tag:
            replaced = history[i - 1].date if i > 0 else c.date
            return c.date, replaced
    return None
