"""Spec 247 acceptance tests: the system repo installs no operators (AC-247.1), the cluster repo's check (AC-247.2), the pointer recipes
(AC-247.3).

Contract: docs/specs/247-.../design.md, sections "Render", "Cluster repo check", "gitops-app template". The renderer runs as a script in a
hand-built checkout (system_fixtures.render5), the cluster check as a script in a Copier render of templates/cluster-gitops with a `gh` stub.
Everything the feature adds is reached inside the test body, so a missing function, line or file fails the test, not the collection."""
import json
import re
import subprocess

import pytest
import yaml

import cluster_fixtures as cf
from backup_fixtures import bdoc
from cluster_fixtures import ORG, base, cluster_repo, platform_module, render_ok, rendered, script, stubs, sys_doc, system_repo, write_cluster
from resources_fixtures import comp, db, system, tree
from scale_fixtures import cpu, lag, queue_system, sdoc
from system_fixtures import ROOT, generated, render, render5, write_system
from waiting import with_prelude

REFUSE_KEY = "ERROR: applications/shop/system.yaml: environments.{env}.operators is gone in 6.0 (the cluster repo installs every operator): run /platform:update --migrate"
REFUSE_PO = "ERROR: .copier-answers.yml: property_operators is gone in 6.0 (the cluster repo installs every operator): run /platform:update --migrate"
REFUSE_RM = "ERROR: .copier-answers.yml: resource_metrics is gone in 6.0 (list metrics-server in the cluster repo): run /platform:update --migrate"
REFUSE_DIR = "ERROR: operators/: a 6.0 system repo installs no operators (the cluster repo does): run /platform:update --migrate"


def full_doc():
    """A database, an in-cluster bucket, a secret, a policy and LGTM in dev: everything that needed an operator in 5.x."""
    doc = bdoc(envb={"prod": {"to": "backups"}})
    doc["components"]["api"]["secrets"] = [{"name": "api-auth", "generate": ["JWT_KEY"]}]
    doc["environments"]["dev"]["policy"] = "audit"
    doc["environments"]["dev"]["observability"] = {"ui": "lgtm"}
    return doc


# ---------------- AC-247.1: no operators/ folder, no operator application ----------------

def test_ac_247_1_render_writes_no_operators_folder_and_no_operator_application(tmp_path):  # AC-247.1
    p = render5(tmp_path, full_doc())
    assert p.returncode == 0, p.stdout + p.stderr
    assert not (tmp_path / "operators").exists()
    paths = list(tree(tmp_path)) + list(generated(tmp_path))
    assert not any(x.startswith("operators/") or "/operator-" in x or x.rsplit("/", 1)[-1].startswith("operator-") for x in paths), paths
    for text in generated(tmp_path).values():
        assert "platform-operators" not in text


@pytest.mark.parametrize("env", ["dev", "staging", "prod"])
def test_ac_247_1_an_operators_key_fails_the_render_with_one_line(tmp_path, env):  # AC-247.1
    doc = system({"db": db()}, {"api": comp("api", ["db"])})
    doc["environments"][env]["operators"] = "owner"
    p = render5(tmp_path, doc)
    assert p.returncode == 1, p.stdout + p.stderr
    assert p.stderr.strip().splitlines() == [REFUSE_KEY.format(env=env)]
    assert generated(tmp_path) == {} and not (tmp_path / "operators").exists()


@pytest.mark.parametrize("answer,line", [("property_operators: install", REFUSE_PO), ("property_operators: owner", REFUSE_PO),
                                         ("resource_metrics: install", REFUSE_RM), ("resource_metrics: provided", REFUSE_RM)])
def test_ac_247_1_the_old_copier_answers_fail_the_render_with_one_line(tmp_path, answer, line):  # AC-247.1
    write_system(tmp_path, system({"db": db()}, {"api": comp("api", ["db"])}))
    (tmp_path / ".copier-answers.yml").write_text(f"github_org: acme\n{answer}\n")
    p = render(tmp_path)
    assert p.returncode == 1, p.stdout + p.stderr
    assert p.stderr.strip().splitlines() == [line]
    assert generated(tmp_path) == {}


