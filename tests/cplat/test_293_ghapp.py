"""Spec 293 acceptance tests: `ghapp` (AC-293.1 the six permissions; AC-293.2 units and CI keep working with an App from before the
change; AC-293.4/293.5/293.6 the session token, the credential helper, the cache beyond 60 minutes, the failed mint without fallback).

Seams: `ghapp.api` / `ghapp.now` (FakeApp of support_293). Nothing reaches GitHub."""
import datetime as dt
import io
import stat
import sys

import pytest

import support_242 as s
import support_293 as t
from support_242 import APP_ID, GITOPS, HOLDER, OWNER
from support_293 import NEW_PERMS, OLD_PERMS, World
from waiting import with_prelude

NEW_ONLY = {"checks": "read", "actions": "read"}


@pytest.fixture
def w(tmp_path, monkeypatch):
    return World(tmp_path, monkeypatch)


def token_env(w, repos=t.REPOS, purpose=None):
    w.mp.setenv("CPLAT_APP_OWNER", OWNER)
    w.mp.setenv("CPLAT_APP_REPOS", ",".join(repos))
    w.mp.setenv("CPLAT_APP_CACHE", str(w.tmp / "cache" / "token.json"))
    w.mp.setenv("GITHUB_REPOSITORY", GITOPS)
    if purpose:
        w.mp.setenv("CPLAT_APP_PURPOSE", purpose)


def run_token(capsys, *args):
    ghapp = s.mod("ghapp")
    capsys.readouterr()
    code = ghapp.main(["token", *args, "--print"])
    out = capsys.readouterr()
    return code, out.out, out.err


# ---------------- AC-293.1: the permission set ----------------

def test_the_app_permissions_are_the_six_of_the_criterion():  # AC-293.1
    ghapp = s.mod("ghapp")
    assert ghapp.APP_PERMISSIONS == NEW_PERMS
    assert ghapp.NEW_PERMISSIONS == NEW_ONLY


def session_perms() -> dict:
    purpose = s.mod("ghapp").PURPOSES.get("session")
    assert purpose is not None, "ghapp.PURPOSES has no 'session' purpose"
    return purpose.permissions


def test_the_session_purpose_requires_every_permission_but_metadata():  # AC-293.1
    assert session_perms() == {"contents": "write", "pull_requests": "write", "issues": "write",
                                                     "checks": "read", "actions": "read"}


def test_write_satisfies_read_when_permissions_are_compared():  # AC-293.1
    ghapp = s.mod("ghapp")
    assert ghapp.missing_permissions({"checks": "write"}, {"checks": "read"}) == {}
    assert ghapp.missing_permissions(OLD_PERMS, NEW_PERMS) == NEW_ONLY


# ---------------- AC-293.2: an App from before the change ----------------

def test_a_unit_token_of_an_old_app_is_minted_without_the_new_permissions(w, capsys):  # AC-293.2
    w.fake.granted = dict(OLD_PERMS)
    token_env(w, repos=[GITOPS, HOLDER])
    code, out, err = run_token(capsys, "--purpose", "unit")
    assert code == 0, err
    (request,) = w.fake.posts()
    assert request["permissions"] == {"contents": "write", "pull_requests": "write", "issues": "write"}
    assert out.strip().startswith("ghs_")
    assert s.mod("ghapp").UNIT_OPTIONAL == NEW_ONLY          # the old App works because the two are optional, not dropped


def test_a_unit_token_of_a_new_app_also_reads_checks_and_actions(w, capsys):  # AC-293.2
    token_env(w, repos=[GITOPS, HOLDER])
    code, out, err = run_token(capsys, "--purpose", "unit")
    assert code == 0, err
    assert w.fake.posts()[0]["permissions"] == {"contents": "write", "pull_requests": "write", "issues": "write", **NEW_ONLY}


def test_mint_adds_only_the_optional_permissions_the_installation_grants(w):  # AC-293.2
    ghapp = s.mod("ghapp")
    base = {"contents": "write"}
    w.fake.granted = dict(OLD_PERMS)
    tok = ghapp.mint(APP_ID, s.rsa_key().pkcs1, [HOLDER], base, holder=HOLDER, optional=NEW_ONLY)
    assert w.fake.posts()[-1]["permissions"] == base
    assert tok.granted == OLD_PERMS
    w.fake.granted = dict(NEW_PERMS)
    ghapp.mint(APP_ID, s.rsa_key().pkcs1, [HOLDER], base, holder=HOLDER, optional=NEW_ONLY)
    assert w.fake.posts()[-1]["permissions"] == {**base, **NEW_ONLY}


def test_a_ci_token_of_an_old_app_is_minted_as_before(w, tmp_path, monkeypatch, capsys):  # AC-293.2
    w.fake.granted = dict(OLD_PERMS)
    w.fake.selected |= {s.OTHER_GITOPS}
    repo = s.component_repo(tmp_path / "svc")
    s.app_env(monkeypatch, holder=HOLDER)
    code, out = s.run_token(capsys, "pin-dev", repo)
    assert code == 0, out
    assert w.fake.posts()[0]["permissions"] == {"contents": "write", "pull_requests": "write"}
    assert "actions" not in s.mod("ghapp").PURPOSES["pin-dev"].permissions and s.mod("ghapp").NEW_PERMISSIONS == NEW_ONLY


