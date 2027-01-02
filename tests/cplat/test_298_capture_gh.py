"""Spec 298: the GitHub steps of a capture (scripts/cplat/gate_capture_gh.py) and the `gate_capture` setting, against a scripted `gh`
on PATH (support_298.FakeGh). Covers the preflight of AC-298.6, the marker, the removal and the leftovers of AC-298.3 and AC-298.4, the
kept log of AC-298.5 and the full login of AC-298.7. No GitHub access."""
import builtins
import datetime as dt
import json
import os
import re
import subprocess
import time
from datetime import timedelta

import pytest

import cplat
import core
from support_298 import (OWNER, RUNNER, CaptureWorld, FakeGh, capture_settings, is_package_delete, is_repo_delete, module, platform_repo,
                         reachable, settings_file)

CFG = {"owner": OWNER, "runner": RUNNER}
NOW = dt.datetime(2026, 12, 31, 12, 0, 0, tzinfo=dt.timezone.utc)


@pytest.fixture()
def fake(tmp_path, monkeypatch):
    monkeypatch.delenv("CPLAT_GH_ACCESS", raising=False)
    return FakeGh(tmp_path, monkeypatch)


# ---------------- the setting ----------------

def test_no_gate_capture_key_is_none(tmp_path, monkeypatch):  # AC-298.6
    settings_file(tmp_path, monkeypatch, {"model": "x"})
    monkeypatch.chdir(tmp_path)
    assert module("settings").gate_capture() is None


def test_a_valid_gate_capture_key_is_returned(tmp_path, monkeypatch):  # AC-298.6
    settings_file(tmp_path, monkeypatch, {"gate_capture": {**CFG, "docker_matrix": [{"arch": "amd64", "runner": "r1"}]}})
    monkeypatch.chdir(tmp_path)
    got = module("settings").gate_capture()
    assert got["owner"] == OWNER and got["runner"] == RUNNER and got["docker_matrix"] == [{"arch": "amd64", "runner": "r1"}]


@pytest.mark.parametrize("bad", [
    {"owner": "", "runner": RUNNER},
    {"owner": OWNER},
    {"owner": OWNER, "runner": 7},
    {"owner": OWNER, "runner": RUNNER, "docker_matrix": "amd64"},
    {"owner": OWNER, "runner": RUNNER, "docker_matrix": [{"arch": "amd64"}]},
])
def test_an_invalid_gate_capture_key_names_the_settings_file(tmp_path, monkeypatch, bad):  # AC-298.6
    path = settings_file(tmp_path, monkeypatch, {"gate_capture": bad})
    monkeypatch.chdir(tmp_path)
    with pytest.raises(core.PlatformError) as exc:
        module("settings").gate_capture()
    assert str(path) in str(exc.value)


def test_the_key_in_the_project_file_is_an_error(tmp_path, monkeypatch):  # AC-298.6
    settings_file(tmp_path, monkeypatch, None)
    repo = tmp_path / "proj"
    repo.mkdir()
    (repo / ".platform-settings.yml").write_text("gate_capture:\n  owner: acme\n  runner: r\n")
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    monkeypatch.chdir(repo)
    with pytest.raises(core.PlatformError, match="move it to the personal settings file"):
        module("settings").gate_capture()


# ---------------- preflight (AC-298.6) ----------------

def test_preflight_without_an_account_says_where_to_set_it():  # AC-298.6
    reason = module("gate_capture_gh").preflight(None)
    assert reason.startswith("no account set for captures (gate_capture.owner in ")


def test_preflight_without_a_runner_says_where_to_set_it():  # AC-298.6
    reason = module("gate_capture_gh").preflight({"owner": OWNER})
    assert reason.startswith("no self-hosted runner set for captures (gate_capture.runner in ")


def test_preflight_names_the_first_missing_tool(tmp_path, monkeypatch):  # AC-298.6
    gh = module("gate_capture_gh")
    empty = tmp_path / "empty"
    empty.mkdir()
    monkeypatch.setenv("PATH", str(empty))
    assert gh.preflight(CFG) == "gh is not installed"
    for tool, then in (("gh", "copier is not installed"), ("copier", "devbox is not installed")):
        f = empty / tool
        f.write_text("#!/bin/sh\nexit 0\n")
        f.chmod(0o755)
        assert gh.preflight(CFG) == then


