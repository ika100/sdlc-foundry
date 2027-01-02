"""Spec 193 (AC-193.4): the person's answer to a stopped unit, written where the work goes on (design.md `answer`).

  answer(repo, slug, key, text, question=None) -> list[str]   the output lines of `cplat dispatch answer <item> --answer TEXT`

The unit of `key` must have ended `escalated`. The question is question `question` (1-based) of the unit's ship state (the live one
or the newest archive in the worktree's git dir), else the unit's reason. A spec item gets the answer as an assumption the person
decided in `## Assumptions` of its spec in the worktree: when the answer leaves the criteria as they were before it (the worktree's
HEAD, or the file on disk when it carries an approval not yet committed) the amendment is approved in the Changelog, committed with
whatever the spec folder holds and (once every question has an answer) the item goes on, its status kept; else, or when the spec is a
draft, the spec goes back to draft with its pull request. A spec approved on the unit branch but not yet on main stays approved. An issue item gets the answer as a comment and loses `needs-decision`. `git` and `gh` are the seams of
`dispatch_units` and `spec_pr` (tests replace them).
"""
from __future__ import annotations

import json
import re
import subprocess
from collections.abc import Callable
from pathlib import Path

import corrections
import corrections_settle
import dispatch_checkpoint
import dispatch_claims
import dispatch_state as ds
import dispatch_units as du
import land_replan
import ship
import spec as specmod
import spec_pr
from core import PlatformError

MARK = "<!-- cplat-dispatch-answer -->"
SPEC_FILE = "docs/specs/{id}/spec.md"


def _stop_found(worktree: Path) -> tuple[Path, dict] | None:
    """The ship state file of the stopped run and its document: the live one, else the newest archive (the glob `ship.revive_escalated` uses)."""
    gd = ds.unit_git_dir(worktree)
    files = [gd / "cplat-ship.json", *reversed(sorted(gd.glob("cplat-ship-*-[0-9]*.json")))]
    for f in files:
        try:
            doc = json.loads(f.read_text())
        except (OSError, ValueError):
            continue
        if isinstance(doc, dict):
            return f, doc
    return None


def _stop_state(worktree: Path) -> dict | None:
    found = _stop_found(worktree)
    return found[1] if found else None


def _land_conflict(worktree: Path, state: dict | None, reason: str = "") -> bool:
    """AC-266.6: the stop is a land conflict, judged from facts (phase, the recorded land re-plan, the reason, GitHub's `mergeable`)."""
    if not state or state.get("phase") != "land":
        return False
    out = du.gh(["pr", "view", str(state["pr"]), "--json", "mergeable"], cwd=worktree) if state.get("pr") else None
    try:
        mergeable = json.loads(out).get("mergeable") if out else None
    except (ValueError, AttributeError):
        mergeable = None
    return land_replan.is_land_stop({**state, "escalated": reason or state.get("escalated")}, mergeable)


def _send_back_to_build(worktree: Path, spec_id: str, state: dict) -> None:
    """Move the stopped ship state back to the build with a fresh land re-plan (the live file, revived from its archive if need be)."""
    if not ship.state_path(worktree).is_file():
        ship.revive_escalated(worktree, spec_id)
    live = ship.load_state(worktree) or state
    ship.save_state(worktree, land_replan.reopen_stop(live))


def _questions(unit: dict, state: dict | None) -> list[str]:
    qs = [str(q.get("text") or "") if isinstance(q, dict) else str(q) for q in (state or {}).get("questions") or []]
    return [q for q in qs if q] or [str(unit.get("reason") or "the stop")]


def _add_assumption(body: str, bullet: str) -> str:
    m = re.search(r"^## +Assumptions\s*$", body, re.M)
    if not m:
        head = re.search(r"^## +Changelog\s*$", body, re.M)
        block = f"## Assumptions\n\n{bullet}\n\n"
        return body[:head.start()] + block + body[head.start():] if head else body.rstrip("\n") + f"\n\n{block}".rstrip("\n") + "\n"
    nxt = specmod.SECTION.search(body, m.end())
    end = nxt.start() if nxt else len(body)
    kept = body[m.end():end].rstrip("\n")
    return body[:m.end()] + kept + f"\n{bullet}\n" + ("\n" + body[end:] if nxt else "")


