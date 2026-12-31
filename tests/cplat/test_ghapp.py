"""Spec 242 acceptance tests: `ghapp` (AC-242.3 the token a step gets: its repos, permissions, expiry and log; AC-242.4 the four
failure reasons and the one error line; AC-242.6 the host key store and the token cache the dispatcher uses).

The one network seam `ghapp.api` and the clock `ghapp.now` are replaced (support_242); nothing reaches GitHub."""
import datetime as dt
import json
import re
import stat

import pytest

import support_242 as s
from support_242 import FakeGH, GITOPS, HOLDER, NOW, OTHER_GITOPS, PERSONAL, APP_ID, OWNER


@pytest.fixture
def gh(monkeypatch):
    return FakeGH(selected={GITOPS, OTHER_GITOPS, "acme/shop-api", "acme/shop-web", "acme/alpha-gitops", "acme/beta-gitops",
                            "acme/lib-a"}).install(monkeypatch)


# ---------------- AC-242.3: the JWT ----------------

@pytest.mark.parametrize("which", ["pkcs1", "pkcs8"])
def test_the_jwt_is_rs256_signed_with_the_app_key_and_lives_ten_minutes(which):  # AC-242.3
    ghapp = s.mod("ghapp")
    key = s.rsa_key()
    token = ghapp.jwt(APP_ID, getattr(key, which), NOW)
    parts = s.verify_rs256(token, key)
    assert parts["header"]["alg"] == "RS256"
    claims = parts["claims"]
    assert str(claims["iss"]) == APP_ID
    assert claims["iat"] == int((NOW - dt.timedelta(seconds=60)).timestamp())
    assert claims["exp"] == int((NOW + dt.timedelta(seconds=540)).timestamp())


def test_an_unreadable_key_is_rejected_by_the_jwt():  # AC-242.4
    ghapp = s.mod("ghapp")
    with pytest.raises(ghapp.AppError) as e:
        ghapp.jwt(APP_ID, "-----BEGIN RSA PRIVATE KEY-----\nbm90IGEga2V5\n-----END RSA PRIVATE KEY-----\n", NOW)
    assert e.value.reason == "key rejected"


# ---------------- AC-242.3: the registry of purposes ----------------

def test_the_registry_names_the_replaced_secrets_and_the_permissions():  # AC-242.3
    ghapp = s.mod("ghapp")
    assert ghapp.REPLACED == ("GITOPS_TOKEN", "SERVICE_REPOS_READ_TOKEN", "ALERTS_TOKEN", "SYSTEMS_TOKEN", "PACKAGES_READ_TOKEN")
    assert ghapp.APP_PERMISSIONS == {"contents": "write", "pull_requests": "write", "issues": "write", "metadata": "read",
                                     "checks": "read", "actions": "read"}
    assert ghapp.app_name("acme") == "acme-cplat"


def test_pin_dev_reaches_the_gitops_apps_of_the_component_repo(tmp_path):  # AC-242.3
    ghapp = s.mod("ghapp")
    repo = s.component_repo(tmp_path / "svc")
    assert ghapp.repos_for("pin-dev", repo) == [GITOPS, OTHER_GITOPS]
    assert ghapp.purposes_for(repo) == ["pin-dev"]


def test_the_service_and_alert_purposes_reach_every_component_repo_once_in_file_order(tmp_path):  # AC-242.3
    ghapp = s.mod("ghapp")
    repo = s.gitops_repo(tmp_path / "gitops")
    assert ghapp.repos_for("service-repos", repo) == ["acme/shop-api", "acme/shop-web"]
    assert ghapp.repos_for("alerts", repo) == ["acme/shop-api", "acme/shop-web"]
    assert ghapp.purposes_for(repo) == ["service-repos", "alerts"]


def test_the_systems_purpose_reaches_the_system_repos_of_cluster_yaml(tmp_path):  # AC-242.3
    ghapp = s.mod("ghapp")
    repo = s.cluster_repo(tmp_path / "cluster", {"beta": "acme/beta-gitops", "alpha": "https://github.com/acme/alpha-gitops.git"})
    assert sorted(ghapp.repos_for("systems", repo)) == ["acme/alpha-gitops", "acme/beta-gitops"]
    assert ghapp.purposes_for(repo) == ["systems"]


