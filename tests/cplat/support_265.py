"""Spec 265 support: the pieces the acceptance tests of the remote slots share.

Everything here uses only the public surface of the design (the verbs `cplat dispatch claim`, `build-claim`, `report-claim`, the
two JSON documents, the admission step as a command). The dispatcher machine is the world of spec 167 (`dispatch_world`); the slot
machine is a second state directory and a working directory without a checkout, reached through `cplat.main`. GitHub is the fake
`gh` and the bare `origin` of the world; the model is a fake headless (`FAKE_SLOT`) that really commits, opens a pull request and
leaves the ship state of a ship, so that what travels on the branch is real.
"""
from __future__ import annotations

import contextlib
import datetime as dt
import hashlib
import io
import json
import re
import subprocess
import sys
from pathlib import Path

from dispatch_world import SLUG, Result, git
from waiting import fake_prelude, with_prelude

TITLE = "alerts break on empty watchlist"
BODY = "Steps: open the alerts page with an empty watchlist.\nExpected: a hint. Actual: a stack trace."
HEX40 = re.compile(r"[0-9a-f]{40}")

# ---------------------------------------------------------------- the fake model on the slot

FAKE_SLOT = r'''#!%(py)s
%(pre)s
import datetime, json, os, pathlib, re, subprocess, sys
W = pathlib.Path(os.environ["FAKE265_DIR"])
argv = sys.argv[1:]


def sh(*a):
    return subprocess.run(a, capture_output=True, text=True).stdout.strip()


gd = pathlib.Path(sh("git", "rev-parse", "--absolute-git-dir"))
branch = sh("git", "rev-parse", "--abbrev-ref", "HEAD")
cfg = json.loads((W / "cfg.json").read_text())
calls = W / "calls.jsonl"
n = 1 + (len(calls.read_text().splitlines()) if calls.is_file() else 0)
shipf = gd / "cplat-ship.json"
before = json.loads(shipf.read_text()) if shipf.is_file() else None
keys = ["CPLAT_NO_MERGE", "CPLAT_USAGE_LIMIT_END", "CPLAT_RUNS_REPO", "CPLAT_RUNS_DIR", "CPLAT_RUN_PARENT", "CPLAT_SHIP_ANSWER",
        "CPLAT_DISPATCH_UNIT", "XDG_STATE_HOME", "GH_TOKEN", "GITHUB_TOKEN", "GH_CONFIG_DIR"]
with calls.open("a") as fh:
    fh.write(json.dumps({"n": n, "argv": argv, "cwd": os.getcwd(), "branch": branch, "head": sh("git", "rev-parse", "HEAD"),
                         "tree": sh("git", "ls-files").split(), "ship_before": before, "env": {k: os.environ.get(k) for k in keys}}) + "\n")
step = cfg["steps"][min(n, len(cfg["steps"])) - 1]
res = pathlib.Path(os.environ["CPLAT_DISPATCH_RESULT"])
unit = os.environ.get("CPLAT_DISPATCH_UNIT", "")
now = lambda: datetime.datetime.now().isoformat(timespec="seconds")
rec = {"unit": unit, "run_id": "fake-run-" + unit, "pid": os.getpid(), "started_at": now(), "ended_at": None}


def put():
    tmp = res.with_name(res.name + ".tmp")
    tmp.write_text(json.dumps(rec))
    os.replace(tmp, res)


def extras():
    """What a real headless leaves for the build command: its run record in $CPLAT_RUNS_DIR and the readings of the slot."""
    u = step.get("usage")
    if u and os.environ.get("CPLAT_RUNS_DIR"):
        model = u.get("model", "claude-sonnet-5-5")
        tok = {k: u.get(k, 0) for k in ("input", "output", "cache_read", "cache_write")}
        line = {"run_id": rec["run_id"], "kind": "headless", "ended_at": now(), "coordinator_model": model,
                "usage": {"totals": {**tok, "cost_usd": u.get("cost"), "cost_complete": u.get("cost") is not None},
                          "by_model": {model: tok}}}
        d = pathlib.Path(os.environ["CPLAT_RUNS_DIR"])
        d.mkdir(parents=True, exist_ok=True)
        with (d / "buffer.jsonl").open("a") as fh:
            fh.write(json.dumps(line) + "\n")
    r = step.get("readings")
    if r:
        import time
        at = int(time.time())
        (W / "reading-at.txt").write_text(str(at))
        pt = {"at": at, "used": r["used"], "resets_at": at + 3600, "origin": "headless"}
        d = pathlib.Path(os.environ["XDG_STATE_HOME"]) / "sdlc-foundry" / "usage"
        d.mkdir(parents=True, exist_ok=True)
        (d / "readings.json").write_text(json.dumps({"schema": 1, "five_hour": {"last": pt, "history": [pt]},
                                                     "seven_day": {"last": None, "history": []}}))


def end(outcome, result, stop_reason, cause=None, code=0):
    extras()
    rec.update({"ended_at": now(), "result": result, "stop_reason": stop_reason, "outcome": outcome, "cause": cause, "code": code,
                "tokens": 1234})
    put()
    sys.exit(code)


def commit(name):
    pathlib.Path(name).write_text(name + "\n")
    sh("git", "add", name)
    sh("git", "commit", "-q", "-s", "-m", "work: " + name)


put()
text = " ".join(argv)
ship = "/component:ship" in text
st = before or {"phase": "build", "tasks": {}}
ran = 0
for t in step.get("tasks", ["t1"] if ship else []):
    if st["tasks"].get(t) == "done":
        continue
    if step.get("stop_after") is not None and ran >= step["stop_after"]:
        break
    commit("task-%%s.txt" %% t)
    st["tasks"][t] = "done"
    ran += 1
    with (W / "tasks.log").open("a") as fh:
        fh.write(t + "\n")
if step.get("renew"):       # the caller replaces the token in the gh folder during the build; what git's helper hands out before and after
    def cred():
        p = subprocess.run(["git", "credential", "fill"], input="protocol=https\nhost=github.com\n\n", capture_output=True,
                           text=True, env={**os.environ, "GIT_TERMINAL_PROMPT": "0"})
        return dict(ln.split("=", 1) for ln in p.stdout.splitlines() if "=" in ln).get("password")
    seen = [cred()]
    (pathlib.Path(os.environ["GH_CONFIG_DIR"]) / "hosts.yml").write_text(step["renew"])
    seen.append(cred())
    (W / "cred.json").write_text(json.dumps(seen))
if step.get("sleep"):       # a long session: the slot pushes the branch while it runs
    import time
    time.sleep(step["sleep"])  # fake-delay: a session that runs for a while, so the slot's periodic push has time to happen
    (W / "mid.txt").write_text(sh("git", "ls-remote", "origin", branch) + "\n" + sh("git", "rev-parse", "HEAD"))
then = step.get("then", "done")
if ship and then in ("usage-limit", "die", "escalate"):     # a stopped ship leaves its state in the git dir
    if then == "escalate":
        st.update(questions=[{"text": q} for q in step.get("questions", ["Which currency?"])], escalated=True)
    shipf.write_text(json.dumps(st))
if then == "usage-limit":
    end("abandoned", "usage limit: resets at " + (step.get("reset") or "unknown"), "usage-limit", code=1)
if then == "escalate":
    end("escalated", "escalated: needs an answer", "escalated", cause="decision", code=1)
if then == "die":
    sys.exit(1)
m = re.search(r"Issue #(\d+)", text) or re.search(r"/component:fix #(\d+)", text)
if m:
    commit("fix.txt")
    sh("gh", "pr", "create", "--head", branch, "--title", "fix #" + m.group(1), "--body", "Closes #" + m.group(1))
else:
    url = sh("gh", "pr", "create", "--head", branch, "--title", "ship", "--body", "")
    st.update(phase="done", pr=url)
    shipf.write_text(json.dumps(st))
end("done", "pull request opened", "done")
'''

