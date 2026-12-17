#!/usr/bin/env python3
# /// script
# dependencies = ["pyyaml"]
# ///
"""Render rendered/ from cluster.yaml (spec 125; the tree was cluster/ before spec 227, and a render removes that).

cluster.yaml is the only hand-edited file of a cluster repo; this script derives every file under rendered/:
  rendered/operators-root.yaml       Argo CD application platform-operators (directory source rendered/operators)
  rendered/systems-root.yaml         Argo CD application platform-systems (directory source rendered/systems)
  rendered/operators/<op>.yaml       operator-<op>, the same document the system renderer writes (ADR-058)
  rendered/operators/lgtm.yaml       operator-lgtm (with lgtm; spec 246), syncing rendered/operators/lgtm/
  rendered/operators/lgtm/           its Deployment, Service, HTTPRoute and kustomization (not listed in the kustomization below)
  rendered/operators/secret-store.yaml   the ClusterSecretStore (with external-secrets)
  rendered/systems/<system>.yaml     system-<system>, syncing bootstrap/ of the system's repo
  rendered/kustomization.yaml        every manifest above (CI only: kustomize build rendered)

With `clusters` in cluster.yaml (spec 201) every listed cluster gets its own tree rendered/<name>/ with the same layout, `clusters/<name>/cluster.yaml`
holds that cluster's exceptions, and a later cluster may stay on an earlier platform release (clusters/<name>/release.yaml, rendered by the
renderer kept in .platform/releases/<release>/).

Usage: render.py [--check | --crds [<cluster>] | --systems | --name | --envs <cluster> | --clusters | --trees | --effective | --render-cluster]
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
import system_render  # noqa: E402  (a copy of the gitops-app renderer: its versions table and application builder)

KEYS = ["cluster", "owner", "server", "org", "operators", "secretStore", "gateway", "pullSecret", "clusters", "systems"]
EXCEPTION_KEYS = ["operators", "secretStore", "server", "gateway", "pullSecret"]
ENVS = ["dev", "staging", "prod"]
OPERATOR_NAMES = sorted([*system_render.OPERATORS, "lgtm"])  # lgtm is rendered from manifests, not a chart (spec 246)
RELEASE = re.compile(r"\d+\.\d+\.\d+")
DEFAULT_SERVER = "https://kubernetes.default.svc"
DEFAULT_STORE = "platform-secrets"
DEFAULT_GATEWAY = {"name": "traefik-gateway", "namespace": "kube-system"}
DEFAULT_PULL = {"registry": "ghcr.io", "name": "ghcr-pull"}
ES_HINT = 'list it in operators (or as {external: "<x.y.z>"})'
LABEL = re.compile(r"[a-z0-9]([-a-z0-9]*[a-z0-9])?")
SUBDOMAIN = re.compile(r"[a-z0-9]([-a-z0-9]*[a-z0-9])?(\.[a-z0-9]([-a-z0-9]*[a-z0-9])?)*")
OWNER = re.compile(r"[A-Za-z0-9]([A-Za-z0-9-]*[A-Za-z0-9])?")
REGISTRY = re.compile(r"[a-z0-9]([-a-z0-9]*[a-z0-9])?(\.[a-z0-9]([-a-z0-9]*[a-z0-9])?)*(:[0-9]{1,5})?")
REPO = re.compile(r"([A-Za-z0-9]([A-Za-z0-9-]*[A-Za-z0-9])?)/([A-Za-z0-9._-]+)")
URL = re.compile(r"https?://\S+")
SYNC_ANNOTATIONS = {"argocd.argoproj.io/sync-wave": "1", "argocd.argoproj.io/sync-options": "SkipDryRunOnMissingResource=true"}


class ClusterError(Exception):
    def __init__(self, message: str, file: str = "cluster.yaml"):
        super().__init__(message)
        self.file = file


def fail(message: str, file: str = "cluster.yaml"):
    raise ClusterError(message, file)


def release_of(root: Path = ROOT) -> str | None:
    """`platform: x.y.z` of .platform-version, else the recorded `_commit` without a leading v (spec 125 decision 6)."""
    def read(name: str) -> dict:
        f = root / name
        try:
            doc = yaml.safe_load(f.read_text()) if f.is_file() else None
        except yaml.YAMLError:
            return {}
        return doc if isinstance(doc, dict) else {}
    value = read(".platform-version").get("platform")
    if value is None:
        value = read(".copier-answers.yml").get("_commit")
    return str(value).removeprefix("v") if value else None


def answers() -> dict:
    f = ROOT / ".copier-answers.yml"
    return (yaml.safe_load(f.read_text()) or {}) if f.is_file() else {}


def load() -> dict:
    f = ROOT / "cluster.yaml"
    if not f.is_file():
        fail("is missing")
    try:
        doc = yaml.safe_load(f.read_text())
    except yaml.YAMLError as err:
        first = (str(err).splitlines() or ["?"])[0]
        fail(f"is not valid YAML ({first})")
    if not isinstance(doc, dict):
        fail("must be a mapping with cluster and owner")
    return doc


def validate(doc: dict, github_org: str) -> dict:
    """The cluster, with every default filled in; the first problem fails with one message."""
    for k in doc:
        if k not in KEYS:
            fail(f"unknown key '{k}' (allowed: {', '.join(KEYS)})")
    if "cluster" not in doc or doc["cluster"] is None:
        fail("cluster is required")
    cluster = doc["cluster"]
    if not (isinstance(cluster, str) and len(cluster) <= 40 and LABEL.fullmatch(cluster)):
        fail(f"cluster: '{cluster}' must be a lowercase DNS label of at most 40 characters")
    owner = doc.get("owner")
    if not (isinstance(owner, str) and owner.strip()):
        fail("owner is required: a non-empty string")
    server = doc.get("server", DEFAULT_SERVER)
    if not (isinstance(server, str) and URL.fullmatch(server)):
        fail("server must be an http(s) URL")
    org = doc.get("org", github_org)
    if not (isinstance(org, str) and OWNER.fullmatch(org)):
        fail("org must be a GitHub owner name")
    if github_org and org != github_org:
        fail(f"org: must be {github_org}, the owner of this repo "
             f"(Argo CD reads this repo and every system with one credential for https://github.com/{github_org})")

    raw_ops = doc.get("operators")
    raw_ops = [] if raw_ops is None else raw_ops
    if not (isinstance(raw_ops, list) and all(
            isinstance(o, str) or (isinstance(o, dict) and len(o) == 1 and isinstance(next(iter(o)), str) and isinstance(next(iter(o.values())), dict))
            for o in raw_ops)):
        fail("operators must be a list of operator names")
    operators: list[str] = []
    external: dict[str, str] = {}
    seen: set[str] = set()
    for o in raw_ops:
        name = o if isinstance(o, str) else next(iter(o))
        if name not in OPERATOR_NAMES:
            fail(f"operators: '{name}' is not an operator (allowed: {', '.join(OPERATOR_NAMES)})")
        version = None if isinstance(o, str) else parse_external(name, o[name])
        if name in seen:
            fail(f"operators: '{name}' is listed twice")
        seen.add(name)
        if version is None:
            operators.append(name)
        else:
            external[name] = version

    store = None
    if doc.get("secretStore") is not None:
        store = parse_store(doc["secretStore"])
        if "external-secrets" not in operators and "external-secrets" not in external:
            fail("secretStore needs external-secrets in operators")
    gateway = {**DEFAULT_GATEWAY, "declared": False}
    if doc.get("gateway") is not None:
        gateway = {**parse_gateway(doc["gateway"]), "declared": True}
    pull = parse_pull(doc["pullSecret"]) if doc.get("pullSecret") is not None else None
    if pull is not None and "external-secrets" not in operators and "external-secrets" not in external:
        fail(f"pullSecret needs external-secrets on cluster {cluster}: {ES_HINT}")

    listed: list[str] | None = None
    if "clusters" in doc:
        listed = parse_clusters(doc["clusters"])
    names = listed or []
    shown = ", ".join(names) or "none"
    dirs = ROOT / "clusters"
    for c in names:
        if not (dirs / c / "cluster.yaml").is_file():
            fail(f"clusters: '{c}' has no clusters/{c}/cluster.yaml (create it; empty when the cluster has no exceptions)")
    if dirs.is_dir():
        for d in sorted(p.name for p in dirs.iterdir() if p.is_dir()):
            if d not in names:
                fail(f"clusters/{d}/ belongs to no cluster in clusters (listed: {shown})")

    raw_systems = doc.get("systems")
    raw_systems = {} if raw_systems is None else raw_systems
    if not isinstance(raw_systems, dict):
        fail("systems must be a mapping of system names to {repo: <owner>/<name>}")
    systems: dict[str, str] = {}
    assign: dict[str, dict[str, str] | None] = {}
    first_of: dict[str, str] = {}
    for s, entry in raw_systems.items():
        if not (isinstance(s, str) and LABEL.fullmatch(s)):
            fail(f"systems.{s}: the name must be a lowercase DNS label")
        if not isinstance(entry, dict):
            fail(f"systems.{s} must be {{repo: <owner>/<name>}}")
        for k in entry:
            if k not in ("repo", "environments"):
                fail(f"systems.{s}: unknown key '{k}' (allowed: repo{', environments' if listed else ''})")
        if "repo" not in entry:
            fail(f"systems.{s}: repo is required (<owner>/<name>)")
        repo = entry["repo"]
        m = REPO.fullmatch(repo) if isinstance(repo, str) else None
        if not m:
            fail(f"systems.{s}: repo '{repo}' must be <owner>/<name>")
        if m.group(1).lower() != org.lower():
            fail(f"systems.{s}: repo '{repo}' is outside org '{org}' (Argo CD reads only https://github.com/{org})")
        key = repo.lower()
        if key in first_of:
            fail(f"systems.{s}: repo '{repo}' is already registered as systems.{first_of[key]}")
        first_of[key] = s
        systems[s] = repo
        assign[s] = None
        if "environments" in entry:
            envs = entry["environments"]
            if not isinstance(envs, dict):
                fail(f"systems.{s}.environments must map dev, staging and prod to listed clusters")
            for e, target in envs.items():
                if e not in ENVS:
                    fail(f"systems.{s}.environments: '{e}' is not an environment (allowed: {', '.join(ENVS)})")
                if target not in names:
                    fail(f"systems.{s}.environments.{e}: cluster '{target}' is not listed in clusters (listed: {shown})")
            assign[s] = dict(envs)
    c = {"cluster": cluster, "owner": owner, "server": server, "org": org, "operators": operators, "external": external, "store": store, "gateway": gateway, "pull": pull, "systems": systems,
         "clusters": listed, "assign": assign, "dirs": {}}
    if listed:
        release = release_of()
        for i, name in enumerate(listed):
            c["dirs"][name] = read_cluster_dir(c, name, i == 0, release)
    return c


def parse_external(op: str, inner: dict, file: str = "cluster.yaml") -> str:
    """The version of an external operator entry `{external: "x.y.z"}` (spec 233); the first problem fails."""
    for k in inner:
        if k != "external":
            fail(f"operators.{op}: unknown key '{k}' (allowed: external)", file)
    if "external" not in inner:
        fail(f'operators.{op}: external is required ({{external: "<x.y.z>"}})', file)
    version = inner["external"]
    if not (isinstance(version, str) and RELEASE.fullmatch(version)):
        fail(f"operators.{op}.external: '{version}' must be a version x.y.z in quotes, e.g. \"1.2.3\"", file)
    return version


def parse_store(raw) -> dict:
    if not isinstance(raw, dict):
        fail("secretStore must be a mapping with name and provider")
    for k in raw:
        if k not in ("name", "provider", "external"):
            fail(f"secretStore: unknown key '{k}' (allowed: name, provider, external)")
    if "external" in raw and raw["external"] is not True:
        fail("secretStore.external must be true or left out")
    if "external" in raw and "provider" in raw:
        fail("secretStore: an external store has no provider (it exists outside this repo); remove provider")
    name = raw.get("name", DEFAULT_STORE)
    if not (isinstance(name, str) and len(name) <= 253 and SUBDOMAIN.fullmatch(name)):
        fail(f"secretStore.name: '{name}' must be a lowercase DNS name")
    provider = raw.get("provider")
    if "provider" in raw and not (isinstance(provider, dict) and len(provider) == 1):
        fail("secretStore.provider must be a mapping with exactly one provider, e.g. {vault: {...}}")
    return {"name": name, "provider": provider, "external": "external" in raw}


def parse_gateway(raw, file: str = "cluster.yaml") -> dict:
    if not isinstance(raw, dict):
        fail("gateway must be a mapping {name, namespace}", file)
    for k in raw:
        if k not in ("name", "namespace"):
            fail(f"gateway: unknown key '{k}' (allowed: name, namespace)", file)
    name = raw.get("name", DEFAULT_GATEWAY["name"])
    if not (isinstance(name, str) and len(name) <= 253 and SUBDOMAIN.fullmatch(name)):
        fail(f"gateway.name: '{name}' must be a lowercase DNS name", file)
    namespace = raw.get("namespace", DEFAULT_GATEWAY["namespace"])
    if not (isinstance(namespace, str) and len(namespace) <= 63 and LABEL.fullmatch(namespace)):
        fail(f"gateway.namespace: '{namespace}' must be a lowercase DNS label of at most 63 characters", file)
    return {"name": name, "namespace": namespace}


def parse_pull(raw, file: str = "cluster.yaml") -> dict:
    if not isinstance(raw, dict):
        fail("pullSecret must be a mapping {key, registry, name}", file)
    for k in raw:
        if k not in ("key", "registry", "name"):
            fail(f"pullSecret: unknown key '{k}' (allowed: key, registry, name)", file)
    if "key" not in raw:
        fail("pullSecret.key is required: the secret store entry that holds username and token", file)
    key = raw["key"]
    if not (isinstance(key, str) and key.strip()):
        fail("pullSecret.key must be a non-empty string", file)
    registry = raw.get("registry", DEFAULT_PULL["registry"])
    if not (isinstance(registry, str) and REGISTRY.fullmatch(registry)):
        fail(f"pullSecret.registry: '{registry}' must be a registry host, e.g. ghcr.io", file)
    name = raw.get("name", DEFAULT_PULL["name"])
    if not (isinstance(name, str) and len(name) <= 253 and SUBDOMAIN.fullmatch(name)):
        fail(f"pullSecret.name: '{name}' must be a lowercase DNS name", file)
    return {"key": key, "registry": registry, "name": name}


def parse_clusters(raw) -> list[str]:
    if not (isinstance(raw, list) and all(isinstance(n, str) for n in raw)):
        fail("clusters must be a list of cluster names")
    if not raw:
        fail("clusters must list at least one cluster, or be left out")
    seen: set[str] = set()
    for n in raw:
        if not (len(n) <= 40 and LABEL.fullmatch(n)):
            fail(f"clusters: '{n}' must be a lowercase DNS label of at most 40 characters")
        if n in seen:
            fail(f"clusters: '{n}' is listed twice")
        seen.add(n)
    return list(raw)


def read_cluster_dir(c: dict, name: str, first: bool, repo_release: str | None) -> dict:
    """The exceptions of clusters/<name>/cluster.yaml and the release of clusters/<name>/release.yaml, both validated."""
    file = f"clusters/{name}/cluster.yaml"
    try:
        raw = yaml.safe_load((ROOT / file).read_text())
    except yaml.YAMLError as err:
        fail(f"is not valid YAML ({(str(err).splitlines() or ['?'])[0]})", file)
    raw = {} if raw is None else raw
    if not isinstance(raw, dict):
        fail(f"must be a mapping of exceptions ({', '.join(EXCEPTION_KEYS)})", file)
    for k in raw:
        if k not in EXCEPTION_KEYS:
            fail(f"'{k}' is not a shared setting a cluster can override (allowed: {', '.join(EXCEPTION_KEYS)})", file)
    exc: dict = {"operators": {}, "server": None, "store": None, "gateway": None, "pull": None}
    ops = raw.get("operators")
    if ops is not None:
        if not (isinstance(ops, dict) and all(isinstance(v, (bool, dict)) for v in ops.values())):
            fail("operators must map operator names to true or false", file)
        for o, want in ops.items():
            if o not in OPERATOR_NAMES:
                fail(f"operators.{o}: '{o}' is not an operator (allowed: {', '.join(OPERATOR_NAMES)})", file)
            if isinstance(want, dict):
                version = parse_external(o, want, file)
                if c["external"].get(o) == version:
                    fail(f"operators.{o}: external {version} is the shared value (cluster.yaml operators); remove it", file)
                exc["operators"][o] = version
                continue
            if want == (o in c["operators"]) and (want or o not in c["external"]):
                fail(f"operators.{o}: {'true' if want else 'false'} is the shared value (cluster.yaml operators); remove it", file)
            exc["operators"][o] = want
    if "server" in raw:
        server = raw["server"]
        if not (isinstance(server, str) and URL.fullmatch(server)):
            fail("server must be an http(s) URL", file)
        exc["server"] = server
    if raw.get("secretStore") is not None:
        try:
            exc["store"] = parse_store(raw["secretStore"])
        except ClusterError as err:
            fail(str(err), file)
    if raw.get("gateway") is not None:
        exc["gateway"] = parse_gateway(raw["gateway"], file)
    if raw.get("pullSecret") is not None:
        exc["pull"] = parse_pull(raw["pullSecret"], file)
    ops_here = effective_operators(c, exc) + list(effective_external(c, exc))
    if exc["store"] is not None and "external-secrets" not in ops_here:
        fail(f"secretStore needs external-secrets installed on cluster {name}", file)
    if (exc["pull"] or c["pull"]) is not None and "external-secrets" not in ops_here:
        fail(f"pullSecret needs external-secrets installed on cluster {name}: {ES_HINT}", file)

    rel_file = f"clusters/{name}/release.yaml"
    release = None
    if (ROOT / rel_file).is_file():
        if first:
            fail(f"the first cluster runs this repo's release {repo_release or 'unknown'}; delete this file", rel_file)
        try:
            doc = yaml.safe_load((ROOT / rel_file).read_text())
        except yaml.YAMLError:
            doc = None
        value = str(doc.get("platform")) if isinstance(doc, dict) and set(doc) == {"platform"} else ""
        if not RELEASE.fullmatch(value):
            fail("must be {platform: <x.y.z>}", rel_file)
        release = value
    return {"exceptions": exc, "release": release}


def effective_operators(c: dict, exc: dict) -> list[str]:
    """The operators rendered on the cluster; an exception `false` or external drops a shared one."""
    ops = [o for o in c["operators"] if o not in exc["operators"]]
    return ops + [o for o, want in exc["operators"].items() if want is True]


def effective_external(c: dict, exc: dict) -> dict[str, str]:
    """The operators the cluster gets from outside the repo, with their stated versions (spec 233)."""
    out: dict[str, str] = {}
    for o, v in c["external"].items():
        want = exc["operators"].get(o, v)
        if isinstance(want, str):
            out[o] = want
    out.update({o: v for o, v in exc["operators"].items() if isinstance(v, str)})
    return out


def shared_text(c: dict, o: str, yes: str = "installed", no: str = "not installed") -> str:
    return yes if o in c["operators"] else f"external {c['external'][o]}" if o in c["external"] else no


def root_app(name: str, repo_url: str, path: str, server: str, retry: bool) -> dict:
    policy: dict = {"automated": {"prune": True, "selfHeal": True}}
    if retry:
        policy["retry"] = {"limit": 10, "backoff": {"duration": "30s", "factor": 2, "maxDuration": "5m"}}
    return {
        "apiVersion": "argoproj.io/v1alpha1", "kind": "Application", "metadata": {"name": name, "namespace": "argocd"},
        "spec": {"project": "default", "source": {"repoURL": repo_url, "targetRevision": "main", "path": path},
                 "destination": {"server": server, "namespace": "argocd"}, "syncPolicy": policy}}


def system_app(system: str, repo: str, server: str, environments: list[str] | None = None) -> dict:
    """system-<system>: spec 125's form (path bootstrap) without `environments`, else the split form selecting those environments' roots."""
    source: dict = {"repoURL": f"https://github.com/{repo}", "targetRevision": "main", "path": "bootstrap"}
    policy: dict = {"prune": True, "selfHeal": True}
    if environments is not None:
        source["path"] = "bootstrap/environments"
        patterns = [f"*-{e}.yaml" for e in environments]
        if not patterns:
            source["directory"] = {"exclude": "*"}
        else:
            source["directory"] = {"include": patterns[0] if len(patterns) == 1 else "{" + ",".join(patterns) + "}"}
        policy["allowEmpty"] = True
    return {
        "apiVersion": "argoproj.io/v1alpha1", "kind": "Application",
        "metadata": {"name": f"system-{system}", "namespace": "argocd",
                     "labels": {"app.kubernetes.io/managed-by": "cluster-gitops", "app.kubernetes.io/component": "system"}},
        "spec": {"project": "default", "source": source,
                 "destination": {"server": server, "namespace": "argocd"},
                 "syncPolicy": {"automated": policy}}}


def secret_store_docs(store: dict | None) -> list[dict]:
    name = store["name"] if store else DEFAULT_STORE
    provider = store["provider"] if store else None
    docs: list[dict] = []
    if provider is None:
        ns = "secrets-store"
        docs += [
            {"apiVersion": "v1", "kind": "Namespace", "metadata": {"name": ns}},
            {"apiVersion": "v1", "kind": "ServiceAccount", "metadata": {"name": "eso-store", "namespace": ns}},
            {"apiVersion": "rbac.authorization.k8s.io/v1", "kind": "Role", "metadata": {"name": "eso-store", "namespace": ns},
             "rules": [{"apiGroups": [""], "resources": ["secrets"], "verbs": ["get", "list", "watch"]},
                       {"apiGroups": ["authorization.k8s.io"], "resources": ["selfsubjectrulesreviews"], "verbs": ["create"]}]},
            {"apiVersion": "rbac.authorization.k8s.io/v1", "kind": "RoleBinding", "metadata": {"name": "eso-store", "namespace": ns},
             "roleRef": {"apiGroup": "rbac.authorization.k8s.io", "kind": "Role", "name": "eso-store"},
             "subjects": [{"kind": "ServiceAccount", "name": "eso-store", "namespace": ns}]},
        ]
        provider = {"kubernetes": {
            "remoteNamespace": ns,
            "server": {"caProvider": {"type": "ConfigMap", "name": "kube-root-ca.crt", "namespace": ns, "key": "ca.crt"}},
            "auth": {"serviceAccount": {"name": "eso-store", "namespace": ns}}}}
    docs.append({"apiVersion": "external-secrets.io/v1", "kind": "ClusterSecretStore",
                 "metadata": {"name": name, "annotations": dict(SYNC_ANNOTATIONS)}, "spec": {"provider": provider}})
    return docs


def render_cluster(spec: dict) -> dict[str, str]:
    """One cluster's tree from the `--render-cluster` JSON (version 1): path from the repo root -> text."""
    if spec.get("version") != 1:
        fail(f"unsupported --render-cluster version {spec.get('version')!r} (this renderer reads version 1)")
    dump = system_render.dump
    tree, server, repo_url = spec["tree"], spec["server"], spec["repo_url"]
    operators, store = spec["operators"], spec.get("store")
    store_rendered = spec.get("store_rendered", "external-secrets" in operators)
    files: dict[str, str] = {
        f"{tree}/operators-root.yaml": dump(root_app("platform-operators", repo_url, f"{tree}/operators", server, True)),
        f"{tree}/systems-root.yaml": dump(root_app("platform-systems", repo_url, f"{tree}/systems", server, False)),
    }
    resources = ["operators-root.yaml", "systems-root.yaml"]
    op_files = []
    for op in operators:
        if op == "lgtm":
            files[f"{tree}/operators/lgtm.yaml"] = dump(system_render.lgtm_application(repo_url, server, f"{tree}/operators/lgtm"))
            for name, doc in system_render.lgtm_manifests().items():
                files[f"{tree}/operators/lgtm/{name}"] = dump(doc)
        else:
            files[f"{tree}/operators/{op}.yaml"] = dump(system_render.operator_application(op, server))
        op_files.append(f"operators/{op}.yaml")
    if store_rendered:
        files[f"{tree}/operators/secret-store.yaml"] = "---\n".join(dump(d) for d in secret_store_docs(store))
        op_files.append("operators/secret-store.yaml")
    if not op_files:
        files[f"{tree}/operators/.gitkeep"] = ""
    sys_files = []
    for s in spec["systems"]:
        files[f"{tree}/systems/{s['name']}.yaml"] = dump(system_app(s["name"], s["repo"], server, s.get("environments")))
        sys_files.append(f"systems/{s['name']}.yaml")
    if not sys_files:
        files[f"{tree}/systems/.gitkeep"] = ""
    files[f"{tree}/kustomization.yaml"] = dump({
        "apiVersion": "kustomize.config.k8s.io/v1beta1", "kind": "Kustomization", "resources": resources + op_files + sys_files})
    return files


