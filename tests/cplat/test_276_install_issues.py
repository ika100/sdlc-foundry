"""Spec 276: scripts/template_install_issues.py turns the result files of the install jobs into issues and comments (AC-276.3).

Nothing reaches GitHub: the tracker is an in-memory fake with the methods of `autoissue.GhTracker`.
"""

import importlib.util
import json
import runpy
import sys
from pathlib import Path

import pytest

import autoissue

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "template_install_issues.py"
REPO = "ika100/sdlc-foundry"
TODAY = "2026-12-30"
EARLIER = "2026-12-20T02:41:00Z"
RUN = "https://github.com/ika100/sdlc-foundry/actions/runs/77"


@pytest.fixture()
def issues():
    class Lazy:
        def __getattr__(self, name):
            assert SCRIPT.is_file(), "scripts/template_install_issues.py does not exist"
            spec = importlib.util.spec_from_file_location("template_install_issues", SCRIPT)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            return getattr(mod, name)

    return Lazy()


def sig(name: str) -> str:
    return autoissue.signature("install", name)


def body(name: str, templates: dict[str, str]) -> str:
    lines = [f"- {t}: {stage}" for t, stage in templates.items()]
    return "\n".join(["## Package", f"- package: `{name}`", "", "## Templates", *lines, "", "## Run", f"- {RUN}", "", f"Signature: {sig(name)}"])


def result(template: str, bad: dict[str, str] | None = None, good=("python", "uv"), mode="fresh") -> dict:
    pkgs = [{"name": n, "entry": f"{n}@1", "ok": True, "stage": "", "attempts": 1, "error": ""} for n in good]
    for n, stage in (bad or {}).items():
        pkgs.append({"name": n, "entry": f"{n}@2.10.1", "ok": False, "stage": stage, "attempts": 1, "error": f"error: {n} broke\nlast {n} line"})
    return {"template": template, "mode": mode, "ok": not bad, "packages": pkgs, "run_url": RUN}


class Tracker:
    """An in-memory GitHub with the surface of `autoissue.GhTracker`."""

    def __init__(self):
        self.issues: list[autoissue.Issue] = []
        self.cmts: dict[int, list[str]] = {}
        self.created: list[tuple] = []
        self.edits: list[tuple] = []
        self.error: Exception | None = None

    def add(self, name, templates, *, created=EARLIER, state="open", comments=(), labels=("bug", "triage", "auto-filed")):
        n = len(self.issues) + 1
        self.issues.append(autoissue.Issue(number=n, url=f"https://github.com/{REPO}/issues/{n}", state=state, labels=list(labels),
                                           created_at=created, closed_at=None, body=body(name, templates), title=f"[auto] {name}"))
        self.cmts[n] = list(comments)
        return n

    def _enter(self):
        if self.error:
            raise self.error

    def find(self, repo, signature, timeout):
        self._enter()
        return [i for i in self.issues if i.state == "open" and f"Signature: {signature}" in i.body]

    def open_issues(self, repo, labels, timeout):
        self._enter()
        return [i for i in self.issues if i.state == "open" and all(lb in i.labels for lb in labels)]

    def comments(self, repo, number, timeout):
        self._enter()
        return list(self.cmts.get(number, []))

    def create(self, repo, title, text, labels, timeout):
        self._enter()
        n = self.add("?", {}, created=f"{TODAY}T02:41:00Z", labels=labels)
        self.issues[-1].body, self.issues[-1].title = text, title
        self.created.append((repo, title, text, list(labels)))
        return f"https://github.com/{repo}/issues/{n}"

    def comment(self, repo, number, text, timeout):
        self._enter()
        self.cmts.setdefault(number, []).append(text)
        return f"https://github.com/{repo}/issues/{number}#c"

    def edit(self, repo, number, title, text, timeout):
        self._enter()
        self.edits.append((number, title, text))
        next(i for i in self.issues if i.number == number).body = text

    def close(self, *a, **k):
        raise AssertionError("a person closes the issue")

    def reds(self, n):
        return [c for c in self.cmts.get(n, []) if c.startswith(f"**Still red on {TODAY}**")]

    def greens(self, n):
        return [c for c in self.cmts.get(n, []) if c.startswith(f"**Installs again on {TODAY}**")]


