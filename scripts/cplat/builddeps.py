"""cplat component build deps — the build's one dependency task, then settled or escalated (spec 234, AC-234.4, AC-234.5).

  cplat.py build deps <spec> [--json] [--repo DIR]     exit 0 none/settled, 2 no record, 3 task added, 4 escalate (CAUSE: environment)

Reads the record the red check wrote (`<git dir>/cplat-red-check.json`, its `missing` list). A missing package, fixture or
executable gets one task; once a red run after it reports nothing missing the task settles (and is marked done), whatever
files it changed (a fixture is fixed in conftest.py, #1334); a miss still reported after that task escalates, never a second task.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import core
import quiet_red
import spec as specmod

TITLE = "Add the missing dependencies"
ESCALATION = "missing dependency after one dependency task"


def _git(repo: Path, *args: str) -> str:
    return core.run(["git", "-C", str(repo), *args], check=False).stdout.strip()


def _record(repo: Path) -> dict | None:
    gd = _git(repo, "rev-parse", "--git-dir")
    path = (Path(gd) if Path(gd).is_absolute() else repo / gd) / quiet_red.RECORD_FILE
    try:
        rec = json.loads(path.read_text())
    except (OSError, ValueError):
        return None
    return rec if isinstance(rec, dict) else None


def _names(missing: list[dict]) -> str:
    """Each missing name once, in first-seen order (the record has one entry per test, #1334)."""
    return ", ".join(dict.fromkeys(f"{m.get('kind')} {m.get('name')}" for m in missing))


def _root_dependency_files(repo: Path) -> list[str]:
    return sorted(p.name for p in repo.iterdir() if p.is_file() and specmod.dependency_file(p.name))


def _add(repo: Path, sp: specmod.Spec, tasks: list[dict], missing: list[dict]) -> dict:
    taken = {t.get("id") for t in tasks}
    tid = "deps" if "deps" not in taken else "deps-red"
    names = _names(missing)
    task = {"id": tid, "title": f"{TITLE}: {names}", "files": _root_dependency_files(repo), "covers": [],
            "parallel_safe": False, "depends_on": [], "added_by": "red-check"}
    meta, body = sp.plan
    meta.setdefault("tasks", []).append(task)
    lines = [f"\n## {tid} — {TITLE}\n", "\nThe red check found these missing; add each to the dependency files only.\n\n"]
    for kind, name in dict.fromkeys((m.get("kind"), m.get("name")) for m in missing):
        tests = sorted({str(m.get("node")) for m in missing if m.get("kind") == kind and m.get("name") == name})
        lines.append(f"- {kind} {name} (tests: {', '.join(tests)})\n")
    if not body.endswith("\n"):
        body += "\n"
    specmod.save(sp.dir / "plan.md", meta, body + "".join(lines))
    rel = str((sp.dir / "plan.md").resolve().relative_to(repo.resolve()))
    core.run(["git", "-C", str(repo), "add", "--", rel])
    core.run(["git", "-C", str(repo), *core.git_identity(repo), "commit", "--signoff", "-q", "-m",
              f"chore(plan): {sp.id} add dependency task {tid}", "--", rel])
    return task


def _mark_done(repo: Path, sp: specmod.Spec, task: dict) -> None:
    """Record the settled task as done, so a ship does not run it again as a unit (#1334)."""
    if task.get("done") is True:
        return
    specmod.task_done(sp, str(task["id"]))
    rel = str((sp.dir / "plan.md").resolve().relative_to(repo.resolve()))
    core.run(["git", "-C", str(repo), "add", "--", rel])
    core.run(["git", "-C", str(repo), *core.git_identity(repo), "commit", "--signoff", "-q", "-m",
              f"chore(plan): {sp.id} dependency task {task['id']} settled", "--", rel], check=False)


def run(repo: Path, ref: str, as_json: bool) -> int:
    sp = specmod.find(repo, ref)
    rec = _record(repo)

    def out(state: str, code: int, text: str, task: str | None = None, missing: list | None = None,
            reason: str | None = None, cause: str | None = None) -> int:
        if as_json:
            print(json.dumps({"spec": sp.id, "state": state, "task": task, "missing": missing or [], "reason": reason, "cause": cause}))
        else:
            print(text)
        return code

    if rec is None:
        return out("no-record", 2, f"deps: no red check recorded; run the line cplat component build tests {sp.id} --red prints")
    missing = [m for m in (rec.get("missing") or []) if isinstance(m, dict)]
    tasks = [t for t in ((sp.plan[0].get("tasks") if sp.plan else None) or []) if isinstance(t, dict)]
    existing = next((t for t in tasks if t.get("added_by") == "red-check"), None)

    if existing is None:
        if not missing:
            return out("none", 0, "none: the red check reports no missing dependency")
        task = _add(repo, sp, tasks, missing)
        text = (f"DEPENDENCY TASK {task['id']}: {_names(missing)}\nfiles: {', '.join(task['files'])}\n"
                f"next: a coder runs task {task['id']} (no isolation); cplat spec task-done {sp.id} {task['id']}; "
                f"run the red check again; then cplat component build deps {sp.id}")
        return out("added", 3, text, task["id"], missing)

    tid = existing["id"]
    if not missing:      # whatever the task changed: a fixture is fixed in conftest.py, not a dependency file (#1334)
        from_title = str(existing.get("title", "")).partition(": ")[2]
        _mark_done(repo, sp, existing)
        return out("settled", 0, f"settled: the dependency task {tid} added {from_title}", tid)
    names = _names(missing)
    tests = ", ".join(dict.fromkeys(str(m.get("node")) for m in missing)) or "none recorded"
    reason = f"{ESCALATION}: {names}; tests: {tests}"
    return out("escalate", 4, f"ESCALATE: {reason}\nCAUSE: environment", tid, missing, reason, "environment")


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="cplat component build deps", description=__doc__)
    ap.add_argument("spec")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--repo", default=".")
    ns = ap.parse_args(argv)
    return run(Path(ns.repo).resolve(), ns.spec, ns.json)
