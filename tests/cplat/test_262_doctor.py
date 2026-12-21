"""Spec 262 acceptance tests: `cplat platform doctor --unattended` (AC-262.4, AC-262.5).

Contract: design.md "`cplat platform doctor --unattended`". The environment, the state directory, `notify.yaml` and the dispatch policy are
real files of the dispatch world; the one GitHub request per credential goes through the seam `ghapp.api`, replaced here by a fake.
No model call and no network.
"""
import json
import os

import pytest
import yaml

import doctor
import ghapp
import notify_config
from dispatch_world import world  # noqa: F401  (fixture)

NAMES = ["claude credential", "github credential", "state directory", "notification channel", "budget mode"]
SECRETS = ("sk-secret-claude-value", "ghp_secretgithubvalue")


@pytest.fixture()
def ready(world, monkeypatch):
    """A machine that is ready: both credentials, a policy, a channel other than desktop (the Recommended preset has github)."""
    for k in ("CLAUDE_CODE_OAUTH_TOKEN", "ANTHROPIC_API_KEY", "GH_TOKEN", "GITHUB_TOKEN", "PLATFORM_APP_ID", "PLATFORM_APP_PRIVATE_KEY"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", SECRETS[0])
    monkeypatch.setenv("GH_TOKEN", SECRETS[1])
    world.policy(slots=1, budget={"mode": "plan"})
    calls = []

    def api(method, path, *, bearer, body=None):
        calls.append((method, path, bearer))
        if path == "/user" and bearer == SECRETS[1]:
            return 200, {"login": "octo"}
        return 401, {"message": "Bad credentials"}
    monkeypatch.setattr(ghapp, "api", api)
    world.api_calls = calls
    return world


def run(w, capsys, *args):
    rc = doctor.main(["--unattended", "--repo", str(w.repo), *args])
    return rc, capsys.readouterr()


def rows_of(w, capsys):
    rc, out = run(w, capsys, "--json")
    return rc, json.loads(out.out)


def row(rows, name):
    [r] = [r for r in rows if r["name"] == name]
    return r


def write_notify(w, doc):
    p = w.tmp / "config" / "sdlc-foundry" / "notify.yaml"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(yaml.safe_dump(doc))


def only_desktop():
    return {"events": {e: {"github": "off", "slack": "off", "email": "off", "desktop": "instant"} for e in notify_config.EVENTS}}


# ---------------- AC-262.4: five rows, exit code, no secrets ----------------

def test_a_ready_machine_prints_exactly_five_ok_rows_and_exits_0_ac_262_4(ready, capsys):  # AC-262.4
    rc, out = run(ready, capsys)
    assert rc == 0, out
    text = out.out.splitlines()
    assert len(text) == 5 and all(ln.startswith("ok    ") for ln in text), text
    assert [ln.split(":")[0][6:] for ln in text] == NAMES
    assert "octo" in text[1] and "CLAUDE_CODE_OAUTH_TOKEN" in text[0] and "budget.mode: plan" in text[4]


def test_the_json_is_five_objects_with_status_name_detail_and_fix_ac_262_4(ready, capsys):  # AC-262.4
    rc, rows = rows_of(ready, capsys)
    assert rc == 0 and [r["name"] for r in rows] == NAMES
    assert all(set(r) == {"status", "name", "detail", "fix"} and r["status"] == "ok" and r["fix"] is None for r in rows)


def test_a_failing_row_has_one_fix_line_and_the_exit_is_not_0_ac_262_4(ready, capsys, monkeypatch):  # AC-262.4
    ready.policy(slots=1, budget={"mode": "cost", "usd_per_day": 5})            # mode plan would fail the budget row too
    monkeypatch.delenv("CLAUDE_CODE_OAUTH_TOKEN")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")                                 # empty counts as unset
    rc, out = run(ready, capsys)
    assert rc != 0
    text = out.out.splitlines()
    assert len(text) == 6 and text[0].startswith("fail  claude credential: ") and text[1].startswith("      fix: ")
    assert all(ln.startswith("ok    ") for ln in text[2:])
    _, rows = rows_of(ready, capsys)
    assert row(rows, "claude credential")["status"] == "fail" and row(rows, "claude credential")["fix"]
    assert len(rows) == 5


def test_no_credential_value_is_ever_printed_ac_262_4(ready, capsys):  # AC-262.4
    for args in ((), ("--json",)):
        _, out = run(ready, capsys, *args)
        assert not any(s in out.out + out.err for s in SECRETS)
    ready.mp.setenv("GH_TOKEN", SECRETS[1] + "-rejected")
    _, out = run(ready, capsys)
    assert not any(s in out.out + out.err for s in SECRETS)


def test_the_check_makes_no_model_call_and_changes_nothing_but_its_write_test_ac_262_4(ready, capsys):  # AC-262.4
    before = {p: p.read_bytes() for p in ready.repo.rglob("*") if p.is_file() and ".git" not in p.parts}
    run(ready, capsys)
    after = {p: p.read_bytes() for p in ready.repo.rglob("*") if p.is_file() and ".git" not in p.parts}
    assert before == after
    assert ready.claude_calls() == [] and ready.calls() == [] and ready.gh_writes() == []
    state = ready.state_home / "sdlc-foundry"
    assert state.is_dir() and not [p for p in state.glob(".doctor-unattended-*")]       # the write test file is removed again


def test_doctor_without_the_flag_prints_the_rows_it_printed_before_ac_262_4(ready, capsys, monkeypatch):  # AC-262.4
    monkeypatch.setattr(doctor, "run_checks", lambda repo, *a, **k: [doctor.check("ok", "only row", "x")])
    assert "claude credential" in run(ready, capsys)[1].out and "only row" not in run(ready, capsys)[1].out
    assert doctor.main(["--repo", str(ready.repo)]) == 0
    out = capsys.readouterr().out
    assert "only row" in out and "claude credential" not in out and "budget mode" not in out


# ---------------- AC-262.5: what each row judges ----------------

def test_the_claude_row_fails_without_both_variables_and_passes_with_either_ac_262_5(ready, capsys, monkeypatch):  # AC-262.5
    monkeypatch.delenv("CLAUDE_CODE_OAUTH_TOKEN")
    _, rows = rows_of(ready, capsys)
    r = row(rows, "claude credential")
    assert r["status"] == "fail" and "CLAUDE_CODE_OAUTH_TOKEN" in r["detail"] and "ANTHROPIC_API_KEY" in r["detail"] and r["fix"]
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-key")
    _, rows = rows_of(ready, capsys)
    r = row(rows, "claude credential")
    assert r["status"] == "ok" and "ANTHROPIC_API_KEY" in r["detail"] and "sk-ant-key" not in r["detail"]


def test_a_github_token_that_authenticates_is_ok_and_one_that_does_not_fails_ac_262_5(ready, capsys, monkeypatch):  # AC-262.5
    _, rows = rows_of(ready, capsys)
    r = row(rows, "github credential")
    assert r["status"] == "ok" and "GH_TOKEN" in r["detail"] and "octo" in r["detail"]
    assert ready.api_calls and ready.api_calls[0] == ("GET", "/user", SECRETS[1])
    monkeypatch.setenv("GH_TOKEN", "ghp_rejected")
    rc, rows = rows_of(ready, capsys)
    r = row(rows, "github credential")
    assert rc != 0 and r["status"] == "fail" and "GH_TOKEN" in r["detail"] and r["fix"]


def test_github_token_is_the_second_candidate_ac_262_5(ready, capsys, monkeypatch):  # AC-262.5
    monkeypatch.delenv("GH_TOKEN")
    monkeypatch.setenv("GITHUB_TOKEN", SECRETS[1])
    _, rows = rows_of(ready, capsys)
    assert row(rows, "github credential")["status"] == "ok" and "GITHUB_TOKEN" in row(rows, "github credential")["detail"]


def test_without_any_github_credential_the_row_fails_and_no_request_is_made_ac_262_5(ready, capsys, monkeypatch):  # AC-262.5
    monkeypatch.delenv("GH_TOKEN")
    rc, rows = rows_of(ready, capsys)
    r = row(rows, "github credential")
    assert rc != 0 and r["status"] == "fail" and "no authenticated GitHub user or app" in r["detail"] and r["fix"]
    assert ready.api_calls == []


def test_a_connection_error_is_a_failed_candidate_not_a_crash_ac_262_5(ready, capsys, monkeypatch):  # AC-262.5
    def boom(*a, **k):
        raise OSError("network down")
    monkeypatch.setattr(ghapp, "api", boom)
    rc, rows = rows_of(ready, capsys)
    assert rc != 0 and row(rows, "github credential")["status"] == "fail" and "unreachable" in row(rows, "github credential")["detail"]


def test_the_state_row_fails_when_the_directory_cannot_be_written_ac_262_5(ready, capsys, monkeypatch, tmp_path):  # AC-262.5
    _, rows = rows_of(ready, capsys)
    r = row(rows, "state directory")
    assert r["status"] == "ok" and str(ready.state_home / "sdlc-foundry") in r["detail"]
    blocker = tmp_path / "a-file"
    blocker.write_text("not a directory")
    monkeypatch.setenv("XDG_STATE_HOME", str(blocker))                        # `<file>/sdlc-foundry` can be neither created nor written
    rc, rows = rows_of(ready, capsys)
    r = row(rows, "state directory")
    assert rc != 0 and r["status"] == "fail" and r["fix"] and "XDG_STATE_HOME" in r["fix"]


@pytest.mark.skipif(os.geteuid() == 0, reason="root can write anywhere")
def test_a_read_only_state_directory_fails_ac_262_5(ready, capsys, monkeypatch, tmp_path):  # AC-262.5
    home = tmp_path / "ro-state"
    (home / "sdlc-foundry").mkdir(parents=True)
    (home / "sdlc-foundry").chmod(0o500)
    monkeypatch.setenv("XDG_STATE_HOME", str(home))
    try:
        _, rows = rows_of(ready, capsys)
    finally:
        (home / "sdlc-foundry").chmod(0o750)
    assert row(rows, "state directory")["status"] == "fail"


def test_the_notification_row_fails_when_only_desktop_is_in_use_ac_262_5(ready, capsys):  # AC-262.5
    write_notify(ready, only_desktop())
    rc, rows = rows_of(ready, capsys)
    r = row(rows, "notification channel")
    assert rc != 0 and r["status"] == "fail" and "desktop" in r["detail"] and "notify.yaml" in r["fix"]


def test_the_notification_row_is_ok_with_github_and_fails_for_a_broken_file_ac_262_5(ready, capsys):  # AC-262.5
    _, rows = rows_of(ready, capsys)
    assert row(rows, "notification channel")["status"] == "ok" and "github" in row(rows, "notification channel")["detail"]
    p = ready.tmp / "config" / "sdlc-foundry" / "notify.yaml"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("events: [unclosed\n")
    _, rows = rows_of(ready, capsys)
    assert row(rows, "notification channel")["status"] == "fail" and "notify.yaml" in row(rows, "notification channel")["detail"]


def test_slack_counts_only_with_a_channel_and_its_webhook_ac_262_5(ready, capsys, monkeypatch):  # AC-262.5
    doc = only_desktop()
    for e in doc["events"].values():
        e["slack"] = "instant"
    doc["slack"] = {"channels": ["#shop-dev"]}
    write_notify(ready, doc)
    monkeypatch.delenv("CPLAT_SLACK_WEBHOOK_SHOP_DEV", raising=False)
    _, rows = rows_of(ready, capsys)
    assert row(rows, "notification channel")["status"] == "fail" and "webhook" in row(rows, "notification channel")["detail"]
    monkeypatch.setenv("CPLAT_SLACK_WEBHOOK_SHOP_DEV", "https://hooks.slack.test/services/T/B/X")
    _, rows = rows_of(ready, capsys)
    r = row(rows, "notification channel")
    assert r["status"] == "ok" and "slack" in r["detail"] and "hooks.slack.test" not in r["detail"]


def test_the_budget_row_fails_without_a_policy_file_ac_262_5(ready, capsys):  # AC-262.5
    (ready.repo / ".platform" / "dispatch.yml").unlink()
    rc, rows = rows_of(ready, capsys)
    r = row(rows, "budget mode")
    assert rc != 0 and r["status"] == "fail" and r["fix"]


def test_the_budget_row_fails_for_an_invalid_policy_ac_262_5(ready, capsys):  # AC-262.5
    ready.policy_text("slots: 0\n")
    _, rows = rows_of(ready, capsys)
    assert row(rows, "budget mode")["status"] == "fail" and "slots" in row(rows, "budget mode")["detail"]


def test_mode_plan_needs_the_oauth_token_and_mode_cost_does_not_ac_262_5(ready, capsys, monkeypatch):  # AC-262.5
    monkeypatch.delenv("CLAUDE_CODE_OAUTH_TOKEN")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-key")
    rc, rows = rows_of(ready, capsys)
    r = row(rows, "budget mode")
    assert rc != 0 and r["status"] == "fail" and "CLAUDE_CODE_OAUTH_TOKEN" in r["detail"] and "cost" in r["fix"]
    assert row(rows, "claude credential")["status"] == "ok"
    ready.policy(slots=1, budget={"mode": "cost", "usd_per_day": 5})
    rc, rows = rows_of(ready, capsys)
    assert rc == 0 and row(rows, "budget mode")["status"] == "ok" and "budget.mode: cost" in row(rows, "budget mode")["detail"]


# ---------------- AC-262.5: the GitHub App candidates ----------------

APP_PEM = "-----BEGIN PRIVATE KEY-----\nsecret-pem-body\n-----END PRIVATE KEY-----\n"


def app_only(w, monkeypatch, app_status=200):
    """No token: the machine has only a GitHub App. `GET /app` answers `app_status` for the app JWT."""
    monkeypatch.delenv("GH_TOKEN")
    calls = []

    def api(method, path, *, bearer, body=None):
        calls.append((method, path, bearer))
        if path == "/app" and bearer == "app-jwt":
            return (200, {"slug": "shop-app"}) if app_status == 200 else (401, {"message": "A JSON web token could not be decoded"})
        return 401, {"message": "Bad credentials"}
    monkeypatch.setattr(ghapp, "api", api)
    monkeypatch.setattr(ghapp, "jwt", lambda app_id, pem, now: "app-jwt")
    return calls


def test_an_app_from_the_environment_that_authenticates_is_ok_ac_262_5(ready, capsys, monkeypatch):  # AC-262.5
    calls = app_only(ready, monkeypatch)
    monkeypatch.setenv("PLATFORM_APP_ID", "12345")
    monkeypatch.setenv("PLATFORM_APP_PRIVATE_KEY", APP_PEM)
    rc, out = run(ready, capsys, "--json")
    rows = json.loads(out.out)
    r = row(rows, "github credential")
    assert r["status"] == "ok" and "shop-app" in r["detail"] and r["fix"] is None
    assert ("GET", "/app", "app-jwt") in calls and "secret-pem-body" not in out.out + out.err
    assert rc == 0 and all(x["status"] == "ok" for x in rows)                    # a machine whose only credential is an App is ready


def test_an_app_from_the_environment_that_is_rejected_fails_ac_262_5(ready, capsys, monkeypatch):  # AC-262.5
    app_only(ready, monkeypatch, app_status=401)
    monkeypatch.setenv("PLATFORM_APP_ID", "12345")
    monkeypatch.setenv("PLATFORM_APP_PRIVATE_KEY", APP_PEM)
    rc, out = run(ready, capsys, "--json")
    r = row(json.loads(out.out), "github credential")
    assert rc != 0 and r["status"] == "fail" and r["fix"]
    assert "secret-pem-body" not in out.out + out.err


def test_the_stored_app_of_the_origin_owner_is_the_last_candidate_ac_262_5(ready, capsys, monkeypatch):  # AC-262.5
    calls = app_only(ready, monkeypatch)
    asked = []
    stored = ghapp.StoredApp("acme", "777", "acme-app", 5, APP_PEM)
    monkeypatch.setattr(ghapp, "stored", lambda owner: asked.append(owner) or (stored if owner == "acme" else None))
    rc, out = run(ready, capsys, "--json")
    rows = json.loads(out.out)
    assert asked and asked[0] == "acme"                                          # the owner of the repo's origin
    assert row(rows, "github credential")["status"] == "ok" and ("GET", "/app", "app-jwt") in calls
    assert rc == 0 and "secret-pem-body" not in out.out + out.err


def test_no_stored_app_and_no_token_fails_ac_262_5(ready, capsys, monkeypatch):  # AC-262.5
    app_only(ready, monkeypatch)
    monkeypatch.setattr(ghapp, "stored", lambda owner: None)
    rc, rows = rows_of(ready, capsys)
    assert rc != 0 and row(rows, "github credential")["status"] == "fail"


# ---------------- AC-262.5: the email channel ----------------

def email_only(w, **email):
    doc = only_desktop()
    for e in doc["events"].values():
        e["email"] = "instant"
    doc["email"] = email
    write_notify(w, doc)


def test_email_with_to_from_and_host_is_a_usable_channel_ac_262_5(ready, capsys):  # AC-262.5
    email_only(ready, to="me@example.test", **{"from": "cplat@example.test"}, host="smtp.example.test")
    rc, rows = rows_of(ready, capsys)
    r = row(rows, "notification channel")
    assert rc == 0 and r["status"] == "ok" and "email" in r["detail"]


@pytest.mark.parametrize("left_out", ["to", "from", "host"])
def test_email_missing_a_field_is_not_usable_ac_262_5(ready, capsys, left_out):  # AC-262.5
    email = {"to": "me@example.test", "from": "cplat@example.test", "host": "smtp.example.test"}
    del email[left_out]
    email_only(ready, **email)
    rc, rows = rows_of(ready, capsys)
    r = row(rows, "notification channel")
    assert rc != 0 and r["status"] == "fail" and r["fix"]
