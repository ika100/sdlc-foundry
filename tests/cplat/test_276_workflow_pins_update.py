"""Spec 276: the template-install workflow, the weekly lock refresh (bump_template_pins.refresh_locks) and the lock guard of /platform:update."""

import ast
import inspect
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

import update

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import bump_template_pins as b  # noqa: E402

WORKFLOW = ROOT / ".github" / "workflows" / "template-install.yml"
BUMP_WORKFLOW = ROOT / ".github" / "workflows" / "bump-template-pins.yml"


def workflow() -> dict:
    assert WORKFLOW.is_file(), ".github/workflows/template-install.yml does not exist"
    return yaml.safe_load(WORKFLOW.read_text())


def triggers(wf: dict) -> dict:
    return wf.get("on", wf.get(True)) or {}


def uses(job: dict, action: str) -> list[dict]:
    return [s for s in job["steps"] if str(s.get("uses", "")).startswith(action)]


# ---------------- workflow (AC-276.1, AC-276.3, AC-276.4, AC-276.7) ----------------


def test_workflow_runs_daily_by_hand_and_on_pull_requests():  # AC-276.1
    on = triggers(workflow())
    assert on["schedule"] == [{"cron": "41 2 * * *"}]
    assert "workflow_dispatch" in on and "pull_request" in on
    assert "paths" not in (on["pull_request"] or {})


def test_workflow_reads_only_and_cancels_only_pull_request_runs():  # AC-276.1
    wf = workflow()
    assert wf["permissions"] == {"contents": "read"}
    assert "cancel-in-progress" in json.dumps(wf["concurrency"]) and "pull_request" in json.dumps(wf["concurrency"])


def test_workflow_decide_job_selects_with_the_script():  # AC-276.4
    decide = workflow()["jobs"]["decide"]
    assert any(str((s.get("with") or {}).get("fetch-depth")) == "0" for s in decide["steps"])
    runs = "\n".join(str(s.get("run", "")) for s in decide["steps"])
    assert "template-install.py select" in runs and "GITHUB_OUTPUT" in runs


def string_values(node):
    """Every string key and value of a parsed YAML document (comments are gone after parsing)."""
    if isinstance(node, dict):
        for k, v in node.items():
            yield from string_values(k)
            yield from string_values(v)
    elif isinstance(node, list):
        for v in node:
            yield from string_values(v)
    elif isinstance(node, str):
        yield node


def test_workflow_names_no_template_so_a_new_one_needs_no_change():  # AC-276.4
    templates = [s["template"] for s in yaml.safe_load((ROOT / "shapes.yml").read_text())["shapes"] if s.get("template")]
    values = list(string_values(workflow()))
    named = [t for t in templates if any(re.search(rf"(?<![\w-]){re.escape(t)}(?![\w-])", v) for v in values)]
    assert named == []


def test_workflow_install_job_is_one_matrix_job_per_template():  # AC-276.1
    job = workflow()["jobs"]["install"]
    assert job["name"] == "install ${{ matrix.template }}"
    assert job["needs"] in ("decide", ["decide"])
    assert "any" in job["if"] and "true" in job["if"]
    assert job["strategy"]["fail-fast"] is False
    assert "fromJSON(needs.decide.outputs.templates)" in str(job["strategy"]["matrix"]["template"])
    assert job["timeout-minutes"] == 60
    assert job["runs-on"] == "ubuntu-latest"


def test_workflow_installs_without_any_cache():  # AC-276.1
    wf = workflow()
    assert "actions/cache" not in WORKFLOW.read_text()
    action = uses(wf["jobs"]["install"], "jetify-com/devbox-install-action")
    assert len(action) == 1
    assert str(action[0]["with"]["enable-cache"]).lower() == "false"
    assert action[0]["with"]["project-path"]


