"""`component add|set|remove`: edit the components of a system repo's system.yaml and render the manifests."""
from __future__ import annotations

import argparse
import base64
import contextlib
import io
import re
import shlex
from pathlib import Path

import yaml

import addon
import core
import gitops
import model
import systemrepo
from core import PlatformError, Report, run


def gh(args: list[str]) -> str:
    """`gh` wrapper (tests replace this)."""
    return run(["gh", *args]).stdout


RESOURCE_KEYS = ("requests.cpu", "requests.memory", "limits.cpu", "limits.memory")
QUANTITY = re.compile(r"^\d+(\.\d+)?(m|k|M|G|T|Ki|Mi|Gi|Ti)?$")


def parse_resources(items: list[str]) -> list[tuple[str, str]]:
    out = []
    for kv in items:
        k, _, v = kv.partition("=")
        if k not in RESOURCE_KEYS:
            raise PlatformError(f"--resources key '{k}' is not one of {', '.join(RESOURCE_KEYS)}", hint="--resources requests.cpu=100m")
        if not QUANTITY.match(v):
            raise PlatformError(f"--resources value '{v}' for {k} is not a quantity like 100m, 0.5 or 256Mi", hint="--resources requests.cpu=100m")
        out.append((k, v))
    return out


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="cplat component", description=__doc__)
    p.add_argument("action", choices=["add", "set", "remove"], help="set: change env, exposure, resource use or replicas of a component")
    p.add_argument("services", nargs="+", metavar="component", help="component repo names (org/name, or just name = <github_org>/name)")
    p.add_argument("--system", metavar="OWNER/REPO", help="the system repo to list the component in, from any directory (opens the pull request)")
    p.add_argument("--repo-dir", default=".", help="the system repo (default: current directory)")
    p.add_argument("--env", action="append", default=[], metavar="KEY=VALUE", help="env var for the service (single service only)")
    p.add_argument("--expose", nargs="?", const=True, default=None, metavar="HOST", help="publish through the Gateway (optional host label)")
    p.add_argument("--generate", action="append", default=[], metavar="SECRET=KEY,KEY", help="Secret whose values ESO generates randomly once per environment (single service only)")
    p.add_argument("--secret", action="append", default=[], metavar="SECRET=KEY,KEY", help="Secret read from the secret store (set the values with `cplat secret set`; single service only)")
    p.add_argument("--secret-ref", action="append", default=[], metavar="NAME", help="existing Secret in the namespace to expose as env vars, e.g. the one generated for another service (single service only)")
    p.add_argument("--uses", action="append", default=[], metavar="ADDON", help="resource or library the component needs (a database gives DATABASE_URL and PG*, a bucket S3_* and AWS_*, a cache REDIS_URL and REDIS_*); declare it first with `cplat resource add <name> --type database|bucket|cache`")
    p.add_argument("--provides", action="append", default=[], metavar="NAME[:TYPE]", help="API the component provides (TYPE: openapi, grpc, graphql, events; default openapi; single component only)")
    p.add_argument("--consumes", action="append", default=[], metavar="NAME", help="API the component consumes; somebody must provide it (single component only)")
    p.add_argument("--replicas", type=int)
    p.add_argument("--resources", action="append", default=[], metavar="KEY=VALUE", help="with set: container requests/limits, KEY one of requests.cpu, requests.memory, limits.cpu, limits.memory (repeatable)")
    p.add_argument("--instance", metavar="ENV", help="with set: change this instance only (with one of --replicas, --suspend, --resume)")
    p.add_argument("--schedule", metavar="CRON", help="run the component on this cron schedule as a CronJob (add or set; no port, probes or expose)")
    p.add_argument("--command", metavar="TEXT", help="with add --schedule: the container's arguments, split like a shell line")
    p.add_argument("--suspend", action="store_true", help="with set --instance: stop the schedule in this environment")
    p.add_argument("--resume", action="store_true", help="with set --instance: start the schedule again in this environment")
    p.add_argument("--port", type=int, help="override the port (default: the service's template answer, else the shape default)")
    p.add_argument("--from-k8s", action="store_true", help="seed port/probes/env/replicas/resources from the service's existing k8s/base/deployment.yaml (v1 → v2 migration)")
    p.add_argument("--type", help="component type when its repo has no .copier-answers.yml (service, website, library)")
    p.add_argument("--lang", help="component language when its repo has no .copier-answers.yml")
    p.add_argument("--pr", action="store_true", help="create branch, commit, push and open a pull request")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--json", action="store_true")
    return p


