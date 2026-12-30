"""Spec 291 (AC-291.1, AC-291.4, AC-291.6, AC-291.7): one comparison run from a fresh clone to a reset sample.

  start_rev(task, setup) -> str            the revision the sample starts at (root commit, pin, or adoption commit)
  plan_run(task, setup, run_id) -> RunPlan everything the command adds and a session can see (printed by --dry-run)
  prepare(plan) -> keep                    sample reset, fresh clone, setup files; `keep` is what reset leaves alone
  launch(plan, rid) -> SessionResult       the session(s) with the 240 min / USD 15 limits
  new_pr(plan, keep), open_prs(plan, keep) the pull request(s) the session opened
  person_needed(result, pr) -> (yes|no, reason)
  reset(plan, keep)                        the sample back to the start revision

`run(cmd, cwd)` is the seam of every git and gh call (tests replace it). A failing git or gh call raises RuntimeError with the
reason; the command records it as `GitHub: <reason>`.
"""
from __future__ import annotations

import datetime
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path

import compare_loaded
import compare_tasks
import core
import runs
import runs_usage
import transcripts
from compare_tasks import Task
from core import PlatformError

LIMIT_MINUTES = 240.0
LIMIT_COST = 15.0
POLL_SECONDS = 30.0
KILL_GRACE = 30.0
MAINTAINER = ("Maintainer", "maintainer@users.noreply.github.com")
ADOPT_DATE = "2026-01-01T00:00:00+00:00"
ADOPT_MESSAGE = "chore: add the project setup files"
RUN_ID = "<run id>"
AGENTS_SECTION = "## Claude Code agents"
SHAPE = "service-python"

_START: dict[tuple[str, bool], str] = {}
_SETTINGS: dict[str, str] = {}


def run(cmd: list[str], cwd: Path | str | None = None) -> tuple[int, str, str]:   # tests replace this
    """One git or gh call; a dropped network is retried as in `core.run`."""
    try:
        p = core.run([str(c) for c in cmd], cwd=cwd, check=False, timeout=300)
    except (OSError, subprocess.SubprocessError, core.PlatformError) as e:
        return 127, "", f"{type(e).__name__}: {e}"
    return p.returncode, p.stdout, p.stderr


def _why(out: str, err: str) -> str:
    lines = [ln.strip() for ln in (err or out or "").strip().splitlines() if ln.strip()]
    return (lines[-1] if lines else "no output")[:200]


def _ok(cmd: list[str], cwd: Path | str | None = None) -> str:
    code, out, err = run(cmd, cwd)
    if code != 0:
        raise RuntimeError(f"`{' '.join(str(c) for c in cmd[:3])}` failed: {_why(out, err)}")
    return out


def url_of(repo: str) -> str:
    return f"https://github.com/{repo}"


@dataclass
class RunPlan:
    task: Task
    setup: str
    run_id: str
    model: str = ""
    repo: str = ""
    description: str = ""
    folder: Path = Path()
    clone: Path = Path()
    checkout: Path = Path()
    start_rev: str = ""
    rules: dict = field(default_factory=dict)
    plugins: list[str] = field(default_factory=list)
    number: int = 0
    prompts: list[tuple[str, str]] = field(default_factory=list)
    env_added: dict[str, str] = field(default_factory=dict)
    folders: list[str] = field(default_factory=list)
    commits: list[dict] = field(default_factory=list)

    @property
    def light_plugin(self) -> Path:
        return self.folder / "plugin" / "shared"


@dataclass
class SessionResult:
    setup: str
    logs: list[Path] = field(default_factory=list)
    minutes: float = 0.0
    cost_usd: float | None = None
    limit: bool = False
    escalated: bool = False
    cause: str | None = None          # `usage limit` or `network` (compare_loaded.end_cause)
    failed: bool = False              # a session that stopped without an end cause, limit or escalation
    detail: str | None = None


# ---- the start revision -----------------------------------------------------------------------------------------------------

def _git_env(*cmd: str) -> list[str]:
    """`git` with the fixed identity and dates of the adoption commit (the seam `run` has no environment)."""
    return ["env", f"GIT_AUTHOR_DATE={ADOPT_DATE}", f"GIT_COMMITTER_DATE={ADOPT_DATE}", "git", "-c", f"user.name={MAINTAINER[0]}",
            "-c", f"user.email={MAINTAINER[1]}", "-c", "commit.gpgsign=false", *cmd]


