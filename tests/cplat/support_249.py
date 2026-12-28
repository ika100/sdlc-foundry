"""Shared helpers of the spec 249 acceptance tests (not a test module, never collected).

Contract: docs/specs/249-.../design.md "Contract". A cluster repo is a shared Copier render of templates/cluster-gitops
(cluster_fixtures); `cluster.yaml` and `clusters/<c>/cluster.yaml` are rewritten per test and the repo's own scripts run as scripts,
like `devbox run render|check|cluster-up`. Everything the feature adds is reached inside the test body, so a missing key, module or
script fails the test and never breaks collection."""
import importlib.util
from pathlib import Path

from cluster_fixtures import ROOT, platform_module, sys_doc
from support_201 import HOME, LOCAL, SPLIT, TODO_REPO

__all__ = ["ROOT", "HOME", "LOCAL", "SPLIT", "TODO_REPO"]

ES = "external-secrets"
OPS = ["cloudnative-pg", ES]
GW = {"name": "edge-gw", "namespace": "infra"}
DEFAULT_GW = {"name": "traefik-gateway", "namespace": "kube-system"}
PULL = {"key": "ghcr-read"}
KEYS_249 = "cluster, owner, server, org, operators, secretStore, gateway, pullSecret, clusters, systems"
EXCEPTION_KEYS_249 = "operators, secretStore, server, gateway, pullSecret"
EXTERNAL_HINT = 'list it in operators (or as {external: "<x.y.z>"})'
SHARED_STORE = {"name": "shared-store", "provider": {"fake": {"data": []}}}
VAULT = {"name": "vault-secrets", "provider": {"vault": {"server": "https://vault.example", "path": "secret"}}}
EXTERNAL_STORE = {"name": "platform-secrets", "external": True}


def pull_secret_module():
    """templates/cluster-gitops/scripts/pull_secret.py, loaded inside the test body (a missing file fails the test)."""
    path = ROOT / "templates" / "cluster-gitops" / "scripts" / "pull_secret.py"
    assert path.is_file(), "templates/cluster-gitops/scripts/pull_secret.py is missing"
    spec = importlib.util.spec_from_file_location("pull_secret_249", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def credentials_image() -> str:
    return platform_module("render_249_image").CREDENTIALS_IMAGE


def exposed_doc(name: str = "todo", cluster_keys=SPLIT, **kw) -> dict:
    """A system whose `api` component is exposed in dev and prod (so an HTTPRoute is rendered there), each environment on its cluster."""
    doc = sys_doc(name, **kw)
    doc["components"]["api"]["expose"] = True
    for env in ("dev", "prod"):
        doc["environments"][env]["host"] = "{component}.{system}-" + env + ".example.com"
    for env, cluster in (cluster_keys or {}).items():
        doc["environments"][env]["cluster"] = cluster
    return doc


def relative(files: dict[str, str], cluster: str) -> dict[str, str]:
    return {k.removeprefix(f"rendered/{cluster}/"): v for k, v in files.items() if k.startswith(f"rendered/{cluster}/")}


def read(path: Path) -> str:
    return path.read_text()
