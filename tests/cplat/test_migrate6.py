"""Unit tests of `migrate6` (spec 247, t9): the parts of the 5.x → 6.0 migration that the acceptance tests of
tests/cplat/test_247_migrate.py run end to end. Here: kube reads, version checks, the cluster.yaml edit and the input removal."""
import json
import subprocess
from types import SimpleNamespace

import pytest
import yaml

import migrate6
import update
from core import PlatformError


def reply(rc=0, out=""):
    return SimpleNamespace(returncode=rc, stdout=out, stderr="")


@pytest.fixture()
def mod():
    return migrate6.renderer()


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def operator_app(repo, name, revision):
    write(repo / "operators" / "apps" / f"{name}.yaml", yaml.safe_dump({"spec": {"source": {"targetRevision": revision}}}))


# ---------------- contexts ----------------

def test_contexts_are_one_default_and_one_per_environment():
    assert migrate6.parse_contexts(["k3d-home", "prod=k3d-prod"]) == ("k3d-home", {"prod": "k3d-prod"})
    assert migrate6.parse_contexts(None) == (None, {})


def test_a_context_of_an_unknown_environment_is_refused():
    with pytest.raises(PlatformError, match="expected \\[ENV=\\]CTX"):
        migrate6.parse_contexts(["qa=x"])


def test_a_kube_context_falls_back_to_the_current_one_and_local_mode_reads_no_settings(tmp_path, monkeypatch):
    monkeypatch.setattr(migrate6, "current_context", lambda: "current")
    monkeypatch.setattr(migrate6.settings, "kube_contexts", lambda repo: {"home": "remembered"})
    kube = migrate6.Kube(None, {"prod": "p"}, tmp_path, "home", local=False)
    assert (kube.for_env("dev"), kube.for_env("prod"), kube.for_cluster()) == ("remembered", "p", "p")
    local = migrate6.Kube(None, {}, tmp_path, "home", local=True)
    assert local.for_cluster() == "current"
    assert migrate6.Kube("given", {}, tmp_path, "home", local=True).for_env("staging") == "given"


# ---------------- versions of the repo's own operators ----------------

def test_operators_the_repo_installs_are_read_with_their_chart_version(tmp_path, mod):
    operator_app(tmp_path, "cloudnative-pg", "0.29.1")
    assert migrate6.installed_by_repo(tmp_path, mod) == {"cloudnative-pg": "0.29.1"}


def test_an_operator_the_platform_does_not_know_stops_the_migration(tmp_path, mod):
    operator_app(tmp_path, "homemade", "1.0.0")
    with pytest.raises(PlatformError, match="operators/apps/homemade.yaml is not an operator of this platform"):
        migrate6.installed_by_repo(tmp_path, mod)


def test_an_operator_on_another_version_than_the_pin_names_both_versions(tmp_path, mod):
    migrate6.check_versions(tmp_path, {"cloudnative-pg": mod.OPERATORS["cloudnative-pg"]["chart_version"]}, mod)
    with pytest.raises(PlatformError) as e:
        migrate6.check_versions(tmp_path, {"cloudnative-pg": "0.1.0"}, mod)
    assert f"operator cloudnative-pg would move from 0.1.0 to {mod.OPERATORS['cloudnative-pg']['chart_version']}; " \
           "update this repo to the last 5.x release first" in str(e.value)


def test_lgtm_on_another_image_than_the_pin_stops_the_migration(tmp_path, mod):
    write(tmp_path / "operators" / "lgtm" / "deployment.yaml",
          yaml.safe_dump({"spec": {"template": {"spec": {"containers": [{"image": "grafana/otel-lgtm:0.1.0"}]}}}}))
    assert migrate6._lgtm_tag(tmp_path) == "0.1.0"
    with pytest.raises(PlatformError, match=f"operator lgtm would move from 0.1.0 to {mod.lgtm_version()}"):
        migrate6.check_versions(tmp_path, {"lgtm": "0.1.0"}, mod)


# ---------------- what the cluster runs ----------------

def deployments(*items):
    return reply(0, json.dumps({"items": list(items)}))


def test_the_installed_version_is_the_chart_label_of_the_deployment(monkeypatch, mod):
    item = {"metadata": {"labels": {"helm.sh/chart": "cloudnative-pg-0.29.1"}}}
    monkeypatch.setattr(migrate6, "_kubectl", lambda ctx, *a: deployments(item))
    assert migrate6.installed_version("k3d-home", "cloudnative-pg", mod.OPERATORS["cloudnative-pg"]) == "0.29.1"


def test_without_a_label_the_image_tag_counts_only_when_it_is_the_pins_operator_version(monkeypatch, mod):
    row = mod.OPERATORS["cloudnative-pg"]

    def item(tag):
        return {"metadata": {"labels": {}}, "spec": {"template": {"spec": {"containers": [{"image": f"ghcr.io/x/cnpg:{tag}@sha256:abc"}]}}}}
    monkeypatch.setattr(migrate6, "_kubectl", lambda ctx, *a: deployments(item(row["operator_version"])))
    assert migrate6.installed_version("c", "cloudnative-pg", row) == row["chart_version"]
    monkeypatch.setattr(migrate6, "_kubectl", lambda ctx, *a: deployments(item("0.0.1")))
    assert migrate6.installed_version("c", "cloudnative-pg", row) is None


