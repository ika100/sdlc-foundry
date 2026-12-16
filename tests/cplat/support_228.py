"""Shared helpers of the spec 228 acceptance tests (not a test module, never collected).

Contract: docs/specs/228-external-components-set-namespace-and/design.md "Contract". The system repo renderer runs as a script in a
hand-built checkout (system_fixtures.render); output is compared as parsed YAML, never as text. Everything the feature adds is
reached inside the test body, so a missing key or line fails the test and never breaks collection."""
import copy
from pathlib import Path

import yaml

from system_fixtures import PROBES, generated, render, tiny, write_system  # noqa: F401

APP = "applications/shop"
ENVS = ("dev", "staging", "prod")
LOCAL, HOME = "local", "home"
SPLIT = {"dev": LOCAL, "staging": LOCAL, "prod": HOME}
HELM = {"repoURL": "https://github.com/acme/ai-ops", "path": "charts/ai-ops", "revision": "main", "imageTag": "image.tag"}
PER_ENV = {"dev": "ai-ops-dev", "staging": "ai-ops-staging"}


def helm_comp(envs=ENVS, *, helm=None, **ext) -> dict:
    """An external helm component `ai-ops` that runs in `envs`; `ext` are keys of `external` beside `helm`."""
    return {"type": "service", "lang": "unknown", "repo": "acme/ai-ops", "image": "ghcr.io/acme/ai-ops",
            "external": {"helm": {**HELM, **(helm or {})}, **ext}, "instances": {e: {} for e in envs}}


def kust_comp(envs=ENVS, **ext) -> dict:
    """An external kustomize component `ai-ops` (the package `external/stock` that write_system creates)."""
    return {"type": "service", "lang": "unknown", "repo": "acme/ai-ops", "image": "ghcr.io/acme/ai-ops",
            "external": {"kustomize": "external/stock", **ext}, "instances": {e: {} for e in envs}}


def system(comp: dict, clusters: dict | None = None) -> dict:
    """The smallest valid system plus the external component `ai-ops`; `clusters` is env -> cluster name (all three or none)."""
    doc = tiny()
    doc["components"]["ai-ops"] = copy.deepcopy(comp)
    for env, cluster in (clusters or {}).items():
        doc["environments"][env]["cluster"] = cluster
    return doc


def run(root, doc, *args: str):
    """Write the system and render it; the CompletedProcess of `scripts/render.py`."""
    write_system(root, doc)
    return render(root, *args)


def ok(root, doc, *args: str):
    p = run(root, doc, *args)
    assert p.returncode == 0, p.stdout + p.stderr
    return p


def overlay_dir(root, env: str) -> Path:
    return Path(root) / APP / "overlays" / env / "ai-ops"


def load(path: Path):
    return yaml.safe_load(Path(path).read_text())


def application(root, env: str) -> dict:
    """The chart Application of `ai-ops` in `env`, whatever its name (the file is application.yaml)."""
    return load(overlay_dir(root, env) / "application.yaml")


def destination(root, env: str) -> str:
    return application(root, env)["spec"]["destination"]["namespace"]


def kust_overlay(root, env: str) -> dict:
    return load(overlay_dir(root, env) / "kustomization.yaml")


def stderr_lines(p) -> list[str]:
    return p.stderr.strip().splitlines()


def stdout_lines(p) -> list[str]:
    return p.stdout.strip().splitlines()


def tree(root) -> dict[str, str]:
    return generated(root)
