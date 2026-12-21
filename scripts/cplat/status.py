"""`system status`: one table for a system — per component and environment what is pinned, how CI is doing, and Argo's view."""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

import backupstate
import core
import gitops
import localport
import envcluster
import model
import runlist
from core import PlatformError, run


def sh(cmd: list[str]) -> str | None:
    """Run a command; None when the tool is missing or fails (status is best-effort and must never crash)."""
    try:
        p = run(cmd, check=False, timeout=30)
    except PlatformError:
        return None
    return p.stdout.strip() if p.returncode == 0 else None


def pinned_tag(app_dir: Path, env: str, name: str) -> str | None:
    return model.read_pin(app_dir, env, name)


def ci_state(slug: str) -> str:
    out = sh(["gh", "run", "list", "-R", slug, "--branch", "main", "--workflow", "ci", "--limit", "1", "--json", "status,conclusion", "-q", '.[0]|"\\(.status) \\(.conclusion)"'])
    if not out:
        return "?"
    status, _, concl = out.partition(" ")
    return "running" if status != "completed" else ("ok" if concl == "success" else concl or "?")


def platform_of(slug: str, latest: str) -> str:
    """Spec 083: the service repo's stamped platform version, marked when it is behind `latest`."""
    out = sh(["gh", "api", f"repos/{slug}/contents/.platform-version", "-H", "Accept: application/vnd.github.raw"])
    if out is None:
        return "none"
    m = re.search(r"^platform:\s*(\d+\.\d+\.\d+)", out, re.M)
    if not m:
        return "none"
    v = m.group(1)
    try:
        return f"{v} (behind)" if core.vtuple(v) < core.vtuple(latest) else v
    except ValueError:
        return v


def read_argo(context: str | None) -> dict[str, str] | None:
    """Argo application -> "sync/health"; None when the cluster cannot be read."""
    if not context:
        return {}
    out = sh(["kubectl", "--context", context, "-n", "argocd", "get", "applications", "-o", "json"])
    if not out:
        return None
    try:
        items = json.loads(out).get("items", [])
        return {i["metadata"]["name"]: f"{i['status'].get('sync', {}).get('status', '?')}/{i['status'].get('health', {}).get('status', '?')}" for i in items}
    except (ValueError, KeyError, AttributeError, TypeError):
        return None


def read_revisions(context: str | None) -> set[str] | None:
    """#1083: the Git revisions the Argo applications of a cluster have synced; None when unreadable."""
    if not context:
        return None
    out = sh(["kubectl", "--context", context, "-n", "argocd", "get", "applications", "-o", "json"])
    try:
        items = json.loads(out or "").get("items", [])
        return {r for i in items if (r := (i.get("status", {}).get("sync") or {}).get("revision"))}
    except (ValueError, AttributeError, TypeError):
        return None


def main_head(repo: Path) -> str | None:
    """#1083: the head of main on the gitops repo's origin (one read-only ask of GitHub), None when unreadable."""
    out = sh(["git", "-C", str(repo), "ls-remote", "origin", "refs/heads/main"])
    return out.split()[0] if out and out.split() else None


def revision_lines(repo: Path, contexts: list[str] | str | None) -> list[str]:
    """#1083: Argo's synced revision next to main's head, and a lag line when Argo has not picked up the latest merge."""
    ctxs = [contexts] if isinstance(contexts, str) else list(contexts or [])
    ctxs = sorted({c.split("=", 1)[-1] for c in ctxs})
    if not ctxs:
        return []
    head = main_head(repo)
    lines = ["", f"Argo revision (main head {head[:7] if head else 'unknown'}):"]
    for ctx in ctxs:
        revs = read_revisions(ctx)
        if revs is None:
            lines.append(f"  {ctx}: unknown (cannot read the Argo applications)")
            continue
        shown = ", ".join(sorted(r[:7] for r in revs)) or "none"
        lag = bool(head) and any(r != head for r in revs)
        lines.append(f"  {ctx}: synced {shown}" + ("  <- behind main" if lag else ""))
        if lag:
            lines.append(f"  Argo has not picked up the latest merge on {ctx} yet; `cplat system wait` asks for a hard refresh.")
    return lines