def test_ac_247_1_an_existing_operators_folder_fails_the_render_with_one_line(tmp_path):  # AC-247.1
    write_system(tmp_path, system({"db": db()}, {"api": comp("api", ["db"])}))
    (tmp_path / "operators" / "apps").mkdir(parents=True)
    (tmp_path / "operators" / "apps" / "cloudnative-pg.yaml").write_text("kind: Application\n")
    p = render(tmp_path)
    assert p.returncode == 1, p.stdout + p.stderr
    assert p.stderr.strip().splitlines() == [REFUSE_DIR]
    assert (tmp_path / "operators" / "apps" / "cloudnative-pg.yaml").is_file(), "the refusal deletes nothing"


def test_ac_247_1_with_several_offenders_the_first_in_contract_order_is_printed(tmp_path):  # AC-247.1
    doc = system({"db": db()}, {"api": comp("api", ["db"])})
    doc["environments"]["prod"]["operators"] = "owner"
    write_system(tmp_path, doc)
    (tmp_path / ".copier-answers.yml").write_text("property_operators: install\nresource_metrics: install\n")
    (tmp_path / "operators").mkdir()
    p = render(tmp_path)
    assert p.returncode == 1 and p.stderr.strip().splitlines() == [REFUSE_KEY.format(env="prod")]


def test_ac_247_1_the_copier_questions_are_gone_and_dev_observability_is_new():  # AC-247.1
    questions = yaml.safe_load((ROOT / "templates" / "gitops-app" / "copier.yml").read_text())
    assert "property_operators" not in questions and "resource_metrics" not in questions
    assert questions["dev_observability"]["choices"] == ["none", "lgtm"] or list(questions["dev_observability"]["choices"]) == ["none", "lgtm"]
    assert questions["dev_observability"]["default"] == "none"


def env_needs(doc, tmp_path, metrics_server=False):
    mod = platform_module("render_247")
    app = write_system(tmp_path, doc)
    return mod.operator_needs(mod.load_system(app), metrics_server)


def test_ac_247_1_operator_needs_returns_every_environment_as_a_key(tmp_path):  # AC-247.1
    needs = env_needs(sdoc(), tmp_path)
    assert set(needs) == {"dev", "staging", "prod"} and all(v == {"kyverno"} for v in needs.values())


def test_ac_247_1_operator_needs_database_bucket_secrets_policy_lgtm_backup(tmp_path):  # AC-247.1
    needs = env_needs(full_doc(), tmp_path)
    for env in ("dev", "staging", "prod"):
        assert {"cloudnative-pg", "seaweedfs", "external-secrets"} <= needs[env], (env, needs[env])
    assert {"kyverno", "lgtm"} <= needs["dev"]
    assert {"kyverno"} <= needs["staging"] and {"kyverno"} <= needs["prod"]
    assert "lgtm" not in needs["staging"] and "lgtm" not in needs["prod"]
    assert "velero" in needs["prod"] and "velero" not in needs["dev"]


def test_ac_247_1_operator_needs_a_backed_up_database_adds_barman_and_cert_manager(tmp_path):  # AC-247.1
    needs = env_needs(bdoc(dbb={"prod": {"to": "backups"}}), tmp_path)
    assert {"plugin-barman-cloud", "cert-manager"} <= needs["prod"]
    assert "plugin-barman-cloud" not in needs["dev"]


def test_ac_247_1_operator_needs_a_queue_trigger_adds_keda_and_a_broker_nack(tmp_path):  # AC-247.1
    needs = env_needs(queue_system(lag()), tmp_path)
    assert {"keda", "nack"} <= needs["dev"]


def test_ac_247_1_operator_needs_cpu_scaling_needs_metrics_server_only_when_the_cluster_lists_it(tmp_path):  # AC-247.1
    doc = sdoc(cpu())
    assert "metrics-server" not in env_needs(doc, tmp_path / "a")["dev"]
    assert "metrics-server" in env_needs(doc, tmp_path / "b", metrics_server=True)["dev"]


