"""Spec 228 acceptance tests, `cplat` reads the resolved namespace of an external instance (AC-228.5), a repo without the new keys
keeps its JSON (AC-228.6), and `devbox run check` of a cluster repo prints the kustomize warning and fails the helm collision
(AC-228.4).

Contract: docs/specs/228-external-components-set-namespace-and/design.md "Contract" (cplat, Warnings, Errors).
Every `cplat` command that reads an instance's namespace (`system status`, `system wait --env`, `instance verify`, `model show`) gets
it from the model, so the model is where the per-environment value is checked; ship's dev namespace is read through its own function."""
import pytest

import cplat
from autonomy_support import DEV_URL, with_autonomy
from cluster_fixtures import cluster_repo, script, stubs
from support_201 import HOME, LOCAL, multi, setup, split_doc, split_repo, todo
from support_226 import model_doc, show
from support_228 import PER_ENV, helm_comp, kust_comp, ok, system
from system_fixtures import write_system

ENV3 = ("dev", "staging", "prod")


def namespaces(doc: dict, component: str = "ai-ops") -> dict:
    return {i["environment"]: i["namespace"] for i in doc["instances"] if i["component"] == component}


# ---------------- AC-228.5: the model resolves the namespace per environment ----------------

@pytest.mark.parametrize("make", [helm_comp, kust_comp])
def test_the_json_namespace_of_each_instance_is_its_environments(tmp_path, capsys, make):  # AC-228.5
    write_system(tmp_path, system(make(namespace="ai-ops", envNamespace=PER_ENV)))
    assert namespaces(show(tmp_path, capsys)) == {"dev": "ai-ops-dev", "staging": "ai-ops-staging", "prod": "ai-ops"}


def test_an_environment_without_a_value_falls_back_to_the_global_namespace_then_system_env(tmp_path, capsys):  # AC-228.5
    write_system(tmp_path, system(kust_comp(namespace="ai-ops", envNamespace={"dev": "ai-ops-dev"})))
    assert namespaces(show(tmp_path, capsys)) == {"dev": "ai-ops-dev", "staging": "ai-ops", "prod": "ai-ops"}
    write_system(tmp_path, system(kust_comp(envNamespace={"dev": "ai-ops-dev"})))
    assert namespaces(show(tmp_path, capsys)) == {"dev": "ai-ops-dev", "staging": "shop-staging", "prod": "shop-prod"}


