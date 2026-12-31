"""`cplat platform gate-samples refresh|leftovers` (spec 298): bring the captured gate samples back in line with the template workflow.

  cplat platform gate-samples refresh [--check] [--since REF] [--reason TEXT]
  cplat platform gate-samples leftovers [--json] [--remove OWNER/NAME]

`refresh` does nothing when the samples match the workflow, restamps them when the change since their capture touches no scan,
upload or artifact line, and otherwise captures them in a private throwaway repository of the account set in the personal
`gate_capture` setting (removed again before the command returns). Exit 0 done; 1 the capture failed (a CI job, a sample that still
names the account); 2 usage; 3 a capture is not possible here (the last line says what a person runs).

Public API: `main(argv) -> int`, `refresh(repo, since=None, reason=None) -> Outcome`, `check(repo) -> Outcome`,
`capture(repo, cfg) -> Outcome` (the seam tests replace), `WORKFLOW`, `LIMIT`, `RUNNER_WAIT`, `LEFTOVER_AGE`.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import re
import shutil
import signal
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
from typing import Any

import core
import gate_capture_gh as gh
import gate_restamp
import settings
from core import PlatformError

WORKFLOW = "templates/service-python/.github/workflows/ci.yml"
LIMIT = timedelta(minutes=90)
RUNNER_WAIT = timedelta(minutes=15)
LEFTOVER_AGE = timedelta(hours=3)
GATES = "tests/cplat/fixtures/gates"
RESTAMP_MESSAGE = "chore(gates): restamp the gate samples (spec 298)"
CAPTURE_MESSAGE = "chore(gates): capture the gate samples (spec 298)"
NEXT_STEP = "cplat platform gate-samples refresh"
TAG = "v0.1.0"
VIEW_FIELDS = ("attempt,conclusion,createdAt,databaseId,displayTitle,event,headBranch,headSha,name,number,startedAt,status,"
               "updatedAt,url,workflowDatabaseId,workflowName,jobs")


@dataclass
class Outcome:
    code: int          # 0, 1 or 3, as the CLI
    lines: list[str]   # the lines the CLI prints, the outcome line last
    reason: str = ""   # exit 3: the <reason>


class _Failed(Exception):
    """A capture that ends with exit 1 and this line."""


class _Signalled(Exception):
    def __init__(self, code: int) -> None:
        super().__init__(f"signal {code - 128}")
        self.code = code


def _cannot(reason: str, lines: list[str] | None = None) -> Outcome:
    return Outcome(3, [*(lines or []), f"cannot capture here: {reason}; a person runs: {NEXT_STEP}"], reason)


def _git(repo: Path, *args: str, check: bool = True) -> str:
    return core.run(["git", *args], cwd=repo, check=check).stdout.strip()


# ---------------- decide ----------------

def _manifest_hash(repo: Path) -> str:
    import yaml
    data = yaml.safe_load((repo / gate_restamp.MANIFEST).read_text()) or {}
    for sample in (data.get("samples") or {}).values():
        if sample.get("template_sha256"):
            return str(sample["template_sha256"])
    return ""


def _since(repo: Path) -> str | None:
    """The newest commit whose workflow is the one the samples were captured against."""
    want = _manifest_hash(repo)
    if not want:
        return None
    for sha in _git(repo, "log", "--format=%H", "--", WORKFLOW, check=False).splitlines():
        blob = subprocess.run(["git", "show", f"{sha}:{WORKFLOW}"], cwd=repo, capture_output=True, check=False)
        if blob.returncode == 0 and hashlib.sha256(blob.stdout).hexdigest() == want:
            return sha
    return None


def _need_platform_repo(repo: Path) -> None:
    if not gate_restamp.applies(repo):
        raise PlatformError("`cplat platform gate-samples` runs in the platform repo")


def check(repo: Path) -> Outcome:
    """Preflight only: is a capture possible here? Creates nothing."""
    cfg = settings.gate_capture()
    reason = gh.preflight(cfg)
    if reason or not cfg:
        return _cannot(reason or "no account set for captures")
    return Outcome(0, [f"a capture is possible here: {cfg['owner']}, runner {cfg['runner']}"])


def refresh(repo: Path, *, since: str | None = None, reason: str | None = None) -> Outcome:
    """Steps 1 to 3 of the contract, then the capture."""
    _need_platform_repo(repo)
    if gate_restamp._script(repo, "check").returncode == 0:
        return Outcome(0, [f"gate samples match {WORKFLOW}: nothing to refresh"])
    since = since or _since(repo)
    if since:
        branch = _git(repo, "rev-parse", "--abbrev-ref", "HEAD", check=False) or "HEAD"
        why = reason or f"refresh on {branch}: the change since {since[:7]} touches no scan, upload or artifact line"
        accepted, lines = gate_restamp.restamp(repo, since, why, message=RESTAMP_MESSAGE)
        if accepted:
            return Outcome(0, lines)
    cfg = settings.gate_capture()
    why_not = gh.preflight(cfg)
    if why_not or not cfg:
        return _cannot(why_not or "no account set for captures")
    return capture(repo, cfg)


# ---------------- capture ----------------

def _common_dir(repo: Path) -> Path:
    return Path(_git(repo, "rev-parse", "--path-format=absolute", "--git-common-dir"))


def _age(minutes: int) -> str:
    return f"{minutes // 60}h{minutes % 60:02d}m" if minutes >= 60 else f"{minutes}m"


def _render(repo: Path, tmp: Path, owner: str) -> Path:
    """The service template rendered from this branch (`git archive HEAD`), its tasks commit the bootstrap."""
    archive = tmp / "template.tar"
    core.run(["git", "archive", "--format=tar", "-o", str(archive), "HEAD", "templates/service-python"], cwd=repo)
    src = tmp / "src"
    src.mkdir()
    with tarfile.open(archive) as tar:
        tar.extractall(src, filter="data")
    work = tmp / "work"
    core.run(["copier", "copy", "--trust", "--defaults", "--data", "project_name=svc", "--data", f"github_org={owner}",
              str(src / "templates" / "service-python"), str(work)])
    return work


def _sample_commit(work: Path) -> str:
    """A branch with one code comment, so the pull request has a diff."""
    core.run(["git", "checkout", "-q", "-b", "capture"], cwd=work)
    init = work / "src" / "svc" / "__init__.py"
    init.parent.mkdir(parents=True, exist_ok=True)
    with init.open("a") as f:
        f.write("# sample change for the gate capture\n")
    core.run(["git", "add", "-A"], cwd=work)
    core.run(["git", "-c", "user.name=sample", "-c", "user.email=dev@example.invalid", "commit", "-q", "-m",
              "chore: sample change"], cwd=work)
    return _git(work, "rev-parse", "HEAD")


def _cancel_bootstrap(slug: str) -> None:
    """The bootstrap push to main starts a run nobody needs: cancel it (best effort)."""
    for _ in range(4):
        listed = gh._gh(["run", "list", "-R", slug, "--branch", "main", "--event", "push", "--json", "databaseId,status",
                         "--limit", "5"], f"capture gate samples in {slug}", check=False)
        try:
            runs = json.loads(listed.stdout or "[]")
        except ValueError:
            runs = []
        live = [r for r in runs if r.get("status") != "completed"]
        for r in live:
            gh._gh(["run", "cancel", str(r["databaseId"]), "-R", slug], f"capture gate samples in {slug}", check=False)
        if runs:
            return
        gh._sleep(5)


def _wait(kind: str, owner: str, name: str, log_dir: Path, deadline: float, **kw: Any) -> dict:
    """`gate_capture_gh.wait_run`; a failed job keeps its log and ends the capture with exit 1."""
    try:
        return gh.wait_run(owner, name, deadline=deadline, **kw)
    except gh.JobFailed as e:
        path = log_dir / f"{kind}-{e.run_id}.log"
        try:
            log_dir.mkdir(parents=True, exist_ok=True)
            gh.failed_log(owner, name, e.run_id, path)
        except (PlatformError, OSError):
            path = Path("(not fetched)")
        raise _Failed(f'capture failed: job "{e.job}" failed in {owner}/{name}; log: {path}') from None


def _run_samples_script(repo: Path, args: list[str], step: str) -> subprocess.CompletedProcess[str]:
    return core.run([sys.executable, str(repo / gate_restamp.SCRIPT), "capture", *args], cwd=repo, check=False, env=gh._env(step))


def _pipeline(repo: Path, cfg: dict, name: str, tmp: Path, deadline: float, log_dir: Path) -> int:
    """Everything after the repository exists; returns the number of samples copied into the repository."""
    owner, slug = cfg["owner"], f"{cfg['owner']}/{name}"
    url = f"https://github.com/{slug}.git"
    gh.set_variables(owner, name, cfg["runner"], cfg["docker_matrix"])
    work = _render(repo, tmp, owner)
    core.run(["git", "branch", "-M", "main"], cwd=work, check=False)
    gh.push(work, url, ["main"])
    _cancel_bootstrap(slug)
    _sample_commit(work)
    gh.push(work, url, ["capture"])
    gh._gh(["pr", "create", "-R", slug, "--head", "capture", "--base", "main", "--title", "Sample change", "--body",
            "A change for the gate sample capture."], f"capture gate samples in {slug}")
    _wait("pr", owner, name, log_dir, deadline, event="pull_request", branch="capture", runner_wait=RUNNER_WAIT.total_seconds())
    core.run(["git", "checkout", "-q", "main"], cwd=work)
    core.run(["git", "-c", "user.name=sample", "-c", "user.email=dev@example.invalid", "merge", "--no-ff", "-q", "capture",
              "-m", "Merge pull request #1 from capture"], cwd=work)
    sha = _git(work, "rev-parse", "HEAD")
    gh.push(work, url, ["main"])

    view_file = tmp / "main-view-in-progress.json"
    saved = {"seen": False, "in_progress": False}

    def on_view(view: dict) -> None:                 # the run is going: save a full view of it, once and again when it is in progress
        status = str(view.get("status"))
        if status not in ("queued", "in_progress") or saved["in_progress"] or (saved["seen"] and status != "in_progress"):
            return
        found = gh._gh(["run", "list", "-R", slug, "--branch", "main", "--event", "push", "--commit", sha, "--json", "databaseId",
                        "--limit", "1"], f"capture gate samples in {slug}", check=False)
        try:
            rid = str(json.loads(found.stdout or "[]")[0]["databaseId"])
        except (ValueError, IndexError, KeyError):
            return
        full = gh._gh(["run", "view", rid, "-R", slug, "--json", VIEW_FIELDS], f"capture gate samples in {slug}", check=False)
        try:
            data = json.loads(full.stdout or "{}")
        except ValueError:
            return
        if data.get("status") in ("queued", "in_progress"):
            view_file.write_text(json.dumps(data))
            saved["seen"], saved["in_progress"] = True, data.get("status") == "in_progress"

    _wait("main", owner, name, log_dir, deadline, event="push", branch="main", commit=sha, on_view=on_view)
    core.run(["git", "tag", TAG], cwd=work)
    gh.push(work, url, [TAG])
    _wait("tag", owner, name, log_dir, deadline, event="push", branch=TAG, commit=sha)

    out = tmp / "gates"
    shutil.copytree(repo / GATES, out)
    args = ["--repo", slug, "--commit", sha, "--tag", TAG, "--out", str(out)]
    if saved["seen"]:
        args += ["--in-progress-view", str(view_file)]
    done = _run_samples_script(repo, args, f"capture gate samples in {slug}")
    if done.returncode == 1:
        names = sorted(set(re.findall(r"^\s+(\S+\.json): ", done.stderr, re.M)))
        raise _Failed(f"capture failed: samples still name the account or a person: {', '.join(names) or 'see the script output'}")
    if done.returncode != 0:
        last = [ln for ln in (done.stderr or done.stdout).splitlines() if ln.strip()]
        raise PlatformError(f"a GitHub call failed at capture gate samples in {slug}: {gh.mask(last[-1]) if last else done.returncode}")
    return _copy_back(repo, out)


def _copy_back(repo: Path, out: Path) -> int:
    import yaml
    target = repo / GATES
    count = len((yaml.safe_load((out / "manifest.yml").read_text()) or {}).get("samples") or {})
    for f in out.iterdir():
        if f.is_file():
            shutil.copy2(f, target / f.name)
    _git(repo, "add", GATES)
    core.run(["git", *core.git_identity(repo), "commit", "-s", "-m", CAPTURE_MESSAGE, "--", GATES], cwd=repo)
    return count


def capture(repo: Path, cfg: dict) -> Outcome:
    """Steps 4 and 5: remove old leftovers, capture in a new repository, commit the samples, remove the repository."""
    owner = cfg["owner"]
    if _git(repo, "status", "--porcelain", "--", GATES, check=False):
        raise PlatformError(f"uncommitted changes under {GATES}/: commit or discard them first")
    lines: list[str] = []
    try:
        now = dt.datetime.now(dt.timezone.utc)
        for item in gh.leftovers(owner, now):
            if item["age_minutes"] >= LEFTOVER_AGE.total_seconds() / 60:
                lines.append(f"removed leftover {item['repo']} ({_age(item['age_minutes'])})")
        lines += gh.remove_leftovers(owner, older_than=LEFTOVER_AGE)
    except PlatformError as e:
        return _cannot(gh.mask(str(e)), lines)
    name, ident = gh.new_name(dt.datetime.now(dt.timezone.utc))
    slug = f"{owner}/{name}"
    deadline = time.monotonic() + LIMIT.total_seconds()
    log_dir = _common_dir(repo) / "cplat-gate-capture" / name
    created, removing = False, False
    result: Outcome | None = None
    count = 0
    signalled: int | None = None

    def on_signal(signum: int, _frame: object) -> None:
        if not removing:
            raise _Signalled(128 + signum)

    old: dict[int, Any] = {}
    if threading.current_thread() is threading.main_thread():
        for sig in (signal.SIGINT, signal.SIGTERM):
            old[sig] = signal.signal(sig, on_signal)
    try:
        with tempfile.TemporaryDirectory() as t:
            try:
                gh.announce(f"capture gate samples in {slug}")
                gh.create(owner, name, ident)
                created = True
                count = _pipeline(repo, cfg, name, Path(t), deadline, log_dir)
            except _Failed as e:
                result = Outcome(1, [str(e)])
            except _Signalled as e:
                signalled = e.code
            except PlatformError as e:
                result = _cannot(gh.mask(str(e)))
    finally:
        removing = True
        warnings = gh.remove(owner, name) if created else []
        for sig, handler in old.items():
            signal.signal(sig, handler)
    lines += warnings
    if signalled is not None:
        for line in lines:
            print(line)
        raise SystemExit(signalled)
    if result is None:
        gone = f"the repository {slug} is removed" if not warnings else f"the repository {slug} is left in GitHub (see the WARNING)"
        return Outcome(0, [*lines, f"captured {count} gate samples; {gone}"])
    return Outcome(result.code, [*lines, *result.lines], result.reason)


# ---------------- leftovers ----------------

def _leftovers(args: argparse.Namespace) -> int:
    cfg = settings.gate_capture()
    if not cfg:
        reason = gh.preflight(None) or "no account set for captures"
        print(_cannot(reason).lines[-1])
        return 3
    owner = cfg["owner"]
    try:
        found = gh.leftovers(owner, dt.datetime.now(dt.timezone.utc))
        if args.remove:
            item = next((i for i in found if i["repo"] == args.remove), None)
            if item is None:
                print(f"not a gate capture leftover: {args.remove}")
                return 1
            warnings = gh.remove(owner, args.remove.split("/", 1)[1])
            for w in warnings:
                print(w)
            if not warnings:
                print(f"removed leftover {args.remove}")
            return 1 if warnings else 0
    except PlatformError as e:
        print(_cannot(gh.mask(str(e))).lines[-1])
        return 3
    if args.json:
        print(json.dumps(found))
    elif not found:
        print(f"no leftover gate capture repositories in {owner}")
    for item in ([] if args.json else found):
        print(f"{item['repo']}  {_age(item['age_minutes'])}  images: {len(item['images'])}")
    return 0


def _refresh_cli(args: argparse.Namespace) -> int:
    repo = Path.cwd()
    _need_platform_repo(repo)
    out = check(repo) if args.check else refresh(repo, since=args.since, reason=args.reason)
    for line in out.lines:
        print(line)
    return out.code


def main(argv: list[str]) -> int:
    p = argparse.ArgumentParser(prog="cplat platform gate-samples", description="Refresh the captured gate samples (spec 298).")
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("refresh", help="nothing, a restamp or a capture, whichever the change needs")
    r.add_argument("--check", action="store_true", help="only say whether a capture is possible here")
    r.add_argument("--since", help="a commit whose workflow the samples match")
    r.add_argument("--reason", help="why the change cannot affect the samples")
    ls = sub.add_parser("leftovers", help="list or remove capture repositories a failed run left behind")
    ls.add_argument("--json", action="store_true")
    ls.add_argument("--remove", metavar="OWNER/NAME")
    args = p.parse_args(argv)
    try:
        return _refresh_cli(args) if args.cmd == "refresh" else _leftovers(args)
    except PlatformError as e:
        print(f"ERROR: {gh.mask(str(e))}", file=sys.stderr)
        return 2
