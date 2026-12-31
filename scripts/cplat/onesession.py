"""cplat component build one-session — the one-session build path (spec 292): start, status and end.

  cplat.py build one-session start <spec> [--ship] [--budget KEY=VALUE]...
  cplat.py build one-session submit <spec> [--not-done AC-<n>]...       (onesession_drive)
  cplat.py build one-session wait <spec> [--timeout SECONDS]            (onesession_drive)
  cplat.py build one-session status <spec> [--json]
  cplat.py build one-session end <spec> --reason session-ended|budget [--not-done AC-<n>]...
  cplat.py build one-session drive <spec> --commit <sha>                (onesession_drive, internal)

`submit`, `wait` and `drive` live in `onesession_drive`, imported when one of them runs.
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

import budget
import core
import onesession_state as st
import runs
import spec as specmod
from core import PlatformError

SPLIT_ADVICE = ("split the spec with /component:spec, or build it on today's path from a clean branch: "
                "/component:plan {n}")


def _git(repo: Path, *args: str, check: bool = True) -> str:
    return core.run(["git", *args], cwd=repo, check=check).stdout.strip()


def _head(repo: Path) -> str:
    return _git(repo, "rev-parse", "HEAD", check=False)


def _has_branch(repo: Path, branch: str) -> bool:
    return core.run(["git", "rev-parse", "--verify", "-q", f"refs/heads/{branch}"], cwd=repo, check=False).returncode == 0


def _command(sp: specmod.Spec, ship: bool) -> str:
    return f"/component:{'ship' if ship else 'build'} {sp.number}"


# ---------------- the brief ----------------

def _criteria_lines(sp: specmod.Spec) -> list[str]:
    text = specmod.sections(sp.body).get("acceptance criteria", "")
    out = []
    for ln in text.splitlines():
        m = specmod.AC_LINE.match(ln)
        if m and not m.group(1):
            out.append(ln.rstrip())
    return out


def _contract(sp: specmod.Spec) -> str:
    path = sp.dir / "design.md"
    if not path.is_file():
        return ""
    text = path.read_text()
    marks = list(specmod.SECTION.finditer(text))
    for i, m in enumerate(marks):
        if m.group(1).strip().lower() == "contract":
            return text[m.end():marks[i + 1].start() if i + 1 < len(marks) else len(text)].strip()
    return ""


def brief(sp: specmod.Spec, ship: bool) -> str:
    """What the building session reads: the criteria in full, the non-goals, the contract and the rules with their reasons."""
    n = sp.number
    parts = ["Criteria (each needs a test that names it):", *_criteria_lines(sp)]
    goals = specmod.sections(sp.body).get("non-goals", "").strip()
    if goals:
        parts += ["", "Non-goals:", goals]
    contract = _contract(sp)
    if contract:
        parts += ["", "Contract (design.md):", contract]
    pr = (f"never push or open a PR yourself: `cplat component ship pr` opens it after the review passed"
          if ship else
          f"never push or open a PR yourself: `cplat pr open --spec {sp.id} --title \"<title>\"` opens it, with the PR body of "
          "build-pr.md, after the review passed")
    parts += [
        "", "Rules:",
        "- One session writes code, tests and docs and starts no subagent: the review needs an author who is not the reviewer.",
        "- Every criterion gets a test that names it in the repo's tagging idiom: the trace check and the reviewer look for it.",
        "- Commit with `git commit -s` and never `--no-verify`: CI checks the sign-off and the hooks keep the checks honest.",
        "- A change to a test that exists on `main` or to a check setting is listed for the reviewer and needs a criterion "
        "that asks for it: it must not loosen what the build is judged by.",
        "- Run tools through `devbox run` / `cplat quiet`, so that versions and flags match CI.",
        f"- When finished run `cplat component build one-session submit {n}`, with `--not-done <id>` for each criterion that "
        "is not done: an honest report stops the build early instead of paying for a review that must fail.",
        f"- {pr[0].upper()}{pr[1:]}: the PR is opened only once checks and review have passed.",
        "",
        f"next: write code, tests and docs, commit with `git commit -s`, then `cplat component build one-session submit {n}`",
    ]
    return "\n".join(parts)


# ---------------- state views ----------------

def _stopped(repo: Path, spec_id: str) -> dict | None:
    stop = st.load(repo, spec_id).get("stop")
    return stop if isinstance(stop, dict) else None


def _last_line(repo: Path, spec_id: str) -> tuple[str, str]:
    """(short sha of the feature head, `checks running | red | refused | passed | not submitted`)."""
    ref = f"refs/heads/feature/{spec_id}" if _has_branch(repo, f"feature/{spec_id}") else "HEAD"
    head = _git(repo, "rev-parse", ref, check=False)
    data = st.load(repo, spec_id)
    drive = data.get("drive") or {}
    last = data.get("last") or {}
    if drive.get("commit") == head and head:
        state = "checks running"
    elif last.get("commit") == head and last.get("outcome") in ("red", "refused", "passed"):
        state = last["outcome"]
    else:
        state = "not submitted"
    return head[:7], state


def _findings(repo: Path, spec_id: str) -> list[str]:
    last = st.load(repo, spec_id).get("last") or {}
    return [str(f) for f in last.get("findings") or []]


def status_data(repo: Path, spec_id: str) -> dict:
    data = st.load(repo, spec_id)
    stop = _stopped(repo, spec_id)
    current = st.review_current(repo, spec_id)
    outcome = "stopped" if stop else ("passed" if current else None)
    return {"spec": spec_id, "path": st.path_of(repo, spec_id), "rounds": st.rounds(repo, spec_id), "cap": st.ROUND_CAP,
            "outcome": outcome, "head": _head(repo), "review_current": current,
            "drive": data.get("drive"), "last": data.get("last"), "stop": stop}


def _status_text(d: dict) -> str:
    lines = [f"one-session build: {d['spec']} (rounds {d['rounds']} of {d['cap']}), outcome {d['outcome'] or 'building'}",
             f"head {str(d['head'])[:7]}; review {'current' if d['review_current'] else 'not current'}"]
    if d["drive"]:
        lines.append(f"running: {d['drive'].get('step')} since {d['drive'].get('started')} ({str(d['drive'].get('commit'))[:7]})")
    last = d["last"] or {}
    if last:
        lines.append(f"last: {str(last.get('commit'))[:7]} {last.get('outcome')}")
        for c in last.get("checks") or []:
            lines.append(f"  {c.get('name')}: {c.get('result')}")
        fault = last.get("fault") or {}
        if fault.get("line"):
            lines.append(f"  {fault['line']}")
        lines += [f"  {f}" for f in last.get("findings") or []]
    if d["stop"]:
        lines.append(f"stopped: {d['stop'].get('reason')}")
    return "\n".join(lines)


# ---------------- start ----------------

def _switch_to_branch(repo: Path, spec_id: str) -> None:
    branch = f"feature/{spec_id}"
    if _git(repo, "rev-parse", "--abbrev-ref", "HEAD", check=False) == branch:
        return
    if _has_branch(repo, branch):
        _git(repo, "checkout", "-q", branch)
        return
    for base in ("main", "origin/main"):
        if core.run(["git", "rev-parse", "--verify", "-q", base], cwd=repo, check=False).returncode == 0:
            _git(repo, "checkout", "-q", "-b", branch, base)
            return
    _git(repo, "checkout", "-q", "-b", branch)


def _open_budget(repo: Path, spec_id: str, options: dict) -> None:
    rid = runs.current_run(repo)
    runs.set_section(rid, "build_path", "one-session")
    try:
        budget.open_root(rid, budget.work_key(repo, spec_id, spec_id), options=options, repo=repo)
    except PlatformError:
        raise
    except Exception:  # noqa: BLE001  (recording never fails the command)
        pass


def start(repo: Path, ref: str, ship: bool, budget_items: list[str]) -> int:
    options = budget.parse_options(budget_items)
    sp = specmod.find(repo, ref)
    reason = st.refusal(repo, sp)
    if reason:
        print(f"one-session build refused: {reason}")
        print(f"today's path: {_command(sp, ship)}")
        return 1
    if st.is_one_session(repo, sp.id):
        _switch_to_branch(repo, sp.id)
        sp = specmod.find(repo, sp.id)
        if _stopped(repo, sp.id):
            st.update(repo, sp.id, lambda d: d.pop("stop", None))
        _open_budget(repo, sp.id, options)
        sha7, state = _last_line(repo, sp.id)
        print("continues: one-session build")
        print(f"rounds {st.rounds(repo, sp.id)} of {st.ROUND_CAP} used; last commit {sha7}: {state}")
        for f in _findings(repo, sp.id):
            print(f)
        print(brief(sp, ship))
        return 0
    _switch_to_branch(repo, sp.id)
    sp = specmod.find(repo, sp.id)
    if sp.status != "building":
        specmod.set_status(sp, "building", None)
    paths = [str((sp.dir / "spec.md").relative_to(repo))]
    try:
        specmod.write_index(repo)
        paths.append(str(Path("docs") / "backlog.md"))
    except Exception:  # noqa: BLE001  (the index is a convenience)
        pass
    _git(repo, "add", "--", *[p for p in paths if (repo / p).exists()])
    _git(repo, *core.git_identity(repo), "commit", "-q", "-s", "-m", f"docs(spec): start building {sp.id}", "-m", st.MARKER)
    st.update(repo, sp.id, lambda d: d.update({"rounds": 0, "started": st._now()}))
    _open_budget(repo, sp.id, options)
    print(f"one-session build: {sp.id} on feature/{sp.id} (rounds 0 of {st.ROUND_CAP})")
    print(brief(sp, ship))
    return 0


# ---------------- end ----------------

def _record_stop(repo: Path, sp: specmod.Spec, line: str, cause: str = "decision") -> None:
    st.update(repo, sp.id, lambda d: d.update({"stop": {"reason": line, "findings": []}}))
    rid = runs.current_run(repo)
    if rid and (runs.active(rid) or {}).get("kind") == "build":
        runs.set_section(rid, "one_session", {"rounds": st.rounds(repo, sp.id), "outcome": "stopped", "stop": line})
        runs.finish(rid, "escalated", escalation={"reason": line, "cause": cause})


def stop_unfinished(repo: Path, sp: specmod.Spec, not_done: list[str]) -> int:
    """AC-292.9: the stop line and the advice, recorded on the state and the run; exit 4. Silent exit 0 when nothing is missing."""
    if _stopped(repo, sp.id) or st.review_current(repo, sp.id):
        return 0
    line = st.unfinished_line(repo, sp.id, not_done)
    if line is None:
        return 0
    print(f"STOPPED: {line}")
    print(SPLIT_ADVICE.format(n=sp.number))
    _record_stop(repo, sp, line)
    return 4


def _end(repo: Path, ref: str, not_done: list[str]) -> int:
    return stop_unfinished(repo, specmod.find(repo, ref), not_done)


# ---------------- CLI ----------------

def _dirty(repo: Path) -> int:
    return len([ln for ln in _git(repo, "status", "--porcelain", "--untracked-files=no", check=False).splitlines() if ln.strip()])


def main(argv: list[str]) -> int:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--repo", default=".")
    common.add_argument("spec")
    ap = argparse.ArgumentParser(prog="cplat component build one-session", description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("start", parents=[common])
    p.add_argument("--ship", action="store_true")
    p.add_argument("--budget", action="append", default=[], metavar="KEY=VALUE")
    p = sub.add_parser("submit", parents=[common])
    p.add_argument("--not-done", action="append", default=[], metavar="AC")
    p = sub.add_parser("wait", parents=[common])
    p.add_argument("--timeout", type=int, default=540)
    p = sub.add_parser("status", parents=[common])
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("end", parents=[common])
    p.add_argument("--reason", required=True, choices=["session-ended", "budget"])
    p.add_argument("--not-done", action="append", default=[], metavar="AC")
    p = sub.add_parser("drive", parents=[common])
    p.add_argument("--commit", required=True)
    ns = ap.parse_args(argv)
    repo = Path(ns.repo).resolve()

    if ns.cmd == "start":
        return start(repo, ns.spec, ns.ship, ns.budget)
    sp = specmod.find(repo, ns.spec)
    if ns.cmd == "status":
        data = status_data(repo, sp.id)
        print(json.dumps(data, indent=2) if ns.json else _status_text(data))
        return 0
    if ns.cmd == "end":
        return _end(repo, sp.id, ns.not_done)
    if ns.cmd == "submit" and ns.not_done:
        if (n := _dirty(repo)):
            print(f"commit your work first: {n} changed files")
            return 2
        return stop_unfinished(repo, sp, [a for a in ns.not_done if re.match(r"^AC-", a)])
    import onesession_drive
    if ns.cmd == "submit":
        return onesession_drive.submit(repo, sp.id)
    if ns.cmd == "wait":
        return onesession_drive.wait(repo, sp.id, ns.timeout)
    return onesession_drive.drive(repo, sp.id, ns.commit)