ADMIT = r'''#!%(py)s
import json, pathlib, sys
cfg = json.loads(pathlib.Path(%(cfg)r).read_text())
req = json.load(sys.stdin)
with open(%(log)r, "a") as fh:
    fh.write(json.dumps(req) + "\n")
ans = cfg.get(req["item"], cfg.get("default", {"admit": True}))
if ans.get("exit"):
    print("admission broke", file=sys.stderr)
    sys.exit(ans["exit"])
print(json.dumps(ans))
'''


def install_slot(world, *steps: dict) -> Path:
    """The fake model of the slot: step n of `steps` is what call n does (the last repeats). Keys: `tasks`, `stop_after`,
    `then` (`done`, `escalate`, `usage-limit`, `die`), `reset` (ISO text for `usage-limit`)."""
    d = world.tmp / "fake265"
    d.mkdir(exist_ok=True)
    (d / "cfg.json").write_text(json.dumps({"steps": list(steps) or [{}]}))
    exe = world.bin / "fake-slot"
    exe.write_text(FAKE_SLOT % {"py": sys.executable, "pre": fake_prelude()})
    exe.chmod(0o755)
    world.mp.setenv("FAKE265_DIR", str(d))
    world.mp.setenv("CPLAT_DISPATCH_HEADLESS", str(exe))
    return d


