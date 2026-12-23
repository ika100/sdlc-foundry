"""`doctor`: preflight checks with a concrete fix for every problem."""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
from pathlib import Path

import core
import settings
import shapecmd
from core import PLATFORM_ROOT, run

OK, WARN, FAIL = "ok", "warn", "fail"
ICON = {OK: "✓", WARN: "!", FAIL: "✗"}
LOCAL_CONTEXT_PREFIXES = ("k3d-", "kind-", "docker-desktop", "minikube", "rancher-desktop", "orbstack")


def check(status: str, name: str, detail: str, fix: str | None = None) -> dict:
    return {"status": status, "name": name, "detail": detail, "fix": fix}


def _claude_version_row() -> list[dict]:
    """The `claude version` row (spec 174): none when the version cannot be read."""
    try:
        p = run(["claude", "--version"], check=False, timeout=10)
    except core.PlatformError:
        return []
    m = re.search(r"\d+\.\d+\.\d+", p.stdout or "") if p.returncode == 0 else None
    if not m:
        return []
    have = m.group(0)
    if core.vtuple(have) >= core.vtuple(MIN_CLAUDE_VERSION):
        return [check(OK, "claude version", f"{have} (minimum {MIN_CLAUDE_VERSION})")]
    return [check(WARN, "claude version",
                  f"{have}, older than {MIN_CLAUDE_VERSION}: installing one plugin does not install the plugins it depends on",
                  "claude update")]


def check_tools() -> list[dict]:
    out = []
    for tool, required in (("git", True), ("uv", True), ("gh", True), ("devbox", False), ("docker", False), ("claude", False)):
        if tool == "gh" and shutil.which(tool):
            continue   # `check_gh` reports the one `gh` row (installed and logged in)
        if shutil.which(tool):
            out.append(check(OK, tool, shutil.which(tool)))
            if tool == "claude":
                out.extend(_claude_version_row())
        elif tool == "claude":
            out.append(check(WARN, tool, "not found", "install Claude Code: https://docs.anthropic.com/claude-code"))
        else:
            out.append(check(FAIL if required else WARN, tool, "not found", core.install_hint(tool)))
    copier = shutil.which("copier") or (str(Path.home() / ".local/bin/copier") if (Path.home() / ".local/bin/copier").is_file() else None)
    out.append(check(OK, "copier", copier) if copier else check(WARN, "copier", "not installed (uv will run it ephemerally)", "uv tool install copier"))
    return out


MIN_GH_VERSION = "2.50.0"   # #1347: `gh pr checks --json`, which every CI wait reads


def _gh_version_row() -> list[dict]:
    """#1347: a warning when gh is older than MIN_GH_VERSION (an older gh refuses `gh pr checks --json`); none otherwise."""
    try:
        p = run(["gh", "--version"], check=False, timeout=10)
    except core.PlatformError:
        return []
    m = re.search(r"gh version (\d+\.\d+\.\d+)", p.stdout or "") if p.returncode == 0 else None
    if not m or core.vtuple(m.group(1)) >= core.vtuple(MIN_GH_VERSION):
        return []
    return [check(WARN, "gh version", f"{m.group(1)}, older than {MIN_GH_VERSION}: `gh pr checks --json` is refused, so no CI "
                                      "wait can read the checks", "upgrade gh, or run cplat inside `devbox shell` (its gh is current)")]


def check_gh() -> list[dict]:
    if not shutil.which("gh"):
        return []
    p = run(["gh", "auth", "status"], check=False)
    text = (p.stdout or "") + (p.stderr or "")
    if p.returncode != 0:
        return [check(FAIL, "gh", "installed, not logged in", "gh auth login")]
    out = [check(OK, "gh", "logged in")] + _gh_version_row()
    scopes = text.split("Token scopes:")[-1].splitlines()[0] if "Token scopes:" in text else ""
    for needed, why in (("repo", "create repos / PRs"), ("workflow", "push CI workflows")):
        out.append(check(OK if needed in scopes else FAIL, f"gh scope {needed}", why, None if needed in scopes else f"gh auth refresh -s {needed}"))
    pk = "packages" in scopes
    out.append(check(OK if pk else WARN, "gh scope read/write:packages", "pull private images locally (cluster-up)", None if pk else "gh auth refresh -s read:packages"))
    return out


def check_docker() -> list[dict]:
    if not shutil.which("docker"):
        return []
    try:
        p = run(["docker", "info", "--format", "{{.ServerVersion}}"], check=False, timeout=15)
    except core.PlatformError:            # #879: a daemon that does not answer is a warning, not a doctor crash
        return [check(WARN, "docker daemon", "no answer within 15 s", "restart Docker Desktop   (needed for image builds and cluster-up)")]
    if p.returncode == 0:
        return [check(OK, "docker daemon", f"running (server {p.stdout.strip()})")]
    return [check(WARN, "docker daemon", "not running", "open -a Docker   (needed for image builds and cluster-up)")]


def check_kube() -> list[dict]:
    if not shutil.which("kubectl"):
        return []
    cur = run(["kubectl", "config", "current-context"], check=False).stdout.strip()
    if not cur:
        return [check(OK, "kube context", "none set")]
    if cur.startswith(LOCAL_CONTEXT_PREFIXES):
        return [check(OK, "kube context", f"{cur} (local)")]
    return [check(WARN, "kube context", f"{cur} looks like a NON-local cluster", "scripts always pass an explicit --context; never run kubectl apply by hand here")]


def _contexts() -> set[str]:
    return set(run(["kubectl", "config", "get-contexts", "-o", "name"], check=False).stdout.split())


def check_kube_envs(repo: Path) -> list[dict]:
    """One `kube:<env>` row per environment of the system in `repo`: the context `status` would use (spec 122, AC-122.41).

    That is CPLAT_KUBE_CONTEXT or `kube_context:` of the settings files, else the current context; ok when kubectl knows it."""
    try:
        import gitops
        import model
        loaded = model.load_dir(gitops.find_app(repo, None))
    except Exception:  # noqa: BLE001  (not a system repo: nothing to report)
        loaded = None
    if loaded is not None and loaded.components and not loaded.deploys:   # spec 248 (AC-248.3): one row, no cluster rows
        return [check(OK, "deploy", f"nothing to deploy: {loaded.system} has only libraries")]
    if not shutil.which("kubectl"):
        return []
    try:
        envs = [e.name for e in loaded.environments]
        ctx = settings.kube_context(repo)[0] or run(["kubectl", "config", "current-context"], check=False).stdout.strip()
        known = _contexts() if ctx else set()
    except Exception:  # noqa: BLE001  (not a system repo, or an unreadable settings file: nothing to report)
        return []
    out = []
    for env in envs:
        if ctx and ctx in known:
            out.append(check(OK, f"kube:{env}", f"{ctx}"))
        elif ctx:
            out.append(check(WARN, f"kube:{env}", f"context {ctx} is not in the kubeconfig", f"kubectl config use-context <the {env} context>"))
        else:
            out.append(check(WARN, f"kube:{env}", "no kube context set",
                             f"kubectl config use-context <the {env} context>, or set kube_context in .platform-settings.yml"))
    return out


MARKETPLACE = "sdlc-foundry"
MIN_CLAUDE_VERSION = "2.1.311"   # the first Claude Code that installs a plugin's dependencies (spec 174)
LEGACY_MARKETPLACE = "ika100-claude"   # the marketplace id before the v3.0.0 rename


def _entry(entries: list[dict], here: set[Path]) -> dict:
    """#1444: the install that applies: the repo's own project entry, else a user-wide one, else the first (not another
    project's older entry)."""
    import plugincheck
    mine = [e for e in entries if e.get("scope") in plugincheck.PROJECT_SCOPES and isinstance(e.get("projectPath"), str)
            and Path(e["projectPath"]).resolve() in here]
    wide = [e for e in entries if e.get("scope") not in plugincheck.PROJECT_SCOPES]
    return (mine or wide or entries)[0]


def _plugins_of(marketplace: str, repo: Path | None = None) -> dict[str, str]:
    import plugincheck
    f = Path.home() / ".claude" / "plugins" / "installed_plugins.json"
    if not f.is_file():
        return {}
    data = json.loads(f.read_text())
    data = data.get("plugins", data)
    here = plugincheck.roots(repo) if repo else set()
    return {k.split("@")[0]: _entry(v, here).get("version", "?") for k, v in data.items() if k.endswith(f"@{marketplace}") and v}


def installed_plugins(repo: Path | None = None) -> dict[str, str]:
    return _plugins_of(MARKETPLACE, repo)