def _hash_of(text: str) -> str | None:
    m = specmod.FRONT.match(text)
    return specmod.Spec(Path("."), {}, m.group(2)).ac_hash() if m else None


def _baseline(head: str | None, on_disk: str) -> str:
    """The spec as it was before the answer, to tell whether the answer changes criteria: the worktree's HEAD, but the file on
    disk when it holds an approval HEAD lacks (`cplat spec approve` not committed yet vouches for the criteria it approved)."""
    if not head:
        return on_disk
    return on_disk if _status_of(on_disk) == "approved" != _status_of(head) else head


def _status_of(text: str) -> str | None:
    m = specmod.FRONT.match(text)
    m2 = re.search(r"^status:\s*(\S+)", m.group(1), re.M) if m else None
    return m2.group(1).strip("'\"") if m2 else None


def _remove_label(repo: Path, numbers: list[int]) -> None:
    for n in numbers:
        du.gh(["issue", "edit", str(n), "--remove-label", du.NEEDS_DECISION], cwd=repo)


def _answer_issue(repo: Path, slug: str, key: str, unit: dict, text: str) -> list[str]:
    n = int(str(unit["item"]).lstrip("#"))
    body = f'{MARK}\nAnswer of the person to the stop of {unit["unit"]}: "{text}"'
    if du.gh(["issue", "comment", str(n), "--body", body], cwd=repo) is None:
        raise PlatformError(f"the comment on #{n} could not be written")
    _remove_label(repo, [n])
    ds.resume_item(slug, key)
    ds.drop_held(slug, {f"#{n}", key})
    return [f"answered: #{n}"]


