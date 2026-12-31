"""Spec 265 acceptance tests: the GitHub login of the slot (AC-265.14, AC-265.15, AC-265.16).

Seam: `cplat dispatch build-claim` as in `test_265_build.py`. The login is a folder named by `GH_CONFIG_DIR` with a `hosts.yml`; the
fake gh records the variables it was started with and the token that folder holds at the time of each call, and answers
`gh auth git-credential` as gh does (the variables, then the folder). The fake model can replace the token in the folder during
the build (`renew`) and asks git's credential helper of the clone before and after, so "no restart" is observed.
"""
import pytest

import support_265 as s
from dispatch_world import world  # noqa: F401  (fixture)

NOTE = "{var} is set, so the gh login in GH_CONFIG_DIR is not used and the token cannot be renewed during the build"


def hosts(token: str, host: str = "github.com") -> str:
    return f"{host}:\n    user: some-bot\n    oauth_token: {token}\n    git_protocol: https\n"


@pytest.fixture()
def slot_world(world):
    s.route_clones(world)
    return world


@pytest.fixture()
def login(world, monkeypatch, tmp_path):
    """A gh login folder with token `old-token`; no GitHub variable in the environment."""
    folder = tmp_path / "slot-gh"
    folder.mkdir()
    (folder / "hosts.yml").write_text(hosts("old-token"))
    monkeypatch.delenv("GH_TOKEN", raising=False)
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    monkeypatch.setenv("GH_CONFIG_DIR", str(folder))
    return folder


# ---------------------------------------------------------------- AC-265.14

def test_a_login_in_gh_config_dir_builds_the_claim_and_every_call_reads_it_ac_265_14(slot_world, login):  # AC-265.14
    world = slot_world
    s.install_slot(world, {"then": "done"})
    r, out = s.build(world, s.fix_claim_doc(world))
    assert r.rc == 0, r
    o = s.load(out)
    assert o["outcome"] == "ready-to-land" and o["head_commit"] == s.origin_head(world, "fix/issue-42")
    [call] = s.slot_calls(world)
    assert call["env"]["GH_TOKEN"] is None and call["env"]["GITHUB_TOKEN"] is None      # the build sets no GitHub variable
    assert call["env"]["GH_CONFIG_DIR"] == str(login)
    creds = [e["cred"] for e in world._gh()["log"]]
    assert creds and all(c["GH_TOKEN"] is None and c["GITHUB_TOKEN"] is None and c["GH_CONFIG_DIR"] == str(login) for c in creds)


def test_a_token_replaced_in_the_folder_during_the_build_is_used_without_a_restart_ac_265_14(slot_world, login):  # AC-265.14
    world = slot_world
    s.install_slot(world, {"then": "done", "renew": hosts("new-token")})
    r, out = s.build(world, s.fix_claim_doc(world))
    assert r.rc == 0, r
    import json
    assert json.loads((world.tmp / "fake265" / "cred.json").read_text()) == ["old-token", "new-token"]      # git's helper in the clone
    [create] = [e for e in world._gh()["log"] if e["argv"][:2] == ["pr", "create"]]
    assert create["cred"]["GH_TOKEN"] is None and create["cred"]["GITHUB_TOKEN"] is None      # the next gh call sets no variable
    assert s.origin_head(world, "fix/issue-42") == s.load(out)["head_commit"]


# ---------------------------------------------------------------- AC-265.15

@pytest.mark.parametrize("var, other", [("GH_TOKEN", "GITHUB_TOKEN"), ("GITHUB_TOKEN", "GH_TOKEN")])
def test_a_variable_wins_over_the_login_and_one_line_says_so_ac_265_15(slot_world, login, monkeypatch, var, other):  # AC-265.15
    world = slot_world
    monkeypatch.setenv(var, "from-variable")
    s.install_slot(world, {"then": "done"})
    r, out = s.build(world, s.fix_claim_doc(world))
    assert r.rc == 0, r
    notes = [ln for ln in r.err.splitlines() if "GH_CONFIG_DIR" in ln]
    assert len(notes) == 1 and NOTE.format(var=var) in notes[0], r.err
    [call] = s.slot_calls(world)
    assert call["env"][var] == "from-variable" and call["env"][other] is None      # as the caller set it


def test_the_note_names_gh_token_when_both_variables_are_set_ac_265_15(slot_world, login, monkeypatch):  # AC-265.15
    world = slot_world
    monkeypatch.setenv("GH_TOKEN", "a")
    monkeypatch.setenv("GITHUB_TOKEN", "b")
    s.install_slot(world, {"then": "done"})
    r, out = s.build(world, s.fix_claim_doc(world))
    assert r.rc == 0, r
    assert NOTE.format(var="GH_TOKEN") in r.err and NOTE.format(var="GITHUB_TOKEN") not in r.err


