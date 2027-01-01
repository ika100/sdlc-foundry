"""The GitHub steps of a gate sample capture (spec 298): preflight, a private capture repo with a marker, its runs, its removal.

Every `gh` and `git` call goes through `_gh` / `push`, which use the person's own login through `ghaccess.full_login(step)`
(an env copy for the one subprocess; `os.environ` is never changed) and mask tokens in every error text.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Callable

import core
import ghaccess
import settings
from core import PlatformError

MARKER = "cplat-gate-capture:"
NAME_RE = re.compile(r"^gate-capture-\d{8}t\d{6}z-([0-9a-f]{6})$")
TOKEN_RE = re.compile(r"gh[opsu]_\w+|github_pat_\w+")
POLL_SECONDS = 15
RUNNER_WAIT_MINUTES = 15
TIME_LIMIT_MINUTES = 90
SCOPES = ("repo", "workflow", "delete_repo", "delete:packages")
PACKAGE_SCOPES = ("read:packages", "write:packages")
_ANNOUNCED: set[str] = set()
_sleep: Callable[[float], None] = time.sleep


class RunnerMissing(PlatformError):
    """No runner took the first job within the wait."""


class JobFailed(PlatformError):
    def __init__(self, job: str, run_id: str, kind: str) -> None:
        super().__init__(f"job {job} of run {run_id} {kind}")
        self.job, self.run_id, self.kind = job, run_id, kind


class TimeLimit(PlatformError):
    def __init__(self, step: str) -> None:
        super().__init__(f"the capture passed its time limit of {TIME_LIMIT_MINUTES} minutes at {step}")
        self.step = step


def mask(text: str) -> str:
    return TOKEN_RE.sub("***", text)


def announce(text: str) -> None:
    """Say once per process that the person's full login is used (a limited session says it through `full_login`)."""
    if ghaccess.limited():
        ghaccess.full_login(text)
        return
    if text in _ANNOUNCED:
        return
    _ANNOUNCED.add(text)
    print(f"using your full GitHub login: {text}", file=sys.stderr)


def _env(step: str) -> dict[str, str]:
    announce(step)
    return {**os.environ, **ghaccess.full_login(step)}


def _gh(args: list[str], step: str, *, check: bool = True) -> subprocess.CompletedProcess[str]:
    """One `gh` call with the full login; a failure raises `a GitHub call failed at <step>: <error>` (tokens masked)."""
    done = core.run(["gh", *args], check=False, env=_env(step))
    if check and done.returncode != 0:
        raise PlatformError(f"a GitHub call failed at {step}: {mask((done.stderr or done.stdout).strip())}")
    return done


def _is_404(done: subprocess.CompletedProcess[str]) -> bool:
    return "404" in done.stderr or "Not Found" in done.stderr


# ---------------- preflight ----------------

def _split_reply(text: str) -> tuple[dict[str, str], str]:
    head, _, body = text.replace("\r\n", "\n").partition("\n\n")
    headers = {k.strip().lower(): v.strip() for k, _, v in (ln.partition(":") for ln in head.splitlines()[1:])}
    return headers, body


def _org_may(owner: str, step: str) -> str | None:
    """The reason a login may not create private or remove repositories in org `owner`, else None."""
    member = _gh(["api", f"user/memberships/orgs/{owner}"], step, check=False)
    info: dict = {}
    if member.returncode == 0:
        try:
            info = json.loads(member.stdout or "{}")
        except ValueError:
            info = {}
    if info.get("state") != "active":
        return f"your login may not create private repositories in {owner}"
    if info.get("role") == "admin":
        return None
    org = _gh(["api", f"orgs/{owner}"], step, check=False)
    try:
        flags = json.loads(org.stdout or "{}") if org.returncode == 0 else {}
    except ValueError:
        flags = {}
    if flags.get("members_can_create_private_repositories") is not True:
        return f"your login may not create private repositories in {owner}"
    if flags.get("members_can_delete_repositories") is not True:
        return f"your login may not remove repositories in {owner}"
    return None