def test_ac_247_1_a_cluster_repo_with_an_unchanged_cluster_yaml_renders_the_same_tree(shared_renders, tmp_path):  # AC-247.1
    repo = cluster_repo(shared_renders, tmp_path)
    doc = base(operators=["cloudnative-pg", "external-secrets"], systems={"todo": {"repo": f"{ORG}/todo-gitops"}})
    out = render_ok(repo, doc)
    for f in ("rendered/operators/cloudnative-pg.yaml", "rendered/operators/external-secrets.yaml", "rendered/systems/todo.yaml",
              "rendered/operators-root.yaml", "rendered/systems-root.yaml"):
        assert f in out, f
    mod = platform_module("render_247_cluster")
    assert yaml.safe_load(out["rendered/operators/cloudnative-pg.yaml"]) == mod.operator_application("cloudnative-pg", cf.SERVER)
    again = cf.render(repo)
    assert again.returncode == 0 and rendered(repo) == out
    # red until the system renderer has the one rule the cluster check shares with the system repo
    assert "def operator_needs" in (ROOT / "templates" / "cluster-gitops" / "scripts" / "system_render.py").read_text()


# ---------------- AC-247.2: the cluster repo's check ----------------

ALPHA = f"{ORG}/alpha-gitops"


@pytest.fixture()
def world(shared_renders, tmp_path, monkeypatch):
    repo = cluster_repo(shared_renders, tmp_path)
    s = stubs(tmp_path, monkeypatch)
    (repo / ".platform-version").write_text("platform: 6.0.0\n")
    return repo, s


def register(repo, operators=(), **systems):
    write_cluster(repo, base(operators=list(operators), systems={n: {"repo": slug} for n, slug in systems.items()} or {}))
    render_ok(repo, repo.joinpath("cluster.yaml").read_text())


def check(repo, *args, env=None):
    p = script(repo, "check.py", *args, env=env)
    return p, p.stdout + p.stderr


def lines(text):
    return text.strip().splitlines()


def six(name="alpha", **kw):
    return sys_doc(name, owner_envs=(), **kw)


def test_ac_247_2_a_system_repo_that_still_holds_operators_fails_naming_the_migration(world):  # AC-247.2
    repo, s = world
    d = system_repo(s["fixtures"], ALPHA, six(), release="6.0.0")
    (d / "operators" / "apps").mkdir(parents=True)
    (d / "operators" / "apps" / "cloudnative-pg.yaml").write_text("kind: Application\n")
    register(repo, alpha=ALPHA)
    p, out = check(repo)
    assert p.returncode == 1, out
    assert f"ERROR: alpha ({ALPHA}): still installs operators itself (operators/ on main): run /platform:update --migrate in {ALPHA}" in lines(out)


def test_ac_247_2_an_operators_key_in_system_yaml_fails_naming_the_migration(world):  # AC-247.2
    repo, s = world
    system_repo(s["fixtures"], ALPHA, sys_doc("alpha", owner_envs=("dev",)), release="6.0.0")
    register(repo, alpha=ALPHA)
    p, out = check(repo)
    assert p.returncode == 1, out
    assert f"ERROR: alpha ({ALPHA}): still installs operators itself (environments.dev.operators on main): run /platform:update --migrate in {ALPHA}" in lines(out)


def test_ac_247_2_a_release_below_6_0_fails_naming_the_migration(world):  # AC-247.2
    repo, s = world
    system_repo(s["fixtures"], ALPHA, six(), release="5.1.0")
    register(repo, alpha=ALPHA)
    p, out = check(repo)
    assert p.returncode == 1, out
    assert f"ERROR: alpha ({ALPHA}): on platform 5.1.0, below 6.0: run /platform:update --migrate in {ALPHA}" in lines(out)


