"""Spec 242 acceptance tests: doctor's `github app` check, the replaced secrets and `cplat component ship start` (AC-242.7).

Seams replaced: `doctor_delivery.listed` (what the API lists as set), `ghapp.api` / `ghapp.now` (the fake GitHub of support_242),
`tokens.open_app_issues`; the host key store is a temporary XDG_CONFIG_HOME. Nothing reaches GitHub."""
import pytest

import core
import ship
import support_242 as s
from support_242 import GITOPS, HOLDER, OTHER_GITOPS
from support_293 import FakeApp
from test_ship import repo  # noqa: F401  (fixture)
from test_ship_checks import gh  # noqa: F401  (fixture)

REPLACED = ("GITOPS_TOKEN", "SERVICE_REPOS_READ_TOKEN", "ALERTS_TOKEN", "SYSTEMS_TOKEN", "PACKAGES_READ_TOKEN")
ALT = f"cplat platform app setup in {GITOPS}: a GitHub App replaces this token"
CREDS = ("PLATFORM_APP_ID", "PLATFORM_APP_PRIVATE_KEY")


class Doctor:
    def __init__(self, tmp_path, monkeypatch, repo=None):
        self.mp = monkeypatch
        self.repo = repo or s.origin(s.component_repo(tmp_path / "svc"), HOLDER)
        self.fake = FakeApp(selected={HOLDER, GITOPS, OTHER_GITOPS}).install(monkeypatch)
        self.listing: dict[str, dict] = {"secret": {}, "variable": {}}
        self.issues: list = []
        monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
        monkeypatch.setattr(s.mod("doctor_delivery"), "listed", lambda host, slug, kind: self.listing.get(kind))
        monkeypatch.setattr(s.mod("tokens"), "open_app_issues", lambda slug: list(self.issues), raising=False)
        self.app_permissions: str | None = None     # what `gh api apps/<app> --jq .permissions` prints; None = unreadable
        monkeypatch.setattr(s.mod("doctor_delivery"), "_api", lambda host, path, jq: self.app_permissions)

    def creds(self, *which):
        self.listing["variable"] = {"PLATFORM_APP_ID": {"repo"}} if "PLATFORM_APP_ID" in which else {}
        self.listing["secret"] = {**{n: {"repo"} for n in self.set_secrets}, **({"PLATFORM_APP_PRIVATE_KEY": {"repo"}} if "PLATFORM_APP_PRIVATE_KEY" in which else {})}

    set_secrets: tuple = ()

    def set(self, *names):
        self.set_secrets = names
        self.listing["secret"] = {**{n: {"repo"} for n in names}, **{k: v for k, v in self.listing["secret"].items() if k in CREDS}}

    def store_key(self):
        ghapp = s.mod("ghapp")
        ghapp.store(ghapp.StoredApp(owner="acme", app_id=s.APP_ID, slug=s.SLUG, installation_id=s.INSTALLATION_ID, pem=s.rsa_key().pkcs1))

    def app_rows(self):
        out = s.mod("doctor_app").check_app(self.repo)
        return [] if not out else out if isinstance(out, list) else [out]

    def app_row(self):
        (r,) = self.app_rows()
        assert r["name"] == "github app"
        return r

    def apply(self, rows):
        return s.mod("doctor_app").apply(rows, self.repo)


@pytest.fixture
def d(tmp_path, monkeypatch):
    return Doctor(tmp_path, monkeypatch)


def row(name, status="fail", detail="not set", fix="gh secret set X -R acme/shop-api"):
    return {"status": status, "name": name, "detail": detail, "fix": fix}


def by_name(rows, name):
    return [r for r in rows if r["name"] == name]


def full(d):
    d.creds(*CREDS)
    d.store_key()


FIX = f"cplat platform app setup in {GITOPS}"


# ---------------- AC-242.7: the github app row ----------------

def test_the_row_is_ok_and_names_the_app_and_the_selected_repo(d):  # AC-242.7
    full(d)
    r = d.app_row()
    assert r["status"] == "ok" and r["detail"] == f"acme-cplat is installed and selects {HOLDER}"


def test_missing_credentials_in_this_repo_fail_naming_them(d):  # AC-242.7
    d.store_key()
    d.creds("PLATFORM_APP_PRIVATE_KEY")
    r = d.app_row()
    assert r["status"] == "fail" and r["detail"].startswith("credentials missing in this repo: ") and "PLATFORM_APP_ID" in r["detail"]
    assert "PLATFORM_APP_PRIVATE_KEY" not in r["detail"].split(": ", 1)[1] and r["fix"] == FIX
    d.creds("PLATFORM_APP_ID")
    r = d.app_row()
    assert "PLATFORM_APP_PRIVATE_KEY" in r["detail"] and "PLATFORM_APP_ID" not in r["detail"].split(": ", 1)[1]
    d.creds()
    r = d.app_row()
    assert all(n in r["detail"] for n in CREDS) and r["fix"] == FIX