def preflight(cfg: dict | None) -> str | None:
    """The first reason a capture cannot run, or None."""
    where = settings.user_file()
    if not cfg or not cfg.get("owner"):
        return f"no account set for captures (gate_capture.owner in {where})"
    if not cfg.get("runner"):
        return f"no self-hosted runner set for captures (gate_capture.runner in {where})"
    for tool in ("gh", "copier", "devbox"):
        if not shutil.which(tool):
            return f"{tool} is not installed"
    owner = cfg["owner"]
    step = f"check gate sample captures in {owner}"
    user = _gh(["api", "-i", "user"], step, check=False)
    if user.returncode != 0:
        return f"GitHub is not reachable: {mask((user.stderr or user.stdout).strip())}"
    headers, body = _split_reply(user.stdout)
    have = {s.strip() for s in headers.get("x-oauth-scopes", "").split(",") if s.strip()}
    lacking = [s for s in SCOPES if s not in have]
    if not have & set(PACKAGE_SCOPES):
        lacking.append(PACKAGE_SCOPES[0])
    if lacking:
        names = ",".join(lacking)
        return f"your GitHub login lacks the scopes {names} (gh auth refresh -h github.com -s {names})"
    try:
        login = str(json.loads(body).get("login", ""))
    except (ValueError, AttributeError):
        login = ""
    if login.lower() == owner.lower():
        return None
    return _org_may(owner, step)


# ---------------- the repository ----------------

def new_name(now: dt.datetime) -> tuple[str, str]:
    ident = secrets.token_hex(3)
    return f"gate-capture-{now.strftime('%Y%m%dt%H%M%Sz')}-{ident}", ident


def create(owner: str, name: str, ident: str) -> None:
    _gh(["repo", "create", f"{owner}/{name}", "--private", "--description", f"{MARKER}{ident}"],
        f"capture gate samples in {owner}/{name}")


def set_variables(owner: str, name: str, runner: str, docker_matrix: list[dict[str, str]]) -> None:
    step = f"capture gate samples in {owner}/{name}"
    for key, value in (("CI_RUNNER", runner), ("CI_DOCKER_MATRIX", json.dumps(docker_matrix))):
        _gh(["variable", "set", key, "-R", f"{owner}/{name}", "--body", value], step)


def push(workdir: Path, url: str, refs: list[str]) -> None:
    step = f"capture gate samples in {url}"
    done = core.run(["git", "push", url, *refs], cwd=workdir, check=False, env=_env(step))
    if done.returncode != 0:
        raise PlatformError(f"a GitHub call failed at {step}: {mask((done.stderr or done.stdout).strip())}")


# ---------------- runs ----------------

def _step_time_left(deadline: float, step: str) -> None:
    if time.monotonic() >= deadline:
        raise TimeLimit(step)


def wait_run(owner: str, name: str, *, event: str, branch: str | None = None, commit: str | None = None, deadline: float,
             runner_wait: float | None = None, on_view: Callable[[dict], None] | None = None) -> dict:
    """Wait for the run of `event` on `branch` or `commit` (`deadline`, `runner_wait` in `time.monotonic()` seconds).

    Returns the view of the finished run; raises JobFailed, RunnerMissing or TimeLimit.
    """
    slug = f"{owner}/{name}"
    step = f"capture gate samples in {slug}"
    started = time.monotonic()
    while True:
        _step_time_left(deadline, f"the {event} run of {slug}")
        listed = _gh(["run", "list", "-R", slug, "--event", event, *(["--branch", branch] if branch else []),
                      "--json", "databaseId,headSha,status", "--limit", "20"], step)
        runs = [r for r in json.loads(listed.stdout or "[]") if not commit or r.get("headSha") == commit]
        if runs:
            run_id = str(runs[0]["databaseId"])
            view = json.loads(_gh(["run", "view", run_id, "-R", slug, "--json", "status,conclusion,jobs"], step).stdout or "{}")
            jobs = view.get("jobs") or []
            bad = next((j for j in jobs if j.get("conclusion") in ("failure", "cancelled", "timed_out")), None)
            if bad:
                raise JobFailed(str(bad.get("name", "?")), run_id, str(bad["conclusion"]))
            if view.get("status") == "completed":
                if view.get("conclusion") not in (None, "success", "skipped"):
                    raise JobFailed("run", run_id, str(view.get("conclusion")))
                view["databaseId"] = run_id
                return view
            if on_view:
                on_view(view)
            begun = any(j.get("status") != "queued" for j in jobs)
            if runner_wait is not None and not begun and time.monotonic() - started >= runner_wait:
                raise RunnerMissing(f'no runner "{_runner_label(jobs)}" took a job of {slug} within {RUNNER_WAIT_MINUTES} minutes')
        _sleep(POLL_SECONDS)


