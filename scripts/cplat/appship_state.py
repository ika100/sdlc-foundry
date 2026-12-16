"""`cplat system ship` state (spec 097): the product run's state file, start checks, resume, escalate, finish, run record
and the Stop hook gate. Scheduling is in appship_sched, merging in appship_merge, rendering in appship_report."""
from __future__ import annotations

import contextlib
import datetime as dt
import fcntl
import io
import json
import re
from collections.abc import Callable, Iterator
from pathlib import Path

import yaml

import budget
import gitops
import model
import runs
import ship
import stopgate
import spec as specmod
import waits
import core
from core import PlatformError, run

PHASES = ["plan", "publish", "repos", "complete", "done"]
STATE_FILE = "cplat-app-ship.json"
STATE_LOCK = "cplat-app-ship.state.lock"
DEFAULT_MAX = 3
PASSED = ("passed", "pinned", "done-before")   # pinned: in the joint dev PR (spec 144)


def slug(repo: Path) -> str | None:
    """owner/name from the configured origin URL (not `get-url`, which applies `insteadOf` rewrites)."""
    url = run(["git", "config", "--get", "remote.origin.url"], cwd=repo, check=False).stdout.strip()
    found = core.parse_remote(url)             # any GitHub host (#1358)
    return found[1] if found else runs.repo_slug(repo)


# ---------------- state file ----------------

def common_dir(repo: Path) -> Path:
    """The repo's shared git dir: only for what must span every checkout (the gitops merge slot)."""
    out = run(["git", "rev-parse", "--git-common-dir"], cwd=repo, check=False).stdout.strip()
    if not out:
        raise PlatformError(f"{repo} is not a git repository")
    return (Path(out) if Path(out).is_absolute() else Path(repo) / out).resolve()


def git_dir(repo: Path) -> Path:
    return ship.state_path(repo).parent


def state_path(repo: Path) -> Path:
    return git_dir(repo) / STATE_FILE


def load_state(repo: Path) -> dict | None:
    f = state_path(repo)
    if not f.is_file():
        return None
    try:
        return json.loads(f.read_text())
    except ValueError:
        return None


def _ensure_run(repo: Path, st: dict) -> str | None:
    rid = st.get("run_id")
    if rid and (st.get("recorded") or runs.active(rid) is not None):
        return rid
    st["run_id"] = runs.start("product-ship", repo=slug(repo), spec=st.get("spec"), run_id=rid,
                              started_at=ship._utc_iso(st.get("started")))
    return st["run_id"]


def _fields(st: dict) -> dict:
    return {"ships": list(st.get("ships") or []), "repos": {i: r.get("state") for i, r in (st.get("repos") or {}).items()}}


def _record(repo: Path, st: dict) -> None:
    """Spec 087: one end record (none at the start). Never raises."""
    rid = _ensure_run(repo, st)
    if not rid or st.get("recorded"):
        return
    runs.phase(rid, st["phase"])
    if st.get("escalated"):
        runs.finish(rid, "escalated", escalation={"reason": st["escalated"], "cause": st.get("cause") or "unknown"}, fields=_fields(st))
        st["recorded"] = True
    elif st["phase"] == "done":
        runs.finish(rid, "done", fields=_fields(st))
        st["recorded"] = True


def save_state(repo: Path, st: dict) -> None:
    try:
        _record(repo, st)
    except Exception:  # noqa: BLE001  (recording never changes a run)
        pass
    st["updated"] = dt.datetime.now().isoformat(timespec="seconds")
    state_path(repo).write_text(json.dumps(st, indent=2) + "\n")


def require_state(repo: Path) -> dict:
    st = load_state(repo)
    if not st:
        raise PlatformError("no product ship run in this repo", hint="start one with `/system:ship <spec>` (cplat system ship start <spec>)")
    return st


@contextlib.contextmanager
def _locked(repo: Path) -> Iterator[None]:
    with open(git_dir(repo) / STATE_LOCK, "a") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)