def test_a_repo_the_app_does_not_select_fails_with_the_setup_fix(d):  # AC-242.7
    full(d)
    d.fake.selected.discard(HOLDER)
    r = d.app_row()
    assert r["status"] == "fail" and r["detail"] == f"{HOLDER} is not selected by acme-cplat" and r["fix"] == FIX


def test_an_app_that_is_not_installed_says_so(d):  # AC-242.7
    full(d)
    d.fake.installed = False
    r = d.app_row()
    assert r["status"] == "fail" and r["detail"] == "acme-cplat is not installed on acme" and r["fix"] == FIX


def test_a_rejected_key_fails_with_the_setup_fix(d):  # AC-242.7
    full(d)
    d.fake.key_ok = False
    r = d.app_row()
    assert r["status"] == "fail" and r["detail"] == "acme-cplat rejected the key" and r["fix"] == FIX


def test_a_missing_permission_fails_naming_it(d):  # AC-242.7
    full(d)
    d.fake.permission_ok = False
    r = d.app_row()
    assert r["status"] == "fail" and r["detail"].startswith("acme-cplat lacks a permission: ")
    assert "contents=write" in r["detail"] and r["fix"] == FIX


def test_the_first_failure_wins(d):  # AC-242.7
    d.store_key()
    d.creds("PLATFORM_APP_ID")
    d.fake.selected.discard(HOLDER)
    d.fake.key_ok = False
    assert d.app_row()["detail"].startswith("credentials missing in this repo: ")


def test_one_github_app_row_and_no_more(d):  # AC-242.7
    full(d)
    assert len(d.app_rows()) == 1


def test_without_the_key_the_apps_own_permissions_decide_the_warning(d):  # AC-293.2
    d.creds(*CREDS)
    d.app_permissions = '{"contents": "write", "metadata": "read"}'
    assert d.app_row() == {"status": "warn", "name": "github app", "fix": FIX,
                           "detail": "acme-cplat lacks checks=read, actions=read, which limited GitHub access needs"}
    d.app_permissions = '{"checks": "read", "actions": "write"}'
    assert d.app_row()["status"] == "ok"
    d.app_permissions = "not json"
    assert d.app_row()["status"] == "ok"


def test_without_the_key_on_this_host_the_open_issues_of_the_daily_check_speak(d):  # AC-242.7
    tokens = s.mod("tokens")
    d.creds(*CREDS)
    r = d.app_row()
    assert r["status"] == "ok" and r["detail"] == f"acme-cplat is installed and selects {HOLDER} (daily token check)"
    d.issues = [tokens.AppIssue(number=3, url="https://github.com/acme/shop-api/issues/3", holder=HOLDER, target=GITOPS,
                                purpose="pin-dev", reason="repo not selected")]
    r = d.app_row()
    assert r["status"] == "fail" and "not selected" in r["detail"] and r["fix"] == FIX
    d.issues = [tokens.AppIssue(number=4, url="u", holder=HOLDER, target=GITOPS, purpose="pin-dev", reason="key rejected")]
    assert d.app_row()["detail"] == "acme-cplat rejected the key"
    assert d.fake.calls == []


def test_a_repo_without_the_app_has_no_github_app_row(d):  # AC-242.7
    assert d.app_rows() == []


# ---------------- AC-242.7: the replaced secrets in App mode ----------------

def test_a_missing_replaced_secret_is_not_reported_in_a_repo_with_the_app(d):  # AC-242.7
    full(d)
    rows = [row(f"secret {n}") for n in REPLACED if n != "PACKAGES_READ_TOKEN"] + [row("tools", "ok", "fine", None)]
    out = d.apply(rows)
    assert [r["name"] for r in out if r["name"].startswith("secret ")] == []
    assert by_name(out, "tools")


def test_a_replaced_secret_that_is_still_set_is_a_warning_to_delete_it(d):  # AC-242.7
    full(d)
    d.set("GITOPS_TOKEN", "ALERTS_TOKEN")
    rows = [row("secret GITOPS_TOKEN", "ok", "set"), row("secret ALERTS_TOKEN", "ok", "set"), row("secret SYSTEMS_TOKEN")]
    out = d.apply(rows)
    for name in ("GITOPS_TOKEN", "ALERTS_TOKEN"):
        assert by_name(out, f"secret {name}") == [{"status": "warn", "name": f"secret {name}",
                                                   "detail": f"{name} is replaced by the GitHub App: gh secret delete {name} -R {HOLDER}",
                                                   "fix": f"gh secret delete {name} -R {HOLDER}"}]
    assert by_name(out, "secret SYSTEMS_TOKEN") == []