def _answer_spec(repo: Path, slug: str, key: str, worktree: Path, unit: dict, state: dict | None, text: str, k: int | None,
                 save_answers: Callable[[dict], None] | None = None, after_commit: Callable[[], None] | None = None) -> list[str]:
    spec_id = str(unit["spec"])
    rel = SPEC_FILE.format(id=spec_id)
    path = worktree / rel
    qs = _questions(unit, state)
    has_questions = bool((state or {}).get("questions"))
    done = {str(a) for a in unit.get("answers") or {}}
    if has_questions:
        if k is None:
            k = next((i for i in range(1, len(qs) + 1) if str(i) not in done), 1)
        if not 1 <= k <= len(qs):
            raise ds.ItemRefused(f"{unit['item']} has {len(qs)} question(s), not question {k}")
        akey, asked = str(k), qs[k - 1]
    else:
        akey, asked = "reason", qs[0]
    if not path.is_file():
        raise PlatformError(f"{rel} is not in {worktree}")
    on_disk = path.read_text()
    before = _baseline(du.git(["show", f"HEAD:{rel}"], cwd=worktree, check=False), on_disk)
    unit_name = str(unit["unit"])
    bullet = f'- Decided by the user ({ds.today()}, stop of {unit_name}): {asked} Answer: "{text}"'
    meta, body = specmod.load(path)
    specmod.save(path, meta, _add_assumption(body, bullet))
    answers = {**(unit.get("answers") or {}), akey: text}
    if save_answers:   # a remote stop: the record of the claim gets them after the push
        save_answers(answers)
    else:
        du.update_unit(worktree, lambda u: u.update(answers=answers))
    spec = specmod.read(path.parent)
    changed = spec.ac_hash() != _hash_of(before)
    unchanged = not changed and spec.status != "draft"
    if unchanged:
        specmod.save(path, spec.meta, specmod.add_changelog(spec.body, f'answer to the stop of {unit_name} approved by the user: "{text}"'))
        msg = f"docs(spec): answer to the stop of {spec_id}"
    elif not changed:   # a draft (an amendment not approved yet): the answer is recorded, the approval stays the person's
        specmod.save(path, spec.meta, specmod.add_changelog(spec.body, f'answer of the user recorded: "{text}"; waits for approval'))
        msg = f"docs(spec): answer to the stop of {spec_id}, waits for approval"
    else:
        if spec.status != "draft":
            specmod.set_status(spec, "draft", "the answer changes criteria")
        spec = specmod.read(path.parent)
        specmod.save(path, spec.meta, specmod.add_changelog(spec.body, f'answer of the user changes criteria: "{text}"; back to approval'))
        msg = f"docs(spec): the answer to the stop of {spec_id} changes criteria"
    spec = specmod.read(path.parent)
    n = spec.number
    if not unchanged:
        spec_pr._git_ok(worktree, "add", "--", f"docs/specs/{spec_id}")
        spec_pr._git_ok(worktree, "commit", "-s", "-m", msg, "--", f"docs/specs/{spec_id}")
        pr = spec_pr.publish(worktree, spec)
        ds.resume_item(slug, key)
        ds.drop_held(slug, {key, *(f"#{i}" for i in du._issues_of(unit))})
        return [f"back to approval: spec {n} (PR #{pr['pr']})"]
    spec_pr._git_ok(worktree, "add", "--", f"docs/specs/{spec_id}")
    spec_pr._git_ok(worktree, "commit", "-s", "-m", msg, "--", f"docs/specs/{spec_id}")
    sha = du.git(["rev-parse", "HEAD"], cwd=worktree)
    import answer_records
    answer_records.record(slug, spec_id, sha, unit_name, text)
    if after_commit:
        after_commit()
    out: list[str] = []
    if len(answers) >= (len(qs) if has_questions else 1):
        ds.resume_item(slug, key)
        _remove_label(repo, du._open_issues(repo, du._issues_of(unit)))
        ds.drop_held(slug, {key, *(f"#{i}" for i in du._issues_of(unit))})
        said = str((ds.read_result(worktree) or {}).get("result") or "")     # what the stopped session reported, when the state holds no text
        if _land_conflict(worktree, state, f"{unit.get('reason') or ''} {said}"):
            _send_back_to_build(worktree, spec_id, state)
            out.append(f"answered: spec {n}; it goes on from build (re-plan after a land conflict)")
        else:
            phase = (state or {}).get("phase") or "the start"
            out.append(f"answered: spec {n}; it goes on from {phase}")
    else:
        out.append(f"answered {len(answers)} of {len(qs)}: spec {n} waits for the other answers")
    out.append(f"Undo: git -C {worktree} revert --no-edit {sha}")
    return out


QUESTION = re.compile(r"^(?:\d+|C\d+)$")
REFUSED_ANSWER = "answer 'approve' or 'reject: <reason>'"


def _question_arg(question: str | int | None) -> tuple[int | None, str | None, str | None]:
    """`--question`: a number K (1-based), a correction key C<n> or (spec 275) a file path; anything else is refused (exit 2).
    Returns `(k, correction key, file)`."""
    if question is None:
        return None, None, None
    text = str(question).strip()
    if QUESTION.match(text):
        return (None, text, None) if text.startswith("C") else (int(text), None, None)
    if "/" in text or re.search(r"\.[A-Za-z]\w*$", text):
        return None, None, text
    raise ds.ItemRefused(f"--question {text}: give a number, a correction key like C1 or a file path")


def _run_family(rows: list[dict], run_id: str | None) -> set[str]:
    """`run_id` and every run whose parent chain reaches it."""
    if not run_id:
        return set()
    parent = {str(r.get("run_id")): str(r.get("parent") or "") for r in rows}
    fam = {run_id}
    for rid in parent:
        seen, cur = set(), rid
        while cur and cur not in seen:
            if cur in fam:
                fam.add(rid)
                break
            seen.add(cur)
            cur = parent.get(cur, "")
    return fam


def _bound_suffix(file: str, question: dict) -> str:
    import testdiff_person
    return testdiff_person.suffix(file, str(question.get("lines") or ""), str(question["sha256"]))