def store_text(store: dict | None) -> str:
    if store is None:
        return "none"
    if store.get("external"):
        return f"name {store['name']}, external"
    provider = next(iter(store["provider"])) if store["provider"] else "kubernetes (default)"
    return f"name {store['name']}, provider {provider}"


def gateway_text(gw: dict) -> str:
    return f"{gw['namespace']}/{gw['name']}"


def pull_text(pull: dict | None) -> str:
    return "none" if pull is None else f"key {pull['key']}, registry {pull['registry']}, name {pull['name']}"


def cluster_gateway(c: dict, name: str) -> tuple[dict, bool]:
    """The gateway of a cluster (the exception, else the shared one, else the default) and whether it was declared."""
    exc = c["dirs"][name]["exceptions"] if c["clusters"] else {"gateway": None}
    if exc["gateway"] is not None:
        return exc["gateway"], True
    return {k: c["gateway"][k] for k in ("name", "namespace")}, c["gateway"]["declared"]


STORE_PROVIDERS = ("kubernetes", "vault", "aws", "awssm", "gcpsm", "azurekv", "akeyless", "doppler", "onepassword", "oracle", "ibm", "fake")


def pull_view(pull: dict | None) -> dict | None:
    """The pull secret as `--effective` and `--pull-secret` show it: the store entry is named `entry`, so no output carries a field called key."""
    return None if pull is None else {"entry": pull["key"], "registry": pull["registry"], "name": pull["name"]}


