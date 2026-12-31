"""`ship`: take an approved spec unattended to a merged PR and a running `dev` (specs 066, 067; ADR-028).

/component:ship does the judgement (plan, build, fix loops); this module keeps the run's state and does every step that
can be code: open the PR, wait for its checks, merge only when all of them passed, wait until `dev` runs the merge.
It needs no branch protection or auto-merge, so it works for private repos on GitHub Free.

  cplat component ship start <spec> [--no-merge|--merge] [--one-session] [--detach] [--context C] [--system-dir DIR] [--budget KEY=VALUE] [--unit UNIT]   begin or resume; prints the state, the budget and the next step
                                         (--unit: a unit session's start; first the shape, last the unit line and its briefing, spec 211)
                                         (--system-dir: /system:ship only, links the run to a system ship, spec 097)
  cplat component ship status [--json]             the state of the current run
  cplat component ship unit [--brief] [--json]     in a unit session ($CPLAT_UNIT): the shape, where the run stands, is the unit
                                         at its checkpoint; --brief adds its briefing (specs 131, 211; --json always has it)
  cplat component ship phase <phase>               record progress (plan, build, pr, land, deploy, done)
  cplat component ship pr --title T --body-file F [--no-spec] [--docs-none R]   check the title, the spec and docs rules, run `devbox run ci`, push and open (or reuse) its PR
  cplat component ship gitops use <task> <pr-url>  record an existing PR that covers a gitops task (spec 279)
  cplat component ship gitops prepare <task>       a checkout of a gitops task's repo on spec/<spec>-<task> (spec 076), or the covering PR
  cplat component ship gitops pr <task> --title T --body-file F   validate and commit its changes, push, open (or reuse) its draft PR
  cplat component ship land [--timeout S]          wait for the PR's checks (the first red one ends the wait, stuck runs are rerun
                                         once); all green → merge the before-merge gitops PRs, then the PR
  cplat component ship reopen-alert <owner>/<repo> <n> --run <run id>   reopen a code-scanning alert the run dismissed (spec 241)
  cplat component ship deploy [--timeout S] [--context C]   wait until dev runs the merged build (pin PR merged, Argo healthy),
                                         then merge the after-release gitops PRs and wait for every app they name
  cplat component ship escalate <reason>           a rule needs the user: stop here, the Stop hook lets the session end
  cplat component ship finish                      end the run (archives the state)
  cplat component ship gate                        Stop hook: keep an unfinished run going (reads the hook's JSON on stdin)

The state lives in `<git common dir>/cplat-ship.json`: local to the clone, shared by worktrees, never committed.
"""
from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import io
import json
import re
import sys
import os
import time
from pathlib import Path

import autoissue
import budget
import cluster
import codescan
import codescan_land
import core
import escalation_rules
import events
import failsum
import feedback
import ghaccess
import model
import onesession_state
import pr_open
import pr_rules
import pr_summary
import quiet
import runs
import smoke
import spec as specmod
import staging_deploy
import stopgate
import units
import untrusted
from core import PlatformError, run

PHASES = ["plan", "build", "pr", "land", "deploy", "done"]
STATE_FILE = "cplat-ship.json"
FAILED = {"fail", "cancel"}           # `gh pr checks --json bucket` values that mean red
NO_CHECKS_GRACE = 300                 # seconds to wait for the first check to be reported
QUEUE_TIMEOUT = 300                   # seconds a run may have only queued jobs before it is cancelled and rerun
RERUN_GRACE = 120                     # seconds a check cancelled for a rerun is not counted as red
CANCEL_GRACE = 90                     # #322: seconds a cancelled check waits for the run that superseded it to be listed
WAIT_LINE_EVERY = 180                 # #1315: seconds between the check wait's lines naming what it waits on
QUEUED = {"QUEUED", "PENDING", "WAITING", "REQUESTED"}   # `gh pr checks` states of a job no runner took yet
# spec 079: log lines of a red job that mean the network or a registry failed, not the change; such a job is rerun once
TRANSIENT = re.compile(r"Failed to read artifact descriptor|Could not resolve (dependencies|host)|Could not transfer artifact|"
                       r"\b50[234] (Bad Gateway|Service Unavailable|Gateway Time-?out)\b|HTTP (status )?50[234]\b|"
                       r"invalid response status 429|failed to load cache key|connection reset|Connection reset by peer|TLS handshake timeout|i/o timeout|ETIMEDOUT|ECONNRESET|"
                       # #1480: the image built, only the export to the GitHub Actions cache failed
                       r"error writing layer blob|#(?P<cachestep>\d+) exporting to GitHub Actions Cache\b(?:[^\n]*\n){1,20}?[^\n]*#(?P=cachestep) ERROR\b",
                       re.I)


GH_ERRORS: dict[str, str] = {}       # #356: stderr of the last failed `gh <cmd>` call made with check=False
GH_CODES: dict[str, int] = {}        # #1347: its exit code
GH_FAIL_LIMIT = 900                  # #1347: seconds of gh failures (not rate limits) in a row after which a check wait gives up
# #1347: gh printed its usage: it refused the call itself (an unknown flag or JSON field, a wrong argument count)
GH_USAGE = re.compile(r"^(?:Usage:|USAGE$|Flags:$|FLAGS$)|^unknown (?:flag|shorthand flag|command)\b|"
                      r"^accepts (?:at most |between )?\d+|^requires (?:at least |exactly )?\d+ arg|^Unknown JSON field", re.M)


def gh(args: list[str], *, cwd: Path, check: bool = True) -> str:
    """`gh` wrapper (tests replace this)."""
    proc = run(["gh", *args], cwd=cwd, check=check)
    GH_ERRORS[" ".join(args[:2])] = (proc.stderr or "").strip() if proc.returncode not in (0, 8) else ""
    GH_CODES[" ".join(args[:2])] = proc.returncode
    return proc.stdout


def gh_run_action(verb: str, rid: str, slug: str, *, cwd: Path, extra: list[str] | None = None) -> bool:
    """`gh run rerun|cancel`; spec 293: in a limited session a refusal (HTTP 403) is said with the command to run outside it.
    False when that refusal happened (#1894: the caller must not treat the run as rerun)."""
    key = f"run {verb}"
    GH_ERRORS.pop(key, None)
    GH_CODES.pop(key, None)
    gh(["run", verb, rid, *(["-R", slug] if slug else []), *(extra or [])], cwd=cwd, check=False)
    if GH_CODES.get(key, 0) != 0 and "HTTP 403" in GH_ERRORS.get(key, "") and ghaccess.limited():
        say(f"  {verb:<8} refused: the GitHub App of a limited session may only read CI runs; "
            f"run it outside the session: gh run {verb} {rid}" + (f" -R {slug}" if slug else ""))
        return False
    return True


def gh_usage(err: str) -> bool:
    """#1347: the stderr is gh's refusal of the invocation (with its usage text), not an API failure: asking again never helps."""
    return bool(GH_USAGE.search(err or ""))


def first_line(err: str) -> str:
    """The first meaningful stderr line (#1347: the last one of a usage text is a flag's help)."""
    return next((ln.strip() for ln in (err or "").splitlines() if ln.strip()), "no message")


def sleep(seconds: float) -> None:   # tests replace this
    time.sleep(seconds)


def now() -> float:                   # tests replace this
    return time.time()


def wait_clock() -> float:
    """`now()` without the time slept out GitHub rate limits: the clock of every CI grace period and timeout, so a wait for
    the API's reset never uses them up (#1152)."""
    return now() - core.rate_waited()


def say(line: str) -> None:           # progress while waiting (tests replace this)
    print(line, flush=True)


# ---------------- state ----------------

def state_path(repo: Path) -> Path:
    base = core.git_dir(repo)
    if base is None:
        raise PlatformError(f"{repo} is not a git repository")
    return base / STATE_FILE


def load_state(repo: Path) -> dict | None:
    f = state_path(repo)
    if not f.is_file():
        return None
    try:
        return json.loads(f.read_text())
    except ValueError:
        return None


def _utc_iso(local_iso: str | None) -> str | None:
    try:
        return dt.datetime.fromisoformat(local_iso).astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    except (TypeError, ValueError):
        return None


def _ensure_run(repo: Path, st: dict) -> str | None:
    """The state's run_id; a run without one (or whose active record is gone and not yet recorded) is (re)started."""
    rid = st.get("run_id")
    if rid and (st.get("recorded") or runs.active(rid) is not None):
        return rid
    st["run_id"] = runs.start("ship", repo=runs.repo_slug(repo), spec=st.get("spec"), run_id=rid,
                              started_at=_utc_iso(st.get("started")), parent=(st.get("product") or {}).get("run_id"))
    runs.set_section(st["run_id"], "build_path", "one-session" if st.get("build_path") == "one-session" else "role-agents")   # AC-292.12
    return st["run_id"]


def _record(repo: Path, st: dict) -> None:
    """Spec 087: phases and the one end record of a ship run. Never raises."""
    rid = _ensure_run(repo, st)
    if not rid or st.get("recorded"):
        return
    runs.phase(rid, st["phase"])
    if st.get("escalated"):
        runs.finish(rid, "escalated", escalation={"reason": st["escalated"], "cause": st.get("cause") or "unknown"})
        st["recorded"] = True
    elif st["phase"] == "done":
        runs.finish(rid, "done")
        st["recorded"] = True


def save_state(repo: Path, state: dict) -> None:
    try:
        _record(repo, state)
    except Exception:  # noqa: BLE001  (recording never changes a run)
        pass
    state["updated"] = dt.datetime.now().isoformat(timespec="seconds")
    state_path(repo).write_text(json.dumps(state, indent=2) + "\n")


def require_state(repo: Path) -> dict:
    st = load_state(repo)
    if not st:
        raise PlatformError("no ship run in this repo", hint="start one with `/component:ship <spec>` (cplat component ship start <spec>)")
    return st


def next_step(st: dict) -> str:
    """What the orchestrator does next, in words the Stop hook can hand back to the model."""
    sid, phase = st["spec"], st["phase"]
    if phase == "build" and st.get("build_path") == "one-session":
        return (f"build it in this session: `cplat component build one-session start {sid} --ship`, write code, tests and docs, "
                f"then `cplat component build one-session submit {sid}` and `... wait {sid}` until PASSED, "
                "then `cplat component ship phase pr`")
    return {
        "plan": f"plan the spec: follow /component:plan {sid}, then `cplat component ship phase build`",
        "build": f"build it: follow /component:build {sid} (Phases 0–6) until every acceptance test passes and verification.md says pass, "
                 "then `cplat component ship phase pr`. Gitops tasks (plan tasks with `repo:`): `cplat component ship gitops prepare <task>`, "
                 "change files in that checkout (or `cplat component ship gitops use <task> <pr-url>` for an existing PR), then `cplat component ship gitops pr <task> --title <title> --body-file <file>`",
        "pr": "open the PR: write the body to .pr-body.md, then `cplat component ship pr --title <title> --body-file .pr-body.md`",
        "land": "wait for CI and merge: `cplat component ship land`; on red checks fix the failures on the feature branch, push "
                "(`cplat component ship pr ...` again) and land again",
        "deploy": "wait for dev: `cplat component ship deploy`",
        "done": "nothing: the run is finished (`cplat component ship finish`)",
    }[phase]


def describe(st: dict, repo: Path | None = None, next: bool = True, answers: bool = True) -> str:  # noqa: A002  (the contract names the keyword)
    lines = [f"ship {st['spec']}: phase {st['phase']}" + (f" — ESCALATED: {st['escalated']}" if st.get("escalated") else "")]
    lines.append(f"  session: {st['owner']}" if st.get("owner")
                 else f"  session: none (resume with /component:ship {st['spec']} to own the run)")
    for k in ("branch", "pr", "merge_sha", "deployed"):
        if st.get(k):
            lines.append(f"  {k}: {st[k]}")
    if (st.get("smoke") or {}).get("row"):
        lines.append(f"  smoke: {st['smoke']['row']}")
    if (st.get("staging") or {}).get("row"):
        row = f"  staging: {st['staging']['row']}"
        if (st["staging"].get("smoke") or {}).get("row"):
            row += f"; smoke {st['staging']['smoke']['row']}"
        lines.append(row)
    if st.get("fix_rounds"):
        lines.append(f"  CI fix rounds: {st['fix_rounds']}")
    if (st.get("land_replan") or {}).get("state"):      # spec 266
        lines.append(f"  land re-plan: {st['land_replan']['state']} ({', '.join(st['land_replan'].get('paths') or [])})")
    if st.get("headless") and os.environ.get("CPLAT_HEADLESS") != "1":   # a session of the run itself never hands off (#757)
        lines.append(f"  run process: pid {st['headless'].get('pid')}, log {st['headless'].get('log')}")
    if answers and st.get("answers"):
        lines.append(f"  answer from the {st['answers'][-1].get('from') or 'system ship'}: {st['answers'][-1]['text']}")
    if repo is not None:
        lines += resume_lines(repo, st)
        lines += units.describe_lines(repo)
    if next:
        lines.append(f"next: {next_step(st)}")
    return "\n".join(lines)


# ---------------- start / phase / escalate / finish ----------------

def product_link(product: Path) -> dict:
    """Spec 097: the product run a repo ship belongs to (parent record, default kube context, gitops merge slot)."""
    import appship_state
    pst = appship_state.load_state(product)
    if not pst:
        raise PlatformError(f"no product ship run in {product}", hint="start it in the system repo: /system:ship <spec>")
    link = {"dir": str(product), "run_id": pst.get("run_id"), "context": pst.get("context")}
    if pst.get("joint"):                       # spec 144: the system ship lands dev in one PR
        link.update(joint=True, spec=pst.get("spec"))
    return link


def _open_budget(repo: Path, st: dict, options: dict, session_invocation: bool = True) -> None:
    """Spec 102: a ship run is a root (one budget per run tree) unless it runs under headless or a product ship."""
    budget.open_root(st.get("run_id"), budget.work_key(repo, st["spec"], st["spec"]), options=options, repo=repo,
                     session_invocation=session_invocation)


def _record_shape(st: dict) -> None:
    """Spec 123: the shape the run was started for, on the run record. Never raises."""
    if st.get("shape"):
        runs.set_section(st.get("run_id"), "shape", st["shape"])


def _resume_escalated(repo: Path, st: dict, parent: str | None) -> None:
    """Spec 087: a resumed escalated run is a new run that `resumes` the escalated one; the escalation is cleared, so the
    new run's end record (done, or a new escalation) is the run's state (#1236: also when a step command resumes it)."""
    st["resumed_from"] = {"reason": st["escalated"], "cause": st.get("cause"),   # #856: re-check it, never repeat it
                          "questions": list(st.get("questions") or [])}          # spec 239: the answer rule reads them
    old = st.get("run_id")
    st["run_id"] = runs.start("ship", repo=runs.repo_slug(repo), spec=st["spec"], resumes=old, parent=parent)
    st["recorded"] = False
    st.pop("escalated", None)
    st.pop("cause", None)


def _resume_step(repo: Path, st: dict, step: str) -> None:
    """#1236: `ship land` or `ship deploy` run on an escalated run resume it (the escalation names them as the way on), so
    a run that finishes this way ends `done` and is no longer listed as stopped."""
    if st.get("escalated") and st.get("phase") != "done":
        say(f"resuming the escalated run of {st['spec']} with `cplat component ship {step}`")
        _resume_escalated(repo, st, (st.get("product") or {}).get("run_id"))
        save_state(repo, st)


def foreign_pr(repo: Path, st: dict) -> tuple[str, str] | None:
    """#1349: (the PR's owner/name, origin's) when the run's recorded PR belongs to another repository than origin (origin
    was repointed); None when it matches or either cannot be told. A fork's PR lives in the parent repository but its head
    branch is origin's, so only a PR whose head repository is not origin either counts (one `gh pr view`)."""
    pr_slug = core.url_slug(str(st.get("pr") or "")) if "/pull/" in str(st.get("pr") or "") else None   # any host (#1358)
    origin = runs.repo_slug(repo)
    if not pr_slug or not origin or "/" not in origin or pr_slug.lower() == origin.lower():
        return None
    try:
        info = json.loads(gh(["pr", "view", st["pr"], "--json", "headRepository,headRepositoryOwner"], cwd=repo, check=False) or "{}")
        head = f"{info['headRepositoryOwner']['login']}/{info['headRepository']['name']}"
    except (ValueError, KeyError, TypeError, PlatformError):
        return None                            # gh cannot tell: keep the PR
    return None if head.lower() == origin.lower() else (pr_slug, origin)


def drop_foreign_pr(repo: Path, st: dict) -> bool:
    """#1349: a recorded PR of another repository than origin is dropped and the run goes back to phase pr, so no land
    waits on or merges it; one that already merged there is refused with the reset. True when `st` changed (not saved)."""
    hit = foreign_pr(repo, st)
    if not hit or st.get("phase") == "done":
        return False
    old, origin = hit
    if st.get("merge_sha"):
        raise PlatformError(f"the ship run of {st['spec']} merged {st['pr']} in {old}, but origin is now {origin}",
                            hint=f"end that run: `cplat component ship finish`, then `cplat component ship start {st['spec']}`")
    say(f"the recorded PR {st['pr']} belongs to {old}, not to origin ({origin}): dropped; "
        f"`cplat component ship pr` opens the PR on {origin}")
    st.pop("pr", None)
    st.pop("decisions_posted", None)
    if st.get("phase") in ("land", "deploy"):
        st["phase"] = "pr"
    return True


# ---------------- the one-session path (spec 292) ----------------

NEVER_MERGES = "one-session ship never merges: a person merges the PR"


def one_session(repo: Path, st: dict) -> bool:
    """True for a run on the one-session path: its state key, or the marker on the feature branch (AC-292.10)."""
    return st.get("build_path") == "one-session" or (bool(st.get("spec")) and onesession_state.is_one_session(repo, st["spec"]))


def _merges(repo: Path, st: dict) -> bool:
    """Whether the run merges its PR: never on the one-session path, whatever its state says (AC-292.11)."""
    return bool(st.get("merge", True)) and not one_session(repo, st)


def _number(repo: Path, spec_id: str) -> str:
    try:
        return specmod.find(repo, spec_id).number
    except PlatformError:
        return spec_id


def _head7(repo: Path) -> str:
    return run(["git", "rev-parse", "--short=7", "HEAD"], cwd=repo, check=False).stdout.strip()


def merge_refused(repo: Path, spec_ref: str, flag: bool) -> bool:
    """True when `ship start --merge` must exit 2: with `--one-session`, or on a run that is on the one-session path."""
    if flag:
        return True
    try:
        st = load_state(repo)
        sp = specmod.find_switching(repo, spec_ref)
    except PlatformError:
        return False
    return bool(st and st.get("spec") == sp.id and one_session(repo, st))


def verification_section(repo: Path, spec_id: str, heading: str) -> list[str]:
    """The lines under `## <heading>` of the spec's verification.md (without the heading), blank edges trimmed."""
    try:
        text = (specmod.find(repo, spec_id).dir / "verification.md").read_text()
    except (OSError, PlatformError):
        return []
    out: list[str] = []
    on = False
    for ln in text.splitlines():
        if ln.startswith("## "):
            if on:
                break
            on = ln[3:].strip() == heading
        elif on:
            out.append(ln.rstrip())
    while out and not out[0]:
        out.pop(0)
    while out and not out[-1]:
        out.pop()
    return out


def fault_line(repo: Path, spec_id: str) -> str:
    """The AC-292.5 line: from the last driver result, else the first line of verification.md's fault check section."""
    line = (((onesession_state.load(repo, spec_id).get("last") or {}).get("fault")) or {}).get("line")
    if line:
        return str(line)
    return next(iter(verification_section(repo, spec_id, "Fault check")), "fault check: no result")


def one_session_body(repo: Path, st: dict, body: str) -> str:
    """AC-292.12: the checklist fix and path line (`pr_body`), and the `Changed tests and checks` table of verification.md."""
    out = onesession_state.pr_body(body, onesession_state.rounds(repo, st["spec"]), fault_line(repo, st["spec"]))
    table = verification_section(repo, st["spec"], "Changed tests and checks")
    if table and "Changed tests and checks" not in out:
        out = out.rstrip("\n") + "\n\n## Changed tests and checks\n\n" + "\n".join(table) + "\n"
    return out


def _plugins_ready(repo: Path) -> None:
    """#1342: refuse when a plugin the shape's agents come from is not installed for this repo (no record: no check)."""
    import plugincheck
    keys = plugincheck.repo_agent_plugins(repo)
    if keys and (gone := plugincheck.missing(repo, keys)):
        raise PlatformError(f"plugins missing: {', '.join(gone)} (this shape's agents come from them) are not installed for {repo}",
                            hint=plugincheck.install_hint(gone, repo))