def test_preflight_says_github_is_not_reachable_and_masks_a_token(fake, monkeypatch):  # AC-298.6
    monkeypatch.setenv("GH_TOKEN", "ghs_apptoken0123456789")
    fake.rule("api", rc=1, stderr="error connecting; token ghp_abcdefghijkl123456 was refused\n")
    reason = module("gate_capture_gh").preflight(CFG)
    assert reason.startswith("GitHub is not reachable: ")
    assert "ghp_" not in reason and "ghs_apptoken" not in reason


def test_preflight_names_the_missing_scopes_and_the_command_to_get_them(fake):  # AC-298.6
    reachable(fake, scopes="repo, workflow")
    reason = module("gate_capture_gh").preflight(CFG)
    assert reason.startswith("your GitHub login lacks the scopes ")
    assert "delete_repo" in reason and "gh auth refresh -h github.com -s " in reason


def test_preflight_counts_a_missing_scope_header_as_every_scope_lacking(fake):  # AC-298.6
    fake.rule("-i", stdout='HTTP/2.0 200 OK\nContent-Type: application/json\n\n{"login": "acme-corp"}\n')
    assert module("gate_capture_gh").preflight(CFG).startswith("your GitHub login lacks the scopes ")


def test_preflight_passes_for_the_logins_own_account_with_write_packages(fake):  # AC-298.6
    reachable(fake, scopes="repo, workflow, delete_repo, delete:packages, write:packages")
    assert module("gate_capture_gh").preflight(CFG) is None


def org_fake(fake, *, role="member", create=True, delete=True, state="active"):
    reachable(fake, login="someone")
    fake.rule("memberships/orgs/", stdout=json.dumps({"state": state, "role": role}))
    fake.rule("orgs/", stdout=json.dumps({"members_can_create_private_repositories": create,
                                          "members_can_delete_repositories": delete}))


def test_preflight_refuses_an_org_where_members_may_not_create_private_repos(fake):  # AC-298.6
    org_fake(fake, create=False)
    assert module("gate_capture_gh").preflight(CFG) == f"your login may not create private repositories in {OWNER}"


def test_preflight_refuses_an_org_where_members_may_not_remove_repos(fake):  # AC-298.6
    org_fake(fake, delete=False)
    assert module("gate_capture_gh").preflight(CFG) == f"your login may not remove repositories in {OWNER}"


def test_preflight_passes_for_an_org_admin(fake):  # AC-298.6
    org_fake(fake, role="admin", create=False, delete=False)
    assert module("gate_capture_gh").preflight(CFG) is None


def test_preflight_passes_for_an_org_member_where_members_may_do_both(fake):  # AC-298.6
    org_fake(fake)
    assert module("gate_capture_gh").preflight(CFG) is None


# ---------------- the repository and its marker (AC-298.3, AC-298.4) ----------------

def test_a_new_name_has_the_pattern_and_the_id_it_returns():  # AC-298.4
    name, ident = module("gate_capture_gh").new_name(NOW)
    assert re.fullmatch(r"gate-capture-20261231t120000z-[0-9a-f]{6}", name)
    assert name.endswith(f"-{ident}") and re.fullmatch(r"[0-9a-f]{6}", ident)


def test_the_repository_is_created_private_with_the_marker_in_the_creating_call(fake):  # AC-298.4
    gh = module("gate_capture_gh")
    name, ident = gh.new_name(NOW)
    fake.rule("repo", "create")
    gh.create(OWNER, name, ident)
    [call] = [c for c in fake.calls() if "create" in c["args"]]
    assert "repo" in call["args"] and f"{OWNER}/{name}" in call["args"] and "--private" in call["args"]
    assert f"cplat-gate-capture:{ident}" in call["args"]