def argo_state(context: str | None) -> dict[str, str]:
    return read_argo(context) or {}


def pin_prs(repo: Path) -> dict[str, str]:
    """Spec 062: open pin/dev-<service>-<sha7> PRs in the gitops-app repo -> "#<n> sha-<sha7>" per service."""
    url = sh(["git", "-C", str(repo), "remote", "get-url", "origin"]) or ""
    found = core.parse_remote(url)             # any GitHub host, -R names it (#1358)
    if not found:
        return {}
    out = sh(["gh", "pr", "list", "-R", core.gh_repo(found[1], found[0]), "--state", "open", "--json", "number,headRefName", "--limit", "100"])
    found: dict[str, str] = {}
    for pr in json.loads(out) if out else []:
        m = re.match(r"pin/dev-(.+)-([0-9a-f]{7})$", pr.get("headRefName", ""))
        if m:
            found.setdefault(m.group(1), f"#{pr['number']} sha-{m.group(2)}")
    return found


def parse_contexts(values: list[str] | None, envs: list[str]) -> dict[str, str]:
    """`--context CTX` (all environments) and `--context ENV=CTX` (one environment) -> environment -> context."""
    out: dict[str, str] = {}
    plain = []
    for v in values or []:
        env, sep, ctx = v.partition("=")
        if sep and env in envs:
            out[env] = ctx
        else:
            plain.append(v)
    for v in plain:
        out.update({e: v for e in envs if e not in out})
    return out


def env_contexts(repo: Path, m: model.Model, contexts: list[str] | str | None) -> tuple[list[str], dict[str, str]]:
    """Spec 201 (AC-201.9): `--context` values plus `ENV=CTX` for each environment they do not cover, from its cluster's context;
    and environment -> cluster for those whose cluster cannot be told or reached. A system on one cluster adds nothing."""
    given = [contexts] if isinstance(contexts, str) else list(contexts or [])
    covered = parse_contexts(given, [e.name for e in m.environments])
    out, unreachable = list(given), {}
    for e in m.environments:
        if e.name in covered:
            continue
        try:
            ctx = envcluster.env_context(repo, m, e.name, None)
        except PlatformError:
            unreachable[e.name] = envcluster.cluster_of(m, e.name) or "?"
            continue
        if ctx:
            out.append(f"{e.name}={ctx}")
    return out, unreachable


def _smoke(repo: str, tag: str | None, env: str) -> dict | None:
    """The run-store smoke record of the pinned commit in `env` (dev or staging); None when there is none or it cannot be read."""
    import evidence
    import runs
    if env not in ("dev", "staging") or not tag or not runs.configured_repo():
        return None
    try:
        m = re.fullmatch(r"sha-([0-9a-f]{7,40})", tag)
        sha = m.group(1) if m else (evidence._release_commit(repo, tag)[1] or "")
        if not sha:
            return None
        dev, stg, _ = evidence._records(repo, {f"sha-{sha}", f"sha-{sha[:7]}"}, 30)
        return dev if env == "dev" else stg
    except Exception:  # noqa: BLE001  (status is best-effort)
        return None


def _alerts(repo: str | None) -> set[str]:
    """Environments with an open `alert` issue labelled `env:<env>` in the component repo."""
    if not repo:
        return set()
    try:
        rows = json.loads(sh(["gh", "issue", "list", "-R", repo, "--state", "open", "--label", "alert", "--json", "number,title,labels", "--limit", "50"]) or "[]")
    except ValueError:
        return set()
    return {n[4:] for r in rows if isinstance(r, dict) for n in (lb.get("name", "") for lb in r.get("labels") or []) if n.startswith("env:")}