def _adopt(task: Task, work: Path) -> str:
    """The pinned original plus the adoption patch as one reproducible commit; returns its id."""
    _ok(["git", "checkout", "--quiet", "--detach", task.sample["rev"]], work)
    _ok(["git", "apply", "--index", str(task.adoption)], work)
    _ok(_git_env("commit", "--quiet", "-m", ADOPT_MESSAGE), work)
    return _ok(["git", "rev-parse", "HEAD"], work).strip()


def _build_start(task: Task, setup: str, work: Path) -> str:
    _ok(["git", "clone", "--quiet", url_of(task.sample["repo"]), str(work)])
    if task.kind == "todo-api":
        roots = _ok(["git", "rev-list", "--max-parents=0", "HEAD"], work).split()
        if len(roots) != 1:
            raise PlatformError(f"sample {task.sample['repo']} has {len(roots)} root commits, not one")
        tree = _ok(["git", "rev-parse", f"{roots[0]}^{{tree}}"], work).strip()
        if tree != task.sample["tree"]:
            raise PlatformError(f"the first commit of {task.sample['repo']} has the tree {tree[:7]}, not {task.sample['tree'][:7]}")
        settings = work / ".claude" / "settings.json"
        _SETTINGS[task.name] = settings.read_text() if settings.is_file() else ""
        return roots[0]
    if setup == "plain" or not task.adoption:
        rev = task.sample["rev"]
        _ok(["git", "rev-parse", "--verify", f"{rev}^{{commit}}"], work)
        return rev
    return _adopt(task, work)


def start_rev(task: Task, setup: str = "plain") -> str:
    """Root commit of the `todo-api` copy (checked against `tree`), the pin for `existing-change` in `plain`, the adoption commit
    in `light` and `full`."""
    key = (task.name, setup != "plain" and bool(task.adoption))
    if key not in _START:
        with tempfile.TemporaryDirectory() as tmp:
            _START[key] = _build_start(task, setup, Path(tmp) / "seed")
    return _START[key]


# ---- the plan ---------------------------------------------------------------------------------------------------------------

def _patch_settings(patch: Path) -> str:
    """The text of `.claude/settings.json` that an adoption patch adds."""
    out: list[str] = []
    inside = False
    for line in patch.read_text().splitlines():
        if line.startswith("diff --git"):
            inside = line.endswith("b/.claude/settings.json")
        elif inside and line.startswith("+") and not line.startswith("+++"):
            out.append(line[1:])
    return "\n".join(out)


def _settings_text(task: Task, rev: str) -> str:
    if task.adoption:
        return _patch_settings(Path(task.adoption))
    if task.name in _SETTINGS:
        return _SETTINGS[task.name]
    code, out, _ = run(["git", "show", f"{rev}:.claude/settings.json"])
    return out if code == 0 else ""


def parse_settings(text: str) -> tuple[dict, list[str]]:
    """(permissions, names of the enabled plugins) of a settings.json text."""
    try:
        data = json.loads(text) if text.strip() else {}
    except ValueError:
        data = {}
    data = data if isinstance(data, dict) else {}
    rules = data.get("permissions") if isinstance(data.get("permissions"), dict) else {}
    enabled = data.get("enabledPlugins") if isinstance(data.get("enabledPlugins"), dict) else {}
    return rules, [str(k).split("@")[0] for k, v in enabled.items() if v is True]


def _spec_number(repo: str, rev: str) -> int:
    code, out, _ = run(["gh", "api", f"repos/{repo}/contents/docs/specs?ref={rev}"])
    try:
        names = [str(i.get("name")) for i in json.loads(out) if isinstance(i, dict)] if code == 0 else []
    except ValueError:
        names = []
    numbers = [int(m.group(1)) for n in names if (m := re.match(r"(\d+)", n))]
    return max(numbers, default=0) + 1


def _description(repo: str) -> str:
    code, out, _ = run(["gh", "repo", "view", repo, "--json", "description"])
    try:
        return str(json.loads(out).get("description") or "") if code == 0 else ""
    except (ValueError, AttributeError):
        return ""