def listing(created: dict[str, dt.datetime], marker_of: dict[str, str]) -> str:
    return json.dumps([{"name": n, "full_name": f"{OWNER}/{n}", "description": marker_of.get(n), "private": True,
                        "created_at": t.strftime("%Y-%m-%dT%H:%M:%SZ"), "createdAt": t.strftime("%Y-%m-%dT%H:%M:%SZ")}
                       for n, t in created.items()])


OLD = "gate-capture-20261231t070000z-aaaaaa"        # 5 h old, marker matches
YOUNG = "gate-capture-20261231t110000z-bbbbbb"      # 1 h old, marker matches
FOREIGN = "gate-capture-20261231t060000z-cccccc"    # pattern, another description
OTHER_ID = "gate-capture-20261231t060500z-dddddd"   # pattern, the marker of another id
NO_PATTERN = "my-gate-capture-notes"                # marker, no pattern
PLAIN = "svc"


def leftover_world(fake, now=NOW):
    created = {OLD: now - timedelta(hours=5), YOUNG: now - timedelta(hours=1), FOREIGN: now - timedelta(hours=9),
               OTHER_ID: now - timedelta(hours=9), NO_PATTERN: now - timedelta(hours=9), PLAIN: now - timedelta(days=90)}
    marker = {OLD: "cplat-gate-capture:aaaaaa", YOUNG: "cplat-gate-capture:bbbbbb", FOREIGN: "my notes",
              OTHER_ID: "cplat-gate-capture:eeeeee", NO_PATTERN: "cplat-gate-capture:ffffff", PLAIN: "a service"}
    fake.rule("DELETE", "packages", rc=1, stderr="gh: Not Found (HTTP 404)\n")
    fake.rule("packages", rc=1, stderr="gh: Not Found (HTTP 404)\n")
    fake.rule("repos", stdout=listing(created, marker))
    fake.rule("repo", "list", stdout=listing(created, marker))
    fake.rule("")      # every other call (a delete) succeeds


def test_only_a_repo_with_the_name_pattern_and_the_marker_of_its_id_is_a_leftover(fake):  # AC-298.4
    leftover_world(fake)
    found = str(module("gate_capture_gh").leftovers(OWNER, NOW))
    assert OLD in found and YOUNG in found
    for other in (FOREIGN, OTHER_ID, NO_PATTERN, PLAIN):
        assert other not in found


def test_removing_leftovers_older_than_three_hours_touches_only_the_old_marked_one(fake):  # AC-298.4
    leftover_world(fake, dt.datetime.now(dt.timezone.utc))  # remove_leftovers reads the real clock
    module("gate_capture_gh").remove_leftovers(OWNER, older_than=timedelta(hours=3))
    deleted = [j for j in fake.joined() if is_repo_delete(j)]
    assert len(deleted) == 1 and OLD in deleted[0]
    assert not [j for j in fake.joined() if "DELETE" in j or "delete" in j if any(x in j for x in (YOUNG, FOREIGN, OTHER_ID, NO_PATTERN))]


def test_a_leftovers_images_go_before_its_repository(fake):  # AC-298.4
    leftover_world(fake)
    module("gate_capture_gh").remove_leftovers(OWNER, older_than=timedelta(hours=3))
    calls = fake.joined()
    image = next(i for i, j in enumerate(calls) if is_package_delete(j) and OLD in j)
    repo = next(i for i, j in enumerate(calls) if is_repo_delete(j) and OLD in j)
    assert image < repo


# ---------------- removal (AC-298.3) ----------------

NAME = "gate-capture-20261231t120000z-abc123"


def test_a_good_removal_deletes_the_images_then_the_repository_and_warns_of_nothing(fake):  # AC-298.3
    fake.rule("DELETE", "packages", rc=1, stderr="gh: Not Found (HTTP 404)\n")    # a 404 counts as removed
    fake.rule("")
    warnings = module("gate_capture_gh").remove(OWNER, NAME)
    assert warnings == []
    calls = fake.joined()
    assert [i for i, j in enumerate(calls) if is_package_delete(j)] and [i for i, j in enumerate(calls) if is_repo_delete(j)]
    assert next(i for i, j in enumerate(calls) if is_package_delete(j)) < next(i for i, j in enumerate(calls) if is_repo_delete(j))


