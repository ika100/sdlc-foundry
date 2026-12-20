"""Spec 226 acceptance tests: `render.py` writes the ai-ops-model ConfigMap for an environment with `autonomy.engine`
(AC-226.1, AC-226.3, AC-226.5, AC-226.6, AC-226.7, AC-226.8).

Contract: design.md "Contract" (files, ApplicationSet, error text, check lines). The renderer runs as a script in a hand-built
checkout (system_fixtures.render5), as in the spec 124 render tests."""
import copy
import json
import shutil
import subprocess

import pytest
import yaml

from autonomy_support import APP, DEV_URL, rich5, tiny, tiny_auto, with_autonomy
from support_226 import (HEADER, check, cm_path, engine_appsets, engine_envs, engined, model_configmaps, model_doc, model_text, ok, read_cm,
                         yaml_docs)
from system_fixtures import ROOT, generated, render, render5, write_system


# ---------------- AC-226.1: the ConfigMap, its kustomization and its ApplicationSet ----------------

def test_the_configmap_has_the_name_namespace_one_key_and_the_labels_ac_226_1(tmp_path):  # AC-226.1
    ok(tmp_path, engined(dev="act"))
    cm = read_cm(tmp_path, "dev")
    assert cm["apiVersion"] == "v1" and cm["kind"] == "ConfigMap"
    assert cm["metadata"]["name"] == "ai-ops-model" and cm["metadata"]["namespace"] == "ai-ops"
    assert cm["metadata"]["labels"] == {"app.kubernetes.io/part-of": "shop", "app.kubernetes.io/managed-by": "gitops-app"}
    assert list(cm["data"]) == ["model.json"] and "binaryData" not in cm
    assert isinstance(json.loads(cm["data"]["model.json"]), dict)


def test_the_environment_renders_exactly_one_such_configmap_ac_226_1(tmp_path):  # AC-226.1
    ok(tmp_path, engined(dev="act"))
    found = model_configmaps(tmp_path)
    assert [rel for rel, _ in found] == [f"{APP}/engine/dev/configmap.yaml"]


def test_the_directory_has_a_kustomization_that_lists_the_configmap_ac_226_1(tmp_path):  # AC-226.1
    ok(tmp_path, engined(dev="act"))
    assert (tmp_path / APP / "engine" / "dev").is_dir(), "the render must write engine/dev"
    assert sorted(p.name for p in (tmp_path / APP / "engine" / "dev").iterdir()) == ["configmap.yaml", "kustomization.yaml"]
    k = yaml.safe_load((tmp_path / APP / "engine" / "dev" / "kustomization.yaml").read_text())
    assert k == {"apiVersion": "kustomize.config.k8s.io/v1beta1", "kind": "Kustomization", "resources": ["configmap.yaml"]}


def test_model_json_is_sorted_two_space_indented_with_a_newline_and_marked_for_detect_secrets_ac_226_1(tmp_path):  # AC-226.1
    ok(tmp_path, engined(dev="act"))
    text = model_text(tmp_path, "dev")
    assert text == json.dumps(json.loads(text), indent=2, sort_keys=True) + "\n"
    assert "# pragma: allowlist secret" in cm_path(tmp_path, "dev").read_text()  # interface: detect-secrets marker of the rendered YAML, not prompt wording


def test_an_applicationset_named_system_engine_env_syncs_the_directory_into_ai_ops_ac_226_1(tmp_path):  # AC-226.1
    ok(tmp_path, engined(dev="act"))
    sets = engine_appsets(tmp_path)
    assert list(sets) == ["shop-engine-dev"]
    s = sets["shop-engine-dev"]
    assert s["metadata"]["namespace"] == "argocd"
    t = s["spec"]["template"]
    assert t["metadata"]["name"] == "shop-engine-dev" and t["metadata"]["finalizers"] == ["resources-finalizer.argocd.argoproj.io"]
    assert t["spec"]["source"]["path"] == f"{APP}/engine/dev" and t["spec"]["source"]["targetRevision"] == "main"
    assert t["spec"]["destination"]["namespace"] == "ai-ops"
    assert t["spec"]["syncPolicy"]["automated"] == {"prune": True, "selfHeal": True}
    assert "CreateNamespace=true" in t["spec"]["syncPolicy"]["syncOptions"]