def test_delivery_and_issue_rows_of_a_replaced_secret_go_too(d):  # AC-242.7
    full(d)
    out = d.apply([row("secret GITOPS_TOKEN", "fail", "set but not delivered to workflows (checked 2026-12-10)")])
    assert by_name(out, "secret GITOPS_TOKEN") == []


def registry_repo(d, registry):
    s.wheels_repo(d.repo, "acme/lib-a")
    if registry == "npm":
        (d.repo / ".npmrc").write_text("@acme:registry=https://npm.pkg.github.com/\n")
    elif registry == "maven":
        (d.repo / "pom.xml").write_text("<project><url>https://maven.pkg.github.com/acme/x</url></project>\n")
    else:
        (d.repo / "nuget.config").write_text('<configuration><add key="gh" value="https://nuget.pkg.github.com/acme/index.json"/></configuration>\n')


@pytest.mark.parametrize("with_app", [True, False], ids=["with-app", "without-app"])
@pytest.mark.parametrize("registry", ["npm", "maven", "nuget"])
def test_a_repo_that_reads_a_registry_keeps_its_packages_token_row(d, registry, with_app):  # AC-242.7
    registry_repo(d, registry)
    if with_app:
        full(d)
    missing, ok = row("secret PACKAGES_READ_TOKEN"), row("secret PACKAGES_READ_TOKEN", "ok", "set")
    assert d.apply([dict(missing)]) == [missing]          # the failure with its `gh secret set` fix alone: no second line
    d.set("PACKAGES_READ_TOKEN")
    assert d.apply([dict(ok)]) == [ok]                    # OK, without the warning


# ---------------- AC-242.7: through doctor.run_checks ----------------

def run_checks(d, monkeypatch, *, gitops=(), service=(), alerts=(), packages=()):
    """`doctor.run_checks` with the checks that need the machine stubbed (as test_104_private_packages does); the old secret rows
    are the ones given."""
    import doctor
    import doctor_packages
    import gates
    import notify_config
    for name in ("check_tools", "check_gh", "check_docker", "check_kube", "check_kube_envs", "plugin_rows", "check_platform_source",
                 "check_session", "check_migration", "check_repo", "check_retro_schedule", "check_ci_runner"):
        monkeypatch.setattr(doctor, name, lambda *a, **k: [])
    monkeypatch.setattr(doctor, "check_run_store", lambda: doctor.check(doctor.OK, "run store", "stub"))
    monkeypatch.setattr(doctor, "check_gitops_token", lambda repo: list(gitops))
    monkeypatch.setattr(doctor, "check_service_repos_token", lambda repo: list(service))
    monkeypatch.setattr(doctor, "check_alerts_token", lambda repo: list(alerts))
    monkeypatch.setattr(doctor_packages, "check_packages_token", lambda repo: list(packages))
    monkeypatch.setattr(gates, "check_gates", lambda repo: [])
    monkeypatch.setattr(notify_config, "doctor_checks", lambda: [])
    return doctor.run_checks(d.repo)


def test_run_checks_shows_one_github_app_row_and_no_missing_replaced_secret(d, monkeypatch):  # AC-242.7
    full(d)
    out = run_checks(d, monkeypatch, gitops=[row("secret GITOPS_TOKEN")], service=[row("secret SERVICE_REPOS_READ_TOKEN", "warn")],
                     alerts=[row("secret ALERTS_TOKEN", "warn")])
    (app,) = by_name(out, "github app")
    assert app["status"] == "ok" and app["detail"] == f"acme-cplat is installed and selects {HOLDER}"
    assert [r["name"] for r in out if r["name"].startswith("secret ")] == []


def test_run_checks_warns_to_delete_a_replaced_secret_that_is_still_set(d, monkeypatch):  # AC-242.7
    full(d)
    d.set("GITOPS_TOKEN")
    out = run_checks(d, monkeypatch, gitops=[row("secret GITOPS_TOKEN", "ok", "set")])
    assert by_name(out, "secret GITOPS_TOKEN")[0]["detail"] == f"GITOPS_TOKEN is replaced by the GitHub App: gh secret delete GITOPS_TOKEN -R {HOLDER}"