def test_an_image_that_cannot_be_removed_keeps_the_repository_and_warns(fake):  # AC-298.3
    fake.rule("DELETE", "packages", rc=1, stderr="HTTP 500: server error\n")
    fake.rule("")
    warnings = module("gate_capture_gh").remove(OWNER, NAME)
    assert not [j for j in fake.joined() if is_repo_delete(j)]
    [line] = warnings
    assert line.startswith("WARNING:") and f"{OWNER}/{NAME}" in line and f"ghcr.io/{OWNER}/{NAME}" in line
    assert f"cplat platform gate-samples leftovers --remove {OWNER}/{NAME}" in line


def test_a_repository_that_cannot_be_removed_warns_with_its_name_and_the_command(fake):  # AC-298.3
    fake.rule("DELETE", "packages", rc=1, stderr="gh: Not Found (HTTP 404)\n")
    fake.rule("delete", rc=1, stderr="HTTP 403: must have admin rights\n")
    fake.rule("DELETE", rc=1, stderr="HTTP 403: must have admin rights\n")
    fake.rule("")
    [line] = module("gate_capture_gh").remove(OWNER, NAME)
    assert line.startswith("WARNING:") and f"{OWNER}/{NAME}" in line
    assert f"cplat platform gate-samples leftovers --remove {OWNER}/{NAME}" in line


# ---------------- the kept log (AC-298.5) ----------------

def test_the_failed_job_log_is_kept_in_the_given_file(fake, tmp_path):  # AC-298.5
    fake.rule("run", "view", stdout="job docker\nstep build\nerror: boom\n")
    path = tmp_path / "kept" / "pr-123.log"
    path.parent.mkdir()
    module("gate_capture_gh").failed_log(OWNER, NAME, "123", path)
    assert path.read_text() == "job docker\nstep build\nerror: boom\n"
    [call] = [j for j in fake.joined() if "run view" in j]
    assert "--log-failed" in call and "123" in call and f"{OWNER}/{NAME}" in call


# ---------------- the full login (AC-298.7) ----------------

@pytest.mark.parametrize("limited", [False, True])
def test_the_refresh_calls_use_the_full_login_say_so_once_and_leak_no_token(fake, tmp_path, monkeypatch, capsys, limited):  # AC-298.7
    owner = f"acme-{'lim' if limited else 'open'}"
    reachable(fake, login=owner)
    settings_file(tmp_path, monkeypatch, capture_settings(owner=owner))
    monkeypatch.setenv("GH_TOKEN", "ghs_apptoken0123456789")
    monkeypatch.delenv("CPLAT_GH_LOGIN", raising=False)
    if limited:
        monkeypatch.setenv("CPLAT_GH_ACCESS", "limited:sys")
    repo = platform_repo(tmp_path / "repo")
    outcome = module("gate_refresh").check(repo)
    assert outcome.code == 0, outcome.lines
    assert fake.calls() and all(c["login"] == "1" for c in fake.calls())
    assert "CPLAT_GH_LOGIN" not in os.environ
    cap = capsys.readouterr()
    text = "\n".join([*outcome.lines, cap.out, cap.err])
    assert f"using your full GitHub login: check gate sample captures in {owner}" in text
    assert "ghs_apptoken" not in text


@pytest.mark.parametrize("limited", [False, True])
def test_the_login_message_comes_once_and_before_the_first_call(fake, tmp_path, monkeypatch, capsys, limited):  # AC-298.7
    owner = f"acme-once-{'lim' if limited else 'open'}"
    reachable(fake, login=owner)
    settings_file(tmp_path, monkeypatch, capture_settings(owner=owner))
    if limited:
        monkeypatch.setenv("CPLAT_GH_ACCESS", "limited:sys")
    repo = platform_repo(tmp_path / "repo")
    monkeypatch.chdir(repo)
    sentence = f"using your full GitHub login: check gate sample captures in {owner}"
    spoken: list[float] = []
    real_print = builtins.print

    def spy(*args, **kwargs):
        if sentence in " ".join(str(a) for a in args):
            spoken.append(time.time())
        real_print(*args, **kwargs)

    monkeypatch.setattr(builtins, "print", spy)
    assert cplat.main(["platform", "gate-samples", "refresh", "--check"]) == 0
    cap = capsys.readouterr()
    assert (cap.out + cap.err).count(sentence) == 1
    if spoken:
        assert spoken[0] <= min(c["t"] for c in fake.calls())