def _green() -> set[str]:
    import evidence
    return evidence.GREEN


def cell_state(readable: bool, alert: bool, smoke: dict | None, argo: str | None) -> str:
    """unknown (Argo unreadable) > alert > NOT VERIFIED > verified > healthy > pinned."""
    if not readable:
        return "unknown"
    if alert:
        return "alert"
    outcome = (smoke or {}).get("outcome")
    if outcome:
        return "verified" if outcome in _green() else "NOT VERIFIED"
    return "healthy" if argo == "Synced/Healthy" else "pinned"


def _release_candidate(c, cell: dict, smoke: dict | None) -> dict | None:
    """Set when staging is verified and its commit is newer than the last release (AC-122.47)."""
    import evidence
    import releases
    if not c.repo or cell["state"] != "verified" or cell.get("release"):
        return None
    last = sh(["gh", "release", "view", "-R", c.repo, "--json", "tagName", "-q", ".tagName"])
    m = re.fullmatch(r"sha-([0-9a-f]{7,40})", cell["tag"] or "")
    commit = m.group(1) if m else evidence._release_commit(c.repo, cell["tag"] or "")[1]
    if not last or not commit:
        return None
    diff = releases.between(c.repo, last, commit)
    if not diff.get("commits"):
        return None
    return {"version": releases.next_version(last, diff.get("subjects") or []), "commits": diff["commits"], "specs": diff["specs"],
            "fixes": diff["fixes"], "digest": (smoke or {}).get("digest"), "subjects": diff.get("subjects") or []}


def load(repo: Path, app: str | None) -> tuple[Path, model.Model]:
    app_dir = gitops.find_app(repo, app)
    return app_dir, model.load_dir(app_dir)


def _replicas_of(namespace: str, component: str, context: str | None) -> int | None:
    """Spec 120: the Deployment's `.spec.replicas` in the instance's namespace; None without a context or when it cannot be read."""
    if not context:
        return None
    out = sh(["kubectl", "--context", context, "-n", namespace, "get", "deployments.apps", component, "-o", "jsonpath={.spec.replicas}"])
    try:
        return int(out) if out is not None and out.strip() != "" else None
    except ValueError:
        return None


def _job_of(namespace: str, component: str, context: str | None) -> dict:
    """Spec 258: the newest finished Job of a scheduled component (by startTime) -> {"last_run", "result"}; never raises."""
    unknown = {"last_run": None, "result": "unknown"}
    if not context:
        return unknown
    out = sh(["kubectl", "--context", context, "-n", namespace, "get", "jobs", "-l", f"app.kubernetes.io/name={component}", "-o", "json"])
    if out is None:
        return unknown
    try:
        items = json.loads(out).get("items", [])
        best: tuple[str, str] | None = None
        for item in items:
            st = item.get("status") or {}
            start = st.get("startTime")
            done = next((c["type"] for c in st.get("conditions") or [] if c.get("type") in ("Complete", "Failed") and c.get("status") == "True"), None)
            if start and done and (best is None or start > best[0]):
                best = (start, "succeeded" if done == "Complete" else "failed")
    except (ValueError, AttributeError, TypeError, KeyError):
        return unknown
    return {"last_run": best[0], "result": best[1]} if best else {"last_run": None, "result": "never ran"}


def _migration_of(namespace: str, job: str, context: str | None) -> dict:
    """Spec 259: the state of a component's migration Job -> {"job", "state"}; never raises. `--ignore-not-found` makes a
    missing Job an empty answer (none), which `sh` could not tell from an unreadable cluster otherwise."""
    out = {"job": job, "state": "unknown"}
    if not context:
        return out
    text = sh(["kubectl", "--context", context, "-n", namespace, "get", "job", job, "-o", "json", "--ignore-not-found"])
    if text is None:
        return out
    if not text.strip():
        return {**out, "state": "none"}
    try:
        conds = (json.loads(text).get("status") or {}).get("conditions") or []
        true = {c.get("type") for c in conds if isinstance(c, dict) and c.get("status") == "True"}
    except (ValueError, AttributeError, TypeError):
        return out
    return {**out, "state": "failed" if "Failed" in true else "succeeded" if "Complete" in true else "running"}