def cluster_pull(c: dict, name: str) -> dict | None:
    exc = c["dirs"][name]["exceptions"] if c["clusters"] else {"pull": None}
    return exc["pull"] or c["pull"]


def effective(c: dict | None = None) -> dict:
    """The clusters with their effective settings (`--effective`); raises ClusterError when cluster.yaml is wrong."""
    if c is None:
        c = validate(load(), answers().get("github_org") or "")
    release = release_of()
    listed = c["clusters"]
    out: list[dict] = []
    for i, name in enumerate(listed or [c["cluster"]]):
        exc_lines: list[str] = []
        systems: list[dict] = []
        if listed:
            exc = c["dirs"][name]["exceptions"]
            operators = effective_operators(c, exc)
            external = effective_external(c, exc)
            for o, want in exc["operators"].items():
                if isinstance(want, str):
                    exc_lines.append(f"cluster {name}: operators.{o}: external {want} (shared: {shared_text(c, o, 'true', 'false')})")
                else:
                    exc_lines.append(f"cluster {name}: operator {o}: {'installed' if want else 'not installed'} (shared: {shared_text(c, o)})")
            if exc["server"] is not None:
                exc_lines.append(f"cluster {name}: server: {exc['server']} (shared: {c['server']})")
            if exc["store"] is not None:
                exc_lines.append(f"cluster {name}: secretStore: {store_text(exc['store'])} (shared: {store_text(c['store'])})")
            if exc["gateway"] is not None:
                exc_lines.append(f"cluster {name}: gateway: {gateway_text(exc['gateway'])} (shared: {gateway_text(c['gateway'])})")
            if exc["pull"] is not None:
                exc_lines.append(f"cluster {name}: pullSecret: {pull_text(exc['pull'])} (shared: {pull_text(c['pull'])})")
            server = exc["server"] or c["server"]
            pinned = c["dirs"][name]["release"]
            for s, repo in c["systems"].items():
                assigned = c["assign"][s]
                if assigned is None:
                    if i == 0:
                        systems.append({"name": s, "repo": repo, "environments": None})
                else:
                    systems.append({"name": s, "repo": repo, "environments": [e for e in ENVS if assigned.get(e) == name]})
            tree = f"rendered/{name}"
        else:
            operators, server, pinned, tree = list(c["operators"]), c["server"], None, "rendered"
            external = dict(c["external"])
            systems = [{"name": s, "repo": repo, "environments": None} for s, repo in c["systems"].items()]
        store = cluster_store(c, name)
        shown = None
        if store:
            provider = None if store["external"] else next(iter(store["provider"])) if store["provider"] else "kubernetes"
            shown = {"name": store["name"], "provider": provider, "external": store["external"]}
        out.append({"name": name, "first": i == 0, "release": pinned or release, "tree": tree, "server": server, "operators": operators,
                    "external": external, "store": shown, "gateway": cluster_gateway(c, name)[0], "pull": pull_view(cluster_pull(c, name)),
                    "exceptions": exc_lines, "systems": systems})
    ext_lines = [f"operators.{o}: external {v} (cluster.yaml)" for o, v in c["external"].items()]
    if c["store"] and c["store"]["external"]:
        ext_lines.append(f"secretStore: {c['store']['name']}, external (cluster.yaml)")
    return {"release": release, "external_lines": ext_lines, "clusters": out}


