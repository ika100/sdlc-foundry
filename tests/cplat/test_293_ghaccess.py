"""Spec 293 acceptance tests: `ghaccess` and `cplat system github-access` (AC-293.3 the setting; AC-293.4 the session start, the
environment of a limited session, the shim; AC-293.5 nothing outside the system and no fallback; AC-293.6 `limited` refuses when the
App cannot serve the system; AC-293.7 the full login for exactly the named steps).

Seams: `ghapp.api` / `ghapp.now` (FakeApp of support_293), the `run`/`subprocess.run` of each step's module. No network."""
import json
import os
import stat
import subprocess
from pathlib import Path

import pytest

import support_242 as s
import support_293 as t
from support_242 import GITOPS, OWNER
from support_293 import NEW_PERMS, OLD_PERMS, OUTSIDE, REPOS, SYSTEM, World, parse_exports
from waiting import with_prelude

LINE = f"GitHub access: limited to system {SYSTEM}"


@pytest.fixture
def w(tmp_path, monkeypatch):
    return World(tmp_path, monkeypatch)


def one_json(out: str) -> dict:
    return json.loads(out)


# ---------------- AC-293.3: the setting ----------------

def test_limited_prints_the_system_and_the_repos_and_stores_the_setting(w, capsys):  # AC-293.3
    code, out, err = w.limited(capsys)
    assert code == 0, out + err
    assert out.splitlines() == [f"GitHub access: limited to system {SYSTEM} for sessions started from now on",
                                "repos: " + ", ".join(REPOS)]
    entry = json.loads(w.settings_file().read_text())["systems"][GITOPS]
    assert entry["access"] == "limited" and entry["system"] == SYSTEM and entry["owner"] == OWNER and entry["repos"] == REPOS
    assert stat.S_IMODE(w.settings_file().stat().st_mode) == 0o600
    assert stat.S_IMODE(w.settings_file().parent.stat().st_mode) == 0o700


def test_a_system_never_set_is_full(w, capsys):  # AC-293.3
    code, out, _ = w.command(capsys, "show")
    assert code == 0
    assert out.splitlines()[0] == f"GitHub access of system {SYSTEM}: full (never set)"
    assert "this session: full" in out


def test_show_names_the_limited_setting_and_its_repos(w, capsys):  # AC-293.3
    w.limited(capsys)
    code, out, _ = w.command(capsys, "show")
    assert code == 0
    lines = out.splitlines()
    assert lines[0] == f"GitHub access of system {SYSTEM}: limited"
    assert lines[1] == "repos: " + ", ".join(REPOS)
    assert "this session: full" in lines


def test_show_says_when_this_session_is_limited(w, capsys, monkeypatch):  # AC-293.3
    w.limited(capsys)
    monkeypatch.setenv("CPLAT_GH_ACCESS", f"limited:{SYSTEM}")
    assert f"this session: limited to system {SYSTEM}" in w.command(capsys, "show")[1].splitlines()


def test_full_ends_the_limit_for_sessions_started_afterwards(w, capsys):  # AC-293.3
    w.limited(capsys)
    code, out, _ = w.command(capsys, "full")
    assert code == 0
    assert out.strip() == f"GitHub access: full for system {SYSTEM} for sessions started from now on"
    assert w.command(capsys, "show")[1].splitlines()[0] == f"GitHub access of system {SYSTEM}: full"
    assert w.session_start(capsys, w.system, w.tmp / "env")[1] == ""


def test_the_command_runs_only_in_a_system_repo(w, capsys, tmp_path):  # AC-293.3
    plain = tmp_path / "plain"
    plain.mkdir()
    code, out, err = w.command(capsys, "show", plain)
    assert code == 2 and "cplat system github-access runs in a system repo" in err


def test_the_command_is_registered_under_system():  # AC-293.3
    cplat = s.mod("cplat")
    assert cplat.NOUNS["system"].get("github-access") == ("ghaccess", [])


# ---------------- AC-293.6: limited refuses when the App cannot serve the system ----------------

