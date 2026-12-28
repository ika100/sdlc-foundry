"""Spec 248 acceptance tests: `/component:new` needs `--system` and lists the component (AC-248.1); `/system:new` lists every
component, a library included, and registers a library-only system nowhere (AC-248.2).

Contract: docs/specs/248-.../design.md ("`/component:new`", "`/system:new`"). GitHub is faked at the seams the design names
(support_248.World): `systemrepo.gh` serves the system repos and the caller's rights, `systemrepo.clone` hands out a clone of a
bare origin, `newsvc.run` records the `gh` commands, `gitops._create_pr` opens or refuses the pull request. The component repo is
a real copier render (`--skip-tasks`). The new module `systemrepo` is imported inside the World, so a missing one fails the test."""
import subprocess

import pytest
import yaml

import core
import ship
from support_248 import ORG, REASONS, SERVER, SLUG, World, errors, fixes, install_systemrepo, svc_doc

NEED_SYSTEM = "ERROR: a component belongs to a system: pass --system <owner>/<repo> for an existing system, or create one with /system:new <manifest>"
PR_URL = f"{SERVER}/{SLUG}/pull/7"


@pytest.fixture()
def w(tmp_path, monkeypatch, capsys):
    return World(tmp_path, monkeypatch, capsys)


def gone(w, name="shop-api"):
    """Nothing was created: no GitHub repo, no directory, no pull request."""
    assert w.created() == [] and w.prs == [] and not w.target(name).exists()


# ---------------- AC-248.1: --system is required, for every type ----------------

@pytest.mark.parametrize("type_,lang", [("service", "go"), ("website", "typescript"), ("library", "python")])
def test_without_system_it_fails_before_creating_anything(w, type_, lang):  # AC-248.1
    w.system()
    rc, out, err = w.new(system=None, type_=type_, lang=lang)
    assert rc == 1 and errors(err) == [NEED_SYSTEM], err
    gone(w)


def test_a_system_name_without_a_slash_fails_before_creating_anything(w):  # AC-248.1
    w.system()
    rc, _, err = w.new(system="shop")
    assert rc == 1 and errors(err) == ["ERROR: --system takes the system repo <owner>/<repo>, not a system name"], err
    gone(w)


@pytest.mark.parametrize("case,reason", [
    ("missing", REASONS["missing"]),
    ("not-a-system", REASONS["not-a-system"]),
    ("several", "holds several systems (alpha, beta)"),
    ("no-write", REASONS["no-write"]),
])
def test_a_system_repo_that_fails_the_check_stops_before_creating_anything(w, case, reason):  # AC-248.1
    if case == "not-a-system":
        w.other_repo(SLUG, None)
    elif case == "several":
        w.system({"alpha": svc_doc("alpha", "a-api"), "beta": svc_doc("beta", "b-api")})
    elif case == "no-write":
        w.system(push=False)
    rc, _, err = w.new()
    assert rc == 1 and f"ERROR: system repo {SLUG}: {reason}" in errors(err), err
    gone(w)


def test_it_checks_the_system_repo_before_it_creates_the_component_repo(w):  # AC-248.1
    w.system()
    rc, _, err = w.new()
    assert rc == 0, err
    assert w.seen_at_create is not None and w.seen_at_create > 0     # the system repo was read before `gh repo create`


# ---------------- AC-248.1: the component repo, its link and one pull request ----------------

def test_it_creates_the_repo_links_it_to_the_system_and_opens_one_pull_request(w):  # AC-248.1
    w.system()
    rc, out, err = w.new()
    assert rc == 0, err
    target = w.target()
    assert ship.gitops_apps(target) == [SLUG]
    assert (target / ".platform-app.yml").read_text().endswith(f"gitops_apps:\n  - {SLUG}\n")
    assert "templates/service-go" in (target / ".copier-answers.yml").read_text()
    assert [c[3] for c in w.created()] == [f"{ORG}/shop-api"]
    assert f"listed shop-api in {SLUG}: {PR_URL}" in out
    assert len(w.prs) == 1
    assert w.listed()["shop-api"]["repo"] == f"{ORG}/shop-api"