def test_workflow_runs_check_in_the_mode_select_chose_and_uploads_the_result():  # AC-276.2
    steps = workflow()["jobs"]["install"]["steps"]
    runs = "\n".join(str(s.get("run", "")) for s in steps)
    assert "template-install.py check" in runs and "--template ${{ matrix.template }}" in runs and "--mode" in runs and "--out" in runs
    up = uses(workflow()["jobs"]["install"], "actions/upload-artifact")
    assert len(up) == 1 and up[0]["with"]["name"] == "install-${{ matrix.template }}" and "always()" in str(up[0]["if"])


def test_workflow_report_job_files_only_on_schedule_and_dispatch():  # AC-276.3
    job = workflow()["jobs"]["report"]
    assert job["needs"] in ("install", ["install"]) or set(job["needs"]) >= {"install"}
    cond = job["if"]
    assert "always()" in cond and "pull_request" in cond and "any" in cond
    assert job["permissions"]["issues"] == "write"
    assert uses(job, "actions/download-artifact")
    text = yaml.safe_dump(job)
    assert "template_install_issues.py" in text and "github.token" in text


def test_the_weekly_pin_update_has_devbox_for_the_lock_refresh():  # AC-276.7
    assert "devbox" in BUMP_WORKFLOW.read_text().lower().replace("bump_template_pins", "")
    assert "devbox-install-action" in BUMP_WORKFLOW.read_text()


# ---------------- refresh_locks (AC-276.7) ----------------


def lock(version="1.0", modified="t1"):
    return json.dumps({"lockfile_version": "1", "packages": {"uv@latest": {"version": version, "last_modified": modified,
                                                                          "resolved": "github:NixOS/nixpkgs/" + "a" * 40 + "#uv"}}})


@pytest.fixture()
def templates(tmp_path, monkeypatch):
    root = tmp_path / "templates"
    t = root / "alpha"
    t.mkdir(parents=True)
    (t / "devbox.json").write_text(json.dumps({"packages": ["uv@latest"]}))
    (t / "devbox.lock").write_text(lock())
    monkeypatch.setattr(b, "render", lambda template_dir, dest, copier: shutil.copytree(template_dir, dest, dirs_exist_ok=True))
    return root


def fake_devbox(new_lock: str | None, seen: list, code=0, err=""):
    def run(cmd, cwd=None, **kw):
        seen.append((list(cmd), (Path(cwd) / "devbox.lock").exists()))
        if code == 0:
            (Path(cwd) / "devbox.lock").write_text(new_lock)
        return subprocess.CompletedProcess(cmd, code, "", err)

    return run


def test_refresh_locks_regenerates_the_lock_from_scratch(templates):  # AC-276.7
    seen: list = []
    changes, notes = b.refresh_locks(templates, ["copier"], run=fake_devbox(lock(version="2.0"), seen))
    assert seen == [(["devbox", "install"], False)]                 # the rendered lock was deleted before the install
    assert (templates / "alpha" / "devbox.lock").read_text() == lock(version="2.0")
    assert len(changes) == 1 and "alpha" in changes[0] and notes == []


def test_refresh_locks_leaves_a_lock_whose_packages_did_not_change(templates):  # AC-276.7
    only_outside_packages = json.dumps({**json.loads(lock()), "generated_by": "a newer devbox"})   # `packages` is identical
    changes, notes = b.refresh_locks(templates, ["copier"], run=fake_devbox(only_outside_packages, []))
    assert changes == [] and notes == []
    assert (templates / "alpha" / "devbox.lock").read_text() == lock()


def test_refresh_locks_keeps_the_old_lock_and_names_a_failed_install(templates):  # AC-276.7
    changes, notes = b.refresh_locks(templates, ["copier"], run=fake_devbox(None, [], code=1, err="first\nboom last line\n"))
    assert changes == []
    assert notes == ["alpha: devbox install failed, kept the old lock: boom last line"]
    assert (templates / "alpha" / "devbox.lock").read_text() == lock()


