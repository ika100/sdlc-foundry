#!/usr/bin/env python3
# /// script
# dependencies = ["pyyaml"]
# ///
"""Check the registered systems against this cluster repo (spec 125, `devbox run check`).

For every system in cluster.yaml it reads the system repo's `main` (GH_TOKEN, Contents: read), works out the operators the system
needs (`operator_needs`, spec 247) and fails, one line per gap, when cluster.yaml does not list them or when the system repo still
installs operators itself (operators/, environments.<env>.operators, a platform release below 6.0). A different platform release only warns.

Usage: check.py [--urls [<cluster>]]
  --urls   print `<system> <host>` for every hostname the systems expose (used by `cluster-up`); never fails on an unreadable repo.
           With <cluster>, only the hostnames of the environments that cluster runs (#1182).
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
import render  # noqa: E402  (the cluster renderer: cluster.yaml validation)
import system_render as sr  # noqa: E402  (a copy of the system repo renderer: system.yaml loading and the operator tables)


def read_yaml(path: Path) -> dict:
    try:
        doc = yaml.safe_load(path.read_text()) if path.is_file() else None
    except yaml.YAMLError:
        return {}
    return doc if isinstance(doc, dict) else {}


def release_of(root: Path) -> str | None:
    """`platform: x.y.z` of .platform-version, else the recorded `_commit` without a leading v (decision 6)."""
    value = read_yaml(root / ".platform-version").get("platform")
    if value is None:
        value = read_yaml(root / ".copier-answers.yml").get("_commit")
    return str(value).removeprefix("v") if value else None


def clone(repo: str, dest: Path) -> str | None:
    """None when `main` was cloned, else the first line of gh's error."""
    try:
        p = subprocess.run(["gh", "repo", "clone", repo, str(dest), "--", "--depth", "1", "--branch", "main"],
                           capture_output=True, text=True)
    except OSError as err:
        return str(err)
    if p.returncode == 0:
        return None
    return next((ln.strip() for ln in (p.stderr + p.stdout).splitlines() if ln.strip()), f"gh exited {p.returncode}")


def needs(system: dict, metrics_server: dict[str, bool] | None = None) -> dict[str, set[str]]:
    """environment -> the operators the system needs there: `operator_needs` (spec 247), with `metrics_server[env]` true when the
    cluster that runs the environment lists metrics-server."""
    flags = metrics_server or {}
    out: dict[str, set[str]] = {}
    for flag in (False, True):
        per_env = sr.operator_needs(system, flag)
        out |= {env: per_env[env] for env in sr.ENVS if bool(flags.get(env)) == flag}
    return out


def migrate_line(name: str, repo: str, root: Path, release: str | None) -> str | None:
    """The first reason, on the raw files of `main`, why the system repo still installs its own operators (AC-247.2); None when none."""
    line = f"{name} ({repo}): "
    fix = f"run /platform:update --migrate in {repo}"
    if (root / "operators").exists():
        return f"{line}still installs operators itself (operators/ on main): {fix}"
    apps = root / "applications"
    for f in sorted(apps.glob("*/system.yaml")) if apps.is_dir() else []:
        envs = read_yaml(f).get("environments")
        for env in sr.ENVS:
            if isinstance(envs, dict) and isinstance(envs.get(env), dict) and "operators" in envs[env]:
                return f"{line}still installs operators itself (environments.{env}.operators on main): {fix}"
    major = version_tuple(release_of(root))
    if major and major[0] < 6:
        return f"{line}on platform {release_of(root)}, below 6.0: {fix}"
    return None


def version_tuple(value: str | None) -> tuple[int, ...] | None:
    try:
        return tuple(int(p) for p in value.split(".")) if value else None
    except ValueError:
        return None


def older(theirs: str | None, mine: str | None) -> bool:
    """True when the system's release is unknown or older than the cluster repo's (design section 4, step 2)."""
    if theirs is None:
        return True
    a, b = version_tuple(theirs), version_tuple(mine)
    return a is not None and b is not None and a < b


