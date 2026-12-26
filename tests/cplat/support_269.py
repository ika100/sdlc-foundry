"""Spec 269 support (not a test module): the world of spec 239 (a git repo on its feature branch with a frozen acceptance test, a bare
`origin`, a fake `gh`, the run store under a temporary directory) plus what the corrections need: other approved specs on `main`,
independent review verdicts, `--correct`, and the ledger `<runs state dir>/spec-corrections.json`.

Contract: design.md of spec 269, section Contract. Nothing here reaches GitHub or the network.
"""
import json
import re

import runs
import spec
from support_239 import BRANCH, FILE, KEPT, OLD, SLUG, SPEC, WHY, World, git, world  # noqa: F401  (fixture)
from test_spec import SPEC as SPEC_TEMPLATE

OTHER_SPEC = "008-older-rules"
NEWER_SPEC = "009-newer-rules"
REASON = "the design says three decimals, the test expected two"
FINDING = "AC-007.1: the test contradicts design.md, the rounding is to cents"
CRITERION_OLD = "- **AC-008.1** Given a rule, when the price crosses it, then an email is sent."
CRITERION_NEW = "- **AC-008.1** Given a rule, when the price crosses it, then an SMS is sent."
CHANGED_VALUE_TEST = OLD.replace('== {"sent": 1}', '== {"sent": 2}')

CORRECTED = CHANGED_VALUE_TEST


def other_spec_text(number: int, status: str = "approved", extra: str = "") -> str:
    text = SPEC_TEMPLATE.format(status=status, questions="None.")
    text = (text.replace("007-price-alerts", {8: OTHER_SPEC, 9: NEWER_SPEC}[number]).replace("AC-007", f"AC-00{number}")
            .replace("# 007", f"# 00{number}"))
    return text.replace("## Non-goals", f"{extra}\n## Non-goals") if extra else text


def main_moves(world, files: dict[str, str], msg="a change on main", *, delete=(), rename=()):
    """A commit on `main` (pushed), then back on the feature branch with `main` merged in (fast-forward)."""
    r = world.root
    edited = {name: (r / name).read_text() for name in git(r, "diff", "--name-only").split()}      # an uncommitted test change stays
    if edited:
        git(r, "checkout", "-q", "--", *edited)
    git(r, "checkout", "-q", "main")
    for old, new in rename:
        (r / new).parent.mkdir(parents=True, exist_ok=True)
        git(r, "mv", old, new)
    for name, text in files.items():
        (r / name).parent.mkdir(parents=True, exist_ok=True)
        (r / name).write_text(text)
    for name in delete:
        git(r, "rm", "-q", name)
    git(r, "add", "-A")
    git(r, "commit", "-qm", msg)
    git(r, "push", "-q", "origin", "main")
    git(r, "checkout", "-q", BRANCH)
    git(r, "merge", "-q", "--no-edit", "main")
    git(r, "push", "-q", "origin", BRANCH)
    for name, text in edited.items():
        (r / name).write_text(text)


def add_main_specs(world, *numbers: int, replaces: bool = False):
    """Specs 008 (and 009) approved on `main`; 009 names `(replaces AC-008.1)` when `replaces`."""
    files = {}
    for n in numbers:
        extra = ""
        if n == 9 and replaces:
            extra = "- **AC-009.9** Given a rule, when it is read, then it is rounded. (replaces AC-008.1)\n"
        sid = {8: OTHER_SPEC, 9: NEWER_SPEC}[n]
        text = other_spec_text(n)
        if extra:
            text = text.replace("- ~~**AC-009.3**~~", extra + "- ~~**AC-009.3**~~")
        files[f"docs/specs/{sid}/spec.md"] = text
    main_moves(world, files, "docs: specs approved on main")


def edit_spec(world, sid: str, old: str, new: str, msg="fix: the criterion is untrue now"):
    p = world.root / "docs" / "specs" / sid / "spec.md"
    p.write_text(p.read_text().replace(old, new))
    git(world.root, "add", "-A")
    git(world.root, "commit", "-qm", msg)


def review(world, verdict="wrong", kind="design", *, file=FILE, by="reviewer", finding=FINDING, task="t2", spec_id=SPEC):
    argv = ["corrections", "review", spec_id, file, "--verdict", verdict, "--finding", finding, "--by", by, "--task", task]
    if kind:
        argv += ["--kind", kind]
    return world.cplat(*argv)


def correct(world, file=FILE, *, kind="design", reason=REASON, task="t2", follows=None, base=None):
    argv = ["test-diff", base or world.red, "--correct", file, "--kind", kind, "--reason", reason]
    if task:
        argv += ["--task", task]
    if follows:
        argv += ["--follows", follows]
    return world.cplat(*argv)


def corrected_world(world, text=CORRECTED, *, kind="design", with_run=False, commit=True):
    """A frozen test the reviewer found wrong, corrected by the tester, recorded (unattended); then the person is present."""
    world.unattended()
    if with_run:
        world.with_run()
    assert review(world, "wrong", kind)[0] == 0
    world.write(text)
    if commit:
        world.commit_push("test(007): correct the expected value")
    rc, out, err = correct(world, kind=kind)
    assert rc == 0, out + err
    world.attended()
    return world


def ledger_file():
    return runs.state_dir() / "spec-corrections.json"


def ledger() -> list[dict]:
    p = ledger_file()
    return json.loads(p.read_text())["entries"] if p.is_file() else []


def write_ledger(entries: list[dict]) -> None:
    p = ledger_file()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"schema": 1, "entries": entries}))


def entry(cid="C1", *, status="pending", repo=SLUG, spec_id=SPEC, file=FILE, kind="design", task="t2", reason=REASON, **extra) -> dict:
    return {"id": cid, "repo": repo, "spec": spec_id, "target": "test", "target_spec": None, "file": file, "kind": kind,
            "old": ['assert send(client, rule, price=200.01) == {"sent": 1}'],
            "new": ['assert send(client, rule, price=200.01) == {"sent": 2}'], "old_lines": {}, "reason": reason, "follows": None,
            "finding": FINDING, "task": task, "red": "a" * 40, "sha256": "b" * 64, "before_blob": "c" * 40, "previous_approval": None,
            "run_id": "r1", "branch": BRANCH, "worktree": "/nonexistent", "status": status, "at": "2026-12-23T10:00:00+00:00",
            "settled_at": None, "settle_reason": None, **extra}


def plan_tasks(world) -> dict:
    d = world.root / "docs" / "specs" / SPEC
    (meta, _body) = spec.read(d).plan
    return {t["id"]: t for t in meta["tasks"]}


def subjects(world, n=5) -> list[str]:
    return git(world.root, "log", f"-{n}", "--format=%s").splitlines()


def changelog(world, sid=SPEC) -> str:
    text = (world.root / "docs" / "specs" / sid / "spec.md").read_text()
    return text.split("## Changelog", 1)[1]


APPROVED_LINE = re.compile(r"- \d{4}-\d{2}-\d{2} approved: AC-008\.1 follow {follows} \(spec {built}\)")