def _runner_label(jobs: list[dict]) -> str:
    labels = next((j.get("labels") for j in jobs if j.get("labels")), None)
    return ",".join(labels) if labels else "?"


def failed_log(owner: str, name: str, run_id: str, path: Path) -> None:
    done = _gh(["run", "view", run_id, "-R", f"{owner}/{name}", "--log-failed"], f"capture gate samples in {owner}/{name}")
    path.write_text(mask(done.stdout))


# ---------------- removal ----------------

def _package_path(owner: str, name: str, step: str) -> str:
    login = _gh(["api", "user", "--jq", ".login"], step, check=False).stdout.strip()
    scope = "user" if login.lower() == owner.lower() else f"orgs/{owner}"
    return f"{scope}/packages/container/{name}"


def _image_gone(owner: str, name: str, step: str) -> bool:
    done = _gh(["api", "-X", "DELETE", _package_path(owner, name, step)], step, check=False)
    return done.returncode == 0 or _is_404(done)


def remove(owner: str, name: str) -> list[str]:
    """Delete the image, then the repository (only when the image is gone); the `WARNING:` lines of what is left."""
    step = f"capture gate samples in {owner}/{name}"
    slug = f"{owner}/{name}"
    command = f"remove it: cplat platform gate-samples leftovers --remove {slug}"
    if not _image_gone(owner, name, step):
        return [f"WARNING: left in GitHub: {slug} and its image ghcr.io/{owner}/{name}; {command}"]
    done = _gh(["repo", "delete", slug, "--yes"], step, check=False)
    if done.returncode != 0 and not _is_404(done):
        return [f"WARNING: left in GitHub: {slug}; {command}"]
    return []


def _parse_time(text: str) -> dt.datetime:
    return dt.datetime.fromisoformat(text.replace("Z", "+00:00"))


def _json_pages(text: str) -> list[dict]:
    """The rows of `gh api --paginate` output: one JSON array per page."""
    rows: list[dict] = []
    dec, i, text = json.JSONDecoder(), 0, text.strip()
    while i < len(text):
        page, i = dec.raw_decode(text, i)
        rows += page if isinstance(page, list) else [page]
        while i < len(text) and text[i].isspace():
            i += 1
    return rows


def leftovers(owner: str, now: dt.datetime) -> list[dict]:
    """The capture repos of `owner`: the name pattern and the marker of the same id."""
    step = f"list gate sample captures in {owner}"
    login = _gh(["api", "user", "--jq", ".login"], step, check=False).stdout.strip()
    path = "user/repos?affiliation=owner" if login.lower() == owner.lower() else f"orgs/{owner}/repos?type=private"
    listed = _gh(["api", "--paginate", f"{path}&per_page=100"], step)
    found: list[dict] = []
    for r in _json_pages(listed.stdout):
        m = NAME_RE.match(r.get("name") or "")
        if not m or r.get("description") != f"{MARKER}{m.group(1)}":
            continue
        created = _parse_time(r["created_at"])
        probe = _gh(["api", _package_path(owner, r["name"], step)], step, check=False)
        found.append({"repo": f"{owner}/{r['name']}", "created_at": r["created_at"],
                      "age_minutes": int((now - created).total_seconds() // 60),
                      "images": [] if probe.returncode != 0 else [f"ghcr.io/{owner}/{r['name']}"]})
    return found


def remove_leftovers(owner: str, older_than: dt.timedelta) -> list[str]:
    """Remove the leftovers older than `older_than`; the warnings of what stays."""
    warnings: list[str] = []
    limit = older_than.total_seconds() / 60
    for item in leftovers(owner, dt.datetime.now(dt.timezone.utc)):
        if item["age_minutes"] >= limit:
            warnings += remove(owner, item["repo"].split("/", 1)[1])
    return warnings