def _table_pins(repo: Path) -> object | None:
    """The repo's own scripts/render.py (its versions table); None when it is absent or cannot be loaded."""
    import importlib.util
    import sys
    path = repo / "scripts" / "render.py"
    if not path.is_file():
        return None
    keep, sys.dont_write_bytecode = sys.dont_write_bytecode, True
    try:
        spec = importlib.util.spec_from_file_location("render_repo_status", path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod if hasattr(mod, "table_pin") else None
    except Exception:  # noqa: BLE001  (status is best-effort)
        return None
    finally:
        sys.dont_write_bytecode = keep


def _is_held(renderer: object | None, typ: str, major: object, pinned: str | None) -> bool:
    """The pin differs from the repo's own table pin of the major."""
    if renderer is None or pinned is None:
        return False
    try:
        return pinned != renderer.table_pin(typ, major if typ != "bucket" else None)["pin"]
    except Exception:  # noqa: BLE001
        return False


def _version_cell(app_dir: Path, m: model.Model, ri: model.ResourceInstance, context: str | None, renderer: object | None) -> dict:
    import upgradeverify
    if ri.external:
        return {"version": None, "pinned": None, "held": False, "health": "external", "upgrade": None}
    health, upgrade = "unknown", None
    if context:
        active = None
        if ri.type == "database":
            try:
                active = backupstate.cluster_roles(m.system, ri.resource, backupstate.restore_state(app_dir, ri.environment, ri.resource))["active"]
            except backupstate.StateError:
                active = None
        health = upgradeverify.health_state(ri.type, m.system, ri.resource, ri.environment, context, active)
        try:
            data = upgradeverify.read_record(m.system, ri.resource, ri.environment, context)
        except upgradeverify.RecordError:
            data = None
        if data:
            upgrade = {k: data.get(k, "") for k in ("state", "major", "image", "at", "check")}
    return {"version": ri.version, "pinned": ri.pinned, "held": _is_held(renderer, ri.type, ri.version, ri.pinned),
            "health": health, "upgrade": upgrade}


def collect_all(repo: Path, app: str | None, contexts: list[str] | str | None,
                loaded: tuple[Path, model.Model] | None = None, unreachable: dict[str, str] | None = None) -> dict:
    """Everything `system status --json` reports except `backups`; `collect` is its 4-tuple view."""
    app_dir, m = loaded or load(repo, app)
    localport.use_repo(repo)
    envs = [e.name for e in m.environments]
    if isinstance(contexts, str):
        contexts = [contexts]
    by_env = parse_contexts(contexts, envs)
    cache: dict[str, dict[str, str] | None] = {}
    argo: dict[str, dict[str, str]] = {}
    unreadable: set[str] = set()
    unavailable = []
    unreachable = unreachable or {}
    for env, cluster in unreachable.items():
        unreadable.add(env)
        unavailable.append({"source": f"cluster:{env}", "error": f"unreachable: {cluster}"})
    for env, ctx in by_env.items():
        if ctx not in cache:
            cache[ctx] = read_argo(ctx)
        if cache[ctx] is None:
            unreadable.add(env)
            unavailable.append({"source": f"cluster:{env}", "error": f"cannot read ArgoCD applications from context {ctx}"})
        else:
            argo[env] = cache[ctx] or {}
    pins = pin_prs(repo)
    latest = core.platform_version()
    libs = [c for c in m.components if c.type == "library"]
    rows = []
    for c in m.components:
        if c.type == "library":
            continue
        ci = ci_state(c.repo) if c.repo else "?"
        plat = platform_of(c.repo, latest) if c.repo else "-"
        alerts = _alerts(c.repo)
        cells: dict[str, dict | None] = {}
        candidate = None
        for env in envs:
            inst = m.instance(c.name, env)
            if inst is None:
                cells[env] = None
                continue
            miss = "unknown" if env in unreadable else ("-" if env not in by_env else "missing")
            miss = f"unreachable: {unreachable[env]}" if env in unreachable else miss
            seen = argo.get(env, {}).get(inst.argo_application, miss)
            inst.observed.update(argo=seen, ci=ci)
            smoke = _smoke(c.repo or "", inst.tag, env)
            tag = _short(inst.tag)
            pin = inst.tag or ""
            cells[env] = {"tag": tag, "ci": ci, "argo": seen, "pin_pr": pins.get(c.name) if env == "dev" else None,
                          "version": tag, "state": cell_state(env not in unreadable, env in alerts, smoke, seen),
                          "digest": (smoke or {}).get("digest") or (pin if pin.startswith("sha256:") else None),
                          "release": pin if re.fullmatch(r"v?\d+\.\d+\.\d+", pin) else None}
            if inst.schedule:
                cells[env]["job"] = {"schedule": inst.schedule, **_job_of(inst.namespace, c.name, by_env.get(env)), "suspended": inst.suspended}
            elif inst.scale:
                cells[env]["scale"] = {"replicas": _replicas_of(inst.namespace, c.name, by_env.get(env)),
                                       "min": inst.scale["min"], "max": inst.scale["max"]}
            if c.migrate:
                cells[env]["migration"] = _migration_of(inst.namespace, model.migrate_job_name(c.name), by_env.get(env))
            if env == "staging":
                candidate = _release_candidate(c, cells[env], smoke)
        row = {"component": c.name, "type": c.type, "platform": plat, "cells": cells}
        if candidate:
            row["release_candidate"] = candidate
        rows.append(row)
    miss_of = lambda env: (f"unreachable: {unreachable[env]}" if env in unreachable  # noqa: E731
                           else "unknown" if env in unreadable else ("-" if env not in by_env else "missing"))
    def res_cell(env: str, app_name: str | None, external: bool = False) -> dict:
        seen = "external" if external else argo.get(env, {}).get(app_name or "", miss_of(env))
        return {"argo": seen}
    resources = []
    for r in m.resources:
        by = {ri.environment: ri for ri in m.resource_instances_of(r.name)}
        if by:
            resources.append({"resource": r.name, "cells": {
                env: (res_cell(env, by[env].argo_application, by[env].external) if env in by else None) for env in envs}})
    obs = {e.name: e for e in m.environments if e.observability and (m.instances_in(e.name) or e.observability.ui == "lgtm")}
    if obs:
        def obs_cell(e) -> dict:
            cell = res_cell(e.name, e.observability.argo_application)
            if e.observability.ui == "lgtm":
                cell["grafana_url"] = model.grafana_url(e.host, m.system)
            return cell
        resources.append({"resource": "observability", "cells": {env: (obs_cell(obs[env]) if env in obs else None) for env in envs}})
    versions = []
    renderer = _table_pins(repo)
    for r in m.resources:
        by = {ri.environment: ri for ri in m.resource_instances_of(r.name)}
        if by:
            versions.append({"resource": r.name, "type": r.type, "cells": {
                env: (_version_cell(app_dir, m, by[env], by_env.get(env), renderer) if env in by else None) for env in envs}})
    rules = [{"name": e.name, "promote": None if i == 0 else e.promotion, "policy": e.policy,
              **({"unreachable": unreachable[e.name]} if e.name in unreachable else {})} for i, e in enumerate(m.environments)]
    libraries = [{"component": lb.name, "used_by": [c.name for c in m.components if lb.name in c.uses or lb.name in c.libraries]} for lb in libs]
    return {"system": app_dir.name, "environments": envs, "environment_rules": rules, "rows": rows, "libraries": libraries,
            "resources": resources, "resource_versions": versions, "unavailable": unavailable,
            "unreachable": unreachable}


def collect(repo: Path, app: str | None, context: list[str] | str | None) -> tuple[str, list[str], list[dict], list[dict]]:
    """(system, environment names, component rows, resource rows); cells are None where there is no instance. The smoke
    evidence of every cell comes from one run store read."""
    with runlist.shared_reads():
        d = collect_all(repo, app, context)
    return d["system"], d["environments"], d["rows"], d["resources"]


def collect_backups(repo: Path, app: str | None, contexts: list[str] | str | None,
                    loaded: tuple[Path, model.Model] | None = None, unreachable: dict[str, str] | None = None) -> dict:
    """Spec 117: backup state of every database instance and environment. The cluster is read (through backupstate's kubectl seam)
    only when the system has a backup or a restore-state.yaml; otherwise every row is `off` and nothing is read."""
    app_dir, m = loaded or load(repo, app)
    by_env = parse_contexts([contexts] if isinstance(contexts, str) else contexts, [e.name for e in m.environments])
    dbs = [ri for ri in m.resource_instances if ri.type == "database"]
    states: dict[tuple[str, str], dict | None] = {}
    for ri in dbs:
        try:
            states[(ri.resource, ri.environment)] = backupstate.restore_state(app_dir, ri.environment, ri.resource)
        except backupstate.StateError:
            states[(ri.resource, ri.environment)] = None
    wanted = any(e.backup for e in m.environments) or any(ri.backup for ri in dbs if not ri.external) \
        or any(v is not None for v in states.values())
    out: dict = {"resource_instances": [], "environments": [], "_read": wanted, "_contexts": sorted(set(by_env.values()))}
    unreachable = unreachable or {}
    for ri in dbs:
        if ri.environment in unreachable:
            row = backupstate.database_state(m.system, ri.resource, ri.environment, None, backup=False, external=ri.external)
            if ri.backup and not ri.external:
                row["backup"].update({"state": "unknown", "error": f"unreachable: {unreachable[ri.environment]}"})
        elif wanted:
            row = backupstate.database_state(m.system, ri.resource, ri.environment, by_env.get(ri.environment), backup=bool(ri.backup),
                                             external=ri.external, state=states[(ri.resource, ri.environment)],
                                             schedule=(ri.backup or {}).get("schedule"))
        else:
            row = backupstate.database_state(m.system, ri.resource, ri.environment, None, backup=False, external=ri.external)
        out["resource_instances"].append(row)
    for e in m.environments:
        if e.name in unreachable:
            row = backupstate.environment_state(m.system, e.name, None, backup=False)
            if wanted and e.backup:
                row["backup"].update({"state": "unknown", "reason": f"unreachable: {unreachable[e.name]}"})
            out["environments"].append(row)
            continue
        out["environments"].append(backupstate.environment_state(m.system, e.name, by_env.get(e.name), backup=bool(wanted and e.backup)))
    return out


def public_backups(b: dict) -> dict:
    """The `backups` JSON: the contract fields only."""
    return {"resource_instances": [{"resource": r["resource"], "environment": r["environment"], "cluster": r["cluster"],
                                    "backup": r["backup"], "restored": r["restored"], "previous": r["previous"]}
                                   for r in b["resource_instances"]],
            "environments": b["environments"]}


def backup_lines(b: dict) -> list[str]:
    """The `Backups (...)` text section; [] when nothing has backup or a restore state."""
    if not b["_read"]:
        return []
    rows: list[tuple[str, str]] = []
    for r in b["resource_instances"]:
        label, x = f"{r['resource']}/{r['environment']}", r["backup"]
        st = x["state"]
        if st == "off":
            rows.append((label, "off"))
        elif st == "external":
            rows.append((label, "external (backed up by its provider)"))
        elif st == "unknown":
            rows.append((label, f"unknown ({x['error']})"))
        elif st == "pending" and x["archiving"] == "starting":     # #864: not a failure while the plugin comes up
            rows.append((label, f"last base backup {x['last_success'] or 'never'}  archiving waiting for the backup plugin to start"))
        elif st == "pending":
            rows.append((label, f"last base backup never (first backup pending)  archiving ok  restore points "
                                f"{x['earliest'] + ' … ' + (x['latest'] or x['earliest']) if x['earliest'] else 'none'}"))
        else:
            arch = {"ok": "archiving ok", "failing": f"archiving failing ({x['error']})" if x["error"] else "archiving failing"}.get(
                x["archiving"] or "", "archiving unknown")
            pts = f"{x['earliest']} … {x['latest'] or x['earliest']}" if x["earliest"] else "none"
            # #507: a failed (or overdue) base backup while archiving works was shown as a plain line; say it fails, and why
            failing = f"  backup failing ({x['error'] or 'the last base backup failed'})" if st == "failing" and x["archiving"] != "failing" else ""
            rows.append((label, f"last base backup {x['last_success'] or 'never'}  {arch}  restore points {pts}{failing}"))
        if r["restored"]:
            why = "" if r["restored"]["ready"] else f" (not ready: {r['restored_phase']})" if r.get("restored_phase") else " (not ready)"
            rows.append((label, f"restored {r['restored']['name']}{why}"))
        if r["previous"]:
            rows.append((label, f"previous {r['previous']['name']}"))
    for e in b["environments"]:
        x, label = e["backup"], f"environment {e['environment']}"
        if x["state"] == "off":
            rows.append((label, "off"))
        elif x["state"] == "unknown":
            rows.append((label, f"unknown ({x['reason']})"))
        else:
            tail = f"{x['state']} ({x['reason']})" if x["reason"] else x["state"]
            rows.append((label, f"last backup {x['last_success'] or 'never'}  {tail}  {x['kept']} kept"))
    # The column follows the database labels (design.md's example); a longer `environment <env>` label keeps two spaces.
    db_labels = [label for label, _ in rows if not label.startswith("environment ")] or [label for label, _ in rows]
    w = max(map(len, db_labels)) + 2 if rows else 0
    shown = ", ".join(b["_contexts"]) or backupstate_current() or "the current kube context"
    return ["", f"Backups (read from the cluster {shown} now):", *(f"  {label.ljust(w - 2)}  {text}" for label, text in rows)]


def backupstate_current() -> str | None:
    return sh(["kubectl", "config", "current-context"])


def _short(tag: str | None) -> str:
    m = re.fullmatch(r"sha-([0-9a-f]{40})", tag or "")
    return f"sha-{m.group(1)[:7]}" if m else (tag or "?")


def _cell(c: dict | None) -> str:
    if c is None:
        return "-"
    if "tag" not in c:
        if "grafana_url" in c:
            return f"argo {c['argo']}  Grafana {c['grafana_url'] or model.GRAFANA_ELSEWHERE}"
        return f"argo {c['argo']}"
    out = f"{c['state'] + ' ' if c.get('state') else ''}{c['tag']} ci {c['ci']} argo {c['argo']}"
    out += f"  pin PR {c['pin_pr']}" if c.get("pin_pr") else ""
    if c.get("job"):
        j = c["job"]
        out += {"unknown": "  last run unknown", "never ran": "  never ran"}.get(j["result"], f"  last run {j['last_run']} {j['result']}")
        out += "  suspended" if j.get("suspended") else ""
    if c.get("scale"):
        sc = c["scale"]
        out += f"  replicas {'?' if sc['replicas'] is None else sc['replicas']} ({sc['min']}\u2013{sc['max']})"
    if (c.get("migration") or {}).get("state") == "failed":
        out += f"  migration failed ({c['migration']['job']})"
    return out


def _grid(header: list[str], body: list[list[str]]) -> list[str]:
    w = [max(len(h), *(len(r[i]) for r in body)) if body else len(h) for i, h in enumerate(header)]
    fmt = lambda r: "  " + "  ".join(v.ljust(w[i]) for i, v in enumerate(r)).rstrip()  # noqa: E731
    return [fmt(header), fmt(["-" * x for x in w]), *map(fmt, body)]


def _tag_version(ref: str | None) -> str | None:
    m = re.search(r":(\d+(?:\.\d+)*)[^:/@]*(?:@|$)", ref or "")
    return m.group(1) if m else None


def _version_text(c: dict | None) -> str:
    if c is None:
        return "-"
    if c["health"] == "external":
        return "external"
    shown = _tag_version(c["pinned"])
    out = f"{c['version']} " if c["version"] is not None else ""
    out += f"({shown}) " if shown else ""
    out += c["health"]
    up = c.get("upgrade")
    if up and up.get("state") == "verified" and up.get("image") == c["pinned"]:
        out += "  upgraded"
    elif up and up.get("state") == "failed":
        out += f"  upgrade failed ({up['check']})" if up.get("check") else "  upgrade failed"
    return out + ("  held" if c["held"] else "")


def version_lines(versions: list[dict], envs: list[str], context: object) -> list[str]:
    """The `Resource versions (...)` text section; [] when no resource has an instance."""
    if not versions:
        return []
    ctxs = [context] if isinstance(context, str) else list(context or [])
    shown = ", ".join(sorted({c.partition("=")[2] or c for c in ctxs}))
    head = f"Resource versions (read from the cluster {shown} now):" if shown else "Resource versions (no cluster context given, so health is unknown):"
    body = [["resource", *envs], *([v["resource"], *(_version_text(v["cells"].get(e)) for e in envs)] for v in versions)]
    w = [max(len(r[i]) for r in body) for i in range(len(envs) + 1)]
    return ["", head, *("  " + "  ".join(x.ljust(w[i]) for i, x in enumerate(r)).rstrip() for r in body)]


def render_table(app: str, envs: list[str], rows: list[dict], resources: list[dict], stamp: dict, context: object,
                 backups: dict | None = None, versions: list[dict] | None = None, repo: Path | None = None) -> str:
    lines = [f"## {app} (system) — platform {core.platform_version()} available, repo stamped {stamp.get('platform', 'none')}", ""]
    if rows:
        lines += _grid(["component", *envs, "platform"], [[r["component"], *(_cell(r["cells"].get(e)) for e in envs), r["platform"]] for r in rows])
    else:
        lines.append("  (no components yet — /component:add <component>)")
    if resources:
        lines += [""] + _grid(["resource", *envs], [[r["resource"], *(_cell(r["cells"].get(e)) for e in envs)] for r in resources])
    lines += version_lines(versions or [], envs, context)
    if backups:
        lines += backup_lines(backups)
    if repo is not None:
        lines += revision_lines(repo, context)
    if not context:
        lines += ["", "Argo column empty? pass --context <kube-context> (e.g. k3d-" + app + "-local)."]
    return "\n".join(lines)


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="cplat system status", description=__doc__)
    ap.add_argument("--repo-dir", default=".")
    ap.add_argument("--system")
    ap.add_argument("--context", action="append", help="kube context to read ArgoCD applications from; ENV=CTX per environment (repeatable)")
    ap.add_argument("--json", action="store_true")
    ns = ap.parse_args(argv)
    repo = Path(ns.repo_dir).resolve()
    loaded = load(repo, ns.system)
    contexts, unreachable = env_contexts(repo, loaded[1], ns.context)
    contexts = contexts or ns.context
    d = collect_all(repo, ns.system, contexts, loaded, unreachable)
    backups = collect_backups(repo, ns.system, contexts, loaded, unreachable)
    if ns.json:
        print(json.dumps({**d, "backups": public_backups(backups)}, indent=2))
    else:
        print(render_table(d["system"], d["environments"], d["rows"], d["resources"], core.read_stamp(repo), contexts, backups, d["resource_versions"], repo))
    return 1 if unreachable else 0
