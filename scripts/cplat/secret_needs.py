"""Spec 243: the needs registry. Which secret and variable names the platform needs for a repo (and for the run store), and when.

The CI side (`delivery.report`, `cplat tokens check`) and the doctor read it, so the needed list lives in one place (spec 242
may change it). The conditions are the ones the doctor's checks always used; those checks call the predicates here.
Imports of `doctor`, `ship` and `doctor_packages` stay inside the functions: `doctor` imports this module."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import core
import retro_setup
import settings

REPO_NEEDS = ("GITOPS_TOKEN", "PACKAGES_READ_TOKEN", "SERVICE_REPOS_READ_TOKEN", "ALERTS_TOKEN", "SYSTEMS_TOKEN", "CI_RUNNER")
# the run store's secrets; the two Claude ones are alternatives, but the workflow reports all three
RUN_STORE_NEEDS = (retro_setup.GH_SECRET, *retro_setup.CLAUDE_SECRETS)
# spec 242: the GitHub App's two names, needed (and reported) only where the App has a purpose for the repo
APP_NEEDS = ("PLATFORM_APP_ID", "PLATFORM_APP_PRIVATE_KEY")
_VARIABLES = ("CI_RUNNER", "PLATFORM_APP_ID")
_GITHUB_COM = ("github.com", "www.github.com")


@dataclass(frozen=True)
class Need:
    name: str
    kind: str            # "secret" | "variable"


def kind(name: str) -> str:
    return "variable" if name in _VARIABLES else "secret"


def shape(repo: Path) -> str:
    """The declared shape, else the output of detect-shape.sh (what the doctor uses), else ""."""
    declared = settings.declared_shape(repo)
    if declared:
        return declared
    out = core.run(["bash", str(core.PLATFORM_ROOT / "scripts" / "detect-shape.sh"), str(repo)], check=False).stdout
    return (out or "").strip()


def _alerts_polled(repo: Path) -> bool:
    """Spec 092: an environment polls alerts and a component names a repo (the shape is checked by the caller)."""
    import doctor
    models = doctor._models(repo)
    polled = any(e.observability is not None and e.observability.alerts is not False for m in models for e in m.environments)
    return polled and any(c.repo for m in models for c in m.components)


def idle_system(repo: Path) -> str | None:
    """Spec 248: the system name of a system repo whose system has nothing to deploy (only libraries), else None. Never raises."""
    try:
        import gitops
        import model
        loaded = model.load_dir(gitops.find_app(repo))
        return None if loaded.deploys or not loaded.components else loaded.system
    except Exception:  # noqa: BLE001  (no readable system: it is not idle)
        return None


def is_needed(name: str, repo: Path, host: str, slug: str | None = None) -> bool:
    """Whether the platform needs `name` for `repo` (on `host`; `slug` = owner/name of its origin, when known)."""
    if name == "GITOPS_TOKEN":
        import ship
        return (repo / ".platform-app.yml").is_file() and bool(ship.deploy_targets(repo))
    if name == "PACKAGES_READ_TOKEN":
        import doctor_packages
        owner = slug.split("/", 1)[0] if slug and "/" in slug else ""
        return bool(doctor_packages.private_package_sources(repo, owner))
    if name == "SERVICE_REPOS_READ_TOKEN":
        return shape(repo) == "system" and idle_system(repo) is None
    if name == "ALERTS_TOKEN":
        return shape(repo) == "system" and idle_system(repo) is None and _alerts_polled(repo)
    if name == "SYSTEMS_TOKEN":
        return shape(repo) == "cluster-gitops"
    if name == "CI_RUNNER":
        return host.lower() not in _GITHUB_COM and (repo / ".github" / "workflows").is_dir()
    return False


def needed(repo: Path, host: str, slug: str | None = None, app: bool = False) -> list[Need]:
    """The needs of `repo`, in REPO_NEEDS order; with `app`, the App's names follow when the App has a purpose for `repo`."""
    out = [Need(n, kind(n)) for n in REPO_NEEDS if is_needed(n, repo, host, slug)]
    if app:
        import ghapp
        if ghapp.purposes_for(repo):
            out += [Need(n, kind(n)) for n in APP_NEEDS]
    return out


def run_store_needs() -> list[Need]:
    return [Need(n, kind(n)) for n in RUN_STORE_NEEDS]


def tokens_workflow_shipped(shape: str) -> bool:
    """The shape's template ships a daily tokens workflow (library shapes do not)."""
    return bool(shape) and (core.PLATFORM_ROOT / "templates" / shape / ".github" / "workflows" / "tokens.yml").is_file()