def test_the_wheels_purpose_reaches_only_the_wheel_repos_of_the_repo_owner(tmp_path):  # AC-242.3
    ghapp = s.mod("ghapp")
    repo = s.origin(s.wheels_repo(tmp_path / "svc", "acme/lib-a", "other/lib-b", "acme/lib-a"), HOLDER)
    assert ghapp.repos_for("wheels", repo) == ["acme/lib-a"]
    assert ghapp.purposes_for(repo) == ["wheels"]


def test_a_repo_that_needs_no_token_has_no_purpose(tmp_path):  # AC-242.3
    ghapp = s.mod("ghapp")
    (tmp_path / "plain").mkdir()
    assert ghapp.purposes_for(tmp_path / "plain") == []


# ---------------- AC-242.3: a step mints a token for exactly its repos and permissions ----------------

def _pin_dev(tmp):
    return s.component_repo(tmp / "svc"), HOLDER


def _service(tmp):
    return s.gitops_repo(tmp / "gitops"), GITOPS


def _systems(tmp):
    return s.cluster_repo(tmp / "cluster", {"alpha": "acme/alpha-gitops", "beta": "acme/beta-gitops"}), "acme/ops-cluster"


def _wheels(tmp):
    return s.origin(s.wheels_repo(tmp / "svc", "acme/lib-a"), HOLDER), HOLDER


CASES = [
    ("pin-dev", _pin_dev, {"shop-gitops", "other-gitops"}, {"contents": "write", "pull_requests": "write"}),
    ("service-repos", _service, {"shop-api", "shop-web"}, {"contents": "read"}),
    ("alerts", _service, {"shop-api", "shop-web"}, {"issues": "write"}),
    ("systems", _systems, {"alpha-gitops", "beta-gitops"}, {"contents": "read"}),
    ("wheels", _wheels, {"lib-a"}, {"contents": "read"}),
]


@pytest.mark.parametrize("purpose,build,names,perms", CASES, ids=[c[0] for c in CASES])
def test_the_step_gets_a_token_for_only_its_repos_and_permissions(tmp_path, monkeypatch, capsys, gh, purpose, build, names, perms):  # AC-242.3
    repo, holder = build(tmp_path)
    out_file = tmp_path / "github-output"
    s.app_env(monkeypatch, holder=holder, output=out_file)
    code, out = s.run_token(capsys, purpose, repo)
    assert code == 0, out
    (request,) = gh.minted
    assert set(request["repositories"]) == names and len(request["repositories"]) == len(names)
    assert request["permissions"] == perms
    assert s.output_of(out_file)["token"] == request["token"]


def test_the_log_masks_the_token_and_states_repos_permissions_and_a_one_hour_expiry(tmp_path, monkeypatch, capsys, gh):  # AC-242.3
    repo, holder = _pin_dev(tmp_path)
    out_file = tmp_path / "github-output"
    s.app_env(monkeypatch, holder=holder, output=out_file)
    code, out = s.run_token(capsys, "pin-dev", repo)
    assert code == 0, out
    token = gh.minted[0]["token"]
    lines = out.splitlines()
    assert lines[0] == f"::add-mask::{token}"
    m = re.fullmatch(r"GitHub App token for (?P<repos>.+): (?P<perms>[a-z_]+=\w+(?:, [a-z_]+=\w+)*) \(expires (?P<exp>\S+)\)", lines[1])
    assert m, lines[1]
    assert "shop-gitops" in m["repos"] and "other-gitops" in m["repos"]
    assert dict(p.split("=") for p in m["perms"].split(", ")) == {"contents": "write", "pull_requests": "write"}
    expires = dt.datetime.fromisoformat(m["exp"].replace("Z", "+00:00"))
    assert NOW < expires <= NOW + dt.timedelta(minutes=60)
    assert len(lines) == 2


def test_no_token_and_no_key_value_appears_in_the_log(tmp_path, monkeypatch, capsys, gh):  # AC-242.3
    repo, holder = _pin_dev(tmp_path)
    s.app_env(monkeypatch, holder=holder, output=tmp_path / "github-output")
    code, out = s.run_token(capsys, "pin-dev", repo)
    assert code == 0
    visible = "\n".join(ln for ln in out.splitlines() if not ln.startswith("::add-mask::"))
    key = s.rsa_key()
    body = "".join(key.pkcs1.splitlines()[1:-1])
    for secret in (gh.minted[0]["token"], PERSONAL, body[:40], body[-40:]):
        assert secret not in visible
    assert "PRIVATE KEY" not in out