def slot_calls(world) -> list[dict]:
    f = world.tmp / "fake265" / "calls.jsonl"
    return [json.loads(ln) for ln in f.read_text().splitlines()] if f.is_file() else []


def tasks_run(world) -> list[str]:
    f = world.tmp / "fake265" / "tasks.log"
    return f.read_text().split() if f.is_file() else []


def install_admit(world, **by_item) -> str:
    """The admission step as a plain script: `by_item` maps `#12` / `default` to the JSON answer (or `{"exit": n}`)."""
    cfg, log = world.tmp / "admit.json", world.tmp / "admit.log"
    cfg.write_text(json.dumps(by_item))
    script = world.bin / "admit"
    script.write_text(with_prelude(ADMIT % {"py": sys.executable, "cfg": str(cfg), "log": str(log)}))
    script.chmod(0o755)
    return str(script)


def admit_requests(world) -> list[dict]:
    f = world.tmp / "admit.log"
    return [json.loads(ln) for ln in f.read_text().splitlines()] if f.is_file() else []


# ---------------------------------------------------------------- git and GitHub

def route_clones(world) -> None:
    """A slot has no checkout: its clone of `https://github.com/<repo>.git` is the world's bare origin."""
    with (world.tmp / "gitconfig").open("a") as fh:
        fh.write(f'[url "{world.bare}"]\n\tinsteadOf = https://github.com/{SLUG}.git\n')


def push_branch(world, branch: str, *names: str, base: str = "main") -> str:
    """Commits of `names` (one commit each) on `branch` of the bare origin, made in a scratch clone; returns the head sha."""
    d = world.tmp / f"scratch-{branch.replace('/', '-')}"
    if not d.exists():
        subprocess.run(["git", "clone", "-q", str(world.bare), str(d)], check=True)
        if git(d, "ls-remote", "--heads", "origin", branch, check=False):
            git(d, "checkout", "-q", "-B", branch, f"origin/{branch}")
        else:
            git(d, "checkout", "-q", "-b", branch, f"origin/{base}")
    for name in names:
        (d / name).write_text(name + "\n")
        git(d, "add", name)
        git(d, "commit", "-qm", f"work: {name}")
    git(d, "push", "-q", "origin", f"HEAD:refs/heads/{branch}")
    return git(d, "rev-parse", "HEAD")


def origin_head(world, branch: str) -> str | None:
    return git(world.bare, "rev-parse", "--verify", "-q", f"refs/heads/{branch}", check=False) or None


def origin_refs(world) -> str:
    return git(world.bare, "for-each-ref", "--format=%(refname) %(objectname)")


def origin_file(world, ref: str, path: str) -> str | None:
    p = subprocess.run(["git", "show", f"{ref}:{path}"], cwd=world.bare, capture_output=True, text=True)
    return p.stdout if p.returncode == 0 else None


def sha(title: str, body: str) -> str:
    return hashlib.sha256((title + "\n" + body).encode("utf-8")).hexdigest()


def pr_state(world, n: int) -> str:
    return world._gh()["prs"][str(n)]["state"]