# ---------------- AC-293.4: the session token ----------------

def test_a_session_token_names_only_the_repos_of_the_system_with_all_permissions(w, capsys):  # AC-293.4
    token_env(w, purpose="session")
    code, out, err = run_token(capsys, "--purpose", "session")
    assert code == 0, err
    (request,) = w.fake.posts()
    assert sorted(request["repositories"]) == ["shop-api", "shop-gitops", "shop-web"]
    assert request["permissions"] == session_perms()


def test_a_session_token_is_minted_again_after_the_hour(w, capsys):  # AC-293.4
    token_env(w, purpose="session")
    assert run_token(capsys, "--purpose", "session")[0] == 0
    assert run_token(capsys, "--purpose", "session")[0] == 0
    assert len(w.fake.posts()) == 1                       # the cache serves the second call
    w.fake.clock = w.fake.clock + dt.timedelta(minutes=61)
    code, out, err = run_token(capsys, "--purpose", "session")
    assert code == 0, err
    assert len(w.fake.posts()) == 2


def test_the_git_credential_helper_hands_out_the_session_token(w, monkeypatch, capsys):  # AC-293.4
    token_env(w, purpose="session")
    monkeypatch.setattr(sys, "stdin", io.StringIO("protocol=https\nhost=github.com\n\n"))
    capsys.readouterr()
    assert s.mod("ghapp").main(["git-credential", "get"]) == 0
    out = capsys.readouterr().out
    assert "username=x-access-token" in out and f"password={w.fake.minted[0]['token']}" in out
    assert w.fake.posts()[0]["permissions"] == session_perms()


def test_the_credential_helper_hands_the_request_to_the_real_gh_for_the_full_login(w, monkeypatch, capsys, tmp_path):  # AC-293.7
    fake_gh = tmp_path / "real-gh"
    fake_gh.write_text(with_prelude('#!/bin/sh\ncat >/dev/null\necho "username=person"\necho "password=full-login-secret"\nexit 0\n'))
    fake_gh.chmod(fake_gh.stat().st_mode | stat.S_IXUSR)
    token_env(w, purpose="session")
    monkeypatch.setenv("CPLAT_GH_LOGIN", "1")
    monkeypatch.setenv("CPLAT_REAL_GH", str(fake_gh))
    monkeypatch.setattr(sys, "stdin", io.StringIO("protocol=https\nhost=github.com\n\n"))
    capsys.readouterr()
    assert s.mod("ghapp").main(["git-credential", "get"]) == 0
    assert "password=full-login-secret" in capsys.readouterr().out
    assert w.fake.posts() == []


def test_the_full_login_helper_without_the_real_gh_says_so(w, monkeypatch, capsys):  # AC-293.7
    token_env(w, purpose="session")
    monkeypatch.setenv("CPLAT_GH_LOGIN", "1")
    monkeypatch.setattr(sys, "stdin", io.StringIO("protocol=https\nhost=github.com\n\n"))
    capsys.readouterr()
    assert s.mod("ghapp").main(["git-credential", "get"]) == 1
    assert "git credential: CPLAT_GH_LOGIN is set but the real gh is unknown" in capsys.readouterr().err


# ---------------- AC-293.6: a mint that fails never falls back ----------------

def test_a_session_token_of_an_old_app_is_refused_naming_the_missing_permissions(w, capsys):  # AC-293.6
    ghapp = s.mod("ghapp")
    w.fake.granted = dict(OLD_PERMS)
    token_env(w, purpose="session")
    code, out, err = run_token(capsys, "--purpose", "session")
    assert code == 1 and out == ""
    assert err.strip() == s.error_line(GITOPS, "permission missing")
    assert w.fake.posts() == []
    with pytest.raises(ghapp.AppError) as e:
        ghapp.mint(APP_ID, s.rsa_key().pkcs1, [GITOPS], session_perms(), holder=GITOPS)
    assert e.value.reason == "permission missing" and e.value.missing == NEW_ONLY


@pytest.mark.parametrize("breakage,reason", [("uninstalled", "App uninstalled"), ("unselected", "repo not selected"),
                                             ("key", "key rejected")])
def test_a_failed_session_mint_prints_the_242_line_and_no_credentials(w, monkeypatch, capsys, breakage, reason):  # AC-293.6
    if breakage == "uninstalled":
        w.fake.installed = False
    elif breakage == "unselected":
        w.fake.selected.discard("acme/shop-web")
    else:
        w.fake.key_ok = False
    token_env(w, purpose="session")
    code, out, err = run_token(capsys, "--purpose", "session")
    assert code == 1 and out == ""
    assert reason in err and "cplat platform doctor" in err
    monkeypatch.setattr(sys, "stdin", io.StringIO("protocol=https\nhost=github.com\n\n"))
    capsys.readouterr()
    assert s.mod("ghapp").main(["git-credential", "get"]) == 1
    cap = capsys.readouterr()
    assert "password=" not in cap.out and reason in cap.err


def test_no_key_on_this_machine_fails_the_session_token(w, monkeypatch, capsys):  # AC-293.6
    monkeypatch.setattr(s.mod("ghapp"), "stored", lambda owner: None)
    token_env(w, purpose="session")
    code, out, err = run_token(capsys, "--purpose", "session")
    assert code == 1 and "key missing" in err
    assert w.fake.posts() == []
