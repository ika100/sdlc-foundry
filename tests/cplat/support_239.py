"""Spec 239 support (not a test module): a git repo with a frozen acceptance test, a bare `origin`, a fake `gh` on PATH, the run
store and the ledger of deferred approvals under a temporary directory. Nothing reaches GitHub or the network.

The world follows design.md, section Contract: `cplat spec test-diff --defer`, the ledger `<runs state dir>/deferred-tests.json`,
the approvals file and the ship state under the git dir, and `cplat spec deferred`.
"""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

import runs
import runs_built
import spec
from test_spec import make
from waiting import with_prelude

SPEC = "007-price-alerts"
BRANCH = "feature/007-price-alerts"
FILE = "tests/test_alerts.py"
OTHER = "tests/test_hooks.py"
SLUG = "acme/app"
PR_URL = "https://github.com/acme/app/pull/5"
NEW_PR_URL = "https://github.com/acme/app/pull/42"
WHY = "the fixture read the wrong home directory"

OLD = """import pytest


@pytest.fixture
def client():
    return Client()


def test_alert(client):  # AC-007.1
    rule = make_rule("AAPL", 200)
    assert send(client, rule, price=200.01) == {"sent": 1}
    assert client.outbox == ["owner"]


def test_hook():  # AC-007.2
    assert call_hook() == 1
"""
# setup, fixture parameters and how the input is read change; every assertion line stays
KEPT = (OLD.replace("def test_alert(client):", "def test_alert(client, tmp_path):")
        .replace('make_rule("AAPL", 200)', 'make_rule("AAPL", 200, home=tmp_path)'))
# the same, and the two assertion lines of one test swap places (the multiset is the same)
_A = '    assert send(client, rule, price=200.01) == {"sent": 1}\n'
_B = '    assert client.outbox == ["owner"]\n'
KEPT_SWAPPED = KEPT.replace(_A + _B, _B + _A)
# one assertion value changes; the number of assertion statements stays
CHANGED_VALUE = OLD.replace('== {"sent": 1}', '== {"sent": 2}')
KEPT_THEN_VALUE = KEPT.replace('== {"sent": 1}', '== {"sent": 2}')

ANSWER = "yes, apply it as a deferred approval"


def git(cwd, *args, check=True):
    return subprocess.run(["git", *args], cwd=cwd, check=check, capture_output=True, text=True).stdout.strip()


GH_STUB = """#!{py}
import json, os, sys
d = os.environ["FAKE239"]
args = sys.argv[1:]
entry = {{"args": args}}
if "--body-file" in args:
    try:
        entry["body_file_text"] = open(args[args.index("--body-file") + 1]).read()
    except OSError:
        pass
with open(os.path.join(d, "gh.log"), "a") as f:
    f.write(json.dumps(entry) + "\\n")
state = json.load(open(os.path.join(d, "gh.json")))
if args[:2] == ["pr", "list"]:
    print(json.dumps(state["prs"]))
elif args[:2] == ["pr", "create"]:
    print(state["created"])
elif args[:2] == ["pr", "view"]:
    print(json.dumps(state["prs"][0] if state["prs"] else {{}}))
sys.exit(0)
"""


