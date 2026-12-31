"""Spec 293 acceptance tests: doctor's `github app` row and `cplat component ship start` (AC-293.2 a warning, never a failure, for an
App without Checks and Actions read; AC-293.4 a limited session's unreadable credential lists do not fail the row).

Seams as in spec 242 (test_doctor_app): `doctor_delivery.listed`, `ghapp.api` (FakeApp of support_293)."""
import pytest

import ship
import support_242 as s
import support_293 as t
from support_242 import GITOPS, HOLDER
from support_293 import FakeApp, NEW_PERMS, OLD_PERMS
from test_doctor_app import CREDS, Doctor, full
from test_ship import repo  # noqa: F401  (fixture)
from test_ship_checks import gh  # noqa: F401  (fixture)

FIX = f"cplat platform app setup in {GITOPS}"


def doctor(tmp_path, monkeypatch, granted, repo=None):
    d = Doctor(tmp_path, monkeypatch, repo=repo)
    d.fake = FakeApp(selected={HOLDER, GITOPS, s.OTHER_GITOPS}, granted=dict(granted)).install(monkeypatch)
    full(d)
    return d


def test_an_app_without_checks_and_actions_read_is_a_warning_naming_them_and_the_setup(tmp_path, monkeypatch):  # AC-293.2
    d = doctor(tmp_path, monkeypatch, OLD_PERMS)
    assert d.app_row() == {"status": "warn", "name": "github app",
                           "detail": "acme-cplat lacks checks=read, actions=read, which limited GitHub access needs", "fix": FIX}


def test_an_app_with_all_six_permissions_is_ok(tmp_path, monkeypatch):  # AC-293.2
    d = doctor(tmp_path, monkeypatch, NEW_PERMS)
    r = d.app_row()
    assert r["status"] == "ok" and r["detail"] == f"acme-cplat is installed and selects {HOLDER}"
    assert s.mod("ghapp").missing_permissions(d.fake.granted, s.mod("ghapp").NEW_PERMISSIONS) == {}


def test_the_doctor_mint_of_a_limited_session_never_asks_for_the_full_login(tmp_path, monkeypatch, capsys):  # AC-293.7
    ghaccess = s.mod("ghaccess")
    monkeypatch.setenv("CPLAT_GH_ACCESS", "limited:shop")
    monkeypatch.delenv("CPLAT_GH_LOGIN", raising=False)
    assert ghaccess.limited() == "shop"

    def refuse(*a, **k):
        raise AssertionError("the full login was asked for")
    monkeypatch.setattr(ghaccess, "full_login", refuse)
    monkeypatch.setattr(ghaccess, "full_login_scope", refuse)
    d = doctor(tmp_path, monkeypatch, NEW_PERMS)
    assert d.app_row()["status"] == "ok"
    assert "CPLAT_GH_LOGIN" not in __import__("os").environ and "using your full GitHub login" not in capsys.readouterr().err


def test_a_unit_style_token_of_the_old_app_still_mints_while_doctor_warns(tmp_path, monkeypatch):  # AC-293.2
    d = doctor(tmp_path, monkeypatch, OLD_PERMS)
    ghapp = s.mod("ghapp")
    tok = ghapp.mint(s.APP_ID, s.rsa_key().pkcs1, [HOLDER], ghapp.PURPOSES["unit"].permissions, holder=HOLDER,
                     optional=ghapp.UNIT_OPTIONAL)
    assert tok.value.startswith("ghs_") and d.app_row()["status"] == "warn"


@pytest.fixture
def start(repo, gh, tmp_path, monkeypatch):  # noqa: F811
    (repo / ".platform-app.yml").write_text(f"gitops_apps:\n  - {GITOPS}\n")
    gh.secrets = []
    return doctor(tmp_path, monkeypatch, OLD_PERMS, repo=repo)


def test_ship_start_does_not_refuse_because_of_the_missing_permissions(start, repo):  # AC-293.2
    assert start.app_row()["status"] == "warn"
    assert ship.start(repo, "7", True)["phase"] == "build"


def test_credential_lists_github_refuses_do_not_fail_the_row(tmp_path, monkeypatch):  # AC-293.4
    d = doctor(tmp_path, monkeypatch, NEW_PERMS)
    d.listing = {"secret": None, "variable": None}
    r = d.app_row()
    assert r["status"] == "ok" and r["detail"] == f"acme-cplat is installed and selects {HOLDER}"


def test_credential_lists_that_are_empty_still_fail_the_row(tmp_path, monkeypatch):  # AC-293.4
    d = doctor(tmp_path, monkeypatch, NEW_PERMS)
    d.creds()
    r = d.app_row()
    assert r["status"] == "fail" and all(n in r["detail"] for n in CREDS)
    d.listing = {"secret": None, "variable": {}}            # one list refused, the other empty: still a failure
    assert d.app_row()["status"] == "fail"
    d.listing = {"secret": None, "variable": None}
    assert d.app_row()["status"] == "ok"


def test_ship_start_goes_on_when_the_credential_lists_are_unreadable(start, repo):  # AC-293.4
    start.fake.granted = dict(NEW_PERMS)
    start.listing = {"secret": None, "variable": None}
    assert ship.start(repo, "7", True)["phase"] == "build"