# ---------------- AC-226.3: no engine, no ConfigMap ----------------

@pytest.mark.parametrize("dev_block", [None, {"level": "act"}], ids=["no-autonomy", "autonomy-without-engine"])
def test_an_environment_without_engine_gets_no_configmap_ac_226_3(tmp_path, dev_block):  # AC-226.3
    doc = with_autonomy(tiny(), dev=dev_block, staging={"level": "act", "engine": DEV_URL})
    ok(tmp_path, doc)
    assert engine_envs(tmp_path) == ["staging"], "staging has the engine and the ConfigMap; dev has neither"
    assert list(engine_appsets(tmp_path)) == ["shop-engine-staging"]


def test_removing_engine_removes_the_configmap_and_its_directory_ac_226_3(tmp_path):  # AC-226.3
    ok(tmp_path, engined(dev="act"))
    assert cm_path(tmp_path, "dev").is_file()
    ok(tmp_path, tiny_auto(dev={"level": "act"}))
    assert not (tmp_path / APP / "engine").exists(), "the stale directory and the empty engine/ go"
    assert model_configmaps(tmp_path) == [] and engine_appsets(tmp_path) == {}
    assert check(tmp_path).returncode == 0


BEFORE = "v5.31.0"   # the last release without spec 226


def base_render(tmp_path, doc):
    """The render of the same system by the renderer of the last release before this spec (v5.31.0), pinned like
    resources_fixtures pins v5.0.0: a `main` branch need not exist in the checkout (CI has none), and after the merge
    `merge-base main HEAD` would be this spec's own commit."""
    text = subprocess.run(["git", "show", f"{BEFORE}:templates/gitops-app/scripts/render.py"], cwd=ROOT, capture_output=True, text=True,
                          check=True).stdout
    script = tmp_path / "base" / "render_base.py"
    script.parent.mkdir(parents=True)
    script.write_text(text)
    root = tmp_path / "before"
    write_system(root, doc)
    p = render(root, script=script)
    assert p.returncode == 0, p.stdout + p.stderr
    return generated(root)


def without_namespace_labels(tree):
    """Spec 249 (expected 6.0 difference): the ApplicationSets now carry `managedNamespaceMetadata` and per-element namespaces.
    Take exactly those fields out, so that everything else is still compared byte for byte."""
    out = {}
    for key, text in tree.items():
        if key.rsplit("/", 1)[-1].startswith("applicationset"):
            docs = [d for d in yaml.safe_load_all(text) if d]
            for d in docs:
                spec = d.get("spec", {})
                tpl = spec.get("template", {}).get("spec", {})
                tpl.get("syncPolicy", {}).pop("managedNamespaceMetadata", None)
                if tpl.get("destination", {}).get("namespace") == "{{namespace}}":
                    tpl["destination"]["namespace"] = d["metadata"]["name"]    # `<app>-<env>`, as before
                for gen in spec.get("generators", []):
                    for el in gen.get("list", {}).get("elements", []):
                        el.pop("namespace", None)
            text = yaml.safe_dump_all(docs)
        out[key] = text
    return out


