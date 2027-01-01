"""Spec 239: `cplat spec test-diff --defer`: an unattended run records a frozen acceptance-test fix as a deferred approval.

Code judges the change by two fixed rules (`assertions kept`, `answer`); an accepted file is recorded three times: the approvals
file (`kind: deferred`), the machine-local ledger `<runs state dir>/deferred-tests.json` and the run record. A refused file
records nothing but a metric item and is put back to its last accepted content (#1452). `spec.py` only routes the flag; `spec_deferred` (confirm, revert, restore) uses the ledger API.
"""
from __future__ import annotations

import contextlib
import datetime as dt
import difflib
import fcntl
import hashlib
import json
import os
import re
import subprocess
from collections import Counter
from pathlib import Path
from typing import Iterator

import core
import runs
from core import PlatformError

LEDGER = "deferred-tests.json"


def unattended() -> bool:
    """#983: no user reads a headless or unit session."""
    return os.environ.get("CPLAT_HEADLESS") == "1" or bool(os.environ.get("CPLAT_UNIT"))


def _now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


# ---------------- the judgement ----------------

def _count(rx, text: str) -> int:
    return len(rx.findall(text))


def judge(old: str | None, new: str | None, f: str, answer: str | None) -> tuple[bool, str]:
    """(True, rule) when `new` may be deferred, else (False, reason); design.md, section Contract. `old == new` is the
    caller's case."""
    import spec
    if old is None or new is None:
        return False, "new or deleted file"
    gone = spec._test_names(old) - spec._test_names(new)
    if gone:
        return False, f"test removed or renamed: {', '.join(sorted(gone))}"
    ids_old, ids_new = set(spec.AC_ANY.findall(old)), set(spec.AC_ANY.findall(new))
    if ids_old != ids_new:
        return False, f"criterion ids changed: {sorted(ids_old ^ ids_new)}"
    if _count(spec._SKIPS, new) > _count(spec._SKIPS, old):
        return False, "adds a skip"
    if Counter(spec._assert_lines(old)) == Counter(spec._assert_lines(new)):
        return True, "assertions kept"
    a, b = _count(spec._ASSERTS, old), _count(spec._ASSERTS, new)
    if b < a:
        return False, f"fewer assertions ({a} before, {b} now)"
    if answer is not None:
        return True, "answer"
    return False, NO_ANSWER


def judge_recorded(root: Path, old: str | None, new: str | None, f: str,
                   answer: str | None) -> tuple[bool, str, list[dict]]:
    """Spec 275: `judge` after the one-to-one retag that a spec on the default branch records, or the answer settles, is
    applied. (ok, rule or reason, retag) with retag `[{"from", "to", "by", "spec"}]`."""
    import answer_records
    import spec
    import testdiff_retag
    if old is None or new is None:
        return False, "new or deleted file", []
    gone = spec._test_names(old) - spec._test_names(new)
    if gone:
        return False, f"test removed or renamed: {', '.join(sorted(gone))}", []
    ps = testdiff_retag.pairs(old, new)
    ids_old, ids_new = set(spec.AC_ANY.findall(old)), set(spec.AC_ANY.findall(new))
    if ps is None:
        return False, f"criterion ids changed: {sorted(ids_old ^ ids_new)}", []
    ref = answer_records.default_ref(root)
    by_spec = {p: testdiff_retag.recorded_in(root, p, ref) for p in ps}
    open_ = [p for p in ps if by_spec[p] is None]
    if open_ and answer is None:
        return False, f"criterion ids changed: {sorted(ids_old ^ ids_new)} {NO_RECORD}{testdiff_retag.describe(open_)})", []
    ok, rule = judge(testdiff_retag.apply(old, ps), new, f, answer)
    if not ok:
        return False, rule, []
    if open_:
        rule = "answer"
    retag = [{"from": a, "to": b, "by": "answer" if by_spec[(a, b)] is None else "spec", "spec": by_spec[(a, b)]}
             for a, b in ps]
    return True, rule, retag