def repo_file(slug: str, path: str) -> str | None:
    try:
        raw = gh(["api", f"repos/{slug}/contents/{path}", "-q", ".content"])
    except (PlatformError, OSError):
        return None
    return base64.b64decode(raw).decode() if raw.strip() else None


def shape_of(answers_text: str | None, type_: str | None, lang: str | None) -> str:
    entries = core.registry.load()
    if type_ or lang:
        if not (type_ and lang):
            raise PlatformError("--type and --lang go together", hint="e.g. --type service --lang python")
        sid = model.shape_for(type_, lang, entries)
        if sid is None:
            raise PlatformError(f"no component of type {type_} and lang {lang}", hint="available: " + ", ".join(f"{t}/{l}" for t, l in model.TYPE_LANGS if model.shape_for(t, l, entries)))
        return sid
    if answers_text:
        src = (yaml.safe_load(answers_text) or {}).get("_src_path", "")
        for e in entries:
            if any(src.rstrip("/").endswith(s) for s in core.registry.copier_srcs(e)):
                return e["id"]
    raise PlatformError("cannot tell the service's shape", hint="the component repo needs a .copier-answers.yml from the platform template, or pass --type <type> --lang <lang>")


def seed_from_k8s(slug: str) -> dict:
    text = repo_file(slug, "k8s/base/deployment.yaml")
    if not text:
        raise PlatformError(f"{slug} has no k8s/base/deployment.yaml to import")
    dep = yaml.safe_load(text)
    spec = dep["spec"]["template"]["spec"]
    c = spec["containers"][0]
    out: dict = {}
    if c.get("ports"):
        out["port"] = c["ports"][0]["containerPort"]
    probes = {}
    for k, key in (("liveness", "livenessProbe"), ("readiness", "readinessProbe")):
        path = ((c.get(key) or {}).get("httpGet") or {}).get("path")
        if path:
            probes[k] = path
    if len(probes) == 2:
        out["probes"] = probes
    env = {e["name"]: str(e["value"]) for e in c.get("env", []) if "value" in e and e["name"] != "PORT"}
    if env:
        out["env"] = env
    if "replicas" in dep["spec"]:
        out["replicas"] = dep["spec"]["replicas"]
    if c.get("resources"):
        out["resources"] = c["resources"]
    return out


def parse_secret_args(items: list[str]) -> list[tuple[str, list[str]]]:
    out = []
    for item in items:
        name, _, keys = item.partition("=")
        ks = [k for k in keys.split(",") if k]
        if not name or not ks:
            raise PlatformError(f"expected SECRET=KEY[,KEY...], got '{item}'", hint="e.g. --generate todo-api-auth=DB_PASSWORD,JWT_KEY")
        out.append((name, ks))
    return out


