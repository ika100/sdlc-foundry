"""Spec 256 (t1): pinhistory reads a pin's history from git, applies the previous-version rule and tells when a tag ran."""
import subprocess
from pathlib import Path

import pytest
import yaml

import model
import pinhistory

APP = "applications/todo"


def git(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=repo, check=True, capture_output=True)


class Repo:
    def __init__(self, path: Path):
        self.path, self.app = path, path / APP
        git(path, "init", "-q")
        (path / "README").write_text("x")

    def pin(self, tag: str, subject: str, extra: str = "") -> None:
        f = self.app / model.pin_path("prod", "api")
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(yaml.safe_dump({"images": [{"name": "api", "newTag": tag}], "note": extra}))
        git(self.path, "add", "-A")
        git(self.path, "commit", "-q", "-m", subject)

    def changes(self):
        return pinhistory.changes(self.path, self.app, "prod", "api")


@pytest.fixture()
def repo(tmp_path):
    return Repo(tmp_path)


def promote(repo, *tags):
    for t in tags:
        repo.pin(t, f"chore(promote): api prod {t}")


def test_changes_newest_first_with_before(repo):
    promote(repo, "1.0.0", "1.1.0", "1.2.0")
    got = repo.changes()
    assert [(c.tag, c.before) for c in got] == [("1.2.0", "1.1.0"), ("1.1.0", "1.0.0"), ("1.0.0", None)]
    assert not any(c.rollback for c in got)
    assert len(got[0].date) == 10


def test_render_only_commit_is_not_a_change(repo):
    promote(repo, "1.0.0", "1.1.0")
    repo.pin("1.1.0", "chore(render): api", extra="changed")
    assert [c.tag for c in repo.changes()] == ["1.1.0", "1.0.0"]


def test_previous_is_the_version_before(repo):
    promote(repo, "1.0.0", "1.1.0", "1.2.0")
    assert pinhistory.previous(repo.changes()) == "1.1.0"


def test_two_rollbacks_in_a_row_step_back_two_versions(repo):
    promote(repo, "1.0.0", "1.1.0", "1.2.0")
    repo.pin("1.1.0", "chore(rollback): api prod 1.2.0 → 1.1.0")
    assert pinhistory.previous(repo.changes()) == "1.0.0"


def test_old_dev_form_counts_as_a_rollback(repo):
    promote(repo, "1.0.0", "1.1.0")
    repo.pin("1.0.0", "chore(promote): rollback api dev → 1.0.0")
    assert [c.rollback for c in repo.changes()] == [True, False, False]
    assert pinhistory.previous(repo.changes()) is None


def test_latest_is_never_a_candidate(repo):
    promote(repo, "latest", "1.0.0")
    assert pinhistory.previous(repo.changes()) is None
    assert "latest" not in pinhistory.ran(repo.changes())


def test_one_version_only_has_no_previous(repo):
    promote(repo, "1.0.0")
    assert pinhistory.previous(repo.changes()) is None
    assert pinhistory.previous([]) is None


def test_ran_holds_every_tag(repo):
    promote(repo, "1.0.0", "1.1.0")
    assert pinhistory.ran(repo.changes()) == {"1.0.0", "1.1.0"}


def test_ran_between_gives_the_period(repo):
    promote(repo, "1.0.0", "1.1.0")
    h = repo.changes()
    d = h[0].date
    assert pinhistory.ran_between(h, "1.0.0") == (h[1].date, d)
    assert pinhistory.ran_between(h, "1.1.0") == (d, d)
    assert pinhistory.ran_between(h, "9.9.9") is None