def test_kind_install_is_known_to_autoissue():  # AC-276.3
    assert "install" in autoissue.KINDS
    assert autoissue.KIND_LABELS["install"] == ["bug"]
    s = autoissue.signature("install", "pip-audit")
    assert s.startswith("install:") and autoissue.SIGNATURE_LINE.search(f"Signature: {s}")
    draft = autoissue.Draft(kind="install", signature=s, reason="r", command="c", phase="p")
    assert draft.label_list() == ["triage", "auto-filed", "bug"]


def test_a_red_package_without_an_issue_gets_one(issues):  # AC-276.3
    tr = Tracker()
    issues.report([result("service-python", {"pip-audit": "install"})], tr, REPO, TODAY)
    assert len(tr.created) == 1
    repo, title, text, labels = tr.created[0]
    assert repo == REPO and title == "[auto] template install: pip-audit does not install"
    assert set(labels) == {"bug", "triage", "auto-filed"}
    assert f"Signature: {sig('pip-audit')}" in text.splitlines()
    assert "- service-python: install" in text.splitlines()
    assert "pip-audit@2.10.1" in text and RUN in text and "last pip-audit line" in text


def test_one_issue_per_package_lists_every_template_it_breaks(issues):  # AC-276.3
    tr = Tracker()
    issues.report([result("service-python", {"pip-audit": "install"}), result("library-python", {"pip-audit": "install"}),
                   result("service-go", {}, good=("go",))], tr, REPO, TODAY)
    assert len(tr.created) == 1
    lines = tr.created[0][2].splitlines()
    assert "- service-python: install" in lines and "- library-python: install" in lines
    assert not any("service-go" in ln for ln in lines)


def test_two_red_packages_get_two_issues(issues):  # AC-276.3
    tr = Tracker()
    issues.report([result("service-python", {"pip-audit": "install", "ruff": "probe"})], tr, REPO, TODAY)
    assert sorted(c[1] for c in tr.created) == ["[auto] template install: pip-audit does not install",
                                                  "[auto] template install: ruff does not install"]


def test_a_second_run_the_same_day_does_not_file_again(issues):  # AC-276.3
    tr = Tracker()
    res = [result("service-python", {"pip-audit": "install"})]
    issues.report(res, tr, REPO, TODAY)
    issues.report(res, tr, REPO, TODAY)
    assert len(tr.created) == 1 and tr.cmts[1] == []


def test_a_later_red_run_comments_on_the_open_issue_once_a_day(issues):  # AC-276.3
    tr = Tracker()
    n = tr.add("pip-audit", {"service-python": "install"})
    res = [result("service-python", {"pip-audit": "install"})]
    issues.report(res, tr, REPO, TODAY)
    issues.report(res, tr, REPO, TODAY)
    assert tr.created == [] and len(tr.reds(n)) == 1
    assert "service-python" in tr.reds(n)[0] and RUN in tr.reds(n)[0]


def test_a_red_run_comments_again_on_the_next_day(issues):  # AC-276.3
    tr = Tracker()
    n = tr.add("pip-audit", {"service-python": "install"}, comments=["**Still red on 2026-12-29**"])
    issues.report([result("service-python", {"pip-audit": "install"})], tr, REPO, TODAY)
    assert len(tr.reds(n)) == 1


def test_an_issue_filed_today_gets_no_comment(issues):  # AC-276.3
    tr = Tracker()
    n = tr.add("pip-audit", {"service-python": "install"}, created=f"{TODAY}T02:41:00Z")
    issues.report([result("service-python", {"pip-audit": "install"})], tr, REPO, TODAY)
    assert tr.cmts[n] == []