def legacy_plugins() -> dict[str, str]:
    """Plugins still installed from the pre-v3.0.0 marketplace id (they never receive updates)."""
    return _plugins_of(LEGACY_MARKETPLACE)


def check_repo_plugins(repo: Path) -> list[dict]:
    """#1345: the plugins the repo enables in .claude/settings.json or its shape's agents come from, that Claude Code does
    not load there (an install for a parent folder does not count); [] when no install record says."""
    import plugincheck
    if not (repo / ".git").exists():
        return []
    keys = sorted(set(plugincheck.enabled(repo / plugincheck.SETTINGS)) | set(plugincheck.repo_agent_plugins(repo)))
    gone = plugincheck.missing(repo, keys) if keys else None
    if not gone:
        return []
    return [check(WARN, "plugins for this repo", f"enabled in {plugincheck.SETTINGS} or needed by the shape's agents, but not "
                  f"installed for {repo}: {', '.join(gone)} (their commands arrive as plain text, their agents are not found)",
                  plugincheck.install_hint(gone, repo))]


def plugin_rows(repo: Path) -> list[dict]:
    """check_plugins and, #1339, the plugins this repo needs but lacks as a warning, left out of "plugins not installed"."""
    rows, repo_rows = check_plugins(), check_repo_plugins(repo)
    named = {k.split("@")[0] for r in repo_rows for k in (r["fix"] or "").split() if "@" in k}
    out = []
    for r in rows:
        if r["name"] == "plugins not installed" and named:
            rest = [n for n in r["detail"].split(" (")[0].split(", ") if n not in named]
            if not rest:
                continue
            r = check(OK, r["name"], ", ".join(rest) + " (this repo needs none of them; install the ones other shapes need)")
        out.append(r)
    return out + repo_rows


def check_plugins() -> list[dict]:
    market = json.loads((PLATFORM_ROOT / ".claude-plugin" / "marketplace.json").read_text())
    avail = {p["name"]: p["version"] for p in market["plugins"]}
    have = installed_plugins()
    legacy = legacy_plugins()
    out_legacy = []
    if legacy:
        reinstall = " && ".join(f"/plugin install {n}@{MARKETPLACE}" for n in sorted(legacy))
        out_legacy.append(check(WARN, "plugins (old marketplace)", f"installed from '{LEGACY_MARKETPLACE}', renamed to '{MARKETPLACE}' in v3.0.0: {', '.join(sorted(legacy))}",
                                f"/plugin marketplace remove {LEGACY_MARKETPLACE} && /plugin marketplace add ika100/{MARKETPLACE} && {reinstall}, then RESTART Claude Code"))
    if not have:
        return out_legacy or [check(WARN, "plugins", f"none installed from {MARKETPLACE}", f"/plugin marketplace add ika100/{MARKETPLACE} && /plugin install starter@{MARKETPLACE}")]
    stale = {n: (have[n], avail[n]) for n in have if n in avail and core.vtuple(have[n]) < core.vtuple(avail[n])}
    out = list(out_legacy)
    if stale:
        names = ", ".join(f"{n} {a}→{b}" for n, (a, b) in stale.items())
        out.append(check(WARN, "plugins", f"outdated: {names}", "claude plugin marketplace update sdlc-foundry && claude plugin update <name>@sdlc-foundry, then RESTART Claude Code (a running session keeps the old prompts)"))
    else:
        out.append(check(OK, "plugins", ", ".join(f"{n} {v}" for n, v in sorted(have.items()))))
    if "shared" not in have:
        import plugin_set
        cat = plugin_set.catalog(PLATFORM_ROOT)
        live = sorted(n for n in have if n in cat and not plugin_set.is_tombstone_only(plugin_set.plugin_dir(PLATFORM_ROOT, cat[n])))
        if live:
            out.append(check(FAIL, "plugin shared", f"not installed, but {', '.join(live)} need it: their commands call cplat, which shared provides",
                             f"claude plugin install shared@{MARKETPLACE}"))
    missing = sorted(set(avail) - set(have))
    if missing:   # #1339: plugin_rows turns those this repo needs into a warning
        out.append(check(OK, "plugins not installed", ", ".join(missing) + " (install the ones your shapes need)"))
    return out


def check_platform_source() -> list[dict]:
    """Which platform copy the commands run (plugins/shared/bin/cplat sets CPLAT_SOURCE, STORY-042)."""
    src = os.environ.get("CPLAT_SOURCE", "")
    kind, _, where = src.partition(" ")
    if not src:
        return [check(WARN, "platform scripts", f"run directly from {PLATFORM_ROOT} (not through the `cplat` launcher)",
                      "update the shared plugin (0.11+) so commands call `cplat` at your plugins' version instead of fetching main")]
    if kind == "main":
        return [check(WARN, "platform scripts", f"fetched main into {where}: no marketplace checkout found next to the installed plugins",
                      f"/plugin marketplace add ika100/{MARKETPLACE} (the commands then run the version your plugins came from, offline)")]
    return [check(OK, "platform scripts", f"{kind}: {where} (v{core.platform_version()})")]


def check_repo(repo: Path, contexts: dict[str, str] | None = None) -> list[dict]:
    if not (repo / ".git").exists():
        return []
    out = []
    try:
        declared = settings.declared_shape(repo) and shapecmd.resolve(repo)   # resolve also refuses a conflicting .copier-answers.yml
    except settings.ShapeDeclarationError as e:
        return [check(FAIL, "repo shape", str(e), getattr(e, "hint", None))]
    if declared:
        out.append(check(OK, "repo shape", declared))
        try:
            out.append(check(OK, "repo platform version", f"platform source at v{core.platform_version(repo)}"))
        except OSError:
            out.append(check(WARN, "repo platform version", "platform source has no docs/CHANGELOG.md"))
        out += check_addons(repo)
        out += check_operators(repo, contexts)
        out += check_brokers(repo)
        out += check_metrics(repo)
        out += check_backups(repo)
        out += check_policies(repo)
        if declared == "cluster-gitops":
            out += check_cluster(repo, contexts)
        return out
    det = run(["bash", str(PLATFORM_ROOT / "scripts" / "detect-shape.sh"), str(repo)], check=False)
    shape = det.stdout.strip()
    out.append(check(OK, "repo shape", shape) if shape else check(WARN, "repo shape", "not a platform repo (no .copier-answers.yml / known markers)"))
    stamp = core.read_stamp(repo)
    if shape:
        cur = core.platform_version()
        if not stamp:
            out.append(check(WARN, "repo platform version", "no .platform-version stamp", "/platform:update"))
        elif core.vtuple(stamp.get("platform", "0.0.0")) < core.vtuple(cur):
            out.append(check(WARN, "repo platform version", f"{stamp['platform']} (platform is {cur})", "/platform:update"))
        else:
            out.append(check(OK, "repo platform version", stamp.get("platform", "?")))
    out += check_addons(repo)
    out += check_operators(repo, contexts)
    out += check_brokers(repo)
    out += check_metrics(repo)
    out += check_backups(repo)
    out += check_policies(repo)
    if shape == "cluster-gitops":
        out += check_cluster(repo, contexts)
    return out


def _load_module(name: str, path: Path):
    import importlib.util
    import sys
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    added = str(path.parent)
    sys.path.insert(0, added)
    sys.modules.pop("system_render", None)   # the renderer imports its sibling by name: never one of another repo or release
    keep, sys.dont_write_bytecode = sys.dont_write_bytecode, True
    shutil.rmtree(path.parent / "__pycache__", ignore_errors=True)   # nor a stale bytecode cache of it
    try:
        spec.loader.exec_module(mod)
    finally:
        sys.dont_write_bytecode = keep
        sys.modules.pop("system_render", None)
        if added in sys.path:
            sys.path.remove(added)
    return mod


def _effective_clusters(repo: Path) -> dict | None:
    """`effective()` of the repo's scripts/render.py when cluster.yaml lists `clusters`, else None (today's rows)."""
    import yaml
    try:
        if not (yaml.safe_load((repo / "cluster.yaml").read_text()) or {}).get("clusters"):
            return None
        eff = _load_module("cplat_doctor_cluster_render", repo / "scripts" / "render.py").effective()
    except Exception:  # noqa: BLE001  (an unreadable or invalid cluster.yaml: today's rows report it)
        return None
    return eff if str(eff["clusters"][0]["tree"]).startswith(("rendered/", "cluster/")) else None


CLUSTER_ITEM_FIX = "upgrade it outside the platform (a cluster prerequisite)"