def cluster_store(c: dict, name: str) -> dict | None:
    """The secret store a cluster has: its exception, else the shared one, else the default; only with external-secrets (rendered or external)."""
    if c["clusters"]:
        exc = c["dirs"][name]["exceptions"]
        here = effective_operators(c, exc) + list(effective_external(c, exc))
        store = exc["store"] or c["store"]
    else:
        here, store = c["operators"] + list(c["external"]), c["store"]
    if "external-secrets" not in here:
        return None
    return store or {"name": DEFAULT_STORE, "provider": None, "external": False}


def is_default_store(store: dict) -> bool:
    """The store a cluster gets when none is declared: every release's renderer writes it for a missing store."""
    return store == {"name": DEFAULT_STORE, "provider": None, "external": False}


def run_kept(cluster: dict, spec: dict) -> dict[str, str]:
    """The tree of a cluster pinned to an earlier release, rendered by the renderer kept for it."""
    x = cluster["release"]
    kept = ROOT / ".platform" / "releases" / x / "render.py"
    file = f"clusters/{cluster['name']}/release.yaml"
    if not kept.is_file():
        fail(f"platform {x} is not kept in .platform/releases/{x}/; promote the cluster: /cluster:promote {cluster['name']}", file)
    p = subprocess.run([sys.executable, str(kept), "--render-cluster"], input=json.dumps(spec), capture_output=True, text=True, cwd=ROOT)
    if p.returncode != 0:
        first = next((ln.strip() for ln in (p.stderr + p.stdout).splitlines() if ln.strip()), f"exit {p.returncode}")
        fail(f"cluster {cluster['name']} (platform {x}): {first.removeprefix('ERROR: ')}", file)
    try:
        files = json.loads(p.stdout)["files"]
        ok = isinstance(files, dict) and all(isinstance(k, str) and isinstance(v, str) for k, v in files.items())
    except (ValueError, KeyError, TypeError):
        ok = False
    if not ok:
        fail(f"cluster {cluster['name']} (platform {x}): the kept renderer did not answer with {{\"files\": {{path: text}}}}", file)
    for k in files:
        if not k.startswith(cluster["tree"] + "/") or ".." in k.split("/"):
            fail(f"cluster {cluster['name']} (platform {x}): the kept renderer wrote '{k}', outside {cluster['tree']}/", file)
    return files