def _retag_text(retag: list[dict]) -> str:
    return "".join(f"; retag {r['from']} -> {r['to']} " + (f"recorded in {r['spec']}" if r["by"] == "spec" else "by the answer")
                   for r in retag)


def _segments(text: str) -> dict[str, str]:
    import spec
    starts = sorted((m.start(), m.group(m.lastindex)) for rx in spec._TEST_DEFS for m in rx.finditer(text))
    return {name: text[at:(starts[i + 1][0] if i + 1 < len(starts) else len(text))] for i, (at, name) in enumerate(starts)}


def diff_summary(old: str, new: str) -> str:
    import spec
    body = [ln for ln in difflib.unified_diff(old.splitlines(), new.splitlines(), n=0, lineterm="")
            if not ln.startswith(("+++", "---", "@@"))]
    added, removed = sum(ln.startswith("+") for ln in body), sum(ln.startswith("-") for ln in body)
    a, b = _segments(old), _segments(new)
    names = sorted(n for n in set(a) | set(b) if a.get(n) != b.get(n))
    ao, an = Counter(spec._assert_lines(old)), Counter(spec._assert_lines(new))
    changed = max(sum((ao - an).values()), sum((an - ao).values()))
    return f"+{added}/-{removed} lines; tests changed: {', '.join(names) or 'none'}; assertion lines changed: {changed}"


# ---------------- the inputs ----------------

def _state(root: Path) -> dict:
    d = core.git_dir(root)
    try:
        data = json.loads((d / "cplat-ship.json").read_text()) if d else {}
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


_REJECTS = re.compile(
    r"^\W*(?:no|nope|don'?t|do\s+not|never|reject\w*|refuse\w*|declin\w*|den(?:y|ied))\b"
    r"|\b(?:don'?t|do\s+not|does\s+not|never|not|nor)\s+(?:\w+\s+){0,2}?(?:apply|approv\w*|accept\w*|defer\w*|ok\b|fine\b)"
    r"|\b(?:reject\w*|declin\w*|denied|deny)\b", re.I)
_AGREES = re.compile(r"\b(?:yes|yep|ok(?:ay)?|approv\w*|apply|applies|accept\w*|agree\w*|defer\w*|go\s+ahead|do\s+it|"
                     r"proceed|continue|fix)\b", re.I)
_CHANGELOG_ANSWER = re.compile(r'^-\s+\d{4}-\d{2}-\d{2}\s+answer to the stop of \S+ approved by the user: "(.*)"\s*$', re.M)


def affirmative(answer: str) -> bool:
    """#1408: an answer approves only when it agrees (`yes`, `approved`, `apply it`) and nowhere rejects (`no, do not apply …`)."""
    return bool(_AGREES.search(answer)) and not _REJECTS.search(answer)


def names_file(text: str, f: str) -> bool:
    """`text` names `f` by its path, by its file name alone, or as `path:line` / `name:line`; never a longer name that only
    contains it (`test_x.py` is not `test_x.pyc`, `tests/test_x.py` not `other_tests/test_x.py`)."""
    path, base = re.escape(f.removeprefix("./")), re.escape(Path(f).name)
    return re.search(rf"(?<![\w.-])(?:\./)?{path}(?![\w-])|(?<![\w./-]){base}(?![\w-])", text) is not None


def _answer_spec(root: Path, red: str | None) -> str | None:
    """The spec whose Changelog answers count (AC-275.3); without `red` the ship state's spec alone."""
    if red:
        import answer_records
        return answer_records.spec_for_answers(root, red)
    sid = _state(root).get("spec")
    return str(sid) if sid else None


def _spec_answers(root: Path, red: str | None = None) -> list[str]:
    """The answers the person gave with `cplat dispatch answer`, as the Changelog of the spec found by AC-275.3 records them
    (`- <date> answer to the stop of <unit> approved by the user: "<text>"`), newest first. #1408: a restarted unit has no
    `resumed_from` and no CPLAT_SHIP_ANSWER, but the spec keeps the answer. Only a trusted line counts: one the default
    branch holds, or one a recorded answer commit added (`answer_records.trusted_answers`)."""
    import answer_records
    sid = _answer_spec(root, red)
    return answer_records.trusted_answers(root, sid) if sid else []