def test_the_template_list_follows_the_red_templates_of_today(issues):  # AC-276.3
    tr = Tracker()
    n = tr.add("pip-audit", {"service-python": "install"})
    issues.report([result("service-python", {"pip-audit": "install"}), result("library-python", {"pip-audit": "install"})], tr, REPO, TODAY)
    assert tr.edits and tr.edits[-1][0] == n
    lines = tr.issues[n - 1].body.splitlines()
    assert "- library-python: install" in lines and "- service-python: install" in lines
    assert f"Signature: {sig('pip-audit')}" in lines


def test_the_first_green_run_says_it_installs_again(issues):  # AC-276.3
    tr = Tracker()
    n = tr.add("pip-audit", {"service-python": "install"}, comments=["**Still red on 2026-12-29**"])
    res = [result("service-python", {}, good=("python", "pip-audit"))]
    issues.report(res, tr, REPO, TODAY)
    issues.report(res, tr, REPO, TODAY)
    assert len(tr.greens(n)) == 1 and RUN in tr.greens(n)[0]
    assert tr.issues[n - 1].state == "open"


def test_a_missing_result_proves_nothing(issues):  # AC-276.3
    tr = Tracker()
    n = tr.add("pip-audit", {"service-python": "install"})
    issues.report([result("library-python", {}, good=("python",))], tr, REPO, TODAY)
    assert tr.greens(n) == []


def test_a_red_run_after_a_green_comment_comments_red_again(issues):  # AC-276.3
    tr = Tracker()
    n = tr.add("pip-audit", {"service-python": "install"}, comments=["**Still red on 2026-12-28**", "**Installs again on 2026-12-29**"])
    issues.report([result("service-python", {"pip-audit": "install"})], tr, REPO, TODAY)
    assert len(tr.reds(n)) == 1


def test_a_red_package_never_gets_a_green_comment(issues):  # AC-276.3
    tr = Tracker()
    n = tr.add("pip-audit", {"service-python": "install"})
    issues.report([result("service-python", {"pip-audit": "install"})], tr, REPO, TODAY)
    assert tr.greens(n) == []


def run_cli(monkeypatch, capsys, results: Path, tracker_class):
    assert SCRIPT.is_file(), "scripts/template_install_issues.py does not exist"
    for mod in [m for m in list(sys.modules.values()) if getattr(m, "__name__", "").split(".")[-1] == "autoissue" and hasattr(m, "GhTracker")]:
        monkeypatch.setattr(mod, "GhTracker", tracker_class)   # before runpy: `from autoissue import GhTracker` then gets the fake too
    monkeypatch.setattr(sys, "argv", ["template_install_issues.py", "--results", str(results), "--today", TODAY])
    try:
        runpy.run_path(str(SCRIPT), run_name="__main__")
        code = 0
    except SystemExit as exc:
        code = exc.code if isinstance(exc.code, int) else (0 if exc.code is None else 1)
    return code, capsys.readouterr().out


def test_the_cli_reads_result_files_recursively_and_prints_the_actions(tmp_path, monkeypatch, capsys):  # AC-276.3
    sub = tmp_path / "install-service-python"
    sub.mkdir()
    (sub / "result.json").write_text(json.dumps(result("service-python", {"pip-audit": "install"})))
    made = Tracker()
    code, out = run_cli(monkeypatch, capsys, tmp_path, lambda *a, **k: made)
    assert code == 0 and len(made.created) == 1 and out.strip()


def test_the_cli_exits_1_on_a_github_error(tmp_path, monkeypatch, capsys):  # AC-276.3
    (tmp_path / "result.json").write_text(json.dumps(result("service-python", {"pip-audit": "install"})))
    broken = Tracker()
    broken.error = autoissue.TrackerError("GitHub refused: nope")
    code, _ = run_cli(monkeypatch, capsys, tmp_path, lambda *a, **k: broken)
    assert code == 1
