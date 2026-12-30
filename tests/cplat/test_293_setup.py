"""Spec 293 acceptance tests: `cplat platform app setup` (AC-293.1 the six permissions of a new App, the permission step of an
existing one; AC-293.7 the full login for the whole run).

Seams as in spec 242 (`ghapp_setup.open_browser`, `wait_code`, `gh`, `ghapp.api`); the fake GitHub is FakeApp (support_293)."""
import re
import subprocess
import time

import pytest

import support_242 as s
import support_293 as t
from support_242 import OWNER, SLUG
from support_293 import NEW_PERMS, OLD_PERMS
from test_ghapp_setup import World, selected_line

REAL_GH = s.mod("ghapp_setup").gh
PERM_LINE = "permissions: contents=write, pull_requests=write, issues=write, metadata=read, checks=read, actions=read"


def make(tmp_path, monkeypatch, capsys, granted=None, **kw):
    w = World(tmp_path, monkeypatch, capsys, **kw)
    w.fake = t.FakeApp(kind=w.kind, installed=False, selected=set(), granted=dict(granted or NEW_PERMS)).install(monkeypatch)
    clock = {"t": 0.0}
    real_time, real_mono = time.time, time.monotonic
    monkeypatch.setattr(time, "sleep", lambda secs: clock.__setitem__("t", clock["t"] + secs))
    monkeypatch.setattr(time, "time", lambda: real_time() + clock["t"])
    monkeypatch.setattr(time, "monotonic", lambda: real_mono() + clock["t"])
    return w


@pytest.fixture
def w(tmp_path, monkeypatch, capsys):
    return make(tmp_path, monkeypatch, capsys)


def grant_on_permissions_page(w, monkeypatch):
    """The person opens the permissions page, grants the two permissions and accepts them on the installation."""
    setup = s.mod("ghapp_setup")

    def browser(url):
        w._open_browser(url)
        if url.rstrip("/").endswith("/permissions"):
            w.fake.granted = dict(NEW_PERMS)
    monkeypatch.setattr(setup, "open_browser", browser)


# ---------------- AC-293.1: a new App ----------------

def test_the_manifest_asks_for_exactly_the_six_permissions(w):  # AC-293.1
    w.setup()
    manifest, _ = w.manifest()
    assert manifest["default_permissions"] == NEW_PERMS and manifest["public"] is False and manifest["name"] == "acme-cplat"


def test_a_new_app_prints_the_granted_permissions_after_the_installation_line(w):  # AC-293.1
    code, out, err = w.setup()
    assert code == 0, out + err
    lines = out.splitlines()
    assert lines[1] == "installation: acme (selected repositories)"
    assert lines[2] == PERM_LINE
    assert w.wanted <= selected_line(out)
    assert len(w.browser) == 2


def test_a_second_run_with_all_permissions_opens_no_browser_and_creates_no_app(w):  # AC-293.1
    assert w.setup()[0] == 0
    w.browser.clear()
    converted = list(w.fake.converted)
    code, out, err = w.setup()
    assert code == 0, out + err
    assert w.browser == [] and w.fake.converted == converted
    assert PERM_LINE in out.splitlines()


def test_an_existing_app_with_all_permissions_lists_the_selected_repos_without_a_browser(w):  # AC-293.1
    w.with_app_stored({w.holder})
    code, out, err = w.setup()
    assert code == 0, out + err
    assert w.browser == []
    assert PERM_LINE in out.splitlines() and w.wanted <= selected_line(out)


def test_a_selection_that_must_grow_opens_the_browser_once_for_the_installation_not_the_permissions(w):  # AC-293.1
    w.with_app_stored({w.holder, "acme/shop-api"})
    w.refuse = {"acme/shop-web"}               # the API refuses this add: the owner grants it on the installation page
    code, out, err = w.setup()
    assert code == 0, out + err
    assert len(w.browser) == 1
    assert "installations" in w.browser[0] and not w.browser[0].rstrip("/").endswith("/permissions")
    assert "acme/shop-web" in w.fake.selected and PERM_LINE in out.splitlines()


def test_a_selection_that_grows_by_the_api_needs_no_browser(w):  # AC-293.1
    w.with_app_stored({w.holder})
    code, out, err = w.setup()
    assert code == 0, out + err
    assert {*t.COMPONENTS} <= w.fake.selected and w.browser == [] and PERM_LINE in out.splitlines()


# ---------------- AC-293.1: an existing App without the two permissions ----------------

def test_a_missing_permission_is_named_and_the_permissions_page_opens_once(w, monkeypatch):  # AC-293.1
    w.with_app_stored({w.holder, *t.COMPONENTS})
    w.fake.granted = dict(OLD_PERMS)
    grant_on_permissions_page(w, monkeypatch)
    code, out, err = w.setup()
    assert code == 0, out + err
    assert len(w.browser) == 1 and w.browser[0].rstrip("/").endswith("/permissions")
    (lacks,) = [ln for ln in out.splitlines() if "lacks checks=read, actions=read" in ln]
    assert lacks.startswith("permissions: acme-cplat lacks checks=read, actions=read; grant them at ")
    assert "accept them at " in lacks
    assert PERM_LINE in out.splitlines()
    assert w.fake.converted == []


def test_a_gap_that_stays_fails_the_run_but_the_selection_still_runs(w, monkeypatch):  # AC-293.1
    w.with_app_stored({w.holder})
    w.fake.granted = dict(OLD_PERMS)
    code, out, _ = w.setup()
    assert code == 1
    (line,) = [ln for ln in out.splitlines() if ln.startswith("permissions: failed: ")]
    assert line.startswith("permissions: failed: acme-cplat lacks checks=read, actions=read; fix: grant them at ")
    assert line.endswith("and run cplat platform app setup again")
    assert w.line_of(out, w.holder) == f"{w.holder}: selected, credentials set"
    assert {*t.COMPONENTS} <= w.fake.selected
    assert len([u for u in w.browser if u.rstrip("/").endswith("/permissions")]) == 1


# ---------------- AC-293.7: the whole run uses the full login ----------------

def test_every_gh_call_of_setup_carries_the_full_login_and_the_step_is_said_once(w, monkeypatch, capsys):  # AC-293.7
    monkeypatch.setattr(s.mod("ghapp_setup"), "gh", REAL_GH)
    monkeypatch.setenv("CPLAT_GH_ACCESS", f"limited:{t.SYSTEM}")
    monkeypatch.setenv("CPLAT_APP_REPOS", ",".join(t.REPOS))
    seen = []
    real_run = subprocess.run

    def fake_run(cmd, input=None, env=None, **kw):
        if cmd[0] != "gh":
            return real_run(cmd, input=input, env=env, **kw)
        seen.append((env or {}).get("CPLAT_GH_LOGIN") == "1" or __import__("os").environ.get("CPLAT_GH_LOGIN") == "1")
        out = w._gh(cmd[1:], input)
        return subprocess.CompletedProcess(cmd, 0, out, "")
    monkeypatch.setattr(subprocess, "run", fake_run)
    code, out, err = w.setup()
    assert code == 0, out + err
    assert seen and all(seen)
    assert err.count(f"using your full GitHub login: set up the GitHub App {OWNER}-cplat") == 1