def start(repo: Path, ref: str, merge: bool | None, take_over: bool = False, product: Path | None = None,
          budget_options: list[str] | dict | None = None, *, detach: bool = False, one_session_flag: bool = False) -> dict:
    import shapecmd
    shape = shapecmd.resolve(repo)             # spec 123: a declaration error stops here, before any state changes
    _plugins_ready(repo)                       # #1342: a missing agent plugin stops here too, before any state changes
    options = budget.parse_options(budget_options)
    link = product_link(product) if product else None
    sp = specmod.find_switching(repo, ref)     # #1696: a checkout back on main finds the spec on its branch
    st = load_state(repo)
    on_path = bool(st and st.get("spec") == sp.id and st.get("build_path") == "one-session") or \
        onesession_state.is_one_session(repo, sp.id)
    if one_session_flag and not on_path:       # AC-292.3: before the claim, the state and the run record
        reason = onesession_state.refusal(repo, sp)
        if reason:
            raise PlatformError(f"one-session build refused: {reason}", hint=f"today's path: /component:ship {sp.number}")
    on_path = on_path or one_session_flag
    if st and st["spec"] != sp.id and st["phase"] != "done" and not st.get("escalated"):
        if not take_over:
            raise PlatformError(f"another ship run is in progress: {st['spec']} (phase {st['phase']})",
                                hint="finish it, or end it with `cplat component ship finish`, or take it over: "
                                     f"cplat component ship start {sp.id} --take-over")
    if sp.meta.get("tracks"):                  # spec 082: refuse an issue another branch is building
        import claim
        for note in claim.claim(repo, sp.meta["tracks"], f"feature/{sp.id}", take_over=take_over, what=f"ship {sp.id}"):
            say(note)
    # #1693: a done (merged) spec revives too when its escalated run merged: it goes on at its phase (deploy), not at red-tests
    if st is None and (revived := revive_escalated(repo, sp.id, merged_only=sp.status == "done")):
        st = revived                           # #408: its state was archived by `ship finish`; resume it, PR and merge kept
        say(f"resuming the escalated run of {sp.id} (phase {st['phase']}) from its archived state")
    if st and st["spec"] == sp.id:
        if st.get("escalated"):                # spec 087: a resumed escalated run is a new run
            _resume_escalated(repo, st, link["run_id"] if link else None)
        if link:
            st["product"] = link
        if on_path and st.get("build_path") != "one-session":   # AC-292.10: the marker or the flag fixes the path
            st["build_path"] = "one-session"
            if st["phase"] == "plan":
                st["phase"] = "build"
        if st.get("build_path") == "one-session":
            st["merge"] = False                # AC-292.11: nothing that resumes the run can turn the merge on again
        elif merge is not None and bool(st.get("merge", True)) != merge:   # #703: a hold needed a hand edit of the state
            st["merge"] = merge
            say("this run now merges its PR after green CI" if merge else "this run now stops at a green PR (--no-merge): you merge")
        st.pop("escalated", None)              # a re-run after an escalation resumes where it stopped
        st.pop("cause", None)
        drop_foreign_pr(repo, st)              # #1349: origin was repointed since the PR was opened
        if not detach and st.get("headless") and os.environ.get("CPLAT_HEADLESS") != "1":
            import ship_handoff                # #1149: an in-session takeover ends the hand-off to a process that is gone
            if not ship_handoff.alive(st["headless"].get("pid")):
                st.pop("headless")
        st.pop("questions", None)
        if not detach and (answer := (os.environ.get("CPLAT_SHIP_ANSWER") or "").strip()):
            answers = st.setdefault("answers", [])
            if not answers or answers[-1].get("text") != answer:
                source = (os.environ.get("CPLAT_SHIP_ANSWER_FROM") or "").strip() or "system ship"
                answers.append({"at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "text": answer,
                                "from": source})
                say(f"answer from the {source}: {answer}")
            if isinstance(st.get("resumed_from"), dict):
                st["resumed_from"]["answer"] = answer   # spec 239: the answer rule of `test-diff --defer`
        stopgate.claim(st, None if detach else stopgate.session_of_env())
        if shape:
            st["shape"] = shape
        save_state(repo, st)
        _record_shape(st)
        if not (st.get("headless") and os.environ.get("CPLAT_HEADLESS")):   # spec 200: the ship run stays the parent of its headless run
            runs.link_parent(st.get("run_id"))
        _open_budget(repo, st, options, session_invocation=not detach)
        return st
    if sp.status in {"draft", "superseded"}:
        raise PlatformError(f"{sp.id} is '{sp.status}'; only an approved spec is shipped",
                            hint=f"answer its questions and approve it: `/component:spec approve {sp.number}`")
    refusal = _app_refusal(repo) if shape != "platform" else None
    if refusal:
        raise PlatformError(refusal[0], hint=refusal[1])
    if shape != "platform" and not _app_mode(repo) and missing_gitops_token(repo):
        raise PlatformError("this repo is linked to a system repo, but the secret GITOPS_TOKEN is not set: dev would never "
                            "be pinned (spec 077)", hint=GITOPS_TOKEN_FIX.format(slug=service_slug(repo)))
    merged = merged_run(repo, sp.id) if sp.status == "done" else None
    on_path = on_path or bool(merged and merged.get("build_path") == "one-session")   # the person merged: still the same path
    if merged:
        phase = "deploy"                       # #452: the code is merged; deploy and smoke it again, no new PR
    elif sp.status == "done":
        phase = "pr"
    elif on_path or (sp.plan and not specmod.check_plan(sp, *sp.plan)):
        phase = "build"                        # the one-session path has no plan.md
    else:
        phase = "plan"
    if st and st["spec"] != sp.id and st["phase"] != "done" and not st.get("escalated") and not st.get("recorded"):
        runs.finish(st.get("run_id"), "abandoned")   # take-over: only after every check that can still refuse
    st = {"spec": sp.id, "phase": phase, "merge": merge is not False, "branch": f"feature/{sp.id}", "fix_rounds": 0,
          "started": dt.datetime.now().isoformat(timespec="seconds"), "recorded": False}
    if on_path:
        st.update({"build_path": "one-session", "merge": False})   # AC-292.11: a person merges, whatever `--merge` says
    if merged:
        st.update({k: merged[k] for k in ("pr", "merge_sha", "deployed") if merged.get(k)})
        say(f"{sp.id} is merged ({merged['pr']}, {str(merged['merge_sha'])[:7]}): resuming at deploy")
    stopgate.claim(st, None if detach else stopgate.session_of_env())
    if link:
        st["product"] = link
    if shape:
        st["shape"] = shape
    save_state(repo, st)
    _record_shape(st)
    runs.link_parent(st.get("run_id"))
    _open_budget(repo, st, options, session_invocation=not detach)
    return st


def landed_on_main(repo: Path, branch: str) -> bool:
    """True when the local `branch` has commits main does not, but every file they change already reads the same on
    origin/main, and origin has no such branch any more: `cplat spec land` squash-merged its spec PR and deleted it. Building
    on those commits makes the feature PR conflict with main's squash commit (#410)."""
    def git(*args: str):
        return run(["git", *args], cwd=repo, check=False)
    if git("rev-parse", "--verify", "--quiet", f"refs/heads/{branch}").returncode != 0:
        return False
    git("fetch", "-q", "--prune", "origin", "main")
    if git("ls-remote", "--exit-code", "--heads", "origin", branch).returncode == 0:
        return False                           # a pushed branch with its own history: leave it alone
    if git("rev-list", "--count", f"origin/main..{branch}").stdout.strip() in ("", "0"):
        return False
    base = git("merge-base", "origin/main", branch).stdout.strip()
    files = [f for f in git("diff", "--name-only", base, branch).stdout.splitlines() if f] if base else []
    if not files or git("status", "--porcelain").stdout.strip():
        return False
    return git("diff", "--quiet", "origin/main", branch, "--", *files).returncode == 0


def on_branch(repo: Path, branch: str) -> str:
    """Switch to the run's feature branch before the merge: the existing local one, else the remote one, else a new one
    from the current HEAD. Code, so a coordinator never improvises it (a refused `git checkout -B` stopped a headless ship)."""
    def git(*args: str):
        return run(["git", *args], cwd=repo, check=False)
    if landed_on_main(repo, branch):           # #410: the spec PR was squash-merged; build on main, not on its old commits
        p = git("switch", "-C", branch, "origin/main")
        if p.returncode == 0:
            return f"branch: {branch} restarted from origin/main (its spec commits are already on main)"
    if git("branch", "--show-current").stdout.strip() == branch:
        return f"branch: {branch}"
    local = git("rev-parse", "--verify", "--quiet", f"refs/heads/{branch}").returncode == 0
    if not local and git("rev-parse", "--verify", "--quiet", f"refs/remotes/origin/{branch}").returncode == 0 \
            and git("ls-remote", "--exit-code", "--heads", "origin", branch).returncode == 2:
        git("update-ref", "-d", f"refs/remotes/origin/{branch}")   # #494: `gh pr merge --delete-branch` leaves this stale ref
    if local:
        args, how = ["switch", branch], "switched to"
    elif git("rev-parse", "--verify", "--quiet", f"refs/remotes/origin/{branch}").returncode == 0:
        args, how = ["switch", "-c", branch, "--track", f"origin/{branch}"], "switched to (tracking origin)"
    else:
        git("fetch", "-q", "origin", "main")
        behind = git("merge-base", "--is-ancestor", "HEAD", "origin/main").returncode == 0
        args, how = ((["switch", "--no-track", "-c", branch, "origin/main"], "created from origin/main") if behind
                     else (["switch", "-c", branch], "created"))
    p = git(*args)
    if p.returncode != 0:
        raise PlatformError(f"cannot switch to {branch}: {(p.stderr or p.stdout).strip()}",
                            hint=f"commit or stash local changes, then rerun; or `git switch {branch}` yourself")
    return f"branch: {how} {branch}"


GITOPS_TOKEN_FIX = ("create a fine-grained token with Contents read and write on the system repo, then: "
                    "gh secret set GITOPS_TOKEN -R {slug}")


def secret_names(repo: Path) -> set[str] | None:
    """The Actions secrets a workflow of the repo gets: its own plus the organization secrets visible to it (a secret set
    once for the whole organization counts too). None when the repo's own list cannot be read."""
    out = gh(["secret", "list", "--json", "name"], cwd=repo, check=False)
    try:
        names = {x["name"] for x in json.loads(out)}
    except (ValueError, TypeError, KeyError):
        return None
    try:
        org = gh(["api", f"repos/{service_slug(repo)}/actions/organization-secrets", "--jq", "[.secrets[].name]"], cwd=repo, check=False)
        names |= {str(x) for x in json.loads(org or "[]")}
    except Exception:  # noqa: BLE001  (a personal repo, or no access to the list: its own secrets only)
        pass
    return names


def _app_mode(repo: Path) -> bool:
    import doctor_app
    return bool(deploy_targets(repo)) and doctor_app.app_mode(repo)


def _app_refusal(repo: Path) -> tuple[str, str] | None:
    """Spec 242: in App mode `ship start` refuses only on a failing `github app` row: (message, hint)."""
    if not _app_mode(repo):
        return None
    import doctor_app
    bad = [r for r in doctor_app.check_app(repo) if r["status"] == "fail"]
    return (f"GitHub App: {bad[0]['detail']}", bad[0]["fix"] or "") if bad else None


def missing_gitops_token(repo: Path) -> bool:
    """True only when the repo is linked, its secrets could be read, and neither the repo nor its organization has a
    GITOPS_TOKEN for it (unknown → False)."""
    if not deploy_targets(repo):
        return False
    names = secret_names(repo)
    return names is not None and "GITOPS_TOKEN" not in names


def set_phase(repo: Path, phase: str) -> dict:
    if phase not in PHASES:
        raise PlatformError(f"unknown phase '{phase}'", hint="one of " + ", ".join(PHASES))
    st = require_state(repo)
    import spec_land_join
    spec_land_join.guard(repo, st["spec"])           # spec 254: the spec changed while landing
    if st.get("phase") != phase:
        st.pop("resumed_from", None)          # #856: the run moved on from where the escalation stopped it
    st["phase"] = phase
    save_state(repo, st)
    if phase == "build":
        budget.rescale(st.get("run_id"), repo, [st["spec"]])      # spec 131: the limits follow the plan
    if phase != "done" and (limit := budget.check(st.get("run_id"), "phase end", repo=repo)):   # spec 102: a safe point
        reason = budget_stop(repo, st, limit, "phase end")
        raise PlatformError(reason, hint=f"stop here; resume with /component:ship {st['spec']}, raising the limit if you want "
                                         f"(--budget {limit}=N)")
    if phase == "pr":
        budget.end_grace(st.get("run_id"))
    return st


def budget_stop(repo: Path, st: dict, limit: str, point: str) -> str:
    """Spec 102: record the stop in the run's `budget` section and escalate the ship (cause decision). Returns the reason."""
    reason = budget.stop(st.get("run_id"), limit, point, st.get("phase"))
    if not st.get("escalated"):
        escalate(repo, reason, "decision", stage=st.get("phase"))
    return reason


ESCALATION_CAUSES = ("platform", "code", "decision", "environment")
_ALLOWED = ", ".join(ESCALATION_CAUSES)


def _coerce_cause(cause: str | None) -> tuple[str, str | None]:
    """(cause, message): anything outside ESCALATION_CAUSES is `unknown` with a message (spec 088, AC-088.3)."""
    if cause in ESCALATION_CAUSES:
        return cause, None
    if cause is None or not str(cause).strip() or str(cause).strip() == "unknown":
        return "unknown", f"cause missing: recorded as unknown; allowed causes: {_ALLOWED}"
    return "unknown", f"cause '{cause}' is missing or not known: recorded as unknown; allowed causes: {_ALLOWED}"


def _file_platform_failure(repo: Path, st: dict, reason: str, command: str | None, evidence: str, report: list[str]) -> None:
    """File or +1 the failure before save_state ends the run record. Never raises (AC-088.12)."""
    try:
        rid = _ensure_run(repo, st)
        cmd = command or "/component:ship"
        names = autoissue.private_names(runs.repo_slug(repo), st.get("spec"), st.get("branch"))
        draft = autoissue.Draft(
            kind="platform",
            signature=autoissue.signature("platform", cmd, st.get("phase") or "none", reason, names=names),
            reason=reason, command=cmd, phase=st.get("phase") or "none", evidence=feedback.tail(evidence),
            run_id=rid, shape=st.get("shape") or core.read_stamp(repo).get("shape", "none"), names=names,
            environment=feedback.diagnostics(repo))
        report.extend(autoissue.file(draft, run_id=rid).lines)
    except Exception as e:  # noqa: BLE001  (an escalation always completes)
        report.append(f"issue: not filed: {type(e).__name__}: {e}")


def escalate(repo: Path, reason: str, cause: str | None = None, *, command: str | None = None, evidence: str = "",
             report: list[str] | None = None, stage: str | None = None, summary: str | None = None,
             questions: list[str] | None = None, keys: list[str] | None = None) -> dict:
    st = require_state(repo)
    report = report if report is not None else []
    if (prev := st.get("resumed_from")) and reason.strip() == str(prev.get("reason") or "").strip() and \
            (stale := verification_stale(repo, st["spec"])):
        raise PlatformError(f"the run was resumed after this escalation, and verification.md is {stale} commit(s) older than HEAD: "
                            "it was not checked again",
                            hint=f"re-run the reviewer (/component:verify {st['spec']}), commit verification.md, and read the current "
                                 "checks (cplat pr wait <pr>); escalate again only if they still fail")
    st.pop("resumed_from", None)
    cause, message = _coerce_cause(cause)
    if message:
        report.append(message)
    if (denied := escalation_rules.denial(cause, reason)) is not None:   # #1209: the allowlist is the platform's
        cause = denied.cause
        report.append(escalation_rules.message(denied))
    elif cause == "unknown":                     # AC-088.15: a missing or unknown cause is classified by the reason
        classified = escalation_rules.message(escalation_rules.resolve(None, reason))
        if classified:
            report.append(classified)
    st["escalated"] = reason
    st["cause"] = cause
    if questions:
        st["questions"] = [{"text": q["text"], "suggested": (q["options"] or [None])[0], "options": q["options"]}
                           for q in map(specmod._question, questions)]
        for q, key in zip(st["questions"], keys or []):     # spec 269: a keyed question is answered by `dispatch answer --question C<n>`
            q["key"] = key
    else:
        st.pop("questions", None)
    if cause == "platform":
        _file_platform_failure(repo, st, reason, command, evidence, report)
    budget.snapshot(repo, stage or st.get("phase") or "none", evidence or reason, [], summary=summary)   # spec 102: local only
    save_state(repo, st)
    try:
        tracks = specmod.find(repo, st["spec"]).meta.get("tracks") or []
    except PlatformError:
        tracks = []
    if tracks:                                 # spec 082: a stopped run does not keep the issue
        import claim
        claim.release(repo, tracks, f"ship {st['spec']} escalated: {reason}")
    return st


def revive_escalated(repo: Path, spec_id: str, merged_only: bool = False) -> dict | None:
    """The newest archived state of `spec_id` when that run ended escalated (not done): `ship finish` archives an escalated
    run too, and a new start without it would begin again at `pr`, without the PR or merge commit it already has (#408).
    Moves the archive (and its units file) back in place."""
    f = state_path(repo)
    archives = sorted(f.parent.glob(f"cplat-ship-{spec_id}-[0-9]*.json"))
    if not archives:
        return None
    newest = archives[-1]
    try:
        st = json.loads(newest.read_text())
    except ValueError:
        return None
    if st.get("spec") != spec_id or not st.get("escalated") or st.get("phase") == "done":
        return None
    if merged_only and (not (st.get("merge_sha") and st.get("pr")) or _empty_commit(repo, str(st["merge_sha"]))):
        return None                            # #1693: only a real merge; an empty duplicate (#452) is left to merged_run
    stamp = newest.stem.rsplit("-", 1)[-1]
    newest.rename(f)
    uf = units._path(repo)
    old_units = uf.with_name(f"cplat-units-{spec_id}-{stamp}.json")
    if old_units.is_file() and not uf.is_file():
        old_units.rename(uf)
    return st


def verification_stale(repo: Path, spec_id: str) -> int:
    """#856: how many commits since the commit verification.md reviewed (its `**Commit:**`, else its own last commit) change
    anything else than verification.md (0: current, or none). #1349: the commit that only adds the report is not one."""
    rel = f"docs/specs/{spec_id}/verification.md"
    last = run(["git", "log", "-1", "--format=%H", "--", rel], cwd=repo, check=False).stdout.strip()
    if not last:
        return 0
    text = run(["git", "show", f"HEAD:{rel}"], cwd=repo, check=False).stdout
    m = re.search(r"\*\*Commit:\*\*\s*`?([0-9a-f]{7,40})\b", text)
    ref = last
    if m and run(["git", "merge-base", "--is-ancestor", m.group(1), "HEAD"], cwd=repo, check=False).returncode == 0:
        ref = m.group(1)
    count = run(["git", "rev-list", "--count", f"{ref}..HEAD", "--", ".", f":(exclude){rel}"],
                cwd=repo, check=False).stdout.strip()
    return int(count) if count.isdigit() else 0


def resume_lines(repo: Path, st: dict) -> list[str]:
    """#856: after a resume, the escalation it resolved and what to check again before judging the run (current evidence only)."""
    prev = st.get("resumed_from")
    if not prev:
        return []
    out = [f"  resumed after: {prev.get('reason')} — the resume resolved it: check again, never repeat it",
           "  re-check: the current checks" + (f" (cplat pr wait {st['pr']})" if st.get("pr") else "") + ", not the earlier result"]
    if stale := verification_stale(repo, st["spec"]):
        out.append(f"  verification.md is {stale} commit(s) older than HEAD: stale; re-run the reviewer (/component:verify) "
                   "before reading its result")
    return out


SIDE_ACTION = re.compile(r"/issue:report|\bcplat feedback\b|\b(?:file|open|raise|create|report)\b.{0,30}\b(?:issue|bug)\b",
                         re.I | re.S)    # #987: a suggestion that only files something


def side_action(question: str) -> bool:
    """#987: the question's suggested answer is only a side action (filing an issue), which decides nothing."""
    options = specmod._question(question)["options"]
    return bool(options) and bool(SIDE_ACTION.search(options[0]))


_BOUND = r"(?:bound|limit|threshold|tolerance|timeout|deadline|budget|ceiling|margin|assert\w*)"
LOOSEN = re.compile(r"\b(?:loosen|relax|rais|increas|widen|bump|extend|lengthen|lift|soften)\w*\b.{0,60}?\b" + _BOUND
                    + r"|\b" + _BOUND + r"\b.{0,40}?\d[\d.]*\s*\w{0,3}\s*(?:→|->|to)\s*\d", re.I | re.S)
KEEPS = re.compile(r"^\s*(?:no|keep|leave)\b|\b(?:unchanged|as (?:it is|written|specified))\b", re.I)   # #1462
AGREES = re.compile(r"^\s*(?:yes|ok|agreed?|loosen|raise|increase|relax)\b|^\s*\d", re.I)
TEST_REF = re.compile(r"\btest|\bAC-\d|\bassert|\bcriteri|\bacceptance|\bcontract|\bspec\b", re.I)


def loosens_bound(text: str, suggested: str | None) -> bool:
    """#1462: the suggested answer loosens a bound of an acceptance test (a timing limit 5.0 → 6.0 s), which the spec or the
    system contract sets: a contract change for the person, never an answer taken for them. The suggestion names the
    loosening, or the question names it and the suggestion agrees (`6 s`, `yes`); either names a test or criterion."""
    if not suggested or KEEPS.search(suggested) or not TEST_REF.search(f"{text} {suggested}"):
        return False
    return bool(LOOSEN.search(suggested) or (LOOSEN.search(text) and AGREES.search(suggested)))


def finish(repo: Path) -> Path:
    f = state_path(repo)
    st = require_state(repo)
    if not st.get("recorded"):
        runs.finish(st.get("run_id"), "abandoned")
    done = f.with_name(f"cplat-ship-{st['spec']}-{dt.datetime.now():%Y%m%d%H%M%S}.json")
    f.rename(done)
    f.with_name("cplat-ship-handoff.json").unlink(missing_ok=True)
    uf = units._path(repo)
    if uf.is_file():
        uf.rename(uf.with_name(f"cplat-units-{st['spec']}-{dt.datetime.now():%Y%m%d%H%M%S}.json"))
    return done


# ---------------- pr / land ----------------

def run_ci(repo: Path, env: dict[str, str] | None = None) -> None:
    """Spec 075: `devbox run ci` (the gates of the CI workflow, in its order) must be green before anything is pushed."""
    f = repo / "devbox.json"
    if not f.is_file() or '"ci"' not in f.read_text():
        return
    import ci_reuse
    if line := ci_reuse.reusable(repo):    # P5: verification's green run stands when only docs changed since
        say(line)
        return
    say("running `devbox run ci` before pushing …")
    res = run(["devbox", "run", "ci"], cwd=repo, check=False, timeout=3600, env=env, repo_command=True)
    if res.returncode == 0:
        ci_reuse.record_green(repo)
    else:
        try:
            import validate
            validate.record_final_gate(repo)   # spec 103: a check the loop skipped or reused that is red now is a miss
        except Exception:  # noqa: BLE001  (recording never changes the gate)
            pass
        title = "`devbox run ci` is red; nothing was pushed:"
        out = res.stdout + res.stderr
        on, reason = failsum.enabled(repo)
        if on:
            log = quiet._log_path(repo, "ship-ci")
            log.write_text(out)
            summary = failsum.summarize(out, title=title, check="ci", command="devbox run ci", exit_code=res.returncode,
                                        log=log, root=repo)
            failsum.write_sidecar(log, summary)
            message = summary.render()
        else:
            message = failsum.raw(title, out, reason, tail=40)
        raise PlatformError(message,
                            hint="hand the failure to the coder agent, commit the fix, then `cplat component ship pr` again")


def _is_platform(repo: Path, st: dict) -> bool:
    import settings
    return st.get("shape") == "platform" or settings.declared_shape(repo) == "platform"


def nothing_to_merge(repo: Path) -> bool:
    """True when HEAD's tree equals origin/main's: the branch's work is already merged (fetches origin/main first)."""
    run(["git", "fetch", "-q", "origin", "main"], cwd=repo, check=False)
    if run(["git", "rev-parse", "--verify", "--quiet", "origin/main"], cwd=repo, check=False).returncode != 0:
        return False
    return run(["git", "diff", "--quiet", "origin/main", "HEAD"], cwd=repo, check=False).returncode == 0


def _empty_commit(repo: Path, sha: str) -> bool:
    """True when `sha` changes no file against its first parent (unknown → False)."""
    p = run(["git", "diff", "--quiet", f"{sha}^", sha], cwd=repo, check=False)
    return p.returncode == 0


def merged_run(repo: Path, spec_id: str) -> dict | None:
    """The newest archived run of `spec_id` that merged its PR, when the branch has nothing new for main: a new start of the
    done spec then resumes at deploy with that PR and merge commit, never opening a second, empty PR (#452)."""
    archives = sorted(state_path(repo).parent.glob(f"cplat-ship-{spec_id}-[0-9]*.json"))
    for f in reversed(archives):
        try:
            old = json.loads(f.read_text())
        except ValueError:
            continue
        if old.get("spec") == spec_id and old.get("merge_sha") and old.get("pr"):
            if _empty_commit(repo, str(old["merge_sha"])):
                continue                       # an empty squash (the duplicate PR of #452): it built no image
            return old if nothing_to_merge(repo) else None
    return None


def _ready_if_draft(repo: Path, pr: str) -> None:
    """A green PR the ship is about to merge cannot stay a draft: GitHub refuses to merge drafts."""
    try:
        if json.loads(gh(["pr", "view", pr, "--json", "isDraft"], cwd=repo, check=False) or "{}").get("isDraft"):
            gh(["pr", "ready", pr], cwd=repo)
            say(f"marked {pr} ready for review before the merge")
    except (ValueError, PlatformError, AssertionError):
        pass