APP_API, APP_KIND = "argoproj.io/v1alpha1", "Application"
EXTRAS_FINALIZER = "resources-finalizer.argocd.argoproj.io"
EXTRAS_ROOT = "platform-extras"


def read_extras(c: dict, eff: dict) -> dict:
    """Spec 227: each cluster's hand-written extras and the problems in them (one line each); reads only, never writes.

    {"clusters": {<cluster>: {"dir", "exists", "files": {<name>: <text>}, "names": [<Application name>]}}, "problems": [...]}"""
    problems: list[str] = []
    if c["clusters"] and (ROOT / "extras").exists():
        problems.append("extras: a repo with clusters keeps extras per cluster in clusters/<name>/extras/")
    out: dict[str, dict] = {}
    for cl in eff["clusters"]:
        name = cl["name"]
        rel = f"clusters/{name}/extras" if c["clusters"] else "extras"
        base = ROOT / rel
        info = {"dir": rel, "exists": base.is_dir(), "files": {}, "names": []}
        out[name] = info
        found: list[tuple[str, int, int, str, str]] = []    # path, document, rule order, where, reason
        taken = {"platform-operators": "operators root", "platform-systems": "systems root", EXTRAS_ROOT: "extras root"}
        taken.update({f"operator-{o}": f"operator {o}" for o in cl["operators"]})
        taken.update({f"system-{s['name']}": f"system {s['name']}" for s in cl["systems"]})
        defined: dict[str, str] = {}
        paths = sorted((p for p in base.rglob("*") if p.is_file()), key=lambda p: p.relative_to(ROOT).as_posix()) if base.is_dir() else []
        for p in paths:
            path = p.relative_to(ROOT).as_posix()
            direct = p.parent == base
            if p.suffix not in (".yaml", ".yml"):
                if direct and p.name != ".gitkeep":
                    found.append((path, 0, 1, path, "is not a .yaml or .yml file; only Application files belong directly in the extras "
                                                    "directory (put other files in a subfolder)"))
                continue
            try:
                text = p.read_text()
                docs = list(yaml.safe_load_all(text))
            except (yaml.YAMLError, UnicodeDecodeError) as err:
                found.append((path, 0, 0, path, f"is not valid YAML ({(str(err).splitlines() or ['?'])[0]})"))
                continue
            if direct:
                info["files"][p.name] = text

            def where(n: int, path: str = path, many: bool = len(docs) > 1) -> str:
                return f"{path} (document {n})" if many else path
            for n, doc in enumerate(docs, 1):
                if doc is None:
                    continue
                at = where(n)
                meta = doc.get("metadata") if isinstance(doc, dict) else None
                meta = meta if isinstance(meta, dict) else {}
                if isinstance(doc, dict) and doc.get("kind") == "Secret" and ("data" in doc or "stringData" in doc):
                    found.append((path, n, 9, at, f"Secret {meta.get('name') or '-'} holds data or stringData; extras take secrets from the "
                                                  "secret store through an ExternalSecret"))
                if not direct:
                    continue
                if not (isinstance(doc, dict) and doc.get("apiVersion") == APP_API and doc.get("kind") == APP_KIND):
                    api, kind = (doc.get("apiVersion"), doc.get("kind")) if isinstance(doc, dict) else (None, None)
                    found.append((path, n, 2, at, f"is not an Argo CD Application (apiVersion {APP_API}, kind {APP_KIND}): "
                                                  f"found {api or '-'} {kind or '-'}"))
                    continue
                app_name = meta.get("name")
                if not app_name:
                    found.append((path, n, 3, at, "Application has no metadata.name"))
                    continue
                if meta.get("namespace") not in (None, "argocd"):
                    found.append((path, n, 4, at, f"Application {app_name} is in namespace {meta['namespace']}; extras live in argocd"))
                if app_name in defined:
                    found.append((path, n, 5, at, f"Application {app_name} is already defined in {defined[app_name]}"))
                else:
                    defined[app_name] = at
                    info["names"].append(str(app_name))
                if app_name in taken:
                    found.append((path, n, 6, at, f"Application {app_name}: the render writes an application of this name ({taken[app_name]})"))
                for entry in meta.get("finalizers") or []:
                    if isinstance(entry, str) and entry.startswith(EXTRAS_FINALIZER):
                        found.append((path, n, 7, at, f"Application {app_name} has the finalizer {entry}; remove it, "
                                                      "so that removing the extra deletes nothing"))
                        break
        info["names"].sort()
        for _, _, _, label, reason in sorted(found, key=lambda f: f[:3]):
            problems.append(f"cluster {name}: {label}: {reason}")
    return {"clusters": out, "problems": problems}