def answers_about(root: Path, f: str, red: str | None = None) -> list[str]:
    """Every recorded answer that is about `f`, newest first: the resume's answer (`resumed_from.answer`, which
    CPLAT_SHIP_ANSWER sets) when it names `f` itself, or when the escalation it answered was a decision whose reason or
    questions named `f` (a bare `yes` to "Apply the change to <f>?"); then each trusted answer in the spec's Changelog that
    names `f`. With `red` and no spec for answers, none (AC-275.3)."""
    if red and _answer_spec(root, red) is None:
        return []
    found: list[str] = []
    prev = _state(root).get("resumed_from")
    answer = prev.get("answer") if isinstance(prev, dict) else None
    if isinstance(answer, str) and answer.strip():
        texts = [str(prev.get("reason") or "")]
        texts += [str(q.get("text") or "") if isinstance(q, dict) else str(q) for q in prev.get("questions") or []]
        if names_file(answer, f) or (prev.get("cause") == "decision" and any(names_file(t, f) for t in texts)):
            found.append(answer)
    import testdiff_person
    here = testdiff_person.content_sha((root / f).read_bytes() if (root / f).is_file() else None)
    found += [a for a in _spec_answers(root, red) if a.strip() and names_file(a, f) and a not in found
              and not ((m := testdiff_person.BOUND.match(a)) and m.group("sha") != here)]   # spec 296: bound to other content
    return found


def answer_for(root: Path, f: str, red: str | None = None) -> str | None:
    """The answer that approves a change of `f`: the newest answer about `f` (`answers_about`), when it is affirmative.
    A newer answer that rejects the change (`no, do not apply …`) is never outweighed by an older approval."""
    found = answers_about(root, f, red)
    return found[0] if found and affirmative(found[0]) else None


def _git_bytes(root: Path, *args: str, data: bytes | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, input=data)


def last_accepted(root: Path, red: str, f: str) -> str | None:
    """The last accepted content of `f` (approved, tightened or deferred for this red commit), else the file at `red`."""
    import spec
    rec = spec._approvals(root, red).get(f)
    digest = (rec or {}).get("sha256")
    if rec and rec.get("blob") and digest:
        out = _git_bytes(root, "cat-file", "blob", str(rec["blob"]))
        if out.returncode == 0 and hashlib.sha256(out.stdout).hexdigest() == digest:
            return out.stdout.decode("utf-8", "replace")
    if (text := spec._approved_text(root, red, f, rec)) is not None:
        return text
    out = _git_bytes(root, "show", f"{red}:{f}")
    return out.stdout.decode("utf-8", "replace") if out.returncode == 0 else None


def store_blob(root: Path, data: bytes) -> str:
    out = _git_bytes(root, "hash-object", "-w", "--stdin", data=data)
    if out.returncode != 0:
        raise PlatformError("could not keep the content as a git blob: " + out.stderr.decode(errors="replace").strip())
    return out.stdout.decode().strip()


def repo_slug(root: Path) -> str | None:
    """owner/name of origin as configured, not as an `insteadOf` rule rewrites it (`git remote get-url` rewrites), else
    `runs.repo_slug`. The ledger's `repo` key; every reader of the ledger passes this value."""
    import re
    url = core.run(["git", "config", "--get", "remote.origin.url"], cwd=root, check=False).stdout.strip()
    m = re.search(r"github\.com[:/]+([\w.-]+)/([\w.-]+?)(?:\.git)?/?$", url)
    return f"{m.group(1)}/{m.group(2)}" if m else runs.repo_slug(root)


def _spec_id(root: Path, f: str, text: str, red: str | None = None) -> str:
    import spec
    sid = _state(root).get("spec")
    if sid:
        return str(sid)
    if red:
        import answer_records
        if (found_id := answer_records.spec_for_answers(root, red)):
            return found_id
    found = spec.judged_specs(root)
    ids = set(spec.AC_ANY.findall(text))
    mine = [s for s in found if ids & {a.id for a in s.acs()}]
    pick = mine if len(mine) == 1 else found
    return pick[0].id if pick else ""