class BodyRefused(PlatformError):
    """Exit 2: the PR body still holds `{{CLOSES}}` (spec 175); nothing ran after the check."""
    exit_code = 2     # read by `cplat.main`, which prints `ERROR:` and `  fix:`


class DocsRefused(PlatformError):
    """Exit 2: an in-scope PR names no reader page and no `Docs: none, <reason>` line (spec 289); nothing was pushed."""
    exit_code = 2


def _fill_closes(repo: Path, st: dict, body: str) -> str:
    """Spec 175: `{{CLOSES}}` -> the `Closes #N` lines `cplat pr open --spec` writes; refused when it stays."""
    if "{{CLOSES}}" not in body:
        return body
    tracks: list[int] = []
    why = "filling left the placeholder"
    spec = st.get("spec") or ""
    try:
        if spec:
            tracks = [int(t) for t in specmod.find(repo, spec).meta.get("tracks") or []]
        base = "origin/main" if run(["git", "rev-parse", "--verify", "--quiet", "origin/main"], cwd=repo, check=False).returncode == 0 else "main"
        body = pr_open.fill_closes(body, pr_open.closes_for(repo, base, tracks=tracks))
    except (PlatformError, ValueError) as e:
        why = f"the ship run's spec {spec} cannot be read: {(str(e).splitlines() or [type(e).__name__])[0]}"
    if "{{CLOSES}}" in body:
        raise BodyRefused(f"PR body still contains {{{{CLOSES}}}}: {why}",
                          hint=f"fix the spec (cplat spec check {spec}) or write the Closes lines into the body, "
                               "then run cplat component ship pr again")
    return body


def open_pr(repo: Path, title: str, body_file: Path, no_spec: bool = False, docs_none: str | None = None) -> dict:
    st = require_state(repo)
    branch = st["branch"]
    cur = run(["git", "symbolic-ref", "--short", "HEAD"], cwd=repo).stdout.strip()
    if cur != branch:
        raise PlatformError(f"on '{cur}', expected the feature branch '{branch}'", hint=f"git switch {branch}")
    one = one_session(repo, st)
    if one and not onesession_state.review_current(repo, st["spec"]):     # AC-292.11: no PR before checks and review passed
        raise PlatformError(f"not ready: checks and review have not passed for {_head7(repo)}; "
                            f"run cplat component build one-session submit {_number(repo, st['spec'])}")
    import spec_land_join
    for line in spec_land_join.join(repo, st["spec"]):       # spec 254: nothing is pushed before the spec PR landed
        say(line)
    if not body_file.is_file():
        raise PlatformError(f"{body_file} does not exist", hint="write the PR body first (the /component:build Phase 7 template)")
    title = caller_title(title)
    body = body_file.read_text()
    filled = _fill_closes(repo, st, body)
    if filled != body:
        body_file.write_text(filled)
        body = filled
    original_body = body
    existing =json.loads(gh(["pr", "list", "--head", branch, "--state", "open", "--json", "number,url,title,labels,isDraft"], cwd=repo) or "[]")
    open_pr_ = existing[0] if existing else None
    labels = [lb["name"] for lb in (open_pr_ or {}).get("labels", [])]
    if _is_platform(repo, st):
        if docs_none is not None:
            try:
                body = pr_rules.with_docs_line(body, docs_none)
            except ValueError:
                raise DocsRefused("--docs-none needs a reason",
                                  hint='write why no reader page changes: --docs-none "<reason>"') from None
            if body != original_body:
                body_file.write_text(body)
        if no_spec and pr_rules.NO_SPEC not in labels:
            labels.append(pr_rules.NO_SPEC)
        base = "origin/main" if run(["git", "rev-parse", "--verify", "--quiet", "origin/main"], cwd=repo, check=False).returncode == 0 else "main"
        err = pr_rules.spec_error(body, labels, pr_rules.changed_files(repo, base))
        if err:
            raise PlatformError(err)
        derr = pr_rules.docs_error(title, body, pr_rules.changed_files(repo, base), pr_rules.added_files(repo, base),
                                   pr_rules.reader_paths(repo))
        if derr:
            raise DocsRefused(derr, hint=pr_open.DOCS_HINT)
    else:
        if no_spec:
            say("note: --no-spec ignored, only the platform repo has the spec rule")
            no_spec = False
        if docs_none is not None:
            say("note: --docs-none ignored, only the platform repo has the docs rule")
    import spec_approved
    changed = spec_approved.findings(repo, specmod.judged_specs(repo))     # #1512: never land changed approved criteria
    if changed:
        how = ("undo those edits as each line says; a criterion change that follows another spec is recorded with "
               "cplat spec corrections add <spec> --follows <spec|PR> --reason '<why>'; a change of this spec's "
               "own criteria needs /component:spec --amend and the user's approval")
        raise PlatformError("the branch changed approved criteria without a new approval:\n  " + "\n  ".join(changed)
                            + "\n" + how, hint=how)           # AC-269.6: the message carries it too, tests read the message
    missing = [t["id"] for t in gitops_tasks(repo, st) if not st.get("gitops", {}).get(t["id"], {}).get("pr")]
    if missing:
        raise PlatformError(f"gitops task(s) without a PR: {', '.join(missing)}",
                            hint="cplat component ship gitops prepare <task>, change files there, then cplat component ship gitops pr <task> ... (or gitops use <task> <pr-url>)")
    if not open_pr_ and nothing_to_merge(repo):
        raise PlatformError(f"{branch} changes nothing on origin/main: a pull request would merge an empty commit (#452)",
                            hint=f"the spec's code is already on main; resume at deploy: cplat component ship start {st['spec']}")
    if one:                                    # AC-292.12: the checklist line and the path, before the summary reads the body
        body = one_session_body(repo, st, body)
        body_file.write_text(body)
    body = _summary(repo, st, title, body, body_file)
    body = _built_block(repo, st, body, body_file)
    body = _deferred_block(repo, st, body, body_file)
    body = _corrections_block(repo, st, body, body_file)
    body = _codescan_block(st, body, body_file)
    run_ci(repo, {"PR_TITLE": title, "PR_BODY": body, "PR_LABELS": ",".join(labels)})
    run(["git", "push", "-q", "-u", "origin", branch], cwd=repo)
    if open_pr_:
        st["pr"] = open_pr_["url"]
        if open_pr_.get("isDraft"):            # the spec's draft PR on the same branch becomes the code PR: it must be ready
            gh(["pr", "ready", st["pr"]], cwd=repo)
            say(f"marked {st['pr']} ready for review (it was the spec's draft PR)")
        if open_pr_.get("title") != title:
            gh(["pr", "edit", st["pr"], "--title", title], cwd=repo)
        if body != original_body:
            gh(["pr", "edit", st["pr"], "--body-file", str(body_file)], cwd=repo, check=False)
        if no_spec and pr_rules.NO_SPEC not in [lb["name"] for lb in open_pr_.get("labels", [])]:
            gh(["pr", "edit", st["pr"], "--add-label", pr_rules.NO_SPEC], cwd=repo)
    else:
        cmd = ["pr", "create", "--base", "main", "--head", branch, "--title", title, "--body-file", str(body_file)]
        if no_spec:
            cmd += ["--label", pr_rules.NO_SPEC]
        out = gh(cmd, cwd=repo)
        st["pr"] = out.strip().splitlines()[-1]
    if not st.get("decisions_posted"):
        _post_decisions(repo, st)
    st["phase"] = "land"
    save_state(repo, st)
    return st


def _summary(repo: Path, st: dict, title: str, body: str, body_file: Path) -> str:
    """Spec 157: the short summary block goes on top of the PR body; a failure is a note, never a failure."""
    base = "origin/main" if run(["git", "rev-parse", "--verify", "--quiet", "origin/main"], cwd=repo, check=False).returncode == 0 else "main"
    new, note = pr_summary.add(repo, body, title=title, spec=st["spec"], base=base)
    if new != body:
        body_file.write_text(new)
    if note:
        say(note)
    return new


def _built_block(repo: Path, st: dict, body: str, body_file: Path) -> str:
    """Spec 200: the run's "How this was built" block goes into the PR body; a failure is a note, never a failure."""
    try:
        import runs_built
        rec = runs_built.find(runs.current_run(repo)) or {}
        section = runs_built.pr_section(repo, st["spec"]) if rec.get("approved_test_diffs") or rec.get("land_replans") else None   # a recorded test change or land re-plan needs the PR to say so
        if section:
            new = runs_built.apply(body, section)
            if new != body:
                body_file.write_text(new)
            return new
    except Exception as e:  # noqa: BLE001
        say(f"note: the 'How this was built' block was not written: {e}")
    return body


def _deferred_block(repo: Path, st: dict, body: str, body_file: Path) -> str:
    """Spec 239: the PR lists the run's deferred test approvals; a failure is a note, never a failure."""
    try:
        import deferred_pr
        section = deferred_pr.section(repo, st["spec"])
        if section:
            new = deferred_pr.apply(body, section)
            if new != body:
                body_file.write_text(new)
            return new
    except Exception as e:  # noqa: BLE001
        say(f"note: the 'Deferred test approvals' block was not written: {e}")
    return body


def _corrections_block(repo: Path, st: dict, body: str, body_file: Path) -> str:
    """Spec 269: the PR lists the spec changes awaiting approval and the paths renamed on main; a failure is a note."""
    try:
        import corrections_pr
        section = corrections_pr.section(repo, st["spec"])
        if section:
            new = corrections_pr.apply(body, section)
            if new != body:
                body_file.write_text(new)
            return new
    except Exception as e:  # noqa: BLE001
        say(f"note: the 'Spec changes awaiting approval' block was not written: {e}")
    return body


def _codescan_block(st: dict, body: str, body_file: Path) -> str:
    """Spec 241: the PR lists the code-scanning alerts the run dismissed; a failure is a note, never a failure."""
    try:
        import codescan_pr
        section = codescan_pr.section((st.get("code_scanning") or {}).get("dismissed") or [])
        if section:
            new = codescan_pr.apply(body, section)
            if new != body:
                body_file.write_text(new)
            return new
    except Exception as e:  # noqa: BLE001
        say(f"note: the 'Code-scanning alerts dismissed' block was not written: {e}")
    return body


def _post_decisions(repo: Path, st: dict) -> None:
    """Spec 141 (AC-141.5): one PR comment listing the answers the system ship took for the user in this repo's spec."""
    try:
        taken = specmod.decisions(specmod.find(repo, st["spec"]).body)
    except PlatformError:
        return
    if not taken:
        return
    body = ("Decisions taken during the ship (the suggested answers of this repo spec's open questions, taken because the "
            "system spec and its plan were approved; change one with `/component:spec --amend`):\n\n"
            + "\n".join(f"- {d}" for d in taken))
    gh(["pr", "comment", st["pr"], "--body", body], cwd=repo, check=False)
    st["decisions_posted"] = True


def check_title(title: str) -> None:
    err = pr_rules.title_error(title)
    if err:
        raise PlatformError(err)


def caller_title(title: str) -> str:
    """A caller's title for a ship, product ship or gitops PR: a subject over 72 characters is shortened and said, any other
    fault is refused with the rule (AC-126.11, #784)."""
    err = pr_rules.title_error(title)
    if not err:
        return title
    try:
        sent = pr_rules.fit(title)
    except ValueError:
        raise PlatformError(err) from None
    if pr_rules.title_error(sent):
        raise PlatformError(err)
    say(f'title shortened: "{title}" -> "{sent}"')
    return sent


class GhError(PlatformError):
    """`gh` itself failed (rate limit, 5xx, auth), so it said nothing about the checks (#356)."""


class GhRefused(PlatformError):
    """#1347: gh refused the invocation and printed its usage (a flag or JSON field this gh does not know): never retried."""


CHECK_FIELDS = "name,state,bucket,link,startedAt,workflow"


def checks(repo: Path, pr: str) -> list[dict]:
    """The PR's checks; [] when it has none. A `gh` failure is a GhError, never "no checks" (#356); a call gh refuses
    is a GhRefused (#1347)."""
    GH_ERRORS.pop("pr checks", None)
    GH_CODES.pop("pr checks", None)
    args = ["pr", "checks", pr, "--json", CHECK_FIELDS]
    out = gh(args, cwd=repo, check=False)
    with contextlib.suppress(ValueError):
        if out.strip():
            return json.loads(out)
    err = GH_ERRORS.get("pr checks", "")
    if err and "no checks reported" not in err:
        code = GH_CODES.get("pr checks")
        said = f"`gh {' '.join(args)}` failed" + (f" (exit {code})" if code else "") + f": {first_line(err)}"
        if gh_usage(err):
            raise GhRefused(said + "; gh refused the call itself, so it is not retried",
                            hint="this gh does not know a flag or field cplat uses (`gh pr checks --json` needs gh 2.50 or "
                                 "newer): check `gh --version`, upgrade gh or run cplat inside `devbox shell`, then run the "
                                 "command again")
        raise GhError(said, hint="a GitHub API error (rate limit, outage or auth), not a statement about CI; run the command again")
    return []


def run_of(check: dict) -> tuple[str, str] | None:
    """(owner/repo, run id) of a GitHub Actions check, from its link."""
    link = check.get("link") or ""
    m = re.search(r"/actions/runs/(\d+)", link)
    slug = core.url_slug(link)                 # any GitHub host (#1358)
    return (slug, m.group(1)) if m and slug else None


def failure_logs(repo: Path, failed: list[dict], limit: int = 60) -> list[str]:
    """The tail of each failed check's log (GitHub Actions runs only)."""
    out: list[str] = []
    for c in failed:
        r = run_of(c)
        if not r:
            continue
        log = gh(["run", "view", r[1], "-R", r[0], "--log-failed"], cwd=repo, check=False)
        tail = [ln for ln in log.splitlines() if ln.strip()][-limit:]
        if tail:
            out += [f"--- {c['name']} (run {r[1]}) ---",
                    *untrusted.fence("\n".join(tail), kind="CI log excerpt").splitlines()]
    return out


def unexpanded(name: str) -> bool:
    """#1787: a matrix job skipped or cancelled before its matrix expanded is listed under its raw name (`${{ matrix.x }}`);
    no run of the head is behind it, so it never holds a wait."""
    return "${{" in name


