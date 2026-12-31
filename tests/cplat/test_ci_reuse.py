"""P5 of the j40 build analysis: `cplat component ship pr` reuses a green local `devbox run ci` when only docs changed since.

A fake `devbox` on PATH logs each call and exits with $FAKE_RC; the green run is recorded by `cplat quiet ci` (verification)
or by `ship.run_ci` itself.
"""
import json
import os
import stat
import subprocess

import pytest

import ci_reuse
import quiet
import ship
from core import PlatformError
from waiting import with_prelude


def git(repo, *args):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=repo, check=True, capture_output=True)


@pytest.fixture()
def repo(tmp_path, monkeypatch):
    bindir = tmp_path / "bin"
    bindir.mkdir()
    devbox = bindir / "devbox"
    devbox.write_text(with_prelude('#!/bin/sh\necho "$@" >> "$FAKE_DEVBOX_LOG"\nexit "${FAKE_RC:-0}"\n'))
    devbox.chmod(devbox.stat().st_mode | stat.S_IEXEC)
    log = tmp_path / "devbox.log"
    log.write_text("")
    monkeypatch.setenv("PATH", f"{bindir}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("FAKE_DEVBOX_LOG", str(log))
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.delenv("FAKE_RC", raising=False)
    r = tmp_path / "myrepo"
    (r / "src").mkdir(parents=True)
    (r / "docs" / "specs" / "001-x").mkdir(parents=True)
    (r / "devbox.json").write_text(json.dumps({"shell": {"scripts": {"ci": "true"}}}))
    (r / "src" / "app.py").write_text("x = 1\n")
    (r / "README.md").write_text("# r\n")
    (r / "docs" / "specs" / "001-x" / "spec.md").write_text("status: building\n")
    git(r, "init", "-q", "-b", "main")
    git(r, "add", "-A")
    git(r, "commit", "-q", "-m", "init")
    monkeypatch.chdir(r)

    def ci_runs():
        return [ln for ln in log.read_text().splitlines() if ln == "run ci" or (ln.startswith("run -e TEST_FAST_WORKERS=") and ln.endswith(" ci"))]  # spec 270: the worker share

    return r, ci_runs


def test_a_green_quiet_ci_then_only_docs_changed_reuses_it(repo, capsys):
    r, ci_runs = repo
    assert quiet.main(["ci"]) == 0
    (r / "docs" / "specs" / "001-x" / "verification.md").write_text("**Result:** pass\n")
    (r / "docs" / "specs" / "001-x" / "spec.md").write_text("status: done\n")
    (r / "README.md").write_text("# r, changed\n")
    (r / "CHANGELOG.md").write_text("## Unreleased\n")
    git(r, "add", "-A")
    git(r, "commit", "-q", "-m", "docs: verified")
    capsys.readouterr()
    ship.run_ci(r, {"PR_TITLE": "t"})
    out = capsys.readouterr().out
    assert len(ci_runs()) == 1, "ship pr ran ci again although only docs changed"
    assert "ci reused: " in out and "only docs changed since" in out


@pytest.mark.parametrize("change", ["src/app.py", "src/notes.md", "new_module.py", "devbox.json"])
def test_any_other_change_runs_ci_again(repo, change):
    r, ci_runs = repo
    assert quiet.main(["ci"]) == 0
    (r / change).write_text((r / change).read_text() + "\n" if (r / change).is_file() else "y = 2\n")
    ship.run_ci(r)
    assert len(ci_runs()) == 2


def test_a_deleted_code_file_runs_ci_again(repo):
    r, ci_runs = repo
    assert quiet.main(["ci"]) == 0
    (r / "src" / "app.py").unlink()
    ship.run_ci(r)
    assert len(ci_runs()) == 2


def test_a_red_ci_records_nothing(repo, monkeypatch):
    r, ci_runs = repo
    monkeypatch.setenv("FAKE_RC", "1")
    assert quiet.main(["ci"]) == 1
    monkeypatch.delenv("FAKE_RC")
    ship.run_ci(r)
    assert len(ci_runs()) == 2


def test_the_green_run_of_ship_pr_itself_is_reused_next_time(repo, capsys):
    r, ci_runs = repo
    ship.run_ci(r)
    (r / "docs" / "notes.md").write_text("more\n")
    ship.run_ci(r)
    assert len(ci_runs()) == 1
    assert "ci reused: " in capsys.readouterr().out


def test_a_red_run_after_a_reuse_record_clears_nothing_and_stops(repo, monkeypatch):
    r, ci_runs = repo
    assert quiet.main(["ci"]) == 0
    (r / "src" / "app.py").write_text("x = 2\n")
    monkeypatch.setenv("FAKE_RC", "1")
    with pytest.raises(PlatformError):
        ship.run_ci(r)
    monkeypatch.delenv("FAKE_RC")
    ship.run_ci(r)                       # the changed code still has no green run: ci runs again
    assert len(ci_runs()) == 3


def test_the_platform_repo_never_reuses(repo):
    r, ci_runs = repo
    (r / ".platform-settings.yml").write_text("shape: platform\n")
    git(r, "add", "-A")
    git(r, "commit", "-q", "-m", "platform")
    assert quiet.main(["ci"]) == 0
    ship.run_ci(r)
    assert len(ci_runs()) == 2


def test_doc_paths_are_conservative():
    assert ci_reuse.is_doc("docs/specs/001-x/verification.md")
    assert ci_reuse.is_doc("docs/backlog.md")
    assert ci_reuse.is_doc("README.md") and ci_reuse.is_doc("CHANGELOG.md")
    assert not ci_reuse.is_doc("src/README.md")
    assert not ci_reuse.is_doc("tests/docs/x.py")
    assert not ci_reuse.is_doc("mkdocs.yml")