# ---------------------------------------------------------------- the dispatcher side

def fix_world(world, n: int = 42, **policy):
    world.policy(**{"slots": 2, **policy})
    world.issue(n, title=TITLE, body=BODY, labels=["triaged", "bug"])


def ship_world(world, **policy) -> str:
    world.policy(**{"slots": 2, "sources": ["specs"], **policy})
    return world.spec(7, "price-alerts", tracks=())


def claim(world, *args: str) -> dict:
    r = world.run("claim", *args)
    assert r.rc == 0, r
    return r.json()


def lines_of(r: Result) -> str:
    return r.out + r.err


def tokens_used(world) -> int:
    return world.plan()["tokens"]["used"]


def inbox_kinds(world) -> list[str]:
    return [i["kind"] for i in world.run("inbox", "--json").json()["items"]]


def inbox(world, kind: str) -> list[dict]:
    return [i for i in world.run("inbox", "--json").json()["items"] if i["kind"] == kind]


def delivered(world) -> list[dict]:
    return [e for d in world.run("report", "--json").json()["days"] for e in d["delivered"]]


def escalated(world) -> list[dict]:
    return [e for d in world.run("report", "--json").json()["days"] for e in d["escalated"]]


def later(world, minutes: float) -> None:
    world.set_now(world.now + dt.timedelta(minutes=minutes))


# ---------------------------------------------------------------- the two documents, by hand (the design's tables)

def outcome(claim_doc: dict, name: str = "done", **over) -> dict:
    """An outcome for `claim_doc`, written from the table of design.md (not through the code under test)."""
    doc = {"schema": 1, "claim_id": claim_doc["claim_id"], "unit": claim_doc["unit"], "admission_value": claim_doc["admission_value"],
           "outcome": name, "head_commit": None, "pull_request": None,
           "usage": {"tokens": {"input": 40000, "output": 2000, "cache_read": 0, "cache_write": 0}, "by_model": {},
                     "model": "claude-sonnet-5-5", "cost_usd": 1.25, "complete": True},
           "readings": None, "reset_at": None, "escalation": None, "run_record": [],
           "ended_at": dt.datetime(2026, 11, 10, 13, 0).astimezone().isoformat(timespec="seconds")}
    doc.update(over)
    return doc


BOOKED_TOKENS = 42000


def write(world, doc, name: str = "doc.json") -> Path:
    p = world.tmp / "carry" / name
    p.parent.mkdir(exist_ok=True)
    p.write_text(json.dumps(doc) if not isinstance(doc, str) else doc)
    return p


def report(world, doc, name: str = "outcome.json") -> Result:
    return world.run("report-claim", str(write(world, doc, name)))


def ship_claim_doc(world, **over) -> dict:
    """A claim for a ship, by hand (for the build command, which needs no dispatcher)."""
    doc = {"schema": 1, "claim_id": "spec-007.1-5f2a9c1e", "repo": SLUG, "unit": "spec-007.1", "item": "spec-7", "kind": "ship",
           "mode": "single", "spec": "007-price-alerts", "branch": "feature/007-price-alerts", "base": "main", "approve": None,
           "task": "/component:ship 007-price-alerts", "budget": {"minutes": 90}, "loop_guard": {"calls": 7, "minutes": 3},
           "lease_expires_at": "2026-11-10T18:00:00+00:00", "resume": False, "resume_commit": None, "answer": None,
           "admission_value": None, "issue": None, "run_id": "dispatch-run-1"}
    doc.update(over)
    return doc


def fix_claim_doc(world, **over) -> dict:
    doc = ship_claim_doc(world, claim_id="issue-42.1-5f2a9c1e", unit="issue-42.1", item="#42", kind="fix", spec=None,
                         branch="fix/issue-42", task=f"/component:fix Issue #42.\n\n{BODY}\n\nThe PR description must say \"Closes #42\".",
                         issue={"number": 42, "title": TITLE, "body": BODY, "sha256": sha(TITLE, BODY)})
    doc.update(over)
    return doc


# ---------------------------------------------------------------- the slot side

