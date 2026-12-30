"""Spec 276: the template-install workflow, the weekly lock refresh (bump_template_pins.refresh_locks) and the lock guard of /platform:update."""

import inspect
import json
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


def test_workflow_names_no_template_so_a_new_one_needs_no_change():  # AC-276.4
    assert WORKFLOW.is_file(), ".github/workflows/template-install.yml does not exist"
    text = WORKFLOW.read_text()
    shapes = yaml.safe_load((ROOT / "shapes.yml").read_text())["shapes"]
    assert not [s["template"] for s in shapes if s.get("template") and s["template"] in text]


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
    changes, notes = b.refresh_locks(templates, ["copier"], run=fake_devbox(lock(modified="t2"), []))
    assert changes == [] and notes == []
    assert (templates / "alpha" / "devbox.lock").read_text() == lock()


def test_refresh_locks_keeps_the_old_lock_and_names_a_failed_install(templates):  # AC-276.7
    changes, notes = b.refresh_locks(templates, ["copier"], run=fake_devbox(None, [], code=1, err="first\nboom last line\n"))
    assert changes == []
    assert notes == ["alpha: devbox install failed, kept the old lock: boom last line"]
    assert (templates / "alpha" / "devbox.lock").read_text() == lock()


def test_main_refreshes_the_locks_after_the_pin_bumps():  # AC-276.7
    src = inspect.getsource(b.main)
    assert "refresh_locks(" in src
    assert src.index("bump_pip_audit(") < src.index("refresh_locks(")
    assert "devbox locks:" in src and "devbox is not installed" in inspect.getsource(b)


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
    src = inspect.getsource(update.execute)
    assert "keep_repo_lock(" in src, "update.execute does not call keep_repo_lock"
    assert "devbox.lock" in src
    assert src.index("devbox.lock") < src.index("run(cmd, cwd=repo)") < src.index("keep_repo_lock(") < src.index("drop_new_project_owned_files(")