def check_system(name: str, repo: str, root: Path, cluster_ops: list[str], release: str | None,
                 eff: dict | None = None) -> tuple[list[str], list[str], set[str], list[str]]:
    """(WARNING and ERROR lines in order, the ERROR lines among them, the operators needed, the clusters whose external store it reads).

    With `eff` (render.effective() of a repo that lists clusters) the operator need of an environment is checked against the cluster
    that runs it, and a system with `environments` gets the assignment checks of design section 4, step 2."""
    lines: list[str] = []
    errors: list[str] = []
    wanted: set[str] = set()
    clusters = eff["clusters"] if eff and len(eff["clusters"]) > 0 and eff["clusters"][0]["tree"] != "rendered" else []
    assigned: dict[str, str] | None = None     # env -> cluster, None for form 125 (the first cluster runs all three)
    for cl in clusters:
        for sysentry in cl["systems"]:
            if sysentry["name"] == name and sysentry["environments"] is not None:
                assigned = (assigned or {}) | {e: cl["name"] for e in sysentry["environments"]}
    on_cluster = {e: (assigned or {}).get(e) or clusters[0]["name"] for e in sr.ENVS} if clusters else {}
    ops_of = {cl["name"]: cl["operators"] + list(cl["external"]) for cl in clusters}
    all_clusters = eff["clusters"] if eff else []
    store_users: set[str] = set()     # clusters with an external store that an environment of this system reads

    def err(text: str) -> None:
        lines.append(f"ERROR: {text}")
        errors.append(text)

    apps = root / "applications"
    if not (apps / name / "system.yaml").is_file():
        err(f"{name}: {repo} has no applications/{name}/system.yaml on main")
    elif (migrate := migrate_line(name, repo, root, release)) is not None:
        err(migrate)
    else:
        loaded = []
        for d in sorted(p for p in apps.iterdir() if (p / "system.yaml").is_file()):
            try:
                loaded.append(sr.load_system(d))
                lines.extend(f"WARNING: {name}: {w}" for w in loaded[-1].get("warnings", []))
            except sr.RenderError as e:
                err(f"{name}: {repo} does not render with this cluster's platform release {release or 'unknown'}: {e}")
                loaded = []
                break
        for system in loaded:
            s = system["system"]
            per_env = needs(system, {e: "metrics-server" in (ops_of[on_cluster[e]] if clusters else cluster_ops) for e in sr.ENVS})
            for env in sr.ENVS:
                for op in sorted(per_env[env]):
                    wanted.add(op)
                    where = on_cluster[env] if clusters else (all_clusters[0]["name"] if all_clusters else None)
                    store = next((cl["store"] for cl in all_clusters if cl["name"] == where), None)
                    if op == "external-secrets" and store and store.get("external"):
                        store_users.add(where)
                    if clusters:
                        c = on_cluster[env]
                        if op not in ops_of[c]:
                            err(f"{s} ({env}): needs {op}, which cluster {c} does not install")
                    elif op not in cluster_ops:
                        err(f"{s} ({env}): needs {op}, which cluster.yaml does not list in operators")
                target = next((cl for cl in all_clusters if cl["name"] == (on_cluster[env] if clusters else all_clusters[0]["name"])), None) \
                    if all_clusters else None
                if target is not None:
                    compare_cluster(system, env, target, per_env[env], repo, err)
            if assigned is not None and s == name:
                assignment_errors(system, assigned, [cl["name"] for cl in clusters], name, repo, root, release, err)
    theirs = release_of(root)
    if theirs is None:
        lines.insert(0, f"WARNING: {name}: release unknown (no .platform-version or _commit on main of {repo}), "
                        f"this cluster repo on {release or 'unknown'}")
    elif theirs != release:
        lines.insert(0, f"WARNING: {name} is on platform {theirs}, this cluster repo on {release or 'unknown'}")
    return lines, errors, wanted, [cl["name"] for cl in all_clusters if cl["name"] in store_users]


def compare_cluster(system: dict, env: str, cl: dict, ops: set[str], repo: str, err) -> None:
    """Design section 4 (spec 249): the gateway and the secret store of an environment against those of the cluster that runs it."""
    s, cfg = system["system"], system["cfg"]
    exposed = any(not svc.get("external") and env in sr.envs_of(svc) and sr.httproute(s, svc, env, cfg) for svc in system["services"])
    gw = cfg.get("gateway") or sr.DEFAULT_GATEWAY
    want = cl.get("gateway")
    if exposed and want:
        theirs = (gw.get("namespace", "kube-system"), gw["name"])
        if theirs != (want["namespace"], want["name"]):
            err(f"{s} ({env}): gateway {theirs[0]}/{theirs[1]}, cluster {cl['name']} declares {want['namespace']}/{want['name']}; "
                f"set gateway: {{name: {want['name']}, namespace: {want['namespace']}}} in {repo}")
    store = cfg.get("secretStore") or sr.DEFAULT_STORE
    if "external-secrets" in ops and store.get("kind", "ClusterSecretStore") == "ClusterSecretStore" and cl.get("store") \
            and store["name"] != cl["store"]["name"]:
        err(f"{s} ({env}): secretStore {store['name']}, cluster {cl['name']} declares {cl['store']['name']}; "
            f"set secretStore: {{name: {cl['store']['name']}, kind: ClusterSecretStore}} in {repo}")