class CheckWatch:
    """One PR's checks across polls (spec 072): each conclusion is reported once, a red check ends the wait at once,
    and a stale run (check in progress, run completed) or a stuck one (only queued jobs for `queue_timeout`) is healed
    once; the second time it is an error."""

    def __init__(self, repo: Path, pr: str, queue_timeout: float, run_id: str | None = None):
        self.repo, self.pr, self.queue_timeout, self.run_id = repo, pr, queue_timeout, run_id
        self.reported: dict[str, str] = {}
        self.queued_since: dict[tuple[str, str], float] = {}
        self.stale_seen: dict[tuple[str, str], int] = {}
        self.healed: dict[tuple[str, str], tuple[str, float]] = {}   # run → (stale | queued, when)
        self.cancel_seen: dict[tuple[str, str], float] = {}           # run → when its cancelled check was first seen
        self.head: str | None = None                                  # the PR head commit being watched
        self.run_sha: dict[str, str | None] = {}                      # run id → the commit it ran on
        self.run_workflow: dict[str, str | None] = {}                 # run id → its workflow (database id)
        self.head_runs: list[dict] = []                               # this poll's workflow runs of the head commit
        self.lone_cancelled: set[tuple[str, str]] = set()            # cancelled runs no other run of their workflow replaces
        self.fill: dict[tuple[str, str], set[tuple[str, str]]] = {}  # #1469: meta run → older runs whose checks it skipped
        self.deferred: set[tuple[str, str]] = set()                  # #931: runs with a transient failure, rerun once complete
        self.waiting = False                                          # #931: this poll found such a failure
        self.refused: str | None = None                               # spec 102: the budget refused a rerun
        self.refused_checks: list[dict] = []
        self.expected: dict[str, bool] = {}                           # spec 178: check name -> required; {} = no expectation
        self.missing: list[str] = []                                  # expected names the head does not show as passed yet
        self.concluded_since: float | None = None
        self.no_pr_run_since: float | None = None                     # #787: green checks, but no pull_request run yet
        self.skip: tuple[str, frozenset[str]] | None = None           # spec 220: (head sha, workflows ignored on that head)
        self.expected_workflow: dict[str, str] = {}                   # spec 220: expected check name -> its workflow
        self.all_head_runs: list[dict] = []                           # spec 220: this poll's head runs, skip not applied
        self.ghost_since: dict[str, float] = {}                       # #1315: run id → when first seen queued
        self.ghosts: set[str] = set()                                 # #1315: runs queued with no jobs, no longer waited for

    def expect_from_current(self) -> None:
        """Before the land changes the head: the checks the new head must show (required ones, and those that passed here)."""
        try:
            rows = json.loads(gh(["pr", "checks", self.pr, "--required", "--json", "name"], cwd=self.repo, check=False) or "[]")
            required = {c["name"] for c in rows if isinstance(c, dict) and c.get("name")}
        except (ValueError, TypeError):
            required = set()
        try:
            seen = {c["name"] for c in checks(self.repo, self.pr) if c.get("bucket") in ("pass", "skipping")}
        except GhError:
            seen = set()
        self.expected = {n: True for n in required if not unexpanded(n)} | {n: False for n in seen - required if not unexpanded(n)}
        self.expected_workflow = {}
        try:
            for c in checks(self.repo, self.pr):
                if c.get("workflow") and c.get("name") in self.expected:
                    self.expected_workflow[c["name"]] = c["workflow"]
        except GhError:
            pass
        self.concluded_since = None

    def skip_workflows(self, head: str, names: frozenset[str]) -> None:
        """Spec 220: on this head the checks and runs of these workflows are not waited for; their expected names go."""
        self.skip = (head, frozenset(names))
        for n in [n for n, wf in self.expected_workflow.items() if wf in names]:
            self.expected.pop(n, None)
            del self.expected_workflow[n]

    def cancel_runs(self, names: frozenset[str]) -> list[str]:
        """Spec 220: cancel the unfinished runs of these workflows on the head; the lines to print (a failure is a WARNING)."""
        self.all_head_runs = self._list_head_runs()
        slug = self._slug()
        lines: list[str] = []
        for r in self.all_head_runs:
            wf = r.get("workflowName")
            if wf not in names or r.get("status") == "completed" or not r.get("databaseId"):
                continue
            rid = r["databaseId"]
            gh_run_action("cancel", str(rid), slug, cwd=self.repo)
            err = GH_ERRORS.get("run cancel", "")
            if err:
                lines.append(f"WARNING: cancelling run {rid} ({wf}) failed: {err.splitlines()[-1]}")
            else:
                lines.append(f"e2e: cancelled run {rid} ({wf}) on {(self.head or '')[:7]}: the kept e2e covers it")
        return lines

    def expect_required(self, base: str) -> None:
        """Before a push of local commits (AC-171.5: the old head's checks are never read): the base branch's required checks."""
        try:
            out = gh(["api", f"repos/{{owner}}/{{repo}}/branches/{base}/protection/required_status_checks"], cwd=self.repo, check=False)
            data = json.loads(out or "{}")
            contexts = [c for c in data.get("contexts") or [] if isinstance(c, str)]
            contexts += [c["context"] for c in data.get("checks") or [] if isinstance(c, dict) and c.get("context")]
        except (ValueError, TypeError, AttributeError, GhError):
            contexts = []
        self.expected = {n: True for n in contexts if not unexpanded(n)}
        self.concluded_since = None

    def _unmet(self, cs: list[dict]) -> list[str]:
        """Expected names without a passed check on this head; a non-required one that stays absent is dropped."""
        buckets = {c["name"]: c.get("bucket", "") for c in cs}
        absent = [n for n in self.expected if buckets.get(n) not in ("pass", "skipping")]
        # #815: a matrix job whose workflow skipped it is reported once under its unexpanded name (`e2e ${{ matrix.part }}`);
        # the expanded names it had on the old head never come, so a non-required one it covers is not waited for.
        templates = [name.split("${{")[0] for name, b in buckets.items() if b == "skipping" and "${{" in name]
        covered = [n for n in absent if not self.expected[n] and n not in buckets
                   and any(t and n.startswith(t) for t in templates)]
        if covered and not any(b == "pending" for b in buckets.values()):
            for n in covered:
                say(f"  {n} did not run on {(self.head or '')[:7]}: skipped with its matrix")
                del self.expected[n]
                absent.remove(n)
        if any(b == "pending" for b in buckets.values()):
            self.concluded_since = None
        elif absent:
            if self.concluded_since is None:
                self.concluded_since = wait_clock()
            if wait_clock() - self.concluded_since > NO_CHECKS_GRACE:
                for n in [n for n in absent if not self.expected[n] and n not in buckets]:
                    say(f"  {n} did not run on {(self.head or '')[:7]}: not expected")
                    del self.expected[n]
                    absent.remove(n)
        return absent

    def conflicting(self) -> bool:
        """GitHub starts no pull_request workflow while a PR conflicts with its base (#221): its green is not CI's."""
        out = gh(["pr", "view", self.pr, "--json", "mergeable"], cwd=self.repo, check=False)
        try:
            return json.loads(out or "{}").get("mergeable") == "CONFLICTING"
        except ValueError:
            return False

    def head_sha(self) -> str | None:
        out = gh(["pr", "view", self.pr, "--json", "headRefOid"], cwd=self.repo, check=False)
        try:
            return json.loads(out or "{}").get("headRefOid") or None
        except (ValueError, AttributeError):
            return None

    def _sha_of(self, c: dict) -> str | None:
        r = run_of(c)
        if not r:
            return None
        if r[1] not in self.run_sha:
            out = gh(["run", "view", r[1], "-R", r[0], "--json", "headSha"], cwd=self.repo, check=False)
            wf = gh(["run", "view", r[1], "-R", r[0], "--json", "workflowDatabaseId"], cwd=self.repo, check=False)
            try:
                self.run_sha[r[1]] = json.loads(out or "{}").get("headSha") or None
            except (ValueError, AttributeError):
                self.run_sha[r[1]] = None
            try:
                w = json.loads(wf or "{}").get("workflowDatabaseId")
                self.run_workflow[r[1]] = str(w) if w else None
            except (ValueError, AttributeError):
                self.run_workflow[r[1]] = None
        return self.run_sha[r[1]]

    def _newest_runs(self, cs: list[dict]) -> list[dict]:
        """Of several runs of one workflow on the same commit only one counts: the newest run that was not cancelled. An
        older one was superseded (concurrency cancel-in-progress), and a cancelled one that another run of the workflow
        replaces says nothing about the PR, also when it is the newer one (#510: `opened` and `labeled` start two runs,
        concurrency may cancel either). The counted run may still be queued and report no checks yet, so the head commit's
        run list counts too (#244, #282). A cancelled run nothing replaces is noted in `lone_cancelled` (rerun once).
        A check the counted run skipped but an older, not cancelled run of the workflow ran counts from that run (#1469: a
        title or label change runs only the checks that read them; the build's results stay in the run of the push)."""
        cancelled: dict[int, bool] = {}   # run id → cancelled (from the run list, else from its checks)
        runs_seen = [(str(r["workflowDatabaseId"]), int(r["databaseId"])) for r in self.head_runs
                     if r.get("databaseId") and r.get("workflowDatabaseId")]
        for r in self.head_runs:
            if r.get("databaseId") and r.get("conclusion"):
                cancelled[int(r["databaseId"])] = r["conclusion"] == "cancelled"
        buckets: dict[int, set[str]] = {}
        for c in cs:
            r = run_of(c)
            if not r:
                continue
            buckets.setdefault(int(r[1]), set()).add(c.get("bucket", ""))
            wf = self.run_workflow.get(r[1])
            if wf:
                runs_seen.append((wf, int(r[1])))
        for rid, bs in buckets.items():
            cancelled.setdefault(rid, "cancel" in bs and bs <= {"cancel", "skipping"})
        by_wf: dict[str, set[int]] = {}   # workflow database id (unique across GitHub) → its runs on this commit
        for wf, rid in runs_seen:
            by_wf.setdefault(wf, set()).add(rid)
        counted = {wf: max([r for r in rids if not cancelled.get(r)] or rids) for wf, rids in by_wf.items()}
        ran: dict[tuple[int, str], dict] = {}   # (run id, check name) → a check that run did not skip
        for c in cs:
            r = run_of(c)
            if r and c.get("bucket") != "skipping":
                ran[(int(r[1]), c["name"])] = c
        out = []
        self.lone_cancelled, self.fill = set(), {}
        for c in cs:
            r = run_of(c)
            wf = self.run_workflow.get(r[1]) if r else None
            if r and wf and int(r[1]) != counted[wf]:
                continue
            if r and wf and c.get("bucket") == "skipping":
                older = sorted((o for o in by_wf[wf] if o < int(r[1]) and not cancelled.get(o) and (o, c["name"]) in ran),
                               reverse=True)
                if older:
                    c = ran[(older[0], c["name"])]
                    self.fill.setdefault(r, set()).add(run_of(c))
                elif "${{" in c["name"]:
                    # #1593: a skipped matrix job is reported once under its unexpanded name; the expanded checks
                    # (`tests (shard 2/4)`) of the older run stand in for it, the red ones included.
                    head, _, tail = c["name"].partition("${{")
                    tail = tail.partition("}}")[2]
                    for o in sorted((o for o in by_wf[wf] if o < int(r[1]) and not cancelled.get(o)), reverse=True):
                        found = [x for (rid, n), x in ran.items()
                                 if rid == o and n.startswith(head) and n.endswith(tail) and "${{" not in n]
                        if found:
                            for x in found:
                                self.fill.setdefault(r, set()).add(run_of(x))
                                out.append(x)
                            break
                    else:
                        out.append(c)
                    continue
            if r and cancelled.get(int(r[1])):
                self.lone_cancelled.add(r)
            out.append(c)
        return out

    def _derived(self, c: dict, cs: list[dict]) -> bool:
        """#1469: a failed check of a meta run while a run it took checks from is red or running: that run's own checks
        tell the cause (and get the transient rerun); the meta run's ci-success only mirrors them."""
        fillers = self.fill.get(run_of(c) or ("", ""))
        return bool(fillers) and c.get("bucket") in FAILED and any(
            run_of(x) in fillers and (x.get("bucket") == "pending" or x.get("bucket") in FAILED) for x in cs)

    def _current(self) -> list[dict]:
        """Only the checks of the PR's current head commit; a new head starts the watch over (a fresh push
        must not be judged by the previous commit's checks)."""
        head = self.head_sha()
        if head and self.head and head != self.head:
            self.reported.clear()
            self.queued_since.clear()
            self.stale_seen.clear()
            self.healed.clear()
            self.cancel_seen.clear()
            self.ghost_since.clear()
            self.ghosts.clear()
        if head:
            self.head = head
        if self.skip and self.head != self.skip[0]:
            self.skip = None
        cs = checks(self.repo, self.pr)
        shas = [self._sha_of(c) for c in cs]
        if head:
            cs = [c for c, sha in zip(cs, shas) if sha in (None, head)]
        self.all_head_runs = self.head_runs = self._list_head_runs()
        cs = [c for c in cs if not (unexpanded(c.get("name", "")) and c.get("bucket") in ("pending", "cancel"))]   # #1787
        if self.skip:
            names = self.skip[1]
            cs = [c for c in cs if c.get("workflow") not in names]
            self.head_runs = [r for r in self.head_runs if r.get("workflowName") not in names]
        return self._newest_runs(self._without_idle_foreign(cs))

    def _without_idle_foreign(self, cs: list[dict]) -> list[dict]:
        """#999: a check suite of another app with no check run (Dependabot's `.github/dependabot.yml`, queued) never
        completes; `gh pr checks` lists it as a pending check without an Actions run. Only as many such pending checks
        as the head has idle foreign suites are not waited for (said once). #1052: a foreign suite still `queued` (never
        started) is idle too, though it holds a check run; it cannot be re-requested."""
        loose = [c for c in cs if c.get("bucket") == "pending" and not run_of(c)]
        if not loose or not self.head:
            return cs
        out = gh(["api", f"repos/{{owner}}/{{repo}}/commits/{self.head}/check-suites", "--jq",
                  '[.check_suites[] | select(.app.slug != "github-actions" and .status != "completed" '
                  'and (.check_runs_count == 0 or .status == "queued"))] | length'], cwd=self.repo, check=False)
        try:
            idle = int(out.strip() or 0)
        except ValueError:
            return cs
        skipped = loose[:idle]
        for c in skipped:
            if c["name"] not in self.reported:
                self.reported[c["name"]] = "ignored"
                say(f"  {c['name']}: a check suite of another app that never started, not waited for")
        return [c for c in cs if not any(c is s for s in skipped)]

    def _slug(self) -> str | None:
        return core.url_slug(self.pr) if "/pull/" in self.pr else None   # any GitHub host (#1358)

    def _list_head_runs(self) -> list[dict]:
        """The workflow runs of the head commit, queued ones included (one `gh run list` per poll)."""
        if not self.head:
            return []
        slug = self._slug()
        out = gh(["run", "list", "--commit", self.head, "--json", "status,conclusion,databaseId,workflowDatabaseId,workflowName,event,createdAt",
                  "-L", "50"]
                 + (["-R", slug] if slug else []), cwd=self.repo, check=False)
        try:
            rows = json.loads(out or "[]")
        except ValueError:
            return []
        return [r for r in rows if isinstance(r, dict)] if isinstance(rows, list) else []

    def _pr_run_missing(self) -> bool:
        """The repo runs workflows on pull requests, but the head shows no such run yet: GitHub creates it seconds after
        the push, while CodeQL's checks may already have passed (#787: two PRs merged with their CI red). After
        NO_CHECKS_GRACE without one it is an error, never a green: a conflict with the base when the PR conflicts (#863)."""
        if not pr_workflows(self.repo) or any(r.get("event") in ("pull_request", "pull_request_target") for r in self.head_runs):
            self.no_pr_run_since = None
            return False
        if self.no_pr_run_since is None:
            self.no_pr_run_since = wait_clock()
        elif wait_clock() - self.no_pr_run_since > NO_CHECKS_GRACE:
            if self.conflicting():       # #863: GitHub creates no pull_request run for a conflicting PR; the runner is fine
                raise _conflicting(self)
            raise NoChecks(f"no pull_request workflow run was created on {(self.head or '')[:7]} of {self.pr} after "
                           f"{NO_CHECKS_GRACE}s; only {', '.join(sorted(self.reported)) or 'no'} check(s) reported",
                           hint="is a runner online and is the workflow's trigger met? Merging without CI is never done "
                                "automatically")
        return True

    def awaiting_approval(self) -> int:
        """#1238: how many runs of the head commit wait for approval (`action_required`: a fork PR's runs, or runs held by environment protection rules)."""
        return len({r["databaseId"] for r in self.all_head_runs
                    if r.get("databaseId") and "action_required" in (r.get("status"), r.get("conclusion"))})

    def _runs_pending(self) -> bool:
        """A workflow run of the head commit that has not completed: a queued run reports no checks at all, so the
        checks of the other workflows (CodeQL) alone would look green (#269). A run left queued with no jobs is not (#1315)."""
        return bool(self.open_runs())

    def open_runs(self) -> list[dict]:
        return [r for r in self.head_runs if r.get("status") != "completed" and str(r.get("databaseId")) not in self.ghosts]

    def _jobs(self, rid: str) -> int | None:
        base = f"repos/{self._slug()}" if self._slug() else "repos/{owner}/{repo}"
        out = gh(["api", f"{base}/actions/runs/{rid}/jobs", "--jq", ".total_count"], cwd=self.repo, check=False).strip()
        return int(out) if out.isdigit() else None

    def _ghosts_only(self, cs: list[dict]) -> bool:
        """#1315: every check concluded, and each unfinished run of the head has been `queued` with no job for longer than
        the queue timeout (GitHub left it so in an outage; it cannot be cancelled or rerun). With every required check
        passed such runs are named once and no longer waited for; with a required check missing it is an error."""
        open_runs = self.open_runs()
        for r in open_runs:
            if r.get("status") == "queued" and r.get("databaseId"):
                self.ghost_since.setdefault(str(r["databaseId"]), wait_clock())
        if not open_runs or any(r.get("status") != "queued" or not r.get("databaseId")
                                or wait_clock() - self.ghost_since[str(r["databaseId"])] <= self.queue_timeout
                                for r in open_runs):
            return False
        if any(self._jobs(str(r["databaseId"])) != 0 for r in open_runs):
            return False
        named = [f"run {r['databaseId']} of workflow {r.get('workflowName') or '?'}: queued with no jobs since "
                 f"{r.get('createdAt') or f'{int(self.queue_timeout)}s ago'} (GitHub left it queued)" for r in open_runs]
        missing = self._unmet(cs) if self.expected else []
        required = [n for n in missing if self.expected.get(n)]
        if required:
            raise PlatformError(f"{'; '.join(named)}; required check(s) {', '.join(required)} never reported on "
                                f"{(self.head or '')[:7]} of {self.pr}",
                                hint="GitHub neither cancels nor reruns such a run: push a new commit to the branch "
                                     "(an empty one does), then run the command again")
        if missing:
            return False
        for r, line in zip(open_runs, named):
            say(f"  ignoring {line}")
            self.ghosts.add(str(r["databaseId"]))
        return True

    def waiting_on(self, cs: list[dict]) -> str:
        """#1315: what the wait waits on, for its periodic line."""
        what = [f"{c['name']}{_running_for(c)}" for c in cs if c.get("bucket") == "pending"] + self.missing
        what += [f"run {r.get('databaseId')} of workflow {r.get('workflowName') or '?'} ({r.get('status') or '?'})"
                 for r in self.open_runs()]
        return ", ".join(what) or "the first check to be reported"

    def _own_cancel(self, c: dict) -> bool:
        """A check of a run this watch just reran (stuck queue cancelled, or a transient failure) is not red yet. Nor is
        a freshly cancelled one: concurrency cancels a PR's first run when a label starts a second, which `gh run list`
        may not show yet (#322); once that run is listed, `_newest_runs` drops the cancelled one."""
        r = run_of(c)
        if r and c.get("bucket") == "cancel" and now() - self.cancel_seen.setdefault(r, now()) < CANCEL_GRACE:
            return True
        h = self.healed.get(r or ("", ""))
        if not h or now() - h[1] >= RERUN_GRACE:
            return False
        return (h[0] == "queued" and c.get("bucket") == "cancel") or (h[0] in ("transient", "cancelled")
                                                                       and c.get("bucket") in FAILED)

    def _transient(self, failed: list[dict]) -> list[dict]:
        """Rerun, once per run, the failed jobs of a run whose log shows a transient error (spec 079), and a cancelled run
        no other run of its workflow replaces (#510); returns the rest."""
        final: list[dict] = []
        rerun_now: set[tuple[str, str]] = set()
        self.waiting = False
        for c in failed:
            r = run_of(c)
            if r and r in rerun_now:
                continue                      # another check of a run this call just reran
            if not r or r in self.healed:
                final.append(c)
                continue
            if any(f in self.healed for f in self.fill.get(r, ())):
                # #1469: the meta run judged a run before this watch reran it; that run is green now, so judge again
                if not budget.allow_rerun(self.run_id):
                    self.refused = budget.REFUSED_RERUN
                    final.append(c)
                    continue
                say(f"  rerun    run {r[1]}: {c['name']} judged run(s) {', '.join(sorted(f[1] for f in self.fill[r]))} "
                    "before their rerun")
                gh_run_action("rerun", r[1], r[0], cwd=self.repo, extra=["--failed"])
                runs.rerun(self.run_id, ", ".join(sorted(x["name"] for x in failed if run_of(x) == r)), "transient")
                self.healed[r] = ("transient", now())
                rerun_now.add(r)
                continue
            if r in self.lone_cancelled:
                if not budget.allow_rerun(self.run_id):
                    self.refused = budget.REFUSED_RERUN
                    final.append(c)
                    continue
                say(f"  rerun    run {r[1]}: cancelled, and no other run of its workflow on this commit")
                if not gh_run_action("rerun", r[1], r[0], cwd=self.repo):
                    # #1894: the session may not rerun it; its cancelled jobs are no failed checks, a person reruns it
                    raise PlatformError(f"run {r[1]} ({r[0]}) was cancelled and no other run of its workflow replaces it; "
                                        "this session may not rerun it",
                                        hint=f"gh run rerun {r[1]} -R {r[0]}, then run the command again")
                runs.rerun(self.run_id, ", ".join(sorted(x["name"] for x in failed if run_of(x) == r)), "stuck")
                self.healed[r] = ("cancelled", now())
                rerun_now.add(r)
                continue
            log = gh(["run", "view", r[1], "-R", r[0], "--log-failed"], cwd=self.repo, check=False)
            if not log.strip() and run_status(r[0], r[1]) != "completed":
                # #931: no --log-failed and no rerun before the run completes; the finished job's own log tells transient now
                job = c["_job_log"] = _job_log(self.repo, r[0], c, "")[0]   # the red brief reuses it
                if hit := TRANSIENT.search("\n".join(job.splitlines()[-80:])):
                    if r not in self.deferred:
                        say(f"  wait     run {r[1]}: {c['name']} failed on a transient error ({hit.group(0)}); "
                            "rerun once the run completes")
                    self.deferred.add(r)
                    self.waiting = True
                    continue
            hit = TRANSIENT.search("\n".join(log.splitlines()[-80:]))
            if not hit:
                c["_log_failed"] = log   # spec 108: the red brief reuses this fetch instead of asking gh again
                final.append(c)
                continue
            if not budget.allow_rerun(self.run_id):
                self.refused = budget.REFUSED_RERUN
                final.append(c)
                continue
            say(f"  rerun    run {r[1]}: {c['name']} failed on a transient error ({hit.group(0)})")
            gh_run_action("rerun", r[1], r[0], cwd=self.repo, extra=["--failed"])
            runs.rerun(self.run_id, ", ".join(sorted(x["name"] for x in failed if run_of(x) == r)), "transient")
            self.healed[r] = ("transient", now())
            rerun_now.add(r)
        return final

    def poll(self) -> tuple[str, list[dict], list[dict]]:
        """("pending" | "green" | "red", checks, failed checks)."""
        cs = self._current()
        own = [c for c in cs if self._own_cancel(c) or self._derived(c, cs)]
        for c in cs:
            b = c.get("bucket", "")
            if b != "pending" and c not in own and self.reported.get(c["name"]) != b:
                self.reported[c["name"]] = b
                say(f"  {b:<8} {c['name']}")
        failed = self._transient([c for c in cs if c.get("bucket") in FAILED and c not in own])
        if failed:
            return "red", cs, failed
        if self.waiting:                      # #931: a transient failure waits for its run to complete
            return "pending", cs, []
        own = [c for c in cs if self._own_cancel(c) or self._derived(c, cs)]
        pending = [c for c in cs if c.get("bucket") == "pending" or c in own]
        if cs and not pending:
            if self._runs_pending() and not self._ghosts_only(cs):
                return "pending", cs, []
            if self._pr_run_missing():
                self.missing = ["a pull_request workflow run (not created yet)"]
                return "pending", cs, []
            self.missing = self._unmet(cs) if self.expected else []
            if self.missing:
                return "pending", cs, []
            return "green", cs, []
        names = {c["name"] for c in cs}
        self.missing = [n for n in self.expected if n not in names]
        self._heal(pending)
        if self.refused:
            return "red", cs, self.refused_checks
        return "pending", cs, []

    def _heal(self, pending: list[dict]) -> None:
        by_run: dict[tuple[str, str], list[dict]] = {}
        for c in pending:
            if (r := run_of(c)) and c.get("bucket") == "pending":
                by_run.setdefault(r, []).append(c)
        running = any(c.get("state") == "IN_PROGRESS" for c in pending)
        for r, cs in by_run.items():
            slug, rid = r
            if any(c.get("state") == "IN_PROGRESS" for c in cs) and run_status(slug, rid) == "completed":
                self.stale_seen[r] = self.stale_seen.get(r, 0) + 1
                if self.stale_seen[r] < 2:              # the checks API may lag the run by a poll
                    continue
                names = ", ".join(c["name"] for c in cs)
                if self.healed.get(r, ("",))[0] == "stale":
                    raise PlatformError(f"check(s) {names} of run {rid} ({slug}) stay in progress although the run "
                                        "completed, also after a rerun", hint=f"gh run view {rid} -R {slug}; escalate")
                if not budget.allow_rerun(self.run_id):
                    self.refused, self.refused_checks = budget.REFUSED_RERUN, cs
                    continue
                say(f"  rerun    run {rid}: {names} in progress, but the run completed (stale)")
                gh_run_action("rerun", rid, slug, cwd=self.repo)
                runs.rerun(self.run_id, ", ".join(sorted(c["name"] for c in cs)), "stale")
                self.healed[r] = ("stale", now())
                self.stale_seen.pop(r, None)
                continue
            self.stale_seen.pop(r, None)
            if running or not all(c.get("state") in QUEUED for c in cs):
                self.queued_since.pop(r, None)
                continue
            since = self.queued_since.setdefault(r, wait_clock())
            if wait_clock() - since <= self.queue_timeout:
                continue
            if self.healed.get(r, ("",))[0] == "queued":
                labels = runner_labels(slug, rid) or "?"
                raise PlatformError(f"jobs of run {rid} ({slug}) queued for {int(wait_clock() - since)}s again after a cancel "
                                    f"and rerun: the runner set {labels} picks up no jobs",
                                    hint="check the ARC listener and runner pods of that scale set; escalate")
            if not budget.allow_rerun(self.run_id):
                self.refused, self.refused_checks = budget.REFUSED_RERUN, cs
                continue
            say(f"  rerun    run {rid}: only queued jobs for {int(wait_clock() - since)}s (cancel + rerun)")
            cancel_and_rerun(self.repo, slug, rid)
            runs.rerun(self.run_id, ", ".join(sorted(c["name"] for c in cs)), "stuck")
            self.healed[r] = ("queued", now())
            self.queued_since.pop(r, None)


def run_status(slug: str, rid: str) -> str:
    return gh(["run", "view", rid, "-R", slug, "--json", "status", "-q", ".status"], cwd=Path("."), check=False).strip()


def runner_labels(slug: str, rid: str) -> str:
    return gh(["api", f"repos/{slug}/actions/runs/{rid}/jobs", "--jq",
               '[.jobs[] | select(.status == "queued") | .labels[]] | unique | join(",")'], cwd=Path("."), check=False).strip()


def cancel_and_rerun(repo: Path, slug: str, rid: str, wait: float = 120) -> None:
    gh_run_action("cancel", rid, slug, cwd=repo)
    begin = now()
    while run_status(slug, rid) != "completed" and now() - begin < wait:
        sleep(5)
    gh_run_action("rerun", rid, slug, cwd=repo)


class NoChecks(PlatformError):
    """No check was reported within the grace period (spec 087: told apart by type, not by message)."""


class AwaitingApproval(NoChecks):
    """The head's runs wait for approval (`action_required`: a fork PR's runs, or environment protection rules), so no check is reported (#1238)."""


class Conflicting(PlatformError):
    """The PR conflicts with its base, so its CI never ran; the checks that did (CodeQL) prove nothing (#221)."""


class ChecksPending(PlatformError):
    """The timeout ran out with checks still pending; `checks` holds their names."""

    def __init__(self, message: str, hint: str | None = None, checks: list[str] | None = None) -> None:
        super().__init__(message, hint=hint)
        self.checks = checks or []


def pr_workflows(repo: Path) -> bool:
    """Whether a workflow of the repo's checkout runs on pull requests (`pull_request` or `pull_request_target` in `on:`)."""
    try:
        files = list((Path(repo) / ".github" / "workflows").glob("*.y*ml"))
    except OSError:
        return False
    for f in files:
        try:
            if re.search(r"^\s*(?:on:\s*\[?.*\b)?pull_request(?:_target)?\b", f.read_text(errors="replace"), re.M):
                return True
        except OSError:
            continue
    return False


def wait_checks(watch: CheckWatch, timeout: float, interval: float) -> tuple[str, list[dict], list[dict]]:
    """Poll until every check concluded or one is red. A PR without any check, or one that conflicts with its base, is
    never green. Time slept out a GitHub rate limit counts towards neither the grace period nor the timeout, and a poll
    during which such a wait happened is read again before anything is reported (#1152)."""
    begin = said = wait_clock()
    seen = False
    blind = 0.0                           # #356: seconds gh could not be asked; they do not count towards NO_CHECKS_GRACE
    backoff = interval
    failing_since: float | None = None    # #1347: gh failures in a row end the wait after GH_FAIL_LIMIT
    while True:
        paused = core.rate_waited()
        try:
            status, cs, failed = watch.poll()
        except GhError as e:
            failing_since = wait_clock() if failing_since is None else failing_since
            if wait_clock() - begin > timeout:
                raise
            if wait_clock() - failing_since > GH_FAIL_LIMIT and "rate limit" not in str(e).lower():   # a rate limit ends (#356)
                raise GhError(f"gh failed for {int(wait_clock() - failing_since)}s in a row while reading the checks of "
                              f"{watch.pr}: {e}", hint=f"run `gh pr checks {watch.pr}` by hand; escalate when it keeps "
                                                     "failing (GitHub outage, auth)") from e
            say(f"  gh error {e}; retrying in {int(backoff)}s")
            sleep(backoff)
            blind += backoff
            backoff = min(backoff * 2, NO_CHECKS_GRACE)
            continue
        backoff, failing_since = interval, None
        if core.rate_waited() > paused:   # #1152: the answer straddles a rate-limit wait; read the checks again first
            say(f"  waited {int(core.rate_waited() - paused)}s for GitHub's rate limit; reading the checks again")
            continue
        seen = seen or bool(cs)
        if status == "green" and watch.conflicting():
            raise _conflicting(watch)
        if status != "pending":
            runs.ci_round(watch.run_id)
            return status, cs, failed
        waited = wait_clock() - begin
        held = watch.awaiting_approval()
        if not cs and held:                  # #1238: nothing runs until a maintainer approves them; say so at once
            raise AwaitingApproval(f"{held} run(s) wait for approval: approve them in Actions",
                                   hint=f"{watch.pr}: a fork PR's runs, or runs held by an environment's protection rules, "
                                        "report no check until approved; run the command again after")
        if not cs and not seen and waited - blind > NO_CHECKS_GRACE:     # once checks were seen, an empty answer is a gh hiccup (#370)
            if watch.conflicting():
                raise _conflicting(watch)
            raise NoChecks(f"no CI checks were reported on {watch.pr} after {NO_CHECKS_GRACE}s",
                           hint="is CI set up for pull requests, and is a runner online (vars.CI_RUNNER)? "
                                "Merging without any check is never done automatically")
        if waited > timeout:
            pending = [c["name"] for c in cs if c.get("bucket") == "pending"] + watch.missing or ["a workflow run that reports no checks yet (queued)"]
            shown = [f"{c['name']}{_running_for(c)}" for c in cs if c.get("bucket") == "pending"] + watch.missing or pending
            raise ChecksPending(f"checks on {watch.pr} still pending after {int(timeout)}s: {', '.join(shown)}",
                                hint="a running check is not stuck, whatever its start time looks like (GitHub times are UTC): "
                                     "cplat itself reruns a run whose jobs only queue; run the command again later", checks=pending)
        if wait_clock() - said >= WAIT_LINE_EVERY:      # #1315: silence is never read as a hang
            said = wait_clock()
            say(f"  waiting  {int(waited) // 60}m on {watch.waiting_on(cs)}")
        sleep(interval)