def _kubectl_out(ctx: str, args: list[str]) -> str:
    p = run(["kubectl", "--context", ctx, *args], check=False, timeout=20)
    return (p.stdout or "").strip() if p.returncode == 0 else ""


def _cluster_facts(ctx: str) -> tuple[dict | None, str]:
    """(facts, "") of the cluster behind `ctx`, or (None, the first line of kubectl's error)."""
    p = run(["kubectl", "--context", ctx, "version", "-o", "json"], check=False, timeout=20)
    if p.returncode != 0:
        lines = ((p.stderr or "") or (p.stdout or "")).strip().splitlines()
        return None, lines[0].strip() if lines else f"kubectl exited {p.returncode}"
    try:
        kube = str(json.loads(p.stdout)["serverVersion"]["gitVersion"]).removeprefix("v").split("+")[0]
    except (ValueError, KeyError, TypeError):
        kube = "unknown"
    image = _kubectl_out(ctx, ["-n", "argocd", "get", "deploy", "argocd-server", "-o", "jsonpath={.spec.template.spec.containers[0].image}"])
    tail = image.split("@")[0].rsplit("/", 1)[-1]
    argo = tail.rsplit(":", 1)[-1].removeprefix("v") if ":" in tail else "unknown"
    ctrl = sorted(x for x in re.split(r"[\s,]+", _kubectl_out(
        ctx, ["get", "gatewayclass", "-o", "jsonpath={.items[*].spec.controllerName}"])) if x)
    bundle = _kubectl_out(ctx, ["get", "crd", "gateways.gateway.networking.k8s.io", "-o",
                                r"jsonpath={.metadata.annotations.gateway\.networking\.k8s\.io/bundle-version}"])
    gateway = f"{', '.join(ctrl) or 'none'} (Gateway API {bundle})" if bundle else (", ".join(ctrl) or "none")
    return {"kubernetes": kube, "argo cd": argo, "gateway": gateway}, ""


def _expected_operators(repo: Path, release: str, repo_release: str) -> dict:
    """The operator versions of a cluster's release: the platform's table, or the kept renderer's when the cluster is behind."""
    if release == repo_release:
        return _with_lgtm(_operators(), _lgtm_operator())
    kept = repo / ".platform" / "releases" / release / "system_render.py"
    mod = _load_module("cplat_doctor_kept_render", kept)
    return _with_lgtm(mod.OPERATORS, _lgtm_entry(getattr(mod, "LGTM_IMAGE", None)))


def _with_lgtm(table: dict, lgtm: dict | None) -> dict:
    """AC-246.1: a cluster repo may list `lgtm`, which is no chart of the versions table: add its row (none without an LGTM image)."""
    out = dict(table)
    if lgtm:
        out["lgtm"] = lgtm
    return out


def _cluster_operator_rows(c: dict, table: dict, ctx: str, bootstrap: str) -> list[dict]:
    out = []
    for op_name in c["operators"]:
        op = table[op_name]
        want = op["operator_version"]
        selector = op.get("selector") or f"app.kubernetes.io/name={op['chart']}"
        images = _kubectl_out(ctx, ["get", "deploy", "-A", "-l", selector, "-o",
                                    "jsonpath={.items[*].spec.template.spec.containers[*].image}"]).split()
        ref = images[0].split("@")[0] if images else ""
        have = ref.rsplit(":", 1)[-1].removeprefix("v") if ":" in ref.rsplit("/", 1)[-1] else None
        name = f"operator {op_name} ({c['name']})"
        if have == want:
            out.append(check(OK, name, f"installed {have}, expected {want} (cluster.yaml)"))
        elif have is None:
            out.append(check(WARN, name, f"not installed in the context {ctx}, expected {want} (cluster.yaml)", bootstrap))
        else:
            out.append(check(WARN, name, f"installed {have}, expected {want} (cluster.yaml)", f"sync operator-{op_name} in Argo CD"))
    return out


def _cluster_system_rows(c: dict, ctx: str, bootstrap: str) -> list[dict]:
    out = []
    for s in (x["name"] for x in c["systems"]):
        p = run(["kubectl", "--context", ctx, "-n", "argocd", "get", "application", f"system-{s}", "-o",
                 "jsonpath={.status.sync.status} {.status.health.status}"], check=False)
        name = f"system {s} ({c['name']})"
        if p.returncode != 0:
            out.append(check(WARN, name, f"system-{s}: no such application in the context {ctx}", bootstrap))
            continue
        sync, _, health = (p.stdout or "").strip().partition(" ")
        if (sync, health) == ("Synced", "Healthy"):
            out.append(check(OK, name, f"system-{s}: Synced, Healthy"))
        else:
            out.append(check(WARN, name, f"system-{s}: {sync or '?'}, {health or '?'}",
                             f"kubectl --context {ctx} -n argocd get application system-{s} -o yaml"))
    return out


def _extra_names(repo: Path, tree: str) -> list[str] | None:
    """Names of the Application documents in `<tree>/extras/*.y*ml`; None when the tree has no `platform-extras` root (no extras rows)."""
    import yaml
    if not (repo / tree / "operators" / "platform-extras.yaml").is_file():
        return None
    names: list[str] = []
    for f in sorted((repo / tree / "extras").glob("*.y*ml")):
        try:
            docs = list(yaml.safe_load_all(f.read_text()))
        except (OSError, yaml.YAMLError):
            continue
        names += [str(d["metadata"]["name"]) for d in docs
                  if isinstance(d, dict) and d.get("kind") == "Application" and isinstance(d.get("metadata"), dict) and d["metadata"].get("name")]
    return sorted(set(names))


def _extras_rows(repo: Path, cluster: str, tree: str, ctx: str) -> list[dict]:
    """AC-227.7: each extra of a cluster with its sync and health, one warning per case (missing, state, second manager)."""
    names = _extra_names(repo, tree)
    if names is None:
        return []
    p = run(["kubectl", "--context", ctx, "-n", "argocd", "get", "applications", "-o", "json"], check=False, timeout=20)
    try:
        if p.returncode != 0:
            raise ValueError("kubectl failed")
        live = {str(i["metadata"]["name"]): i for i in json.loads(p.stdout)["items"]}
    except (ValueError, KeyError, TypeError):
        return [check(WARN, f"extras ({cluster})", f"cannot read the Argo CD applications in the context {ctx}",
                      f"kubectl --context {ctx} -n argocd get applications")]
    if not names:
        return [check(OK, f"extras ({cluster})", "none")]
    out = []
    for n in names:
        name = f"extra {n} ({cluster})"
        if n not in live:
            out.append(check(WARN, name, f"not in the cluster: no application {n} in the context {ctx}",
                             f"kubectl --context {ctx} -n argocd get application platform-extras -o yaml"))
            continue
        status = live[n].get("status") or {}
        sync = (status.get("sync") or {}).get("status")
        health = (status.get("health") or {}).get("status")
        others = sorted(o for o, item in live.items() if o not in ("platform-extras", n) and any(
            r.get("group") == "argoproj.io" and r.get("kind") == "Application" and r.get("namespace") == "argocd" and r.get("name") == n
            for r in ((item.get("status") or {}).get("resources") or [])))
        if (sync, health) == ("Synced", "Healthy") and not others:
            out.append(check(OK, name, "Synced, Healthy"))
            continue
        if (sync, health) != ("Synced", "Healthy"):
            out.append(check(WARN, name, f"{sync or '?'}, {health or '?'}", f"kubectl --context {ctx} -n argocd get application {n} -o yaml"))
        if others:
            out.append(check(WARN, name, f"also managed by the Argo CD application {', '.join(others)}",
                             f'take {n} out of the repo the other application syncs (docs/CLUSTERS.md, "Adopt a running application")'))
    return out


def _pull_secrets(repo: Path) -> dict[str, dict]:
    """Cluster name -> effective pull secret, read through the repo's render.py `effective()`; empty when unreadable."""
    try:
        eff = _load_module("cplat_doctor_pull_render", repo / "scripts" / "render.py").effective()
        return {str(c["name"]): c["pull"] for c in eff["clusters"] if c.get("pull")}
    except Exception:  # noqa: BLE001  (an unreadable or invalid cluster.yaml: today's rows report it)
        return {}


