"""Every CI workflow re-checks a pull request when its title is edited (otherwise a fixed title can never turn green)."""
import re
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS = [ROOT / ".github/workflows/ci.yml", *sorted(ROOT.glob("templates/*/.github/workflows/ci.yml"))]


def render(path: Path) -> dict:
    """Template workflows are Jinja files: undo the escapes for the GitHub expressions, drop other Jinja statements."""
    text = path.read_text()
    text = text.replace("{{ '{{' }}", "${{").replace("{{ '}}' }}", "}}")
    text = re.sub(r"\{%-?.*?-?%\}", "", text)
    text = re.sub(r"(?<!\$)\{\{.*?\}\}", "x", text)   # {{ var }} but not ${{ github expression }}
    return yaml.safe_load(text)


@pytest.mark.parametrize("path", WORKFLOWS, ids=lambda p: str(p.relative_to(ROOT)))
def test_title_edits_trigger_the_title_check_without_cancelling_the_build(path):
    wf = render(path)
    on = wf.get("on", wf.get(True))
    assert "edited" in on["pull_request"]["types"], "pr-title would never re-run after a title fix"
    group = wf["concurrency"]["group"]
    assert "github.event.action" in group and "edited" in group, "an edit would cancel the running build"
    assert "pr-title" in wf["jobs"]


META = ("edited", "labeled", "unlabeled")


def _ev(expr: str, ctx):
    """The few GitHub expression forms the platform CI uses (contains/fromJSON/format, status functions, ==, !=, !, &&
    and ||, without parentheses); `ctx` maps a context name (github.event.action, needs.changes.outputs.code) to its value."""
    import json
    expr = expr.strip()
    if expr.startswith("${{") and expr.endswith("}}"):
        expr = expr[3:-2].strip()
    for op in (" || ", " && "):
        if op in expr:
            left, right = expr.split(op, 1)
            lv = _ev(left, ctx)
            return (lv or _ev(right, ctx)) if op == " || " else (_ev(right, ctx) if lv else lv)
    if expr.startswith("!"):
        return not _ev(expr[1:], ctx)
    if expr in ("always()", "success()"):
        return True
    if expr in ("cancelled()", "failure()"):
        return False
    if m := re.fullmatch(r"contains\(fromJSON\('(.*)'\), (\S+)\)", expr):
        return _ev(m[2], ctx) in json.loads(m[1])
    if m := re.fullmatch(r"format\('(.*?)', (\S+(?:, \S+)*)\)", expr):
        out = m[1]
        for i, arg in enumerate(m[2].split(", ")):
            out = out.replace(f"{{{i}}}", str(_ev(arg, ctx)))
        return out
    if m := re.fullmatch(r"(\S+) (==|!=) '(.*)'", expr):
        return (_ev(m[1], ctx) == m[3]) == (m[2] == "==")
    if m := re.fullmatch(r"'(.*)'", expr):
        return m[1]
    return ctx(expr) if callable(ctx) else ctx[expr]


def _pr_ctx(action: str | None) -> dict:
    if action is None:
        return {"github.event_name": "push", "github.event.action": None, "github.event.pull_request.number": "",
                "github.event.pull_request.title": "", "github.event.head_commit.message": "fix(ci): a commit",
                "github.event.pull_request.head.sha": "", "github.ref": "refs/heads/main", "github.actor": "someone"}
    return {"github.event_name": "pull_request", "github.event.action": action, "github.actor": "someone",
            "github.event.pull_request.number": "7", "github.event.pull_request.head.sha": "abc", "github.ref": "refs/pull/7/merge",
            "github.event.pull_request.title": "fix(ci): a title"}


def _concurrency(action: str) -> tuple[str, bool]:
    """The platform CI's concurrency group and cancel-in-progress for one pull_request action."""
    wf = render(ROOT / ".github/workflows/ci.yml")
    ctx = _pr_ctx(action)

    def sub(text):
        return re.sub(r"\$\{\{(.*?)\}\}", lambda m: str(_ev(m[1], ctx)), text)

    cancel = sub(wf["concurrency"]["cancel-in-progress"])
    return sub(wf["concurrency"]["group"]), cancel == "True"