def build_entry(name: str, slug: str, shape_entry: dict, port: int | None, registry_ns: str, ns: argparse.Namespace, seed: dict) -> dict:
    rt = shape_entry["runtime"]
    ctype, clang = model.type_lang(shape_entry["id"])
    entry = {
        "type": ctype, "lang": clang, "repo": slug, "image": f"{registry_ns}/{name}",
        "port": ns.port or seed.get("port") or port or rt["port"],
        "probes": seed.get("probes") or dict(rt["probes"]),
        "user": rt["user"],
        "metrics": rt["metrics"],
        "volumes": dict(rt.get("volumes") or {}),
        "env": {**(rt.get("env") or {}), **(seed.get("env") or {})},
        "secretRefs": [],
        "resources": seed.get("resources") or rt["resources"],
        "instances": {"dev": {}},
    }
    if ns.replicas or seed.get("replicas"):
        entry["replicas"] = ns.replicas or seed["replicas"]
    for kv in ns.env:
        k, _, v = kv.partition("=")
        if not k or not _:
            raise PlatformError(f"--env expects KEY=VALUE, got '{kv}'")
        entry["env"][k] = v
    secrets = [{"name": n, "generate": keys} for n, keys in parse_secret_args(ns.generate)] + \
              [{"name": n, "remote": {"keys": keys}} for n, keys in parse_secret_args(ns.secret)]
    if secrets:
        entry["secrets"] = secrets
    if ns.uses:
        entry["uses"] = list(dict.fromkeys(ns.uses))
    for ref in ns.secret_ref:
        if not re.match(r"^[a-z0-9]([-a-z0-9]*[a-z0-9])?$", ref) or len(ref) > 63:
            raise PlatformError(f"--secret-ref '{ref}' is not a valid Secret name", hint="lowercase letters, digits and '-', e.g. pm-backend-auth")
    entry["secretRefs"] = list(dict.fromkeys(ns.secret_ref))
    if ns.expose:
        entry["expose"] = {"host": name if ns.expose is True else ns.expose}
    if ns.schedule:
        for key in ("port", "probes", "metrics"):
            del entry[key]
        entry["schedule"] = ns.schedule
        if ns.command:
            entry["command"] = shlex.split(ns.command)
    return entry


API_TYPES = ("openapi", "grpc", "graphql", "events")


def parse_provides(items: list[str]) -> list[tuple[str, str]]:
    """`NAME[:TYPE]` items to (name, type); a type outside API_TYPES is refused before any edit."""
    out = []
    for item in items:
        name, _, kind = item.partition(":")
        kind = kind or "openapi"
        if not name or kind not in API_TYPES:
            raise PlatformError(f"--provides {name or item}:{kind}: type must be one of {', '.join(API_TYPES)}")
        out.append((name, kind))
    return out


def apply_apis(data, entry, provides: list[tuple[str, str]], consumes: list[str]) -> None:
    """Add the APIs to `apis:` and the names to the component's provides/consumes (no duplicates). Round-trip safe."""
    if provides and data.get("apis") is None:
        data["apis"] = {}
    for name, kind in provides:
        apis = data["apis"]
        have = apis.get(name)
        if have is None:
            apis[name] = {"type": kind}
        elif (have.get("type") or "openapi") != kind:
            raise PlatformError(f"apis.{name} is already of type {have.get('type') or 'openapi'}, not {kind}", hint="an API keeps its type; edit system.yaml by hand to change it")
    for key, names in (("provides", [n for n, _ in provides]), ("consumes", consumes)):
        if names:
            entry[key] = list(dict.fromkeys([*(entry.get(key) or []), *names]))


def restore_tree(repo: Path) -> None:
    """Undo an edit plus a failed render (the tree was clean when the command started)."""
    run(["git", "checkout", "-q", "--", "."], cwd=repo, check=False)
    run(["git", "clean", "-fdq", "--", "applications", "bootstrap"], cwd=repo, check=False)


def resolve_slug(arg: str, org: str) -> tuple[str, str]:
    slug = arg if "/" in arg else f"{org}/{arg}"
    return slug.split("/", 1)[1], slug