def _break(w, kind):
    ghapp = s.mod("ghapp")
    if kind == "key missing":
        w.mp.setattr(ghapp, "stored", lambda owner: None)
        return f"no key of {OWNER}-cplat on this machine"
    if kind == "uninstalled":
        w.fake.installed = False
        return f"{OWNER}-cplat is not installed on {OWNER}"
    if kind == "unselected":
        w.fake.selected.discard("acme/shop-web")
        return f"acme/shop-web is not selected by {OWNER}-cplat"
    if kind == "rejected":
        w.fake.key_ok = False
        return f"{OWNER}-cplat rejected the key"
    w.fake.granted = dict(OLD_PERMS)
    return f"{OWNER}-cplat lacks checks=read, actions=read"


@pytest.mark.parametrize("kind", ["key missing", "uninstalled", "unselected", "rejected", "permission"])
def test_limited_changes_nothing_and_names_the_reason_and_the_setup_command(w, capsys, kind):  # AC-293.6
    reason = _break(w, kind)
    code, out, err = w.limited(capsys)
    assert code == 1
    assert out.splitlines() == [f"GitHub access of system {SYSTEM} stays full: {reason}; fix: cplat platform app setup in {GITOPS}"]
    assert not w.settings_file().exists()


def test_a_failed_rerun_keeps_the_limited_setting(w, capsys):  # AC-293.6
    assert w.limited(capsys)[0] == 0
    before = w.settings_file().read_text()
    w.fake.installed = False
    code, out, _ = w.limited(capsys)
    assert code == 1 and out.startswith(f"GitHub access of system {SYSTEM} stays limited: ")
    assert w.settings_file().read_text() == before


def test_a_component_of_another_owner_is_refused(w, capsys):  # AC-293.6
    s.gitops_repo(w.system, (("shop", ("acme/shop-api", "other/shop-web")),))
    code, out, _ = w.limited(capsys)
    assert code == 1 and not w.settings_file().exists()
    assert f"stays full: other/shop-web belongs to another owner than {OWNER}; one GitHub App serves one owner" in out


# ---------------- AC-293.4: the session start ----------------

def test_a_limited_system_repo_session_starts_with_the_line_and_the_environment(w, capsys):  # AC-293.4
    w.limited(capsys)
    w.fake.calls.clear()
    env_file = w.tmp / "claude-env"
    code, out, text = w.session_start(capsys, w.system, env_file)
    assert code == 0
    doc = one_json(out)
    assert doc["systemMessage"] == LINE
    assert doc["hookSpecificOutput"]["hookEventName"] == "SessionStart"
    assert doc["hookSpecificOutput"]["additionalContext"].startswith(LINE)
    exports = parse_exports(text)
    assert exports["CPLAT_GH_ACCESS"] == f"limited:{SYSTEM}"
    assert exports["CPLAT_APP_PURPOSE"] == "session" and exports["CPLAT_APP_OWNER"] == OWNER
    assert exports["CPLAT_APP_REPOS"].split(",") == REPOS
    assert exports["GIT_TERMINAL_PROMPT"] == "0"
    assert "gh-app-shim" in text and "credential.https://github.com.helper" in text
    assert w.fake.calls == []                                  # the session start never touches the network


def git_pairs(exports: dict[str, str]) -> list[tuple[str, str]]:
    """The (key, value) pairs of GIT_CONFIG_KEY_n / GIT_CONFIG_VALUE_n of an env file, in order of n."""
    n = int(exports["GIT_CONFIG_COUNT"])
    return [(exports[f"GIT_CONFIG_KEY_{i}"], exports[f"GIT_CONFIG_VALUE_{i}"]) for i in range(n)]


def test_a_component_repo_session_is_limited_too_and_the_ssh_remotes_become_https(w, capsys):  # AC-293.4
    w.limited(capsys)
    code, out, text = w.session_start(capsys, w.component, w.tmp / "claude-env")
    assert code == 0 and one_json(out)["systemMessage"] == LINE
    exports = parse_exports(text)
    assert set(exports["CPLAT_APP_REPOS"].split(",")) == set(REPOS)
    pairs = git_pairs(exports)
    assert ("url.https://github.com/.insteadOf", "git@github.com:") in pairs
    assert ("url.https://github.com/.insteadOf", "ssh://git@github.com/") in pairs
    helpers = [v for k, v in pairs if k == "credential.https://github.com.helper"]
    assert helpers[0] == "" and helpers[-1].startswith("!") and helpers[-1].endswith("platform app git-credential")