def _pull_secret_rows(cluster_name: str, pull: dict, ctx: str, suffix: str) -> list[dict]:
    """AC-249.6: one warning per labelled namespace whose pull secret was made by hand, else one OK row. Metadata only, never Secret data."""
    name = str(pull["name"])
    ns_out = run(["kubectl", "--context", ctx, "get", "namespaces", "-l", "app.kubernetes.io/managed-by=gitops-app",
                  "-ojsonpath={.items[*].metadata.name}"], check=False, timeout=20)
    sec_out = run(["kubectl", "--context", ctx, "get", "secrets", "-A", "--field-selector", f"metadata.name={name}",
                   r'-ojsonpath={range .items[*]}{.metadata.namespace}{" "}{.metadata.labels.app\.kubernetes\.io/managed-by}{"\n"}{end}'],
                  check=False, timeout=20)
    if ns_out.returncode != 0 or sec_out.returncode != 0:
        return [check(WARN, f"pull secret{suffix}", f"cannot read namespaces or secrets in the context {ctx}",
                      f"kubectl --context {ctx} get secrets -A --field-selector metadata.name={name}")]
    spaces = sorted((ns_out.stdout or "").split())
    owner: dict[str, str] = {}
    for line in (sec_out.stdout or "").splitlines():
        ns, _, managed = line.strip().partition(" ")
        if ns:
            owner[ns] = managed.strip()
    out = [check(WARN, f"pull secret {ns}{suffix}", f"Secret {name} in {ns} was made by hand, not by the platform; the platform leaves it alone",
                 f"kubectl --context {ctx} -n {ns} delete secret {name} "
                 "(the platform's Secret replaces it within two minutes; running pods keep running)")
           for ns in spaces if ns in owner and owner[ns] != "cluster-gitops"]
    if out:
        return out
    have = sum(1 for ns in spaces if owner.get(ns) == "cluster-gitops")
    return [check(OK, f"pull secret{suffix}", f"{name} for {pull['registry']} in {have} of {len(spaces)} system namespace(s)")]


def check_clusters(repo: Path, eff: dict, contexts: dict[str, str] | None) -> list[dict]:
    """AC-201.10: per cluster its Kubernetes, Argo CD, gateway, operator and system rows, then one warning per differing item."""
    known: dict[str, str] = {}
    try:
        known = settings.kube_contexts(repo)
    except core.PlatformError:
        pass
    out: list[dict] = []
    facts: dict[str, dict] = {}
    pulls = _pull_secrets(repo)
    for c in eff["clusters"]:
        name = c["name"]
        ctx = (contexts or {}).get(name) or known.get(name)
        fix = f"add kube_contexts: {{{name}: <ctx>}} to {settings.user_file()}, or pass --context {name}=<ctx>"
        if not ctx:
            out.append(check(WARN, f"cluster {name}", f"no kube context known for cluster {name}", fix))
            continue
        got, err = _cluster_facts(ctx)
        if got is None:
            out.append(check(WARN, f"cluster {name}", f"cannot reach cluster {name} through context {ctx}: {err}", fix))
            continue
        facts[name] = got
        out.append(check(OK, f"kubernetes ({name})", got["kubernetes"]))
        out.append(check(OK, f"argo cd ({name})", got["argo cd"]))
        out.append(check(OK, f"gateway ({name})", got["gateway"]))
        bootstrap = f"KUBE_CONTEXT={ctx} devbox run bootstrap {name}"
        try:
            table = _expected_operators(repo, c["release"], eff["release"])
            out += _cluster_operator_rows(c, table, ctx, bootstrap)
        except (OSError, KeyError, AttributeError, SyntaxError, ImportError):
            out.append(check(WARN, f"operators ({name})", f"the versions of platform release {c['release']} are unreadable",
                             "devbox run render"))
        out += _cluster_system_rows(c, ctx, bootstrap)
        out += _extras_rows(repo, name, str(c["tree"]), ctx)
        if name in pulls:
            out += _pull_secret_rows(name, pulls[name], ctx, f" ({name})")
    if len(facts) >= 2:
        for item in ("kubernetes", "argo cd", "gateway"):
            key = (lambda v: ".".join(v.split(".")[:2])) if item != "gateway" else (lambda v: v)
            if len({key(f[item]) for f in facts.values()}) > 1:
                out.append(check(WARN, f"clusters differ: {item}", ", ".join(f"{n} {f[item]}" for n, f in facts.items()),
                                 CLUSTER_ITEM_FIX))
    return out


def check_cluster(repo: Path, contexts: dict[str, str] | None = None) -> list[dict]:
    """AC-125.13: per listed operator installed vs expected version, per registered system its application's sync and health."""
    if not shutil.which("kubectl"):
        return []
    eff = _effective_clusters(repo)
    if eff is not None:
        return check_clusters(repo, eff, contexts)
    import yaml
    try:
        data = yaml.safe_load((repo / "cluster.yaml").read_text()) or {}
        operators = [o for o in (data.get("operators") or []) if isinstance(o, str)]   # an external mapping gets no row (spec 233)
        systems = [str(s) for s in (data.get("systems") or {})]
        table = _with_lgtm(_operators(), _lgtm_operator())
        for o in operators:
            table[o]
    except (OSError, ValueError, AttributeError, KeyError, TypeError, yaml.YAMLError):
        return [check(WARN, "cluster.yaml", "unreadable or not valid", "devbox run render")]
    ctx = (run(["kubectl", "config", "current-context"], check=False).stdout or "").strip() or "<ctx>"
    bootstrap = f"KUBE_CONTEXT={ctx} devbox run bootstrap"
    out = []
    for op_name in operators:
        op = table[op_name]
        want = op["operator_version"]
        selector = op.get("selector") or f"app.kubernetes.io/name={op['chart']}"
        p = run(["kubectl", "get", "deploy", "-A", "-l", selector, "-o",
                 "jsonpath={.items[*].spec.template.spec.containers[*].image}"], check=False)
        images = (p.stdout or "").split()
        ref = images[0].split("@")[0] if images else ""
        have = ref.rsplit(":", 1)[-1].removeprefix("v") if ":" in ref.rsplit("/", 1)[-1] else None
        name = f"operator {op_name}"
        if have == want:
            out.append(check(OK, name, f"installed {have}, expected {want} (cluster.yaml)"))
        elif have is None:
            out.append(check(WARN, name, f"not installed in the current kube context, expected {want} (cluster.yaml)",
                             f"{bootstrap} (local: devbox run cluster-up)"))
        else:
            out.append(check(WARN, name, f"installed {have}, expected {want} (cluster.yaml)", f"sync operator-{op_name} in Argo CD"))
    for s in systems:
        p = run(["kubectl", "-n", "argocd", "get", "application", f"system-{s}", "-o",
                 "jsonpath={.status.sync.status} {.status.health.status}"], check=False)
        name = f"system {s}"
        if p.returncode != 0:
            out.append(check(WARN, name, f"system-{s}: no such application in the current kube context", bootstrap))
            continue
        sync, _, health = (p.stdout or "").strip().partition(" ")
        if (sync, health) == ("Synced", "Healthy"):
            out.append(check(OK, name, f"system-{s}: Synced, Healthy"))
        else:
            out.append(check(WARN, name, f"system-{s}: {sync or '?'}, {health or '?'}", f"kubectl -n argocd get application system-{s} -o yaml"))
    out += _extras_rows(repo, str(data.get("cluster") or repo.name), "rendered", ctx)
    for pull in _pull_secrets(repo).values():
        out += _pull_secret_rows(str(data.get("cluster") or repo.name), pull, ctx, "")
    return out


def check_session(cwd: Path) -> list[dict]:
    """#319: Claude Code reads .claude/settings.json from the session's start directory, so agent worktrees only start
    at the feature head (`worktree.baseRef: head`, spec 044) when the session starts at the repo root."""
    top = run(["git", "-C", str(cwd), "rev-parse", "--show-toplevel"], check=False)
    if top.returncode != 0 or not top.stdout.strip():
        return []
    root = Path(top.stdout.strip()).resolve()
    if not ((root / ".copier-answers.yml").is_file() or (root / settings.PROJECT_FILE).is_file()):
        return []   # not a repo made by the platform
    out = []
    if cwd.resolve() != root:
        out.append(check(WARN, "session directory", f"{cwd} is not the repo root {root}: Claude Code reads the project "
                         "settings from the directory the session starts in", f"start the session in the repo root: cd {root} && claude"))
    try:
        base = ((json.loads((root / ".claude" / "settings.json").read_text()) or {}).get("worktree") or {}).get("baseRef")
    except (OSError, ValueError, AttributeError):
        base = None
    if base != "head":
        out.append(check(WARN, "worktree base", ".claude/settings.json lacks \"worktree\": {\"baseRef\": \"head\"}: agent worktrees start "
                         "at main and /component:build runs every task sequentially", 'add "worktree": {"baseRef": "head"} to .claude/settings.json (or run /platform:update)'))
    return out