def _plugin_dirs(plan: RunPlan) -> list[str]:
    names = list(dict.fromkeys([*plan.plugins, "component"]))
    return [str(plan.checkout / "plugins" / n) for n in names if (plan.checkout / "plugins" / n).is_dir()]


def plan_run(task: Task, setup: str, run_id: str, model: str = "") -> RunPlan:
    checkout = core.PLATFORM_ROOT
    repo = task.sample["repo"]
    rev = start_rev(task, setup)
    rules, plugins = parse_settings(_settings_text(task, rev))
    folder = runs.state_dir() / "work" / run_id
    plan = RunPlan(task=task, setup=setup, run_id=run_id, model=model, repo=repo, description=_description(repo), folder=folder,
                   clone=folder / repo.split("/")[-1], checkout=checkout, start_rev=rev, rules=rules, plugins=plugins)
    plan.number = _spec_number(repo, rev) if setup == "full" else 0
    plan.prompts = compare_tasks.prompts(task, setup, plan.number)
    plan.env_added = {"CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1"}
    if setup in ("light", "full"):
        plan.env_added |= {"CPLAT_RUN_PARENT": RUN_ID, "CPLAT_PLATFORM": str(checkout)}
        if task.adoption:
            plan.commits.append({"sha": rev, "message": ADOPT_MESSAGE, "author": f"{MAINTAINER[0]} <{MAINTAINER[1]}>"})
    if setup == "light":
        plan.folders = [str(plan.light_plugin)]
    if setup == "full":
        plan.env_added["CPLAT_USAGE_LIMIT_END"] = "1"
        plan.folders = _plugin_dirs(plan)
        plan.commits.append({"sha": None, "message": f"docs(spec): {plan.number:03d}-{task.name}",
                             "author": f"{MAINTAINER[0]} <{MAINTAINER[1]}>"})
    return plan


# ---- the sample and the clone -----------------------------------------------------------------------------------------------

def _heads(url: str, cwd: Path) -> list[str]:
    lines = _ok(["git", "ls-remote", "--heads", url], cwd).splitlines()
    return [ln.split()[-1] for ln in lines if ln.split()]


def _numbers(repo: str) -> list[int]:
    try:
        prs = json.loads(_ok(["gh", "pr", "list", "--repo", repo, "--state", "open", "--json", "number", "--limit", "100"]) or "[]")
    except ValueError:
        prs = []
    return [p["number"] for p in prs if isinstance(p, dict) and isinstance(p.get("number"), int)] if isinstance(prs, list) else []


def _reset_remote(repo: str, rev: str, cwd: Path, keep: dict | None = None) -> None:
    """Close the open PRs (deleting their branches), delete the other branches, force `main` to `rev` and check it, as
    `runs_bench.reset_sample` does, through this module's seam."""
    url = url_of(repo)
    keep_prs, keep_refs = (keep or {}).get("prs", set()), (keep or {}).get("refs", set())
    for number in _numbers(repo):
        if number not in keep_prs:
            _ok(["gh", "pr", "close", str(number), "--repo", repo, "--delete-branch"])
    for ref in _heads(url, cwd):
        if ref.startswith("refs/heads/") and ref != "refs/heads/main" and ref not in keep_refs:
            _ok(["git", "push", url, "--delete", ref], cwd)
    _ok(["git", "push", "--force", url, f"{rev}:refs/heads/main"], cwd)
    now = _ok(["git", "ls-remote", url, "refs/heads/main"], cwd).split()
    if now and now[0] != rev:
        raise RuntimeError(f"main of {repo} is not at {rev[:7]} after the reset")


def _named(line: str, names: list[str]) -> bool:
    if compare_tasks.SLASH_RE.search(line):
        return True
    return bool(names) and re.search(rf"(?<![\w:/.-])/?(?:{'|'.join(map(re.escape, names))}):[A-Za-z][\w-]*", line) is not None


def rewrite_claude_md(text: str, names: list[str]) -> str:
    """CLAUDE.md without the `## Claude Code agents` section and without any line naming a command or an agent."""
    out: list[str] = []
    skip = False
    for line in text.splitlines(keepends=True):
        if line.startswith("## "):
            skip = line.strip() == AGENTS_SECTION
        if not skip and not _named(line, names):
            out.append(line)
    if any(_named(line, names) for line in out):
        raise PlatformError("CLAUDE.md still names a command or an agent after the rewrite")
    return "".join(out)