@pytest.mark.parametrize("answer", [reply(1), reply(0, ""), reply(0, "not json"), deployments(), None])
def test_an_answer_that_carries_no_version_reads_as_unreadable(monkeypatch, mod, answer):
    monkeypatch.setattr(migrate6, "_kubectl", lambda ctx, *a: answer)
    assert migrate6.installed_version("c", "cloudnative-pg", mod.OPERATORS["cloudnative-pg"]) is None


def test_an_unreadable_owner_operator_names_the_environments_and_the_context_tried(tmp_path, monkeypatch, mod):
    monkeypatch.setattr(migrate6, "installed_version", lambda ctx, op, row: None)
    rows = migrate6.table(mod)
    with pytest.raises(PlatformError) as e:
        migrate6.read_externals({"cloudnative-pg": ["dev", "staging"]}, migrate6.Kube("k3d-home", {}, tmp_path, "home", True), rows)
    assert str(e.value) == ("cannot migrate: the installed version of cloudnative-pg (operators: owner in dev, staging) cannot be read through "
                            "k3d-home; pass --context [ENV=]<ctx> for a context that reaches that cluster")
    assert migrate6.read_externals({"cloudnative-pg": ["dev"]}, migrate6.Kube("k3d-home", {}, tmp_path, "home", True), rows, strict=False) \
        == {"cloudnative-pg": "unknown"}


def test_no_kube_context_is_named_as_such(tmp_path, monkeypatch, mod):
    monkeypatch.setattr(migrate6, "current_context", lambda: None)
    with pytest.raises(PlatformError, match="cannot be read through no kube context"):
        migrate6.read_externals({"kyverno": ["prod"]}, migrate6.Kube(None, {}, tmp_path, "home", True), migrate6.table(mod))


# ---------------- the takeover ----------------

def kubectl_for(app="", reach=True):
    def fake(ctx, *args):
        if args[0] == "version":
            return reply(0 if reach else 1)
        return reply(0, app)
    return fake


def kube_of(tmp_path, ctx="k3d-home"):
    return migrate6.Kube(ctx, {}, tmp_path, "home", True)


def test_a_context_that_does_not_answer_is_no_proof(tmp_path, monkeypatch):
    monkeypatch.setattr(migrate6, "_kubectl", kubectl_for(reach=False))
    with pytest.raises(PlatformError, match="no kube context reaches the cluster to prove the takeover \\(tried k3d-home\\): pass --context <ctx>"):
        migrate6.prove_takeover(kube_of(tmp_path), "acme/home")


def test_platform_operators_synced_from_another_repo_is_not_the_takeover(tmp_path, monkeypatch):
    monkeypatch.setattr(migrate6, "_kubectl", kubectl_for("https://github.com/acme/shop-gitops Synced"))
    with pytest.raises(PlatformError, match="not synced from acme/home yet: in acme/home run KUBE_CONTEXT=k3d-home REPO_TOKEN=<read-only token> devbox run bootstrap"):
        migrate6.prove_takeover(kube_of(tmp_path), "acme/home")


def test_platform_operators_out_of_sync_from_the_cluster_repo_is_not_yet_the_takeover(tmp_path, monkeypatch):
    monkeypatch.setattr(migrate6, "_kubectl", kubectl_for("https://github.com/acme/home.git OutOfSync"))
    with pytest.raises(PlatformError, match="not synced"):
        migrate6.prove_takeover(kube_of(tmp_path), "acme/home")


def test_the_takeover_is_proved_by_a_synced_application_of_the_cluster_repo(tmp_path, monkeypatch):
    monkeypatch.setattr(migrate6, "_kubectl", kubectl_for("https://github.com/acme/home.git Synced"))
    assert migrate6.prove_takeover(kube_of(tmp_path), "acme/home") == "k3d-home"
    assert migrate6.same_repo("https://github.com/Acme/Home/", "acme/home")
    assert not migrate6.same_repo("https://github.com/acme/homework", "acme/home")


# ---------------- cluster.yaml ----------------

def test_operators_are_listed_by_name_and_owner_managed_ones_as_quoted_external_versions(tmp_path):
    write(tmp_path / "cluster.yaml", "# the cluster\ncluster: home\nowner: acme\noperators:\n  - keda   # kept\nsystems: {}\n")
    original = migrate6._add_operators(tmp_path, {"cloudnative-pg": "0.29.1", "keda": "2.19.0"}, {"kyverno": "3.9.1"})
    text = (tmp_path / "cluster.yaml").read_text()
    assert original.startswith("# the cluster") and text.startswith("# the cluster") and "# kept" in text
    assert yaml.safe_load(text)["operators"] == ["keda", "cloudnative-pg", {"kyverno": {"external": "3.9.1"}}]
    assert 'external: "3.9.1"' in text