def test_commits_keep_the_persons_identity_and_signoff_in_a_limited_session(w, tmp_path):  # AC-293.4
    ghaccess = s.mod("ghaccess")
    bindir = tmp_path / "realbin"
    bindir.mkdir()
    (bindir / "gh").write_text(with_prelude("#!/bin/sh\n"))
    (bindir / "gh").chmod(0o755)
    home = tmp_path / "home"
    home.mkdir()
    (home / ".gitconfig").write_text("[user]\n\tname = Person Example\n\temail = person@example.com\n")
    base = {"PATH": f"{bindir}{os.pathsep}{os.environ['PATH']}", "HOME": str(home), "XDG_CACHE_HOME": str(tmp_path / "cache"),
            "GIT_CONFIG_NOSYSTEM": "1"}
    env = {**base, **ghaccess.session_env(SYSTEM, OWNER, REPOS, base)}
    assert not [k for k in env if k.startswith(("GIT_AUTHOR", "GIT_COMMITTER"))]
    assert not [k for k, _ in git_pairs(env) if k.startswith(("user.", "author.", "committer.", "commit."))]
    repo = tmp_path / "idrepo"
    subprocess.run(["git", "init", "-q", str(repo)], check=True, env=env)
    subprocess.run(["git", "commit", "-q", "-s", "--allow-empty", "-m", "x"], cwd=repo, check=True, env=env)
    log = subprocess.run(["git", "log", "-1", "--format=%an|%ae|%cn|%ce%n%B"], cwd=repo, env=env, capture_output=True, text=True).stdout
    assert log.splitlines()[0] == "Person Example|person@example.com|Person Example|person@example.com"
    assert "Signed-off-by: Person Example <person@example.com>" in log


def test_a_run_a_session_starts_gets_the_limit_through_os_environ(w, tmp_path, monkeypatch):  # AC-293.4
    ghaccess, headless, core = s.mod("ghaccess"), s.mod("headless"), s.mod("core")
    bindir = tmp_path / "realbin"
    bindir.mkdir()
    (bindir / "gh").write_text(with_prelude("#!/bin/sh\n"))
    (bindir / "gh").chmod(0o755)
    base = {"PATH": f"{bindir}{os.pathsep}{os.environ['PATH']}", "XDG_CACHE_HOME": str(tmp_path / "cache")}
    limit_env = ghaccess.session_env(SYSTEM, OWNER, REPOS, base)
    for k, v in limit_env.items():
        monkeypatch.setenv(k, v)
    assert ghaccess.limited() == SYSTEM
    started = {}

    def popen(cmd, **kw):
        started.update(kw["env"])
        raise FileNotFoundError(cmd[0])
    monkeypatch.setattr(headless.subprocess, "Popen", popen)
    with pytest.raises(core.PlatformError):
        headless.run_once(["claude", "-p", "/component:ship"], tmp_path, tmp_path / "run.log", 1)
    for name in ("CPLAT_GH_ACCESS", "CPLAT_APP_PURPOSE", "CPLAT_APP_REPOS", "CPLAT_APP_CACHE", "CPLAT_REAL_GH", "GIT_CONFIG_COUNT", "PATH"):
        assert started.get(name) == limit_env[name], name


def test_a_system_never_set_starts_a_session_without_a_line(w, capsys):  # AC-293.4
    code, out, text = w.session_start(capsys, w.system, w.tmp / "claude-env")
    assert code == 0 and out == "" and "CPLAT_GH_ACCESS" not in text


def test_a_session_without_an_env_file_says_it_is_not_limited(w, capsys):  # AC-293.4
    w.limited(capsys)
    code, out, _ = w.session_start(capsys, w.system, None)
    assert code == 0
    assert one_json(out) == {"systemMessage": "GitHub access: NOT limited: this Claude Code gives hooks no CLAUDE_ENV_FILE; "
                                              "update Claude Code"}


def test_a_run_a_session_starts_keeps_the_limit_it_inherited(w, capsys):  # AC-293.4
    w.limited(capsys)
    code, out, text = w.session_start(capsys, w.system, w.tmp / "first-env")
    inherited = parse_exports(text)
    w.command(capsys, "full")                                   # the person switches while the run goes on
    for k, v in inherited.items():
        w.mp.setenv(k, v)
    code, out, text2 = w.session_start(capsys, w.system, w.tmp / "second-env")
    assert code == 0
    assert parse_exports(text2)["CPLAT_GH_ACCESS"] == f"limited:{SYSTEM}"
    assert parse_exports(text2)["CPLAT_APP_REPOS"] == inherited["CPLAT_APP_REPOS"]


