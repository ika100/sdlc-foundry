"""#1371: the setup a system ship needs, checked for every repo of the plan before any repo starts, all problems at once.

A run found a missing GITOPS_TOKEN, an untrusted clone and a missing read:packages token one escalation at a time. Here
`cplat system ship start` checks, per component repo of the plan that has not passed yet:

- the repo secrets its CI needs: GITOPS_TOKEN for a service or website (dev is pinned through it, spec 077), PACKAGES_READ_TOKEN
  for a repo that consumes private packages (ADR-125);
- the Claude Code workspace trust of the clone its headless session runs in (read only, spec 207's `preflight_trust`), because
  an untrusted folder's permission rules are ignored and the worktree coders are denied Bash and Write;
- a token in this environment for the local image build of a service or website that consumes private packages.

A repo consumes private packages when the plan makes it depend on a library whose registry needs a token (Maven, npm, NuGet on
GitHub Packages, or a private Python library), or when its clone already names a GitHub Packages registry. Each check is
offline-safe: a list `gh` cannot read is skipped, not reported. `CPLAT_SYSTEM_PREFLIGHT=0` or `start --no-preflight` skips all.
"""
from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

import appship_state as state
import preflight_trust
import ship

SWITCH = "CPLAT_SYSTEM_PREFLIGHT"
TOKEN_ENV = ("GITHUB_TOKEN", "PACKAGES_READ_TOKEN", "NODE_AUTH_TOKEN")
REGISTRY_LIBS = ("library-java", "library-typescript", "library-dotnet")     # GitHub Packages registries: read:packages always
REGISTRY_HOSTS = ("maven.pkg.github.com", "npm.pkg.github.com", "nuget.pkg.github.com", "/_registry/")
BUILD_FILES = ("pom.xml", "build.gradle", "build.gradle.kts", "settings.gradle.kts", ".npmrc", "nuget.config", "NuGet.Config",
               "NuGet.config", ".mvn/settings.xml")
IMAGE_SHAPES = ("service-", "web-")


def enabled() -> bool:
    return os.environ.get(SWITCH, "").strip().lower() not in ("0", "off", "false", "no")


def _builds_image(shape: str | None) -> bool:
    return (shape or "").startswith(IMAGE_SHAPES)


def secret_names(slug: str, cwd: Path) -> set[str] | None:
    """The Actions secrets of `slug` plus its organization's visible ones; None when gh cannot read the repo's list."""
    out = ship.gh(["secret", "list", "-R", slug, "--json", "name"], cwd=cwd, check=False)
    try:
        names = {x["name"] for x in json.loads(out)}
    except (ValueError, TypeError, KeyError):
        return None
    try:
        org = ship.gh(["api", f"repos/{slug}/actions/organization-secrets", "--jq", "[.secrets[].name]"], cwd=cwd, check=False)
        names |= {str(x) for x in json.loads(org or "[]")}
    except Exception:  # noqa: BLE001  (a personal repo, or no access to the list: its own secrets only)
        pass
    return names


def _private(slug: str, cwd: Path) -> bool:
    return ship.gh(["api", f"repos/{slug}", "--jq", ".private"], cwd=cwd, check=False).strip() == "true"


def _names_registry(clone: Path) -> bool:
    for name in BUILD_FILES:
        try:
            text = (clone / name).read_text()
        except OSError:
            continue
        if any(h in text for h in REGISTRY_HOSTS):
            return True
    return False


def consumers(gitops: Path, plan: list[dict], owner: str) -> set[str]:
    """The ids of the plan's repos that consume private packages."""
    import appship_sched
    shapes = {r["id"]: r.get("shape") or "" for r in plan}
    private_py: dict[str, bool] = {}
    out: set[str] = set()
    for r in plan:
        if shapes[r["id"]] == "gitops-app":
            continue
        for dep in r.get("depends_on") or []:
            shape = shapes.get(dep, "")
            if shape in REGISTRY_LIBS:
                out.add(r["id"])
            elif shape == "library-python":
                if dep not in private_py:
                    private_py[dep] = _private(f"{owner}/{dep}", gitops)
                if private_py[dep]:
                    out.add(r["id"])
        if _names_registry(appship_sched.clone_path(gitops, r["id"])):
            out.add(r["id"])
    return out


def problems(gitops: Path, spec_id: str) -> list[str]:
    """One line per problem with its fix, for every repo of the plan that is still to ship; [] when all is set."""
    import appship_sched
    plan = [r for r in state.plan_repos(gitops, spec_id) if r.get("shape") != "gitops-app" and not r.get("done")]
    if not plan:
        return []
    owner = state.slug(gitops).split("/")[0]
    found: list[str] = []
    using = consumers(gitops, plan, owner)
    if shutil.which("gh"):
        for r in plan:
            want = (["GITOPS_TOKEN"] if _builds_image(r.get("shape")) else []) + (["PACKAGES_READ_TOKEN"] if r["id"] in using else [])
            if not want:
                continue
            slug = f"{owner}/{r['id']}"
            names = secret_names(slug, gitops)
            if names is None:
                continue
            if "PLATFORM_APP_PRIVATE_KEY" in names:      # spec 242: the App replaces GITOPS_TOKEN and wheel reads
                import doctor_packages
                clone = appship_sched.clone_path(gitops, r["id"])
                skip = {"GITOPS_TOKEN"} | ({"PACKAGES_READ_TOKEN"} if doctor_packages.wheels_only(clone, owner) else set())
                want = [n for n in want if n not in skip]
            for name in (n for n in want if n not in names):
                fix = (ship.GITOPS_TOKEN_FIX.format(slug=slug) if name == "GITOPS_TOKEN" else
                       f"create a token that can read the packages (classic: read:packages), then: gh secret set {name} -R {slug}")
                found.append(f"{r['id']}: secret {name} is not set; fix: {fix}")
    untrusted = [r["id"] for r in plan if not preflight_trust.trusted(appship_sched.clone_path(gitops, r["id"]))]
    if untrusted:
        parent = appship_sched.clone_path(gitops, untrusted[0]).parent.resolve()
        found.append(f"{', '.join(untrusted)}: the clone is not trusted by Claude Code, so its headless session ignores the repo's "
                     f"permission rules; fix: open claude in {parent} once and accept the trust dialog (it covers every clone in it)")
    image = sorted(i for i in using if _builds_image(next(r.get("shape") for r in plan if r["id"] == i)))
    if image and not any(os.environ.get(v) for v in TOKEN_ENV):
        found.append(f"{', '.join(image)}: the local image build reads private packages but no token is in this environment; fix: "
                     "run the system ship with GITHUB_TOKEN set, e.g. GITHUB_TOKEN=$(gh auth token) cplat system ship drive "
                     "(the login needs read:packages: gh auth refresh -s read:packages)")
    return found