def test_ac_247_2_one_line_per_system_the_first_that_applies(world):  # AC-247.2
    repo, s = world
    d = system_repo(s["fixtures"], ALPHA, sys_doc("alpha", owner_envs=("dev", "prod")), release="5.1.0")
    (d / "operators").mkdir()
    (d / "operators" / "root.yaml").write_text("kind: Application\n")
    register(repo, alpha=ALPHA)
    p, out = check(repo)
    mine = [ln for ln in lines(out) if ln.startswith("ERROR: alpha (")]
    assert mine == [f"ERROR: alpha ({ALPHA}): still installs operators itself (operators/ on main): run /platform:update --migrate in {ALPHA}"]


def test_ac_247_2_a_6_0_system_is_checked_for_its_operator_needs_as_in_ac_125_10(world):  # AC-247.2
    repo, s = world
    system_repo(s["fixtures"], ALPHA, six(db_resource=True, secrets=True), release="6.0.0")
    register(repo, ["external-secrets"], alpha=ALPHA)
    p, out = check(repo)
    assert p.returncode == 1, out
    for env in ("dev", "staging", "prod"):
        assert f"ERROR: alpha ({env}): needs cloudnative-pg, which cluster.yaml does not list in operators" in out
    assert "migrate" not in out and "would install operators itself" not in out


def test_ac_247_2_the_check_now_also_requires_the_operators_5x_installed_itself(world):  # AC-247.2
    repo, s = world
    doc = six(db_resource=True, secrets=True)
    doc["environments"]["dev"]["observability"] = {"ui": "lgtm"}
    system_repo(s["fixtures"], ALPHA, doc, release="6.0.0")
    register(repo, ["cloudnative-pg", "external-secrets"], alpha=ALPHA)
    p, out = check(repo)
    assert p.returncode == 1 and "ERROR: alpha (dev): needs lgtm, which cluster.yaml does not list in operators" in out


def test_ac_247_2_a_6_0_system_that_the_cluster_provides_passes(world):  # AC-247.2
    repo, s = world
    system_repo(s["fixtures"], ALPHA, six(db_resource=True), release="6.0.0")
    register(repo, ["cloudnative-pg"], alpha=ALPHA)
    p, out = check(repo)
    assert p.returncode == 0, out
    assert lines(p.stdout) == [f"OK: alpha {ALPHA} needs: cloudnative-pg"]


def test_ac_247_2_an_unreadable_system_repo_names_the_repo_and_the_systems_token_step(world):  # AC-247.2
    repo, s = world
    register(repo, [], alpha=ALPHA)           # no fixture: the gh stub cannot clone it
    p, out = check(repo, env={"GITHUB_REPOSITORY": f"{ORG}/home"})
    assert p.returncode == 1, out
    line = next(ln for ln in lines(out) if ln.startswith("ERROR: alpha: cannot read"))
    assert line.startswith(f"ERROR: alpha: cannot read {ALPHA} (main): ")
    assert line.endswith(f"; fix: gh secret set SYSTEMS_TOKEN -R {ORG}/home with a fine-grained token that has Contents: read on the system repos")


def test_ac_247_2_an_unset_systems_token_fails_with_one_line_naming_the_step(world):  # AC-247.2
    repo, s = world
    system_repo(s["fixtures"], ALPHA, six(), release="6.0.0")      # readable through the stub: the failure comes from the missing token itself
    register(repo, alpha=ALPHA)
    p, out = check(repo, env={"GITHUB_ACTIONS": "true", "GITHUB_REPOSITORY": f"{ORG}/home", "GH_TOKEN": "", "SYSTEMS_TOKEN": ""})
    assert p.returncode == 1, out
    mine = [ln for ln in lines(out) if ln.startswith("ERROR: alpha")]
    assert len(mine) == 1 and ALPHA in mine[0], out
    assert f"gh secret set SYSTEMS_TOKEN -R {ORG}/home with a fine-grained token that has Contents: read on the system repos" in mine[0]


