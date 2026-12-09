"""#1350: on a host other than github.com CI's `ubuntu-latest` fallback can leave every run queued; `cplat platform doctor`
warns while no `CI_RUNNER` variable names the organization's runners. Seams: a real git repo with an origin remote, and
`doctor._variable_names` replaced (no network)."""
import subprocess

import pytest

import doctor


def repo_with(tmp_path, origin: str | None):
    r = tmp_path / "lib"
    (r / ".github" / "workflows").mkdir(parents=True)
    subprocess.run(["git", "init", "-q", "-b", "main", str(r)], check=True)
    if origin:
        subprocess.run(["git", "remote", "add", "origin", origin], cwd=r, check=True)
    return r


@pytest.mark.parametrize("origin, want", [
    ("https://ghe.example.com/team/lib.git", ("ghe.example.com", "team/lib")),
    ("git@ghe.example.com:team/lib.git", ("ghe.example.com", "team/lib")),
    ("ssh://git@ghe.example.com/team/lib", ("ghe.example.com", "team/lib")),
    ("https://github.com/acme/lib", ("github.com", "acme/lib")),
])
def test_the_origin_host_and_repo_come_from_git(tmp_path, origin, want):
    assert doctor.origin_of(repo_with(tmp_path, origin)) == want


def test_github_com_and_no_origin_are_not_checked(tmp_path, monkeypatch):
    monkeypatch.setattr(doctor, "_variable_names", lambda *a: pytest.fail("no call on github.com"))
    assert doctor.check_ci_runner(repo_with(tmp_path, "https://github.com/acme/lib.git")) == []
    assert doctor.check_ci_runner(repo_with(tmp_path / "b", None)) == []


@pytest.mark.parametrize("names, status, words", [
    (set(), doctor.WARN, "not set on ghe.example.com"),
    (None, doctor.WARN, "could not be read"),
    ({"CI_RUNNER"}, doctor.OK, "set on ghe.example.com"),
])
def test_an_enterprise_origin_warns_until_ci_runner_is_set(tmp_path, monkeypatch, names, status, words):
    monkeypatch.setattr(doctor.shutil, "which", lambda name: f"/usr/bin/{name}")
    seen = []
    monkeypatch.setattr(doctor, "_variable_names", lambda host, slug: seen.append((host, slug)) or names)
    [row] = doctor.check_ci_runner(repo_with(tmp_path, "git@ghe.example.com:team/lib.git"))
    assert row["status"] == status and words in row["detail"] and seen == [("ghe.example.com", "team/lib")]
    if status == doctor.WARN:
        assert "gh variable set CI_RUNNER" in row["fix"]
