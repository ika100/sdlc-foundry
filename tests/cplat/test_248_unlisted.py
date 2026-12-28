"""Spec 248 acceptance tests: components no system lists (AC-248.7), the system repo reader behind the check (AC-248.1) and
`/component:add --system <owner>/<repo>` from any directory (AC-248.7).

Contract: docs/specs/248-.../design.md ("`systemrepo`", "Unlisted components", "`/component:add --system`"). GitHub is faked at
the `systemrepo.gh` seam (support_248.SystemGh); the fleet runs in the fleet world of spec 096 (a fake `fleet.gh`, bare repos);
the doctor runs its checks on temporary repos with the machine checks stubbed."""
import pytest

import core
import doctor
import ship
from fleet_world import TARGET, row, seed, world  # noqa: F401  (fixtures)
from support_248 import ORG, REASONS, SERVER, SLUG, World, component_repo, errors, install_systemrepo, mod, svc_doc, system_repo

LISTED = f"listed in {SLUG}"
SYSTEM_SRC = "gh:ika100/sdlc-foundry/templates/system"
PR_URL = f"{SERVER}/{SLUG}/pull/7"


def fix(name: str, slug: str) -> str:
    return f"/component:add {name} --system {slug}"


def quiet_machine(monkeypatch):
    """The doctor's checks that need the machine are stubbed; the checks of the repo run for real."""
    import doctor_app
    import doctor_packages
    import gates
    import notify_config
    for name in ("check_tools", "check_gh", "check_docker", "check_kube", "check_kube_envs", "plugin_rows", "check_platform_source",
                 "check_session", "check_migration", "check_repo", "check_retro_schedule", "check_ci_runner"):
        monkeypatch.setattr(doctor, name, lambda *a, **k: [])
    monkeypatch.setattr(doctor, "check_run_store", lambda: doctor.check(doctor.OK, "run store", "stub"))
    monkeypatch.setattr(doctor_app, "check_app", lambda repo: [])
    monkeypatch.setattr(doctor_packages, "check_packages_token", lambda repo: [])
    monkeypatch.setattr(gates, "check_gates", lambda repo: [])
    monkeypatch.setattr(notify_config, "doctor_checks", lambda: [])
    monkeypatch.setattr(ship, "secret_names", lambda repo: ["GITOPS_TOKEN"])


def listing(repo):
    return [r for r in doctor._all_checks(repo) if r["name"] == "system listing"]


# ---------------- the reader of a system repo ----------------

def test_a_system_repo_is_read_into_its_system_and_the_repos_of_its_components(monkeypatch):  # AC-248.1
    gh = install_systemrepo(monkeypatch)
    doc = svc_doc("shop", "shop-api")
    doc["components"]["no-repo"] = dict(doc["components"]["shop-api"])
    del doc["components"]["no-repo"]["repo"]
    gh.add(SLUG, {"shop": doc})
    found = mod("systemrepo").read(SLUG)
    assert (found.slug, found.system) == (SLUG, "shop")
    assert found.components == {"shop-api": f"{ORG}/shop-api", "no-repo": ""}
    assert mod("systemrepo").check(SLUG).system == "shop"


@pytest.mark.parametrize("case,reason", [
    ("missing", REASONS["missing"]),
    ("not-a-system", REASONS["not-a-system"]),
    ("several", "holds several systems (alpha, beta)"),
])
def test_a_system_repo_that_cannot_be_read_says_why(monkeypatch, case, reason):  # AC-248.1
    gh = install_systemrepo(monkeypatch)
    if case == "not-a-system":
        gh.add(SLUG, None)
    elif case == "several":
        gh.add(SLUG, {"alpha": svc_doc("alpha", "a-api"), "beta": svc_doc("beta", "b-api")})
    with pytest.raises(core.PlatformError) as e:
        mod("systemrepo").read(SLUG)
    assert reason in str(e.value)


def test_the_check_needs_the_right_to_open_a_pull_request_the_read_does_not(monkeypatch):  # AC-248.1
    gh = install_systemrepo(monkeypatch)
    gh.add(SLUG, {"shop": svc_doc()}, push=False)
    assert mod("systemrepo").read(SLUG).system == "shop"
    with pytest.raises(core.PlatformError) as e:
        mod("systemrepo").check(SLUG)
    assert REASONS["no-write"] in str(e.value)