@pytest.mark.parametrize("doc", [tiny(), tiny_auto(dev={"level": "act"})], ids=["no-autonomy", "autonomy-without-engine"])
def test_a_system_without_engine_renders_as_before_ac_226_3(tmp_path, doc):  # AC-226.3
    before = without_namespace_labels(base_render(tmp_path, doc))
    ok(tmp_path / "now", doc)
    assert not any("/engine/" in k for k in before)
    assert without_namespace_labels(generated(tmp_path / "now")) == before, "byte for byte as the renderer before this spec wrote it"
    # the same system with `engine` set differs from that render only by the engine/ files and the engine ApplicationSet
    with_engine = copy.deepcopy(doc)
    with_engine["environments"]["dev"].setdefault("autonomy", {})["engine"] = DEV_URL
    ok(tmp_path / "engine", with_engine)
    assert cm_path(tmp_path / "engine", "dev").is_file(), "an engine render carries the ai-ops-model ConfigMap"
    after = without_namespace_labels(generated(tmp_path / "engine"))
    added = {k for k in after if k not in before}
    assert {f"{APP}/engine/dev/configmap.yaml", f"{APP}/engine/dev/kustomization.yaml"} <= added
    assert all(k.startswith(f"{APP}/engine/") or k == f"{APP}/autonomy.json" for k in added), added
    assert {k: v for k, v in after.items() if k in before and k not in (f"{APP}/applicationset.yaml", f"{APP}/autonomy.json")} == \
           {k: v for k, v in before.items() if k not in (f"{APP}/applicationset.yaml", f"{APP}/autonomy.json")}
    docs_before = [d for d in yaml.safe_load_all(before[f"{APP}/applicationset.yaml"]) if d]
    docs_after = [d for d in yaml.safe_load_all(after[f"{APP}/applicationset.yaml"]) if d]
    assert [d for d in docs_after if "-engine-" not in d["metadata"]["name"]] == docs_before
    assert [d["metadata"]["name"] for d in docs_after if "-engine-" in d["metadata"]["name"]] == ["shop-engine-dev"]


def split_docs(root, env):
    """The documents of applications/shop/applicationset-<env>.yaml (split form)."""
    p = root / APP / f"applicationset-{env}.yaml"
    assert p.is_file(), f"missing {p.relative_to(root)}"
    return [d for d in yaml.safe_load_all(p.read_text()) if d]


def preserves(d) -> bool:
    return bool(d["spec"].get("preserveResourcesOnDeletion") or (d["spec"].get("syncPolicy") or {}).get("preserveResourcesOnDeletion"))


def test_the_split_form_engine_applicationset_deletes_its_configmap_with_it_ac_226_3(tmp_path):  # AC-226.3
    doc = engined(dev="act")
    for env, c in {"dev": "local", "staging": "home", "prod": "home"}.items():
        doc["environments"][env]["cluster"] = c
    ok(tmp_path, doc)
    docs = split_docs(tmp_path, "dev")
    engine = [d for d in docs if d["metadata"]["name"] == "shop-engine-dev"]
    assert len(engine) == 1, "the engine ApplicationSet is in applicationset-dev.yaml"
    assert not preserves(engine[0]), "removing engine must delete the ConfigMap"
    others = [d for d in docs if d is not engine[0]]
    assert others and all(preserves(d) for d in others), "the other ApplicationSets of the file keep their applications"


# ---------------- AC-226.5: check mode names the environment ----------------

def test_a_clean_render_passes_check_ac_226_5(tmp_path):  # AC-226.5
    ok(tmp_path, engined(dev="act"))
    assert cm_path(tmp_path, "dev").is_file()
    p = check(tmp_path)
    assert p.returncode == 0, p.stderr


def test_a_hand_edited_configmap_fails_check_and_names_the_environment_ac_226_5(tmp_path):  # AC-226.5
    ok(tmp_path, engined(dev="act"))
    p = cm_path(tmp_path, "dev")
    assert p.is_file(), "the render must write the ConfigMap for dev"
    text = p.read_text()
    assert '"paused": false' in text
    p.write_text(text.replace('"paused": false', '"paused": true', 1))
    c = check(tmp_path)
    assert c.returncode == 1
    assert HEADER in c.stderr
    assert f"  {APP}/engine/dev/configmap.yaml (ai-ops-model of dev)" in c.stderr
    ok(tmp_path, engined(dev="act"))                      # a render writes it back
    assert check(tmp_path).returncode == 0