def assignment_errors(system: dict, assigned: dict[str, str], listed: list[str], name: str, repo: str, root: Path,
                      release: str | None, err) -> None:
    """Design section 4, step 2, in its order; the first case that applies ends the list."""
    s = system["system"]
    left_out = [e for e in sr.ENVS if e not in assigned]
    for env in left_out:
        err(f"{s} ({env}): {repo} declares {env}, which systems.{s}.environments in cluster.yaml leaves out; assign it to a cluster")
    if left_out:
        return
    own = system["cfg"].get("cluster") or {}
    theirs = release_of(root)
    if not own and older(theirs, release):
        used = [c for c in listed if c in assigned.values()]
        err(f"{s} runs on clusters {', '.join(used)}, but {repo} is on platform {theirs or 'unknown'}, older than this cluster repo "
            f"({release or 'unknown'}); run /platform:update in {repo} first")
        return
    wrong = [e for e in sr.ENVS if own.get(e) != assigned[e]]
    for env in wrong:
        err(f"{s} ({env}): cluster.yaml runs it on {assigned[env]}, but {repo} sets environments.{env}.cluster: {own.get(env) or 'nothing'}; "
            f"set it to {assigned[env]} in {repo}")
    if wrong:
        return
    for env in sr.ENVS:
        if not (root / "bootstrap" / "environments" / f"{s}-{env}.yaml").is_file():
            err(f"{s}: {repo} has no bootstrap/environments/{s}-{env}.yaml on main; run devbox run render in {repo} and merge it")


def load_kept(release: str):
    """The kept release's system_render module, None when it cannot be read."""
    import importlib.util
    path = ROOT / ".platform" / "releases" / release / "system_render.py"
    try:
        spec = importlib.util.spec_from_file_location(f"cluster_check_kept_{release.replace('.', '_')}", path)
        mod = importlib.util.module_from_spec(spec)
        keep, sys.dont_write_bytecode = sys.dont_write_bytecode, True
        try:
            spec.loader.exec_module(mod)
        finally:
            sys.dont_write_bytecode = keep
        return mod
    except Exception:  # noqa: BLE001  (any broken or missing kept file means "unreadable")
        return None


def load_table(release: str) -> dict | None:
    """OPERATORS of a kept release's renderer, None when it cannot be read."""
    mod = load_kept(release)
    table = getattr(mod, "OPERATORS", None)
    return table if isinstance(table, dict) else None


def kept_lgtm_pin(release: str) -> str:
    """Tag of LGTM_IMAGE in a kept release's renderer, `none` when it has none."""
    image = getattr(load_kept(release), "LGTM_IMAGE", None)
    return str(image).split("@")[0].rsplit(":", 1)[-1] if image else "none"


def version_lines(eff: dict) -> list[str]:
    """Each external operator's stated version against the pin of its cluster's release (design, Output lines)."""
    out: list[str] = []
    for cl in eff["clusters"]:
        if not cl["external"]:
            continue
        table = sr.OPERATORS if cl["release"] == eff["release"] else load_table(str(cl["release"]))
        if table is None:
            out.append(f"ERROR: cluster {cl['name']}: the versions table of platform {cl['release']} is unreadable "
                       f"(.platform/releases/{cl['release']}/system_render.py)")
            continue
        for op, stated in cl["external"].items():
            if op == "lgtm":
                pin = sr.lgtm_version() if cl["release"] == eff["release"] else kept_lgtm_pin(str(cl["release"]))
            else:
                pin = str((table.get(op) or {}).get("chart_version", "")).removeprefix("v") or "none"
            if stated == pin:
                continue
            text = f"cluster {cl['name']}: operator {op} runs {stated} outside this repo, the platform pins {pin}"
            same_minor = pin != "none" and stated.split(".")[:2] == pin.split(".")[:2]
            out.append(f"{'WARNING' if same_minor else 'ERROR'}: {text}")
    return out


def urls(name: str, root: Path, envs: set[str] | None = None) -> list[str]:
    hosts: list[str] = []
    for f in sorted((root / "applications").glob("*/overlays/*/*/httproute.yaml")):
        if envs is not None and f.parent.parent.name not in envs:
            continue
        names = (read_yaml(f).get("spec") or {}).get("hostnames") or []
        hosts += [str(h) for h in names if str(h) not in hosts]
    return [f"{name} {h}" for h in hosts]