def test_the_model_report_prints_the_namespace_of_each_environment(tmp_path, capsys):  # AC-228.5
    write_system(tmp_path, system(helm_comp(namespace="ai-ops", envNamespace=PER_ENV)))
    capsys.readouterr()
    assert cplat.main(["model", "show", "--repo-dir", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    lines = {env: next(ln for ln in out.splitlines() if ln.split()[:2] == ["ai-ops", env]) for env in ENV3}
    assert "namespace ai-ops-dev " in lines["dev"] + " " and "namespace ai-ops-staging " in lines["staging"] + " "
    assert "namespace ai-ops " in lines["prod"] + " "


def test_the_rendered_model_document_equals_the_cplat_model(tmp_path, capsys):  # AC-228.5
    doc = with_autonomy(system(helm_comp(namespace="ai-ops", envNamespace=PER_ENV)), dev={"engine": DEV_URL})
    ok(tmp_path, doc)
    want = show(tmp_path, capsys)
    assert namespaces(want) == {"dev": "ai-ops-dev", "staging": "ai-ops-staging", "prod": "ai-ops"}
    assert model_doc(tmp_path, "dev") == want


def test_ship_reads_the_dev_namespace_of_the_environment(tmp_path, monkeypatch):  # AC-228.5
    import ship
    import smoke
    write_system(tmp_path, system(helm_comp(namespace="ai-ops", envNamespace=PER_ENV)))
    import yaml
    text = yaml.safe_load((tmp_path / "applications/shop/system.yaml").read_text())
    monkeypatch.setattr(ship, "service_slug", lambda repo: "acme/ai-ops")
    monkeypatch.setattr(smoke, "_app_dirs", lambda slug, repo, retry=True: (["shop"], ""))
    monkeypatch.setattr(smoke, "_read", lambda slug, path, repo: text)
    assert ship.dev_namespace(tmp_path, ["acme/shop-gitops"], "ai-ops") == "ai-ops-dev"


# ---------------- AC-228.6: JSON of a repo without the new keys ----------------

def test_without_the_keys_the_json_is_what_it_was(tmp_path, capsys):  # AC-228.6
    write_system(tmp_path, system(helm_comp(("dev", "prod"), namespace="ai-ops")))
    doc = show(tmp_path, capsys)
    assert namespaces(doc) == {"dev": "ai-ops", "prod": "ai-ops"}
    assert namespaces(doc, "api") == {"dev": "shop-dev"}
    ext = next(c for c in doc["components"] if c["name"] == "ai-ops")["external"]
    assert ext == {"kind": "helm", "namespace": "ai-ops"}
    # the same system with a new key shows the change, so this guard stays red until the behaviour exists
    keyed = tmp_path / "keyed"
    write_system(keyed, system(helm_comp(("dev", "prod"), namespace="ai-ops", envNamespace={"dev": "ai-ops-dev"})))
    assert namespaces(show(keyed, capsys)) == {"dev": "ai-ops-dev", "prod": "ai-ops"}


def test_the_json_external_block_keeps_two_keys_even_with_the_new_keys(tmp_path, capsys):  # AC-228.6
    write_system(tmp_path, system(helm_comp(helm={"skipCrds": {"staging": True}}, namespace="ai-ops", envNamespace=PER_ENV)))
    doc = show(tmp_path, capsys)
    ext = next(c for c in doc["components"] if c["name"] == "ai-ops")["external"]
    assert ext == {"kind": "helm", "namespace": "ai-ops"}
    assert namespaces(doc)["dev"] == "ai-ops-dev"


# ---------------- AC-228.4: devbox run check of a cluster repo ----------------

@pytest.fixture()
def world(shared_renders, tmp_path, monkeypatch):
    repo = cluster_repo(shared_renders, tmp_path)
    s = stubs(tmp_path, monkeypatch)
    (repo / ".platform-version").write_text("platform: 5.1.0\n")
    return repo, s


def check_with(world, comp: dict, clusters: dict | None):
    repo, s = world
    doc = split_doc(cluster_keys=clusters)
    doc["components"]["ai-ops"] = comp
    split_repo(s["fixtures"], doc, roots=clusters is not None)
    setup(repo, multi(systems=todo(clusters)))
    p = script(repo, "render.py")
    assert p.returncode == 0, p.stdout + p.stderr
    p = script(repo, "check.py")
    return p, p.stdout + p.stderr


def test_check_prints_the_kustomize_warning_and_still_succeeds(world):  # AC-228.4
    p, out = check_with(world, kust_comp(("dev", "staging"), namespace="ai-ops"), {"dev": LOCAL, "staging": LOCAL, "prod": HOME})
    assert p.returncode == 0, out
    want = ("WARNING: todo: components.ai-ops: external kustomize package in dev and staging deploys into namespace ai-ops on cluster local; "
            "name its objects per environment or give one its own namespace with external.envNamespace")
    assert [ln for ln in out.splitlines() if "kustomize package" in ln] == [want]
    assert "ERROR" not in out


def test_check_fails_a_shared_helm_namespace_with_the_render_error(world):  # AC-228.4
    p, out = check_with(world, helm_comp(("dev", "staging"), namespace="ai-ops"), {"dev": LOCAL, "staging": LOCAL, "prod": HOME})
    assert p.returncode == 1
    want = ("ERROR: todo: acme/todo-gitops does not render with this cluster's platform release 5.1.0: components.ai-ops: external helm chart "
            "in dev and staging deploys into namespace ai-ops on cluster local: two Applications would own one Helm release; give one "
            "of them its own namespace with external.envNamespace.staging")
    assert want in out.splitlines()