def test_a_library_gets_the_link_and_is_listed_too(w):  # AC-248.1
    w.system()
    rc, out, err = w.new(name="retry-lib", type_="library", lang="python")
    assert rc == 0, err
    assert ship.gitops_apps(w.target("retry-lib")) == [SLUG]
    assert not any("--add-topic" in c for c in w.calls)             # a library needs no deployable-service topic
    entry = w.listed()["retry-lib"]
    assert (entry["type"], entry["lang"], entry["repo"]) == ("library", "python", f"{ORG}/retry-lib")
    assert f"listed retry-lib in {SLUG}: {PR_URL}" in out


def test_a_component_of_another_owner_is_created_under_the_owner_of_the_system(w):  # AC-248.1
    w.system(slug="other-org/shop-gitops")
    rc, out, err = w.new("--dry-run", system="other-org/shop-gitops")
    assert rc == 0, err
    assert "other-org/shop-api" in out and f"{ORG}/shop-api" not in out


def test_the_default_is_a_python_service(w):  # AC-248.1
    w.system()
    rc, _, err = w.cplat("component", "new", "shop-py", "A thing", "--skip-tasks", "--dir", w.tmp / "out", "--system", SLUG)
    assert rc == 0, err
    assert "templates/service-python" in (w.target("shop-py") / ".copier-answers.yml").read_text()


def test_an_invalid_pair_fails_listing_the_valid_pairs_and_creates_nothing(w):  # AC-248.1
    w.system()
    rc, _, err = w.new(type_="library", lang="go")
    assert rc == 1 and "library/go is not a valid component type" in err
    assert "service/python, service/java, service/go" in err and "library/java" in err
    gone(w)


@pytest.mark.parametrize("flag,use", [
    (["--web"], "--type website --lang typescript"),
    (["--gitops"], "cplat system new"),
    (["--library"], "--type library --lang python"),
    (["--app", "acme/x"], "--system"),
    (["--type", "service-go"], "--type service --lang go"),
])
def test_the_4x_flags_fail_naming_their_replacement(w, flag, use):  # AC-248.1
    w.system()
    rc, _, err = w.cplat("component", "new", "shop-api", "A thing", *flag, "--system", SLUG, "--dir", w.tmp / "out")
    assert rc == 1 and use in err, err
    gone(w)


# ---------------- AC-248.1: when the pull request fails ----------------

def test_a_failed_pull_request_keeps_the_repo_and_prints_the_command_that_finishes_the_step(w):  # AC-248.1
    w.system()
    w.pr_error = "pull requests are disabled for this repository"
    rc, out, err = w.new()
    assert rc == 1
    [line] = errors(err)
    assert line.startswith(f"ERROR: {ORG}/shop-api is created and kept, but listing it in {SLUG} failed: ")
    assert "pull requests are disabled for this repository" in line
    assert fixes(err) == [f"fix: /component:add shop-api --system {SLUG}"], err
    assert len(w.created()) == 1 and w.target().is_dir()
    assert ship.gitops_apps(w.target()) == [SLUG]


# ---------------- AC-248.1: dry run, no GitHub, and the system's own call ----------------

def test_a_dry_run_checks_the_system_repo_first_and_creates_nothing(w):  # AC-248.1
    w.system()
    rc, out, err = w.new("--dry-run")
    assert rc == 0, err
    lines = out.splitlines()
    check = next(i for i, ln in enumerate(lines) if f"check system repo {SLUG} (one system, you can open a PR)" in ln)
    assert check < next(i for i, ln in enumerate(lines) if "render templates/service-go" in ln)
    assert w.sysgh.calls                                           # the check is a read-only call to GitHub
    gone(w)


def test_without_github_it_makes_no_outward_call_and_names_the_step_to_finish(w):  # AC-248.1
    rc, out, err = w.new("--no-github")                            # the system repo is not on GitHub at all
    assert rc == 0, err
    assert w.sysgh.calls == [] and w.calls == [] and w.prs == []
    assert ship.gitops_apps(w.target()) == [SLUG]
    assert f"after the repo is on GitHub: /component:add shop-api --system {SLUG}" in out


def test_a_component_of_system_new_runs_no_check_and_opens_no_pull_request(w):  # AC-248.1
    rc, out, err = w.new("--in-system-new")                        # `/system:new` lists every component in its own PR (AC-248.2)
    assert rc == 0, err
    assert w.sysgh.calls == [] and w.prs == []
    assert ship.gitops_apps(w.target()) == [SLUG]