def _jobs_run(action: str | None) -> dict[str, bool]:
    """Job → whether it runs in the platform CI for one pull_request action (None: a push to main), as GitHub decides
    it: a job whose needs were skipped is skipped unless its `if` calls a status function; every `changes` output is
    true when that job ran (a push, or a PR that touches everything)."""
    jobs = render(ROOT / ".github/workflows/ci.yml")["jobs"]
    base, ran = _pr_ctx(action), {}

    def runs(name: str) -> bool:
        if name not in ran:
            needs = jobs[name].get("needs", [])
            needs = [needs] if isinstance(needs, str) else needs
            done = {n: runs(n) for n in needs}
            cond = str(jobs[name].get("if", "")).strip()
            status_fn = any(f in cond for f in ("always()", "cancelled()", "failure()", "success()"))

            def ctx(key: str):
                if m := re.fullmatch(r"needs\.(\S+?)\.outputs\.\S+", key):
                    return "true" if done.get(m[1]) else ""
                return base[key]
            ran[name] = (status_fn or all(done.values())) and (not cond or bool(_ev(cond, ctx)))
        return ran[name]
    return {name: runs(name) for name in jobs}


def test_a_label_or_title_change_never_cancels_the_build_of_its_commit():
    """#1455: opening a PR with `no-spec` fires opened + labeled; the label run must not cancel the first run, yet
    spec-required still re-runs on label changes and a newer push still cancels the older run."""
    wf = render(ROOT / ".github/workflows/ci.yml")
    assert set(META) <= set(wf.get("on", wf.get(True))["pull_request"]["types"])
    push_group, push_cancels = _concurrency("synchronize")
    assert push_cancels and _concurrency("opened")[0] == push_group == _concurrency("reopened")[0]
    for action in META:
        group, _ = _concurrency(action)
        assert group != push_group and "abc" in group, action


def test_a_newer_meta_run_supersedes_the_older_one_of_its_commit():
    """#1482: two quick edits queued the second meta run behind the first, whose ci-success waited for it: a newer meta
    run cancels the older one in the commit's meta group instead (pr wait counts the newest run that was not cancelled)."""
    groups = {_concurrency(a)[0] for a in META}
    assert len(groups) == 1
    assert all(_concurrency(a)[1] for a in META)


def _run_name(action: str | None) -> str:
    wf = render(ROOT / ".github/workflows/ci.yml")
    return str(_ev(wf["run-name"], _pr_ctx(action)))


@pytest.mark.parametrize("action", [*META, "opened", "synchronize", "reopened", None])
def test_the_meta_success_script_tells_a_meta_run_by_its_name(action):
    """#1482: a queued run lists no jobs yet; its name, set when it is queued, says whether it is a meta run."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("cms", ROOT / "scripts/ci-meta-success.py")
    cms = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cms)
    name = _run_name(action)
    assert name and cms.named_meta({"display_title": name}) == (action in META), name


LABEL_JOBS = {"spec-required", "pr-title", "docs-required", "ci-success"}


@pytest.mark.parametrize("action", META)
def test_a_label_or_title_change_runs_only_the_checks_that_read_them(action):
    """#1469: the full run of the commit already built it; a meta run re-checks the title, body and labels only."""
    assert {j for j, r in _jobs_run(action).items() if r} == LABEL_JOBS


@pytest.mark.parametrize("action", ["opened", "synchronize", "reopened", None])
def test_a_push_runs_the_build(action):
    run = _jobs_run(action)
    heavy = {"changes", "validate-shapes", "release-check", "platform-tests", "smoke-test-service-java", "site"}
    assert heavy <= {j for j, r in run.items() if r}
    assert run["dco"] == (action is not None) and run["ci-success"]