def _running_for(check: dict) -> str:
    """` (running 17m)` from the check's `startedAt` (UTC, from the API), so no session compares clocks and time zones itself."""
    try:
        began = dt.datetime.fromisoformat(str(check["startedAt"]).replace("Z", "+00:00"))
    except (KeyError, ValueError):
        return ""
    if began.tzinfo is None or began.year < 2000:     # gh prints 0001-01-01 for a check that has not started
        return ""
    return f" (running {max(0, int((dt.datetime.now(dt.timezone.utc) - began).total_seconds() // 60))}m)"


def _conflicting(watch: CheckWatch) -> Conflicting:
    return Conflicting(f"{watch.pr} conflicts with its base branch, so no pull_request workflow ran on it",
                       hint="merge the base branch into the PR branch and push, then wait again")


NO_ALERT = "code scanning: check red, but no open alert on the PR"


def _pr_number(pr: str | None) -> int:
    m = re.search(r"(\d+)(?:[/?#].*)?$", str(pr or ""))
    return int(m.group(1)) if m else 0


def _codescan_check(repo: Path, c: dict, tool: str, pr: str | None, log_it: bool = True) -> failsum.CiCheck:
    """Spec 241: a red code-scanning check as alert lines; the alerts (or the `Denied`) stay in `c["_code_scanning"]`."""
    slug = core.url_slug(c.get("link") or "") or core.url_slug(str(pr or "")) or ""
    try:
        found = codescan.red_check_alerts(repo, slug, _pr_number(pr), tool)
        c["_code_scanning"] = found
        text = codescan.lines(found)
        keys = tuple(a.key() for a in found)
        if not found:                     # #1493: the check's annotations still name the places to restructure
            notes = codescan.annotations(repo, c)
            text = [NO_ALERT, *notes, *([codescan_land.BRIEF] if notes else [])]
            keys = tuple(f"annotation|{n.split(' ', 2)[1].rstrip(':').rsplit(':', 1)[0]}" for n in notes if n.startswith("annotation "))
    except codescan.Denied as e:
        c["_code_scanning"] = e
        text, keys = [codescan.denied_reason(e)], ()
    body = "\n".join(text) + "\n"
    log = None
    if log_it:
        log = quiet._log_path(repo, "ci-" + (re.sub(r"[^A-Za-z0-9._-]+", "-", c["name"]).strip("-") or "check"))
        log.write_text(body)
    return failsum.CiCheck(c["name"], c.get("link") or "", log, body, verbatim=tuple(text), fmt="code-scanning", keys=keys)


def _ci_checks(repo: Path, failed: list[dict], pr: str | None = None) -> list[failsum.CiCheck]:
    """Spec 108: one `gh run view --log-failed` per run; each failed check's own lines are saved under the quiet log directory."""
    fetched: dict[tuple[str, str], str] = {}
    errors: dict[tuple[str, str], str] = {}
    out: list[failsum.CiCheck] = []
    for c in failed:
        tool = codescan.tool_of(repo, c)
        if tool:
            out.append(_codescan_check(repo, c, tool, pr))
            continue
        r = run_of(c)
        link = c.get("link") or ""
        if not r:
            out.append(failsum.CiCheck(c["name"], link, None, None))
            continue
        if r not in fetched and c.get("_log_failed") is not None:
            fetched[r] = c["_log_failed"]
        if r not in fetched:
            fetched[r] = gh(["run", "view", r[1], "-R", r[0], "--log-failed"], cwd=repo, check=False)
            errors[r] = GH_ERRORS.get("run view", "")
        rows = fetched[r].splitlines(keepends=True)
        own = [ln for ln in rows if ln.split("\t", 1)[0] == c["name"]] or rows
        text, why = "".join(own), errors.get(r, "")
        if not text.strip():
            text, why = (c["_job_log"], why) if c.get("_job_log") else _job_log(repo, r[0], c, why)
        log = None
        if text.strip():
            log = quiet._log_path(repo, "ci-" + (re.sub(r"[^A-Za-z0-9._-]+", "-", c["name"]).strip("-") or "check"))
            log.write_text(text)
        out.append(failsum.CiCheck(c["name"], link, log, text if log else None, None if log else _no_log(why, link)))
    return out


ANSI = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")


def _job_log(repo: Path, slug: str, c: dict, why: str) -> tuple[str, str]:
    """#399: GitHub serves `--log-failed` only once the whole run is complete; a finished job's own log is there before that.
    Its lines get the `--log-failed` job/step columns (step unknown), so the summary reads them alike."""
    m = re.search(r"/job/(\d+)", c.get("link") or "")
    if not m:
        return "", why
    path = f"repos/{slug}/actions/jobs/{m.group(1)}/logs"
    # #825: `gh run view --log-failed` refuses a log with terminal escape sequences; `gh api` prints it on request
    raw = gh(["api", path, "--allow-escape-sequences"], cwd=repo, check=False)
    if "unknown flag" in GH_ERRORS.get(f"api {path}", ""):   # #1038: a gh before the flag prints the log without it
        raw = gh(["api", path], cwd=repo, check=False)
    raw = ANSI.sub("", raw)
    text = "".join(f"{c['name']}\t\t{ln}" for ln in raw.splitlines(keepends=True) if ln.strip())
    return text, GH_ERRORS.get(f"api {path}", "") or why


def _no_log(why: str, link: str) -> str:
    """Why a failed Actions check has no log lines (#399), for the summary's `log: none (...)`."""
    first = next((ln.strip() for ln in why.splitlines() if ln.strip()), "")
    if "in progress" in first:
        return f"run still in progress, no log for this job yet: {link}"
    return f"gh error: {first}: {link}" if first else f"GitHub returned no log lines: {link}"


def red_summary(repo: Path, pr: str, cs: list[dict], failed: list[dict]) -> tuple[list[str], failsum.Summary | None]:
    """The lines that brief the agent on red checks, and the failure summary they hold (None when summaries are off)."""
    title = f"RED: {len(failed)} of {len(cs)} check(s) failed on {pr}: " + ", ".join(c["name"] for c in failed)
    on, reason = failsum.enabled(repo)
    if not on:
        scan: list[str] = []
        for c in failed:
            if tool := codescan.tool_of(repo, c):
                scan += _codescan_check(repo, c, tool, pr, log_it=False).verbatim or ()
        return [title, *scan, f"summaries: off ({reason})", *failure_logs(repo, failed), *rerun_lines(failed)], None
    summary = failsum.summarize_ci(title, _ci_checks(repo, failed, pr), root=repo)
    for c in summary.checks:
        if c.log and not c.log.startswith("none"):
            failsum.write_sidecar(Path(c.log), failsum.Summary(title, [c]))
    return [*summary.render(fence_kind="CI log excerpt").splitlines(), *rerun_lines(failed)], summary


def rerun_lines(failed: list[dict]) -> list[str]:
    """#880: the run of each red check and the command that reruns exactly it (a workflow can have sibling runs per push)."""
    by_run: dict[tuple[str, str], list[str]] = {}
    for c in failed:
        if r := run_of(c):
            by_run.setdefault(r, []).append(c["name"])
    return [f"run {rid} ({', '.join(names)}): gh run rerun {rid} -R {slug} --failed" for (slug, rid), names in by_run.items()]


def red(repo: Path, pr: str, cs: list[dict], failed: list[dict]) -> list[str]:
    return red_summary(repo, pr, cs, failed)[0]


def refused(repo: Path, st: dict, reason: str, lines: list[str]) -> list[str]:
    """Spec 102: the budget refused a CI rerun. The wait ends red; the ship is escalated (cause decision)."""
    limit = reason.rsplit(": ", 1)[-1]
    escalate(repo, budget.stop(st.get("run_id"), limit, "ci rerun", st.get("phase")), "decision", evidence="\n".join(lines), stage="ci")
    return [reason, *lines]


def land(repo: Path, timeout: float, interval: float, queue_timeout: float = QUEUE_TIMEOUT) -> tuple[bool, list[str]]:
    """Push local commits, wait for the PR's checks: the first red one ends the wait; all green → merge the before-merge
    gitops PRs, then the PR (unless --no-merge). Returns (merged_or_green, report lines)."""
    import merge_lock
    st = require_state(repo)
    _resume_step(repo, st, "land")
    if drop_foreign_pr(repo, st):              # #1349: never wait on or merge a PR of the repository origin no longer is
        save_state(repo, st)
    pr = st.get("pr")
    if not pr:
        raise PlatformError("the run has no PR yet", hint="cplat component ship pr --title <title> --body-file .pr-body.md")
    st.setdefault("code_scanning", {})["rewaits"] = 0     # spec 241: at most 2 re-waits per land
    state = json.loads(gh(["pr", "view", pr, "--json", "state,mergeCommit"], cwd=repo) or "{}")
    if state.get("state") == "MERGED":
        return _merged(repo, st, (state.get("mergeCommit") or {}).get("oid", ""), ["already merged"], cleanup_of=pr)
    if state.get("state") == "CLOSED":
        raise PlatformError(f"{pr} was closed without merging", hint="reopen it, or `cplat component ship escalate 'PR closed'`")
    import land_trace
    if found := land_trace.lost(repo):        # #1513: a built spec losing its last test is the person's call, never a merge
        why = land_trace.reason(found)
        escalate(repo, why, "decision", questions=[land_trace.question(found)])
        return False, [f"NOT MERGED: {why}", f"escalated (cause decision): {land_trace.question(found)}"]
    if st.get("spec") and st.get("branch") and _merges(repo, st) and \
            run(["git", "symbolic-ref", "--short", "-q", "HEAD"], cwd=repo, check=False).stdout.strip() == st["branch"]:
        import land_bookkeeping                 # #1656: never merge a spec at `building`; push_ahead carries the commit to the PR
        for line in land_bookkeeping.finish(repo, str(st["spec"]), run):
            say(line)
    import dispatch_policy                  # spec 167: every merge into main holds the repo merge lock
    slug, who = merge_lock.slug_of(repo, pr), merge_lock.who_of(pr)
    whole = _merges(repo, st) and "e2e" in dispatch_policy.serialize(repo)   # with e2e: the whole land phase
    try:
        import land_merge
        with land_merge.lock(repo, pr, slug, who, timeout, min(interval, 5)) if whole else contextlib.nullcontext() as hold:
            return _land(repo, st, pr, timeout, interval, queue_timeout, (slug, who, whole), hold)
    except land_merge.SpecDiffers as e:     # AC-266.8: both sides changed the approved text: a person's decision, never a re-plan
        number = e.spec.split("-", 1)[0]
        escalate(repo, str(e), "decision", questions=[
            f"Which text holds for {e.spec}: main's or this branch's? Differing: {', '.join(e.criteria or e.what)} "
            f"(suggested: main's, then re-plan with /component:plan {number})"])
        raise LandStopped(str(e)) from e
    except land_merge.Unresolvable as e:    # spec 266: a conflict that names paths goes back to the build (before Conflict: its base)
        _one_session_conflict(repo, st, e)
        if not e.paths:
            raise PlatformError(str(e), hint=CONFLICT_HINT) from e
        import land_replan
        try:
            line = land_replan.back_to_build(repo, load_state(repo) or st, pr, list(e.paths))
        except land_replan.LandStop as stop:
            raise LandStopped(stop.reason) from e
        raise BackToBuild([line]) from e
    except merge_lock.Conflict as e:        # spec 171: only a conflict that is not a generated file's reaches here
        _one_session_conflict(repo, st, e)
        raise PlatformError(str(e), hint=CONFLICT_HINT) from e


def _one_session_conflict(repo: Path, st: dict, e: Exception) -> None:
    """AC-292.11: a conflict with main on the one-session path stops for the person (no plan to re-plan, A12)."""
    if not one_session(repo, st):
        return
    why = "conflict with main: a person resolves it (a one-session build is not re-planned)"
    escalate(repo, why, "decision", evidence=str(e))
    raise LandStopped(why) from e


class BackToBuild(Exception):
    """`ship land` sent the PR back to the build (spec 266): the lines to print, exit code 3."""

    def __init__(self, lines: list[str]):
        super().__init__("\n".join(lines))
        self.lines = lines


class AwaitingPerson(Exception):
    """`ship land` found spec corrections nobody approved yet (spec 269): the lines to print, exit code 5."""

    def __init__(self, lines: list[str]):
        super().__init__("\n".join(lines))
        self.lines = lines


