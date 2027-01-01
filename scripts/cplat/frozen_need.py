"""Spec 275: the spec need of the frozen-test stops, and the decision fold of the reports.

A refused frozen-test change (`deferred_test_refusals` item with a `sha256`) waits for the person's decision. `open_refusals` reads
those of one run record; `group` folds the escalation items of one repo and spec into one need with a question per file (AC-275.5),
`fold` counts each decision once for `cplat platform runs report` and the weekly retro (AC-275.7). Nothing is stored: all of it is
derived from run records and rows. `runlist` imports this module, so `runs_report` and `corrections` are imported lazily here.
"""
from __future__ import annotations

import answer_records

STOP = "frozen acceptance test change refused"
_KEYS = ("file", "sha256", "reason", "proposed", "diff", "spec", "task", "at", "person_only", "lines", "question")


def _at(item: dict) -> str:
    return str(item.get("at") or "")


def open_refusals(rec: dict) -> list[dict]:
    """The newest refusal per file that has a sha256 and no later approval of the same file in the record."""
    newest: dict[str, dict] = {}
    for it in rec.get("deferred_test_refusals") or []:
        if isinstance(it, dict) and it.get("sha256") and it.get("file"):
            file = str(it["file"])
            if file not in newest or _at(it) >= _at(newest[file]):
                newest[file] = it
    approved: dict[str, str] = {}
    for it in rec.get("deferred_test_approvals") or []:
        if isinstance(it, dict) and it.get("file"):
            file = str(it["file"])
            approved[file] = max(approved.get(file, ""), _at(it))
    return [{k: it.get(k) for k in _KEYS} for _, it in sorted(newest.items())
            if not (it["file"] in approved and approved[it["file"]] >= _at(it))]


def _cause_and_reason(d: dict) -> tuple[str | None, str]:
    esc = d.get("escalation")
    if not isinstance(esc, dict):
        return None, ""
    reason = str(esc.get("reason") or "")
    if "stopped_in" in d:      # a run row: its escalation cause is the effective one already
        return esc.get("cause"), reason
    import runs_report
    res = runs_report.effective_escalation(d)
    return (res.cause if res else None), reason


def is_frozen_stop(row_or_record: dict) -> bool:
    cause, reason = _cause_and_reason(row_or_record)
    return cause == "decision" and STOP in reason


def _own(row: dict) -> list[dict]:
    return list(row.get("frozen_refusals") or open_refusals(row))


def _descendants(row: dict, rows: list[dict]) -> list[dict]:
    """The row and every row whose parent chain reaches it."""
    out, ids, grew = [row], {row.get("run_id")}, True
    while grew:
        grew = False
        for r in rows:
            if r.get("parent") in ids and r.get("run_id") not in ids:
                ids.add(r.get("run_id"))
                out.append(r)
                grew = True
    return out


def _refusals_of(row: dict, rows: list[dict]) -> list[tuple[dict, dict]]:
    return [(r, f) for r in _descendants(row, rows) for f in _own(r)]


def _need_rows(items: list[dict], rows: list[dict]) -> dict[str, list[tuple[dict, dict]]]:
    by_id = {r.get("run_id"): r for r in rows}
    out: dict[str, list[tuple[dict, dict]]] = {}
    for it in items:
        row = by_id.get((it.get("object") or {}).get("run_id"))
        if it.get("kind") == "escalation" and row is not None and is_frozen_stop(row):
            if found := _refusals_of(row, rows):
                out[it["id"]] = found
    return out


def _questions(repo: str | None, spec: str | None, found: list[tuple[dict, dict]]) -> list[dict]:
    import corrections
    answered = answer_records.answered(repo, spec) if spec else {}
    asked = corrections.entries(repo, spec) if spec else []
    newest: dict[str, dict] = {}
    for _, f in found:
        file = str(f["file"])
        if file not in newest or _at(f) >= _at(newest[file]):
            newest[file] = f
    out = []
    for file, f in sorted(newest.items()):
        if any(e.get("file") == file and str(e.get("at") or "") >= _at(f) for e in asked):
            continue        # spec 269 asks this file already
        sha = f["sha256"]
        runs = []
        for r, g in found:
            if g["file"] == file and g["sha256"] == sha and r["run_id"] not in runs:
                runs.append(r["run_id"])
        proposed, diff = f.get("proposed") or "", f.get("diff") or ""
        person = bool(f.get("person_only"))
        text = (f.get("question") if person else None) or f"Apply the proposed change to {file}: {proposed}; {diff}?"
        out.append({"key": file, "text": text, "reason": f.get("reason") or "",
                    "proposed": proposed, "diff": diff, "sha256": sha, "since": f.get("at"), "runs": runs,
                    "lines": f.get("lines") if person else None, "person_only": person,
                    "answered": any(e.get("sha256") == sha for e in answered.get(file, []))})
    return out


def spec_questions(rows: list[dict], repo: str, spec_id: str) -> list[dict]:
    """The questions of the spec need, for `cplat dispatch answer`."""
    found: list[tuple[dict, dict]] = []
    for r in rows:
        if r.get("repo") == repo and r.get("spec") == spec_id and r.get("phase") == "escalated" and is_frozen_stop(r):
            found += _refusals_of(r, rows)
    return _questions(repo, spec_id, found)