def _settle_person_only(slug: str, spec_id: str, worktree: Path, question: dict, file: str, text: str) -> tuple[str, dict, list[str]]:
    """Spec 296 (AC-296.3, .5, .6): the checks and the file change of the answer to a person-only question. Returns the verdict, the
    extra ledger fields and the paths to commit. Nothing is written before every check has passed."""
    import frozen_need
    import testdiff_defer
    import testdiff_person
    if not corrections.person_present():
        raise PlatformError("only the person approves a frozen-test change")
    verb, _ = _parse_answer(text)
    digest, lines = str(question["sha256"]), str(question.get("lines") or "")
    blob = question.get("blob")
    target = worktree / file
    if verb == "approve":
        data = frozen_need.find_proposal(slug, spec_id, file, digest)
        if data is None and lines != "deleted":
            d = testdiff_person.Decision("approve", text, "", ds.today(), file, lines, digest, None)
            data = testdiff_person.proposal(worktree, d, blob)
        if data is None and lines != "deleted":
            raise PlatformError(f"the proposed content of {file} (sha256 {digest[:12]}) is no longer kept: approve it with "
                                f"cplat spec test-diff --approve {file} in the run's checkout")
        if lines == "deleted":
            if spec_pr._git_ok(worktree, "ls-files", "--", file).strip():
                spec_pr._git_ok(worktree, "rm", "-q", "--", file)
            target.unlink(missing_ok=True)
        else:
            testdiff_defer.write_back(worktree, file, data)
            blob = testdiff_defer.store_blob(worktree, data)
        return verb, {"lines": lines, "verdict": verb, "blob": blob}, [file]
    touched: list[str] = []
    current = target.read_bytes() if target.is_file() else None
    if testdiff_person.content_sha(current) == digest:
        red = du.git(["log", "-1", "--format=%H", "--grep", "acceptance tests for"], cwd=worktree, check=False) or ""
        old = testdiff_defer.last_accepted(worktree, red.strip(), file) if red.strip() else None
        if old is not None and testdiff_defer.write_back(worktree, file, old.encode()):
            touched = [file]
    return verb, {"lines": lines, "verdict": verb, "blob": blob}, touched


def _answer_file(repo: Path, slug: str, key: str, worktree: Path, unit: dict, state: dict | None, file: str, text: str,
                 save_answers: Callable[[dict], None] | None = None, after_commit: Callable[[], None] | None = None) -> list[str]:
    """AC-275.6: the answer to one file question of the spec's frozen-test need; a Changelog line `--defer` trusts, recorded in the ledger."""
    import answer_records
    import frozen_need
    import runlist
    spec_id = str(unit["spec"])
    rows = runlist.collect(30, repo=slug, spec=spec_id)["runs"]
    asked = frozen_need.spec_questions(rows, slug, spec_id)
    question = next((q for q in asked if q["key"] == file), None)
    if question is None:
        n = spec_id.split("-", 1)[0]
        raise PlatformError(f"spec {n} has no open question {file} (it asks {', '.join(q['key'] for q in asked)})")
    rel = SPEC_FILE.format(id=spec_id)
    path = worktree / rel
    if not path.is_file():
        raise PlatformError(f"{rel} is not in {worktree}")
    unit_name = str(unit["unit"])
    person = bool(question.get("person_only"))
    bound: dict = {}
    touched: list[str] = []
    if person:   # spec 296: steps 1-5 of the design, before anything is written
        verb, bound, touched = _settle_person_only(slug, spec_id, worktree, question, file, text)
    spec = specmod.read(path.parent)
    tail = _bound_suffix(file, question) if person else f" ({file})"
    specmod.save(path, spec.meta, specmod.add_changelog(spec.body, f'answer to the stop of {unit_name} approved by the user: "{text}{tail}"'))
    spec_pr._git_ok(worktree, "add", "--", f"docs/specs/{spec_id}", *[t for t in touched if (worktree / t).exists()])
    spec_pr._git_ok(worktree, "commit", "-s", "-m", f"docs(spec): answer to the stop of {spec_id} about {file}", "--", f"docs/specs/{spec_id}", *touched)
    sha = du.git(["rev-parse", "HEAD"], cwd=worktree)
    answer_records.record(slug, spec_id, sha, unit_name, text, file=file, sha256=question["sha256"], **bound)
    if person:
        import runs
        newest = (question.get("runs") or [None])[0]
        runs.frozen_answer_followup(newest, slug, spec_id, file, str(question["sha256"]), bound["verdict"])
    answers = {**(unit.get("answers") or {}), file: text}
    if save_answers:
        save_answers(answers)
    else:
        du.update_unit(worktree, lambda u: u.update(answers=answers))
    if after_commit:
        after_commit()
    fam = _run_family(rows, unit.get("run_id"))
    after = frozen_need.spec_questions(rows, slug, spec_id)
    counted = [q for q in after if fam & set(q.get("runs") or [])] or after
    done = sum(1 for q in counted if q.get("answered"))
    n = spec.number
    out: list[str] = []
    if done >= len(counted):
        ds.resume_item(slug, key)
        _remove_label(repo, du._open_issues(repo, du._issues_of(unit)))
        ds.drop_held(slug, {key, *(f"#{i}" for i in du._issues_of(unit))})
        out.append(f"answered {file}: spec {n}; it goes on from {(state or {}).get('phase') or 'the start'}")
    else:
        out.append(f"answered {file}: {done} of {len(counted)} questions of spec {n} answered; it waits for the others")
    out.append(f"Undo: git -C {worktree} revert --no-edit {sha}")
    return out