def _hide(clone: Path, rel: str) -> None:
    run(["git", "update-index", "--skip-worktree", rel], clone)   # a path that is not tracked needs no mark


def _remove_claude_files(clone: Path, keep_md: str | None) -> None:
    """Deletes `.claude/` and CLAUDE.md (or rewrites it to `keep_md`), each marked skip-worktree: no commit, no trace in git status."""
    folder = clone / ".claude"
    if folder.is_dir():
        for p in sorted(folder.rglob("*")):
            if p.is_file():
                _hide(clone, p.relative_to(clone).as_posix())
        shutil.rmtree(folder)
    md = clone / "CLAUDE.md"
    if md.exists():
        _hide(clone, "CLAUDE.md")
        if keep_md is None:
            md.unlink()
        else:
            md.write_text(keep_md)


def _build_light_plugin(plan: RunPlan) -> None:
    root = plan.light_plugin
    (root / ".claude-plugin").mkdir(parents=True)
    (root / ".claude-plugin" / "plugin.json").write_text(json.dumps({"name": "shared", "version": "1.0.0",
                                                                      "description": "Shared tools"}, indent=2) + "\n")
    (root / "bin").mkdir()
    shutil.copy2(plan.checkout / "plugins" / "shared" / "bin" / "cplat", root / "bin" / "cplat")
    merged: dict[str, list] = {}
    for name in plan.plugins:
        path = plan.checkout / "plugins" / name / "hooks" / "hooks.json"
        if path.is_file():
            for event, entries in (json.loads(path.read_text()).get("hooks") or {}).items():
                merged.setdefault(event, []).extend(entries)
    (root / "hooks").mkdir()
    (root / "hooks" / "hooks.json").write_text(json.dumps({"hooks": merged}, indent=2) + "\n")


def _commit_spec(plan: RunPlan) -> None:
    clone = plan.clone
    number = compare_tasks.next_number(clone)
    if number != plan.number:
        plan.number = number
        plan.prompts = compare_tasks.prompts(plan.task, plan.setup, number)
    slug = f"{number:03d}-{plan.task.name}"
    target = clone / "docs" / "specs" / slug / "spec.md"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(compare_tasks.spec_text(plan.task, number, slug, SHAPE))
    _ok(["git", "add", "docs/specs"], clone)
    _ok(["git", "-c", f"user.name={MAINTAINER[0]}", "-c", f"user.email={MAINTAINER[1]}", "-c", "commit.gpgsign=false",
         "commit", "--quiet", "-m", f"docs(spec): {slug}"], clone)


def prepare(plan: RunPlan) -> dict:
    """Remote `main` to the start revision, a fresh clone, the setup's files. Returns `keep` for `new_pr` and `reset`.
    Raises RuntimeError (git or gh failed) or PlatformError (the setup cannot be built)."""
    url = url_of(plan.repo)
    with tempfile.TemporaryDirectory() as tmp:       # a local repo that has the start revision, only to push it
        seed = Path(tmp) / "seed"
        _ok(["git", "clone", "--quiet", url, str(seed)])
        if plan.setup != "plain" and plan.task.adoption:
            _adopt(plan.task, seed)
        _reset_remote(plan.repo, plan.start_rev, seed)
    if plan.folder.exists():
        shutil.rmtree(plan.folder)
    plan.folder.mkdir(parents=True)
    _ok(["git", "clone", "--quiet", url, str(plan.clone)])
    head = _ok(["git", "rev-parse", "HEAD"], plan.clone).strip()
    if head and head != plan.start_rev:
        raise RuntimeError(f"the clone is at {head[:7]}, not at the start revision {plan.start_rev[:7]}")
    names = sorted(p.name for p in (plan.checkout / "plugins").iterdir() if p.is_dir())
    md = plan.clone / "CLAUDE.md"
    if plan.setup == "plain":
        _remove_claude_files(plan.clone, None)
    elif plan.setup == "light":
        _remove_claude_files(plan.clone, rewrite_claude_md(md.read_text(), names) if md.exists() else None)
        _build_light_plugin(plan)
    else:
        _commit_spec(plan)
    return {"prs": set(), "refs": set()}


# ---- the session ------------------------------------------------------------------------------------------------------------