def test_a_component_is_listed_by_its_repo_slug_else_by_its_name(monkeypatch):  # AC-248.7
    gh = install_systemrepo(monkeypatch)
    doc = svc_doc("shop", "shop-api")
    doc["components"]["web"] = dict(doc["components"]["shop-api"])
    del doc["components"]["web"]["repo"]
    gh.add(SLUG, {"shop": doc})
    sysmod = mod("systemrepo")
    found = sysmod.read(SLUG)
    assert sysmod.lists(found, f"{ORG}/shop-api") is True
    assert sysmod.lists(found, f"{ORG.upper()}/SHOP-API") is True          # the repo slug, case-insensitive
    assert sysmod.lists(found, f"{ORG}/web") is True                        # an entry that names no repo: its name is the repo name
    assert sysmod.lists(found, f"{ORG}/other") is False


# ---------------- AC-248.7: the doctor ----------------

def test_the_doctor_says_a_listed_component_is_listed(tmp_path, monkeypatch):  # AC-248.7
    quiet_machine(monkeypatch)
    install_systemrepo(monkeypatch).add(SLUG, {"shop": svc_doc("shop", "shop-api")})
    [r] = listing(component_repo(tmp_path))
    assert (r["status"], r["detail"]) == ("ok", LISTED)


def test_the_doctor_warns_about_a_linked_component_the_system_does_not_list(tmp_path, monkeypatch):  # AC-248.7
    quiet_machine(monkeypatch)
    install_systemrepo(monkeypatch).add(SLUG, {"shop": svc_doc("shop", "other-api")})
    [r] = listing(component_repo(tmp_path))
    assert (r["status"], r["detail"], r["fix"]) == ("warn", f"shop-api is not listed in {SLUG}", fix("shop-api", SLUG))


def test_the_doctor_warns_about_a_component_that_belongs_to_no_system(tmp_path, monkeypatch):  # AC-248.7
    quiet_machine(monkeypatch)
    install_systemrepo(monkeypatch)
    [r] = listing(component_repo(tmp_path, link=None))
    assert (r["status"], r["detail"]) == ("warn", "shop-api belongs to no system (no .platform-app.yml)")
    assert r["fix"] == fix("shop-api", f"{ORG}/<system repo>")


def test_the_doctor_does_not_guess_when_the_system_repo_cannot_be_read(tmp_path, monkeypatch):  # AC-248.7
    quiet_machine(monkeypatch)
    install_systemrepo(monkeypatch)                                           # the repo is not on this fake GitHub
    [r] = listing(component_repo(tmp_path))
    assert (r["status"], r["detail"]) == ("ok", f"not checked: {SLUG}: {REASONS['missing']}")


def test_a_library_is_checked_like_every_component(tmp_path, monkeypatch):  # AC-248.7
    quiet_machine(monkeypatch)
    install_systemrepo(monkeypatch).add(SLUG, {"shop": svc_doc("shop", "shop-api")})
    [r] = listing(component_repo(tmp_path, "retry-lib", "library-python"))
    assert (r["status"], r["detail"], r["fix"]) == ("warn", f"retry-lib is not listed in {SLUG}", fix("retry-lib", SLUG))


OTHER = f"{ORG}/other-gitops"


def doctor_rc(repo, capsys):
    capsys.readouterr()
    return doctor.main(["--repo", str(repo)]), capsys.readouterr().out


@pytest.mark.parametrize("failing", [False, True], ids=["nothing-else-wrong", "another-check-fails"])
def test_the_doctor_exit_code_is_the_one_it_has_without_the_lines(tmp_path, monkeypatch, capsys, failing):  # AC-248.7
    quiet_machine(monkeypatch)
    if failing:
        monkeypatch.setattr(doctor, "check_gh", lambda *a, **k: [doctor.check(doctor.FAIL, "gh", "not logged in")])
    gh = install_systemrepo(monkeypatch)
    gh.add(SLUG, {"shop": svc_doc("shop", "shop-api")})
    gh.add(OTHER, {"other": svc_doc("other", "elsewhere-api")})
    without, listed_out = doctor_rc(component_repo(tmp_path / "listed"), capsys)       # the exit code without any listing line
    assert without == (1 if failing else 0)
    assert "system listing" in listed_out and "/component:add" not in listed_out
    cases = {"unlisted": component_repo(tmp_path / "a", "stray", link=SLUG),
             "no link": component_repo(tmp_path / "b", "stray", link=None),
             "listed under another repo of the owner": component_repo(tmp_path / "c", "elsewhere-api", link=SLUG)}
    for what, repo in cases.items():
        rc, out = doctor_rc(repo, capsys)
        assert "system listing" in out and f"/component:add {repo.name} --system" in out, (what, out)
        assert rc == without, what