@pytest.mark.parametrize("action", [*META, "opened", "synchronize", None])
def test_only_a_meta_run_s_ci_success_waits_for_the_full_run(action):
    """The meta ci-success reads the full run's jobs; a full run's ci-success judges its own needs only."""
    steps = render(ROOT / ".github/workflows/ci.yml")["jobs"]["ci-success"]["steps"]
    waits = [s for s in steps if "ci-meta-success.py" in str(s.get("run", ""))]
    assert len(waits) == 1
    assert bool(_ev(waits[0]["if"], _pr_ctx(action))) == (action in META)
    assert "actions" in render(ROOT / ".github/workflows/ci.yml")["jobs"]["ci-success"]["permissions"]


# ---------------- spec 055: one pin per action across the platform and the templates ----------------

import subprocess as _sp
import sys as _sys
from pathlib import Path as _Path

_ROOT = _Path(__file__).resolve().parents[2]


def _check(*paths):
    return _sp.run([_sys.executable, str(_ROOT / "scripts" / "pin-actions.py"), "--check", *map(str, paths)], capture_output=True, text=True, cwd=_ROOT)


def test_platform_and_templates_pin_each_action_to_one_commit():
    """AC-055.1"""
    out = _check()
    assert out.returncode == 0, out.stderr


def test_two_commits_for_one_action_fail_the_check(tmp_path):
    """AC-055.1"""
    for i, sha in enumerate(("a" * 40, "b" * 40)):
        wf = tmp_path / f"r{i}" / ".github" / "workflows"
        wf.mkdir(parents=True)
        (wf / "ci.yml").write_text(f"permissions: {{}}\njobs:\n  x:\n    steps:\n      - uses: actions/checkout@{sha} # v{i}\n")
    out = _check(tmp_path)
    assert out.returncode == 1 and "actions/checkout is pinned to 2 different commits" in out.stderr


def test_dependabot_updates_the_template_actions_with_the_platform():
    """AC-055.2: one grouped github-actions update covers / and every template, so pins move together."""
    import yaml as _yaml
    cfg = _yaml.safe_load((_ROOT / ".github" / "dependabot.yml").read_text())
    gha = [u for u in cfg["updates"] if u["package-ecosystem"] == "github-actions"]
    assert len(gha) == 1
    dirs = set(gha[0].get("directories") or [gha[0].get("directory")])
    assert "/" in dirs and {f"/templates/{t.name}" for t in (_ROOT / "templates").iterdir() if (t / ".github" / "workflows").is_dir()} <= dirs


def test_the_fix_moves_template_pins_to_the_platform_pins(tmp_path):
    """Dependabot bumps only /.github/workflows; `pin-actions.py` (the fix the check names) aligns the templates."""
    new, old = "a" * 40, "b" * 40
    (tmp_path / ".github" / "workflows").mkdir(parents=True)
    (tmp_path / ".github" / "workflows" / "ci.yml").write_text(f"permissions: {{}}\njobs:\n  x:\n    steps:\n      - uses: actions/checkout@{new} # v7.0.1\n")
    tpl = tmp_path / "templates" / "t" / ".github" / "workflows" / "ci.yml"
    tpl.parent.mkdir(parents=True)
    tpl.write_text(f"permissions: {{}}\njobs:\n  x:\n    steps:\n      - uses: actions/checkout@{old} # v4\n        with: {{fetch-depth: 0}}\n")
    script = str(_ROOT / "scripts" / "pin-actions.py")
    out = _sp.run([_sys.executable, script], capture_output=True, text=True, cwd=tmp_path)
    assert out.returncode == 0, out.stderr
    assert "aligned 1 reference(s)" in out.stdout
    assert f"      - uses: actions/checkout@{new} # v7.0.1\n        with: {{fetch-depth: 0}}\n" in tpl.read_text()
    check = _sp.run([_sys.executable, script, "--check"], capture_output=True, text=True, cwd=tmp_path)
    assert check.returncode == 0, check.stderr