def slot(world, argv: list[str], *, name: str = "slot", cwd: Path | None = None) -> Result:
    """`cplat dispatch ...` on the slot's machine: its own state directory and a working directory that is no repository."""
    import cplat
    home = world.tmp / f"{name}-state"
    home.mkdir(exist_ok=True)
    where = cwd or world.tmp / f"{name}-cwd"
    where.mkdir(exist_ok=True)
    out, err = io.StringIO(), io.StringIO()
    world.mp.setenv("XDG_STATE_HOME", str(home))
    world.mp.chdir(where)
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = cplat.main(["dispatch", *argv])
    finally:
        world.mp.setenv("XDG_STATE_HOME", str(world.state_home))
        world.mp.chdir(world.repo)
    return Result(rc, out.getvalue(), err.getvalue())


def build(world, claim_doc, *, name: str = "slot", workdir: Path | None = None, extra: tuple[str, ...] = (),
          file: str | None = None) -> tuple[Result, Path]:
    """The build command on a slot; returns its result and the path the outcome would be at."""
    src = write(world, claim_doc, file or f"{name}-claim.json")
    out = world.tmp / "carry" / f"{name}-outcome.json"
    out.unlink(missing_ok=True)
    wd = workdir or world.tmp / f"{name}-work"
    return slot(world, ["build-claim", str(src), "--out", str(out), "--workdir", str(wd), *extra], name=name), out


def load(path: Path) -> dict:
    return json.loads(path.read_text())


# ---------------------------------------------------------------- more observations

def assert_released(world, n: int = 42) -> None:
    """The GitHub claim of issue `n` was released (as `claim.release` does: the claim label off, a release comment)."""
    import claim as claimmod
    assert ["issue", "edit", str(n), "--remove-label", claimmod.LABEL] in world.gh_calls()
    assert any(c.startswith(claimmod.RELEASE) for c in world.comments_of(n))


def assert_not_released(world, n: int = 42) -> None:
    import claim as claimmod
    assert not any(c.startswith(claimmod.RELEASE) for c in world.comments_of(n))


def desktop_with(world, word: str) -> int:
    """How many desktop notifications mention `word`."""
    return len([d for d in world.desktop if word in json.dumps(d).lower()])


def git_dirs(*roots: Path) -> set[str]:
    """Every checkout (a `.git` entry) under the roots: what a command must not leave behind."""
    return {str(p) for root in roots for p in root.rglob(".git")}


# ---------------------------------------------------------------- the fixtures of the contract check (spec 263's way, for the two documents)

def documents() -> dict[str, list[dict]]:
    """Claims and outcomes made by the producers `claim_docs.claim_doc` / `outcome_doc` from fixture records; together they reach
    every row of the public page."""
    import claim_docs
    base = {"schema": 1, "tracks": [], "issues": [], "slot": 1, "claimed_at": "2026-11-10T12:00:00+00:00", "status": "out"}
    fix = fix_claim_doc(None, admission_value="grant-1", answer="EUR", resume=True, resume_commit="a" * 40)
    ship = ship_claim_doc(None, approve="self", mode="team")
    claims = [claim_docs.claim_doc({**base, "key": r["unit"].split(".")[0], **r}, repo=SLUG) for r in (fix, ship)]
    point = {"at": 1, "used": 40, "resets_at": 3601}
    full = {"head_commit": "b" * 40, "pull_request": "https://github.com/acme/shop-api/pull/7",
            "readings": {"five_hour": [point], "seven_day": [point]}, "reset_at": "2026-11-10T20:00:00+00:00",
            "escalation": {"cause": "decision", "reason": "why"}}
    outcomes = []
    for name in ("ready-to-land", "done", "escalated", "unfinished", "usage-limit"):
        src = outcome(fix, name, **full)
        outcomes.append(claim_docs.outcome_doc(fix, **{k: v for k, v in src.items() if k not in ("schema", "claim_id", "unit", "admission_value")}))
    outcomes.append(claim_docs.outcome_doc(ship, **{k: v for k, v in outcome(ship, "done").items()
                                                    if k not in ("schema", "claim_id", "unit", "admission_value")}))
    return {"cplat dispatch claim": claims, "cplat dispatch build-claim": outcomes}
