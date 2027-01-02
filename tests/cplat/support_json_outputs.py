"""Spec 263 and 265: the fixture documents of the six public `cplat --json` outputs and the claim and outcome (docs/JSON-OUTPUTS.md).

`documents(tmp_path, monkeypatch)` returns `{output name: [document, ...]}`, keyed by the names of `json_outputs.OUTPUTS`. Each document
is built by the real producer (`nextcmd.main`, `needs.collect`/`collect_repo`, `dispatch_view.status_doc`/`plan_doc`/`report_doc`,
`runlist.collect`) from isolated fixture inputs: state, run records and `gh` answers. Nothing is a hand-written JSON literal, so the
check sees what the commands print. State lives under `tmp_path`, the time is fixed, no `gh` and no network are reached.

Together, the documents of one output reach every field the page lists with a non-null value (the coverage guard of
`test_json_outputs_contract.py`); a new page row needs a fixture here that reaches it.
"""
from __future__ import annotations

import contextlib
import datetime as dt
import io
import json
import os
import subprocess
import types
from pathlib import Path

import yaml

NEXT, NEEDS, STATUS, PLAN, REPORT, RUNS = ("cplat next --json", "cplat needs --json", "cplat dispatch status --json",
                                           "cplat dispatch plan --json", "cplat dispatch report --json", "cplat runs --json")
SLUG = "acme/shop-api"
LOCAL_NOW = dt.datetime(2026, 11, 10, 12, 0, 0)                      # the dispatcher's clock (naive local time)
UTC_NOW = dt.datetime(2026, 11, 10, 12, 0, 0, tzinfo=dt.timezone.utc)  # the run store's clock
H, M, D = dt.timedelta(hours=1), dt.timedelta(minutes=1), dt.timedelta(days=1)


def _isolate(mp, root: Path) -> None:
    """State, config, home and run store under `root`; both clocks fixed."""
    import dispatch_state as ds
    import runs
    for name, sub in (("XDG_STATE_HOME", "state"), ("XDG_CONFIG_HOME", "config"), ("XDG_CACHE_HOME", "cache"), ("HOME", "home"),
                      ("CPLAT_RUNS_DIR", "runs")):
        (root / sub).mkdir(parents=True, exist_ok=True)
        mp.setenv(name, str(root / sub))
    mp.setattr(ds, "now", lambda: LOCAL_NOW)
    mp.setattr(runs, "utcnow", lambda: UTC_NOW)