def test_the_doctor_checks_the_linked_system_repo_only(tmp_path, monkeypatch):  # AC-248.7
    quiet_machine(monkeypatch)
    gh = install_systemrepo(monkeypatch)
    gh.add(SLUG, {"shop": svc_doc("shop", "shop-api")})
    gh.add(OTHER, {"other": svc_doc("other", "elsewhere-api")})
    [r] = listing(component_repo(tmp_path, "elsewhere-api", link=SLUG))   # another repo of the owner lists it, the linked one does not
    assert (r["status"], r["detail"], r["fix"]) == ("warn", f"elsewhere-api is not listed in {SLUG}", fix("elsewhere-api", SLUG))


def test_the_doctor_of_a_system_repo_has_no_listing_row(tmp_path, monkeypatch):  # AC-248.7
    quiet_machine(monkeypatch)
    install_systemrepo(monkeypatch)
    assert listing(system_repo(tmp_path, {"shop": svc_doc()})) == []


# ---------------- AC-248.7: /platform:fleet update ----------------

def link(slug: str):
    def mutate(work):
        (work / ".platform-app.yml").write_text(f"gitops_apps:\n  - {slug}\n")
    return mutate


def owner_world(world, monkeypatch, system_docs=None):
    """acme's repos, all up to date: a system repo, a listed component, an unlisted one with a link, one with none, a cluster repo."""
    gh = install_systemrepo(monkeypatch)
    world.add(SLUG, TARGET, src=SYSTEM_SRC)
    world.add("acme/shop-api", TARGET, mutate=link(SLUG))
    world.add("acme/stray", TARGET, mutate=link(SLUG))
    world.add("acme/orphan", TARGET)
    world.add("acme/home", TARGET, src="gh:ika100/sdlc-foundry/templates/cluster-gitops")
    if system_docs is not False:
        gh.add(SLUG, system_docs or {"shop": svc_doc("shop", "shop-api")})
    return gh


LINES = [
    f"unlisted: {ORG}/orphan: no system repo of {ORG} lists it; fix: {fix('orphan', f'{ORG}/<system repo>')}",
    f"unlisted: {ORG}/stray: no system repo of {ORG} lists it; fix: {fix('stray', SLUG)}",
]


def test_the_fleet_adds_one_line_per_unlisted_component_of_the_owner(world, monkeypatch):  # AC-248.7
    owner_world(world, monkeypatch)
    rc, out, err = world.run()
    assert rc == 0, err
    assert [ln.strip() for ln in out.splitlines() if ln.strip().startswith("unlisted:")] == LINES
    assert not [ln for ln in out.splitlines() if "shop-api" in ln and "unlisted" in ln]
    assert not world.writes()


def test_the_fleet_lines_are_in_a_dry_run_too(world, monkeypatch):  # AC-248.7
    owner_world(world, monkeypatch)
    rc, out, err = world.run("--dry-run")
    assert rc == 0, err
    assert [ln.strip() for ln in out.splitlines() if ln.strip().startswith("unlisted:")] == LINES


def test_the_fleet_json_lists_the_unlisted_components_and_keeps_its_exit(world, monkeypatch):  # AC-248.7
    owner_world(world, monkeypatch)
    rc, doc, _ = world.json()
    assert rc == 0 and doc["exit"] == 0
    assert doc["unlisted"] == [
        {"repo": f"{ORG}/orphan", "system_repo": None, "fix": fix("orphan", f"{ORG}/<system repo>")},
        {"repo": f"{ORG}/stray", "system_repo": SLUG, "fix": fix("stray", SLUG)},
    ]
    assert row(doc, f"{ORG}/orphan")["outcome"] == "up to date"