def is_rooted(cl: dict, extras: dict) -> bool:
    """The extras directory exists or the tree on disk already holds the extras root (the root is sticky)."""
    return extras["clusters"][cl["name"]]["exists"] or (ROOT / cl["tree"] / "operators" / f"{EXTRAS_ROOT}.yaml").is_file()


def with_extras(files: dict[str, str], cl: dict, extras: dict, repo_url: str, rooted: bool) -> dict[str, str]:
    """`files` (one cluster's tree) plus the extras root, the copied extras and the kustomization entries; unchanged when not rooted."""
    if not rooted:
        return files
    tree = cl["tree"]
    out = dict(files)
    out.pop(f"{tree}/operators/.gitkeep", None)
    doc = root_app(EXTRAS_ROOT, repo_url, f"{tree}/extras", cl["server"], False)
    doc["metadata"]["annotations"] = {"argocd.argoproj.io/sync-wave": "2"}
    doc["spec"]["syncPolicy"]["automated"]["allowEmpty"] = True
    out[f"{tree}/operators/{EXTRAS_ROOT}.yaml"] = system_render.dump(doc)
    names = sorted(extras["clusters"][cl["name"]]["files"])
    for n in names:
        out[f"{tree}/extras/{n}"] = extras["clusters"][cl["name"]]["files"][n]
    if not names:
        out[f"{tree}/extras/.gitkeep"] = ""
    kfile = f"{tree}/kustomization.yaml"
    kust = yaml.safe_load(out[kfile])
    kust["resources"] = list(kust.get("resources") or []) + [f"operators/{EXTRAS_ROOT}.yaml"] + [f"extras/{n}" for n in names]
    out[kfile] = system_render.dump(kust)
    return out


def app_names(text: str) -> set[str]:
    try:
        return {d["metadata"]["name"] for d in yaml.safe_load_all(text)
                if isinstance(d, dict) and d.get("kind") == APP_KIND and isinstance(d.get("metadata"), dict) and d["metadata"].get("name")}
    except (yaml.YAMLError, KeyError, TypeError):
        return set()


def unmanaged_lines(clusters: list[dict], files: dict[str, str]) -> list[str]:
    """One line per Application of the on-disk extras that the new render no longer holds."""
    out: list[str] = []
    for cl in clusters:
        folder = ROOT / cl["tree"] / "extras"
        old: set[str] = set()
        for f in sorted(folder.glob("*.y*ml")) if folder.is_dir() else []:
            old |= app_names(f.read_text())
        new: set[str] = set()
        for path, text in files.items():
            if path.startswith(f"{cl['tree']}/extras/") and path.endswith((".yaml", ".yml")):
                new |= app_names(text)
        out += [f"UNMANAGED: {cl['name']} {a}: its resources stay in the cluster; delete them by hand" for a in sorted(old - new)]
    return out


def extras_lines(clusters: list[dict], extras: dict) -> list[str]:
    """`EXTRAS:` per cluster, only when at least one cluster of the repo is rooted."""
    if not any(is_rooted(cl, extras) for cl in clusters):
        return []
    return [f"EXTRAS: {cl['name']}: {', '.join(extras['clusters'][cl['name']]['names']) or 'none'}" for cl in clusters]


def render_files(c: dict, ans: dict, eff: dict | None = None, extras: dict | None = None) -> dict[str, str]:
    """Relative path (under the repo root) -> text of every file the render owns."""
    eff = eff or effective(c)
    extras = extras or read_extras(c, eff)
    org = ans.get("github_org") or c["org"]
    repo_url = f"https://github.com/{org}/{ans.get('project_name') or ROOT.name}"
    files: dict[str, str] = {}
    for cl in eff["clusters"]:
        store = cluster_store(c, cl["name"])
        has_store = store is not None and not store["external"]
        spec = {"version": 1, "tree": cl["tree"], "repo_url": repo_url, "server": cl["server"], "operators": cl["operators"],
                "store": {"name": store["name"], "provider": store["provider"]} if has_store and not is_default_store(store) else None,
                "systems": cl["systems"],
                "store_rendered": has_store}
        if cl["release"] == eff["release"]:
            tree = render_cluster(spec)
        else:
            try:
                kept = run_kept(cl, spec)
            except ClusterError as err:
                if "lgtm" in cl["operators"] and "lgtm" in str(err):
                    fail(f"cluster {cl['name']} (platform {cl['release']}) does not know the operator lgtm; promote it first "
                         f"(/cluster:promote {cl['name']}) or leave lgtm out of its operators", err.file)
                raise
            tree = fit_store(kept, cl["tree"], has_store, store)
        gateway, declared = cluster_gateway(c, cl["name"])
        record = external_record(cl, store, gateway if declared else None)
        if record is not None:
            tree[f"{cl['tree']}/external.yaml"] = record
        if cl["pull"] is not None:
            tree = with_pull_secret(tree, cl, store["name"])
        files.update(with_extras(tree, cl, extras, repo_url, is_rooted(cl, extras)))
    return files