def test_a_stale_configmap_after_a_system_yaml_edit_fails_check_ac_226_5(tmp_path):  # AC-226.5
    ok(tmp_path, engined(dev="act"))
    write_system(tmp_path, engined(dev="propose"))        # edited, not rendered
    c = check(tmp_path)
    assert c.returncode == 1
    assert "(ai-ops-model of dev)" in c.stderr


def test_a_configmap_of_an_environment_without_engine_fails_check_ac_226_5(tmp_path):  # AC-226.5
    ok(tmp_path, engined(dev="act"))
    assert cm_path(tmp_path, "dev").is_file()
    shutil.copytree(tmp_path / APP / "engine" / "dev", tmp_path / APP / "engine" / "prod")     # a hand-made copy
    c = check(tmp_path)
    assert c.returncode == 1
    assert f"  {APP}/engine/prod (stale, ai-ops-model of prod)" in c.stderr
    assert f"{APP}/engine (stale" not in c.stderr and f"{APP}/engine/dev" not in c.stderr, "per environment directory, never the whole tree"


def test_engine_removed_but_not_rendered_fails_check_naming_the_environment_ac_226_5(tmp_path):  # AC-226.5
    ok(tmp_path, engined(dev="act"))
    assert cm_path(tmp_path, "dev").is_file()
    write_system(tmp_path, tiny_auto(dev={"level": "act"}))
    c = check(tmp_path)
    assert c.returncode == 1
    assert f"  {APP}/engine/dev (stale, ai-ops-model of dev)" in c.stderr


# ---------------- AC-226.6: references only, never a value ----------------

def secret_system() -> dict:
    doc = rich5()
    doc["environments"]["dev"]["observability"] = {"exportTo": "https://otlp.example.com", "headersSecret": "otel-headers",
                                                    "queryURL": "https://prom.example.com/api/prom", "querySecret": "prom-query"}
    return with_autonomy(doc, dev={"level": "act", "engine": DEV_URL})


def walk_keys(value):
    if isinstance(value, dict):
        for k, v in value.items():
            yield k
            yield from walk_keys(v)
    elif isinstance(value, list):
        for v in value:
            yield from walk_keys(v)


def test_the_configmap_is_a_configmap_with_secret_names_keys_and_paths_only_ac_226_6(tmp_path):  # AC-226.6
    ok(tmp_path, secret_system())
    cm = read_cm(tmp_path, "dev")
    assert cm["kind"] == "ConfigMap" and set(cm) == {"apiVersion", "kind", "metadata", "data"}
    assert not [rel for rel, d in yaml_docs(tmp_path) if "/engine/" in rel and d.get("kind") != "ConfigMap" and "kustomize" not in d.get("apiVersion", "")]
    doc = model_doc(tmp_path, "dev")
    api = next(c for c in doc["components"] if c["name"] == "shop-api")
    assert {s["name"] for s in api["secrets"]} == {"api-auth", "api-pay", "api-keys"}
    assert next(s for s in api["secrets"] if s["name"] == "api-auth")["keys"] == ["JWT_KEY"]
    assert next(s for s in api["secrets"] if s["name"] == "api-pay")["keys"] == ["PAY_KEY"]
    dev = next(e for e in doc["environments"] if e["name"] == "dev")
    assert dev["observability"]["headersSecret"] == "otel-headers" and dev["observability"]["querySecret"] == "prom-query"
    inst = next(i for i in doc["instances"] if i["component"] == "shop-api" and i["environment"] == "dev")
    assert {s["name"] for s in inst["secrets"]} == {"api-auth", "api-pay", "api-keys"} and all("store_key" in s for s in inst["secrets"])


def test_model_json_has_no_key_that_could_hold_a_secret_value_ac_226_6(tmp_path):  # AC-226.6
    ok(tmp_path, secret_system())
    assert cm_path(tmp_path, "dev").is_file()
    keys = set(walk_keys(model_doc(tmp_path, "dev")))
    assert not keys & {"value", "values", "password", "token", "stringData", "binaryData", "secretValue", "data"}