class LandStopped(Exception):
    """`ship land` stopped after one land re-plan (spec 266); already escalated: `STOPPED: <reason>`, exit 1."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


CONFLICT_HINT = "merge conflicts with main: rebase is a human decision; cplat component ship escalate 'merge failed'"


def push_ahead(repo: Path, st: dict, pr: str, watch: CheckWatch) -> str | None:
    """Spec 171 (AC-171.5): local commits of the feature branch that the PR does not have are checked (`devbox run ci`, with
    the PR's own title, body and labels) and pushed before any check is read. The line it says; None when nothing is ahead."""
    import land_merge
    branch = st.get("branch")
    if not branch:
        return None
    run(["git", "fetch", "-q", "origin", branch], cwd=repo, check=False)
    try:
        head = json.loads(gh(["pr", "view", pr, "--json", "headRefOid"], cwd=repo, check=False) or "{}").get("headRefOid") or ""
    except (ValueError, AttributeError):
        head = ""
    if not head:
        return None
    counted = run(["git", "rev-list", "--count", f"{head}..refs/heads/{branch}"], cwd=repo, check=False)
    n = int(counted.stdout.strip()) if counted.returncode == 0 and counted.stdout.strip().isdigit() else 0
    if n == 0:
        return None
    try:
        meta = json.loads(gh(["pr", "view", pr, "--json", "title,body,labels"], cwd=repo, check=False) or "{}")
    except (ValueError, AttributeError):
        meta = {}
    title = meta.get("title") or ""
    cur = run(["git", "symbolic-ref", "--short", "-q", "HEAD"], cwd=repo, check=False).stdout.strip()
    reason = "" if cur == branch else f"the checkout is on {cur or 'no branch'}, not on {branch}"
    if not reason:
        import spec_land_join
        for line in spec_land_join.join(repo, st["spec"]):    # spec 254: nothing is pushed before the spec PR landed
            say(line)
        run_ci(repo, {"PR_TITLE": title, "PR_BODY": meta.get("body") or "",
                      "PR_LABELS": ",".join(lb.get("name", "") for lb in meta.get("labels") or [] if isinstance(lb, dict))})
        try:
            base = json.loads(gh(["pr", "view", pr, "--json", "baseRefName"], cwd=repo, check=False) or "{}").get("baseRefName") or "main"
        except (ValueError, AttributeError):
            base = "main"
        watch.expect_required(base)
        pushed = run(["git", "push", "-q", "origin", branch], cwd=repo, check=False)
        if pushed.returncode != 0:
            lines = [ln.strip() for ln in (pushed.stderr or pushed.stdout or "").splitlines() if ln.strip()]
            reason = lines[-1] if lines else f"exit {pushed.returncode}"
    if reason:
        say(f"  push of {branch} failed: {reason}")
        raise PlatformError(f"local commits not pushed: {n} commit(s) ahead of the PR head",
                            hint=f"cplat component ship pr --title '{title}' --body-file {core.PR_BODY}")
    sha = run(["git", "rev-parse", f"refs/heads/{branch}"], cwd=repo, check=False).stdout.strip()
    line = f"pushed {n} local commit(s) to {branch}: waiting for the checks of {sha[:7]}"
    say(line)
    if not land_merge.await_head(watch, sha):
        raise PlatformError(f"GitHub does not show the pushed head {sha[:7]} of {pr} yet", hint="run the land again")
    return line


def _land(repo: Path, st: dict, pr: str, timeout: float, interval: float, queue_timeout: float,
          lock: tuple[str, str, bool], hold=None) -> tuple[bool, list[str]]:
    import land_merge
    watch = CheckWatch(repo, pr, queue_timeout, st.get("run_id"))
    push_ahead(repo, st, pr, watch)
    rounds = land_merge.Rounds()                 # one budget of regeneration rounds for the whole land
    carried: list[str] = []                      # spec 241: what the handler said in passes that waited again
    while True:
        mode = land_merge.for_spec(repo, st.get("spec"))      # spec 266: the land settles its own spec.md and plan.md
        status, cs, failed, regenerated = land_merge.wait_green(repo, pr, watch, timeout, interval, rounds, run, mode=mode)
        try:  # agent metrics (spec 089): never changes the result
            import runs_agents
            runs_agents.red_ci(st.get("run_id"), repo, [c["name"] for c in failed] if status == "red" else [])
        except Exception:  # noqa: BLE001
            pass
        if status == "red":
            try:
                import validate
                validate.record_ci_red(repo, [c["name"] for c in failed])   # spec 103: misses of the change-aware loop
            except Exception:  # noqa: BLE001
                pass
            lines, summary = red_summary(repo, pr, cs, failed)
            if watch.refused:
                st["fix_rounds"] = st.get("fix_rounds", 0) + 1
                save_state(repo, st)
                return False, refused(repo, st, watch.refused, lines)
            outcome = codescan_land.handle(repo, st, pr, failed)   # spec 241: code-scanning alerts
            if outcome.kind == codescan_land.STOP:
                return False, lines + carried + outcome.lines
            if outcome.kind == codescan_land.REWAIT:
                carried += outcome.lines
                _rewait(repo, st, pr, watch, interval, outcome.exclude)
                watch = CheckWatch(repo, pr, queue_timeout, st.get("run_id"))
                continue
            st["fix_rounds"] = st.get("fix_rounds", 0) + 1
            save_state(repo, st)
            lines += carried + outcome.lines
            if one_session(repo, st):          # AC-292.11: a red CI is a red check of the build: a round, or the stop
                _one_session_red(repo, st, pr, lines)
            text ="\n".join(lines)
            if summary and outcome.exclude:
                summary = failsum.Summary(summary.title, [c for c in summary.checks if c.name not in outcome.exclude])
            why = budget.attempt(repo, "ci", text, len(failed), [c["name"] for c in failed],
                                 normalized=summary.normalized() if summary else None)   # spec 102: no progress
            if why:
                escalate(repo, why, "code", evidence=text, stage="ci", summary=text if summary else None)
                lines.append(why)
            return False, lines
        lines = [*regenerated, f"GREEN: all {len(cs)} check(s) passed on {pr}"]
        _await_corrections(repo, st, lines)
        if one_session(repo, st):              # AC-292.11: ends at the open PR, never merges
            return _one_session_green(repo, st, pr, lines, watch, timeout, interval, rounds)
        if not st.get("merge", True):
            st["phase"] = "done"
            st["deploy_lines"] = []
            save_state(repo, st)
            return True, lines + ["not merged (--no-merge): merge the PR (and its gitops PRs) yourself, then run `/component:ship` "
                                  "again to wait for dev"]
        slug, who, whole = lock
        with contextlib.nullcontext(hold) if whole else land_merge.lock(repo, pr, slug, who, timeout, min(interval, 5)) as hold:
            try:
                result = _merge_locked(repo, st, pr, watch, lines, timeout, interval, queue_timeout, rounds, hold)
            finally:
                land_merge.record_land(repo, pr, watch, hold, mode)
        if not isinstance(result, Again):
            return result[0], [*carried, *result[1]]
        carried += result[1]
        watch = CheckWatch(repo, pr, queue_timeout, st.get("run_id"))


def _one_session_red(repo: Path, st: dict, pr: str, lines: list[str]) -> None:
    """A red CI on a one-session run: back to the building session as a round; with the rounds used up it stops, PR open."""
    if not onesession_state.add_round(repo, st["spec"], "red CI"):
        why = f"after {onesession_state.ROUND_CAP} rounds: red CI on {pr}; {pr} stays open and is not ready"
        escalate(repo, why, "code", evidence="\n".join(lines), stage="ci")
        raise LandStopped(why)
    st["phase"] = "build"
    save_state(repo, st)
    raise BackToBuild([*lines, f"back to build: red CI on {pr}; fix in the building session and submit again"])


def _one_session_green(repo: Path, st: dict, pr: str, lines: list[str], watch: CheckWatch, timeout: float,
                       interval: float, rounds) -> tuple[bool, list[str]]:
    """Green CI on a one-session run: the branch is caught up with main first (a conflict stops for the person, the PR is
    never merged), then ready when the review is current for the code tree, else back to the build."""
    import land_merge
    settled = land_merge.settle(repo, pr, watch, timeout, interval, rounds, run,
                                before_merge=lambda: (False, []),     # refuses: settle catches up and checks, never merges
                                mode=land_merge.CATCH_UP)
    lines = [*lines, *settled.lines]
    if settled.updated:
        run(["git", "pull", "-q", "--ff-only", "origin", st.get("branch") or "HEAD"], cwd=repo, check=False)
    if settled.failed:                                # the checks of the caught-up head are red
        _one_session_red(repo, st, pr, lines)
    n = _number(repo, st["spec"])
    if not onesession_state.review_current(repo, st["spec"]):
        st["phase"] = "build"
        save_state(repo, st)
        raise BackToBuild([*lines, f"back to build: changed after the review ({_head7(repo)}); submit again"])
    st["phase"] = "done"
    st["deploy_lines"] = []
    save_state(repo, st)
    return True, [*lines, f"ready: {pr} passed CI and the review; a person merges it, then /component:ship {n} waits for dev"]


def _await_corrections(repo: Path, st: dict, lines: list[str]) -> None:
    """Spec 269 (AC-269.7): a pending spec correction is approved once by the person before anything merges, whatever
    `gates.approve_specs` says. Unattended, the stop is escalated with one keyed question per item; attended, the items
    and the answer commands are listed. `AwaitingPerson` carries the lines, exit 5."""
    import corrections
    import corrections_pr
    items = corrections_pr.waiting(repo, st["spec"])
    if not items:
        return
    attended = corrections.person_present()
    out = [*lines, *corrections_pr.lines(st["spec"], items, attended)]
    if not attended:
        st["corrections"] = items
        save_state(repo, st)
        texts, keys = corrections_pr.questions(items)
        escalate(repo, out[len(lines)], "decision", questions=texts, keys=keys)
    raise AwaitingPerson(out)


SETTLE = 300              # seconds the dismissed code-scanning check gets to turn green before a new analysis is started


class Again(tuple):
    """Sentinel of `_merge_locked` (spec 241): wait for the checks once more; item 1 holds the lines to carry."""


def _rewait(repo: Path, st: dict, pr: str, watch: CheckWatch, interval: float, names: list[str]) -> None:
    """Spec 241: after alerts were dismissed, poll their check for `SETTLE` s; still red, start a new analysis with an empty
    signed commit pushed through `push_ahead`. The caller waits for the checks again; no fix round, no attempt."""
    begin = wait_clock()
    while True:
        red_ = [c for c in checks(repo, pr) if c["name"] in names and c.get("bucket") in FAILED]
        if not red_:
            return
        left = SETTLE - (wait_clock() - begin)
        if left <= 0:
            break
        time.sleep(max(0.0, min(interval, left)))
    numbers = ", ".join(f"#{e['number']}" for e in (st.get("code_scanning") or {}).get("dismissed", []))
    run(["git", "commit", "-s", "--allow-empty", "-m", f"ci: run code scanning again after dismissing alerts {numbers}".rstrip()],
        cwd=repo)
    push_ahead(repo, st, pr, watch)


def _merge_locked(repo: Path, st: dict, pr: str, watch: CheckWatch, lines: list[str], timeout: float, interval: float,
                  queue_timeout: float, rounds, hold=None) -> tuple[bool, list[str]]:
    """Inside the merge lock (spec 171): `land_merge.settle` catches the branch up, regenerates a conflict in a generated
    file, merges on the head its checks were judged on and cleans up; the before-merge gitops PRs and a draft go first."""
    import land_merge

    def before_merge() -> tuple[bool, list[str]]:
        ok, more = merge_gitops(repo, st, "before-merge", timeout, interval, queue_timeout)
        if ok:
            _ready_if_draft(repo, pr)
        return ok, more

    try:
        settled = land_merge.settle(repo, pr, watch, timeout, interval, rounds, run, before_merge=before_merge,
                                   mode=land_merge.for_spec(repo, st.get("spec")), hold=hold)
    except land_merge.Unresolvable:      # spec 266: `land()` decides between back to build and the human stop
        raise
    except land_merge.MergeRefused:
        raise
    except land_merge.MergeFailed as e:
        if "draft" in str(e).lower():
            raise land_merge.MergeFailed(str(e), hint=f"the PR is a draft: gh pr ready {pr}, then run land again") from e
        raise land_merge.MergeFailed(str(e), hint="read the error, then run cplat component ship land again") from e
    lines += settled.lines
    if settled.status == "merged":
        return _merged(repo, st, settled.sha, lines)
    if settled.updated:
        run(["git", "pull", "-q", "--ff-only", "origin", st.get("branch") or "HEAD"], cwd=repo, check=False)   # the local branch follows
    if not settled.cs and not settled.failed:      # the before-merge gitops PRs stopped it: no check of this PR was red
        return False, lines
    shown = red(repo, pr, settled.cs, settled.failed)
    outcome = codescan_land.handle(repo, st, pr, settled.failed)   # spec 241
    if outcome.kind == codescan_land.STOP:
        return False, lines + shown + outcome.lines
    if outcome.kind == codescan_land.REWAIT:
        _rewait(repo, st, pr, watch, interval, outcome.exclude)
        return Again((False, outcome.lines))
    st["fix_rounds"] = st.get("fix_rounds", 0) + 1
    save_state(repo, st)
    return False, lines + shown + outcome.lines


def _merged(repo: Path, st: dict, sha: str, lines: list[str], cleanup_of: str | None = None) -> tuple[bool, list[str]]:
    """The merge is recorded first, so no local step after it can lose it; `cleanup_of` (a PR merged before this land) is
    cleaned up now, a land that merged itself has its cleanup lines already."""
    st["merge_sha"] = sha
    st["phase"] = "deploy"
    save_state(repo, st)
    prod = st.get("product") or {}
    if prod.get("joint") and re.fullmatch(r"[0-9a-f]{40}", sha or ""):   # spec 144: pin-dev skips this build
        import appship_joint
        lines = [*lines, appship_joint.push_marker(Path(prod["dir"]), prod["spec"], service_name(repo), sha)]
    if cleanup_of:
        import land_merge
        lines = [*lines, *land_merge.cleanup(repo, cleanup_of, run)]
    import milestones
    lines = [*lines, *milestones.pr_merged(repo, st["pr"])]
    try:   # spec 239: pending deferred test approvals never block the merge, the land says they are waiting
        import merge_lock
        import testdiff_defer
        n = (testdiff_defer.pending_count(merge_lock.slug_of(repo, st.get("pr") or ""), st["spec"])   # the PR's own repository
             if st.get("spec") else 0)
        if n:
            lines.append(f"merged with {n} pending deferred test approval(s): confirm or revert with cplat spec deferred "
                         f"{st['spec'].split('-', 1)[0]}")
    except Exception as e:  # noqa: BLE001
        lines.append(f"note: pending deferred test approvals not counted: {e}")
    return True, lines


# ---------------- gitops tasks (spec 076) ----------------

def plan_meta(repo: Path, st: dict) -> dict:
    try:
        sp = specmod.find(repo, st["spec"])
    except PlatformError:
        return {}
    return sp.plan[0] if sp.plan else {}


def gitops_tasks(repo: Path, st: dict, order: str | None = None) -> list[dict]:
    """The plan's tasks with `repo:`, in plan order."""
    return [t for t in plan_meta(repo, st).get("tasks") or []
            if isinstance(t, dict) and t.get("repo") and (order is None or t.get("order") == order)]


def _gitops_task(repo: Path, st: dict, task_id: str) -> dict:
    hit = [t for t in gitops_tasks(repo, st) if t.get("id") == task_id]
    if not hit:
        known = ", ".join(t["id"] for t in gitops_tasks(repo, st)) or "none"
        raise PlatformError(f"'{task_id}' is not a gitops task of {st['spec']} (gitops tasks: {known})",
                            hint="a gitops task is a plan task with `repo: <owner>/<gitops-repo>` and `order:`")
    return hit[0]


def gitops_checkout(repo: Path, slug: str) -> Path:
    """Outside the clone's git dir (spec 279): Claude Code protects writes below `.git`, so a session could not edit there."""
    import gitops_cover
    return gitops_cover.gitops_root(repo) / slug.replace("/", "__")


def _covered_line(task_id: str, info: dict) -> str:
    return f"gitops task {task_id} is covered by {info['pr']} ({'merged' if info.get('merged') else 'open'}); nothing to commit"


def gitops_use(repo: Path, task_id: str, url: str, by: str | None = None) -> dict:
    """Record the PR `url` as the PR of gitops task `task_id` when it covers the task (spec 279)."""
    import gitops_cover
    st = require_state(repo)
    t = _gitops_task(repo, st, task_id)
    old = (st.get("gitops") or {}).get(task_id) or {}
    if old.get("pr") and not old.get("recorded"):
        raise PlatformError(f"gitops task {task_id} already has its own PR {old['pr']}")
    pr = gitops_cover.facts(url, repo)
    why = gitops_cover.reasons(t, pr)
    if why:
        raise PlatformError(f"{url} does not cover gitops task {task_id}: {'; '.join(why)}")
    entry = gitops_cover.record(st, t, pr, by or gitops_cover.opened_by(st, url))
    save_state(repo, st)
    return entry


def _use_line(task_id: str, info: dict) -> str:
    tail = "; it lands with the system ship (spec 144)" if info.get("with_system") else ""
    return f"gitops task {task_id} uses {info['pr']} ({'merged' if info.get('merged') else 'open'}){tail}"


def gitops_prepare(repo: Path, task_id: str) -> Path | None:
    """The checkout of the task's gitops repo on `spec/<spec>-<task>`; None when a PR covers the task (spec 279)."""
    return _prepare(repo, task_id)[1]


def _prepare(repo: Path, task_id: str) -> tuple[list[str], Path | None]:
    """The lines `gitops prepare` prints and the checkout (None when a recorded or passed-on PR covers the task)."""
    import gitops_cover
    st = require_state(repo)
    t = _gitops_task(repo, st, task_id)
    info = (st.get("gitops") or {}).get(task_id) or {}
    if info.get("recorded") and info.get("pr"):
        return [_covered_line(task_id, info)], None
    notes: list[str] = []
    if st.get("product") and not info.get("pr"):
        for url, by in gitops_cover.passed_on(repo, st):
            why = gitops_cover.reasons(t, gitops_cover.facts(url, repo))
            if why:
                notes.append(f"note: {url} does not cover gitops task {task_id}: {'; '.join(why)}; the task gets its own branch")
                continue
            entry = gitops_use(repo, task_id, url, by)
            return notes + [_covered_line(task_id, entry)], None
    d, branch = gitops_checkout(repo, t["repo"]), f"spec/{st['spec']}-{task_id}"
    if not (d / ".git").exists():
        d.parent.mkdir(parents=True, exist_ok=True)
        run(["gh", "repo", "clone", t["repo"], str(d), "--", "-q"], cwd=repo)
    else:
        run(["git", "fetch", "-q", "origin"], cwd=d)
    if run(["git", "rev-parse", "--verify", "-q", branch], cwd=d, check=False).returncode == 0:
        run(["git", "switch", "-q", branch], cwd=d)
    elif run(["git", "rev-parse", "--verify", "-q", f"origin/{branch}"], cwd=d, check=False).returncode == 0:
        run(["git", "switch", "-q", "-c", branch, f"origin/{branch}"], cwd=d)      # pushed by a run before spec 279
    else:
        run(["git", "switch", "-q", "-c", branch, "origin/main"], cwd=d)
    st = require_state(repo)
    st.setdefault("gitops", {}).setdefault(task_id, {}).update({"repo": t["repo"], "order": t["order"], "branch": branch})
    save_state(repo, st)
    return notes + [f"gitops checkout for {task_id}: {d}",
                    f"edit the task's files there; then cplat component ship gitops pr {task_id} --title <title> "
                    "--body-file <file> validates, commits and opens the draft PR"], d


SERVICE_REF = re.compile(r"^\s*service-ref\s*:", re.I | re.M)   # candidate lines of the spec 098 marker


def with_service_ref(body: str, ref: str) -> str:
    """`body` with exactly one line `Service-ref: <ref>` (ref = "<owner>/<repo>@<branch>").

    Every candidate line is removed; the marker takes the place of the first one. Without a candidate it is appended
    after one blank line. Every other line is kept byte-for-byte. Idempotent."""
    line, out, placed = f"Service-ref: {ref}\n", [], False
    for raw in body.splitlines(keepends=True):
        if not SERVICE_REF.match(raw):
            out.append(raw)
        elif not placed:
            out.append(line)
            placed = True
    if placed:
        return "".join(out)
    if not body.strip():
        return line
    return body + ("" if body.endswith("\n") else "\n") + "\n" + line


def gitops_pr(repo: Path, task_id: str, title: str, body_file: Path) -> dict:
    """Push the task's gitops branch and open (or reuse) its draft PR."""
    title = caller_title(title)
    st = require_state(repo)
    t = _gitops_task(repo, st, task_id)
    info = st.get("gitops", {}).get(task_id)
    d = gitops_checkout(repo, t["repo"])
    if info and info.get("recorded"):
        raise PlatformError(f"gitops task {task_id} is covered by {info['pr']}: nothing to push")
    if not info or not (d / ".git").exists():
        raise PlatformError(f"gitops task {task_id} has no checkout", hint=f"cplat component ship gitops prepare {task_id}")
    if not body_file.is_file():
        raise PlatformError(f"{body_file} does not exist")
    if run(["git", "status", "--porcelain"], cwd=d, check=False).stdout.strip():     # spec 279: cplat validates and commits
        res = run(["devbox", "run", "validate"], cwd=d, check=False, timeout=900)
        if res.returncode != 0:
            tail = " / ".join(((res.stdout or "") + (res.stderr or "")).strip().splitlines()[-5:])
            raise PlatformError(f"`devbox run validate` is red in {d}: {tail}")
        run(["git", "add", "-A"], cwd=d)
        run(["git", *core.git_identity(d), "commit", "-q", "-s", "-m", title], cwd=d)
    ahead = run(["git", "rev-list", "--count", "origin/main..HEAD"], cwd=d, check=False).stdout.strip()
    if ahead in {"", "0"}:
        raise PlatformError(f"{d} has no commit on {info['branch']}", hint="change the task's files there and commit first")
    run(["git", "push", "-q", "-u", "origin", info["branch"]], cwd=d)
    ref, marked = f"{service_slug(repo)}@{st['branch']}", d.parent / f"{task_id}-body.md"
    existing = json.loads(gh(["pr", "list", "-R", t["repo"], "--head", info["branch"], "--state", "open",
                              "--json", "number,url,body"], cwd=repo) or "[]")
    if existing:
        info["pr"] = existing[0]["url"]
        body = existing[0].get("body") or ""
        if with_service_ref(body, ref) != body:
            marked.write_text(with_service_ref(body, ref))
            gh(["pr", "edit", info["pr"], "--body-file", str(marked)], cwd=repo)
    else:
        marked.write_text(with_service_ref(body_file.read_text(), ref))
        out = gh(["pr", "create", "-R", t["repo"], "--draft", "--base", "main", "--head", info["branch"],
                  "--title", title, "--body-file", str(marked)], cwd=repo)
        info["pr"] = out.strip().splitlines()[-1]
    save_state(repo, st)
    return info


def merge_gitops(repo: Path, st: dict, order: str, timeout: float, interval: float,
                 queue_timeout: float) -> tuple[bool, list[str]]:
    """Merge the run's gitops PRs of one order, in plan order, each only after its checks passed."""
    lines: list[str] = []
    merged_urls: dict[str, str] = {}         # recorded PR url → the task that merged it (spec 279, A9)
    for t in gitops_tasks(repo, st, order):
        info = st.get("gitops", {}).get(t["id"]) or {}
        pr = info.get("pr")
        if not pr:
            raise PlatformError(f"gitops task {t['id']} ({order}) has no PR; nothing was merged",
                                hint=f"cplat component ship gitops prepare {t['id']}, change files, cplat component ship gitops pr {t['id']} ... (or gitops use {t['id']} <pr-url>)")
        if info.get("with_system"):          # spec 279: a joint run's dev PR lands with `cplat system ship land` (spec 144)
            lines.append(f"gitops task {t['id']} ({order}): {pr} lands with the system ship (spec 144)")
            continue
        if info.get("merged"):
            continue
        recorded = bool(info.get("recorded"))
        if recorded and pr in merged_urls:   # spec 279: one PR over several tasks is merged once, at the first
            info["merged"] = True
            save_state(repo, st)
            lines.append(f"gitops task {t['id']} ({order}): {pr} merged with {merged_urls[pr]}")
            continue
        view = json.loads(gh(["pr", "view", pr, "--json", "state,isDraft"], cwd=repo) or "{}")
        if view.get("state") == "CLOSED":
            raise PlatformError(f"gitops PR {pr} ({t['id']}) was closed without merging", hint="reopen it, or escalate")
        if view.get("state") != "MERGED":
            if view.get("isDraft"):
                if recorded and info.get("opened_by") != "system-ship":
                    return False, lines + [f"gitops PR {pr} ({t['id']}) is a draft: ask its author to mark it ready for review, "
                                           "then run the ship again; nothing more was merged"]
                gh(["pr", "ready", pr], cwd=repo, check=False)
            watch = CheckWatch(repo, pr, queue_timeout, st.get("run_id"))
            status, cs, failed = wait_checks(watch, timeout, interval)
            if status == "red" and watch.refused:
                return False, lines + refused(repo, st, watch.refused, red(repo, pr, cs, failed))
            if status == "red":
                return False, lines + [f"gitops task {t['id']} ({order}) is red; nothing more was merged"] + red(repo, pr, cs, failed)
            if st.get("product"):            # spec 097: one merge at a time, in the product plan's order
                import appship_merge
                gitops_dir, me = Path(st["product"]["dir"]), service_name(repo)
                try:
                    with appship_merge.slot(gitops_dir, me, appship_merge.plan_index(gitops_dir, me), timeout, interval):
                        appship_merge.merge(gitops_dir, pr, me, cwd=repo, **({"delete_branch": False} if recorded else {}))
                except appship_merge.Conflict as e:
                    escalate(repo, str(e), "decision")
                    return False, lines + [str(e)]
                res = None
            else:
                res = run(["gh", "pr", "merge", pr, "--squash", *([] if recorded else ["--delete-branch"])], cwd=repo, check=False)
            if res is not None and res.returncode != 0:
                detail = (res.stderr or res.stdout or "").strip().splitlines()[-1:] or ["unknown error"]
                raise PlatformError(f"merging gitops PR {pr} failed: {detail[0]}", hint="escalate: a conflict is a human decision")
            if res is not None:
                events.merged(repo, pr)
        info["merged"] = True
        merged_urls.setdefault(pr, t["id"])
        save_state(repo, st)
        lines.append(f"merged gitops task {t['id']} ({order}): {pr}")
        import milestones
        lines.extend(milestones.pr_merged(repo, pr))
    return True, lines


# ---------------- deploy ----------------

def gitops_apps(repo: Path) -> list[str]:
    f = repo / ".platform-app.yml"
    return re.findall(r"^\s*-\s*([^\s#]+/[^\s#]+)", f.read_text(), re.M) if f.is_file() else []


def deploy_targets(repo: Path, shape: str | None = None) -> list[str]:
    """Spec 248: the system repos a push of `repo` is deployed to. `.platform-app.yml` says which system the component belongs to;
    the shape says whether it deploys: a non-deployable shape (a library) has no target. An unresolvable shape keeps its links."""
    import shapecmd
    try:
        shape = shape or shapecmd.resolve(repo)
        entry = core.registry.get(shape) if shape else None
    except Exception:  # noqa: BLE001  (an unreadable or unknown shape keeps the links)
        entry = None
    if entry is not None and entry["library"]:
        return []
    return gitops_apps(repo)


def service_name(repo: Path) -> str:
    url = run(["git", "remote", "get-url", "origin"], cwd=repo, check=False).stdout.strip()
    found = core.parse_remote(url)             # any GitHub host (#1358)
    return found[1].split("/", 1)[1] if found else repo.name


def _smoke_spec(repo: Path, st: dict) -> specmod.Spec | None:
    try:
        return specmod.find(repo, st["spec"])
    except PlatformError:
        return None


def _smoke_state(repo: Path, st: dict, result: smoke.SmokeResult, row: str, filed: dict | None) -> None:
    """The run record's `smoke` section and the state's summary. Never raises (a recording never changes the deploy)."""
    try:
        st["smoke"] = {"outcome": result.outcome, "row": row, "url": result.base_url, "reason": result.reason,
                       "digest": result.digest, "passed": result.passed, "failed": result.failed, "skipped": result.skipped,
                       "criteria": dict(result.criteria),
                       "signature": autoissue.signature("smoke", service_slug(repo), "dev", "\n".join(sorted(result.failing)))}
        runs.set_section(_ensure_run(repo, st), "smoke", {**result.section(filed), "image": st.get("deployed"),
                                                           "at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")})
    except Exception:  # noqa: BLE001
        pass


def _smoke_finish(repo: Path, st: dict, result: smoke.SmokeResult, lines: list[str], apps: list[str] | None = None,
                  svc: str | None = None, context: str | None = None, interval: float = 20) -> tuple[bool, list[str]]:
    """Record the smoke result, then end the deploy: after green or not run staging is promoted when the system repo asks for it
    (spec 093) and the run is done; escalated (cause code) when red."""
    lines = [*lines, *([] if result.skip and result.lines()[0] in lines else result.lines())]
    if result.outcome == "not-run" and not result.skip:
        lines.append("NOT VERIFIED: the deploy was not checked by smoke tests, so nothing is promoted to staging")
    if result.outcome == "not-run" or result.ok:
        _smoke_state(repo, st, result, result.row(), None)
        lines.append(f"Smoke (dev): {result.row()}")
        ok, more = staging_deploy.promote(repo, st, apps or [], svc or service_name(repo), result, context, interval)
        lines += more
        return _done(repo, st, lines) if ok else (False, lines)
    sp = _smoke_spec(repo, st)
    sid = sp.id if sp else st["spec"]
    if result.failure_class == "environment":      # spec 105: the environment is broken, not the code: no issue, no promotion
        row = result.row()
        _smoke_state(repo, st, result, row, None)
        save_state(repo, st)
        reason = f"smoke red in dev: environment ({result.base_url})" + (f"; {result.reason}" if result.reason else "")
        skipped = staging_deploy.skip(repo, st, "dev smoke red", [])
        save_state(repo, st)
        escalate(repo, reason, "environment", report=lines)
        lines.append(f"ship {st['spec']}: escalated ({reason}); dev keeps running {st.get('deployed')}. "
                     f"Resume with /component:ship {st['spec']}")
        lines += skipped
        lines.append(f"Smoke (dev): {row}")
        return False, lines
    out = smoke.file_issue(result, service_slug=service_slug(repo), spec_id=sid, image=st.get("deployed"),
                           run_id=st.get("run_id"), shape=st.get("shape") or core.read_stamp(repo).get("shape", "none"))
    lines += out.lines
    if out.url:
        issue = out.url
    else:
        m = re.search(r"not filed: ([^;]*)", " ".join(out.lines))
        issue = f"not filed: {m.group(1).strip()}" if m else None
    filed = {"signature": out.signature, "url": out.url, "result": out.result}
    row = result.row(issue)
    _smoke_state(repo, st, result, row, filed)
    save_state(repo, st)
    reason = f"smoke red in dev: {len(result.failing)} failing ({sid})"
    skipped = staging_deploy.skip(repo, st, "dev smoke red", [])
    save_state(repo, st)
    escalate(repo, reason, "code", report=lines)
    lines.append(f"ship {st['spec']}: escalated ({reason}); dev keeps running {st.get('deployed')}. "
                 f"Resume with /component:ship {st['spec']}")
    lines += skipped
    lines.append(f"Smoke (dev): {row}")
    return False, lines


def _smoke_not_run(repo: Path, st: dict, reason: str, lines: list[str], apps: list[str] | None = None, svc: str | None = None,
                   context: str | None = None, interval: float = 20) -> tuple[bool, list[str]]:
    sp = _smoke_spec(repo, st)
    return _smoke_finish(repo, st, smoke.not_run("dev", reason, sp.smoke_acs() if sp else []), lines, apps, svc, context, interval)


def _smoke_step(repo: Path, st: dict, apps: list[str], svc: str, lines: list[str], base_url: str | None,
                context: str | None = None, interval: float = 20) -> tuple[bool, list[str]]:
    url, why = (base_url, None) if base_url else smoke.dev_url(repo, apps, svc)
    if not url and smoke.is_skip(why):
        sp = _smoke_spec(repo, st)
        return _smoke_finish(repo, st, smoke.skipped("dev", why or "", sp.smoke_acs() if sp else []), [*lines, why or ""],
                             apps, svc, context, interval)
    if not url:
        return _smoke_not_run(repo, st, why or "no dev URL", lines, apps, svc, context, interval)
    digest = cluster.running_digest(context, dev_namespace(repo, apps, svc), svc) if context else None
    if not digest:
        return _smoke_not_run(repo, st, "image digest unknown" + ("" if context else " (pass --context <kube-context>)"), lines, apps, svc, context, interval)
    prior = st.get("smoke") or {}
    if digest and prior.get("outcome") == "passed" and prior.get("digest") == digest:      # spec 105: a replay of a pass for this digest
        sec = {k: prior.get(k, 0) for k in ("passed", "failed", "skipped")}
        result = smoke.SmokeResult(env="dev", outcome="passed", base_url=prior.get("url") or url, digest=digest,
                                   criteria=dict(prior.get("criteria") or {}), **sec)
        return _smoke_finish(repo, st, result, [*lines, f"smoke (dev) already passed for {digest}: not run again"],
                             apps, svc, context, interval)
    result = smoke.run_smoke(repo, url, spec=_smoke_spec(repo, st), probe=smoke.liveness_probe(repo))
    result.digest = digest
    return _smoke_finish(repo, st, result, lines, apps, svc, context, interval)