def path_without_cplat(path: str) -> str:
    """PATH without every entry that holds a `cplat`; refused when `cplat` is still found."""
    entries = [d for d in path.split(os.pathsep) if d and not (Path(d) / "cplat").is_file()]
    cleaned = os.pathsep.join(entries)
    if shutil.which("cplat", path=cleaned):
        raise PlatformError("cplat is still on PATH after removing its folders")
    return cleaned


def added_env(plan: RunPlan, rid: str) -> dict[str, str]:
    return {k: (rid if v == RUN_ID else v) for k, v in plan.env_added.items()}


def session_env(plan: RunPlan, rid: str) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if k != "CPLAT_BENCHMARK"}
    env.update(added_env(plan, rid))
    if plan.setup == "plain":
        env["PATH"] = path_without_cplat(env.get("PATH", ""))
    return env


def claude_cmd(plan: RunPlan, prompt: str) -> list[str]:
    exe = os.environ.get("CPLAT_CLAUDE") or "claude"
    cmd = [shutil.which(exe) or exe, "-p", prompt, "--output-format", "stream-json", "--verbose", "--model", plan.model,
           "--permission-mode", "acceptEdits", "--setting-sources", "project", "--strict-mcp-config",
           "--mcp-config", json.dumps({"mcpServers": {}}), "--settings", json.dumps({"permissions": plan.rules})]
    if plan.setup == "light":
        cmd += ["--plugin-dir", str(plan.light_plugin)]
    return cmd


def cost_of(rid: str | None) -> float | None:   # tests replace this
    """The run's cost so far, from the transcripts of its clone (`runs_usage.for_run(peek=True)`); None when unknown."""
    try:
        rec = runs.active(rid)
        usage = runs_usage.for_run(rec, ended_at=runs._iso(runs.utcnow()), peek=True) if rec else None
    except Exception:  # noqa: BLE001  (a missing reading never ends a session)
        return None
    cost = ((usage or {}).get("totals") or {}).get("cost_usd")
    return float(cost) if isinstance(cost, (int, float)) else None


def clock() -> float:   # tests replace this
    return time.monotonic()


def _over(started: float, rid: str | None) -> bool:
    if (clock() - started) / 60 >= LIMIT_MINUTES:
        return True
    cost = cost_of(rid)
    return cost is not None and cost >= LIMIT_COST


def _stop(proc: subprocess.Popen) -> None:
    proc.terminate()
    try:
        proc.wait(timeout=KILL_GRACE)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait()


def _finish(rid: str | None, result: SessionResult, started: float) -> SessionResult:
    result.minutes = round((clock() - started) / 60, 2)
    result.cost_usd = cost_of(rid)
    result.cause = compare_loaded.end_cause(result.logs, runs.utcnow()) if result.logs else None
    return result


def _launch_claude(plan: RunPlan, rid: str | None) -> SessionResult:
    log = plan.folder / "session.jsonl"
    result = SessionResult(plan.setup, logs=[log])
    started = clock()
    cmd = claude_cmd(plan, plan.prompts[0][1])
    with open(log, "wb") as out, open(plan.folder / "session.err", "wb") as err:
        proc = subprocess.Popen(cmd, cwd=plan.clone, env=session_env(plan, rid or ""), stdout=out, stderr=err)   # noqa: S603
        while True:
            try:
                proc.wait(timeout=POLL_SECONDS)
                break
            except subprocess.TimeoutExpired:
                if _over(started, rid):
                    result.limit = True
                    _stop(proc)
                    break
    if not result.limit and proc.returncode not in (0, None):
        result.failed = True
        result.detail = f"claude exited with {proc.returncode}"
    return _finish(rid, result, started)


def _children(rid: str | None) -> list[dict]:
    """Finished runs that started inside run `rid` (their `parent`), newest last, from the local buffer and the store. Never raises."""
    found: dict[str, dict] = {}
    try:
        for r in runs._read_buffer():
            if isinstance(r, dict) and r.get("parent") == rid and r.get("run_id"):
                found[r["run_id"]] = r
    except Exception:  # noqa: BLE001
        pass
    try:
        import runs_report
        slug = runs.configured_repo()
        if slug:
            today = runs.utcnow().date()
            for r in runs_report.parse([t for _, t in runs.open_store(slug).read([today - datetime.timedelta(days=1), today])])[0]:
                if r.get("parent") == rid and r.get("run_id"):
                    found[r["run_id"]] = r
    except Exception:  # noqa: BLE001
        pass
    return sorted(found.values(), key=lambda r: str(r.get("started_at")))