def test_a_cluster_without_an_operators_list_gets_one(tmp_path):
    write(tmp_path / "cluster.yaml", "cluster: home\nowner: acme\nsystems: {}\n")
    migrate6._add_operators(tmp_path, {"lgtm": "0.35.0"}, {})
    assert yaml.safe_load((tmp_path / "cluster.yaml").read_text())["operators"] == ["lgtm"]


def test_listed_operators_include_the_names_behind_external_entries():
    cluster = migrate6.Cluster("acme/home", "why", None, {"operators": ["keda", {"kyverno": {"external": "3.9.1"}}]})
    assert cluster.listed() == {"keda", "kyverno"}
    assert migrate6.Cluster("acme/home", "why", None, None).listed() == set()


# ---------------- the system repo's inputs ----------------

def system_repo(tmp_path):
    write(tmp_path / "applications" / "shop" / "system.yaml",
          "system: shop\nenvironments:\n  dev:\n    operators: owner\n    host: a.localhost   # run by a person\n  staging: {}\n  prod:\n    operators: owner\n")
    write(tmp_path / "operators" / "root.yaml", "kind: Application\n")
    write(tmp_path / ".copier-answers.yml", "github_org: acme\nproperty_operators: install\nresource_metrics: provided\napp_name: shop\n")
    return tmp_path


def test_the_migration_removes_operators_the_keys_and_the_two_answers_and_keeps_comments(tmp_path):
    repo = system_repo(tmp_path)
    assert update.needs_migration6(repo)
    migrate6.strip_inputs(repo, "shop")
    assert not (repo / "operators").exists()
    text = (repo / "applications" / "shop" / "system.yaml").read_text()
    assert "operators" not in text and "# run by a person" in text and "host: a.localhost" in text
    assert (repo / ".copier-answers.yml").read_text() == "github_org: acme\napp_name: shop\n"
    assert not update.needs_migration6(repo)


def test_owner_environments_are_those_that_say_owner(tmp_path):
    assert migrate6.owner_envs(system_repo(tmp_path), "shop") == ["dev", "prod"]


def test_owner_needs_renders_with_the_systems_external_packages_in_reach(tmp_path):
    repo = system_repo(tmp_path)
    write(repo / "applications" / "shop" / "external" / "x" / "dev" / "kustomization.yaml", "resources: []\n")
    seen = {}

    class Mod:
        @staticmethod
        def load_system(d):
            seen["package"] = (d / "external" / "x" / "dev" / "kustomization.yaml").is_file()
            return {}

        @staticmethod
        def operator_needs(system):
            return {"dev": {"keda"}}
    assert migrate6.owner_needs(repo, "shop", Mod, {}) == {"keda": ["dev"]}
    assert seen == {"package": True}


@pytest.mark.parametrize("setup, needed", [
    (lambda r: write(r / "operators" / "root.yaml", "x"), True),
    (lambda r: write(r / ".copier-answers.yml", "resource_metrics: provided\n"), True),
    (lambda r: write(r / ".copier-answers.yml", "property_operators: owner\n"), True),
    (lambda r: write(r / "applications" / "s" / "system.yaml", "environments:\n  dev:\n    operators: owner\n"), True),
    (lambda r: write(r / "applications" / "s" / "system.yaml", "environments:\n  dev: {}\n"), False),
    (lambda r: None, False),
])
def test_a_gitops_repo_needs_the_migration_when_it_still_installs_operators(tmp_path, setup, needed):
    setup(tmp_path)
    assert update.needs_migration6(tmp_path) is needed


# ---------------- the decisions of a run ----------------

def test_a_run_names_the_system_repo_by_its_origin_or_its_answers(tmp_path):
    repo = system_repo(tmp_path)
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    with pytest.raises(PlatformError, match="no GitHub origin"):
        migrate6.system_slug(tmp_path / "applications", "shop")
    assert migrate6.system_slug(repo, "shop") == ("acme", "acme/shop-gitops")
    subprocess.run(["git", "remote", "add", "origin", "https://github.com/acme/billing-gitops.git"], cwd=repo, check=True)
    assert migrate6.system_slug(repo, "shop") == ("acme", "acme/billing-gitops")


def test_a_repo_with_several_systems_is_refused_by_name(tmp_path):
    for name in ("beta", "alpha"):
        write(tmp_path / "applications" / name / "system.yaml", f"system: {name}\n")
    with pytest.raises(PlatformError, match="this repo holds several systems \\(alpha, beta\\); give each its own repo first"):
        migrate6.one_system(tmp_path)


def test_the_titles_follow_the_contract():
    assert migrate6.system_title("5.30.0", "6.0.0") == "chore: platform update 5.30.0 → 6.0.0: the cluster repo installs the operators"
    assert migrate6.ops_title("shop") == "feat(cluster): take over the operators of shop"
    body = migrate6.system_body("shop", "acme/home", ["applications/shop/addons/dev/db/plugin-wait-job.yaml"])
    assert "- applications/shop/addons/dev/db/plugin-wait-job.yaml" in body and "byte for byte" in body