def dev_namespace(repo: Path, apps: list[str], svc: str) -> str:
    """The namespace dev runs in: `<system repo dir>-dev` of the app that lists the service (fallback `<service>-dev`)."""
    try:
        me = service_slug(repo)
        for slug in apps:
            for a in smoke._app_dirs(slug, repo)[0] or []:
                doc = smoke._read(slug, f"applications/{a}/system.yaml", repo)
                built = model.build(doc, a) if isinstance(doc, dict) else None
                hit = next((c for c in built.components if c.repo == me or c.name == svc), None) if built else None
                if built and hit:
                    dev = next((i.namespace for i in built.instances if i.component == hit.name and i.environment == "dev"), None)
                    return dev or f"{a}-dev"
    except Exception:  # noqa: BLE001
        pass
    return f"{svc}-dev"


def deploy(repo: Path, timeout: float, interval: float, context: str | None,
           queue_timeout: float = QUEUE_TIMEOUT, base_url: str | None = None) -> tuple[bool, list[str]]:
    """Wait for each system repo's pin PR for the merge commit (spec 062) to merge, watching the service's main CI and
    the pin-dev run so a red or missing one fails at once (spec 077); then for Argo to run that build; then merge the
    after-release gitops PRs and wait for every app they name (spec 076)."""
    import shapecmd
    st = require_state(repo)
    if st["phase"] == "done":
        return True, ["already done"]
    _resume_step(repo, st, "deploy")
    if st.get("shape") == "platform" or (not st.get("shape") and shapecmd.resolve(repo) == "platform"):
        # spec 123: nothing to deploy; no kube context, pin PR, Argo, smoke or staging
        st["smoke"] = {"outcome": "not-run", "row": "not deployable", "reason": "not deployable (platform)"}
        st["staging"] = {"state": "skipped", "reason": "not deployable (platform)", "row": "Promotion (staging): not deployable"}
        return _done(repo, st, ["not deployable (platform): nothing to deploy", "Smoke (dev): not deployable",
                                "Promotion (staging): not deployable"])
    context = context or (st.get("product") or {}).get("context")
    context = smoke.env_context_for(repo, deploy_targets(repo), service_name(repo), "dev", context) or context  # spec 201
    if not context and (recorded := (st.get("context") or {}).get("name")):
        context = recorded
        say(f"kube context: {context} (recorded at the hand-off)")
    if not context:                          # headless coordinators rarely pass --context: take the configured one
        import settings
        context, source = settings.kube_context(repo)
        if context:
            say(f"kube context: {context} ({source})")
    if st["phase"] == "done":
        return True, ["already done"]
    if not shapecmd.route(repo)["deployable"]:
        return _smoke_not_run(repo, st, "not deployable (library)", ["not deployable (library): nothing to deploy"])
    apps = deploy_targets(repo)
    if not apps:
        return _smoke_not_run(repo, st, "the repo is not linked to a system repo",
                              ["no .platform-app.yml: this repo is not linked to a system repo, so dev is not pinned "
                               "automatically; compose it with /component:add and link it (spec 062)"])
    if (st.get("product") or {}).get("joint"):  # spec 144: the system ship pins, lands and smokes dev
        import appship_joint
        return appship_joint.component_deploy(repo, st, service_name(repo), timeout, interval)
    if st.get("deployed") and (st.get("smoke") or {}).get("outcome") in {"red", "timed-out"}:
        return _smoke_step(repo, st, apps, service_name(repo), ["resuming: smoke only, against what dev runs now"], base_url,
                           context, interval)
    stg = st.get("staging") or {}
    if st.get("deployed") and (stg.get("state") == "pin-failed" or (stg.get("smoke") or {}).get("outcome") in {"red", "timed-out"}):
        ok, more = staging_deploy.resume(repo, st, apps, service_name(repo), context, interval)
        return _done(repo, st, more) if ok else (False, more)
    sha = st.get("merge_sha") or ""
    if not re.fullmatch(r"[0-9a-f]{40}", sha):
        raise PlatformError("the run has no merge commit", hint="land the PR first: cplat component ship land")
    svc, short = service_name(repo), sha[:7]
    branch = f"pin/dev-{svc}-{short}"
    lines: list[str] = []
    begin = now()
    pending = list(apps)
    watches: dict[str, RunWatch] = {}
    green_at: float | None = None          # when the service's main CI for the merge commit was seen green
    while pending:
        ci, ci_runs = main_ci(repo, sha)
        if ci == "red" and not watches and (newer := newer_green(repo, st, sha)):
            lines.append(f"main CI is red for {short}; deploying main's newer green commit {newer[:7]}, which contains it")
            sha, short = newer, newer[:7]
            branch = f"pin/dev-{svc}-{short}"
            continue
        if ci == "red":
            runs.ci_round(st.get("run_id"))
            return False, lines + [f"the service's CI on main is red for {short}; nothing was pinned"] + run_logs(repo, ci_runs)
        if ci == "green" and green_at is None:
            green_at = now()
            runs.ci_round(st.get("run_id"))
        for app in list(pending):
            prs = json.loads(gh(["pr", "list", "-R", app, "--state", "all", "--head", branch, "--json", "number,state,url"],
                                cwd=repo, check=False) or "[]")
            pr = prs[0] if prs else None
            if pr and pr["state"] == "MERGED":
                lines.append(f"{app}: dev pinned to {svc}:sha-{sha} ({pr['url']})")
                pending.remove(app)
                continue
            if pr and pr["state"] == "CLOSED":
                raise PlatformError(f"{app}: the pin PR {pr['url']} was closed without merging (a newer build superseded it, "
                                    "or its CI failed)", hint="read the PR's comments; `cplat component ship escalate 'pin failed'`")
            if app not in watches and (rid := pin_run(repo, app, svc, sha)):
                watches[app] = RunWatch(repo, app, rid, queue_timeout, st.get("run_id"))
            if app in watches:
                if watches[app].poll() == "red":
                    if watches[app].refused:
                        return False, lines + refused(repo, st, watches[app].refused, run_logs(repo, [(app, watches[app].rid)]))
                    return False, lines + [f"{app}: the pin-dev run for {short} failed; dev keeps the previous image"] + \
                        run_logs(repo, [(app, watches[app].rid)])
            elif green_at is not None and now() - green_at > NO_CHECKS_GRACE:
                raise PlatformError(f"{app}: no pin-dev run for {svc} {short} {NO_CHECKS_GRACE}s after the service's CI on "
                                    "main passed", hint=f"is the secret GITOPS_TOKEN set? gh secret list -R {service_slug(repo)} "
                                                        "(spec 062); then rerun the main CI run")
        if not pending:
            break
        if now() - begin > timeout:
            raise PlatformError(f"no merged pin PR {branch} after {int(timeout)}s in: {', '.join(pending)}",
                                hint="check the service's CI on main (docker-publish, pin-dev: is GITOPS_TOKEN set?) "
                                     "and the system repo's pin-dev workflow")
        sleep(interval)
    images = {f"sha-{sha}", f"sha-{short}"}
    if context:
        lines += _healthy(context, {f"{svc}-dev": {"images": images}}, timeout - (now() - begin), interval)
    ok, more = merge_gitops(repo, st, "after-release", timeout, interval, queue_timeout)
    lines += more
    if not ok:
        return False, lines
    affected = list(dict.fromkeys(a for t in gitops_tasks(repo, st) for a in t.get("apps") or []))
    if context and (affected or more):
        want: dict[str, dict] = {f"{svc}-dev": {"images": images}}
        rev = last_gitops_merge(repo, st)
        for a in affected:
            want.setdefault(a, rev)
        lines += _healthy(context, want, timeout, interval)
    elif not context:
        lines.append("Argo health not checked (pass --context <kube-context>)")
    st["deployed"] = f"sha-{sha}"
    save_state(repo, st)
    if not context:
        return _smoke_not_run(repo, st, "no kube context, so Argo health was not checked (pass --context <kube-context>)", lines,
                              apps, svc, context, interval)
    return _smoke_step(repo, st, apps, svc, lines, base_url, context, interval)


def service_slug(repo: Path) -> str:
    url = run(["git", "remote", "get-url", "origin"], cwd=repo, check=False).stdout.strip()
    found = core.parse_remote(url)    # any GitHub host (#1338)
    return found[1] if found else repo.name


def main_ci(repo: Path, sha: str) -> tuple[str, list[tuple[str, str]]]:
    """("red" | "green" | "pending" | "none", failed (slug, run id)) for the push runs of the merge commit on main."""
    slug = service_slug(repo)
    out = gh(["run", "list", "-R", slug, "--commit", sha, "--event", "push", "--json", "databaseId,status,conclusion"],
             cwd=repo, check=False)
    try:
        rs = json.loads(out or "[]")
    except ValueError:
        return "pending", []
    if not rs:
        return "none", []
    failed = [(slug, str(r["databaseId"])) for r in rs if r.get("conclusion") in {"failure", "cancelled", "timed_out"}]
    if failed:
        return "red", failed
    return ("green" if all(r.get("status") == "completed" for r in rs) else "pending"), []


def newer_green(repo: Path, st: dict, sha: str, limit: int = 10) -> str | None:
    """#1444: main's CI is red for the merged build `sha`. When main moved on with commits that contain it (a fix forward),
    the newest of them whose main CI is green (it published the image) becomes the run's build: recorded and returned.
    None while main's head is red, or no newer commit has a green CI yet: the deploy refuses as before."""
    run(["git", "fetch", "-q", "origin", "main"], cwd=repo, check=False)
    res = run(["git", "rev-list", "--ancestry-path", f"{sha}..origin/main"], cwd=repo, check=False)
    for c in (res.stdout.split() if res.returncode == 0 else [])[:limit]:   # newest first
        ci, _ = main_ci(repo, c)
        if ci == "red":
            return None
        if ci == "green":
            st["merge_sha"] = c
            save_state(repo, st)
            return c
    return None


def pin_run(repo: Path, app: str, svc: str, sha: str) -> str | None:
    """The system repo's pin-dev run for this build, found by its run name (`pin-dev <service> <tag>`, spec 077)."""
    out = gh(["run", "list", "-R", app, "--workflow", "pin-dev", "--limit", "30", "--json", "databaseId,displayTitle"],
             cwd=repo, check=False)
    try:
        rs = json.loads(out or "[]")
    except ValueError:
        return None
    names = {f"pin-dev {svc} sha-{sha}", f"pin-dev {svc} sha-{sha[:7]}"}
    hit = [r for r in rs if r.get("displayTitle") in names]
    return str(hit[0]["databaseId"]) if hit else None


class RunWatch:
    """One workflow run across polls (spec 077): red when it concludes failed; a run that stays queued for
    `queue_timeout` is cancelled and rerun once, the second time it is an error."""

    def __init__(self, repo: Path, slug: str, rid: str, queue_timeout: float, run_id: str | None = None):
        self.repo, self.slug, self.rid, self.queue_timeout = repo, slug, rid, queue_timeout
        self.run_id = run_id
        self.queued_since: float | None = None
        self.healed = False
        self.counted = False
        self.refused: str | None = None                    # spec 102: the budget refused the rerun

    def poll(self) -> str:
        out = gh(["run", "view", self.rid, "-R", self.slug, "--json", "status,conclusion"], cwd=self.repo, check=False)
        try:
            r = json.loads(out or "{}")
        except ValueError:
            return "pending"
        if r.get("status") == "completed":
            if not self.counted:                   # spec 087: one CI round per concluded pin-dev run
                self.counted = True
                runs.ci_round(self.run_id)
            return "green" if r.get("conclusion") in {"success", "skipped"} else "red"
        if r.get("status") != "queued":
            self.queued_since = None
            return "pending"
        self.queued_since = self.queued_since or now()
        if now() - self.queued_since > self.queue_timeout:
            if self.healed:
                raise PlatformError(f"run {self.rid} ({self.slug}) queued again after a cancel and rerun: the runner set "
                                    f"{runner_labels(self.slug, self.rid) or '?'} picks up no jobs", hint="escalate")
            if not budget.allow_rerun(self.run_id):
                self.refused = budget.REFUSED_RERUN
                return "red"
            say(f"  rerun    run {self.rid} ({self.slug}): queued for {int(now() - self.queued_since)}s (cancel + rerun)")
            cancel_and_rerun(self.repo, self.slug, self.rid)
            runs.rerun(self.run_id, "pin-dev", "stuck")
            self.healed, self.queued_since = True, None
        return "pending"


def run_logs(repo: Path, runs: list[tuple[str, str]], limit: int = 60) -> list[str]:
    out: list[str] = []
    for slug, rid in runs:
        log = gh(["run", "view", rid, "-R", slug, "--log-failed"], cwd=repo, check=False)
        tail = [ln for ln in log.splitlines() if ln.strip()][-limit:]
        out += [f"--- run {rid} ({slug}) ---", *untrusted.fence("\n".join(tail), kind="CI log excerpt").splitlines()]
    return out


def last_gitops_merge(repo: Path, st: dict) -> dict:
    """The merge commit (and repo) of the last gitops PR this run merged: the revision the named apps must reach."""
    merged = [i for i in (st.get("gitops") or {}).values() if i.get("merged") and i.get("pr")]
    if not merged:
        return {}
    view = json.loads(gh(["pr", "view", merged[-1]["pr"], "--json", "mergeCommit"], cwd=repo, check=False) or "{}")
    oid = (view.get("mergeCommit") or {}).get("oid")
    return {"revision": oid, "slug": merged[-1].get("repo", "")} if oid else {}


def _healthy(context: str, want: dict[str, dict], timeout: float, interval: float) -> list[str]:
    lines = []
    for app, need in want.items():
        health = argo_health(context, app, timeout, interval, **need)
        lines.append(f"Argo CD {app}: {health}")
        if health != "Synced/Healthy":
            raise PlatformError(f"{app} is {health}", hint=f"/system:status --context {context} in the system repo; escalate")
    return lines


def envwait_refresh_after() -> float:
    import envwait
    return envwait.AUTO_REFRESH_AFTER


def argo_health(context: str, app: str, timeout: float, interval: float, images: set[str] | None = None,
                revision: str | None = None, slug: str = "") -> str:
    """`Synced/Healthy` once the app runs the wanted build (spec 077: an image tag in `status.summary.images`, or a
    revision at least `revision`), a sync error of that build or a pod of it stuck in ImagePullBackOff and the like for over
    60 s (#867; both stop at once), or the last state when the time is up."""
    import envwait
    begin = now()
    state = "missing"
    refreshes = 0
    pods = envwait.PodWatch(lambda args: run(["kubectl", "--context", context, *args], check=False), now)
    while True:
        if state.startswith(("waiting for", "missing")) and (refreshes == 0 or (refreshes == 1 and now() - begin >= envwait_refresh_after())):
            refreshes += 1     # spec 153, #867: Argo CD polls git every 3 minutes; ask at once and once more instead of waiting
            run(["kubectl", "--context", context, "-n", "argocd", "annotate", "application", app,
                 "argocd.argoproj.io/refresh=hard", "--overwrite"], check=False)
            say(f"asked Argo CD for a hard refresh of {app} ({state} after {int(now() - begin)}s)")
        p = run(["kubectl", "--context", context, "-n", "argocd", "get", "application", app, "-o", "json"], check=False)
        if p.returncode == 0:
            s = json.loads(p.stdout).get("status", {})
            have = s.get("summary", {}).get("images") or (workload_images(context, s) if images else [])
            if images:
                have = [*have, *cronjob_images(context, s)]     # spec 258: the pin in a CronJob's pod template
            health = envwait.effective_health(s)
            rev = s.get("sync", {}).get("revision", "")
            if images and not any(img.rsplit(":", 1)[-1] in images for img in have):
                state = f"waiting for {sorted(images)[0][:11]}… (runs {', '.join(have) or 'nothing'})"
            elif revision and rev != revision and not _ahead(slug, revision, rev):
                state = f"waiting for revision {revision[:7]} (at {rev[:7] or '?'})"
            else:
                errors = [c for c in s.get("conditions") or [] if str(c.get("type", "")).endswith("Error")]
                op = s.get("operationState") or {}
                if errors:
                    return f"{errors[0]['type']}: {errors[0].get('message', '')}".strip()
                if op.get("phase") in {"Failed", "Error"}:
                    return f"sync {op['phase']}: {op.get('message', '')}".strip()
                state = f"{s.get('sync', {}).get('status', '?')}/{health}"
                if state == "Synced/Healthy" or health == "Degraded":
                    return state
            stuck = pods(s, lambda img: img.rsplit("@", 1)[0].rsplit(":", 1)[-1] in images) if images else None
            if stuck:
                return stuck
        if now() - begin > max(timeout, 0):
            return state
        sleep(interval)


WORKLOADS = ("Deployment", "StatefulSet", "DaemonSet")


def workload_images(context: str, status: dict, depth: int = 1) -> list[str]:
    """The container images an Argo CD app runs, read from the cluster: the pod templates of the workloads it manages, and through a
    managed child Application (an external Helm entry's `<svc>-<env>-chart`, one level) that child's images. Argo leaves
    `summary.images` empty for such an app (#251); the pod templates still say which build runs."""
    out: list[str] = []
    for res in status.get("resources") or []:
        kind, name, ns = res.get("kind"), res.get("name"), res.get("namespace")
        if not name:
            continue
        if kind == "Application" and res.get("group") == "argoproj.io" and depth > 0:
            p = run(["kubectl", "--context", context, "-n", ns or "argocd", "get", "application", name, "-o", "json"], check=False)
            try:
                child = json.loads(p.stdout).get("status", {}) if p.returncode == 0 else {}
            except ValueError:
                child = {}
            found = child.get("summary", {}).get("images") or workload_images(context, child, depth - 1)
        elif kind in WORKLOADS and res.get("group", "apps") == "apps":
            p = run(["kubectl", "--context", context, *(["-n", ns] if ns else []), "get", kind.lower(), name, "-o",
                     "jsonpath={.spec.template.spec.containers[*].image}"], check=False)
            found = p.stdout.split() if p.returncode == 0 else []
        else:
            continue
        out += [i for i in found if i not in out]
    return out


def cronjob_images(context: str, status: dict) -> list[str]:
    """Spec 258: the container images in the pod template of each CronJob an Argo CD app manages (none: no kubectl call)."""
    out: list[str] = []
    for res in status.get("resources") or []:
        if res.get("kind") != "CronJob" or res.get("group") != "batch" or not res.get("name"):
            continue
        ns = res.get("namespace")
        p = run(["kubectl", "--context", context, *(["-n", ns] if ns else []), "get", "cronjob", res["name"], "-o",
                 "jsonpath={.spec.jobTemplate.spec.template.spec.containers[*].image}"], check=False)
        out += [i for i in (p.stdout.split() if p.returncode == 0 else []) if i not in out]
    return out


def _ahead(slug: str, base: str, rev: str) -> bool:
    """Whether Argo's revision `rev` already contains `base` (a later commit on the gitops repo's main)."""
    if not rev or not slug:
        return False
    out = gh(["api", f"repos/{slug}/compare/{base}...{rev}", "--jq", ".status"], cwd=Path("."), check=False).strip()
    return out in {"ahead", "identical"}


def _done(repo: Path, st: dict, lines: list[str]) -> tuple[bool, list[str]]:
    st["phase"] = "done"
    st["deploy_lines"] = list(lines)
    save_state(repo, st)
    steps = plan_meta(repo, st).get("human_steps") or []
    if steps:
        lines = [*lines, "Human steps (the run cannot do these):", *(f"- [ ] {s}" for s in steps)]
    return True, lines


# ---------------- Stop hook ----------------

def _head(repo: Path, branch: str) -> str | None:
    r = run(["git", "rev-parse", "--verify", "-q", f"refs/heads/{branch}"], cwd=repo, check=False)
    return (r.stdout.strip() or None) if r.returncode == 0 else None


def required_red(repo: Path, pr: str) -> bool:
    """True when a required check of the PR failed or was cancelled; false when `gh` fails (spec 126)."""
    try:
        out = gh(["pr", "checks", pr, "--required", "--json", "bucket"], cwd=repo, check=False)
        return any(c.get("bucket") in {"fail", "cancel"} for c in json.loads(out or "[]"))
    except (ValueError, AttributeError, PlatformError):
        return False


def no_progress_cause(repo: Path, st: dict, message: str, run_tests: bool = True) -> str:
    """The cause of a no-progress escalation: the rules on the last message, else the code-red evidence (spec 126)."""
    red = False
    phase = st.get("phase")
    if phase in ("plan", "build") and run_tests:
        red = build_red(repo, st["spec"])[1]
    elif phase in ("land", "deploy") and st.get("pr"):
        red = required_red(repo, st["pr"])
    return stopgate.cause(message, red)


def gate(repo: Path, hook_input: dict, run_tests: bool = True) -> dict | None:
    """None lets the session stop silently; a dict is the hook's JSON answer (spec 126: only the owner is held)."""
    if unit := os.environ.get("CPLAT_UNIT"):      # spec 131: a unit session ends at its checkpoint
        return units.gate(repo, unit, hook_input)
    try:
        st = load_state(repo)
    except PlatformError:
        return None
    if not st or st.get("escalated") or st["phase"] == "done":
        return None
    session = hook_input.get("session_id") or None
    if st.get("headless"):
        import ship_handoff
        if session and session == ship_handoff.read_file(repo).get("by"):
            return ship_handoff.gate(repo, st, hook_input)
    mark = {"head": _head(repo, st["branch"]), "phase": st["phase"]}
    building = st["phase"] == "build" and one_session(repo, st)
    running = stopgate.running_agents(hook_input)
    import waits
    if st.get("owner") and session == st["owner"] and stopgate.pause_requested(repo):   # AC-202.7: let it stop, count nothing
        return {"systemMessage": f"ship {st['spec']}: paused by cplat dispatch in phase {st['phase']}; cplat dispatch resume continues it"}
    verdict = stopgate.check(st, session, mark, running, waits.live(repo))   # AC-202.1: a running cplat wait lets the stop through
    command = f"/component:ship {st['spec']}"
    if verdict.action == "silent":
        return None
    if verdict.action == "notice":
        return {"systemMessage": f"ship {st['spec']}: unfinished in phase {st['phase']}, no session owns it; resume it with {command}"}
    if verdict.action == "waiting":                # the count stays as it was; a fresh run's missing count is written as 0
        if "no_progress" not in (st.get("stop_gate") or {}):
            st["stop_gate"] = {**(st.get("stop_gate") or {}), "no_progress": 0}
            save_state(repo, st)
        return stopgate.waiting_message(f"ship {st['spec']}", verdict.waiting.split(", "), f"in phase {st['phase']}")
    save_state(repo, st)
    if verdict.action == "wait":                   # #496: a background agent at work is progress; its notification resumes us
        return {"systemMessage": f"ship {st['spec']}: waiting for {running} background agent(s) in phase {st['phase']}"}
    if verdict.action == "escalate":
        message = stopgate.last_message(hook_input)
        cause = "decision" if building else no_progress_cause(repo, st, message, run_tests)
        why = stopgate.no_progress_reason(st["phase"], message)
        if building:                           # AC-292.9: the stop line names the criteria that are not done
            why = onesession_state.unfinished_line(repo, st["spec"]) or why
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            escalate(repo, why, cause)
        return {"systemMessage": f"ship {st['spec']}: escalated ({why}); resume it with {command}"}
    reason = [f"The ship run of {st['spec']} is not finished (phase {st['phase']}, "
              f"stops without progress: {verdict.no_progress}/{stopgate.NO_PROGRESS_LIMIT}).",
              f"Next: {next_step(st)}."]
    if building:                               # AC-292.9: the session hands its work to `submit`, never runs the checks itself
        n = _number(repo, st["spec"])
        return {"decision": "block", "reason": "\n".join([
            reason[0], f"run cplat component build one-session submit {n} "
                       "(with --not-done <id> for each criterion that is not done)"])}
    if st["phase"] == "build" and run_tests:
        reason += build_status(repo, st["spec"])
    reason.append("Keep going. Only if a rule needs the user (a merge conflict after its re-plan, a changed acceptance test, a CRITICAL finding, "
                  "a decision the spec does not answer) or the user asked you to stop: run "
                  "`cplat component ship escalate '<reason>' --cause <platform|code|decision|environment>`, then stop.")
    return {"decision": "block", "reason": "\n".join(reason)}