def test_the_token_request_uses_the_app_jwt_and_never_the_personal_token(tmp_path, monkeypatch, capsys, gh):  # AC-242.3
    repo, holder = _pin_dev(tmp_path)
    s.app_env(monkeypatch, holder=holder, output=tmp_path / "github-output")
    s.run_token(capsys, "pin-dev", repo)
    assert gh.calls and all(s.is_jwt(b) for b in gh.bearers())
    assert PERSONAL not in gh.bearers()
    claims = s.verify_rs256(gh.bearers()[0], s.rsa_key())["claims"]
    assert str(claims["iss"]) == APP_ID


def test_netrc_for_the_wheels_goes_to_home_with_the_token_and_mode_0600(tmp_path, monkeypatch, capsys, gh):  # AC-242.3
    repo, holder = _wheels(tmp_path)
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    out_file = tmp_path / "github-output"
    s.app_env(monkeypatch, holder=holder, output=out_file)
    code, out = s.run_token(capsys, "wheels", repo, "--netrc")
    assert code == 0, out
    token = gh.minted[0]["token"]
    netrc = home / ".netrc"
    assert netrc.read_text().split() == ["machine", "github.com", "login", "x-access-token", "password", token]
    assert stat.S_IMODE(netrc.stat().st_mode) == 0o600
    assert s.output_of(out_file)["netrc"] == str(netrc)
    assert token not in "\n".join(ln for ln in out.splitlines() if not ln.startswith("::add-mask::"))


def test_a_purpose_without_a_repo_is_a_notice_with_an_empty_output(tmp_path, monkeypatch, capsys, gh):  # AC-242.3
    (tmp_path / "plain").mkdir()
    out_file = tmp_path / "github-output"
    s.app_env(monkeypatch, holder=HOLDER, output=out_file)
    code, out = s.run_token(capsys, "pin-dev", tmp_path / "plain")
    assert code == 0
    assert out.splitlines() == ["::notice::no repo needs a GitHub App token for pin-dev"]
    assert s.output_of(out_file) == {"token": ""}
    assert gh.minted == []


# ---------------- AC-242.4: the reasons and the one error line ----------------

def _break(gh, how):
    if how == "App uninstalled":
        gh.installed = False
    elif how == "repo not selected":
        gh.selected.discard(OTHER_GITOPS)
    elif how == "key rejected":
        gh.key_ok = False
    elif how == "permission missing":
        gh.permission_ok = False


FAILS = [("App uninstalled", HOLDER), ("repo not selected", OTHER_GITOPS), ("key rejected", HOLDER), ("permission missing", HOLDER)]


@pytest.mark.parametrize("reason,repo_named", FAILS, ids=[f[0] for f in FAILS])
def test_a_failed_mint_fails_the_step_with_one_error_line(tmp_path, monkeypatch, capsys, gh, reason, repo_named):  # AC-242.4
    repo, holder = _pin_dev(tmp_path)
    out_file = tmp_path / "github-output"
    s.app_env(monkeypatch, holder=holder, output=out_file)
    _break(gh, reason)
    code, out = s.run_token(capsys, "pin-dev", repo)
    assert code == 1
    assert out.splitlines() == [f"::error::{s.error_line(repo_named, reason)}"]
    assert s.output_of(out_file).get("token", "") == ""


@pytest.mark.parametrize("reason,repo_named", FAILS, ids=[f[0] for f in FAILS])
def test_a_failed_mint_makes_no_request_with_another_credential(tmp_path, monkeypatch, capsys, gh, reason, repo_named):  # AC-242.4
    repo, holder = _pin_dev(tmp_path)
    s.app_env(monkeypatch, holder=holder, output=tmp_path / "github-output")
    _break(gh, reason)
    s.run_token(capsys, "pin-dev", repo)
    assert gh.calls, "the mint made no request at all"
    assert all(s.is_jwt(b) for b in gh.bearers()), gh.bearers()
    assert PERSONAL not in gh.bearers()