def find_proposal(repo: str, spec_id: str, file: str, sha256: str) -> bytes | None:
    """Spec 296: the kept proposed content of a person-only refusal of `file` at `sha256`, from the stored, buffered and active
    run records of the spec (the sources `runlist._collect` reads); None when no record keeps it."""
    import runlist
    import runs
    import testdiff_person
    records = [*runlist._store(30)[1], *runs._safe_buffer(), *runlist._active_records()]
    for rec in records:
        if rec.get("repo") != repo or rec.get("spec") != spec_id or rec.get("followup"):
            continue
        for it in rec.get("deferred_test_refusals") or []:
            if not (isinstance(it, dict) and it.get("file") == file and it.get("sha256") == sha256 and it.get("proposal")):
                continue
            try:
                raw = testdiff_person.decode(str(it["proposal"]))
            except Exception:  # noqa: BLE001
                continue
            if testdiff_person.content_sha(raw) == sha256:
                return raw
    return None


def _dispatch_item(spec: str, folded: list[dict], rows: list[dict]) -> str | None:
    ids = {r.get("run_id") for r in folded}
    reach = {r.get("run_id") for f in folded for r in _descendants(f, rows)} | ids
    parents = {r.get("parent") for r in folded}
    for r in rows:
        if r.get("kind") == "dispatch" and (r.get("run_id") in reach | parents or (r.get("escalation") or {}).get("run") in ids):
            return f"spec-{spec.split('-', 1)[0]}"
    return None


def _need(repo: str | None, spec: str, folded_items: list[dict], found: list[tuple[dict, dict]], rows: list[dict]) -> dict | None:
    questions = _questions(repo, spec, found)
    if not questions:
        return None
    by_id = {r.get("run_id"): r for r in rows}
    folded = [by_id[i["object"]["run_id"]] for i in folded_items]
    newest = max(folded_items, key=lambda i: str(i.get("since") or ""))
    row = by_id[newest["object"]["run_id"]]
    number = spec.split("-", 1)[0]
    dispatch = _dispatch_item(spec, folded, rows)
    open_q = [q for q in questions if not q["answered"]]
    pr = row.get("pr") or {}
    if dispatch:
        command = f"cplat dispatch answer {dispatch} --question {(open_q or questions)[0]['key']} --answer '<text>'"
    else:
        command = f"/{row.get('level') or 'component'}:ship {number}"
    runs = [i["object"]["run_id"] for i in folded_items]
    ref = f" pull request #{pr['number']}" if pr.get("number") else " any pull request"
    return {
        "id": f"escalation:{repo}:{spec}:frozen-tests", "kind": "escalation", "stage": newest.get("stage") or "Build",
        "object": {**newest["object"], "type": "run", "repo": repo, "spec": spec, "run_id": newest["object"]["run_id"], "runs": runs,
                   "dispatch_item": dispatch, "pr": pr.get("number"), "url": pr.get("url")},
        "since": min(str(i.get("since") or "") for i in folded_items), "cause": "decision",
        "reason": f"{len(open_q)} frozen acceptance test change(s) of {spec} need your decision ({len(runs)} run(s) wait)",
        "questions": questions, "command": command, "cwd_repo": repo,
        "consequence": {"branch": f"feature/{spec}", "pr": pr.get("number"), "deployed": False},
        "way_back": {"text": f"Stopping keeps the branch and{ref}; nothing was deployed."}}


def group(items: list[dict], rows: list[dict]) -> list[dict]:
    """Replace the escalation items of frozen-test stops by one spec need per (repo, spec); keep every other item."""
    found = _need_rows(items, rows)
    specs: dict[tuple, list[dict]] = {}
    for it in items:
        if it["id"] in found:
            o = it["object"]
            specs.setdefault((o.get("repo"), o.get("spec")), []).append(it)
    out: list[dict] = []
    done: set[tuple] = set()
    for it in items:
        if it["id"] not in found:
            out.append(it)
            continue
        key = (it["object"].get("repo"), it["object"].get("spec"))
        if key in done:
            continue
        done.add(key)
        merged = [x for f in specs[key] for x in found[f["id"]]]
        if need := _need(key[0], key[1], specs[key], merged, rows):
            out.append(need)
    return out


def fold(groups: list[list[dict]]) -> dict:
    """Count each frozen-test decision once. Every group is one escalation (a list of run records), counted in time order."""
    def when(g: list[dict]) -> str:
        return min((str(r.get("ended_at") or r.get("started_at") or "") for r in g), default="")

    seen: set[tuple] = set()
    specs: set[tuple] = set()
    folded: set[int] = set()
    for i in sorted(range(len(groups)), key=lambda n: when(groups[n])):
        g = groups[i]
        if not any(_cause_and_reason(r)[0] == "decision" for r in g):
            continue
        keys = {(r.get("repo"), r.get("spec") or f.get("spec"), f["file"], f["sha256"]) for r in g for f in open_refusals(r)}
        if not keys:
            continue
        if keys <= seen:
            folded.add(i)
        seen |= keys
        specs |= {(k[0], k[1]) for k in keys}
    return {"decisions": len(seen), "specs": len(specs), "repeats_folded": len(folded), "folded": folded}