def update(repo: Path, fn: Callable[[dict], None]) -> dict:
    """Load, apply `fn`, save, holding the state lock (parallel repo ships write the same file)."""
    with _locked(repo):
        st = require_state(repo)
        fn(st)
        save_state(repo, st)
        return st


# ---------------- plan ----------------

def plan_path(repo: Path, spec_id: str) -> Path:
    return repo / "docs" / "plan" / f"{spec_id}.md"


def plan_meta(repo: Path, spec_id: str) -> dict:
    f = plan_path(repo, spec_id)
    if not f.is_file():
        return {}
    m = specmod.FRONT.match(f.read_text())
    try:
        meta = yaml.safe_load(m.group(1)) if m else None
    except yaml.YAMLError:
        return {}
    return meta if isinstance(meta, dict) else {}


def plan_repos(repo: Path, spec_id: str) -> list[dict]:
    return [{**r, "shape": core.registry.canonical(r["shape"])} if isinstance(r.get("shape"), str) else r
            for r in plan_meta(repo, spec_id).get("repos") or [] if isinstance(r, dict) and r.get("id")]   # spec 248: the shape formerly called gitops-app reads as system


def refresh_repos(repo: Path, st: dict) -> None:
    """`repos` from the plan: `done: true` is past its gate (done-before); existing entries keep their state."""
    repos = st.setdefault("repos", {})
    for r in plan_repos(repo, st["spec"]):
        e = repos.setdefault(r["id"], {"state": "done-before" if r.get("done") else "ready"})
        e["shape"] = r.get("shape")
        e["depends_on"] = list(r.get("depends_on") or [])


# ---------------- start ----------------

def services(repo: Path) -> list[str]:
    if not any((repo / "applications").glob("*/system.yaml")):
        return []
    f = gitops.find_app(repo) / "system.yaml"
    try:
        doc = yaml.safe_load(f.read_text()) or {}
    except (OSError, yaml.YAMLError):
        return []
    return [c.name for c in model.build(doc, f.parent.name).components]


def resolve_context(repo: Path, context: str | None) -> str:
    refusal = PlatformError("no kube context for the product's cluster",
                            hint="pass --context <name> or select it: kubectl config use-context <name>; "
                                 "no cluster yet: devbox run cluster-up starts the local one")
    ctx = context
    if not ctx:
        cur = run(["kubectl", "config", "current-context"], check=False)
        ctx = cur.stdout.strip() if cur.returncode == 0 else ""
    if not ctx:
        raise refusal
    apps = run(["kubectl", "--context", ctx, "-n", "argocd", "get", "applications", "-o", "name"], check=False)
    if apps.returncode != 0:
        raise refusal
    names = {ln.strip().rsplit("/", 1)[-1] for ln in apps.stdout.splitlines() if ln.strip()}
    svcs = services(repo)
    if svcs and not any(f"{s}-dev" in names for s in svcs):
        raise refusal
    return ctx


def _open_budget(repo: Path, st: dict, options: dict) -> None:
    """Spec 102: the product run owns the budget of its repo ships: the ship defaults times the plan's repos."""
    budget.open_root(st.get("run_id"), budget.work_key(repo, st["spec"], st["spec"]), ships=len(plan_repos(repo, st['spec'])), options=options, repo=repo)
    # spec 131: one placeholder part per repo ship (the repo ship's `phase build` rescales it); they replace the `F x ships`
    # placeholder of open_root, and the gitops entry keeps the part of its own spec
    entry, org = budget.repo_key(repo), slug(repo).split("/")[0]
    parts = {f"{org}/{r['id']}:*": dict(budget.defaults(repo)) for r in plan_repos(repo, st["spec"]) if f"{org}/{r['id']}" != entry}
    budget.add_parts(st.get("run_id"), parts, replace=f"{entry}:*")


UNTIL = ("repos",)