def fit_store(files: dict[str, str], tree: str, rendered: bool, store: dict | None) -> dict[str, str]:
    """A kept renderer's tree made to agree on whether `<tree>/operators/secret-store.yaml` exists (an earlier release ignores `store_rendered`)."""
    path = f"{tree}/operators/secret-store.yaml"
    if (path in files) == rendered:
        return files
    out = dict(files)
    kfile = f"{tree}/kustomization.yaml"
    if kfile not in out:
        return files
    kust = yaml.safe_load(out[kfile])
    res = list(kust.get("resources") or [])
    if rendered:
        out[path] = "---\n".join(system_render.dump(d) for d in secret_store_docs(store))
        out.pop(f"{tree}/operators/.gitkeep", None)
        at = max((i + 1 for i, r in enumerate(res) if r.startswith("operators/")), default=2)
        res.insert(at, "operators/secret-store.yaml")
    else:
        del out[path]
        res = [r for r in res if r != "operators/secret-store.yaml"]
        if not any(r.startswith("operators/") for r in res):
            out[f"{tree}/operators/.gitkeep"] = ""
    kust["resources"] = res
    out[kfile] = system_render.dump(kust)
    return out


def with_pull_secret(files: dict[str, str], cl: dict, store_name: str) -> dict[str, str]:
    """`files` (one cluster's tree) plus `<tree>/operators/pull-secret.yaml`, listed after the last operators/ entry (spec 249)."""
    import pull_secret  # noqa: PLC0415  (inside only: a kept renderer copied without this module still runs --render-cluster)
    tree = cl["tree"]
    out = dict(files)
    out.pop(f"{tree}/operators/.gitkeep", None)
    out[f"{tree}/operators/pull-secret.yaml"] = "---\n".join(
        system_render.dump(d) for d in pull_secret.manifests({"key": cl["pull"]["entry"], "registry": cl["pull"]["registry"], "name": cl["pull"]["name"]}, store_name, system_render.CREDENTIALS_IMAGE))
    kfile = f"{tree}/kustomization.yaml"
    kust = yaml.safe_load(out[kfile])
    res = list(kust.get("resources") or [])
    at = max((i + 1 for i, r in enumerate(res) if r.startswith("operators/")), default=2)
    res.insert(at, "operators/pull-secret.yaml")
    kust["resources"] = res
    out[kfile] = system_render.dump(kust)
    return out


def external_record(cl: dict, store: dict | None, gateway: dict | None = None) -> str | None:
    """`<tree>/external.yaml` text: what the cluster gets from outside this repo; None when nothing is external."""
    doc: dict = {}
    if cl["external"]:
        doc["operators"] = dict(cl["external"])
    if gateway is not None:
        doc["gateway"] = gateway_text(gateway)
    if store and store["external"]:
        doc["secretStore"] = store["name"]
    if not doc:
        return None
    head = "# Written by scripts/render.py (spec 233): what this cluster gets from outside this repo. Argo CD does not read this file.\n"
    return head + system_render.dump(doc)


def switch_lines(clusters: list[dict], files: dict[str, str]) -> list[str]:
    """`UNMANAGED:` for an operator that became external, `WARNING:` for an external operator or a store that is now rendered by Argo CD."""
    out: list[str] = []
    for cl in clusters:
        tree, name = cl["tree"], cl["name"]
        for op in cl["external"]:
            if (ROOT / tree / "operators" / f"{op}.yaml").is_file() and f"{tree}/operators/{op}.yaml" not in files:
                out.append(f"UNMANAGED: {name} operator-{op}: its resources stay in the cluster, now provided outside this repo")
        record = ROOT / tree / "external.yaml"
        try:
            old = (yaml.safe_load(record.read_text()) or {}).get("operators") or {} if record.is_file() else {}
        except (yaml.YAMLError, AttributeError):
            old = {}
        out += [f"WARNING: {name}: operator-{op} will be installed by Argo CD; remove the installation outside this repo first (see the cluster guide)"
                for op in old if f"{tree}/operators/{op}.yaml" in files]
        if cl["store"] and cl["store"]["external"] and (ROOT / tree / "operators" / "secret-store.yaml").is_file():
            out.append(f"WARNING: {name}: secret store {cl['store']['name']} was rendered by this repo; Argo CD deletes it when this merges, "
                       "create the outside store first (see the cluster guide)")
    return out


def behind_lines(eff: dict) -> list[str]:
    first = eff["clusters"][0]
    return [f"BEHIND: cluster {cl['name']} runs platform {cl['release']}, cluster {first['name']} runs {first['release']}; "
            f"promote it with /cluster:promote {cl['name']}" for cl in eff["clusters"][1:] if cl["release"] != first["release"]]


def placements(eff: dict) -> dict[tuple[str, str], str]:
    return {(s["name"], e): cl["name"] for cl in eff["clusters"] for s in cl["systems"] for e in (ENVS if s["environments"] is None else s["environments"])}


def on_disk(first_name: str) -> dict[tuple[str, str], str]:
    """(system, environment) -> cluster as the trees on disk place them (form 125: all three; split form: its include patterns)."""
    old: dict[tuple[str, str], str] = {}
    base = ROOT / "rendered" if (ROOT / "rendered").is_dir() else ROOT / "cluster"
    trees = [(first_name, base / "systems")] + [(d.name, d / "systems") for d in sorted(base.iterdir()) if d.is_dir() and d.name != "systems"] \
        if base.is_dir() else []
    for name, folder in trees:
        for f in sorted(folder.glob("*.yaml")) if folder.is_dir() else []:
            try:
                src = yaml.safe_load(f.read_text())["spec"]["source"]
            except (yaml.YAMLError, KeyError, TypeError):
                continue
            include = (src.get("directory") or {}).get("include")
            if src.get("path") == "bootstrap":
                envs = ENVS
            elif isinstance(include, str):
                envs = [e for e in ENVS if f"*-{e}.yaml" in include.strip("{}").split(",")]
            else:
                envs = []
            for e in envs:
                old[(f.stem, e)] = name
    return old