def test_run_checks_fails_on_the_github_app_row_when_the_repo_is_not_selected(d, monkeypatch):  # AC-242.7
    full(d)
    d.fake.selected.discard(HOLDER)
    out = run_checks(d, monkeypatch, gitops=[row("secret GITOPS_TOKEN")])
    (app,) = by_name(out, "github app")
    assert app["status"] == "fail" and app["fix"] == FIX and by_name(out, "secret GITOPS_TOKEN") == []


def test_run_checks_without_the_app_reports_the_missing_secrets_with_the_second_line(d, monkeypatch):  # AC-242.7
    out = run_checks(d, monkeypatch, gitops=[row("secret GITOPS_TOKEN")], service=[row("secret SERVICE_REPOS_READ_TOKEN", "warn")],
                     alerts=[row("secret ALERTS_TOKEN", "warn")])
    assert by_name(out, "github app") == []
    for name, status in (("GITOPS_TOKEN", "fail"), ("SERVICE_REPOS_READ_TOKEN", "warn"), ("ALERTS_TOKEN", "warn")):
        (r,) = by_name(out, f"secret {name}")
        assert r["status"] == status and r["fix"] == "gh secret set X -R acme/shop-api" and r["alt"] == ALT


@pytest.mark.parametrize("with_app", [True, False], ids=["with-app", "without-app"])
def test_run_checks_keeps_the_packages_token_row_of_a_registry_repo(d, monkeypatch, with_app):  # AC-242.7
    registry_repo(d, "nuget")
    if with_app:
        full(d)
    missing = row("secret PACKAGES_READ_TOKEN")
    out = run_checks(d, monkeypatch, packages=[dict(missing)])
    assert by_name(out, "secret PACKAGES_READ_TOKEN") == [missing]


# ---------------- AC-242.7: the order of the failures ----------------

def test_a_repo_that_is_not_selected_is_named_before_a_missing_permission(d):  # AC-242.7
    full(d)
    d.fake.selected.discard(HOLDER)
    d.fake.permission_ok = False
    assert d.app_row()["detail"] == f"{HOLDER} is not selected by acme-cplat"


def test_a_rejected_key_is_named_before_a_missing_permission(d):  # AC-242.7
    full(d)
    d.fake.key_ok = False
    d.fake.permission_ok = False
    assert d.app_row()["detail"] == "acme-cplat rejected the key"


def test_the_issues_of_the_daily_check_are_read_in_the_same_order(d):  # AC-242.7
    tokens = s.mod("tokens")
    d.creds(*CREDS)

    def issue(n, reason):
        return tokens.AppIssue(number=n, url=f"u{n}", holder=HOLDER, target=GITOPS, purpose="pin-dev", reason=reason)

    d.issues = [issue(1, "permission missing"), issue(2, "key rejected"), issue(3, "repo not selected")]
    assert d.app_row()["detail"] == f"{HOLDER} is not selected by acme-cplat"
    d.issues = [issue(1, "permission missing"), issue(2, "key rejected")]
    assert d.app_row()["detail"] == "acme-cplat rejected the key"
    d.issues = [issue(1, "permission missing")]
    assert d.app_row()["detail"].startswith("acme-cplat lacks a permission: ")


def test_a_wheels_only_repo_treats_the_packages_token_as_replaced(d):  # AC-242.7
    s.wheels_repo(d.repo, "acme/lib-a")
    full(d)
    assert by_name(d.apply([row("secret PACKAGES_READ_TOKEN")]), "secret PACKAGES_READ_TOKEN") == []
    d.set("PACKAGES_READ_TOKEN")
    (warn,) = d.apply([row("secret PACKAGES_READ_TOKEN", "ok", "set")])
    assert warn["status"] == "warn" and warn["fix"] == f"gh secret delete PACKAGES_READ_TOKEN -R {HOLDER}"


def test_wheels_only_tells_wheels_from_registries(tmp_path):  # AC-242.7
    pk = s.mod("doctor_packages")
    wheels = s.wheels_repo(tmp_path / "w", "acme/lib-a")
    assert pk.wheels_only(wheels, "acme") is True
    assert pk.wheels_only(tmp_path, "acme") is False
    npm = s.wheels_repo(tmp_path / "n", "acme/lib-a")
    (npm / ".npmrc").write_text("@acme:registry=https://npm.pkg.github.com/\n")
    assert pk.wheels_only(npm, "acme") is False
    mvn = s.wheels_repo(tmp_path / "m", "acme/lib-a")
    (mvn / "pom.xml").write_text("<project><url>https://maven.pkg.github.com/acme/x</url></project>\n")
    assert pk.wheels_only(mvn, "acme") is False
    nuget = s.wheels_repo(tmp_path / "g", "acme/lib-a")
    (nuget / "nuget.config").write_text('<configuration><add key="gh" value="https://nuget.pkg.github.com/acme/index.json"/></configuration>\n')
    assert pk.wheels_only(nuget, "acme") is False