def start(repo: Path, ref: str, max_: int | None = None, context: str | None = None,
          budget_options: list[str] | dict | None = None, until: str | None = None, preflight: bool = True) -> dict:
    import shapecmd
    options = budget.parse_options(budget_options)
    try:
        shape = shapecmd.route(repo)["shape"]
    except PlatformError:
        shape = "unknown"
    if shape != "system":
        raise PlatformError(f"this is a {shape} repo: a component spec ships with /component:ship <spec>", hint=f"/component:ship {ref}")
    sp = specmod.find(repo, ref)
    if sp.status not in {"approved", "building"}:
        raise PlatformError(f"{sp.id} is '{sp.status}'; only an approved product spec is shipped",
                            hint=f"/system:spec approve {sp.number}")
    st = load_state(repo)
    until = until or (st.get("until") if st and st.get("spec") == sp.id else None)
    if until is not None and until not in UNTIL:
        raise PlatformError(f"--until {until}: unknown stop point", hint="--until repos")
    # spec 156 (AC-156.3): a run that stops after the repos never lands, so it needs no cluster
    ctx = None if until == "repos" else resolve_context(repo, context or (st.get("context") if st and st.get("spec") == sp.id else None))
    if st and st["spec"] != sp.id and st["phase"] != "done" and not st.get("escalated"):
        raise PlatformError(f"another product ship run is in progress: {st['spec']} (phase {st['phase']})",
                            hint="finish it with `cplat system ship finish`")
    if preflight and plan_path(repo, sp.id).is_file():      # #1371: every repo's setup at once, before any repo starts
        import appship_preflight
        if appship_preflight.enabled() and (found := appship_preflight.problems(repo, sp.id)):
            raise PlatformError(f"preflight: {len(found)} problem(s) before any repo starts:\n" + "\n".join(f"  {ln}" for ln in found),
                                hint=f"fix them, then run the start again (skip the check: --no-preflight or {appship_preflight.SWITCH}=0)")
    origin = slug(repo)
    if st and st["spec"] == sp.id:
        if st.get("escalated"):                # spec 087: a resumed escalated run is a new run
            st["run_id"] = runs.start("product-ship", repo=origin, spec=sp.id, resumes=st.get("run_id"))
            st["recorded"] = False
        st["escalated"] = st["cause"] = None
        st.pop("held_stop", None)
        stopgate.claim(st, stopgate.session_of_env())
        st["context"] = ctx
        st["until"] = until
        if max_:
            st["max"] = max_
        for r in st.get("repos", {}).values():
            if r.get("state") == "escalated" and r.get("questions"):
                r.pop("held", None)    # #957: its questions wait for the user's answer: `next` asks `answer` again, `repo resume` takes it
            elif r.get("state") == "escalated":
                r["state"] = "ready"
                r.pop("reason", None)
                r.pop("cause", None)
                r.pop("held", None)
                r.pop("questions", None)
        refresh_repos(repo, st)
        if "joint" not in st:
            import appship_joint
            st["joint"] = appship_joint.supported(repo)
        with _locked(repo):
            save_state(repo, st)
        _open_budget(repo, st, options)
        return st
    import appship_joint
    joint = appship_joint.supported(repo)        # spec 144: one dev PR per system spec, kept for the whole run
    phase = "publish" if plan_path(repo, sp.id).is_file() else "plan"
    st = {"spec": sp.id, "phase": phase, "max": max_ or DEFAULT_MAX, "context": ctx, "recorded": False,
          "started": dt.datetime.now().isoformat(timespec="seconds"), "escalated": None, "cause": None,
          "repos": {}, "ships": [], "waiting": [], "gitops_merged": [], "joint": joint, "until": until}
    stopgate.claim(st, stopgate.session_of_env())
    if st["phase"] != "plan":
        refresh_repos(repo, st)
    state_path(repo).parent.mkdir(parents=True, exist_ok=True)
    with _locked(repo):
        save_state(repo, st)
    _open_budget(repo, st, options)
    return st


def set_phase(repo: Path, phase: str) -> dict:
    if phase not in PHASES:
        raise PlatformError(f"unknown phase '{phase}'", hint="one of " + ", ".join(PHASES))

    def change(st: dict) -> None:
        st["phase"] = phase
        if phase != "plan":
            refresh_repos(repo, st)
    return update(repo, change)