def envs_on(eff: dict, cluster: str | None, system: str) -> set[str] | None:
    """The environments of `system` that `cluster` runs; None (no filter) without a cluster name."""
    if cluster is None:
        return None
    target = next((cl for cl in eff["clusters"] if cl["name"] == cluster), None)
    found = next((s for s in (target or {}).get("systems", []) if s["name"] == system), None)
    if found is None:
        return set()
    return set(sr.ENVS if found["environments"] is None else found["environments"])


def main() -> int:
    flags = sys.argv[1:]
    if not (flags in ([], ["--urls"]) or (len(flags) == 2 and flags[0] == "--urls")):
        print("usage: check.py [--urls [<cluster>]]", file=sys.stderr)
        return 2
    only = flags[1] if len(flags) == 2 else None
    try:
        c = render.validate(render.load(), render.answers().get("github_org") or "")
    except render.ClusterError as err:
        print(f"ERROR: cluster.yaml: {err}", file=sys.stderr)
        return 1
    try:
        eff = render.effective(c)
    except render.ClusterError as err:
        print(f"ERROR: {err.file}: {err}", file=sys.stderr)
        return 1
    problems = 0
    if not flags:
        for line in [f"EXCEPTION: {x}" for x in eff["external_lines"]] + [f"EXCEPTION: {x}" for cl in eff["clusters"] for x in cl["exceptions"]] + render.behind_lines(eff):
            print(line)
        extras = render.read_extras(c, eff)
        for problem in extras["problems"]:
            print(f"ERROR: {problem}")
        problems = len(extras["problems"])
        if not problems:
            for line in render.extras_lines(eff["clusters"], extras):
                print(line)
        for line in version_lines(eff):
            print(line)
            problems += line.startswith("ERROR:")
    if not c["systems"]:
        if problems:
            print(f"FAILED: {problems} problem(s)")
            return 1
        if not flags:
            print("OK: no systems registered")
        return 0
    release = release_of(ROOT)
    tmp = Path(tempfile.mkdtemp(prefix="cluster-check-"))
    oks: list[str] = []
    rejected = False
    try:
        for i, (name, repo) in enumerate(c["systems"].items()):
            dest = tmp / str(i)
            if not flags and os.environ.get("GITHUB_ACTIONS") == "true" and not os.environ.get("GH_TOKEN"):
                failure = "no token reached the check (GH_TOKEN is empty)"
            else:
                failure = clone(repo, dest)
            if flags:
                if failure:
                    print(f"WARNING: {name}: cannot read {repo}", file=sys.stderr)
                else:
                    for line in urls(name, dest, envs_on(eff, only, name)):
                        print(line)
                continue
            if failure:
                holder = f"{render.answers().get('github_org') or repo.split('/')[0]}/{os.environ.get('GITHUB_REPOSITORY', '').split('/')[-1] or 'cluster'}"
                print(f"ERROR: {name}: cannot read {repo} (main): {failure}; fix: gh secret set SYSTEMS_TOKEN -R {holder} "
                      f"with a fine-grained token that has Contents: read on the system repos")
                problems += 1
                if not rejected and os.environ.get("GITHUB_ACTIONS") == "true" and ("HTTP 401" in failure or "Bad credentials" in failure):
                    rejected = True   # spec 235: name the secret once per run
                    print("::error::SYSTEMS_TOKEN was rejected by GitHub (expired or invalid): renew it with gh secret set "
                          f"SYSTEMS_TOKEN -R {os.environ.get('GITHUB_REPOSITORY', '')}")
                continue
            lines, errors, wanted, stores = check_system(name, repo, dest, c["operators"] + list(c["external"]), release, eff)
            print("\n".join(lines)) if lines else None
            problems += len(errors)
            suffix = ""
            if stores:
                names = {cl["name"]: cl["store"]["name"] for cl in eff["clusters"] if cl["store"]}
                suffix = "; reads secrets from " + ", ".join(f"{names[n]} on {n} (outside this repo)" for n in stores)
            oks.append(f"OK: {name} {repo} needs: {', '.join(sorted(wanted)) or 'none'}{suffix}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    if flags:
        return 0
    if problems:
        print(f"FAILED: {problems} problem(s)")
        return 1
    print("\n".join(oks))
    return 0


if __name__ == "__main__":
    sys.exit(main())