# ---------------- the ledger ----------------

def _path() -> Path:
    return runs.state_dir() / LEDGER


@contextlib.contextmanager
def _lock() -> Iterator[None]:
    d = runs.state_dir()
    d.mkdir(parents=True, exist_ok=True)
    with open(d / ".deferred.lock", "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)


def _read() -> list[dict]:
    try:
        data = json.loads(_path().read_text())
        found = data.get("entries") if isinstance(data, dict) else None
        return [e for e in found if isinstance(e, dict)] if isinstance(found, list) else []
    except (OSError, ValueError):
        return []


def _write(items: list[dict]) -> None:
    path = _path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps({"schema": 1, "entries": items}, indent=2) + "\n")
    os.replace(tmp, path)


def entries(repo_slug: str | None, spec_id: str) -> list[dict]:
    with _lock():
        return [e for e in _read() if e.get("repo") == repo_slug and e.get("spec") == spec_id]


def pending_count(repo_slug: str | None, spec_id: str) -> int:
    return sum(e.get("status") == "pending" for e in entries(repo_slug, spec_id))


def update(repo_slug: str | None, spec_id: str, file: str, **fields) -> dict:
    """Set `fields` on the pending entry of `file`; PlatformError when there is none."""
    with _lock():
        items = _read()
        for e in items:
            if e.get("repo") == repo_slug and e.get("spec") == spec_id and e.get("file") == file and e.get("status") == "pending":
                e.update(fields)
                _write(items)
                return dict(e)
    raise PlatformError(f"{file}: no pending deferred approval for {spec_id}")


def _upsert(entry: dict) -> None:
    with _lock():
        items = _read()
        for e in items:
            if (e.get("repo"), e.get("spec"), e.get("file"), e.get("status")) == (entry["repo"], entry["spec"], entry["file"], "pending"):
                for k in ("rule", "reason", "answer", "diff", "sha256", "task", "at", "retag"):
                    e[k] = entry[k]
                break
        else:
            items.append(entry)
        _write(items)


# ---------------- recording ----------------

def _record(root: Path, red: str, f: str, old: str, new_bytes: bytes, rule: str, answer: str, task: str | None, reason: str,
            spec_id: str | None = None, retag: list[dict] | None = None) -> None:
    import spec
    new = new_bytes.decode("utf-8", "replace")
    path = spec._approvals_path(root)
    if path is None:
        raise PlatformError(f"{root} is not a git checkout")
    try:
        data = json.loads(path.read_text())
        data = data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        data = {}
    sha = spec._red_sha(root, red)
    mine = data.setdefault(sha, {})
    previous = mine.get(f)
    digest = hashlib.sha256(new_bytes).hexdigest()
    at = _now()
    diff = diff_summary(old, new)
    before = store_blob(root, old.encode())
    kept = store_blob(root, new_bytes)
    mine[f] = {"sha256": digest, "reason": reason, "kind": "deferred", "rule": rule, "at": at, "blob": kept}
    path.write_text(json.dumps(data, indent=2) + "\n")
    run_id = runs.current_run(root)
    _upsert({"repo": repo_slug(root), "spec": spec_id or _spec_id(root, f, new, red),
             "branch": core.run(["git", "branch", "--show-current"], cwd=root, check=False).stdout.strip(),
             "run_id": run_id, "file": f, "task": task, "rule": rule, "reason": reason, "answer": answer, "diff": diff,
             "red": sha, "sha256": digest, "before_blob": before, "previous_approval": previous, "status": "pending", "at": at,
             "settled_at": None, "settle_reason": None, "settle_ref": None,
             "retag": retag or []})
    item = {"file": f, "task": task, "rule": rule, "reason": reason, "answer": answer, "diff": diff, "red": sha,
            "sha256": digest, "status": "pending", "at": at, "retag": retag or []}

    def upsert(rec: dict) -> None:
        items = [i for i in rec.get("deferred_test_approvals") or [] if not (isinstance(i, dict) and i.get("file") == f)]
        rec["deferred_test_approvals"] = [*items, item]
    runs.mutate(run_id, upsert)