def check_migration(repo: Path) -> list[dict]:
    """Plugins that no longer exist are still enabled, or 4.x files are still in place (AC-274.3)."""
    import model
    import settingsmerge
    out = []
    for f, shown in ((repo / ".claude" / "settings.json", ".claude/settings.json"), (Path.home() / ".claude" / "settings.json", "~/.claude/settings.json")):
        try:
            enabled = (json.loads(f.read_text()) or {}).get("enabledPlugins") or {}
        except (OSError, ValueError, AttributeError):
            continue
        names = ", ".join(k for k in settingsmerge.DROPPED_PLUGINS if enabled.get(k) is True)
        if names:
            fix = f"delete {names} from enabledPlugins in {shown}" + (" (cplat platform update does it)" if shown.startswith(".") else "")
            out.append(check(WARN, "plugins (removed)", f"{names} enabled in {shown}: these plugins no longer exist", fix))
    files = sorted(str(p.relative_to(repo)) for n in ("app.yaml", "services.yaml") for p in (repo / "applications").glob(f"*/{n}"))
    if files:
        out.append(check(WARN, "system.yaml", f"4.x files still in place: {', '.join(files)}", model.FROM_4X_HINT))
    return out


def _models(repo: Path) -> list:
    """The model of every system in the repo; an unmigrated or unreadable one is skipped (check_migration warns)."""
    import model
    out = []
    for f in sorted((repo / "applications").glob("*/system.yaml")):
        try:
            out.append(model.load_dir(f.parent))
        except model.ModelError:
            continue
    return out


def check_addons(repo: Path) -> list[dict]:
    """A system repo that declares the lgtm dev stack needs its cluster-side parts in the cluster the user is pointed at.

    The database operator is `check_operators`' row.
    """
    models = _models(repo)
    lgtm = any(e.observability is not None and e.observability.ui == "lgtm" for m in models for e in m.environments)
    if not lgtm or not shutil.which("kubectl"):
        return []
    out = []
    if lgtm:
        have = run(["kubectl", "-n", "observability", "get", "deploy", "lgtm"], check=False).returncode == 0
        out.append(check(OK, "addon observability", "the Grafana dev stack (lgtm) is installed") if have else
                   check(WARN, "addon observability", "`ui: lgtm` is declared but the dev stack is missing in the current kube context", "local: devbox run cluster-up"))
    return out