def _keyed(state: dict | None, k: int | None, key: str | None, answers: dict) -> str | None:
    """The key of the keyed question the answer is for; None when the stop has none (today's path, K included)."""
    qs = [q for q in (state or {}).get("questions") or [] if isinstance(q, dict)]
    keyed = [str(q["key"]) for q in qs if q.get("key")]
    if not keyed:
        if key is not None:
            raise ds.ItemRefused(f"this stop has no question {key}")
        return None
    if key is not None:
        if key not in keyed:
            raise PlatformError(f"this stop has no question {key} (it asks {', '.join(keyed)})")
        return key
    if k is not None:
        if not 1 <= k <= len(qs):
            raise ds.ItemRefused(f"this stop has {len(qs)} question(s), not question {k}")
        return str(qs[k - 1]["key"]) if qs[k - 1].get("key") else None
    return next((c for c in keyed if c not in answers), keyed[0])


def _parse_answer(text: str) -> tuple[str, str]:
    t = " ".join(text.split())
    if t.lower().startswith("approve"):
        return "approve", ""
    m = re.match(r"reject\s*:\s*(\S.*)$", t, re.I)
    if m:
        return "reject", m.group(1)
    raise PlatformError(REFUSED_ANSWER)


def _answer_corrections(slug: str, key: str, worktree: Path, unit: dict, state: dict, cid: str, text: str,
                        save_answers: Callable[[dict], None] | None = None) -> list[str]:
    """AC-269.8/9: the answer to a keyed question settles that correction (approve, or reject with a reason) in `worktree`."""
    if not corrections.person_present():
        raise PlatformError(corrections_settle.NOT_PERSON)
    verb, reason = _parse_answer(text)
    spec_id = str(unit["spec"])
    item = next((e for e in state.get("corrections") or [] if isinstance(e, dict) and e.get("id") == cid), None)
    if verb == "approve":
        corrections_settle.approve(worktree, spec_id, cid, item=item)
    else:
        corrections_settle.reject(worktree, spec_id, cid, reason, item=item)
    entry = corrections.entry(corrections_settle.td.repo_slug(worktree), spec_id, cid) or item or {}
    task = entry.get("task")
    answers = {**(unit.get("answers") or {}), cid: text}
    if save_answers:
        save_answers(answers)
    else:
        du.update_unit(worktree, lambda u: u.update(answers=answers))
    n = spec_id.split("-", 1)[0]
    out = [f"answered {cid}: approved" if verb == "approve" else f"answered {cid}: rejected; task {task} is built again"]
    keys = [str(q["key"]) for q in state.get("questions") or [] if isinstance(q, dict) and q.get("key")]
    if all(c in answers for c in keys):
        ds.resume_item(slug, key)
        ds.drop_held(slug, {key, *(f"#{i}" for i in du._issues_of(unit))})
        tasks = [str(t["task"]) for t in ((_stop_state(worktree) or {}).get("corrections_rebuild") or {}).get("tasks") or [] if t.get("task")]
        if tasks:
            out.append(f"answered: spec {n}; it goes on from build (rebuild of {', '.join(tasks)})")
        else:
            out.append(f"answered: spec {n}; it goes on from {state.get('phase') or 'the start'}")
    else:
        out.append(f"answered {len([c for c in keys if c in answers])} of {len(keys)}: spec {n} waits for the other answers")
    return out