def test_the_prompt_of_component_new_names_the_required_system_flag():  # AC-248.1
    text = (core.PLATFORM_ROOT / "plugins" / "component" / "commands" / "new.md").read_text()
    assert "--system" in text and "/system:new" in text
    assert "--system ignored" not in text


# ---------------- AC-248.2: /system:new with only libraries ----------------

def system_new(tmp_path, monkeypatch, capsys, libs):
    """`cplat system new` of a manifest whose components are the libraries `libs`, GitHub faked: returns (code, out, calls, composed)."""
    import newapp
    import newsvc
    install_systemrepo(monkeypatch)                                # `systemrepo.check` of a component of `system new` would fail here
    calls, composed, made = [], [], set()

    def fake_run(cmd, **kw):
        if cmd[0] == "gh":
            calls.append(list(cmd))
            if cmd[:3] == ["gh", "repo", "create"]:
                made.add(cmd[3].split("/")[-1])
            return subprocess.CompletedProcess(cmd, 0, "", "")
        return core.run(cmd, **kw)

    def compose_main(argv):
        composed.append(list(argv))
        print(f"opened {SERVER}/{ORG}/libs-gitops/pull/3")
        return 0

    monkeypatch.setattr(core, "has_gh", lambda: True)
    monkeypatch.setattr(newsvc, "run", fake_run)
    monkeypatch.setattr(newsvc, "push_main", lambda target: None)
    monkeypatch.setattr(newapp, "_remote_exists", lambda slug: False)
    monkeypatch.setattr(newapp, "_published", lambda slug: slug.split("/")[-1] in made)
    monkeypatch.setattr(newapp.compose, "main", compose_main)
    manifest = tmp_path / "system.yml"
    manifest.write_text(yaml.safe_dump({"system": "libs", "owner": "team-libs", "components": [
        {"name": n, "description": f"The {n}", "type": "library", "lang": "python"} for n in libs]}))
    capsys.readouterr()
    code = newapp.main([str(manifest), "--org", ORG, "--dir", str(tmp_path / "out"), "--skip-tasks"])
    return code, capsys.readouterr().out, calls, composed


def test_a_system_of_libraries_lists_every_library_in_one_pull_request(tmp_path, monkeypatch, capsys):  # AC-248.2
    code, out, calls, composed = system_new(tmp_path, monkeypatch, capsys, ["retry-lib", "log-lib"])
    assert code == 0, out
    assert len(composed) == 1 and composed[0][0] == "add" and "--pr" in composed[0]
    assert sorted(a for a in composed[0][1:] if not a.startswith("--") and "/" not in a) == ["log-lib", "retry-lib"]
    assert sorted(c[3] for c in calls if c[:3] == ["gh", "repo", "create"]) == [f"{ORG}/libs-gitops", f"{ORG}/log-lib", f"{ORG}/retry-lib"]


def test_every_library_repo_of_a_system_names_its_system_repo(tmp_path, monkeypatch, capsys):  # AC-248.2
    libs = ["retry-lib", "log-lib"]
    code, out, _, composed = system_new(tmp_path, monkeypatch, capsys, libs)
    assert code == 0, out
    for name in libs:                                              # every component repo is linked, and the one listing PR names it
        assert ship.gitops_apps(tmp_path / "out" / name) == [f"{ORG}/libs-gitops"], name
        assert (tmp_path / "out" / name / ".platform-app.yml").read_text() == f"gitops_apps:\n  - {ORG}/libs-gitops\n"
        assert len(composed) == 1 and name in composed[0], composed


def test_a_system_of_libraries_creates_no_cluster_repo_and_registers_nowhere(tmp_path, monkeypatch, capsys):  # AC-248.2
    code, out, calls, composed = system_new(tmp_path, monkeypatch, capsys, ["retry-lib"])
    assert code == 0, out
    made = [c[3] for c in calls if c[:3] == ["gh", "repo", "create"]]
    assert not [m for m in made if "cluster" in m]
    assert "nothing to deploy: registered on no cluster" in out
    assert "cluster-up" not in out and "GITOPS_TOKEN" not in out and "cluster add" not in out
    assert not [c for c in composed if c[0] != "add"]