def _operators() -> dict:
    """OPERATORS of the platform's render.py (the expected operator versions)."""
    import importlib.util
    path = PLATFORM_ROOT / "templates" / "system" / "scripts" / "render.py"
    spec = importlib.util.spec_from_file_location("cplat_doctor_render", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.OPERATORS


OPERATOR_ORDER = (("cloudnative-pg", "cloudnative-pg"), ("seaweedfs", "seaweedfs-operator"),
                  ("plugin-barman-cloud", "plugin-barman-cloud"), ("cert-manager", "cert-manager"), ("velero", "velero"),
                  ("nack", "nack"), ("keda", "keda"), ("metrics-server", "metrics-server"))
PROPERTY_OPERATORS = (("external-secrets", "external-secrets"), ("kyverno", "kyverno"), ("lgtm", "lgtm"))


def check_operators(repo: Path, contexts: dict[str, str] | None = None) -> list[dict]:
    """AC-115.18, AC-116.19, AC-117.30, AC-121.18 .. .22: the operators the resources, backups and properties need: installed vs expected.

    `contexts` (environment -> kube context, from `--context`) reads those environments in their cluster and fails on `missing`
    and a major `older`; without it the rows are today's warnings against the current context."""
    if not shutil.which("kubectl"):
        return []
    models = _models(repo)
    ops = OPERATOR_ORDER + (PROPERTY_OPERATORS if _property_operators_answer(repo) == "install" else ())
    out = []
    for op_name, chart_name in ops:
        needs = _operator_needs(models, op_name, repo)
        if needs:
            out += _operator_row(models, needs, op_name, chart_name, contexts)
    return out


def _property_operators_answer(repo: Path) -> str:
    """The repo's `property_operators` copier answer (`owner` when absent or unreadable)."""
    import yaml
    try:
        answers = yaml.safe_load((repo / ".copier-answers.yml").read_text()) or {}
        return str(answers.get("property_operators") or "owner")
    except (OSError, AttributeError, yaml.YAMLError):
        return "owner"


def _lgtm_operator() -> dict:
    """LGTM is not a chart: its row is the pinned image of the `lgtm` Deployment (selector `app=lgtm`)."""
    import importlib.util
    path = PLATFORM_ROOT / "templates" / "system" / "scripts" / "render.py"
    spec = importlib.util.spec_from_file_location("cplat_doctor_render", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return _lgtm_entry(mod.LGTM_IMAGE)


def _lgtm_entry(image: str | None) -> dict | None:
    """The versions-table entry of LGTM's pinned image (its tag), or None without an image."""
    if not image:
        return None
    tag = image.split("@")[0].rsplit(":", 1)[-1]
    return {"chart": "lgtm", "chart_version": tag, "operator_version": tag, "selector": "app=lgtm", "crds": {}}


def _nats_expected() -> tuple[str, dict]:
    """NATS_CHART's chart version and NATS_IMAGES of the platform's render.py."""
    import importlib.util
    path = PLATFORM_ROOT / "templates" / "system" / "scripts" / "render.py"
    spec = importlib.util.spec_from_file_location("cplat_doctor_render", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.NATS_CHART["chart_version"], mod.NATS_IMAGES


def check_brokers(repo: Path) -> list[dict]:
    """AC-119.22: one row per in-cluster broker instance: the running NATS chart and server image vs render.py's pins."""
    if not shutil.which("kubectl"):
        return []
    models = _models(repo)
    chart_want, images = _nats_expected()
    out = []
    for m in models:
        pre = f"{m.system}/" if len(models) > 1 else ""
        for ri in m.resource_instances:
            if ri.type != "broker" or ri.external:
                continue
            n = f"{m.system}-{ri.resource}"
            version = ri.sizing.get("version", "2.15")
            name = f"broker {pre}{ri.resource} ({ri.environment})"
            image_want = images.get(str(version))
            image_want = image_want.split("@")[0] if image_want else image_want   # the digest is the pin check's concern (AC-121.19)
            if image_want is None:
                out.append(check(WARN, name, f"unsupported NATS version {version}; supported: {', '.join(images)}",
                                 "set the broker's version in system.yaml to a supported one"))
                continue
            expected = f"nats chart {chart_want}, server {image_want}"
            app = f"{n}-{ri.environment}-nats"
            p = run(["kubectl", "-n", f"{m.system}-{ri.environment}", "get", "statefulsets.apps", n, "-o",
                     'jsonpath={.metadata.labels.helm\\.sh/chart} {.spec.template.spec.containers[?(@.name=="nats")].image}'], check=False)
            parts = (p.stdout or "").split() if p.returncode == 0 else []
            if not parts:
                out.append(check(WARN, name, f"not running in the current kube context; expected {expected}",
                                 f"sync the Argo CD application {app} (local: devbox run cluster-up)"))
                continue
            chart_have = parts[0].removeprefix("nats-").removeprefix("v")
            image_have = parts[1].split("@")[0] if len(parts) > 1 else "-"
            if chart_have == chart_want.removeprefix("v") and image_have == image_want:
                out.append(check(OK, name, f"{expected} (expected)"))
            else:
                out.append(check(WARN, name, f"nats chart {chart_have}, server {image_have}; expected {expected}",
                                 f"sync the Argo CD application {app}"))
    return out


def _resource_metrics_answer(repo: Path) -> str:
    """The repo's `resource_metrics` copier answer (`provided` when absent or unreadable)."""
    import yaml
    try:
        answers = yaml.safe_load((repo / ".copier-answers.yml").read_text()) or {}
        return str(answers.get("resource_metrics") or "provided")
    except (OSError, AttributeError, yaml.YAMLError):
        return "provided"


def _scaled_on(models: list, keys: tuple[str, ...]) -> list[tuple[object, object]]:
    """(model, instance) of every instance whose scale triggers include one of `keys`, in model order."""
    return [(m, i) for m in models for i in m.instances if i.scale and any(k in i.scale["on"] for k in keys)]


def _names(models: list, pairs: list) -> str:
    return ", ".join(f"{m.system}/{i.component} ({i.environment})" if len(models) > 1 else f"{i.component} ({i.environment})" for m, i in pairs)


def _operator_needs(models: list, op_name: str, repo: Path | None = None) -> list[str]:
    """The environments that need operator `op_name` (design.md, versions section)."""
    envs: set[str] = set()
    if op_name == "keda":
        return _in_env_order({e.name for m in models for e in m.environments if e.autoscaling == "keda"})
    if op_name == "metrics-server":
        if repo is None or _resource_metrics_answer(repo) != "install":
            return []
        return _in_env_order({i.environment for _, i in _scaled_on(models, ("cpu", "memory"))})
    if op_name in ("external-secrets", "kyverno", "lgtm"):
        return _property_needs(models, op_name)
    for m in models:
        if op_name == "velero":
            envs |= {e.name for e in m.environments if e.backup}
        elif op_name in ("plugin-barman-cloud", "cert-manager"):
            envs |= {ri.environment for ri in m.resource_instances if ri.type == "database" and not ri.external and ri.backup}
        else:
            rtype = {"cloudnative-pg": "database", "nack": "broker"}.get(op_name, "bucket")
            envs |= {ri.environment for ri in m.resource_instances if ri.type == rtype and not ri.external}
    return _in_env_order(envs)


def _property_needs(models: list, op_name: str) -> list[str]:
    """The environments that need External Secrets, Kyverno or LGTM (design.md, AC-121.17): where an instance runs."""
    envs: set[str] = set()
    for m in models:
        for e in m.environments:
            ins = [i for i in m.instances if i.environment == e.name]
            if not ins:
                continue
            if op_name == "kyverno" and e.policy != "off":
                envs.add(e.name)
            elif op_name == "lgtm" and e.observability is not None and e.observability.ui == "lgtm":
                envs.add(e.name)
            elif op_name == "external-secrets":
                ris = [ri for ri in m.resource_instances if ri.environment == e.name]
                comps = {c.name: c for c in m.components}
                if (any(i.secrets or (comps.get(i.component) and comps[i.component].secret_refs) for i in ins)
                        or any(ri.external or ri.type in ("bucket", "cache", "broker") for ri in ris) or e.backup):
                    envs.add(e.name)
    return _in_env_order(envs)


def _in_env_order(envs) -> list[str]:
    """`envs` in the order of model.ENVIRONMENTS (dev, staging, prod)."""
    import model
    return [e for e in model.ENVIRONMENTS if e in envs]


def check_metrics(repo: Path) -> list[dict]:
    """AC-120.17, AC-120.27: whether the current cluster serves metrics.k8s.io, when an instance scales on cpu or memory."""
    if not shutil.which("kubectl"):
        return []
    models = _models(repo)
    pairs = _scaled_on(models, ("cpu", "memory"))
    if not pairs:
        return []
    names = _names(models, pairs)
    p = run(["kubectl", "get", "apiservices.apiregistration.k8s.io", "v1beta1.metrics.k8s.io", "-o",
             'jsonpath={.status.conditions[?(@.type=="Available")].status}'], check=False)
    if p.returncode == 0 and (p.stdout or "").strip() == "True":
        return [check(OK, "resource metrics", f"the cluster serves metrics.k8s.io; cpu and memory triggers: {names}")]
    detail = f"the current kube context serves no resource metrics (metrics.k8s.io); the cpu and memory triggers of {names} cannot scale"
    if _resource_metrics_answer(repo) == "install":
        ctx = (run(["kubectl", "config", "current-context"], check=False).stdout or "").strip() or "<ctx>"
        fix = f"apply operators/root.yaml once: KUBE_CONTEXT={ctx} devbox run bootstrap (local: devbox run cluster-up)"
    else:
        fix = ("set resource_metrics: install in .copier-answers.yml and run devbox run render "
               f"(the platform then installs metrics-server {_operators()['metrics-server']['chart_version']}), "
               "or install a metrics server yourself")
    return [check(WARN, "resource metrics", detail, fix)]


def check_backups(repo: Path) -> list[dict]:
    """AC-117.23, AC-117.29: prod without backup, and prod backups that live in the cluster they protect (models only, no kubectl)."""
    import model
    prod = model.ENVIRONMENTS[-1]
    models = _models(repo)
    missing: list[str] = []
    same: list[str] = []
    fix_items: list[str] = []
    for m in models:
        pre = f"{m.system}: " if len(models) > 1 else ""
        env = next((e for e in m.environments if e.name == prod), None)
        dbs = [ri for ri in m.resource_instances if ri.environment == prod and ri.type == "database" and not ri.external]
        if any(i.environment == prod for i in m.instances):
            if env is None or not env.backup:
                missing.append(f"{pre}environment {prod}")
                fix_items.append(f"environments.{prod}.backup")
            for ri in dbs:
                if not ri.backup:
                    missing.append(f"{pre}{ri.resource}/{prod}")
                    fix_items.append(f"resources.{ri.resource}.instances.{prod}.backup")
        local = {ri.resource for ri in m.resource_instances if ri.environment == prod and not ri.external}
        same += [f"{pre}{ri.resource}/{prod} (to {ri.backup['to']})" for ri in dbs if ri.backup and ri.backup.get("to") in local]
        if env is not None and env.backup and env.backup.get("to") in local:
            same.append(f"{pre}environment {prod} (to {env.backup['to']})")
    out = []
    if missing:
        out.append(check(WARN, f"backup {prod}", f"{prod} has no backup: {', '.join(missing)}",
                         f"set {' and '.join(dict.fromkeys(fix_items))} in system.yaml (docs/BACKUP-AND-RESTORE.md)"))
    if same:
        out.append(check(WARN, "backup location", f"{prod} backups live in the same cluster: {', '.join(same)}",
                         f"use an external bucket as to for {prod}"))
    return out


def _numbers(v: str | None) -> tuple[int, ...]:
    return tuple(int(x) for x in re.findall(r"\d+", (v or "").split("@")[0])[:3])


def _is_major_older(have: str, want: str) -> bool:
    h, w = _numbers(have), _numbers(want)
    if not h or not w:
        return True
    if h[0] != w[0]:
        return h[0] < w[0]
    return w[0] == 0 and h[1:2] < w[1:2]    # a 0.x version: the second number is the major


def _operator_state(have: str | None, want: str, crds: dict) -> str:
    if have is None:
        return "missing"
    h, w = _numbers(have), _numbers(want)
    if have != want and (h < w or not h):
        return "older"
    if h > w:
        return "newer"
    if any(not set(c["expected"]) <= set(c["served"]) for c in crds.values()):
        return "older"
    return "ok"


def _crd_served(name: str, ctx: str | None) -> list[str]:
    cmd = ["kubectl", *(["--context", ctx] if ctx else []), "get", "customresourcedefinitions.apiextensions.k8s.io", name, "-o",
           "jsonpath={.spec.versions[?(@.served==true)].name}"]
    p = run(cmd, check=False)
    return (p.stdout or "").split() if p.returncode == 0 else []


def _operator_row(models: list, needs: list[str], op_name: str, chart_name: str, contexts: dict[str, str] | None = None) -> list[dict]:
    op = _lgtm_operator() if op_name == "lgtm" else _operators()[op_name]
    covered = [e for e in needs if contexts and contexts.get(e)]
    if not covered:
        return [_one_operator_row(models, needs, op_name, chart_name, op, None, needs)]
    ctxs = list(dict.fromkeys(contexts[e] for e in covered))
    return [_one_operator_row(models, [e for e in covered if contexts[e] == c], op_name, chart_name, op, c, covered, many=len(ctxs) > 1)
            for c in ctxs]


def _one_operator_row(models: list, needs: list[str], op_name: str, chart_name: str, op: dict, ctx: str | None, _all: list[str],
                      many: bool = False) -> dict:
    owner_set = {e.name for m in models for e in m.environments if e.name in needs and e.operators == "owner"}
    owner_envs = _in_env_order(owner_set) if ctx else sorted(owner_set)   # today's texts list them alphabetically
    want, chart = op["operator_version"], op["chart_version"]
    name = f"operator {op_name}" + (f" ({ctx})" if many else "")
    suffix = f"; queue-triggered: {_names(models, _scaled_on(models, ('consumes', 'cache')))}" if op_name == "keda" else ""
    selector = op.get("selector") or f"app.kubernetes.io/name={chart_name}"   # nack's chart labels its Deployment app: nack
    kube = ["kubectl", *(["--context", ctx] if ctx else [])]
    p = run([*kube, "get", "deploy", "-A", "-l", selector, "-o",
             "jsonpath={.items[*].spec.template.spec.containers[*].image}"], check=False)
    images = (p.stdout or "").split()
    have = images[0].split("@")[0].rsplit(":", 1)[-1] if images and ":" in images[0].split("@")[0].rsplit("/", 1)[-1] else None
    have = have.removeprefix("v") if have else have
    expected_crds = op.get("crds") or {}
    crds = {c: {"expected": list(v), "served": _crd_served(c, ctx)} for c, v in expected_crds.items()}
    state = _operator_state(have, want, crds)
    info = {"state": state, "expected": want, "installed": have, "crds": crds, "shared": list(needs)}
    owner = set(owner_envs) == set(needs)
    where = f"operators: owner in {', '.join(owner_envs)}" if owner else f"Argo CD application operator-{op_name}"
    if have is None:
        if owner:
            fix = f"install the {chart_name} chart {chart} (operator {want})"
        else:
            cur = ctx or (run(["kubectl", "config", "current-context"], check=False).stdout or "").strip() or "<ctx>"
            fix = f"apply operators/root.yaml once: KUBE_CONTEXT={cur} devbox run bootstrap (local: devbox run cluster-up)"
    else:
        fix = f"move the {chart_name} chart to {chart} (operator {want})" if owner else f"sync operator-{op_name} in Argo CD"
    if ctx is None:     # today's rows and texts (AC-121.19)
        if have == want:
            row = check(OK, name, f"installed {have}, expected {want} ({where}){suffix}")
        elif have is None:
            row = check(WARN, name, f"not installed in the current kube context, expected {want} ({where}){suffix}", fix)
        else:
            row = check(WARN, name, f"installed {have}, expected {want} ({where}){suffix}", fix)
        row["operator"] = info
        return row
    crd_text = "; crds " + ", ".join(f"{c} {'/'.join(v['served']) or 'missing'}" for c, v in crds.items()) if crds else ""
    shared = f"; shared by {', '.join(needs)}" if len(needs) > 1 else ""
    detail = f"{state}: installed {have or 'none'}, expected {want} ({where}){crd_text}{shared}{suffix}"
    if state == "ok":
        status = OK
    elif state == "missing" or (state == "older" and have is not None and _is_major_older(have, want)):
        status = FAIL
    else:
        status = WARN
    row = check(status, name, detail, None if status == OK else fix)
    row["operator"] = info
    return row


def check_policies(repo: Path) -> list[dict]:
    """An environment policy other than `off` needs Kyverno (and its CEL policy CRDs) in the cluster the user is pointed at."""
    if not shutil.which("kubectl") or not any(e.policy != "off" for m in _models(repo) for e in m.environments):
        return []
    have = run(["kubectl", "get", "crd", "namespacedvalidatingpolicies.policies.kyverno.io"], check=False).returncode == 0
    return [check(OK, "policies", "Kyverno is installed in the current kube context")] if have else \
        [check(WARN, "policies", "system.yaml sets an environment `policy` but Kyverno (1.17+) is missing in the current kube context", "local: devbox run cluster-up; real clusters: install the kyverno chart")]


def check_gitops_token(repo: Path) -> list[dict]:
    """Spec 077: a repo linked to a system repo needs GITOPS_TOKEN, or dev is never pinned."""
    import ship
    if not (repo / ".platform-app.yml").is_file() or not shutil.which("gh"):
        return []
    try:
        if not shapecmd.route(repo)["deployable"]:   # spec 248 (AC-248.4): a library deploys nowhere, needs no token
            return []
    except Exception:  # noqa: BLE001  (an unresolvable shape keeps its links)
        pass
    if ship.missing_gitops_token(repo):
        return [check(FAIL, "secret GITOPS_TOKEN", "not set: merges build images but dev is never pinned",
                      ship.GITOPS_TOKEN_FIX.format(slug=ship.service_slug(repo)))]
    return [check(OK, "secret GITOPS_TOKEN", "set (or not readable with this token)")]


def check_system_listing(repo: Path) -> list[dict]:
    """Spec 248 (AC-248.7): a component repo is listed in the system repo its `.platform-app.yml` names. Warns only."""
    import ship
    import systemrepo
    name = "system listing"
    try:
        shape = shapecmd.resolve(repo)
    except Exception:  # noqa: BLE001
        return []
    if not shape or shape in ("system", "cluster-gitops", "platform") or not shutil.which("gh"):
        return []
    found = origin_of(repo)
    if not found:
        return []
    owner, comp = found[1].split("/", 1)
    links = ship.gitops_apps(repo)
    if not links:
        return [check(WARN, name, f"{comp} belongs to no system (no .platform-app.yml)", f"/component:add {comp} --system {owner}/<system repo>")]
    out = []
    for slug in links:
        try:
            listed = systemrepo.lists(systemrepo.read(slug), found[1])
        except core.PlatformError as e:
            out.append(check(OK, name, f"not checked: {e}"))
            continue
        out.append(check(OK, name, f"listed in {slug}") if listed else
                   check(WARN, name, f"{comp} is not listed in {slug}", f"/component:add {comp} --system {slug}"))
    return out


SERVICE_REPOS_TOKEN_FIX = ("create a fine-grained token with Contents: read on every component repo in system.yaml, then: "
                           "gh secret set SERVICE_REPOS_READ_TOKEN -R {slug}")


def check_service_repos_token(repo: Path) -> list[dict]:
    """Spec 098: a system repo needs SERVICE_REPOS_READ_TOKEN to check PRs that carry a Service-ref marker. Warns only."""
    import secret_needs
    import ship
    name = "secret SERVICE_REPOS_READ_TOKEN"
    if not secret_needs.is_needed("SERVICE_REPOS_READ_TOKEN", repo, "github.com"):
        return []
    try:
        names = ship.secret_names(repo)
    except Exception:  # noqa: BLE001 - any unreadable list is a warning, never a failure
        names = None
    fix = SERVICE_REPOS_TOKEN_FIX.format(slug=ship.service_slug(repo))
    if names is None:
        return [check(WARN, name, "could not be read with this gh login", fix)]
    if "SERVICE_REPOS_READ_TOKEN" not in names:
        return [check(WARN, name, "not set: CI reads public component repos with its own token; gitops PRs with a Service-ref "
                      "marker for a private one fail their CRD check", fix)]
    return [check(OK, name, "set: gitops CI can read the service repos named by Service-ref markers")]


CI_RUNNER_FIX = "gh variable set CI_RUNNER --body <runner label> (the label of your organization's runners; docs/self-hosted-runners.md)"
_ORIGIN = re.compile(r"^(?:[a-z+]+://)?(?:[^@/]+@)?([^/:]+)[:/]+([^/]+)/([^/]+?)(?:\.git)?/?$")


def origin_of(repo: Path) -> tuple[str, str] | None:
    """(host, owner/name) of the repo's `origin` remote, from git alone; None without one."""
    out = run(["git", "-C", str(repo), "remote", "get-url", "origin"], check=False).stdout.strip()
    m = _ORIGIN.match(out)
    return (m.group(1).lower(), f"{m.group(2)}/{m.group(3)}") if m else None


def _variable_names(host: str, slug: str) -> set[str] | None:
    """The repo's and its organization's Actions variable names, None when gh cannot read them (one short call each)."""
    import subprocess
    names: set[str] | None = None
    for path in (f"repos/{slug}/actions/variables", f"repos/{slug}/actions/organization-variables"):
        try:
            res = subprocess.run(["gh", "api", "--hostname", host, path, "--jq", "[.variables[].name]"], capture_output=True,
                                 text=True, timeout=10, stdin=subprocess.DEVNULL)
            found = {str(x) for x in json.loads(res.stdout)} if res.returncode == 0 else None
        except (OSError, subprocess.TimeoutExpired, ValueError, TypeError):
            found = None
        if found is not None:
            names = (names or set()) | found
    return names


def check_ci_runner(repo: Path) -> list[dict]:
    """#1350: on a host other than github.com the organization's runners are often the only ones, and CI's fallback
    `ubuntu-latest` leaves every run queued: warn while no `CI_RUNNER` variable names their label. Nothing on github.com."""
    import secret_needs
    if not (found := origin_of(repo)) or not secret_needs.is_needed("CI_RUNNER", repo, found[0], found[1]):
        return []
    host, slug = found
    names = _variable_names(host, slug) if shutil.which("gh") else None
    if names is None:
        return [check(WARN, "variable CI_RUNNER", f"could not be read on {host}: CI runs on `ubuntu-latest`, which an enterprise "
                      "host may not provide (runs stay queued)", CI_RUNNER_FIX)]
    if "CI_RUNNER" not in names:
        return [check(WARN, "variable CI_RUNNER", f"not set on {host}: CI runs on `ubuntu-latest`, which an enterprise host may "
                      "not provide (runs stay queued with no job)", CI_RUNNER_FIX)]
    return [check(OK, "variable CI_RUNNER", f"set on {host}")]


ALERTS_TOKEN_FIX = ("create a fine-grained token with Issues: read and write on every component repo in system.yaml, then: "
                    "gh secret set ALERTS_TOKEN -R {slug}")


def check_alerts_token(repo: Path) -> list[dict]:
    """Spec 092: the alert poll files issues in the service repos with ALERTS_TOKEN; without it they land in the gitops repo."""
    import secret_needs
    import ship
    name = "secret ALERTS_TOKEN"
    if not secret_needs.is_needed("ALERTS_TOKEN", repo, "github.com"):
        return []
    try:
        names = ship.secret_names(repo)
    except Exception:  # noqa: BLE001 - any unreadable list is a warning, never a failure
        names = None
    slug = ship.service_slug(repo)
    fix = ALERTS_TOKEN_FIX.format(slug=slug)
    if names is None:
        return [check(WARN, name, "could not be read with this gh login", fix)]
    if "ALERTS_TOKEN" not in names:
        return [check(WARN, name, f"not set: alert issues for the service repos land in {slug} instead", fix)]
    return [check(OK, name, "set: alert issues go to the service repos")]


def run_store_check(st) -> dict:
    """Map a run store status (runs.StoreStatus) to a check; `cplat retro` takes its hint from here."""
    name = "run store"
    if st.state == "unset":
        return check(WARN, name, "not configured", "cplat runs init <owner/name>")
    if st.state == "public":
        return check(FAIL, name, f"{st.slug} is public: records are only written to a private repo",
                     f"gh repo edit {st.slug} --visibility private --accept-visibility-change-consequences")
    if st.state == "unreachable":
        return check(WARN, name, f"{st.slug} unreachable: {st.detail}", f"gh repo view {st.slug}")
    if st.buffered or st.pending:
        return check(WARN, name, f"{st.slug}: {st.buffered} buffered record(s), {st.pending} pending filing(s)", "cplat runs flush")
    return check(OK, name, st.slug)


def check_run_store() -> dict:
    """The private run store (spec 087): only a public store fails."""
    import runs
    try:
        st = runs.store_status(timeout=10.0)
    except Exception as e:  # noqa: BLE001
        return check(WARN, "run store", f"could not check: {e}", "cplat runs flush")
    return run_store_check(st)


def check_retro_schedule() -> list[dict]:
    """The weekly retro schedule and its secrets in the run store repo (spec 090). Never fails."""
    import retro_setup
    import runs
    import tokens
    name = "retro schedule"
    try:
        st = runs.store_status(timeout=10.0)
        if st.state != "ok":
            return []
        slug = st.slug
        miss = retro_setup.missing(runs.open_store(slug), slug)
    except Exception as e:  # noqa: BLE001
        return [check(WARN, name, f"could not check: {e}", "cplat runs init <owner/name>")]
    if miss is None:
        return [check(WARN, name, f"secrets of {slug} could not be read with this gh login", "gh auth status")]
    if not miss:
        return [check(OK, name, f"{slug}: weekly retro scheduled (Mondays 06:00 UTC)")]
    fixes = []
    if any(m.startswith("no retro schedule") for m in miss):
        fixes.append(f"cplat runs init {slug}")
    if any(m.startswith("retro schedule out of date") for m in miss):
        fixes.append(f"replace {retro_setup.WORKFLOW_PATH} in {slug} with the platform's scripts/cplat/assets/workflows/"
                     "cplat-retro.yml (cplat runs init leaves an existing file alone)")
    if any("Claude" in m for m in miss):
        fixes.append(f"claude setup-token, then gh secret set CLAUDE_CODE_OAUTH_TOKEN -R {slug}")
    if any(retro_setup.GH_SECRET in m for m in miss):
        fixes.append(tokens.fix("RETRO_GH_TOKEN", slug))
    return [check(WARN, name, f"{slug}: " + "; ".join(miss), " ; ".join(fixes))]


NO_EXPIRY_WARNING = "set; no expiry warning open"


def check_token_issues(repo: Path) -> list[dict] | None:
    """Spec 235: one row per open `platform-token` issue; None when the issue list could not be read."""
    import autoissue
    import tokens
    try:
        slug, _workflow = tokens.holder(repo)
        if not slug:
            return None
        issues = tokens.open_issues(slug)
    except (autoissue.TrackerError, OSError):
        return None
    today = tokens.now().date()
    rows = []
    for i in issues:
        if i.secret not in tokens.SECRETS:
            continue
        name, fix = f"secret {i.secret}", tokens.fix(i.secret, slug)
        if i.state == "rejected":
            rows.append(check(FAIL, name, f"rejected by GitHub (HTTP {i.status}, seen {i.seen}); issue {i.url}", fix))
        else:
            when = f"expires on {i.expires.isoformat()} ({(i.expires - today).days} days left)" if i.expires else "expires soon"
            rows.append(check(WARN, name, f"{when}; issue {i.url}", fix))
    return rows


def _with_token_issues(rows: list[dict], repo: Path) -> list[dict]:
    import tokens
    issues = check_token_issues(repo)
    if issues is None:
        return rows
    named = {r["name"] for r in issues}
    secrets = {f"secret {s}" for s in tokens.SECRETS}
    rest = [dict(r, detail=NO_EXPIRY_WARNING) if r["status"] == OK and r["name"] in secrets and "delivery" not in r else r
            for r in rows if r["name"] not in named]
    return [*issues, *rest]


def run_checks(repo: Path, contexts: dict[str, str] | None = None) -> list[dict]:
    import doctor_app
    import doctor_delivery
    return doctor_app.apply(_with_token_issues(doctor_delivery.apply(_all_checks(repo, contexts), repo), repo), repo)


def _all_checks(repo: Path, contexts: dict[str, str] | None = None) -> list[dict]:
    import doctor_app
    import doctor_packages
    import gates
    import notify_config
    return [*check_tools(), *check_gh(), *check_docker(), *check_kube(), *check_kube_envs(repo), *plugin_rows(repo), *check_platform_source(), *check_session(Path.cwd()), *check_migration(repo), *(check_repo(repo, contexts) if contexts else check_repo(repo)),
            *gates.check_gates(repo), *doctor_app.check_app(repo), *check_gitops_token(repo), *check_system_listing(repo), *doctor_packages.check_packages_token(repo),
            *check_service_repos_token(repo), *check_alerts_token(repo), *check_ci_runner(repo), check_run_store(), *check_retro_schedule(), *notify_config.doctor_checks()]


def parse_contexts(values: list[str]) -> dict[str, str]:
    """`--context [ENV=]CTX` values -> environment -> context; a plain CTX covers every environment, ENV=CTX overrides it."""
    import model
    out: dict[str, str] = {}
    for v in [x for x in values if "=" not in x]:
        out.update({e: v for e in model.ENVIRONMENTS})
    for v in values:
        env, eq, ctx = v.partition("=")
        if eq and env and ctx:
            out[env] = ctx
    return out


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="cplat platform doctor", description=__doc__)
    ap.add_argument("--repo", default=".")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--context", action="append", default=[], metavar="[ENV=]CTX",
                    help="the kube context an environment (or, without ENV=, every environment) runs on; operators are then checked there and fail when missing or a major older")
    ap.add_argument("--unattended", action="store_true",
                    help="only the five rows a dispatcher nobody watches needs (credentials, state directory, notification, budget)")
    ns = ap.parse_args(argv)
    if ns.unattended:
        import unattended
        found = unattended.rows(Path(ns.repo).resolve())
        if ns.json:
            print(json.dumps(found, indent=2))
        else:
            for c in found:
                print(f"{c['status']:<5} {c['name']}: {c['detail']}")
                if c["status"] != OK:
                    print(f"      fix: {c['fix']}")
        return 0 if all(c["status"] == OK for c in found) else 1
    contexts = parse_contexts(ns.context)
    results = run_checks(Path(ns.repo).resolve(), contexts) if contexts else run_checks(Path(ns.repo).resolve())
    if ns.json:
        print(json.dumps(results, indent=2))
    else:
        print("## Platform doctor\n")
        for c in results:
            print(f"  {ICON[c['status']]} {c['name']}: {c['detail']}")
            if c["fix"] and c["status"] != OK:
                print(f"      fix: {c['fix']}")
                if c.get("alt"):
                    print(f"      or: {c['alt']}")
        bad = sum(c["status"] == FAIL for c in results)
        warn = sum(c["status"] == WARN for c in results)
        print(f"\n{'All good.' if not bad and not warn else f'{bad} problem(s), {warn} warning(s).'}")
    return 1 if any(c["status"] == FAIL for c in results) else 0