@pytest.mark.parametrize("limited", [False, True])
def test_a_capture_says_which_repository_uses_the_full_login_before_its_first_call(tmp_path, monkeypatch, capsys, limited):  # AC-298.7
    """The real capture (not `--check`): create, push, read and removal calls carry the person's login, never the App token."""
    ghaccess = module("ghaccess")
    monkeypatch.setattr(module("gate_capture_gh"), "_ANNOUNCED", set())
    monkeypatch.setattr(ghaccess, "_ANNOUNCED", set())
    monkeypatch.setenv("GH_TOKEN", "ghs_apptoken0123456789")
    monkeypatch.delenv("CPLAT_GH_LOGIN", raising=False)
    monkeypatch.delenv("CPLAT_GH_ACCESS", raising=False)
    if limited:
        monkeypatch.setenv("CPLAT_GH_ACCESS", "limited:sys")
    world = CaptureWorld(tmp_path, monkeypatch)
    spoken: list[tuple[float, str]] = []
    real_print = builtins.print

    def spy(*args, **kwargs):
        spoken.append((time.time(), " ".join(str(a) for a in args)))
        real_print(*args, **kwargs)

    monkeypatch.setattr(builtins, "print", spy)
    out = module("gate_refresh").refresh(world.repo)
    monkeypatch.setattr(builtins, "print", real_print)
    assert out.code == 0, out.lines
    name = world.created()
    slug = f"{OWNER}/{name}"
    sentence = f"using your full GitHub login: capture gate samples in {slug}"
    cap = capsys.readouterr()
    text = "\n".join([*out.lines, cap.out, cap.err])
    assert text.count(sentence) == 1
    assert "ghs_apptoken" not in text

    gh_calls = world.fake.calls()
    pushes = world.git_pushes()
    assert [p["refs"] for p in pushes] == [["main"], ["capture"], ["main"], ["v0.1.0"]]
    assert any(c["args"][:2] == ["repo", "create"] for c in gh_calls)
    assert any(is_package_delete(j) for j in world.fake.joined()) and any(is_repo_delete(j) for j in world.fake.joined())
    assert gh_calls and all(c["login"] == "1" for c in gh_calls)
    assert all(p["login"] == "1" for p in pushes)
    assert "CPLAT_GH_LOGIN" not in os.environ

    # before the first call of the refresh itself (the preflight's `api -i user` only asks whether a capture is possible)
    first = min([c["t"] for c in gh_calls if c["args"] != ["api", "-i", "user"]] + [p["t"] for p in pushes])
    said = [t for t, s in spoken if sentence in s]
    assert said and said[0] <= first


def test_a_gh_call_outside_the_refresh_keeps_the_app_token(fake, tmp_path, monkeypatch):  # AC-298.7
    owner = "acme-outside"
    reachable(fake, login=owner)
    fake.rule("")
    settings_file(tmp_path, monkeypatch, capture_settings(owner=owner))
    monkeypatch.setenv("GH_TOKEN", "ghs_apptoken0123456789")
    monkeypatch.setenv("CPLAT_GH_ACCESS", "limited:sys")
    monkeypatch.delenv("CPLAT_GH_LOGIN", raising=False)
    assert module("gate_refresh").check(platform_repo(tmp_path / "repo")).code == 0
    subprocess.run(["gh", "api", "repos/other/thing"], env=os.environ.copy(), capture_output=True, check=False)
    *own, outside = fake.calls()
    assert own and all(c["login"] == "1" for c in own)
    assert outside["args"] == ["api", "repos/other/thing"] and outside["login"] is None
    assert outside["token"] == "ghs_apptoken0123456789"