def test_the_plugin_hook_runs_the_session_start_command():  # AC-293.4
    hooks = json.loads(Path("plugins/shared/hooks/hooks.json").read_text())["hooks"]["SessionStart"]
    commands = [h["command"] for group in hooks for h in group["hooks"]]
    assert any("github-access session-start" in c and "github-access.json" in c for c in commands)


FAKE_CPLAT = ('#!/bin/sh\necho "$@" > "$FAKE_CPLAT_LOG"\n'
              'if [ -n "$FAKE_CPLAT_FAIL" ]; then echo "GitHub App cannot mint a token for $FAKE_CPLAT_FAIL: key rejected; '
              'run cplat platform doctor in $FAKE_CPLAT_FAIL" >&2; exit 1; fi\necho ghs_AppTokenOfTheSession\n')
FAKE_GH = '#!/bin/sh\necho "$GH_TOKEN|$*" >> "$FAKE_GH_LOG"\n'


class Shim:
    """The shim of a limited session, with a fake `cplat` (mints or fails) and a fake real `gh` that logs its token and arguments."""

    def __init__(self, tmp_path, monkeypatch):
        ghaccess = s.mod("ghaccess")
        bindir = tmp_path / "realbin"
        bindir.mkdir()
        for name, text in (("gh", FAKE_GH), ("cplat", FAKE_CPLAT)):
            (bindir / name).write_text(with_prelude(text))
            (bindir / name).chmod(0o755)
        monkeypatch.setattr(s.mod("detached"), "cplat_cmd", lambda *a, **k: [str(bindir / "cplat")])
        monkeypatch.setattr(ghaccess, "cplat_cmd", lambda *a, **k: [str(bindir / "cplat")], raising=False)
        self.path = ghaccess.write_shim({"PATH": str(bindir), "XDG_CACHE_HOME": str(tmp_path / "cache")})
        self.gh_log, self.cplat_log = tmp_path / "gh.log", tmp_path / "cplat.log"

    def run(self, *args: str, **env: str):
        full = {"PATH": "/usr/bin:/bin", "GH_TOKEN": s.PERSONAL, "CPLAT_APP_PURPOSE": "session", "FAKE_GH_LOG": str(self.gh_log),
                "FAKE_CPLAT_LOG": str(self.cplat_log), **env}
        return subprocess.run([str(self.path), *args], env=full, capture_output=True, text=True)

    def gh_calls(self) -> list[str]:
        return self.gh_log.read_text().splitlines() if self.gh_log.exists() else []


def test_the_shim_runs_the_real_gh_with_the_apps_session_token_not_the_persons(w, tmp_path, monkeypatch):  # AC-293.4
    shim = Shim(tmp_path, monkeypatch)
    assert stat.S_IMODE(shim.path.stat().st_mode) == 0o755
    done = shim.run("pr", "list", "-R", GITOPS)
    assert done.returncode == 0, done.stderr
    assert shim.gh_calls() == [f"ghs_AppTokenOfTheSession|pr list -R {GITOPS}"]
    assert "--purpose session" in shim.cplat_log.read_text() and "--print" in shim.cplat_log.read_text()


def test_a_failed_mint_stops_the_gh_call_and_the_real_gh_never_runs(w, tmp_path, monkeypatch):  # AC-293.6
    shim = Shim(tmp_path, monkeypatch)
    done = shim.run("pr", "list", "-R", GITOPS, FAKE_CPLAT_FAIL=GITOPS)
    assert done.returncode == 1
    assert shim.gh_calls() == []                                  # not with the person's GH_TOKEN either
    assert "GitHub App cannot mint a token" in done.stderr and "cplat platform doctor" in done.stderr