def test_an_unreadable_key_fails_with_key_rejected_before_any_request(tmp_path, monkeypatch, capsys, gh):  # AC-242.4
    repo, holder = _pin_dev(tmp_path)
    s.app_env(monkeypatch, holder=holder, pem="not a pem", output=tmp_path / "github-output")
    code, out = s.run_token(capsys, "pin-dev", repo)
    assert code == 1 and out.splitlines() == [f"::error::{s.error_line(HOLDER, 'key rejected')}"]
    assert PERSONAL not in gh.bearers() and not any(c.path.endswith("access_tokens") for c in gh.calls)


def test_a_variable_without_the_secret_fails_with_key_missing(tmp_path, monkeypatch, capsys, gh):  # AC-242.4
    repo, holder = _pin_dev(tmp_path)
    s.app_env(monkeypatch, holder=holder, pem="", output=tmp_path / "github-output")
    code, out = s.run_token(capsys, "pin-dev", repo)
    assert code == 1 and out.splitlines() == [f"::error::{s.error_line(HOLDER, 'key missing')}"]
    assert gh.calls == []


@pytest.mark.parametrize("reason,repo_named", FAILS, ids=[f[0] for f in FAILS])
def test_mint_raises_the_classified_error_and_error_line_formats_it(gh, reason, repo_named):  # AC-242.4
    ghapp = s.mod("ghapp")
    _break(gh, reason)
    with pytest.raises(ghapp.AppError) as e:
        ghapp.mint(APP_ID, s.rsa_key().pkcs1, [GITOPS, OTHER_GITOPS], {"contents": "write"}, holder=HOLDER)
    assert e.value.reason == reason and e.value.repo == repo_named
    assert ghapp.error_line(e.value) == s.error_line(repo_named, reason)


def test_a_status_the_classification_does_not_know_is_named_by_its_number(gh):  # AC-242.4
    ghapp = s.mod("ghapp")
    gh.token_status = 503
    with pytest.raises(ghapp.AppError) as e:
        ghapp.mint(APP_ID, s.rsa_key().pkcs1, [GITOPS], {"contents": "read"}, holder=HOLDER)
    assert e.value.reason == "GitHub answered HTTP 503"


def test_mint_returns_the_token_with_its_repos_permissions_and_expiry(gh):  # AC-242.3
    ghapp = s.mod("ghapp")
    token = ghapp.mint(APP_ID, s.rsa_key().pkcs8, [GITOPS, OTHER_GITOPS], {"contents": "write", "pull_requests": "write"}, holder=HOLDER)
    assert token.value == gh.minted[0]["token"]
    assert len(token.repos) == 2 and token.permissions == {"contents": "write", "pull_requests": "write"}
    assert NOW < token.expires_at <= NOW + dt.timedelta(minutes=60)
    assert gh.minted[0]["repositories"] == ["shop-gitops", "other-gitops"]


# ---------------- AC-242.6: the host key store and the token cache of the dispatcher ----------------

