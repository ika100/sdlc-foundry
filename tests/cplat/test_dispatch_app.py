"""Spec 242 acceptance tests: the dispatcher starts units that authenticate through the GitHub App (AC-242.6).

`dispatch_app.unit_env(repo, slug, unit, env)` is the contract's entry point; `spawn` and `spawn_land` build their env through it
(`dispatch_units._detach` is replaced and records the env). The shim and the credential helper run for real; the `cplat` they
call is a small script that answers like `cplat platform app token --purpose unit --print`. Nothing reaches GitHub."""
import os
import stat
import subprocess
from pathlib import Path

import pytest

import support_242 as s
from waiting import with_prelude
from support_242 import APP_ID, GITOPS, OTHER_GITOPS, OWNER, SLUG

UNIT_SLUG = "acme/shop-api"


@pytest.fixture
def host(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    monkeypatch.delenv("CPLAT_GH_LOGIN", raising=False)
    return tmp_path


@pytest.fixture
def unit_repo(host):
    repo = s.origin(s.component_repo(host / "wt"), UNIT_SLUG)
    for k, v in (("user.name", "Eike Person"), ("user.email", "eike@example.com")):
        subprocess.run(["git", "config", k, v], cwd=repo, check=True)
    return repo


def _unit(repo):
    return {"unit": "issue-1.1", "kind": "fix", "item": "#1", "worktree": str(repo), "log": str(repo.parent / "unit.log")}


def _store():
    ghapp = s.mod("ghapp")
    ghapp.store(ghapp.StoredApp(owner=OWNER, app_id=APP_ID, slug=SLUG, installation_id=s.INSTALLATION_ID, pem=s.rsa_key().pkcs1))


def _script(path: Path, body: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(with_prelude("#!/bin/sh\n" + body))
    path.chmod(0o755)
    return path


@pytest.fixture
def tools(host, monkeypatch):
    """A fake `cplat` (a new token on every `--print`, a log of its calls) and a fake real `gh` that prints what it was given."""
    bin_dir = host / "bin"
    log = host / "cplat.log"
    counter = host / "counter"
    counter.write_text("0")
    cplat = _script(bin_dir / "fake-cplat", f'''echo "$@" >> {log}
case "$*" in
  "platform app token --purpose unit --print")
    n=$(($(cat {counter}) + 1)); echo $n > {counter}; echo "ghs_UnitTokenValue$n"; exit 0 ;;
  "platform app git-credential get")
    n=$(cat {counter}); echo "username=x-access-token"; echo "password=ghs_HelperTokenValue$n"; exit 0 ;;
esac
exit 3
''')
    _script(bin_dir / "gh", 'echo "gh GH_TOKEN=${GH_TOKEN:-none} $*"\n')
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    detached, du, app, access = s.mod("detached"), s.mod("dispatch_units"), s.mod("dispatch_app"), s.mod("ghaccess")
    for m in (detached, du, app, access):
        monkeypatch.setattr(m, "cplat_cmd", lambda: [str(cplat)], raising=False)
    return type("T", (), {"log": log, "bin": bin_dir, "cplat": cplat})


def unit_env(repo, extra=None):
    app = s.mod("dispatch_app")
    return app.unit_env(repo, UNIT_SLUG, _unit(repo), {**os.environ, **(extra or {})})


# ---------------- without a stored key nothing changes ----------------

def test_without_a_stored_key_the_unit_keeps_the_persons_gh_login(unit_repo, tools):  # AC-242.6
    env = {**os.environ, "FOO": "bar"}
    app = s.mod("dispatch_app")
    assert app.unit_env(unit_repo, UNIT_SLUG, _unit(unit_repo), dict(env)) == env


# ---------------- with the key stored ----------------

def test_the_unit_is_limited_to_its_repo_and_the_gitops_apps_of_its_platform_app_yml(unit_repo, tools):  # AC-242.6
    _store()
    env = unit_env(unit_repo)
    repos = env["CPLAT_APP_REPOS"].split(",")
    assert repos[0] == UNIT_SLUG and sorted(repos[1:]) == sorted([GITOPS, OTHER_GITOPS]) and len(repos) == 3
    assert env["CPLAT_APP_OWNER"] == OWNER


def test_the_token_cache_lives_in_the_git_dir_of_the_unit(unit_repo, tools):  # AC-242.6
    _store()
    env = unit_env(unit_repo)
    assert Path(env["CPLAT_APP_CACHE"]) == (unit_repo / ".git").resolve() / "cplat-app-token.json"


def test_a_key_of_another_owner_does_not_change_the_unit(unit_repo, tools):  # AC-242.6
    ghapp = s.mod("ghapp")
    ghapp.store(ghapp.StoredApp(owner="someone-else", app_id="1", slug="someone-else-cplat", installation_id=1, pem=s.rsa_key().pkcs1))
    env = {**os.environ}
    assert s.mod("dispatch_app").unit_env(unit_repo, UNIT_SLUG, _unit(unit_repo), dict(env)) == env


def test_the_unit_gets_a_gh_shim_in_front_of_the_real_gh_and_no_fixed_token(unit_repo, tools, host):  # AC-242.6
    _store()
    env = unit_env(unit_repo)
    shim_dir = host / "cache" / "sdlc-foundry" / "gh-app-shim"
    assert env["PATH"].split(os.pathsep)[0] == str(shim_dir)
    shim = shim_dir / "gh"
    assert shim.is_file() and stat.S_IMODE(shim.stat().st_mode) == 0o755
    assert "GH_TOKEN" not in env or env["GH_TOKEN"] == os.environ.get("GH_TOKEN")
    assert "GITHUB_TOKEN" not in env or env["GITHUB_TOKEN"] == os.environ.get("GITHUB_TOKEN")


def test_every_gh_call_of_the_unit_asks_for_a_token_so_it_is_renewed_in_time(unit_repo, tools):  # AC-242.6
    _store()
    env = unit_env(unit_repo)
    run = lambda *a: subprocess.run(["gh", *a], env=env, cwd=unit_repo, capture_output=True, text=True, timeout=30)  # noqa: E731
    first, second = run("pr", "list"), run("pr", "list")
    assert first.returncode == 0 and second.returncode == 0, first.stderr + second.stderr
    assert first.stdout.strip() == "gh GH_TOKEN=ghs_UnitTokenValue1 pr list"
    assert second.stdout.strip() == "gh GH_TOKEN=ghs_UnitTokenValue2 pr list"
    asked = tools.log.read_text().splitlines()
    assert asked == ["platform app token --purpose unit --print"] * 2


def test_a_gh_call_that_asks_for_the_persons_login_skips_the_app(unit_repo, tools):  # AC-242.6
    _store()
    env = unit_env(unit_repo, {"CPLAT_GH_LOGIN": "1", "GH_TOKEN": "ghp_PersonsLoginValue"})
    res = subprocess.run(["gh", "api", "user"], env=env, cwd=unit_repo, capture_output=True, text=True, timeout=30)
    assert res.stdout.strip() == "gh GH_TOKEN=ghp_PersonsLoginValue api user"
    assert not tools.log.exists()


def test_a_failed_mint_stops_the_gh_call_without_another_credential(unit_repo, tools):  # AC-242.6
    _store()
    _script(tools.cplat, "echo 'GitHub App cannot mint a token' >&2; exit 1\n")
    env = unit_env(unit_repo, {"GH_TOKEN": "ghp_PersonsLoginValue"})
    env.pop("GH_TOKEN", None)
    res = subprocess.run(["gh", "pr", "list"], env=env, cwd=unit_repo, capture_output=True, text=True, timeout=30)
    assert res.returncode != 0 and "GH_TOKEN=" not in res.stdout


def _git_config(env):
    count = int(env.get("GIT_CONFIG_COUNT") or 0)
    return [(env[f"GIT_CONFIG_KEY_{i}"], env[f"GIT_CONFIG_VALUE_{i}"]) for i in range(count)]


def test_git_asks_the_app_for_the_password_of_github_and_nothing_else(unit_repo, tools):  # AC-242.6
    _store()
    base = int(os.environ.get("GIT_CONFIG_COUNT") or 0)
    env = unit_env(unit_repo)
    assert int(env["GIT_CONFIG_COUNT"]) == base + 2
    added = _git_config(env)[base:]
    assert [k for k, _ in added] == ["credential.https://github.com.helper"] * 2
    assert added[0][1] == "" and added[1][1].startswith("!") and added[1][1].endswith("platform app git-credential")
    env = {**env, "GIT_TERMINAL_PROMPT": "0", "GIT_ASKPASS": "true", "HOME": str(unit_repo.parent / "emptyhome")}
    res = subprocess.run(["git", "credential", "fill"], input="protocol=https\nhost=github.com\n\n", env=env, cwd=unit_repo,
                         capture_output=True, text=True, timeout=30)
    assert res.returncode == 0, res.stderr
    got = dict(ln.split("=", 1) for ln in res.stdout.splitlines() if "=" in ln)
    assert got["username"] == "x-access-token" and got["password"].startswith("ghs_HelperTokenValue")


def test_commits_keep_the_persons_identity_and_sign_off(unit_repo, tools):  # AC-242.6
    _store()
    env = unit_env(unit_repo)
    assert not [k for k, _ in _git_config(env) if k.startswith(("user.", "commit.", "author.", "committer."))]
    out = subprocess.run(["git", "config", "--get-regexp", r"^user\."], env=env, cwd=unit_repo, capture_output=True, text=True)
    assert "user.name Eike Person" in out.stdout and "user.email eike@example.com" in out.stdout
    for name in ("GIT_AUTHOR_NAME", "GIT_AUTHOR_EMAIL", "GIT_COMMITTER_NAME", "GIT_COMMITTER_EMAIL"):
        assert env.get(name) == os.environ.get(name)


def test_an_existing_git_config_env_is_extended_not_replaced(unit_repo, tools):  # AC-242.6
    _store()
    base = {"GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "safe.directory", "GIT_CONFIG_VALUE_0": "*"}
    env = unit_env(unit_repo, base)
    assert int(env["GIT_CONFIG_COUNT"]) == 3 and _git_config(env)[0] == ("safe.directory", "*")


# ---------------- the dispatcher starts units through it ----------------

@pytest.fixture
def started(unit_repo, tools, monkeypatch):
    du = s.mod("dispatch_units")
    seen = []
    monkeypatch.setattr(du, "_detach", lambda cmd, cwd, env, log: (seen.append((cmd, str(cwd), dict(env))), 4321)[1])
    monkeypatch.setattr(du, "headless_cmd", lambda unit, policy: ["fake-headless"])
    return du, seen


@pytest.mark.parametrize("how", ["spawn", "spawn_land"])
def test_a_started_unit_runs_with_the_app_env_when_the_key_is_stored(unit_repo, started, how):  # AC-242.6
    du, seen = started
    _store()
    unit = _unit(unit_repo)
    pid = du.spawn(unit, None) if how == "spawn" else du.spawn_land(unit_repo, unit)
    assert pid == 4321
    env = seen[-1][2]
    assert env["CPLAT_APP_OWNER"] == OWNER and env["CPLAT_APP_REPOS"].split(",")[0] == UNIT_SLUG
    assert env["CPLAT_APP_CACHE"].endswith("cplat-app-token.json")


@pytest.mark.parametrize("how", ["spawn", "spawn_land"])
def test_a_started_unit_runs_as_today_without_a_stored_key(unit_repo, started, how):  # AC-242.6
    du, seen = started
    unit = _unit(unit_repo)
    du.spawn(unit, None) if how == "spawn" else du.spawn_land(unit_repo, unit)
    env = seen[-1][2]
    assert not [k for k in env if k.startswith("CPLAT_APP_")]
    assert "gh-app-shim" not in env.get("PATH", "")