def test_a_gh_call_to_a_repo_outside_the_system_gets_the_app_token_and_never_the_login(w, tmp_path, monkeypatch):  # AC-293.5
    shim = Shim(tmp_path, monkeypatch)
    done = shim.run("repo", "view", OUTSIDE)
    assert done.returncode == 0, done.stderr
    (call,) = shim.gh_calls()
    assert call == f"ghs_AppTokenOfTheSession|repo view {OUTSIDE}" and s.PERSONAL not in call
    failed = shim.run("repo", "view", OUTSIDE, FAKE_CPLAT_FAIL=OUTSIDE)
    assert failed.returncode == 1 and len(shim.gh_calls()) == 1   # a refused mint adds no second call with another credential


def test_the_full_login_switch_makes_the_shim_skip_the_app(w, tmp_path, monkeypatch):  # AC-293.7
    shim = Shim(tmp_path, monkeypatch)
    done = shim.run("api", "user", CPLAT_GH_LOGIN="1")
    assert done.returncode == 0 and shim.gh_calls() == [f"{s.PERSONAL}|api user"] and not shim.cplat_log.exists()


def test_the_session_env_follows_the_contract_table(w, tmp_path):  # AC-293.4
    ghaccess = s.mod("ghaccess")
    bindir = tmp_path / "realbin"
    bindir.mkdir()
    (bindir / "gh").write_text(with_prelude("#!/bin/sh\n"))
    (bindir / "gh").chmod(0o755)
    base = {"PATH": str(bindir), "XDG_CACHE_HOME": str(tmp_path / "cache"), "GIT_CONFIG_COUNT": "1",
            "GIT_CONFIG_KEY_0": "user.name", "GIT_CONFIG_VALUE_0": "x"}
    env = ghaccess.session_env(SYSTEM, OWNER, [*REPOS, "acme/shop-api"], base)
    assert env["CPLAT_GH_ACCESS"] == f"limited:{SYSTEM}" and env["CPLAT_APP_PURPOSE"] == "session"
    assert env["CPLAT_APP_REPOS"].split(",") == REPOS
    assert env["CPLAT_APP_CACHE"].endswith("/sdlc-foundry/github-access/acme--shop-gitops.json")
    assert env["CPLAT_REAL_GH"] == str(bindir / "gh")
    assert env["PATH"].split(os.pathsep)[0].endswith("gh-app-shim") and env["PATH"].count("gh-app-shim") == 1
    assert env["GIT_TERMINAL_PROMPT"] == "0" and env["GIT_CONFIG_COUNT"] == "5"
    pairs = [(env[f"GIT_CONFIG_KEY_{i}"], env[f"GIT_CONFIG_VALUE_{i}"]) for i in range(1, 5)]
    assert pairs == list(ghaccess.SESSION_GIT)
    assert pairs[0] == ("credential.https://github.com.helper", "")
    assert pairs[1][1].endswith("platform app git-credential") and pairs[1][1].startswith("!")
    assert pairs[2:] == [("url.https://github.com/.insteadOf", "git@github.com:"),
                         ("url.https://github.com/.insteadOf", "ssh://git@github.com/")]


def test_a_unit_started_from_a_limited_session_loses_the_limit(w, tmp_path):  # AC-293.4
    ghaccess = s.mod("ghaccess")
    bindir = tmp_path / "realbin"
    bindir.mkdir()
    (bindir / "gh").write_text(with_prelude("#!/bin/sh\n"))
    (bindir / "gh").chmod(0o755)
    base = {"PATH": str(bindir), "XDG_CACHE_HOME": str(tmp_path / "cache"), "GIT_CONFIG_COUNT": "1",
            "GIT_CONFIG_KEY_0": "user.name", "GIT_CONFIG_VALUE_0": "x"}
    stripped = ghaccess.strip_env(ghaccess.session_env(SYSTEM, OWNER, REPOS, base))
    assert stripped == base


def test_a_repos_own_commands_keep_the_limit_variables(monkeypatch):  # AC-293.4
    ghaccess = s.mod("ghaccess")
    core = s.mod("core")
    for name in ghaccess.KEEP_ENV:
        monkeypatch.setenv(name, "kept-" + name)
    env = core.repo_env()
    assert all(env.get(name) == "kept-" + name for name in ghaccess.KEEP_ENV)


# ---------------- AC-293.5: nothing outside the system ----------------

