"""Spec 279: does a pull request cover a gitops task, and how is it recorded.

`parse(url)` splits a PR URL; `facts(url, cwd)` reads state, draft flag, base, default branch and the changed paths from GitHub
(through `ship.gh`, imported lazily like `appship_done` does, so the existing fakes serve); `reasons(task, pr)` lists why a PR
does not cover a task (empty = covers); `system_prs` and `passed_on` name the PRs a system ship passed on; `record` writes the
recorded entry into the ship state; `gitops_root(repo)` is the checkout root, outside the clone's git dir (Claude Code protects
writes below `.git`, #1680).
"""
from __future__ import annotations

import hashlib
import os
import re
from dataclasses import dataclass
from pathlib import Path

import core
from core import PlatformError

PR_URL = re.compile(r"^https://(?P<host>[^/\s]+)/(?P<slug>[^/\s]+/[^/\s]+)/pull/(?P<n>\d+)/?$")


def parse(url: str) -> tuple[str, str, int]:
    m = PR_URL.match(url or "")
    if not m:
        raise PlatformError(f"{url} is not a pull request URL (https://<host>/<owner>/<repo>/pull/<number>)")
    return m["host"], m["slug"], int(m["n"])


@dataclass(frozen=True)
class PrFacts:
    url: str
    host: str
    slug: str
    number: int
    state: str
    is_draft: bool
    base: str
    default_branch: str
    files: tuple[str, ...]


def facts(url: str, cwd: Path) -> PrFacts:
    import json

    import ship
    host, slug, number = parse(url)
    view = json.loads(ship.gh(["pr", "view", url, "--json", "state,isDraft,baseRefName"], cwd=cwd) or "{}")
    api = ["api", *(["--hostname", host] if host != core.GITHUB_HOST else []), "--paginate",
           f"repos/{slug}/pulls/{number}/files", "--jq", ".[] | .filename, (.previous_filename // empty)"]
    files = tuple(f for f in ship.gh(api, cwd=cwd).splitlines() if f.strip())
    default = ship.gh(["repo", "view", slug, "--json", "defaultBranchRef", "--jq", ".defaultBranchRef.name"],
                      cwd=cwd).strip()
    return PrFacts(url=url, host=host, slug=slug, number=number, state=view.get("state", ""),
                   is_draft=bool(view.get("isDraft")), base=view.get("baseRefName", ""), default_branch=default,
                   files=files)


def reasons(task: dict, pr: PrFacts) -> list[str]:
    """Why `pr` does not cover gitops `task`; an empty list means it does."""
    want = str(task.get("repo", ""))
    if pr.slug.lower() != want.lower():
        return [f"it is in {pr.slug}, not in the task's repo {want}"]
    out: list[str] = []
    if pr.base != pr.default_branch:
        out.append(f"it targets {pr.base}, not {pr.default_branch}")
    if pr.state == "CLOSED":
        out.append("it was closed without merging")
    for p in task.get("files") or []:
        q = p[2:] if p.startswith("./") else p
        q = q.rstrip("/")
        if not any(f == q or f.startswith(q + "/") for f in pr.files):
            out.append(f"it does not change {q}")
    return out


def system_prs(pst: dict) -> list[str]:
    """The PRs the system ship opened: `joint_pr`, then the `pr` of each `shape: system` repo."""
    urls = [pst.get("joint_pr")]
    urls += [r.get("pr") for r in (pst.get("repos") or {}).values() if r.get("shape") == "system"]
    return [u for u in dict.fromkeys(urls) if u]


def _system_state(st: dict) -> dict | None:
    prod = st.get("product") or {}
    if not prod.get("dir"):
        return None
    import appship_state
    try:
        return appship_state.load_state(Path(prod["dir"]))
    except (PlatformError, OSError):
        return None


def passed_on(repo: Path, st: dict) -> list[tuple[str, str]]:
    """`(url, opened_by)` of the PRs a linked system ship passed on, without duplicates, in order."""
    pst = _system_state(st)
    if not pst:
        return []
    import ship
    out = [(u, "system-ship") for u in system_prs(pst)]
    mine = ((pst.get("repos") or {}).get(ship.service_name(repo)) or {}).get("gitops_prs") or []
    out += [(u, "person") for u in mine]
    seen: set[str] = set()
    return [(u, by) for u, by in out if not (u in seen or seen.add(u))]


def opened_by(st: dict, url: str) -> str:
    pst = _system_state(st)
    return "system-ship" if pst and url in system_prs(pst) else "person"


def record(st: dict, task: dict, pr: PrFacts, by: str) -> dict:
    """Write `st["gitops"][task id]` for a covering PR; the caller saves the state."""
    pst = _system_state(st)
    entry: dict = {"repo": task["repo"], "order": task.get("order", "before-merge"), "pr": pr.url, "recorded": True,
                   "opened_by": by,
                   "with_system": bool((st.get("product") or {}).get("joint") and pst and pr.url in system_prs(pst))}
    if pr.state == "MERGED":
        entry["merged"] = True
    gitops = st.setdefault("gitops", {})
    gitops[task["id"]] = entry
    return entry


def gitops_root(repo: Path) -> Path:
    """The folder of this clone's gitops checkouts; it is not created here."""
    base = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state")
    key = hashlib.sha1(str(core.git_dir(repo)).encode()).hexdigest()[:10]
    return base / "sdlc-foundry" / "gitops" / f"{Path(repo).resolve().name}-{key}"