def build_red(repo: Path, spec_id: str) -> tuple[list[str], bool]:
    """Trace and fast tests as lines, plus whether anything is red (a criterion without a test, red or unfinished tests)."""
    out: list[str] = []
    red = False
    tr = run([sys.executable, str(Path(__file__).with_name("cplat.py")), "spec", "trace", spec_id], cwd=repo, check=False, timeout=120)
    if tr.returncode != 0:
        red = True
        out.append("Criteria without a test:\n" + "\n".join(ln for ln in tr.stdout.splitlines() if ln.startswith("MISS")))
    if not (repo / "devbox.json").is_file():
        return out, red
    try:
        t = run(["devbox", "run", "test-fast"], cwd=repo, check=False, timeout=900, repo_command=True)
    except PlatformError as e:
        return out + [f"`devbox run test-fast` did not finish: {e}"], True
    if t.returncode != 0:
        tail = [ln for ln in (t.stdout + t.stderr).splitlines() if ln.strip()][-30:]
        out.append("`devbox run test-fast` is red:\n" + "\n".join(tail))
        red = True
    else:
        out.append("`devbox run test-fast` is green.")
    return out, red


def build_status(repo: Path, spec_id: str) -> list[str]:
    """Trace and fast tests, so the model sees exactly what is still red."""
    return build_red(repo, spec_id)[0]


def refresh_units(repo: Path) -> None:
    """Record the checkpoints that are reached by now, so `status` shows the committed state (spec 131). Never raises."""
    try:
        data = units._read(repo)
        if data is None:
            return
        found = {u["id"]: c for u in data["units"]
                 if u.get("status") != "done" and (c := units.detect(repo, data.get("command", "ship"), data["spec"], u["id"]))}
        if found:
            units._update(repo, lambda d: [units._checkpoint(e, found[e["id"]]) for e in d["units"] if e["id"] in found])
    except Exception:  # noqa: BLE001
        pass


def _unit_tail(repo: Path, unit: str, command: str, data: dict | None) -> dict:
    """Spec 211: the unit's checkpoint, next open unit and briefing (or why there is none)."""
    import briefing
    if data is None:
        commit, why, nxt = None, "no units file", None
        lines = [f"unit {unit}: open: no units file"]
    else:
        commit, why = units._evaluate(repo, data.get("command", "ship"), data["spec"], unit)
        nxt = units.next_open(data)
        lines = [f"unit {unit}: done at {commit[:7]}" if commit else f"unit {unit}: open: {why}", f"next unit: {nxt or 'none'}"]
    try:
        text, reason = briefing.build(unit, command), None
    except briefing.BriefingUnavailable as e:
        text, reason = None, e.reason
    return {"lines": lines, "commit": commit, "why": why, "next": nxt, "briefing": text, "reason": reason}


def _print_unit(repo: Path, unit: str, head: list[str], tail: dict, brief: bool = True) -> None:
    """Print the parts of a unit start in their order (the briefing only with `brief`), then set the unit-start marker."""
    text, reason = tail["briefing"], tail["reason"]
    last = text.rstrip("\n") if text is not None else \
        f"briefing unavailable: {reason}; read the build instructions and the unit-mode reference in full"
    print("\n".join([*head, *tail["lines"], *(["", last] if brief else [])]))
    runs.unit_started(repo, unit)


def unit_command(repo: Path, as_json: bool, brief: bool = False) -> int:
    """`ship unit`: the shape, where the run stands, whether the session's own unit ($CPLAT_UNIT) reached its checkpoint,
    and with `brief` its briefing (specs 131, 211; once per session, j35). Read-only apart from the unit-start marker."""
    import briefing
    import shapecmd
    unit = os.environ.get("CPLAT_UNIT")
    if not unit:
        print("not a unit session")
        return 2
    data = units._read(repo)
    st = load_state(repo)
    command = data.get("command", "ship") if data else ("ship" if st else "build")
    try:
        briefing.kind(unit, command)
    except briefing.UnknownUnit as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 2
    shape = shapecmd.route(repo)
    tail = _unit_tail(repo, unit, command, data)
    if as_json:
        print(json.dumps({"unit": unit, "done": bool(tail["commit"]), "commit": tail["commit"], "missing": tail["why"] or None,
                          "shape": shape, "next_unit": tail["next"], "briefing": tail["briefing"],
                          "briefing_unavailable": tail["reason"]}))
        runs.unit_started(repo, unit)
        return 0
    status: list[str] = []
    if data is not None:
        status = (describe(st, repo).splitlines() if st and st.get("spec") == data["spec"]
                  else [f"build {data['spec']}:", *units.describe_lines(repo)])
    _print_unit(repo, unit, ["shape: " + json.dumps(shape), *status], tail, brief)
    return 0


# ---------------- CLI ----------------

def _wait_command(target: Path, ns: argparse.Namespace) -> int:
    """`ship wait` (spec 143): the wait counts toward the run this session runs in (its working directory)."""
    import shipwait
    import waits

    def body() -> tuple[int, str]:
        code, lines = shipwait.ship_wait(target, ns.phase, ns.timeout, ns.interval)
        print("\n".join(lines), flush=True)
        known = {"REACHED": "reached", "ESCALATED": "escalated", "ENDED": "ended", "WAIT": "progress", "TIMEOUT": "timeout"}
        words = [known[w] for ln in lines if (w := (ln.split(None, 1) or [""])[0].rstrip(":")) in known]
        return code, (words[0] if words else {waits.REACHED: "reached", waits.RED: "escalated", waits.TIMEOUT: "timeout"}[code])
    return waits.record(Path.cwd(), "component ship wait", body, about=target)


def merge_flag(ns: argparse.Namespace) -> bool | None:
    """False for --no-merge, True for --merge, None (keep the run's setting; a new run merges) for neither.
    #1302: a unit session's prompt named --no-merge, but the session did not repeat it: $CPLAT_NO_MERGE (set by the
    supervisor) stands for it, so the run stops at a green PR in every unit session."""
    if ns.no_merge:
        return False
    if getattr(ns, "merge", False):
        return True
    return False if os.environ.get("CPLAT_NO_MERGE") == "1" else None


def shape_line(repo: Path) -> str:
    """#869: the shape in one line, so a session needs no `cplat shape` call before `ship start`."""
    import shapecmd
    try:
        r = shapecmd.route(repo)
    except PlatformError as e:
        return f"shape: error: {e}" + (f" ({e.hint})" if getattr(e, "hint", None) else "")
    flags = [x for x, on in (("deployable", r["deployable"]), ("library", r["library"])) if on]
    agents = " ".join(f"{role}={a}" for role, a in r["agents"].items())
    props = ", ".join(["plugin " + r["plugin"], *flags])
    line = f"shape: {r['shape']} ({props}); agents: {agents}"
    return line + (f"\nunsupported: {r['unsupported']}" if r.get("unsupported") else "")


UNIT_RULES = core.PLATFORM_ROOT / "plugins" / "component" / "references" / "unit-mode.md"


def unit_rules(unit: str) -> list[str]:
    """#869: the rules of one unit and of every unit, from unit-mode.md, so a unit session needs no Read of the file."""
    try:
        text = UNIT_RULES.read_text()
    except OSError:
        return [f"unit {unit}: rules in {UNIT_RULES}"]
    key = unit.split(":", 1)[0] + (":" if ":" in unit else "")
    row = next((ln for ln in text.splitlines() if ln.startswith("| `") and ln.split("`")[1].split("<")[0] == key), None)
    out = [f"unit {unit}: {row.split('|')[2].strip()}" if row else f"unit {unit}: see {UNIT_RULES.name}"]
    perm = next((ln for ln in text.splitlines() if ln.startswith("**Permissions:**")), None)
    rules = text.split("## Rules for every unit", 1)[1].strip().splitlines() if "## Rules for every unit" in text else []
    return out + ([perm] if perm else []) + ["Rules for every unit:", *rules]


def start_plain(repo: Path, ns: argparse.Namespace) -> int:
    """`ship start` without the hand-off: begin or resume the run in this session."""
    import briefing
    unit = getattr(ns, "unit", None)
    if not unit and (env := os.environ.get("CPLAT_UNIT")):   # #869: $CPLAT_UNIT is the default; one that names no unit is ignored
        try:
            briefing.kind(env, "ship")
            unit = env
        except briefing.UnknownUnit:
            unit = None
    if unit:                                   # spec 211: validate before anything changes; the shape line comes first
        import shapecmd
        try:
            briefing.kind(unit, "ship")
        except briefing.UnknownUnit as e:
            print(f"ERROR: {e}", file=sys.stderr)
            return 2
        print("shape: " + json.dumps(shapecmd.route(repo)), flush=True)
    else:
        print(shape_line(repo))                # #869: no `cplat shape` call before `ship start`
    prior = load_state(repo)
    st = start(repo, ns.spec, merge_flag(ns), ns.take_over, Path(ns.system_dir).resolve() if ns.system_dir else None, ns.budget,
               one_session_flag=getattr(ns, "one_session", False))
    if st.get("build_path") == "one-session" and (
            (prior and prior.get("spec") == st["spec"] and prior.get("build_path") == "one-session")
            or onesession_state.is_one_session(repo, st["spec"])):
        print("continues: one-session build")     # AC-292.10: the same command again, with or without the flag
    if st["phase"] in ("plan", "build", "pr"):
        say(on_branch(repo, st["branch"]))
    print(describe(st, repo if unit else None))
    if again := resume_lines(repo, st):     # #856: right where the resumed session starts
        print("\n".join(again))
    if line := budget.limits_line(st.get("run_id")):
        print(line)
    if unit:                                   # the briefing carries the unit's rules from unit-mode.md (spec 211)
        _print_unit(repo, unit, [], _unit_tail(repo, unit, "ship", units._read(repo)))
    return 0


def _stopped(repo: Path, e) -> int:
    """Spec 254: the spec PR did not land or the spec changed: escalate, print the `STOPPED:` line, exit 1."""
    escalate(repo, e.reason, "decision")
    print(f"STOPPED: {e.reason}")
    return 1


def main(argv: list[str]) -> int:
    import spec_land_join
    ap = argparse.ArgumentParser(prog="cplat component ship", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--repo", default=".")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("start")
    p.add_argument("spec")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--no-merge", action="store_true", help="stop at a green PR; you merge (also changes a run that already started)")
    g.add_argument("--merge", action="store_true", help="merge after green CI again, on a run started with --no-merge")
    p.add_argument("--one-session", action="store_true", help="build in one session without a plan; a person merges the PR (spec 292)")
    p.add_argument("--take-over", action="store_true", help="move a claim on a tracked issue to this run (spec 082)")
    p.add_argument("--detach", action="store_true", help="hand the run to its own `cplat headless` process (spec 200)")
    p.add_argument("--unit", default=None, help="the unit this session runs (default $CPLAT_UNIT): print the shape, where the run "
                   "stands and the unit's briefing (spec 211)")
    p.add_argument("--full", action="store_true", help="pass --full to the headless ship (with --detach; no effect without)")
    p.add_argument("--answer", default=None, help="with --detach: the answer the headless session gets to the escalated question")
    p.add_argument("--context", default=None, help="with --detach: the kube context the headless run's deploy uses (spec 203)")
    p.add_argument("--system-dir", default=os.environ.get("CPLAT_SYSTEM_DIR") or None,
                   help="the system repo clone of the system ship this run belongs to (/system:ship only, spec 097; "
                        "default $CPLAT_SYSTEM_DIR, which the system ship sets for the repo's session, spec 155)")
    p.add_argument("--budget", action="append", default=[], metavar="KEY=VALUE",
                   help="replace a limit of the run's budget: minutes, invocations, reruns, cost (a number or off; spec 102)")
    p = sub.add_parser("status")
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("phase")
    p.add_argument("phase", choices=PHASES)
    p = sub.add_parser("pr")
    p.add_argument("--title", required=True)
    p.add_argument("--body-file", required=True)
    p.add_argument("--no-spec", action="store_true", help="platform repo: add the label no-spec (a one-line fix or docs)")
    p.add_argument("--docs-none", metavar="REASON", help="platform repo: state why no reader page changes (adds `Docs: none, REASON`)")
    g = sub.add_parser("gitops").add_subparsers(dest="gcmd", required=True)
    p = g.add_parser("use")
    p.add_argument("task")
    p.add_argument("url")
    p = g.add_parser("prepare")
    p.add_argument("task")
    p = g.add_parser("pr")
    p.add_argument("task")
    p.add_argument("--title", required=True)
    p.add_argument("--body-file", required=True)
    p = sub.add_parser("land")
    p.add_argument("--timeout", type=float, default=3600)
    p.add_argument("--interval", type=float, default=20)
    p.add_argument("--queue-timeout", type=float, default=QUEUE_TIMEOUT, help="cancel and rerun a run whose jobs stay queued this long")
    p = sub.add_parser("reopen-alert", help="reopen a code-scanning alert the run dismissed (spec 241)")
    p.add_argument("slug")
    p.add_argument("number", type=int)
    p.add_argument("--run", required=True)
    p = sub.add_parser("deploy")
    p.add_argument("--timeout", type=float, default=1800)
    p.add_argument("--interval", type=float, default=20)
    p.add_argument("--queue-timeout", type=float, default=QUEUE_TIMEOUT)
    p.add_argument("--context", help="kube context: also wait for Argo CD to report <service>-dev Synced/Healthy")
    p.add_argument("--base-url", default=None, help="run the smoke tests against this URL instead of the system repo's dev URL")
    p = sub.add_parser("wait", help="block until the ship run of a clone reaches a phase or ends (spec 143)")
    p.add_argument("--repo", dest="wait_repo", default=None, help="the clone whose ship run to wait for (default: this one)")
    p.add_argument("--phase", choices=PHASES, default=None, help="this phase or a later one (default: done)")
    p.add_argument("--timeout", type=float, default=540.0)
    p.add_argument("--interval", type=float, default=5.0, help=argparse.SUPPRESS)
    p = sub.add_parser("escalate")
    p.add_argument("reason", nargs="+")
    p.add_argument("--cause", default=None, help=f"who must act: {_ALLOWED} (run record; `platform` is filed as an issue, spec 088)")
    p.add_argument("--command", default=None, help="the failing command (cause platform; default /component:ship)")
    p.add_argument("--evidence-file", default=None, help="failing output for the issue (cause platform); - reads stdin")
    p.add_argument("--question", action="append", default=None,
                   help="a question the user must answer, `Q? (suggested: A)`; repeatable")
    sub.add_parser("finish")
    sub.add_parser("gate")
    p = sub.add_parser("unit")
    p.add_argument("--json", action="store_true")
    p.add_argument("--brief", action="store_true", help="also print the unit's briefing (a build unit's first call; "
                   "`ship start --unit` prints it in a ship)")
    ns = ap.parse_args(argv)
    repo = Path(ns.repo).resolve()

    if ns.cmd == "gate":
        raw = sys.stdin.read() if not sys.stdin.isatty() else ""
        try:
            hook = json.loads(raw) if raw.strip() else {}
        except ValueError:
            hook = {}
        cwd = Path(hook.get("cwd") or repo)
        answer = gate(cwd, hook)
        if answer:
            print(json.dumps(answer))
        return 0
    if ns.cmd == "start":
        if ns.answer is not None and not ns.detach:
            print("ERROR: --answer needs --detach", file=sys.stderr)
            return 2
        if ns.context is not None and not ns.detach:
            print("ERROR: --context needs --detach", file=sys.stderr)
            return 2
        if ns.unit and ns.detach:
            print("ERROR: --unit cannot be combined with --detach", file=sys.stderr)
            return 2
        if ns.merge and (ns.one_session or merge_refused(repo, ns.spec, False)):   # AC-292.11: a person merges
            print(f"ERROR: {NEVER_MERGES}", file=sys.stderr)
            return 2
        import appship_proc
        try:
            if ns.detach:
                import ship_handoff
                code = ship_handoff.detach(repo, ns)
            else:
                code = start_plain(repo, ns)
        except PlatformError as e:
            if os.environ.get("CPLAT_SYSTEM_DIR"):      # #1371: the system ship escalates with this reason
                appship_proc.record_refusal(repo, str(e), e.hint)
            raise
        appship_proc.clear_refusal(repo)
        return code
    if ns.cmd == "unit":
        return unit_command(repo, ns.json, ns.brief)
    if ns.cmd == "wait":
        return _wait_command(Path(ns.wait_repo).resolve() if ns.wait_repo else repo, ns)
    if ns.cmd == "status":
        refresh_units(repo)
        if load_state(repo) is None and (rs := units.rows(repo)):
            data = units._read(repo)
            print(json.dumps({"spec": data["spec"], "phase": "build", "units": rs}, indent=2) if ns.json
                  else "\n".join([f"build {data['spec']}:", *units.describe_lines(repo)]))
            return 0
        st = require_state(repo)
        if drop_foreign_pr(repo, st):          # #1349
            save_state(repo, st)
        if ns.json:
            extra = {"units": rs} if (rs := units.rows(repo)) else {}
            if st["phase"] == "done":
                import ship_report
                extra["report"] = ship_report.data(repo, st)
            print(json.dumps({**st, "next": next_step(st), **extra}, indent=2))
        else:
            print(describe(st, repo))
            if st["phase"] == "done":
                import ship_report
                print("\n".join(ship_report.lines(ship_report.data(repo, st))))
        return 0
    if ns.cmd == "phase":
        try:
            print(describe(set_phase(repo, ns.phase), repo))
        except spec_land_join.Stopped as e:
            return _stopped(repo, e)
        return 0
    if ns.cmd == "pr":
        import waits
        try:
            with waits.running("cplat component ship pr", repo):    # #1347: its local CI runs for minutes; the Stop hook sees it
                st = open_pr(repo, ns.title, core.stage_pr_body(repo, ns.body_file), ns.no_spec, ns.docs_none)
        except spec_land_join.Stopped as e:
            return _stopped(repo, e)
        print(f"PR: {st['pr']}\n{describe(st)}")
        return 0
    if ns.cmd == "gitops" and ns.gcmd == "use":
        print(_use_line(ns.task, gitops_use(repo, ns.task, ns.url)))
        return 0
    if ns.cmd == "gitops" and ns.gcmd == "prepare":
        print("\n".join(_prepare(repo, ns.task)[0]))
        return 0
    if ns.cmd == "gitops":
        info = gitops_pr(repo, ns.task, ns.title, core.stage_pr_body(repo, ns.body_file))
        print(f"gitops PR ({info['order']}): {info['pr']}")
        return 0
    if ns.cmd == "reopen-alert":
        return codescan_land.reopen_command(ns.slug, ns.number, ns.run, repo)
    if ns.cmd == "land":
        import waits
        try:
            with waits.running("cplat component ship land", repo):    # spec 171: the Stop hook sees the wait
                ok, lines = land(repo, ns.timeout, ns.interval, ns.queue_timeout)
        except spec_land_join.Stopped as e:
            return _stopped(repo, e)
        except BackToBuild as e:
            print("\n".join(e.lines))
            return 3
        except LandStopped as e:
            print(f"STOPPED: {e.reason}")
            return 1
        except AwaitingPerson as e:
            print("\n".join(e.lines))
            return 5
        print("\n".join(lines))
        return 0 if ok else 1
    if ns.cmd == "deploy":
        import waits
        with waits.running("cplat component ship deploy", repo):   # #1347: it waits for dev; the Stop hook sees it
            ok, lines = deploy(repo, ns.timeout, ns.interval, ns.context, ns.queue_timeout, ns.base_url)
        print("\n".join(lines))
        return 0 if ok else 1
    if ns.cmd == "escalate":
        if side := next((q for q in ns.question or [] if side_action(q)), None):
            print(f"ERROR: the suggested answer of '{side}' is a side action, not an answer: it decides nothing, so the same stop "
                  "comes back after the resume", file=sys.stderr)
            print("  fix: suggest the decision itself (suggested: <what to do>); file an issue as a separate step", file=sys.stderr)
            return 2
        if loose := next((q for q in ns.question or []
                          if loosens_bound((p := specmod._question(q))["text"], (p["options"] or [None])[0])), None):
            print(f"ERROR: the suggested answer of '{loose}' loosens a bound the spec or the system contract sets: a contract "
                  "change, never the suggested answer", file=sys.stderr)
            print("  fix: suggest fixing the code, or the test's mechanics with its assertions unchanged; name the loosening "
                  "only as an alternative marked 'changes the contract: spec amend'", file=sys.stderr)
            return 2
        import escalate_testdiff                # #1383: a test change test-diff accepts needs no stop
        if (ns.cause or "") not in escalate_testdiff.SKIP_CAUSES and \
                (refusal := escalate_testdiff.judge(repo, " ".join([*ns.reason, *(ns.question or [])]))):
            print("ERROR: " + refusal[0], file=sys.stderr)
            print("\n".join(refusal[1:]), file=sys.stderr)
            return 1
        evidence = ""
        if ns.evidence_file:
            try:
                evidence = sys.stdin.read() if ns.evidence_file == "-" else Path(ns.evidence_file).read_text(errors="replace")
            except (OSError, ValueError):
                evidence = ""
        report: list[str] = []
        st = escalate(repo, " ".join(ns.reason), ns.cause, command=ns.command, evidence=evidence, report=report,
                      questions=ns.question)
        shown = st["escalated"]
        if st.get("cause") == "platform":     # the output goes where the issue goes: no repo, spec, branch or secret
            shown = autoissue.scrub(shown, autoissue.private_names(runs.repo_slug(repo), st.get("spec"), st.get("branch")))
        print(f"ship {st['spec']}: escalated ({shown}); the session may stop. Resume with /component:ship {st['spec']}")
        for line in report:
            print(line)
        return 0
    if ns.cmd == "finish":
        st = load_state(repo)
        if st and st.get("product") and (st["phase"] == "done" or st.get("escalated")):
            # spec 155: the system ship reads this run (`cplat system ship repo result`) and archives it then
            print(f"ship run of {st['spec']} belongs to the system ship in {st['product'].get('dir')}: it records and archives it")
            return 0
        if st and st["phase"] != "done" and not st.get("escalated") and (os.environ.get("CPLAT_UNIT") or os.environ.get("CPLAT_HEADLESS")):
            # #827: an unattended session never ends a run that has not merged its PR; the next unit goes on from this phase
            print(f"ERROR: ship run of {st['spec']} is in phase {st['phase']}, not done: an unattended session does not finish it",
                  file=sys.stderr)
            print("  fix: end the session; the next unit goes on from this phase (or escalate with `cplat component ship escalate`)",
                  file=sys.stderr)
            return 1
        print(f"ship run ended; state archived to {finish(repo)}")
        return 0
    return 2