# ---------------- AC-226.7: the size limit ----------------

def sized(n: int) -> dict:
    """A system whose model.json grows by one byte per character of an alert rule's query (an ASCII string in the model)."""
    doc = with_autonomy(tiny(), dev={"level": "act", "engine": DEV_URL})
    doc["environments"]["dev"]["observability"] = {"ui": "lgtm", "rules": [{"name": "HighErrorRate", "query": "a" * n, "severity": "warning"}]}
    return doc


def test_a_model_json_over_the_limit_fails_with_the_exact_line_and_writes_no_file_ac_226_7(tmp_path):  # AC-226.7
    base = tmp_path / "base"
    ok(base, sized(10))
    size10 = len(model_text(base, "dev").encode())
    want = 1_000_001
    root = tmp_path / "big"
    p = render5(root, sized(10 + want - size10))
    assert p.returncode == 1, "a model.json of 1000001 bytes must fail the render"
    assert f"ERROR: ai-ops-model: model.json is {want} bytes, at most 1000000 fit into a ConfigMap" in p.stderr.splitlines()
    assert generated(root) == {}, "no file is written"


def test_a_model_json_of_exactly_the_limit_is_allowed_ac_226_7(tmp_path):  # AC-226.7
    base = tmp_path / "base"
    ok(base, sized(10))
    size10 = len(model_text(base, "dev").encode())
    root = tmp_path / "limit"
    ok(root, sized(10 + 1_000_000 - size10))
    assert len(model_text(root, "dev").encode()) == 1_000_000


# ---------------- AC-226.8: one ConfigMap per cluster ----------------

def cluster_doc(clusters: dict | None, envs=("dev", "staging", "prod")) -> dict:
    doc = engined(**{e: "act" for e in envs})
    for env, c in (clusters or {}).items():
        doc["environments"][env]["cluster"] = c
    return doc


@pytest.mark.parametrize("clusters", [None, {"dev": "home", "staging": "home", "prod": "home"}], ids=["no-cluster-key", "same-cluster"])
def test_environments_in_one_cluster_render_the_configmap_once_in_the_first_ac_226_8(tmp_path, clusters):  # AC-226.8
    ok(tmp_path, cluster_doc(clusters))
    assert engine_envs(tmp_path) == ["dev"]
    assert [rel for rel, _ in model_configmaps(tmp_path)] == [f"{APP}/engine/dev/configmap.yaml"]
    assert list(engine_appsets(tmp_path)) == ["shop-engine-dev"]


def test_the_first_environment_with_engine_in_promotion_order_owns_it_ac_226_8(tmp_path):  # AC-226.8
    ok(tmp_path, cluster_doc(None, envs=("staging", "prod")))
    assert engine_envs(tmp_path) == ["staging"]
    assert list(engine_appsets(tmp_path)) == ["shop-engine-staging"]


def test_environments_in_different_clusters_each_get_their_own_ac_226_8(tmp_path):  # AC-226.8
    ok(tmp_path, cluster_doc({"dev": "local", "staging": "home", "prod": "home"}))
    assert engine_envs(tmp_path) == ["dev", "staging"], "prod shares home with staging, which owns it"
    assert sorted(engine_appsets(tmp_path)) == ["shop-engine-dev", "shop-engine-staging"]
    for env in ("dev", "staging"):
        engine = [d for d in split_docs(tmp_path, env) if "-engine-" in d["metadata"]["name"]]
        assert [d["metadata"]["name"] for d in engine] == [f"shop-engine-{env}"], "in the file of its owner"
        assert engine[0]["spec"]["template"]["spec"]["destination"]["server"] == "https://kubernetes.default.svc"
    assert not [d for d in split_docs(tmp_path, "prod") if "-engine-" in d["metadata"]["name"]]
    assert model_text(tmp_path, "dev") == model_text(tmp_path, "staging"), "the same document for every owner (A3)"
    assert check(tmp_path).returncode == 0