# ---------------- escalate / finish ----------------

def escalate(repo: Path, reason: str, cause: str | None = None, keep_cause: bool = False) -> dict:
    """End the run escalated. The cause is the escalated repo's when there is one (spec 097, AC-097.12),
    unless `keep_cause` (the Stop hook's no-progress escalation, AC-126.7) keeps the given one."""
    def change(st: dict) -> None:
        bad = next(((i, r) for i, r in st.get("repos", {}).items() if r.get("state") == "escalated"), None)
        why, final = reason, ship._coerce_cause(cause)[0]
        if bad:
            if bad[1].get("cause") and not keep_cause:
                final = bad[1]["cause"]
            if cause is None and not reason.startswith(bad[0]):
                why = f"{bad[0]}: {reason}"
        st["escalated"] = why
        st["cause"] = final
        # #1372: the run stops only because every repo left is held for the person (the `escalate` action, no --cause):
        # `repo resume` of a held repo takes the answer and the run goes on
        repos = (st.get("repos") or {}).values()
        esc = [r for r in repos if r.get("state") == "escalated"]
        held = (cause is None and bool(esc) and all(r.get("held") for r in esc)
                and not any(r.get("state") == "running" for r in repos))
        if held:
            st["held_stop"] = True
        else:
            st.pop("held_stop", None)
    st = update(repo, change)
    budget.snapshot(repo, st.get("phase") or "none", st.get("escalated") or reason, [])   # spec 102: local only
    return st


def finish(repo: Path) -> Path:
    f = state_path(repo)
    with _locked(repo):
        st = require_state(repo)
        if not st.get("recorded"):
            runs.finish(st.get("run_id"), "abandoned", fields=_fields(st))
        done = f.with_name(f"cplat-app-ship-{st['spec']}-{dt.datetime.now():%Y%m%d%H%M%S}.json")
        f.rename(done)
    return done


# ---------------- describe / Stop hook ----------------

def next_step(st: dict) -> str:
    sid = st["spec"]
    if st.get("driver") and st["phase"] != "done":      # spec 216: the driver works the run, the session waits for it
        return "`cplat system ship wait`, then act on its result as /system:ship says"
    return {
        "plan": f"plan the product unattended (/system:plan {sid}), then `cplat system ship phase publish`",
        "publish": "publish the spec and plan: `cplat system ship publish`",
        "repos": "`cplat system ship next --json`, then start the repos it lists (`cplat system ship repo start <id>`) "
                 "and read each result (`cplat system ship repo result <id>`); when it answers `answer`: `cplat system ship repo resume <id> --answer '<text>'` or `repo hold <id>`; when it answers `land`: `cplat system ship land`",
        "complete": "`cplat system ship complete`, print its report, then `cplat system ship finish`",
        "done": "nothing: the run is finished (`cplat system ship finish`)",
    }[st["phase"]]


def describe(st: dict) -> str:
    head = f"product ship {st['spec']}: phase {st['phase']}" + (f" — ESCALATED: {st['escalated']}" if st.get("escalated") else "")
    lines = [head]
    lines.append(f"  session: {st['owner']}" if st.get("owner")
                 else f"  session: none (resume with /system:ship {st['spec']} to own the run)")
    if st.get("context"):
        lines.append(f"  context: {st['context']}")
    lines.append(f"next: {next_step(st)}")
    return "\n".join(lines)


def _code_red(repo: Path) -> bool:
    """Product code-red evidence: the open PR of the current branch has a red required check. A gh failure is not red."""
    view = run(["gh", "pr", "view", "--json", "url,state"], cwd=repo, check=False)
    if view.returncode != 0:
        return False
    try:
        info = json.loads(view.stdout or "{}")
    except ValueError:
        return False
    if not isinstance(info, dict) or info.get("state") != "OPEN" or not info.get("url"):
        return False
    checks = run(["gh", "pr", "checks", info["url"], "--required", "--json", "bucket"], cwd=repo, check=False)
    if checks.returncode != 0:
        return False
    try:
        rows = json.loads(checks.stdout or "[]")
    except ValueError:
        return False
    return any(isinstance(r, dict) and r.get("bucket") in {"fail", "cancel"} for r in rows)


