"""Shared helpers of the spec 226 acceptance tests (not a test module, never collected).

Contract: docs/specs/226-the-gitops-render-writes-the-system/design.md "Contract". The renderer runs as a script in a hand-built
checkout (system_fixtures.render5); `model.json` is compared as parsed JSON with `cplat model show --json` (AC-226.2, A4)."""
import json
from pathlib import Path

import yaml

import cplat
from autonomy_support import APP, DEV_URL, PROD_URL, STG_URL, component, rich_auto, tiny_auto  # noqa: F401
from system_fixtures import PINS, generated, render, render5, write_system  # noqa: F401

CM = "configmap.yaml"
HEADER = "ERROR: rendered files are out of date — run `devbox run render`:"


def cm_path(root, env: str) -> Path:
    return Path(root) / APP / "engine" / env / CM


def read_cm(root, env: str) -> dict:
    p = cm_path(root, env)
    assert p.is_file(), f"missing {p.relative_to(root)}: the render must write the ai-ops-model ConfigMap for {env}"
    return yaml.safe_load(p.read_text())


def model_text(root, env: str) -> str:
    return read_cm(root, env)["data"]["model.json"]


def model_doc(root, env: str) -> dict:
    return json.loads(model_text(root, env))


def engine_envs(root) -> list[str]:
    base = Path(root) / APP / "engine"
    return sorted(p.name for p in base.iterdir()) if base.is_dir() else []


def show(root, capsys) -> dict:
    """`cplat model show --json` of the checkout."""
    capsys.readouterr()
    rc = cplat.main(["model", "show", "--json", "--repo-dir", str(root)])
    cap = capsys.readouterr()
    assert rc == 0, cap.err
    return json.loads(cap.out)


def yaml_docs(root) -> list[tuple[str, dict]]:
    """Every YAML document of every rendered file."""
    out = []
    for rel, text in generated(root).items():
        if rel.endswith((".yaml", ".yml")):
            out += [(rel, d) for d in yaml.safe_load_all(text) if isinstance(d, dict)]
    return out


def model_configmaps(root) -> list[tuple[str, dict]]:
    return [(rel, d) for rel, d in yaml_docs(root) if d.get("kind") == "ConfigMap" and (d.get("metadata") or {}).get("name") == "ai-ops-model"]


def appsets(root) -> list[dict]:
    return [d for rel, d in yaml_docs(root) if d.get("kind") == "ApplicationSet"]


def engine_appsets(root) -> dict[str, dict]:
    return {d["metadata"]["name"]: d for d in appsets(root) if "-engine-" in d["metadata"]["name"]}


def engined(**by_env) -> dict:
    """The smallest system with `engine` in the environments named (keyword `dev=` ... a level or None)."""
    blocks = {env: {"level": level, "engine": f"https://ai-ops.{env}.example.com"} if level else {"engine": f"https://ai-ops.{env}.example.com"}
              for env, level in by_env.items()}
    return tiny_auto(**blocks)


def ok(root, doc, **kw):
    p = render5(root, doc, **kw)
    assert p.returncode == 0, p.stdout + p.stderr
    return p


def check(root):
    return render(root, "--check")