def test_a_repo_outside_the_system_is_not_in_the_session_repos_and_is_never_a_fallback(w, capsys):  # AC-293.5
    w.limited(capsys)
    code, out, text = w.session_start(capsys, w.system, w.tmp / "claude-env")
    exports = parse_exports(text)
    assert OUTSIDE not in exports["CPLAT_APP_REPOS"].split(",")
    assert exports["CPLAT_APP_PURPOSE"] == "session"
    assert "GH_TOKEN" not in exports and "GITHUB_TOKEN" not in exports
    # the empty helper entry that drops osxkeychain and `gh auth git-credential` comes before the App's helper
    helpers = [v for k, v in git_pairs(exports) if k == "credential.https://github.com.helper"]
    assert helpers[0] == "" and helpers[-1].startswith("!") and exports["GIT_TERMINAL_PROMPT"] == "0"


def test_the_additional_context_names_the_limit_and_the_reachable_repos(w, capsys):  # AC-293.4
    w.limited(capsys)
    out = w.session_start(capsys, w.system, w.tmp / "claude-env")[1]
    context = one_json(out)["hookSpecificOutput"]["additionalContext"]
    assert context.startswith(LINE) and all(r in context for r in REPOS)


# ---------------- AC-293.7: the full login for the named steps ----------------

def limit(monkeypatch):
    monkeypatch.setenv("CPLAT_GH_ACCESS", f"limited:{SYSTEM}")
    monkeypatch.setenv("CPLAT_APP_REPOS", ",".join(REPOS))
    monkeypatch.delenv("CPLAT_GH_LOGIN", raising=False)


def login_of(kw: dict) -> bool:
    return (kw.get("env") or {}).get("CPLAT_GH_LOGIN") == "1" or os.environ.get("CPLAT_GH_LOGIN") == "1"


def test_the_full_login_prints_its_step_once_in_a_limited_session(monkeypatch, capsys):  # AC-293.7
    ghaccess = s.mod("ghaccess")
    limit(monkeypatch)
    assert ghaccess.limited() == SYSTEM
    capsys.readouterr()
    assert ghaccess.full_login("test step one") == {"CPLAT_GH_LOGIN": "1"}
    assert ghaccess.full_login("test step one") == {"CPLAT_GH_LOGIN": "1"}
    assert capsys.readouterr().err.splitlines() == ["using your full GitHub login: test step one"]


def test_the_full_login_says_nothing_in_a_session_that_is_not_limited(monkeypatch, capsys):  # AC-293.7
    ghaccess = s.mod("ghaccess")
    monkeypatch.delenv("CPLAT_GH_ACCESS", raising=False)
    assert ghaccess.limited() is None
    capsys.readouterr()
    assert ghaccess.full_login("test step quiet") == {"CPLAT_GH_LOGIN": "1"}
    assert capsys.readouterr().err == ""


def test_the_scope_gives_the_login_to_the_block_alone(monkeypatch, capsys):  # AC-293.7
    ghaccess = s.mod("ghaccess")
    limit(monkeypatch)
    with ghaccess.full_login_scope("test step scope"):
        assert os.environ["CPLAT_GH_LOGIN"] == "1"
    assert "CPLAT_GH_LOGIN" not in os.environ
    assert "using your full GitHub login: test step scope" in capsys.readouterr().err


def test_a_repo_inside_the_session_never_switches_to_the_login(monkeypatch, capsys):  # AC-293.7
    ghaccess = s.mod("ghaccess")
    limit(monkeypatch)
    capsys.readouterr()
    with ghaccess.full_login_for("acme/shop-gitops", "test step inside"):
        assert "CPLAT_GH_LOGIN" not in os.environ
    with ghaccess.full_login_for(OUTSIDE, "test step outside"):
        assert os.environ["CPLAT_GH_LOGIN"] == "1"
    err = capsys.readouterr().err
    assert "test step inside" not in err and "using your full GitHub login: test step outside" in err


def test_reading_the_login_name_uses_the_full_login_and_says_so(monkeypatch, capsys):  # AC-293.7
    core = s.mod("core")
    limit(monkeypatch)
    seen = []

    def fake_run(cmd, **kw):
        seen.append((cmd, login_of(kw)))
        return subprocess.CompletedProcess(cmd, 0, "person\n", "")
    monkeypatch.setattr(core, "has_gh", lambda: True)
    monkeypatch.setattr(core, "run", fake_run)
    capsys.readouterr()
    assert core.gh_login() == "person"
    assert seen and all(login for _, login in seen)
    assert "using your full GitHub login: read your login name" in capsys.readouterr().err