def check_remote(slug: str, type_: str | None = None, lang: str | None = None) -> str | None:
    """Verify repo + topic via gh (a library needs no topic); returns the service's answers file text."""
    try:
        info = yaml.safe_load(gh(["repo", "view", slug, "--json", "repositoryTopics"]) or "{}")  # JSON is valid YAML
    except PlatformError:
        raise PlatformError(f"repository {slug} not found or not readable", hint=f"check the name; create it with /component:new {slug.split('/')[1]} …") from None
    topics = [t["name"] for t in (info.get("repositoryTopics") or [])]
    answers = repo_file(slug, ".copier-answers.yml")
    try:
        library = not {e["id"]: e for e in core.registry.load()}[shape_of(answers, type_, lang)]["deployable"]
    except (PlatformError, KeyError):
        library = False
    if "deployable-service" not in topics and not library:
        raise PlatformError(f"{slug} does not have the topic deployable-service", hint=f"gh repo edit {slug} --add-topic deployable-service")
    return answers


NO_SLASH = "--system takes the system repo <owner>/<repo>, not a system name"


def _origin_is(repo: Path, slug: str) -> bool:
    """Whether `repo` is a clone whose origin is the GitHub repo `slug`."""
    if not repo.is_dir():
        return False
    url = run(["git", "remote", "get-url", "origin"], cwd=repo, check=False).stdout.strip().removesuffix(".git").lower()
    return url.endswith(("/" + slug.lower(), ":" + slug.lower()))


def add_remote(system_slug: str, names: list[str], flags: list[str] | None = None) -> str:
    """Open the pull request in `system_slug` that lists the components `names`, from any directory; returns its URL.
    `flags` (`--type T --lang L`) say what the new repos are, so no answers file has to be read from GitHub first."""
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        main(["add", *names, "--system", system_slug, *(flags or [])])
    found = re.search(r"https?://\S+/pull/\d+", out.getvalue())
    if not found:
        raise PlatformError("no pull request URL was reported")
    return found.group(0)


def main(argv: list[str]) -> int:
    ns = build_parser().parse_args(argv)
    if ns.system is None:
        return _run(ns, Path(ns.repo_dir).resolve())
    if "/" not in ns.system:
        raise PlatformError(NO_SLASH)
    slug, ns.system, ns.pr = ns.system, None, True
    here = Path(ns.repo_dir).resolve()
    if _origin_is(here, slug):
        return _run(ns, here)
    with systemrepo.clone(slug) as clone:
        return _run(ns, clone)