def _mark(repo: Path, st: dict) -> dict:
    head = run(["git", "rev-parse", "HEAD"], cwd=repo, check=False).stdout.strip() or None
    repos = {i: r.get("state") for i, r in sorted((st.get("repos") or {}).items())}
    # spec 155 (AC-155.4): a commit or a phase change in a running repo's own session is progress of the system ship
    for i, r in sorted((st.get("repos") or {}).items()):
        clone = Path(r["clone"]) if r.get("state") == "running" and r.get("clone") and r.get("shape") != "system" else None
        if clone is not None and clone.is_dir():
            sh = ship.load_state(clone) or {}
            at = run(["git", "rev-parse", "HEAD"], cwd=clone, check=False).stdout.strip()
            repos[i] = f"running {sh.get('phase') or '-'} {at[:12]}"
    phase = f"{st['phase']} {json.dumps(repos)}"
    if st.get("driver"):                                # spec 216: the driver's ended steps are progress
        import appship_driver
        steps = (appship_driver.progress(repo, st) or {}).get("steps") or []
        phase += f" driver {sum(1 for x in steps if isinstance(x, dict) and x.get('ended'))}"
    return {"head": head, "phase": phase}


def gate(repo: Path, hook_input: dict) -> dict | None:
    """None lets the session stop; a dict is the hook's JSON answer (spec 126: the same stop rules as the component gate)."""
    try:
        st = load_state(repo)
    except PlatformError:
        return None
    if not st or st.get("escalated") or st["phase"] == "done":
        return None
    session = str(hook_input.get("session_id") or "").strip() or None
    spec_id, phase = st["spec"], st["phase"]
    command = f"/system:ship {spec_id}"
    if not st.get("owner"):
        return {"systemMessage": f"product ship {spec_id}: unfinished in phase {phase}, no session owns it; resume it with {command}"}
    if session != st["owner"]:
        return None
    mark = _mark(repo, st)
    running = stopgate.running_agents(hook_input)
    waiting = waits.live(repo, session)
    box: dict = {}

    def change(s: dict) -> None:
        box["verdict"] = stopgate.check(s, session, mark, running, waiting)

    st = update(repo, change)
    verdict = box["verdict"]
    if verdict.action == "wait":                   # #496: a background agent at work is progress
        return {"systemMessage": f"product ship {spec_id}: waiting for {running} background agent(s) in phase {phase}"}
    if verdict.action == "waiting":                # AC-202.1
        return stopgate.waiting_message(f"ship {spec_id}", verdict.waiting.split(", "), f"in phase {phase}")
    if verdict.action == "escalate":
        message = stopgate.last_message(hook_input)
        reason = stopgate.no_progress_reason(phase, message)
        with contextlib.redirect_stderr(io.StringIO()):     # the hook's output is its answer only
            escalate(repo, reason, stopgate.cause(message, _code_red(repo)), keep_cause=True)
        return {"systemMessage": f"product ship {spec_id}: escalated ({reason}); resume it with {command}"}
    text = [f"The product ship of {spec_id} is not finished (phase {phase}, stops without progress: {verdict.no_progress}/2).",
            f"Next: {next_step(st)}."]
    text += ["Keep going. Only if a rule needs the user (a question of a repo spec, a conflict, a decision the spec does not answer) "
            "or the user asked you to stop: run `cplat system ship escalate '<reason>' --cause <platform|code|decision|environment>`, then stop."]
    return {"decision": "block", "reason": "\n".join(text)}


_ID = re.compile(r"^[a-z0-9][a-z0-9._-]*$")


def valid_id(repo_id: str) -> str:
    if not _ID.match(repo_id):
        raise PlatformError(f"'{repo_id}' is not a repo id")
    return repo_id