def _refused(root: Path, f: str, task: str | None, why: str, sha256: str | None = None, proposed: str | None = None,
             diff: str | None = None, spec: str | None = None, person: dict | None = None) -> None:
    item = {"file": f, "task": task, "reason": why, "at": _now(), "sha256": sha256, "proposed": proposed, "diff": diff,
            "spec": spec, "person_only": person is not None, **(person or {})}

    def add(rec: dict) -> None:
        rec["deferred_test_refusals"] = [*(rec.get("deferred_test_refusals") or []), item]
    runs.mutate(runs.current_run(root), add)


ANSWERABLE = "assertion lines changed"    # the one refusal an answer naming the file lets through (`judge`)
NO_ANSWER = "assertion lines changed (no answer names this file)"
NO_RECORD = "(no spec or answer records "
REJECTED = "assertion lines changed (the newest answer naming this file does not approve it)"


def escalate_hint(f: str, why: str, reason: str, summary: str, sha256: str | None = None, ranges: str | None = None) -> str:
    """The escalate line of a refused file. #1513: only the refusal an answer can settle suggests an answer; a person-only
    refusal (criterion ids changed, a test removed, a skip, fewer assertions, a new or deleted file) asks the person the
    spec 296 question, whose suggestion a system ship never takes (`appship_sched.person_only`)."""
    import testdiff_person
    def q(text: str) -> str:
        return text.replace("'", "’")
    head = f"  escalate: cplat component ship escalate '{q(f)}: frozen acceptance test change refused ({q(why)})' --cause decision "
    if why.startswith("criterion ids changed:") and NO_RECORD in why:
        pairs = why.split(NO_RECORD, 1)[1].removesuffix(")")
        return (head + f"--question 'Apply the retag {q(pairs)} to {q(f)} as a deferred approval ({q(reason)}; {q(summary)})? "
                "(suggested: yes, apply the retag as a deferred approval)'")
    if why.startswith(ANSWERABLE):
        return (head + f"--question 'Apply the proposed change to {q(f)}: {q(reason)}; {q(summary)}? "
                "(suggested: yes, apply it as a deferred approval)'")
    if testdiff_person.person_only(why):
        return head + "--question '" + q(testdiff_person.question(f, why, reason, summary, sha256 or "", ranges or "")) + "'"
    return (head + f"--question 'Only the person can approve this change of {q(f)} ({q(reason)}; {q(summary)}): approve it with "
            f"cplat spec test-diff --approve {q(f)} in your own session, or say how the run goes on without it?'")


def defer(root: Path, red: str, files: list[str], task: str | None, reason: str) -> list[tuple[str, bool, str]]:
    """Judge and record each file; [(file, accepted, output text)] in argument order."""
    import answer_records
    import testdiff_person
    out: list[tuple[str, bool, str]] = []
    spec_found = answer_records.spec_for_answers(root, red)
    for f in files:
        old = last_accepted(root, red, f)
        raw = (root / f).read_bytes() if (root / f).is_file() else None
        new = raw.decode("utf-8", "replace") if raw is not None else None
        if (said := _recorded(root, red, f, old, raw, new, task)) is not None:    # spec 296: the person's bound answer
            out.append((f, *said))
            continue
        if old is not None and new is not None and old == new:
            out.append((f, True, f"{f}: unchanged — nothing recorded"))
            continue
        lead = f"{f}: no spec found for recorded answers\n" if spec_found is None else ""
        answer = None if spec_found is None else answer_for(root, f, red)
        ok, what, retag = judge_recorded(root, old, new, f, answer)
        if not ok and what == NO_ANSWER and answers_about(root, f, red):
            what = REJECTED                     # #1408: an answer names the file but does not approve the change
        if ok:
            _record(root, red, f, old or "", raw or b"", what, (answer or "") if what == "answer" else "", task, reason,
                    retag=retag)
            out.append((f, True, f"{lead}{f}: deferred approval recorded (rule: {what}{_retag_text(retag)})"))
            continue
        summary = diff_summary(old, new) if old is not None and new is not None else "no comparable content"
        sha, ranges, person = None, None, None
        if testdiff_person.person_only(what):     # computed before any put-back
            sha, ranges = testdiff_person.content_sha(raw), testdiff_person.line_ranges(old, new)
            person = {"lines": ranges, "question": testdiff_person.question(f, what, reason, summary, sha, ranges),
                      "blob": store_blob(root, raw) if raw is not None else None, "proposal": testdiff_person.encode(raw)}
        _refused(root, f, task, what, sha256=sha or (hashlib.sha256(raw).hexdigest() if raw is not None else None),
                 proposed=reason, diff=summary, spec=spec_found or _spec_id(root, f, new or "", red) or None, person=person)
        back = _back(root, red, f, old, raw, new)
        out.append((f, False, f"{lead}{f}: refused — {what}{back}\n{escalate_hint(f, what, reason, summary, sha, ranges)}"
                              f"{refusal_fix(f)}"))
    return out