def test_the_note_appears_with_a_login_and_not_without_one_ac_265_15(slot_world, login, monkeypatch, tmp_path):  # AC-265.15
    world = slot_world
    monkeypatch.setenv("GH_TOKEN", "from-variable")
    s.install_slot(world, {"then": "done"})
    monkeypatch.setenv("GH_CONFIG_DIR", str(tmp_path / "empty-folder"))
    r, out = s.build(world, s.fix_claim_doc(world))
    assert r.rc == 0, r
    assert "GH_CONFIG_DIR is not used" not in r.err
    monkeypatch.setenv("GH_CONFIG_DIR", str(login))
    r, out = s.build(world, s.fix_claim_doc(world))
    assert NOTE.format(var="GH_TOKEN") in r.err, r.err


def test_a_login_without_a_variable_prints_no_note_ac_265_15(slot_world, login):  # AC-265.15
    world = slot_world
    s.install_slot(world, {"then": "done"})
    r, out = s.build(world, s.fix_claim_doc(world))
    assert r.rc == 0, r
    assert "is set, so the gh login" not in r.err and "GH_CONFIG_DIR is not used" not in r.err


# ---------------------------------------------------------------- AC-265.16

def refuse_github(world, why_text=None):
    s.install_slot(world)
    before = s.origin_refs(world)
    r, out = s.build(world, s.fix_claim_doc(world))
    assert r.rc == 1 and "missing credential: GH_TOKEN" in r.err, r
    assert "GH_TOKEN" in r.err and "GH_CONFIG_DIR" in r.err, r      # both ways to give one
    assert not out.exists() and s.origin_refs(world) == before and s.slot_calls(world) == []
    assert not any(a[:2] == ["pr", "create"] for a in world.gh_calls())


def test_without_a_variable_and_gh_config_dir_unset_the_build_is_refused_ac_265_16(slot_world, monkeypatch):  # AC-265.16
    monkeypatch.delenv("GH_TOKEN", raising=False)
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    monkeypatch.delenv("GH_CONFIG_DIR", raising=False)
    refuse_github(slot_world)


@pytest.mark.parametrize("content", [None, "", "not: [valid", "gitlab.com:\n    oauth_token: x\n", "github.com:\n    user: bot\n",
                                     "github.com:\n    oauth_token: ''\n"])
def test_a_folder_without_a_usable_login_is_refused_ac_265_16(slot_world, login, content):  # AC-265.16
    hosts_file = login / "hosts.yml"
    if content is None:
        hosts_file.unlink()
    else:
        hosts_file.write_text(content)
    refuse_github(slot_world)


def test_a_folder_that_does_not_exist_is_refused_ac_265_16(slot_world, monkeypatch, tmp_path):  # AC-265.16
    monkeypatch.delenv("GH_TOKEN", raising=False)
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    monkeypatch.setenv("GH_CONFIG_DIR", str(tmp_path / "no-such-folder"))
    refuse_github(slot_world)


def test_a_login_in_the_default_folder_never_counts_ac_265_16(slot_world, monkeypatch, tmp_path):  # AC-265.16
    for name in ("GH_TOKEN", "GITHUB_TOKEN", "GH_CONFIG_DIR"):
        monkeypatch.delenv(name, raising=False)
    for home in (tmp_path / "home" / ".config" / "gh", tmp_path / "config" / "gh"):
        home.mkdir(parents=True, exist_ok=True)
        (home / "hosts.yml").write_text(hosts("default-folder-token"))
    refuse_github(slot_world)


def test_a_missing_claude_credential_is_refused_whatever_stored_login_exists_ac_265_16(slot_world, login, monkeypatch, tmp_path):  # AC-265.16
    world = slot_world
    for name in ("CLAUDE_CODE_OAUTH_TOKEN", "ANTHROPIC_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    (tmp_path / "home" / ".claude").mkdir(parents=True, exist_ok=True)
    (tmp_path / "home" / ".claude" / ".credentials.json").write_text('{"claudeAiOauth": {"accessToken": "stored"}}')
    s.install_slot(world)
    before = s.origin_refs(world)
    r, out = s.build(world, s.fix_claim_doc(world))
    assert r.rc == 1 and "missing credential: CLAUDE_CODE_OAUTH_TOKEN" in r.err, r
    assert "missing credential: GH_TOKEN" not in r.err, r      # the login in GH_CONFIG_DIR is accepted: only the Claude credential is refused
    assert not out.exists() and s.origin_refs(world) == before and s.slot_calls(world) == []