def moved_lines(eff: dict, old: dict[tuple[str, str], str]) -> list[str]:
    new = placements(eff)
    return [f"MOVED: {s} {e}: cluster {old[(s, e)]} -> {new[(s, e)]}; nothing is copied, and its namespace {s}-{e} and data stay on {old[(s, e)]} until a person deletes them"
            for (s, e) in new if (s, e) in old and old[(s, e)] != new[(s, e)]]


TREE_DIRS = ("rendered", "cluster")  # the generated tree, and the one of an earlier release that a render removes


def diff(files: dict[str, str]) -> tuple[list[str], list[str]]:
    """(paths to write, stale paths to delete), both relative to the repo root."""
    changed = [p for p, text in files.items() if not (ROOT / p).is_file() or (ROOT / p).read_text() != text]
    stale = sorted(p.relative_to(ROOT).as_posix() for name in TREE_DIRS if (ROOT / name).is_dir() for p in (ROOT / name).rglob("*")
                   if p.is_file() and p.relative_to(ROOT).as_posix() not in files)
    return changed, stale


def write(files: dict[str, str]) -> int:
    changed, stale = diff(files)
    for p in changed:
        f = ROOT / p
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(files[p])
    for p in stale:
        (ROOT / p).unlink()
    for name in TREE_DIRS:
        base = ROOT / name
        for d in sorted((d for d in base.rglob("*") if d.is_dir()), key=lambda d: len(d.parts), reverse=True) if base.is_dir() else []:
            if not any(d.iterdir()):
                d.rmdir()
        if name == "cluster" and base.is_dir() and not any(base.iterdir()):
            base.rmdir()
    return len(changed) + len(stale)


def main() -> int:
    flags = sys.argv[1:]
    usage = ("usage: render.py [--check | --crds [<cluster>] | --systems | --name | --envs <cluster> | --clusters | --trees | --effective"
             " | --render-cluster | --pull-secret <cluster>]")
    plain = ("--check", "--systems", "--name", "--clusters", "--trees", "--effective", "--render-cluster")
    flag = flags[0] if flags else ""
    arg = flags[1] if len(flags) == 2 else None
    takes = ("--crds", "--envs", "--pull-secret")
    if len(flags) > 2 or (flags and flag not in plain + takes) or (arg is not None and flag not in takes) \
            or (flag in ("--envs", "--pull-secret") and arg is None):
        print(usage, file=sys.stderr)
        return 2
    if flag == "--render-cluster":
        try:
            print(json.dumps({"files": render_cluster(json.load(sys.stdin))}))
        except (ClusterError, ValueError, KeyError, TypeError) as err:
            print(f"ERROR: --render-cluster: {err if isinstance(err, ClusterError) else 'malformed input (' + repr(err) + ')'}", file=sys.stderr)
            return 1
        return 0
    ans = answers()
    try:
        c = validate(load(), ans.get("github_org") or "")
        eff = effective(c)
        extras = read_extras(c, eff) if flag in ("", "--check") else {"clusters": {}, "problems": []}
        if extras["problems"]:
            for problem in extras["problems"]:
                print(f"ERROR: {problem}", file=sys.stderr)
            return 1
        files = render_files(c, ans, eff, extras) if flag in ("", "--check") else {}
    except ClusterError as err:
        print(f"ERROR: {err.file}: {err}", file=sys.stderr)
        return 1
    clusters = eff["clusters"]
    names = ", ".join(cl["name"] for cl in clusters)
    if flag == "--name":
        print(c["cluster"])
    elif flag == "--crds":
        if c["clusters"] and arg is None:
            print(f"ERROR: name the cluster: --crds <cluster> (clusters: {names})", file=sys.stderr)
            return 2
        target = next((cl for cl in clusters if cl["name"] == (arg or c["cluster"])), None)
        if target is None:
            where = f"clusters: {names}" if c["clusters"] else f"this repo has one cluster: {c['cluster']}"
            print(f"ERROR: unknown cluster '{arg}' ({where})", file=sys.stderr)
            return 2
        for op in target["operators"]:
            crd = system_render.OPERATORS.get(op, {}).get("crd")
            if crd is not None:
                print(f"{op} {crd}")
        for op in target["external"]:
            crd = system_render.OPERATORS.get(op, {}).get("crd")
            if crd is not None:
                print(f"{op} {crd} external")
    elif flag == "--systems":
        for s, repo in c["systems"].items():
            print(f"{s} {repo}")
    elif flag in ("--envs", "--pull-secret"):
        target = next((cl for cl in clusters if cl["name"] == arg), None)
        if target is None:
            where = f"clusters: {names}" if c["clusters"] else f"this repo has one cluster: {c['cluster']}"
            print(f"ERROR: unknown cluster '{arg}' ({where})", file=sys.stderr)
            return 2
        if flag == "--pull-secret":
            pull = target["pull"]
            if pull is not None:
                store = target["store"]
                # the provider is shown by its name from a fixed list (cluster-up.sh tells only "kubernetes" from the rest)
                kind = "external" if store["external"] else next((p for p in STORE_PROVIDERS if p == store["provider"]), "other")
                sys.stdout.write(f"{pull['entry']} {pull['registry']} {pull['name']} {kind}\n")   # data for cluster-up.sh, not a log line
            return 0
        for s in target["systems"]:
            for e in (ENVS if s["environments"] is None else s["environments"]):
                print(f"{s['name']} {e}")
    elif flag == "--clusters":
        for name in c["clusters"] or []:
            print(name)
    elif flag == "--trees":
        for cl in clusters:
            print(f"{cl['name']} {cl['tree']}")
    elif flag == "--effective":
        sys.stdout.write(json.dumps(eff) + "\n")   # data for cplat doctor and promote, not a log line
    elif flag == "--check":
        if len(files) == 0:
            gate = os.environ.get("GATE_NAME") or "render-check"
            print(f"{gate}: checked nothing: 0 files compared - run `devbox run render` and check cluster.yaml", file=sys.stderr)
            return 1
        changed, stale = diff(files)
        if not changed and not stale:
            print("OK: up to date")
            return 0
        if (ROOT / "cluster").is_dir():
            print("ERROR: cluster/ is the generated tree of an earlier release; run devbox run render (it writes rendered/ and removes cluster/)",
                  file=sys.stderr)
        print("ERROR: rendered files are out of date — run `devbox run render`:", file=sys.stderr)
        for p in sorted(changed):
            print(f"  {p}", file=sys.stderr)
        for p in stale:
            print(f"  {p} (stale)", file=sys.stderr)
        return 1
    else:
        old = on_disk(clusters[0]["name"])
        lines = [f"EXCEPTION: {t}" for t in eff["external_lines"]] + [f"EXCEPTION: {t}" for cl in clusters for t in cl["exceptions"]] + behind_lines(eff) + moved_lines(eff, old)
        lines += switch_lines(clusters, files) + unmanaged_lines(clusters, files) + extras_lines(clusters, extras)
        for ln in lines:
            print(ln)
        print(f"rendered ({write(files)} file(s) changed)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