@pytest.fixture
def host(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    return tmp_path / "config" / "sdlc-foundry" / "github-apps"


def _stored(ghapp):
    return ghapp.StoredApp(owner=OWNER, app_id=APP_ID, slug=s.SLUG, installation_id=s.INSTALLATION_ID, pem=s.rsa_key().pkcs1)


def test_the_key_of_an_owner_is_stored_on_the_host_outside_every_repo(host):  # AC-242.6
    ghapp = s.mod("ghapp")
    assert ghapp.stored(OWNER) is None
    ghapp.store(_stored(ghapp))
    got = ghapp.stored(OWNER)
    assert (got.owner, str(got.app_id), got.slug, int(got.installation_id), got.pem) == (OWNER, APP_ID, s.SLUG, s.INSTALLATION_ID, s.rsa_key().pkcs1)
    assert ghapp.stored("someone-else") is None
    meta = json.loads((host / f"{OWNER}.json").read_text())
    assert {"app_id", "slug", "installation_id"} <= set(meta) and (host / f"{OWNER}.pem").read_text() == s.rsa_key().pkcs1


def test_the_store_is_private_to_the_person(host):  # AC-242.6
    ghapp = s.mod("ghapp")
    ghapp.store(_stored(ghapp))
    assert stat.S_IMODE(host.stat().st_mode) == 0o700
    for f in (host / f"{OWNER}.json", host / f"{OWNER}.pem"):
        assert stat.S_IMODE(f.stat().st_mode) == 0o600


def test_a_cached_token_is_kept_until_ten_minutes_before_expiry(tmp_path, gh):  # AC-242.6
    ghapp = s.mod("ghapp")
    cache = tmp_path / "token.json"
    app = _stored(ghapp)
    perms = {"contents": "write"}
    first = ghapp.cached(cache, app, [HOLDER, GITOPS], perms)
    assert stat.S_IMODE(cache.stat().st_mode) == 0o600
    gh.clock = NOW + dt.timedelta(minutes=49)          # 11 minutes left
    assert ghapp.cached(cache, app, [HOLDER, GITOPS], perms).value == first.value
    assert len(gh.minted) == 1


def test_a_cached_token_is_renewed_when_less_than_ten_minutes_are_left(tmp_path, gh):  # AC-242.6
    ghapp = s.mod("ghapp")
    cache = tmp_path / "token.json"
    app = _stored(ghapp)
    first = ghapp.cached(cache, app, [HOLDER, GITOPS], {"contents": "write"})
    gh.clock = NOW + dt.timedelta(minutes=51)          # 9 minutes left
    second = ghapp.cached(cache, app, [HOLDER, GITOPS], {"contents": "write"})
    assert second.value != first.value and len(gh.minted) == 2
    assert NOW + dt.timedelta(minutes=51) < second.expires_at <= NOW + dt.timedelta(minutes=111)


def test_a_cached_token_is_not_reused_for_other_repos(tmp_path, gh):  # AC-242.6
    ghapp = s.mod("ghapp")
    cache = tmp_path / "token.json"
    app = _stored(ghapp)
    a = ghapp.cached(cache, app, [HOLDER], {"contents": "write"})
    b = ghapp.cached(cache, app, [HOLDER, GITOPS], {"contents": "write"})
    assert a.value != b.value


UNIT_PERMISSIONS = {"contents": "write", "pull_requests": "write", "issues": "write"}


@pytest.fixture
def unit(tmp_path, monkeypatch, host, gh):
    """The env of a dispatched unit: the owner's key on the host, the unit's repos and its token cache."""
    ghapp = s.mod("ghapp")
    ghapp.store(_stored(ghapp))
    (tmp_path / "unit").mkdir()
    for name in ("PLATFORM_APP_ID", "PLATFORM_APP_PRIVATE_KEY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("CPLAT_APP_OWNER", OWNER)
    monkeypatch.setenv("CPLAT_APP_REPOS", f"{HOLDER},{GITOPS}")
    monkeypatch.setenv("CPLAT_APP_CACHE", str(tmp_path / "unit" / "cplat-app-token.json"))
    monkeypatch.setenv("GITHUB_REPOSITORY", HOLDER)
    monkeypatch.setenv("GH_TOKEN", PERSONAL)
    return gh


def _print_token(capsys):
    ghapp = s.mod("ghapp")
    capsys.readouterr()
    code = ghapp.main(["token", "--purpose", "unit", "--print"])
    out = capsys.readouterr()
    return code, out.out, out.err


def test_print_gives_only_the_token_of_the_unit_limited_to_its_repos(capsys, unit):  # AC-242.6
    code, out, err = _print_token(capsys)
    assert code == 0 and err == ""
    (request,) = unit.minted
    assert out == request["token"] + "\n"
    assert request["repositories"] == ["shop-api", "shop-gitops"] and request["permissions"] == UNIT_PERMISSIONS
    assert all(s.is_jwt(b) for b in unit.bearers()) and PERSONAL not in unit.bearers()


def test_print_answers_from_the_cache_and_renews_before_expiry(capsys, unit):  # AC-242.6
    first = _print_token(capsys)[1]
    assert _print_token(capsys)[1] == first and len(unit.minted) == 1
    unit.clock = NOW + dt.timedelta(minutes=49)          # 11 minutes left: kept
    assert _print_token(capsys)[1] == first and len(unit.minted) == 1
    unit.clock = NOW + dt.timedelta(minutes=51)          # 9 minutes left: renewed
    renewed = _print_token(capsys)[1]
    assert renewed != first and len(unit.minted) == 2


def test_print_mints_again_when_the_repos_of_the_unit_differ(capsys, monkeypatch, unit):  # AC-242.6
    first = _print_token(capsys)[1]
    monkeypatch.setenv("CPLAT_APP_REPOS", HOLDER)
    assert _print_token(capsys)[1] != first and unit.minted[-1]["repositories"] == ["shop-api"]


def test_a_failed_mint_with_print_is_one_error_line_on_stderr_and_nothing_on_stdout(capsys, unit):  # AC-242.6
    unit.key_ok = False
    code, out, err = _print_token(capsys)
    assert code == 1 and out == ""
    assert err.splitlines() == [s.error_line(HOLDER, "key rejected")]
    assert PERSONAL not in unit.bearers()


def _credential(monkeypatch, capsys, action="get", host="github.com"):
    import io
    ghapp = s.mod("ghapp")
    monkeypatch.setattr("sys.stdin", io.StringIO(f"protocol=https\nhost={host}\n\n"))
    capsys.readouterr()
    code = ghapp.main(["git-credential", action])
    out = capsys.readouterr()
    return code, out.out, out.err


def test_the_git_credential_helper_answers_get_with_the_installation_token(capsys, monkeypatch, unit):  # AC-242.6
    code, out, err = _credential(monkeypatch, capsys)
    assert code == 0 and err == ""
    fields = dict(ln.split("=", 1) for ln in out.splitlines() if "=" in ln)
    assert fields == {"username": "x-access-token", "password": unit.minted[0]["token"]}
    assert unit.minted[0]["repositories"] == ["shop-api", "shop-gitops"]


@pytest.mark.parametrize("action", ["store", "erase"])
def test_the_git_credential_helper_ignores_store_and_erase(capsys, monkeypatch, unit, action):  # AC-242.6
    code, out, err = _credential(monkeypatch, capsys, action)
    assert code == 0 and out == "" and unit.calls == []


def test_the_git_credential_helper_fails_with_the_error_line_on_stderr(capsys, monkeypatch, unit):  # AC-242.6
    unit.installed = False
    code, out, err = _credential(monkeypatch, capsys)
    assert code == 1 and "password" not in out
    assert err.splitlines() == [s.error_line(HOLDER, "App uninstalled")]


def test_cplat_platform_app_dispatches_to_the_app_commands(capsys, tmp_path, monkeypatch, unit):  # AC-242.3
    import cplat
    repo = s.component_repo(tmp_path / "svc")
    out_file = tmp_path / "github-output"
    s.app_env(monkeypatch, holder=HOLDER, output=out_file)
    capsys.readouterr()
    assert cplat.main(["platform", "app", "token", "--purpose", "pin-dev", "--repo-dir", str(repo), "--github-output", "token"]) == 0
    assert s.output_of(out_file)["token"] == unit.minted[-1]["token"]
    monkeypatch.delenv("PLATFORM_APP_ID")
    monkeypatch.delenv("PLATFORM_APP_PRIVATE_KEY")
    assert cplat.main(["platform", "app", "git-credential", "erase"]) == 0
    assert cplat.main(["platform", "app", "setup", "--repo-dir", str(tmp_path / "nowhere")]) != 0   # reaches setup, which refuses it
    err = capsys.readouterr().err
    assert "usage: cplat platform" not in err


# ---------------- spec 293: optional, granted, missing, delegation ----------------

def test_missing_permissions_lets_write_satisfy_read_and_names_the_gap():  # AC-293.1
    ghapp = s.mod("ghapp")
    assert ghapp.missing_permissions({"checks": "write"}, {"checks": "read"}) == {}
    assert ghapp.missing_permissions({"checks": "read"}, {"checks": "write", "actions": "read"}) == {"checks": "write", "actions": "read"}


def test_an_app_error_carries_the_missing_permissions():  # AC-293.6
    ghapp = s.mod("ghapp")
    assert ghapp.AppError("permission missing", "a/b").missing == {}
    assert ghapp.AppError("permission missing", "a/b", missing={"checks": "read"}).missing == {"checks": "read"}