def _run(ns: argparse.Namespace, repo: Path) -> int:
    gitops.say_sync(repo, pr=ns.pr and not ns.dry_run)
    app_dir = gitops.find_app(repo, ns.system)
    ans = gitops.answers(repo)
    org = ans.get("github_org", "ika100")
    registry_ns = ans.get("docker_registry", f"ghcr.io/{org}")
    if ns.action == "set" and len(ns.services) != 1:
        raise PlatformError("component set changes exactly one component", hint="run it once per component")
    if ns.action == "set" and not (ns.env or ns.expose or ns.uses or ns.replicas or ns.resources or ns.provides or ns.consumes or ns.schedule or ns.suspend or ns.resume):
        raise PlatformError("nothing to change", hint="pass --env KEY=VALUE, --expose [HOST], --uses RESOURCE, --replicas N, --resources requests.cpu=100m, --provides NAME[:TYPE], --consumes NAME, --schedule CRON or --instance ENV --suspend|--resume")
    if ns.command and not ns.schedule:
        raise PlatformError("--command needs --schedule: it sets the arguments of a scheduled component", hint='component add <name> --schedule "0 3 * * *" --command "python -m report"')
    if ns.schedule and ns.action == "add":
        for flag, given in (("--expose", ns.expose), ("--port", ns.port), ("--replicas", ns.replicas), ("--provides", ns.provides)):
            if given:
                raise PlatformError(f"--schedule cannot be combined with {flag}: a scheduled component serves no HTTP", hint=f"drop {flag}, or add the component without --schedule")
    if ns.command and ns.action != "add":
        raise PlatformError("--command applies to component add only", hint="edit the command in system.yaml by hand")
    if (ns.suspend or ns.resume) and not ns.instance:
        raise PlatformError(f"--suspend and --resume change one instance: component set {ns.services[0]} --instance <env> --suspend")
    if (ns.provides or ns.consumes) and (len(ns.services) != 1 or ns.instance):
        raise PlatformError("--provides and --consumes apply to exactly one component and not to an --instance", hint="run it once per component")
    provides = parse_provides(ns.provides)
    resources = parse_resources(ns.resources)
    if resources and ns.action != "set":
        raise PlatformError("--resources applies to component set only", hint="cplat component set <name> --resources requests.cpu=100m")
    if ns.instance and ns.action != "set":
        raise PlatformError("--instance applies to component set only")
    if ns.instance and (ns.env or ns.expose or ns.uses or resources or ns.schedule or [bool(ns.replicas), ns.suspend, ns.resume].count(True) != 1):
        raise PlatformError("--instance takes exactly one of --replicas, --suspend and --resume", hint="component set <name> --instance ENV --replicas N, or --suspend, or --resume")
    if (ns.env or ns.generate or ns.secret or ns.uses or ns.secret_ref) and len(ns.services) != 1:
        raise PlatformError("--env, --generate, --secret, --secret-ref and --uses apply to exactly one component")
    if not ns.dry_run:
        gitops.require_clean(repo)
        if not (ns.schedule or ns.suspend or ns.resume):    # those flags get the render's own hint below (AC-258.6)
            addon.require_operator_renderer(repo)
    shapes = {e["id"]: e for e in core.registry.load()}

    y, data = gitops.load(app_dir)
    components = gitops.components_of(data)
    declared_apis = set(data.get("apis") or {}) | {n for n, _ in provides}
    for cname in ns.consumes:
        if cname not in declared_apis:
            raise PlatformError(f"--consumes {cname}: no component is the provider of this API", hint=f"declare it first with --provides {cname}[:TYPE] on the component that serves it")
    r = Report(title=f"component {ns.action}: {', '.join(ns.services)} ({app_dir.name})", show_plan=True)
    names: list[str] = []

    if ns.action == "add":
        new = []
        for arg in ns.services:
            name, slug = resolve_slug(arg, org)
            old = components.get(name)
            half = old is not None and old.get("type") != "library" and "port" not in old and "probes" not in old and "schedule" not in old     # a half-written entry: complete it in place
            if old is not None and not half:
                raise PlatformError(f"{name} is already in system.yaml", hint="edit its entry by hand, or remove it first")
            answers_text = check_remote(slug, ns.type, ns.lang)
            shape = shape_of(answers_text, ns.type, ns.lang)
            if not shapes[shape]["deployable"]:     # a library is listed with its type, language and repo (spec 248)
                ctype, clang = model.type_lang(shape)
                new.append((name, {"type": ctype, "lang": clang, "repo": slug}))
                names.append(name)
                r.will_do.append(f"add {name} ({ctype}/{clang}): a library, listed with its repo {slug}")
                continue
            port = (yaml.safe_load(answers_text) or {}).get("port") if answers_text else None
            seed = seed_from_k8s(slug) if ns.from_k8s else {}
            entry = build_entry(name, slug, shapes[shape], port, registry_ns, ns, seed)
            if half:  # keep the environments that already run (their overlays and image pins) as instance keys
                keys = list((old.get("instances") or {}).keys()) or [e for e in gitops.ENVS if (app_dir / "overlays" / e / name).is_dir()] or ["dev"]
                entry["instances"] = {k: {} for k in keys}
            new.append((name, entry))
            names.append(name)
            what = f"schedule \"{entry['schedule']}\"" if "schedule" in entry else f"port {entry['port']}"
            r.will_do.append(("complete " if half else "add ") + f"{name} ({entry['type']}/{entry['lang']}): {what}, image {entry['image']}, instances {list(entry['instances'])}" + (", exposed" if "expose" in entry else "") + "".join(f", provides {pn} ({pk})" for pn, pk in provides) + "".join(f", consumes {cn}" for cn in ns.consumes))
        if not ns.dry_run:
            for name, e in new:
                components[name] = e
                apply_apis(data, components[name], provides, ns.consumes)
            gitops.save(app_dir, y, data)
    elif ns.action == "set":
        prefix_notes: list[str] = []
        name, _ = resolve_slug(ns.services[0], org)
        if name not in components:
            raise PlatformError(f"{name} is not in system.yaml", hint="current: " + ", ".join(components) if components else "system.yaml has no components")
        entry = components[name]
        if ns.instance and ns.instance not in (entry.get("instances") or {}):
            raise PlatformError(f"{name} has no instance in {ns.instance}", hint="instances: " + ", ".join(entry.get("instances") or {}))
        if ns.replicas:
            fix = f"edit applications/{app_dir.name}/system.yaml, then run component set again"
            if ns.instance:
                inst_entry = (entry.get("instances") or {}).get(ns.instance) or {}
                if "scale" in inst_entry:
                    key = f"components.{name}.instances.{ns.instance}.scale"
                elif "replicas" in inst_entry or "scale" not in entry:
                    key = ""
                else:
                    key = f"components.{name}.scale"
                if key:
                    raise PlatformError(f"{name} is scaled in {ns.instance} ({key}): scale and replicas exclude each other; remove {key} from system.yaml first", hint=fix)
            elif "scale" in entry:
                key = f"components.{name}.scale"
                raise PlatformError(f"{name} is scaled ({key}): scale and replicas exclude each other; remove {key} from system.yaml first", hint=fix)
        changes = []
        for kv in ns.env:
            k, sep, v = kv.partition("=")
            if not k or not sep:
                raise PlatformError(f"--env expects KEY=VALUE, got '{kv}'")
            changes.append(f"env {k}={v}")
        if ns.expose:
            changes.append(f"expose at {name if ns.expose is True else ns.expose}")
        if ns.uses:
            changes.append("uses " + ", ".join(ns.uses))
        if ns.replicas:
            changes.append(f"replicas {ns.replicas}" + (f" in {ns.instance}" if ns.instance else ""))
        if ns.schedule:
            changes.append(f'schedule "{ns.schedule}"')
        if ns.suspend or ns.resume:
            changes.append(("suspend" if ns.suspend else "resume") + f" in {ns.instance}")
        changes += [f"resources {k}={v}" for k, v in resources]
        changes += [f"provides {pn} (api {pk})" for pn, pk in provides] + [f"consumes {cn}" for cn in ns.consumes]
        names.append(name)
        r.will_do.append(f"set {name}: " + "; ".join(changes))
        if ns.uses:
            declared = data.get("resources") or {}
            by_type: dict[str, int] = {}
            for u in dict.fromkeys([*(entry.get("uses") or []), *ns.uses]):
                t = (declared.get(u) or {}).get("type") if isinstance(declared.get(u), dict) else None
                if t:
                    by_type[t] = by_type.get(t, 0) + 1
            for t, n in by_type.items():
                if n >= 2:
                    first, gone = {"bucket": ("S3_ENDPOINT", "S3_*, AWS_*"), "cache": ("REDIS_URL", "REDIS_*")}.get(t, ("DATABASE_URL", "DATABASE_URL, PG*"))
                    prefix_notes.append(f"{name} now uses {n} {t} resources: their variables are prefixed (<NAME>_{first}, …) and {gone} are no longer injected")
        if not ns.dry_run:  # mutate the round-trip entry in place, so comments and order in system.yaml survive
            if ns.env:
                env = entry.setdefault("env", {})
                for kv in ns.env:
                    k, _, v = kv.partition("=")
                    env[k] = v
            if ns.expose:
                entry["expose"] = {"host": name if ns.expose is True else ns.expose}
            if ns.uses:
                entry["uses"] = list(dict.fromkeys([*(entry.get("uses") or []), *ns.uses]))
            for k, v in resources:
                a, _, b = k.partition(".")
                res = entry.get("resources")
                if not isinstance(res, dict):
                    res = entry["resources"] = {}
                if not isinstance(res.get(a), dict):
                    res[a] = {}
                res[a][b] = v
            apply_apis(data, entry, provides, ns.consumes)
            if ns.schedule:
                entry["schedule"] = ns.schedule
            if ns.suspend or ns.resume:
                inst = entry["instances"]
                if inst[ns.instance] is None:
                    inst[ns.instance] = {}
                if ns.suspend:
                    inst[ns.instance]["suspend"] = True
                else:
                    inst[ns.instance].pop("suspend", None)
            if ns.replicas and ns.instance:
                inst = entry["instances"]
                if inst[ns.instance] is None:
                    inst[ns.instance] = {}
                inst[ns.instance]["replicas"] = ns.replicas
            elif ns.replicas:
                entry["replicas"] = ns.replicas
            gitops.save(app_dir, y, data)
    else:
        for arg in ns.services:
            name, _ = resolve_slug(arg, org)
            if name not in components:
                raise PlatformError(f"{name} is not in system.yaml", hint="current: " + ", ".join(components) if components else "system.yaml has no components")
            names.append(name)
            r.will_do.append(f"remove {name}; Argo prunes its Applications and workloads after the PR merges (prune is on)")
        if not ns.dry_run:
            for name in names:
                del components[name]
            gitops.save(app_dir, y, data)

    r.will_do.append("regenerate ApplicationSets and manifests (render.py)")
    if ns.pr:
        r.will_do.append("[outward] open a pull request (branch component/…)")
    if ns.dry_run:
        if ns.action == "set":
            r.next_steps.extend(prefix_notes)
        r.emit(True, ns.json)
        return 0

    try:
        gitops.render(repo)
    except PlatformError as e:
        if provides or ns.consumes or ns.schedule or ns.suspend or ns.resume:
            restore_tree(repo)
        if re.search(r"unknown key '(schedule|command|suspend)'", str(e)):
            raise PlatformError(str(e), hint="the repo's render.py predates scheduled components: run /platform:update first") from None
        raise
    try:
        addon.require_operator_renderer(repo)
    except PlatformError:
        restore_tree(repo)     # a failure leaves no edits behind (#1679)
        raise
    changed = gitops.rendered_changes(repo)
    r.did.append(f"updated system.yaml and regenerated {len(changed)} file(s)")
    operator_lines = addon.report_operators(repo, r, ns.json)
    if ns.pr:
        title = f"feat(component): {ns.action} {' '.join(names)}"
        url = gitops.open_pr(repo, f"component/{ns.action}-{gitops.slug('-'.join(names))}", title, f"`/component:{ns.action} {' '.join(names)}`. Generated files regenerated by `devbox run render`.")
        r.did.append(f"opened {url}")
        r.next_steps.append("review and merge the PR; Argo syncs after the merge")
    else:
        r.next_steps.append("review the diff, run `devbox run validate`, then commit (or re-run with --pr)")
    if ns.action == "set":
        r.next_steps.extend(prefix_notes)
    if ns.action == "add":
        addon.register_step(repo, r)
        r.next_steps.append("adapt the entry if needed (env wiring such as API_URL, replicas, --expose); components start in dev only — `/instance:promote` adds staging/prod; `/resource:add <name> --type database` declares a database")
    r.undo.append("discard the working-tree changes under applications and bootstrap")
    r.data = {"components": names, "changed": changed}
    r.emit(False, ns.json)
    addon.print_operators(operator_lines)
    return 0
