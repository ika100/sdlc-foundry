"""#1656: a spec PR is never merged with its bookkeeping behind.

  finish(repo, spec_id, run) -> list[str]   the lines it says; commits (signed off, not pushed) when it changed something

A ship whose verification passed but whose spec still says `building`, or whose plan has tasks not marked `done`, would leave
main at `building`: the dispatcher then ships the merged spec again. The land writes that bookkeeping before it merges; the
caller's push of local commits (`ship.push_ahead`) carries it to the PR. Without a passing verification nothing is written.
"""
from __future__ import annotations

from pathlib import Path

import spec as specmod
from core import PlatformError


def finish(repo: Path, spec_id: str, run) -> list[str]:
    try:
        sp = specmod.find(repo, spec_id)
    except PlatformError:
        return []
    if specmod.verification_result(sp) != "pass" or sp.status not in {"building", "done"}:
        return []
    said: list[str] = []
    if sp.status == "building":
        specmod.set_status(sp, "done", None)
        said.append("status done")
    for t in (sp.plan[0].get("tasks") or []) if sp.plan else []:
        if isinstance(t, dict) and t.get("id") and not t.get("done"):
            specmod.task_done(sp, str(t["id"]))
            said.append(f"task {t['id']} done")
    if not said:
        return []
    path = f"{specmod.SPECS_DIR.as_posix()}/{sp.id}"
    run(["git", "add", "--", path], cwd=repo)
    run(["git", "commit", "-q", "-s", "-m", f"chore(spec): {sp.id} is done, tasks marked (#1656)", "--", path], cwd=repo)
    return [f"{sp.id}: wrote {', '.join(said)} before the merge"]