# ---------------- AC-242.7: a repo without the App ----------------

def test_missing_replaced_secrets_are_reported_as_before_with_the_app_setup_as_a_second_line(d):  # AC-242.7
    rows = [row("secret GITOPS_TOKEN", "fail", fix="gh secret set GITOPS_TOKEN -R acme/shop-api"),
            row("secret SERVICE_REPOS_READ_TOKEN", "warn", fix="gh secret set SERVICE_REPOS_READ_TOKEN -R acme/shop-api"),
            row("secret ALERTS_TOKEN", "warn", fix="gh secret set ALERTS_TOKEN -R acme/shop-api")]
    out = d.apply([dict(r) for r in rows])
    assert len(out) == 3
    for before, after in zip(rows, out):
        assert (after["status"], after["name"], after["detail"], after["fix"]) == (before["status"], before["name"], before["detail"], before["fix"])
        assert after["alt"] == ALT


def test_a_set_secret_gets_no_second_line(d):  # AC-242.7
    d.set("GITOPS_TOKEN")
    (out,) = d.apply([row("secret GITOPS_TOKEN", "ok", "set", None)])
    assert out == row("secret GITOPS_TOKEN", "ok", "set", None) and "alt" not in out


def test_the_packages_token_of_a_wheels_only_repo_gets_the_second_line_a_registry_repo_does_not(d):  # AC-242.7
    s.wheels_repo(d.repo, "acme/lib-a")
    (out,) = d.apply([row("secret PACKAGES_READ_TOKEN")])
    assert out["alt"] == ALT and out["status"] == "fail"
    (d.repo / ".npmrc").write_text("@acme:registry=https://npm.pkg.github.com/\n")
    (out,) = d.apply([row("secret PACKAGES_READ_TOKEN")])
    assert "alt" not in out and out == row("secret PACKAGES_READ_TOKEN")


def test_the_text_output_prints_the_second_line_under_the_fix(tmp_path, monkeypatch, capsys):  # AC-242.7
    doctor = s.mod("doctor")
    rows = [{"status": "fail", "name": "secret GITOPS_TOKEN", "detail": "not set", "fix": "gh secret set GITOPS_TOKEN -R acme/shop-api",
             "alt": ALT}]
    monkeypatch.setattr(doctor, "run_checks", lambda *a, **k: rows)
    capsys.readouterr()
    doctor.main(["--repo", str(tmp_path)])
    lines = capsys.readouterr().out.splitlines()
    at = lines.index("      fix: gh secret set GITOPS_TOKEN -R acme/shop-api")
    assert lines[at + 1] == f"      or: {ALT}"


# ---------------- AC-242.7: ship start ----------------

@pytest.fixture
def app_start(repo, gh, tmp_path, monkeypatch):  # noqa: F811
    (repo / ".platform-app.yml").write_text(f"gitops_apps:\n  - {GITOPS}\n")
    gh.secrets = []
    world = Doctor(tmp_path, monkeypatch, repo=repo)
    full(world)
    return world


def test_ship_start_goes_on_in_a_repo_with_a_working_app_and_no_gitops_token(app_start, repo):  # AC-242.7
    assert ship.start(repo, "7", True)["phase"] == "build"


@pytest.mark.parametrize("break_it", ["not selected", "credentials"])
def test_ship_start_refuses_only_when_the_github_app_check_fails(app_start, repo, break_it):  # AC-242.7
    if break_it == "not selected":
        app_start.fake.selected.discard("acme/shop-api")
    else:
        app_start.creds("PLATFORM_APP_ID")
    with pytest.raises(core.PlatformError, match="GitHub App") as e:
        ship.start(repo, "7", True)
    assert "cplat platform app setup" in (e.value.hint or "")


def test_ship_start_in_a_repo_without_the_app_still_refuses_a_missing_gitops_token(repo, gh, tmp_path, monkeypatch):  # AC-242.7
    (repo / ".platform-app.yml").write_text(f"gitops_apps:\n  - {GITOPS}\n")
    gh.secrets = []
    Doctor(tmp_path, monkeypatch, repo=repo)
    with pytest.raises(core.PlatformError, match="GITOPS_TOKEN is not set") as e:
        ship.start(repo, "7", True)
    assert "gh secret set GITOPS_TOKEN -R acme/shop-api" in e.value.hint