def test_ac_247_1_doctor_compares_exactly_the_operators_operator_needs_names(tmp_path, monkeypatch):  # AC-247.1
    import shutil
    from types import SimpleNamespace

    import doctor
    from resources_fixtures import system as sysdoc
    from system_fixtures import RENDER5
    doc = sysdoc({"db": db(), "files": {"type": "bucket"}}, {"api": comp("api", ["db", "files"])})
    doc["environments"]["dev"]["policy"] = "audit"
    app = write_system(tmp_path, doc)
    (tmp_path / "scripts").mkdir()
    shutil.copy(RENDER5, tmp_path / "scripts" / "render.py")
    (tmp_path / ".copier-answers.yml").write_text("github_org: acme\napp_name: shop\nproject_name: shop-gitops\n")
    mod = platform_module("render_247_doctor")
    wanted = set().union(*mod.operator_needs(mod.load_system(app), False).values())
    assert {"cloudnative-pg", "seaweedfs", "kyverno"} <= wanted
    monkeypatch.setattr(doctor.shutil, "which", lambda t: f"/usr/bin/{t}")
    monkeypatch.setattr(doctor, "run", lambda cmd, *a, **k: SimpleNamespace(stdout="", stderr="", returncode=0))   # nothing installed
    rows = {c["name"] for c in doctor.check_operators(tmp_path)}
    assert rows == {f"operator {op}" for op in wanted}, rows
    missing = next(c for c in doctor.check_operators(tmp_path) if c["name"] == "operator kyverno")
    assert "list kyverno in" in missing["fix"] and "cluster.yaml" in missing["fix"], missing


def test_ac_247_2_the_old_would_install_operators_itself_line_is_gone(world):  # AC-247.2
    repo, s = world
    system_repo(s["fixtures"], ALPHA, sys_doc("alpha", owner_envs=("dev", "prod")), release="6.0.0")
    register(repo, alpha=ALPHA)
    p, out = check(repo)
    assert "would install operators itself: set environments" not in out


# ---------------- AC-247.3: the cluster commands of a system repo are pointers ----------------

POINTER = ROOT / "templates" / "gitops-app" / "scripts" / "cluster-pointer.sh"


@pytest.mark.parametrize("recipe", ["cluster-up", "cluster-down", "bootstrap"])
def test_ac_247_3_the_pointer_prints_one_line_exits_1_and_changes_nothing(tmp_path, recipe):  # AC-247.3
    assert POINTER.is_file(), "templates/gitops-app/scripts/cluster-pointer.sh is missing"
    scripts = json.loads((ROOT / "templates" / "gitops-app" / "devbox.json").read_text())["shell"]["scripts"]
    assert scripts[recipe] == f"bash scripts/cluster-pointer.sh {recipe}"
    work = tmp_path / "repo"
    (work / "scripts").mkdir(parents=True)
    (work / "scripts" / "cluster-pointer.sh").write_text(POINTER.read_text())
    (work / "marker").write_text("x")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for tool in ("kubectl", "k3d", "docker", "helm"):   # any call to one of these fails the test: the script touches no cluster
        (bin_dir / tool).write_text(with_prelude(f"#!/bin/sh\necho called {tool} >> {tmp_path}/tools.log\nexit 0\n"))
        (bin_dir / tool).chmod(0o755)
    import os
    before = sorted(p.relative_to(work).as_posix() for p in work.rglob("*"))
    p = subprocess.run(["bash", "scripts/cluster-pointer.sh", recipe], cwd=work, capture_output=True, text=True,
                       env={**os.environ, "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}"})
    assert p.returncode == 1 and p.stdout == ""
    assert len(p.stderr.strip().splitlines()) == 1
    assert re.fullmatch(rf"{recipe}: this system's cluster is managed by the cluster repo that lists it; run it there: cd .+ && devbox run {recipe}", p.stderr.strip())
    assert not (tmp_path / "tools.log").exists()
    assert sorted(x.relative_to(work).as_posix() for x in work.rglob("*")) == before


def test_ac_247_3_the_system_repo_no_longer_ships_bootstrap_sh():  # AC-247.3
    assert not (ROOT / "templates" / "gitops-app" / "scripts" / "bootstrap.sh").exists()