def test_the_fleet_does_not_report_what_a_system_lists(world, monkeypatch):  # AC-248.7
    docs = {"shop": svc_doc("shop", "shop-api")}
    docs["shop"]["components"].update({n: dict(docs["shop"]["components"]["shop-api"], repo=f"{ORG}/{n}") for n in ("stray", "orphan")})
    owner_world(world, monkeypatch, docs)
    rc, doc, _ = world.json()
    assert rc == 0 and doc["unlisted"] == []


def test_the_fleet_counts_a_component_listed_by_another_system_repo_of_the_owner(world, monkeypatch):  # AC-248.7
    gh = owner_world(world, monkeypatch)
    world.add(OTHER, TARGET, src=SYSTEM_SRC)
    other = svc_doc("other", "stray")                                     # `stray` is linked to the shop repo, which does not list it
    gh.add(OTHER, {"other": other})
    rc, doc, _ = world.json()
    assert rc == 0 and doc["exit"] == 0
    assert [u["repo"] for u in doc["unlisted"]] == [f"{ORG}/orphan"]


def test_the_fleet_does_not_guess_when_the_system_repo_cannot_be_read(world, monkeypatch):  # AC-248.7
    owner_world(world, monkeypatch, system_docs=False)
    rc, out, err = world.run()
    assert rc == 0, err
    unlisted = [ln.strip() for ln in out.splitlines() if ln.strip().startswith("unlisted:")]
    assert unlisted == [f"unlisted: not checked for {ORG} ({SLUG}: {REASONS['missing']})"]


def test_an_only_run_adds_no_unlisted_lines(world, monkeypatch):  # AC-248.7
    owner_world(world, monkeypatch)
    rc, doc, _ = world.json("--only", f"{ORG}/orphan")
    assert rc == 0 and not doc.get("unlisted")


# ---------------- AC-248.7: /component:add --system from any directory ----------------

ANSWERS = "_src_path: gh:ika100/sdlc-foundry/templates/service-go\nport: 8080\n"


def add(w, *argv):
    other = w.tmp / "elsewhere"
    other.mkdir(exist_ok=True)
    w.mp.chdir(other)
    return w.cplat("component", "add", *argv)


def test_component_add_opens_the_pull_request_in_the_system_repo_from_any_directory(tmp_path, monkeypatch, capsys):  # AC-248.7
    w = World(tmp_path, monkeypatch, capsys)
    w.system({"shop": svc_doc("shop", "other-api")})
    w.answers[f"{ORG}/shop-api"] = ANSWERS
    rc, out, err = add(w, "shop-api", "--system", SLUG)
    assert rc == 0, err
    assert f"opened {PR_URL}" in out and len(w.prs) == 1
    assert w.listed()["shop-api"]["repo"] == f"{ORG}/shop-api"
    assert not (tmp_path / "clone-1").exists()                          # the temporary clone is removed
    assert (tmp_path / "elsewhere").is_dir() and not list((tmp_path / "elsewhere").iterdir())


def test_component_add_lists_a_library_without_a_topic(tmp_path, monkeypatch, capsys):  # AC-248.7
    w = World(tmp_path, monkeypatch, capsys)
    w.system({"shop": svc_doc("shop", "other-api")})
    w.answers[f"{ORG}/retry-lib"] = "_src_path: gh:ika100/sdlc-foundry/templates/library-python\n"
    w.topics[f"{ORG}/retry-lib"] = []                                     # a library carries no deployable-service topic
    rc, out, err = add(w, "retry-lib", "--system", SLUG)
    assert rc == 0, err
    entry = w.listed()["retry-lib"]
    assert (entry["type"], entry["lang"], entry["repo"]) == ("library", "python", f"{ORG}/retry-lib")


def test_component_add_takes_the_system_repo_not_a_system_name(tmp_path, monkeypatch, capsys):  # AC-248.7
    w = World(tmp_path, monkeypatch, capsys)
    w.system()
    rc, _, err = add(w, "shop-api", "--system", "shop")
    assert rc == 1 and errors(err) == ["ERROR: --system takes the system repo <owner>/<repo>, not a system name"], err
    assert w.prs == []