def _back(root: Path, red: str, f: str, old: str | None, raw: bytes | None, new: str | None) -> str:
    """The put-back of a refused file, as the line to append (empty when nothing was put back)."""
    if old is None or new is None:
        return ""
    if _committed(root, f, raw):
        # #1566: a committed change put back would leave a staged revert for the next session to trip over
        return (f"\n{f}: NOT put back — the change is committed, so reverting it would stage a revert; "
                "the file stays as it is and test-diff keeps refusing it until it is approved")
    if ((head := _git_bytes(root, "show", f"HEAD:{f}")).returncode == 0
            and head.stdout.decode("utf-8", "replace") not in (old, (_git_bytes(root, "show", f"{red}:{f}").stdout or b"").decode("utf-8", "replace"))):
        # #1759: HEAD holds committed content beyond the red commit and the last accepted one; putting back `old`
        # would delete it with the next commit. Only the uncommitted edit goes, back to HEAD.
        if write_back(root, f, head.stdout):
            return (f"\n{f}: put back to its last committed content, not to the last accepted one "
                    "(committed lines are never removed)")
        return ""
    return f"\n{f}: put back to its last accepted content" if _put_back(root, f, old) else ""


def _recorded(root: Path, red: str, f: str, old: str | None, raw: bytes | None, new: str | None,
              task: str | None) -> tuple[bool, str] | None:
    """Spec 296, cases 1 and 2 of `--defer`: apply the person's recorded `approve` of exactly the current content, write
    back the kept proposal when the file holds its last accepted content, or refuse a rejected content. None: case 3."""
    import testdiff_person
    ds = testdiff_person.decisions(root, red, f)
    if not ds:
        return None
    sha = testdiff_person.content_sha(raw)
    d = next((x for x in ds if x.sha256 == sha and (raw is not None or x.lines == "deleted")), None)
    if d is not None and d.verdict == "reject":
        return False, f"{f}: rejected by the person on {d.date}: {d.reason}{_back(root, red, f, old, raw, new)}"
    if d is None and old is not None and raw is not None and new == old:
        newest = next((x for x in ds if x.verdict == "approve"), None)
        p = testdiff_person.proposal(root, newest) if newest is not None else None
        if newest is None or p is None:
            return None
        if newest.lines == "deleted":
            _git_bytes(root, "rm", "--cached", "--quiet", "--ignore-unmatch", "--", f)
            (root / f).unlink(missing_ok=True)
            raw = None
        else:
            write_back(root, f, p)
            raw = p
        d = newest
    if d is None:
        return None
    testdiff_person.record_applied(root, red, f, raw, d, task)
    return True, f"{f}: approved by the user (recorded answer of {d.date}, lines {d.lines})"


def _committed(root: Path, f: str, raw: bytes | None) -> bool:
    """`f` has the content of HEAD: the refused change is in a commit, not only in the work tree or the index."""
    head = _git_bytes(root, "show", f"HEAD:{f}")
    return head.returncode == 0 and head.stdout == raw