class World:
    """A repo on its feature branch: `red` is the commit of the frozen acceptance tests, `origin` a bare repository."""

    def __init__(self, tmp_path: Path, monkeypatch, capsys):
        self.mp, self.capsys, self.tmp = monkeypatch, capsys, tmp_path
        self.root = tmp_path / "app"
        self.bare = tmp_path / "origin.git"
        self.dir = tmp_path / "fake-gh"
        self.dir.mkdir()
        (tmp_path / "gitconfig").write_text("")
        for var, value in (("GIT_AUTHOR_NAME", "Tester"), ("GIT_AUTHOR_EMAIL", "tester@example.test"),
                           ("GIT_COMMITTER_NAME", "Tester"), ("GIT_COMMITTER_EMAIL", "tester@example.test"),
                           ("GIT_CONFIG_GLOBAL", str(tmp_path / "gitconfig")), ("GIT_CONFIG_NOSYSTEM", "1"),
                           ("CPLAT_RUNS_DIR", str(tmp_path / "runs")), ("FAKE239", str(self.dir))):
            monkeypatch.setenv(var, value)
        monkeypatch.setattr(spec, "repo_shape", lambda root: None)
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(self.bare)], check=True)
        self.root.mkdir()
        git(self.root, "init", "-q", "-b", "main")
        make(self.root, status="building")
        (self.root / "tests").mkdir()
        (self.root / FILE).write_text(OLD)
        (self.root / OTHER).write_text("# AC-007.2\ndef test_other():\n    assert 1\n")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "test(price-alerts): acceptance tests for AC-007.1–AC-007.2")
        self.red = git(self.root, "rev-parse", "HEAD")
        git(self.root, "remote", "add", "origin", f"https://github.com/{SLUG}.git")
        git(self.root, "config", f"url.{self.bare}.insteadOf", f"https://github.com/{SLUG}.git")
        git(self.root, "push", "-q", "-u", "origin", "main")
        git(self.root, "checkout", "-q", "-b", BRANCH)
        git(self.root, "push", "-q", "-u", "origin", BRANCH)
        stub = self.dir / "bin" / "gh"
        stub.parent.mkdir()
        stub.write_text(with_prelude(GH_STUB.format(py=sys.executable)))
        stub.chmod(0o755)
        monkeypatch.setenv("PATH", f"{stub.parent}{os.pathsep}{os.environ['PATH']}")
        self.set_pr("OPEN")
        self.attended()
        self.rid = None

    # ---- who is running
    def unattended(self, how="CPLAT_HEADLESS"):
        self.mp.delenv("CPLAT_HEADLESS", raising=False)
        self.mp.delenv("CPLAT_UNIT", raising=False)
        self.mp.setenv(how, "1" if how == "CPLAT_HEADLESS" else "verification")

    def attended(self):
        self.mp.delenv("CPLAT_HEADLESS", raising=False)
        self.mp.delenv("CPLAT_UNIT", raising=False)

    # ---- the repository
    def write(self, text, file=FILE):
        (self.root / file).write_text(text)

    def commit_push(self, msg="fix(test): the fixture"):
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", msg)
        git(self.root, "push", "-q", "origin", BRANCH)
        return git(self.root, "rev-parse", "HEAD")

    def origin_file(self, ref, file=FILE):
        return git(self.bare, "show", f"{ref}:{file}") + "\n"

    # ---- the run record (a real active run)
    def with_run(self):
        self.rid = runs.start("build", repo=SLUG, spec=SPEC)
        assert self.rid
        self.mp.setattr(runs, "current_run", lambda root: self.rid)
        return self.rid

    def run_items(self, name):
        return (runs_built.find(self.rid) or {}).get(name) or []

    # ---- the ship state (the answer rule reads it)
    def ship_state(self, *, reason=None, cause="decision", answer=ANSWER, question=None, file=FILE):
        reason = reason if reason is not None else f"{file}: frozen acceptance test change refused (assertion lines changed)"
        question = question if question is not None else f"Apply the proposed change to {file}? (suggested: yes)"
        st = {"spec": SPEC, "phase": "build", "merge": True, "branch": BRANCH,
              "resumed_from": {"reason": reason, "cause": cause, "answer": answer,
                               "questions": [{"text": question, "suggested": "yes", "options": []}]}}
        path = self.root / ".git" / "cplat-ship.json"
        path.write_text(json.dumps(st))

    # ---- commands
    def cplat(self, *argv):
        self.capsys.readouterr()
        try:
            rc = spec.main(["--repo", str(self.root), *argv])
        except SystemExit as e:                                           # argparse usage errors end the process with 2
            rc = e.code if isinstance(e.code, int) else 1
        cap = self.capsys.readouterr()
        return rc, cap.out, cap.err

    def defer(self, *files, task="t2", reason=WHY, base=None):
        return self.cplat("test-diff", base or self.red, "--defer", *files, "--task", task, "--reason", reason)

    def test_diff(self, *extra):
        return self.cplat("test-diff", self.red, *extra)

    def deferred(self, *argv):
        return self.cplat("deferred", *argv)

    # ---- the ledger (design.md, Ledger)
    def ledger_path(self) -> Path:
        return runs.state_dir() / "deferred-tests.json"

    def ledger(self) -> list[dict]:
        p = self.ledger_path()
        return json.loads(p.read_text())["entries"] if p.is_file() else []

    def entry(self, file=FILE) -> dict:
        (one,) = [e for e in self.ledger() if e["file"] == file]
        return one

    def approvals(self) -> dict:
        p = self.root / ".git" / "cplat-test-approvals.json"
        return json.loads(p.read_text()) if p.is_file() else {}

    # ---- the fake gh
    def set_pr(self, state, url=PR_URL):
        prs = [] if state is None else [{"url": url, "state": state}]
        (self.dir / "gh.json").write_text(json.dumps({"prs": prs, "created": NEW_PR_URL}))

    def gh_calls(self) -> list[dict]:
        p = self.dir / "gh.log"
        return [json.loads(ln) for ln in p.read_text().splitlines()] if p.is_file() else []

    def gh_comments(self) -> list[str]:
        out = []
        for c in self.gh_calls():
            a = c["args"]
            if a[:2] == ["pr", "comment"]:
                for flag in ("--body", "-b"):
                    if flag in a:
                        out.append(a[a.index(flag) + 1])
                if "--body-file" in a:
                    out.append(c.get("body_file_text", ""))
        return out

    def gh_creates(self) -> list[list[str]]:
        return [c["args"] for c in self.gh_calls() if c["args"][:2] == ["pr", "create"]]


@pytest.fixture()
def world(tmp_path, monkeypatch, capsys):
    return World(tmp_path, monkeypatch, capsys)


def diff_counts(old: str, new: str) -> tuple[int, int]:
    import difflib
    lines = list(difflib.unified_diff(old.splitlines(), new.splitlines(), n=0, lineterm=""))
    body = [ln for ln in lines if not ln.startswith(("+++", "---", "@@"))]
    return sum(ln.startswith("+") for ln in body), sum(ln.startswith("-") for ln in body)


def write_ledger(entries: list[dict]) -> None:
    p = runs.state_dir() / "deferred-tests.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"schema": 1, "entries": entries}))


def ledger_entry(file=FILE, *, status="pending", rule="assertions kept", reason=WHY, task="t2", repo=SLUG, spec_id=SPEC,
                 diff="+2/-2 lines; tests changed: test_alert; assertion lines changed: 0", **extra) -> dict:
    return {"repo": repo, "spec": spec_id, "branch": BRANCH, "run_id": "r1", "file": file, "task": task, "rule": rule,
            "reason": reason, "answer": "" if rule == "assertions kept" else ANSWER, "diff": diff, "red": "a" * 40,
            "sha256": "b" * 64, "before_blob": "c" * 40, "previous_approval": None, "status": status,
            "at": "2026-12-09T10:00:00+00:00", "settled_at": None, "settle_reason": None, "settle_ref": None, **extra}
