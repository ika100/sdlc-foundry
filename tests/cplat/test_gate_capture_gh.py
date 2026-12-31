"""Unit tests of scripts/cplat/gate_capture_gh.py beyond the acceptance tests of spec 298: the marker, removal order, warnings,
scopes, the announcement before the first call and tokens masked. A scripted `gh` on PATH (support_298.FakeGh)."""
import datetime as dt
import os

import pytest

import gate_capture_gh as gh
from support_298 import OWNER, FakeGh, is_package_delete, is_repo_delete, reachable

NOW = dt.datetime(2026, 12, 31, 12, 0, 0, tzinfo=dt.timezone.utc)
NAME = "gate-capture-20261231t120000z-abc123"


@pytest.fixture()
def fake(tmp_path, monkeypatch):
    monkeypatch.delenv("CPLAT_GH_ACCESS", raising=False)
    monkeypatch.setattr(gh, "_ANNOUNCED", set())
    return FakeGh(tmp_path, monkeypatch)


def test_mask_hides_every_token_kind():
    text = "a ghp_abc123 b ghs_x1 c gho_y2 d ghu_z3 e github_pat_AB12_cd"
    assert gh.mask(text) == "a *** b *** c *** d *** e ***"


def test_a_marker_with_another_id_is_no_leftover(fake):
    listing = ('[{"name": "gate-capture-20261231t110000z-bbbbbb", "description": "cplat-gate-capture:cccccc",'
               ' "createdAt": "2026-12-31T11:00:00Z"}]')
    fake.rule("repo", "list", stdout=listing)
    assert gh.leftovers(OWNER, NOW) == []


def test_a_leftover_has_age_and_images(fake):
    listing = ('[{"name": "gate-capture-20261231t110000z-bbbbbb", "description": "cplat-gate-capture:bbbbbb",'
               ' "createdAt": "2026-12-31T11:00:00Z"}]')
    fake.rule("repo", "list", stdout=listing)
    fake.rule("packages", stdout="{}")
    [one] = gh.leftovers(OWNER, NOW)
    assert one["repo"] == f"{OWNER}/gate-capture-20261231t110000z-bbbbbb" and one["age_minutes"] == 60
    assert one["images"] == [f"ghcr.io/{OWNER}/gate-capture-20261231t110000z-bbbbbb"]


def test_remove_uses_the_user_endpoint_for_the_logins_own_account(fake):
    fake.rule("--jq", stdout=f"{OWNER}\n")
    fake.rule("")
    assert gh.remove(OWNER, NAME) == []
    [pkg] = [j for j in fake.joined() if is_package_delete(j)]
    assert " user/packages/container/" in pkg and "orgs/" not in pkg


def test_remove_uses_the_org_endpoint_otherwise_and_deletes_the_repo_last(fake):
    fake.rule("--jq", stdout="someone\n")
    fake.rule("")
    gh.remove(OWNER, NAME)
    calls = fake.joined()
    assert f"orgs/{OWNER}/packages/container/{NAME}" in next(j for j in calls if is_package_delete(j))
    assert is_repo_delete(calls[-1])


def test_the_scopes_in_the_reason_are_the_missing_ones(fake):
    reachable(fake, scopes="repo, workflow, delete_repo")
    reason = gh.preflight({"owner": OWNER, "runner": "r"})
    assert "delete:packages" in reason and "read:packages" in reason and "delete_repo," not in reason


def test_the_login_is_announced_once_before_the_first_call(fake, capsys):
    reachable(fake)
    assert gh.preflight({"owner": OWNER, "runner": "r"}) is None
    assert gh.preflight({"owner": OWNER, "runner": "r"}) is None
    err = capsys.readouterr().err
    assert err.count(f"using your full GitHub login: check gate sample captures in {OWNER}") == 1


def test_a_failed_call_names_the_step_and_masks_the_token(fake):
    fake.rule("repo", "create", rc=1, stderr="denied for ghp_secret123456\n")
    with pytest.raises(gh.PlatformError) as exc:
        gh.create(OWNER, NAME, "abc123")
    assert f"a GitHub call failed at capture gate samples in {OWNER}/{NAME}" in str(exc.value)
    assert "ghp_" not in str(exc.value)


def test_os_environ_is_never_changed(fake):
    reachable(fake)
    before = dict(os.environ)
    gh.preflight({"owner": OWNER, "runner": "r"})
    assert dict(os.environ) == before


def test_wait_run_raises_job_failed_with_the_job_and_run(fake):
    fake.rule("run", "list", stdout='[{"databaseId": 7, "headSha": "s", "status": "in_progress"}]')
    fake.rule("run", "view", stdout='{"status": "in_progress", "jobs": [{"name": "docker", "conclusion": "failure"}]}')
    with pytest.raises(gh.JobFailed) as exc:
        gh.wait_run(OWNER, NAME, event="push", branch="main", deadline=1e18)
    assert exc.value.job == "docker" and exc.value.run_id == "7"


def test_wait_run_reports_a_missing_runner(fake):
    fake.rule("run", "list", stdout='[{"databaseId": 7, "headSha": "s", "status": "queued"}]')
    fake.rule("run", "view", stdout='{"status": "queued", "jobs": [{"name": "t", "status": "queued", "labels": ["gate-runner"]}]}')
    with pytest.raises(gh.RunnerMissing, match='no runner "gate-runner" took a job'):
        gh.wait_run(OWNER, NAME, event="push", branch="main", deadline=1e18, runner_wait=0)


def test_wait_run_stops_at_the_deadline(fake):
    with pytest.raises(gh.TimeLimit, match="time limit of 90 minutes"):
        gh.wait_run(OWNER, NAME, event="push", branch="main", deadline=0)