def refusal_fix(f: str) -> str:
    """#1566: the tail of the escalate line: the command, the file and the fix, so a refusal never stalls a unit."""
    return (f" [command: cplat spec test-diff --defer {f}, a frozen acceptance test without approval; escalate now, "
            f"the person answers it with cplat dispatch answer --question {f}, or with cplat spec test-diff --approve {f} "
            "--reason '<why>' in their own session]")


def _put_back(root: Path, f: str, old: str) -> bool:
    """#1452: a refused file goes back to its last accepted content. The whole file, unlike `split_revert`: the judgement
    and the escalation's question cover the whole change, and a kept part would have no approval."""
    return write_back(root, f, old.encode())


def write_back(root: Path, f: str, data: bytes) -> bool:
    """Write `f` in the work tree and (when tracked) the index, so an unattended run never needs a raw `git checkout -- <file>`
    that its allowlist may refuse."""
    try:
        (root / f).parent.mkdir(parents=True, exist_ok=True)
        (root / f).write_bytes(data)
    except OSError:
        return False
    if _git_bytes(root, "ls-files", "--error-unmatch", "--", f).returncode == 0:
        _git_bytes(root, "add", "--", f)
    return True


# ---------------- putting back one flagged change (#1461) ----------------

def _owners(lines: list[str]) -> list[tuple[str, set[str]] | None]:
    """Per line: (test name, criterion ids of its test) or None outside every test. A test starts at its definition
    line, or at the decorators right above it, and runs to the next test."""
    import spec
    text = "".join(lines)
    starts: list[tuple[int, str]] = []
    for rx in spec._TEST_DEFS:
        for m in rx.finditer(text):
            at = text.count("\n", 0, m.start())
            while at > 0 and lines[at - 1].lstrip().startswith("@"):
                at -= 1
            starts.append((at, m.group(m.lastindex)))
    starts.sort()
    out: list[tuple[str, set[str]] | None] = [None] * len(lines)
    for i, (at, name) in enumerate(starts):
        end = starts[i + 1][0] if i + 1 < len(starts) else len(lines)
        ids = set(spec.AC_ANY.findall("".join(lines[at:end])))
        for n in range(at, end):
            out[n] = (name, ids)
    return out


def _names(owner: tuple[str, set[str]], finding: str, ids: set[str]) -> bool:
    import re
    name, own = owner
    return bool(own & ids) or re.search(rf"(?<!\w){re.escape(name)}(?!\w)", finding) is not None


def split_revert(old: str, new: str, finding: str, answer: str | None, f: str) -> tuple[str | None, list[str], list[str], str]:
    """Take back only the changes of `old` → `new` that `finding` names (a test name, or a criterion id of the test a change
    is in). (result, put back, kept, why) — result None means the whole file goes back, for the reason `why`."""
    import difflib
    import spec
    a, b = old.splitlines(keepends=True), new.splitlines(keepends=True)
    own_a, own_b = _owners(a), _owners(b)
    ids = set(spec.AC_ANY.findall(finding))
    hunks = []
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if tag == "equal":
            continue
        owners = [own_a[n] for n in range(i1, i2)] + [own_b[n] for n in range(j1, j2)]
        where = f"lines {j1 + 1}-{max(j2, j1 + 1)}"
        if None in owners:
            return None, [], [], f"a change outside every test ({where}) cannot be told apart"
        named = {_names(o, finding, ids) for o in owners}
        if len(named) > 1:
            return None, [], [], f"a change ({where}) spans a flagged and an unflagged test"
        label = ", ".join(sorted({o[0] for o in owners})) + f" ({where})"
        hunks.append((i1, i2, j1, j2, named.pop(), label))
    back = [h[5] for h in hunks if h[4]]
    kept = [h[5] for h in hunks if not h[4]]
    if not back:
        return None, [], [], "the finding names no changed test or criterion"
    if not kept:
        return None, back, [], ""
    out, at = [], 0
    for i1, i2, j1, j2, revert, _ in hunks:
        out += b[at:j1] + (a[i1:i2] if revert else b[j1:j2])
        at = j2
    result = "".join(out + b[at:])
    ok, why = judge(old, result, f, answer)
    if not ok:
        return None, [], [], f"the kept changes alone would be refused ({why})"
    return result, back, kept, why