def test_the_run_store_uses_the_full_login_and_says_so(monkeypatch, capsys):  # AC-293.7
    runs_store = s.mod("runs_store")
    limit(monkeypatch)
    seen = []

    def fake_run(cmd, **kw):
        seen.append(kw.get("env", {}).get("CPLAT_GH_LOGIN") == "1" or os.environ.get("CPLAT_GH_LOGIN") == "1")
        return subprocess.CompletedProcess(cmd, 0, "[]", "")
    monkeypatch.setattr(runs_store.subprocess, "run", fake_run)
    capsys.readouterr()
    runs_store.gh(["api", "user"])
    assert seen == [True]
    assert "using your full GitHub login: use the run store " in capsys.readouterr().err


def test_filing_a_platform_issue_uses_the_full_login_and_says_so(monkeypatch, capsys):  # AC-293.7
    feedback = s.mod("feedback")
    limit(monkeypatch)
    seen = []

    def fake_run(cmd, **kw):
        seen.append(login_of(kw))
        return subprocess.CompletedProcess(cmd, 0, "https://github.com/ika100/sdlc-foundry/issues/1\n", "")
    monkeypatch.setattr(feedback, "run", fake_run)
    capsys.readouterr()
    feedback.create_issue("title", "body", [])
    assert seen and all(seen)
    assert "using your full GitHub login: file an issue in " in capsys.readouterr().err


def test_creating_a_repo_uses_the_full_login_and_says_so(monkeypatch, capsys, tmp_path):  # AC-293.7
    newsvc = s.mod("newsvc")
    limit(monkeypatch)
    created = []

    def fake_bounded(cmd, timeout, **kw):
        if cmd[:3] == ["gh", "repo", "create"]:
            created.append(login_of(kw))
        return subprocess.CompletedProcess(cmd, 0, "", "")

    def fake_run(cmd, **kw):
        return subprocess.CompletedProcess(cmd, 0, "", "")
    monkeypatch.setattr(newsvc, "bounded", fake_bounded)
    monkeypatch.setattr(newsvc, "run", fake_run)
    monkeypatch.setattr(newsvc, "push_main", lambda target: None)
    capsys.readouterr()
    newsvc.create_remote("acme/shop-new", "private", "d", tmp_path)
    assert created == [True]
    assert "using your full GitHub login: create repo acme/shop-new" in capsys.readouterr().err


def test_the_topic_and_the_branch_protection_of_a_new_repo_use_the_full_login_and_say_so(monkeypatch, capsys, tmp_path):  # AC-293.7
    from types import SimpleNamespace
    newsvc = s.mod("newsvc")
    limit(monkeypatch)
    seen = []

    def fake_step(cmd, what, timeout=None):
        seen.append((cmd, login_of({})))
        return subprocess.CompletedProcess(cmd, 0, "", "")
    monkeypatch.setattr(newsvc, "create_remote", lambda *a, **k: None)
    monkeypatch.setattr(newsvc, "gh_step", fake_step)
    monkeypatch.setattr(newsvc, "topic_of", lambda req: "some-topic")
    monkeypatch.setattr(newsvc.core, "web_url", lambda slug, target: f"https://github.com/{slug}")
    req = {"want_github": True, "github": True, "org": "acme", "name": "shop-new", "visibility": "private", "description": "d",
           "shape": "service-python", "entry": {"ci_checks": ["ci"]}, "app": None, "in_system_new": False}
    capsys.readouterr()
    newsvc._publish(req, tmp_path, SimpleNamespace(did=[], next_steps=[], undo=[]))
    topic = [login for cmd, login in seen if "--add-topic" in cmd]
    protection = [login for cmd, login in seen if any("protection" in part for part in cmd)]
    assert topic == [True] and protection == [True]
    assert "using your full GitHub login: set branch protection of acme/shop-new" in capsys.readouterr().err