def test_main_refreshes_the_locks_after_the_pin_bumps(monkeypatch, capsys):  # AC-276.7
    import core

    calls: list[str] = []
    monkeypatch.setattr(core, "find_copier", lambda: ["copier"])
    monkeypatch.setattr(b, "bump_devbox", lambda root: calls.append("bump_devbox") or ([], []))
    monkeypatch.setattr(b, "bump_pip_audit", lambda root: calls.append("bump_pip_audit") or ([], []))
    monkeypatch.setattr(b, "refresh_locks", lambda root, copier, *a, **k: calls.append("refresh_locks") or (["alpha: devbox.lock refreshed"], []), raising=False)
    monkeypatch.setattr(b.shutil, "which", lambda tool: "/bin/devbox" if tool == "devbox" else None)   # the per-template updaters are skipped
    assert b.main([]) == 0
    assert calls.count("refresh_locks") == 1
    assert calls.index("bump_devbox") < calls.index("refresh_locks") and calls.index("bump_pip_audit") < calls.index("refresh_locks")
    assert "devbox locks:" in capsys.readouterr().out


def test_main_notes_that_devbox_is_missing(monkeypatch, capsys):  # AC-276.7
    import core

    monkeypatch.setattr(core, "find_copier", lambda: ["copier"])
    monkeypatch.setattr(b, "bump_devbox", lambda root: ([], []))
    monkeypatch.setattr(b, "bump_pip_audit", lambda root: ([], []))
    monkeypatch.setattr(b, "refresh_locks", lambda *a, **k: ([], []), raising=False)
    monkeypatch.setattr(b.shutil, "which", lambda tool: None)
    assert b.main([]) == 0
    assert "devbox is not installed" in capsys.readouterr().out


# ---------------- keep_repo_lock (AC-276.8) ----------------


def test_the_repos_own_lock_is_put_back_after_copier(tmp_path):  # AC-276.8
    (tmp_path / "devbox.lock").write_text("the template's lock")
    update.keep_repo_lock(tmp_path, b"the repo's lock")
    assert (tmp_path / "devbox.lock").read_bytes() == b"the repo's lock"


def test_a_repo_without_a_lock_does_not_get_the_templates(tmp_path):  # AC-276.8
    (tmp_path / "devbox.lock").write_text("the template's lock")
    update.keep_repo_lock(tmp_path, None)
    assert not (tmp_path / "devbox.lock").exists()


def test_without_a_lock_before_or_after_nothing_happens(tmp_path):  # AC-276.8
    update.keep_repo_lock(tmp_path, None)
    assert list(tmp_path.iterdir()) == []


def test_a_lock_that_copier_removed_comes_back(tmp_path):  # AC-276.8
    update.keep_repo_lock(tmp_path, b"mine")
    assert (tmp_path / "devbox.lock").read_bytes() == b"mine"


def test_execute_guards_the_lock_around_copier_and_before_the_owned_files_drop():  # AC-276.8
    """Call order in update.execute, read from its syntax tree: the lock is read, copier runs, the lock is put back, then the drop."""
    tree = ast.parse(inspect.getsource(update.execute).lstrip())

    def pos(n):
        return (n.lineno, n.col_offset)

    def calls(name):
        return [pos(n) for n in ast.walk(tree) if isinstance(n, ast.Call) and getattr(n.func, "attr", getattr(n.func, "id", None)) == name]

    lock_reads = [pos(n) for n in ast.walk(tree) if isinstance(n, ast.Constant) and n.value == "devbox.lock"]
    copier_runs = [pos(n) for n in ast.walk(tree) if isinstance(n, ast.Call) and getattr(n.func, "id", None) == "run"
                   and n.args and isinstance(n.args[0], ast.Name) and n.args[0].id == "cmd"]
    keeps, drops = calls("keep_repo_lock"), calls("drop_new_project_owned_files")
    assert keeps, "update.execute does not call keep_repo_lock"
    assert lock_reads and copier_runs and drops
    assert min(lock_reads) < min(copier_runs) < min(keeps) < min(drops)