def _git_repo(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-q", str(path)], check=True)
    subprocess.run(["git", "-C", str(path), "-c", "user.name=t", "-c", "user.email=t@t", "commit", "--allow-empty", "-qm", "init"], check=True)
    return path


def _policy(repo: Path, **raw):
    import dispatch_policy
    (repo / ".platform").mkdir(exist_ok=True)
    (repo / ".platform" / "dispatch.yml").write_text(yaml.safe_dump(raw))
    return dispatch_policy.load(repo)


def _readings(root: Path, five: float | None, week: float, age_min: int = 4, week_elapsed: float = 0.5, headless: bool = False) -> None:
    """`readings.json` in the documented format; a reading `age_min` minutes old, the week `week_elapsed` through."""
    at = LOCAL_NOW - age_min * M

    def point(used: float, resets: dt.datetime) -> dict:
        return {"at": int(at.timestamp()), "used": used, "resets_at": int(resets.timestamp()), **({"origin": "headless"} if headless else {})}
    five_pt, week_pt = point(five or 0.0, LOCAL_NOW + 3 * H), point(week, LOCAL_NOW + 7 * D * (1 - week_elapsed))
    usage = root / "state" / "sdlc-foundry" / "usage"
    usage.mkdir(parents=True, exist_ok=True)
    doc = {"schema": 1, "seven_day": {"last": week_pt, "history": [week_pt]}}
    if five is not None:                                       # None: no 5-hour reading yet (a first reading)
        doc["five_hour"] = {"last": five_pt, "history": [five_pt]}
    (usage / "readings.json").write_text(json.dumps(doc))


def _limit(root: Path) -> None:
    usage = root / "state" / "sdlc-foundry" / "usage"
    usage.mkdir(parents=True, exist_ok=True)
    (usage / "limit.json").write_text(json.dumps({"at": int((LOCAL_NOW - 5 * M).timestamp()), "until": int((LOCAL_NOW + 2 * H).timestamp()),
                                                  "reset_known": True, "message": "You've hit your session limit"}))


def _unit(key: str, **fields) -> dict:
    import dispatch_state as ds
    wt = ds.worktree_path(SLUG, key)
    wt.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-q", str(wt)], check=True)
    unit = {"unit": f"{key}.1", "item": ds.item_of(key), "key": key, "kind": "fix", "mode": "single", "branch": f"fix/{key}",
            "worktree": str(wt), "slot": 1, "pid": 4242, "log": "/tmp/unit.log", "status": "running", "pr": None,
            "started_at": "2026-11-10T09:05:00", **fields}
    ds.write_unit(wt, unit)
    return unit


# ---------------- dispatch status, plan, report ----------------

def _claims(*, lost: bool = False) -> None:
    """Spec 265: a building and a landing claim of SLUG, and with `lost` a lease lost today (written through `dispatch_claims`)."""
    import dispatch_claims as dc
    rows = [("issue-8.1-aaaaaaaa", 8, "out", None, "2026-11-10T14:30:00"),
            ("issue-9.1-bbbbbbbb", 9, "landing", "https://github.com/acme/shop-api/pull/19", "2026-11-10T15:00:00")]
    if lost:
        rows.append(("issue-6.1-cccccccc", 6, "lost", None, "2026-11-10T11:00:00"))
    for cid, n, status, pr, lease in rows:
        rec = {"schema": 1, "claim_id": cid, "repo": SLUG, "unit": f"issue-{n}.1", "item": f"#{n}", "key": f"issue-{n}", "kind": "fix",
               "slot": n, "status": status, "claimed_at": "2026-11-10T10:00:00", "lease_expires_at": lease, "pr": pr,
               **({"ended_at": "2026-11-10T11:00:00"} if status == "lost" else {})}
        dc.update(SLUG, cid, lambda r, rec=rec: {**r, **rec})


def _dispatch_state(root: Path, mp) -> None:
    """The dispatcher's state of SLUG: a running unit with a PR, a paused ship unit, an escalated one today, a queue and a held item."""
    import dispatch_state as ds
    import dispatch_units
    import dispatch_view
    import release_hold
    import runs
    mp.setattr(runs, "_safe_buffer", lambda: [])
    mp.setattr(dispatch_units, "_ship_state", lambda wt: {"phase": "build"})
    mp.setattr(dispatch_view.unitsmod, "rows", lambda wt: [{"id": "task:t1", "status": "done", "commit": "0123456789abcdef"},
                                                          {"id": "task:t2", "status": "open", "commit": None}])
    mp.setattr(ds, "loop_alive", lambda slug: True)
    mp.setattr(ds, "loop_pid", lambda slug: 4321)
    old_log = root / "old-unit.log"                            # a log untouched for hours: the unit is quiet
    old_log.write_text("started\n")
    os.utime(old_log, (0, 0))
    _unit("issue-1", pr="https://github.com/acme/shop-api/pull/9", log=str(old_log))
    _unit("spec-007", kind="ship", mode="team", slot=2, status="paused", pid=4243)
    _unit("issue-3", slot=3, status="escalated", pid=4244, ended_at="2026-11-10T11:30:00", reason="the checks stayed red", cause="code")
    ds.update(SLUG, lambda st: st.update(
        counted={"issue-1.1": 1500},
        unknown={"issue-3.1": "2026-11-10"},
        last_cycle={"at": "2026-11-10T11:59:00",
                    "queue": [{"item": "#4", "kind": "fix", "mode": "single", "roadmap": "now (item-4)"}],
                    "held": [{"item": "#5", "reason": "blocked", "detail": "#1 is open", "roadmap": "next (item-5)"}],
                    "waiting": [{"position": 1, "item": "#4", "key": "issue-4", "kind": "fix", "title": "a queued bug", "mode": "single",
                                 "waits_for": {"group": "slots", "reason": "no-free-slot", "text": "no free slot"},
                                 "roadmap": "now (item-4)"},
                                {"position": 2, "item": "#5", "key": "issue-5", "kind": "fix", "title": "a blocked bug", "mode": "single",
                                 "waits_for": {"group": "other-work", "reason": "blocked", "text": "blocked (#1 is open)"}}],
                    "titles": {"#1": "Fix the parser", "#4": "a queued bug", "#5": "a blocked bug",
                               "#8": "a remote bug"},
                    "needs": [{"item": "spec-009", "kind": "approve", "since": "2026-11-10T08:30:00",
                               "reason": "draft without open questions", "command": "/component:spec approve 9",
                               "cause": "decision",
                               "questions": [{"key": "q1", "text": "Approve the draft?", "answered": False}]}]}))
    ds.update(SLUG, lambda st: st.update(watchdog={"slow": {"issue-1.1": {
        "id": "slow:acme/shop-api:issue-1.1", "kind": "slow", "since": "2026-11-10T10:30:00Z",
        "reason": "slow: issue-1.1 running 3.0 h in phase running (usual 1.0 h)"}}}))
    ds.pause(SLUG)
    mp.setattr(dispatch_view.run_slot, "holders", lambda slug: [types.SimpleNamespace(
        command="cplat headless", pid=999, since="2026-11-10T10:00:00", checkout="/work/manual", unit=None)])
    mp.setattr(dispatch_view.dispatch_platform, "state", lambda repo, fetch=False: {
        "path": "/work/platform", "commit": "abc1234", "behind": 2, "mode": "detached", "branch": None, "clean": True})
    release_hold.claim(SLUG, "6.1.0")


def _status_docs(tmp_path: Path, mp) -> list[dict]:
    import dispatch_view
    import release_hold
    root = tmp_path / "status"
    root.mkdir()
    _isolate(mp, root)
    repo = _git_repo(root / "repo")
    _dispatch_state(root, mp)
    _claims(lost=True)                                        # `slots.remote`, `slots.expired`
    docs = []
    _readings(root, five=30.0, week=44.0, headless=True)      # behind the weekly pace
    docs.append(dispatch_view.status_doc(repo, SLUG, _policy(repo, slots=3, budget={"mode": "plan"})))
    _readings(root, five=None, week=44.0, headless=True)      # a first reading: `plan.max_running` is set (1)
    docs.append(dispatch_view.status_doc(repo, SLUG, _policy(repo, slots=3, budget={"mode": "plan"})))
    _readings(root, five=30.0, week=44.0, age_min=60)         # an old reading without a calibration: `plan.new_reading` is true
    docs.append(dispatch_view.status_doc(repo, SLUG, _policy(repo, slots=3, budget={"mode": "plan"})))
    _readings(root, five=95.0, week=20.0)                     # over the 5 h stop: `plan.hold` is set
    docs.append(dispatch_view.status_doc(repo, SLUG, _policy(repo, slots=3, budget={"mode": "plan"})))
    _limit(root)                                              # a usage limit: `plan.limit_until`
    docs.append(dispatch_view.status_doc(repo, SLUG, _policy(repo, slots=3, budget={"mode": "plan"})))
    release_hold.stop(SLUG, "merge")                          # a release stopped at a confirmation: `release_hold.expires`
    docs.append(dispatch_view.status_doc(repo, SLUG, _policy(repo, slots=3, budget={
        "mode": "cost", "usd_per_day": 5, "usd_per_month": 100, "tokens_per_day": 20_000_000})))
    _readings(root, five=30.0, week=44.0, headless=True)      # a burning week: `slots.ship.cap_reason` is "pace"
    path = root / "state" / "sdlc-foundry" / "usage" / "readings.json"
    raw = json.loads(path.read_text())
    last = raw["seven_day"]["last"]
    raw["seven_day"]["history"] = [{**last, "at": last["at"] - 2 * 3600, "used": last["used"] - 2.0}, last]
    path.write_text(json.dumps(raw))
    docs.append(dispatch_view.status_doc(repo, SLUG, _policy(repo, slots=3, ship_slots=2, budget={"mode": "plan"})))
    import dispatch_state as ds
    import waits
    with waits.running("cplat ship wait", cwd=ds.worktree_path(SLUG, "spec-007")):    # a recorded wait: `slots.units[].wait`
        docs.append(dispatch_view.status_doc(repo, SLUG, _policy(repo, slots=8, budget={"mode": "plan"})))    # free slots: `idle`
    ds.pause(SLUG, drain=True)                                # a drain that is over: `drained_since`
    ds.update(SLUG, lambda st: st["drain"].update(written="2026-11-10T11:00:00Z"))
    docs.append(dispatch_view.status_doc(repo, SLUG, _policy(repo, slots=3, budget={"mode": "plan"})))
    return docs


def _candidates() -> list[dict]:
    return [{"item": "#2", "key": "issue-2", "kind": "fix", "title": "a bug", "verdict": "ready", "reason": None, "detail": None,
             "mode": "single", "slot": 1, "premise": "holds", "approve": None, "filler": False, "roadmap": "now (item-2)"},
            {"item": "spec 8", "key": "spec-008", "kind": "ship", "title": "a draft", "verdict": "ready", "reason": None, "detail": None,
             "mode": "team", "slot": None, "premise": "unchecked", "approve": "self", "filler": True},
            {"item": "#4", "key": "issue-4", "kind": "fix", "title": "no", "verdict": "held", "reason": "skipped", "detail": "later",
             "mode": None, "slot": None, "premise": None, "approve": None, "filler": False}]


def _plan_docs(tmp_path: Path, mp) -> list[dict]:
    import dispatch_view
    import runs
    root = tmp_path / "plan"
    root.mkdir()
    _isolate(mp, root)
    mp.setattr(runs, "_safe_buffer", lambda: [])
    repo = _git_repo(root / "repo")
    unavailable = [{"source": "github", "error": "gh: network unreachable"}]
    docs = []
    _claims()                                                 # `slots.remote`
    _readings(root, five=None, week=44.0)                     # a first reading: `plan.max_running` is set (1)
    plan_mode = _policy(repo, slots=2, budget={"mode": "plan"})
    docs.append(dispatch_view.plan_doc(repo, SLUG, plan_mode, _candidates(), unavailable=unavailable, roadmap_text="# Roadmap\n"))
    _readings(root, five=30.0, week=44.0, age_min=60)         # an old reading without a calibration: `plan.new_reading` is true
    docs.append(dispatch_view.plan_doc(repo, SLUG, plan_mode, _candidates()))
    _readings(root, five=30.0, week=30.0, headless=True)
    docs.append(dispatch_view.plan_doc(repo, SLUG, _policy(repo, slots=2, priority=["roadmap", "oldest"], budget={"mode": "plan"}),
                                       _candidates(), roadmap_text="# Roadmap\n"))
    _readings(root, five=30.0, week=44.0, headless=True)      # a burning week: `slots.ship.cap_reason` is "pace"
    path = root / "state" / "sdlc-foundry" / "usage" / "readings.json"
    raw = json.loads(path.read_text())
    last = raw["seven_day"]["last"]
    raw["seven_day"]["history"] = [{**last, "at": last["at"] - 2 * 3600, "used": last["used"] - 2.0}, last]
    path.write_text(json.dumps(raw))
    docs.append(dispatch_view.plan_doc(repo, SLUG, _policy(repo, slots=3, ship_slots=2, budget={"mode": "plan"}), _candidates()))
    _limit(root)
    docs.append(dispatch_view.plan_doc(repo, SLUG, plan_mode, _candidates()))
    cost_mode = _policy(repo, slots=2, budget={"mode": "cost", "usd_per_day": 5, "usd_per_month": 100})
    docs.append(dispatch_view.plan_doc(repo, SLUG, cost_mode, _candidates()))
    # a token limit without a USD limit (unset key, warning), a unit of unknown usage, a manual run holding a slot
    import dispatch_state as ds
    ds.update(SLUG, lambda st: st.update(unknown={"issue-3.1": "2026-11-10"}))
    mp.setattr(dispatch_view.run_slot, "holders", lambda slug: [types.SimpleNamespace(
        command="cplat headless", pid=999, since="2026-11-10T10:00:00", checkout="/work/manual", unit=None)])
    docs.append(dispatch_view.plan_doc(repo, SLUG, _policy(repo, slots=2, budget={"mode": "cost", "tokens_per_day": 20_000_000}),
                                       _candidates()))
    return docs


def _report_docs(tmp_path: Path, mp) -> list[dict]:
    import dispatch_state as ds
    import dispatch_view
    import runs
    root = tmp_path / "report"
    root.mkdir()
    _isolate(mp, root)
    mp.setattr(runs, "_safe_buffer", lambda: [])
    ds.update(SLUG, lambda st: st["history"].extend([
        {"unit": "issue-1.1", "item": "#1", "kind": "fix", "outcome": "done", "pr": "https://github.com/acme/shop-api/pull/9",
         "tokens": 5, "reason": None, "started_at": "2026-11-10T08:00:00", "ended_at": "2026-11-10T09:00:00"},
        {"unit": "issue-2.1", "item": "#2", "kind": "fix", "outcome": "stuck", "pr": None, "tokens": None, "reason": "boom",
         "started_at": "2026-11-10T08:00:00", "ended_at": "2026-11-10T10:00:00"}]))
    ds.days_held(SLUG, "2026-11-10", "#3", "blocked")
    _claims(lost=True)                                        # `days[].usage_unknown`
    ds.update(SLUG, lambda st: st.update(ledger={"2026-11-10": {"units": {"issue-1.1": 5}, "agent": 100}}))
    return [dispatch_view.report_doc(SLUG)]


# ---------------- cplat needs ----------------

def _needs_docs(tmp_path: Path, mp) -> list[dict]:
    import needs
    import releases
    import runs
    import status
    from autonomy_support import signal_issue
    from support_192 import World
    from system_fixtures import rich5, write_system
    from test_needs import FakeGh, issue, status_rows
    from test_spec import SPEC
    root = tmp_path / "needs"
    root.mkdir()
    _isolate(mp, root)
    docs = []

    def stop(slug: str) -> None:
        import dispatch_state
        path = dispatch_state.needs_path(slug)
        path.parent.mkdir(parents=True, exist_ok=True)
        obj = {"type": "issue", "repo": slug, "issue": 500, "spec": None, "run_id": None, "component": None, "version": None, "pr": None,
               "url": None}
        path.write_text(json.dumps({"items": [{
            "id": f"stuck:{slug}:500", "kind": "stuck", "stage": "Build", "since": "2026-11-09T08:00:00Z",
            "reason": "the run for #500 stopped", "command": "cplat dispatch resume 500", "object": obj, "cwd_repo": slug,
            "consequence": None, "way_back": None}]}))

    def escalate(repo: str, spec_id: str) -> None:
        rid = runs.start("ship", repo=repo, spec=spec_id)
        runs.phase(rid, "plan")
        runs.phase(rid, "build")
        runs.finish(rid, "escalated", escalation={"reason": "3 CI fix rounds without progress", "cause": "code"})

    class Gh(FakeGh):
        def __call__(self, args):
            if self.broken:
                raise RuntimeError("gh: network unreachable")
            if args[:2] == ["release", "list"]:
                return json.dumps([{"tagName": "v1.4.0", "publishedAt": "2026-11-05T08:00:00Z"}])
            if args[:2] == ["pr", "list"] and "--draft" in args and "acme/shop-api" in args:
                return json.dumps([{"number": 31, "body": "<!-- cplat:spec 008-export -->", "createdAt": "2026-11-09T08:00:00Z",
                                    "url": "https://github.com/acme/shop-api/pull/31", "headRefName": "feature/008-export"}])
            return super().__call__(args)

    def done_runs(repo: str) -> None:      # three comparable runs: the approval item shows an estimate
        for n in range(3):
            rid = runs.start("ship", repo=repo, spec=f"00{n}-old")
            runs.phase(rid, "build")
            runs.set_section(rid, "budget", {"used": {"minutes": 20 + n, "invocations": 4, "reruns": 0, "cost": 1.0 + n}})
            runs.finish(rid, "done")

    # the system: a draft with questions, an escalated run, triage and ordinary issues, a release, a promotion, a dispatcher stop
    repo = tmp_path / "needs" / "shop-gitops"
    write_system(repo, rich5())
    fake = Gh()
    fake.specs["acme/shop-api"] = {"007-price-alerts": SPEC.format(status="draft", questions="- Which mail provider?\n- Rate limit?"),
                                   "008-export": SPEC.format(status="draft", questions="None.")}
    fake.issues["acme/shop-api"] = [issue(11, ["triage", "alert"]), issue(12, ["bug"]), signal_issue(57),
                                    {**issue(13, ["bug"]), "state": "CLOSED", "closedAt": "2026-11-08T08:00:00Z"}]
    mp.setattr(needs, "gh", fake)
    mp.setattr(status, "collect", lambda *a, **k: status_rows(staging="verified"))
    mp.setattr(releases, "between", lambda *a, **k: {
        "commits": 23, "specs": ["012-checkout"], "fixes": [], "criteria": 7,
        "migrations": [{"file": "migrations/versions/0005.py", "additive": False}]})
    mp.setattr(releases, "previous_release", lambda *a, **k: "1.3.0", raising=False)
    escalate("acme/shop-api", "009-cart")
    done_runs("acme/shop-api")
    stop("acme/shop-api")
    docs.append(needs.collect(repo, None, 90))
    fake.broken = True                                          # every source down: `unavailable`
    docs.append(needs.collect(repo, None, 90))
    fake.broken = False

    # a repo without a system: its drafts, escalations, triage issues and the dispatcher's stuck and budget items
    import runlist
    real_collect = runlist.collect
    with mp.context() as inner:
        (root / "repo-world").mkdir()
        w = World(root / "repo-world", inner)
        inner.setattr(runlist, "collect", real_collect)
        (w.repo / ".platform").mkdir()
        (w.repo / ".platform" / "dispatch.yml").write_text("slots: 1\n")
        w.add_draft("007-price-alerts", "Price alerts", questions=["Which mail provider?"])
        w.add_issue(21, "alert fired")
        w.stuck()
        w.budget()
        import dispatch_state
        dispatch_state.set_caller_hold(w.slug, "issue-600", "waiting for the vendor", None)    # a caller hold: kind `hold`
        escalate(w.slug, "005-cart")
        bare = runs.start("ship", repo=w.slug, spec="006-bare")     # escalated, the run row has no escalation: no `cause`
        runs.phase(bare, "build")
        runs.finish(bare, "escalated")
        docs.append(needs.collect(w.repo, None, 90))
    return docs


# ---------------- cplat next ----------------

def _next_docs(tmp_path: Path, mp, run_next) -> list[dict]:
    import nextcmd
    from support_193 import BuildWorld, entry
    docs = []
    import nextstate
    for name, broken in (("next-ok", False), ("next-down", True), ("next-roadmap", False)):
        with mp.context() as inner:
            if name == "next-roadmap":      # spec 245 tags the waiting items of a system repo's roadmap; here every item is tagged
                inner.setattr(nextstate, "_tag_roadmap",
                              lambda _dir, _shape, items, _local: [i.update(roadmap="item-1, now") for i in items])
            (tmp_path / name).mkdir()
            w = BuildWorld(tmp_path / name, inner)
            w.add_draft("189-a-draft", "A draft", issue=77, pr=31)
            w.add_draft("190-second", "Second draft", questions=["Which option?"])
            w.add_issue(21, "alert fired")
            w.running()
            w.queue(entry(1, "#712", title="Fix the label"), entry(2, "spec 188", kind="ship", title="Queue screen"))
            for minutes, tokens in ((20, 1_000_000), (25, 1_200_000), (30, 1_400_000)):
                w.history("fix", minutes, tokens)
            w.gh_fail = "gh: network unreachable" if broken else None
            out = run_next(lambda: nextcmd.main(["--repo-dir", str(w.repo), "--json"]))
            docs.append(json.loads(out))
    return docs


# ---------------- cplat runs ----------------

def _runs_docs(tmp_path: Path, mp) -> list[dict]:
    import runlist
    import runs
    import runs_usage
    root = tmp_path / "runs"
    root.mkdir()
    _isolate(mp, root)
    work = root / "work"
    work.mkdir()
    mp.setattr(runlist, "lookup_pr", lambda *a, **k: None)
    active = runs.start("ship", repo=SLUG, spec="011-cart", shape="service-python")
    for name in ("plan", "build", "build:t1"):
        runs.phase(active, name)
    runs.set_section(active, "pr", "https://github.com/acme/shop-api/pull/12")
    runs.set_section(active, "image", "ghcr.io/acme/shop-api:1.4.0")
    runs.set_section(active, "smoke", {"outcome": "passed", "staging": {"outcome": "failed", "reason": "readiness probe failed"}})
    mp.setenv("CPLAT_RUN_PARENT", active)                    # a run a ship started: `children` of the ship, `parent` of the run
    assert runs.start("build", repo=SLUG, spec="011-cart", shape="service-python")
    mp.delenv("CPLAT_RUN_PARENT")
    clone = _git_repo(root / "clone")                         # the clone of the stopped run, with its recovery snapshot
    gitdir = Path(subprocess.run(["git", "-C", str(clone), "rev-parse", "--absolute-git-dir"], check=True, capture_output=True,
                                 text=True).stdout.strip())
    (gitdir / "cplat-recovery.json").write_text(json.dumps({
        "stage": "test", "criteria": ["AC-12.1"], "changed_files": ["tests/test_cart.py"],
        "excerpt": "E   assert 1 == 2\nFAILED tests/test_cart.py::test_total"}))
    stopped = runs.start("ship", repo=SLUG, spec="012-checkout", shape="service-python")
    runs.phase(stopped, "plan")
    runs.phase(stopped, "build")
    runs.set_section(stopped, "budget", {"used": {"minutes": 61, "invocations": 3, "reruns": 0, "cost": 1.5},
                                         "limits": {"minutes": 60, "invocations": 20, "reruns": 2, "cost": 3}, "limit": "minutes"})
    runs.finish(stopped, "escalated", escalation={"reason": "3 CI fix rounds without progress", "cause": "code"})
    mp.setattr(runs_usage, "_load", lambda: [
        {"run_id": active, "session": "sess-1", "dir": str(work), "started_at": "2026-11-10T11:00:00Z"},
        {"run_id": stopped, "session": "sess-2", "dir": str(clone), "started_at": "2026-11-10T10:00:00Z"}])
    done = runs.start("ship", repo=SLUG, spec="013-export", shape="service-python")
    for name in ("plan", "build", "pr", "land"):
        runs.phase(done, name)
    runs.finish(done, "done")
    engine = runs.start("fix", repo=SLUG)
    runs.phase(engine, "build")
    for name, value in (("actor", {"type": "engine", "name": "ai-ops", "id": "e-1"}),
                        ("issue", {"repo": SLUG, "number": 57, "url": f"https://github.com/{SLUG}/issues/57"}),
                        ("system", "shop"), ("component", "shop-api"), ("environment", "prod"), ("route", "fix"), ("criticality", "high"),
                        ("change", {"files": 1, "lines": 3}), ("summary", "Round the total once."),
                        ("regression", {"test": "tests/test_cart.py::test_total", "before": "failed", "after": "passed"}),
                        ("second_review", {"result": "passed", "findings": ["rename the helper"]}), ("policy", {"level": "act"}),
                        ("decision", {"action": "review", "outside": ["riskGate.maxLines"]})):
        runs.set_section(engine, name, value)
    runs.finish(engine, "done")
    return [runlist.collect(30)]


# ---------------- cplat events (spec 282) ----------------

def _event_docs(tmp_path: Path, mp) -> dict[str, list[dict]]:
    """The lines the real `eventscmd.main` prints: a run-ended with every field, a drained, a start and an expired gap line."""
    import events
    import eventscmd
    root = tmp_path / "events"
    root.mkdir()
    _isolate(mp, root)

    def run(*argv: str) -> list[dict]:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            eventscmd.main(list(argv))
        return [json.loads(line) for line in buf.getvalue().splitlines()]

    mp.setattr(events, "utcnow", lambda: UTC_NOW - 40 * D)
    assert events.emit("run-ended", repo=SLUG, ref="run-0", run_kind="ship", outcome="done") == 1
    mp.setattr(events, "utcnow", lambda: UTC_NOW)                     # the next write prunes the 40 day old event
    assert events.emit("run-ended", repo=SLUG, ref="run-1", run_kind="ship", outcome="escalated") == 2
    assert events.emit("drained", repo=SLUG, ref=None, outcome="done") == 3
    lines = run()
    list_id = lines[0]["position"].split(":")[0]
    lines += run("--after", f"{list_id}:0")                           # the first event is gone: a gap with reason `expired`
    found = {"cplat events": [x for x in lines if x["kind"] not in ("start", "gap")],
             "cplat events (control line)": [x for x in lines if x["kind"] in ("start", "gap")]}
    assert {x.get("reason") for x in found["cplat events (control line)"]} == {None, "expired"}
    return found


def documents(tmp_path: Path, monkeypatch) -> dict[str, list[dict]]:
    """The fixture documents of the six outputs and (spec 265) the claim and the outcome, keyed by the output names; `cplat next` is run with its stdout captured."""
    def run_next(call) -> str:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            assert call() == 0
        return buf.getvalue()

    found: dict[str, list[dict]] = {}
    for name, build in ((RUNS, _runs_docs), (STATUS, _status_docs), (PLAN, _plan_docs), (REPORT, _report_docs), (NEEDS, _needs_docs)):
        with monkeypatch.context() as mp:
            found[name] = build(tmp_path, mp)
    with monkeypatch.context() as mp:
        found[NEXT] = _next_docs(tmp_path, mp, run_next)
    import support_265
    found.update(support_265.documents())
    with monkeypatch.context() as mp:
        found.update(_event_docs(tmp_path, mp))
    for name, docs in found.items():
        assert docs and all(d.get("schema") == 1 for d in docs), name
    return found