def _stamp(rec: dict) -> str:
    return str(rec.get("ended_at") or rec.get("reported_at") or "")


def _answer_remote(repo: Path, slug: str, key: str, rec: dict, text: str, k: str | int | None) -> list[str]:
    """The answer to the stop of a remote unit: committed in a transient clone of its branch and pushed, then recorded."""
    if rec.get("kind") == "fix":
        return _answer_issue(repo, slug, key, rec, text)
    branch = str(rec["branch"])
    commit = str(rec.get("answer_commit") or rec.get("head_commit") or "")
    got: dict = {}
    with dispatch_claims.checkout(repo, slug, f"answer-{rec['claim_id']}", branch, commit) as clone:
        def push() -> None:
            p = subprocess.run(["git", "push", "origin", f"HEAD:refs/heads/{branch}"], cwd=clone, capture_output=True, text=True,
                               check=False)
            if p.returncode != 0:
                lines = (p.stderr or p.stdout).strip().splitlines()
                raise PlatformError(f"the answer could not be pushed to {branch}: {lines[-1] if lines else 'git push failed'}")

        state = (dispatch_checkpoint.read(clone) or {}).get("ship")
        k, ck, qfile = _question_arg(k)
        cid = None if qfile else _keyed(state, k, ck, rec.get("answers") or {})
        if qfile:
            lines = _answer_file(repo, slug, key, clone, rec, state, qfile, text, save_answers=got.update, after_commit=push)
        elif cid:
            lines = _answer_corrections(slug, key, clone, rec, state, cid, text, save_answers=got.update)
        else:
            lines = _answer_spec(repo, slug, key, clone, rec, state, text, k, save_answers=got.update, after_commit=push)
        push()   # a no-op when the commit went out already (the pull request of an amended spec pushes itself)
        sha = du.git(["rev-parse", "HEAD"], cwd=clone)
    dispatch_claims.update(slug, str(rec["claim_id"]), lambda r: r.update(answers=got, answer_commit=sha))
    return [f"Undo: git revert --no-edit {sha} on {branch}" if ln.startswith("Undo: ") else ln for ln in lines]


def answer(repo: Path, slug: str, key: str, text: str, question: str | int | None = None) -> list[str]:
    repo = Path(repo)
    worktree = ds.worktree_path(slug, key)
    unit = ds.read_unit(worktree) if worktree.is_dir() else None
    if unit and unit.get("status") != "escalated":
        unit = None
    rec = max((r for r in dispatch_claims.records(slug) if r.get("key") == key and r.get("status") == "escalated"),
              key=_stamp, default=None)
    ref = f"spec {key.split('-', 1)[1]}" if key.startswith("spec-") else f"#{key.split('-', 1)[1]}"
    if rec and (not unit or _stamp(rec) > str(unit.get("ended_at") or "")):
        return _answer_remote(repo, slug, key, rec, text, question)
    if not unit:
        raise ds.ItemRefused(f"{ref} has no stop to answer")
    if unit.get("kind") == "fix":
        return _answer_issue(repo, slug, key, unit, text)
    state = _stop_state(worktree)
    k, ck, qfile = _question_arg(question)
    if qfile:
        return _answer_file(repo, slug, key, worktree, unit, state, qfile, text)
    cid = _keyed(state, k, ck, unit.get("answers") or {})
    if cid:
        return _answer_corrections(slug, key, worktree, unit, state or {}, cid, text)
    return _answer_spec(repo, slug, key, worktree, unit, state, text, k)