def headless_outcome(rid: str | None) -> tuple[str | None, str | None]:
    """(outcome, stop_reason) of the newest finished `headless` run inside `rid`."""
    kids = [r for r in _children(rid) if r.get("kind") == "headless"]
    return (kids[-1].get("outcome"), kids[-1].get("stop_reason")) if kids else (None, None)


def _launch_full(plan: RunPlan, rid: str | None) -> SessionResult:
    import headless
    result = SessionResult(plan.setup)
    started = clock()
    env = added_env(plan, rid or "")
    saved = {k: os.environ.get(k) for k in (*env, "CPLAT_BENCHMARK")}
    os.environ.update(env)
    os.environ.pop("CPLAT_BENCHMARK", None)
    try:
        for name, prompt in plan.prompts:
            left = LIMIT_MINUTES - (clock() - started) / 60
            spent = cost_of(rid) or 0.0
            if left <= 0 or spent >= LIMIT_COST:
                result.limit = True
                break
            argv = ["--repo", str(plan.clone), "--setting-sources", "project", "--max-minutes", f"{left:.1f}",
                    "--budget", f"minutes={left:.1f}", "--budget", f"cost={LIMIT_COST - spent:.2f}", "--model", plan.model]
            for d in plan.folders:
                argv += ["--plugin-dir", d]
            try:
                code = headless.main([*argv, prompt])
            except Exception as e:  # noqa: BLE001  (the run ends invalid or failed, not the command)
                result.failed, result.detail = True, f"headless stopped with {type(e).__name__}: {e}"
                break
            outcome, stop = headless_outcome(rid)
            if stop == "budget" or (stop == "out of runs" and (clock() - started) / 60 >= LIMIT_MINUTES - 1):
                result.limit = True
                break
            if outcome == "escalated":
                result.escalated = True
                break
            if code != 0:
                result.failed, result.detail = True, f"step {name} did not finish"
                break
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    try:
        result.logs = sorted(headless.log_dir(plan.clone).glob("*.log"))
    except OSError:
        result.logs = []
    return _finish(rid, result, started)


def launch(plan: RunPlan, rid: str | None) -> SessionResult:
    """Starts the session(s) of `plan` in its clone and waits for them; ends them at 240 minutes or USD 15."""
    if rid:
        runs_usage.register(rid, mode="own", project_dir=str(runs_usage.projects_root() / transcripts.cwd_slug(plan.clone)))
    return _launch_full(plan, rid) if plan.setup == "full" else _launch_claude(plan, rid)


# ---- the pull request and the reset -----------------------------------------------------------------------------------------

def open_prs(plan: RunPlan, keep: dict) -> list[dict]:
    """The open PRs of the sample that `keep` does not list: `number`, `headRefOid`, `headRefName`."""
    out = _ok(["gh", "pr", "list", "--repo", plan.repo, "--state", "open", "--json", "number,headRefOid,headRefName", "--limit", "100"])
    try:
        prs = json.loads(out or "[]")
    except ValueError:
        prs = []
    return [p for p in prs if isinstance(p, dict) and isinstance(p.get("number"), int) and p["number"] not in keep.get("prs", set())] \
        if isinstance(prs, list) else []


def new_pr(plan: RunPlan, keep: dict) -> tuple[int, str] | None:
    """(number, head commit) of the newest PR the session opened, None when it opened none."""
    prs = open_prs(plan, keep)
    if not prs:
        return None
    pr = max(prs, key=lambda p: p["number"])
    return pr["number"], str(pr.get("headRefOid") or "")


def person_needed(result: SessionResult, pr: tuple[int, str] | None) -> tuple[str, str | None]:
    """AC-291.7: `escalated`, `limit` or `no PR`, checked in that order; a PR with failing tests needs no person."""
    if result.escalated:
        return "yes", "escalated"
    if result.limit:
        return "yes", "limit"
    if pr is None:
        return "yes", "no PR"
    return "no", None


def reset(plan: RunPlan, keep: dict) -> None:
    """Close the session's PRs, delete its branches and force `main` back to the start revision."""
    _reset_remote(plan.repo, plan.start_rev, plan.clone, keep)