def test_pr_open_pushes_a_platform_update_branch_with_the_full_login_and_the_pr_with_the_app(monkeypatch, capsys, tmp_path):  # AC-293.7
    import pr as prmod
    import pr_open
    import test_pr_open as t
    limit(monkeypatch)
    ghaccess = s.mod("ghaccess")
    asked = []
    monkeypatch.setattr(ghaccess, "update_push_step", lambda repo, base, branch, slug: asked.append(branch) or "push the platform update branch X of Y")
    (tmp_path / ".git").mkdir()
    # interface: the PR body template cplat fills in
    (tmp_path / ".git" / "PR_BODY.md").write_text("## Related issues\n\n{{CLOSES}}\n")
    fake = t.Fake(tmp_path)
    logins = {}

    def run(cmd, **kw):
        logins.setdefault(" ".join(cmd[:2]), []).append(login_of(kw))
        return fake(cmd, **kw)
    monkeypatch.setattr(pr_open, "run", run)
    t.allow(tmp_path, ["Bash(gh pr create *)"])
    capsys.readouterr()
    assert prmod.main(["open", "--title", t.TITLE, "--repo", str(tmp_path)]) == 0
    assert asked == ["feature/100-x"]
    assert logins["git push"] == [True] and logins["gh pr"] == [False] * len(logins["gh pr"])
    assert "using your full GitHub login: push the platform update branch X of Y" in capsys.readouterr().err


def test_reading_the_cluster_repo_uses_the_full_login_and_says_so(monkeypatch, capsys, tmp_path):  # AC-293.7
    clusterops = s.mod("clusterops")
    limit(monkeypatch)
    seen = []

    def fake_run(cmd, **kw):
        seen.append(login_of(kw))
        return subprocess.CompletedProcess(cmd, 1, "", "stop")
    monkeypatch.setattr(clusterops, "run", fake_run)
    capsys.readouterr()
    assert clusterops.cluster_yaml("acme/ops-cluster") is None
    with pytest.raises(s.mod("core").PlatformError):
        clusterops.clone("acme/ops-cluster", tmp_path / "c")
    assert seen and all(seen)
    err = capsys.readouterr().err
    assert "using your full GitHub login: open a pull request in the cluster repo acme/ops-cluster" in err


def test_a_call_to_the_repo_of_the_system_keeps_the_app_token(monkeypatch, capsys, tmp_path):  # AC-293.7
    clusterops = s.mod("clusterops")
    limit(monkeypatch)
    assert s.mod("ghaccess").limited() == SYSTEM
    seen = []

    def fake_run(cmd, **kw):
        seen.append(login_of(kw))
        return subprocess.CompletedProcess(cmd, 1, "", "stop")
    monkeypatch.setattr(clusterops, "run", fake_run)
    capsys.readouterr()
    clusterops.cluster_yaml("acme/shop-gitops")
    assert seen == [False]
    assert "using your full GitHub login" not in capsys.readouterr().err


def _git(repo, *args):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=repo, check=True, capture_output=True)


def _branch(tmp_path, files: dict[str, str]):
    repo = tmp_path / "upd"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", "-b", "main", str(repo)], check=True)
    (repo / ".platform-version").write_text("1.0.0\n")
    (repo / ".github" / "workflows").mkdir(parents=True)
    (repo / ".github" / "workflows" / "ci.yml").write_text("name: ci\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "init")
    _git(repo, "update-ref", "refs/remotes/origin/main", "HEAD")
    _git(repo, "checkout", "-q", "-b", "update-branch")
    for name, text in files.items():
        (repo / name).parent.mkdir(parents=True, exist_ok=True)
        (repo / name).write_text(text)
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "change")
    return repo


def test_a_platform_update_branch_with_workflow_files_is_the_full_login_push(tmp_path):  # AC-293.7
    ghaccess = s.mod("ghaccess")
    repo = _branch(tmp_path, {".platform-version": "1.1.0\n", ".github/workflows/ci.yml": "name: ci2\n"})
    assert ghaccess.update_push_step(repo, "main", "update-branch", "acme/shop-api") == \
        "push the platform update branch update-branch of acme/shop-api"


@pytest.mark.parametrize("files", [{".github/workflows/ci.yml": "name: by hand\n"}, {".platform-version": "1.1.0\n"},
                                   {"README.md": "x\n"}], ids=["workflow-only", "version-only", "other"])
def test_any_other_push_keeps_the_app_token(tmp_path, files):  # AC-293.7
    ghaccess = s.mod("ghaccess")
    repo = _branch(tmp_path, files)
    assert ghaccess.update_push_step(repo, "main", "update-branch", "acme/shop-api") is None
