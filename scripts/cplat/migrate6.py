"""`/platform:update --migrate` on a 5.x system repo (spec 247, AC-247.7 to AC-247.9): its operators move to a cluster repo.

The migration holds no state file: every run reads where things stand (the cluster repo's cluster.yaml on main, its pull requests, the
system repo's branch and the cluster's `platform-operators` application) and does the next step.

1. Resolve the cluster repo (it lists the system, holds the migration pull request, is the only one of the organization, or is created).
2. Operator pull request: the cluster repo lists every operator `operators/` installed, and declares an owner-managed one external at
   the version installed on the cluster. Then stop: a person merges it and bootstraps the cluster repo.
3. Takeover: the cluster's `platform-operators` application is synced from the cluster repo (read through a kube context).
4. System pull request: `operators/`, every `environments.<env>.operators` key and the two answers go, the regular update runs, and the
   6.0 render must equal what the same (6.0) renderer makes of a copy of the system from before the migration with `operators: owner`
   in every environment, byte for byte. A file that differs from the system's own 5.x render only through newer templates is listed.
5. Registration pull request in the cluster repo.

`--no-github --cluster-dir <path>` is the local mode (the end-to-end test): a pull request is a branch of a local repo and "merged"
means that branch is an ancestor of `main`. It reads and writes no user settings.
"""
from __future__ import annotations

import json
import re
import shutil
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

import yaml
from ruamel.yaml.comments import CommentedMap, CommentedSeq
from ruamel.yaml.scalarstring import DoubleQuotedScalarString

import clusterops
import clusterrepo
import core
import gitops
import pr_rules
import settings
import update
from core import PLATFORM_ROOT, PlatformError, run
from uvscript import script_cmd

ENVS = clusterops.ENVS
SYSTEM_BRANCH = "chore/platform-migrate-6"
KINDS = ("operators", "bootstrap", "system", "register")
TOKEN_STEP = ("let the cluster repo's CI read the system repos: gh secret set SYSTEMS_TOKEN -R {slug} "
              "(a fine-grained token with Contents: read on the system repos)")
GONE = re.compile(r"^(property_operators|resource_metrics):.*\n", re.M)


def ops_branch(system: str) -> str:
    return f"cluster/migrate-{system}"


def reg_branch(system: str) -> str:
    return f"cluster/add-{system}"


# ---------------- the 6.0 renderer and the repo's inputs ----------------

def renderer():
    """The platform's own (6.0) system-repo renderer: the operators table, `operator_needs` and the LGTM pin."""
    import doctor
    return doctor._load_module("cplat_migrate6_render", PLATFORM_ROOT / "templates" / "system" / "scripts" / "render.py")


def table(mod) -> dict[str, dict]:
    """The operators table plus LGTM (not a chart: its row is the pinned image of the `lgtm` Deployment)."""
    tag = mod.lgtm_version()
    return {**mod.OPERATORS, "lgtm": {"chart": "lgtm", "chart_version": tag, "operator_version": tag, "selector": "app=lgtm"}}


def _tag(image: str) -> str:
    ref = image.split("@")[0]
    return ref.rsplit(":", 1)[-1].removeprefix("v") if ":" in ref.rsplit("/", 1)[-1] else ""


def installed_by_repo(repo: Path, mod) -> dict[str, str]:
    """operator -> the version `operators/` installs (chart version; for LGTM the image tag)."""
    out: dict[str, str] = {}
    apps = repo / "operators" / "apps"
    for f in sorted(apps.glob("*.yaml")) if apps.is_dir() else []:
        name = f.stem
        if name != "lgtm" and name not in mod.OPERATORS:
            raise PlatformError(f"cannot migrate: operators/apps/{f.name} is not an operator of this platform",
                                hint="remove it or move it to the cluster repo by hand, then run the migration again")
        if name == "lgtm":
            out[name] = _lgtm_tag(repo) or mod.lgtm_version()
            continue
        try:
            doc = yaml.safe_load(f.read_text())
            out[name] = str(doc["spec"]["source"]["targetRevision"])
        except (OSError, yaml.YAMLError, KeyError, TypeError):
            raise PlatformError(f"cannot migrate: operators/apps/{f.name} has no spec.source.targetRevision") from None
    return out


def _lgtm_image(repo: Path) -> str:
    try:
        doc = yaml.safe_load((repo / "operators" / "lgtm" / "deployment.yaml").read_text())
        return str(doc["spec"]["template"]["spec"]["containers"][0]["image"])
    except (OSError, yaml.YAMLError, KeyError, IndexError, TypeError):
        return ""


def _lgtm_tag(repo: Path) -> str:
    return _tag(_lgtm_image(repo))


def check_versions(repo: Path, installed: dict[str, str], mod) -> None:
    """A move to another version is not part of this migration (A12): the repo updates to the last 5.x release first."""
    for op, have in installed.items():
        if op == "lgtm":
            image = _lgtm_image(repo)
            if image and image != mod.LGTM_IMAGE:
                raise PlatformError(f"cannot migrate: operator lgtm would move from {have} to {mod.lgtm_version()}; "
                                    "update this repo to the last 5.x release first")
            continue
        want = mod.OPERATORS[op]["chart_version"]
        if have != want:
            raise PlatformError(f"cannot migrate: operator {op} would move from {have} to {want}; update this repo to the last 5.x release first")


def system_doc(repo: Path, system: str) -> dict:
    return yaml.safe_load((repo / "applications" / system / "system.yaml").read_text()) or {}


def owner_envs(repo: Path, system: str) -> list[str]:
    envs = system_doc(repo, system).get("environments")
    envs = envs if isinstance(envs, dict) else {}
    return [e for e in ENVS if isinstance(envs.get(e), dict) and envs[e].get("operators") == "owner"]


def owner_needs(repo: Path, system: str, mod, installed: dict[str, str]) -> dict[str, list[str]]:
    """operator -> the owner-managed environments that need it, for the operators `operators/` does not install: those are declared
    external (ADR-140)."""
    owned = owner_envs(repo, system)
    if not owned:
        return {}
    doc = system_doc(repo, system)
    for env in (doc.get("environments") or {}).values():
        if isinstance(env, dict):
            env.pop("operators", None)
    with tempfile.TemporaryDirectory() as td:
        d = Path(td) / system
        d.mkdir()
        for entry in (repo / "applications" / system).iterdir():     # external kustomize packages resolve against this directory
            if entry.name != "system.yaml":
                (d / entry.name).symlink_to(entry.resolve())
        (d / "system.yaml").write_text(yaml.safe_dump(doc, sort_keys=False))
        try:
            needs = mod.operator_needs(mod.load_system(d))
        except Exception as e:     # noqa: BLE001  (a render error of the system is the person's to fix first)
            raise PlatformError(f"cannot migrate: {str(e).splitlines()[0] if str(e) else type(e).__name__}") from None
    out: dict[str, list[str]] = {}
    for env in owned:
        for op in sorted(needs.get(env, ())):
            if op not in installed:
                out.setdefault(op, []).append(env)
    return dict(sorted(out.items()))


# ---------------- kube ----------------

def _kubectl(ctx: str | None, *args: str):
    try:
        return run(["kubectl", *(["--context", ctx] if ctx else []), *args], check=False, timeout=30)
    except PlatformError:      # kubectl missing or timed out: the cluster is not reached
        return None


def current_context() -> str | None:
    p = _kubectl(None, "config", "current-context")
    return (p.stdout or "").strip() or None if p is not None and p.returncode == 0 else None


def parse_contexts(values: list[str] | None) -> tuple[str | None, dict[str, str]]:
    default, per_env = None, {}
    for v in values or []:
        if "=" in v:
            env, ctx = (x.strip() for x in v.split("=", 1))
            if env not in ENVS or not ctx:
                raise PlatformError(f"--context {v}: expected [ENV=]CTX with ENV one of {', '.join(ENVS)}")
            per_env[env] = ctx
        elif v.strip():
            default = v.strip()
    return default, per_env


@dataclass
class Kube:
    default: str | None
    per_env: dict[str, str]
    repo: Path
    cluster: str
    local: bool

    def for_env(self, env: str) -> str | None:
        return self.per_env.get(env) or self._fallback()

    def for_cluster(self) -> str | None:
        distinct = sorted(set(self.per_env.values()))
        return self.default or (distinct[0] if len(distinct) == 1 else None) or self._fallback()

    def _fallback(self) -> str | None:
        if self.default:
            return self.default
        if not self.local:     # the local mode reads and writes no user settings
            try:
                known = settings.kube_contexts(self.repo).get(self.cluster)
            except PlatformError:
                known = None
            if known:
                return known
        return current_context()


def installed_version(ctx: str | None, op: str, row: dict) -> str | None:
    """The chart version of `op` on the cluster: the `helm.sh/chart` label of its Deployment, else its image tag when that is the pin's
    operator version (then the pin's chart version). None when it cannot be read."""
    p = _kubectl(ctx, "get", "deploy", "-A", "-l", row.get("selector") or f"app.kubernetes.io/name={row['chart']}", "-o", "json")
    if p is None or p.returncode != 0 or not (p.stdout or "").strip():
        return None
    try:
        items = json.loads(p.stdout).get("items") or []
    except (ValueError, AttributeError):
        return None
    for item in items:
        label = ((item.get("metadata") or {}).get("labels") or {}).get("helm.sh/chart")
        found = re.search(r"-v?(\d+\.\d+\.\d+)$", label or "")
        if found:
            return found.group(1)
        for c in (((item.get("spec") or {}).get("template") or {}).get("spec") or {}).get("containers") or []:
            if _tag(str(c.get("image", ""))) == row["operator_version"]:
                return row["chart_version"]
    return None


def read_externals(needs: dict[str, list[str]], kube: Kube, rows: dict[str, dict], strict: bool = True) -> dict[str, str]:
    """operator -> installed version for the owner-managed operators; `strict`: the first that cannot be read stops the migration."""
    out: dict[str, str] = {}
    for op, envs in needs.items():
        ctx = kube.for_env(envs[0])
        have = installed_version(ctx, op, rows[op]) if ctx else None
        if have is None:
            if strict:
                raise PlatformError(f"cannot migrate: the installed version of {op} (operators: owner in {', '.join(envs)}) cannot be read through "
                                    f"{ctx or 'no kube context'}; pass --context [ENV=]<ctx> for a context that reaches that cluster")
            have = "unknown"
        out[op] = have
    return out


def same_repo(url: str, slug: str) -> bool:
    return url.strip().rstrip("/").removesuffix(".git").lower().endswith("/" + slug.lower())


def prove_takeover(kube: Kube, slug: str) -> str:
    """The context answers and `argocd/platform-operators` is synced from the cluster repo; returns the context."""
    ctx = kube.for_cluster()
    reach = _kubectl(ctx, "version", "-o", "json", "--request-timeout=20s") if ctx else None
    if reach is None or reach.returncode != 0:
        raise PlatformError(f"no kube context reaches the cluster to prove the takeover (tried {ctx or 'none'}): "
                            "pass --context <ctx> from a machine that reaches it")
    p = _kubectl(ctx, "-n", "argocd", "get", "application", "platform-operators", "-o", "jsonpath={.spec.source.repoURL} {.status.sync.status}")
    url, _, sync = ((p.stdout or "").strip().partition(" ")) if p is not None and p.returncode == 0 else ("", "", "")
    if not (url and same_repo(url, slug) and sync.strip() == "Synced"):
        raise PlatformError(f"the cluster's platform-operators application is not synced from {slug} yet: in {slug} run "
                            f"KUBE_CONTEXT={ctx} REPO_TOKEN=<read-only token> devbox run bootstrap")
    return ctx


# ---------------- the cluster repo ----------------

@dataclass
class Cluster:
    slug: str
    why: str
    target: clusterops.Target | None      # None: the repo does not exist yet
    doc: dict | None
    name: str = ""
    create: bool = False

    def listed(self) -> set[str]:
        ops = (self.doc or {}).get("operators")
        out: set[str] = set()
        for o in ops if isinstance(ops, list) else []:
            out.update(o if isinstance(o, dict) else [o])
        return out


def one_system(repo: Path) -> str:
    names = clusterops.systems_of(repo)
    if len(names) > 1:
        raise PlatformError(f"cannot migrate: this repo holds several systems ({', '.join(names)}); give each its own repo first")
    if not names:
        raise PlatformError("cannot migrate: this repo has no applications/<system>/system.yaml")
    return names[0]


def system_slug(repo: Path, system: str) -> tuple[str, str]:
    """(org, owner/name) of the system repo."""
    found = core.origin_remote(repo)
    if found:
        return found[1].split("/", 1)[0], found[1]
    answers = gitops.answers(repo) or {}
    org = str(answers.get("github_org") or "")
    name = str(answers.get("project_name") or f"{system}-gitops")
    if not org:
        raise PlatformError("cannot migrate: the repo has no GitHub origin and no github_org answer, so no cluster repo can list it")
    return org, f"{org}/{name}"


def resolve_cluster(ns, repo: Path, system: str, org: str, slug: str) -> Cluster:
    branch = ops_branch(system)
    if ns.cluster_dir:
        cdir = Path(ns.cluster_dir).resolve()
        if not (cdir / "cluster.yaml").is_file():
            raise PlatformError(f"not a cluster repo: {cdir} has no cluster.yaml")
        doc = yaml.safe_load((cdir / "cluster.yaml").read_text())
        doc = doc if isinstance(doc, dict) else {}
        name = doc.get("cluster") if isinstance(doc.get("cluster"), str) else cdir.name
        target = clusterops.Target(f"{org}/{name}", cdir)
        if clusterops.lists(doc, slug):
            why = f"lists {system}"
        elif target.open_url(branch) or target.merged(branch):
            why = f"holds the migration PR of {system}"
        else:
            why = f"the only cluster repo of {org}"
        return Cluster(target.slug, why, target, doc, name)
    repos = clusterops.cluster_repos(org)
    docs = {c: clusterops.cluster_yaml(c) for c in repos}
    listing = [c for c in repos if clusterops.lists(docs[c], slug)]
    if len(listing) > 1:
        raise PlatformError(f"cannot choose a cluster repo: {', '.join(listing)} all list {system}; keep one of them")
    named = f"{org}/{ns.cluster}" if ns.cluster else None
    if listing:
        pick, why = listing[0], f"lists {system}"
    else:
        holders = [c for c in repos if clusterops.Target(c).open_url(branch) or clusterops.Target(c).merged(branch)]
        if holders:
            pick, why = holders[0], f"holds the migration PR of {system}"
        elif named and named in repos:
            pick, why = named, f"named with --cluster {ns.cluster}"
        elif named:
            return _to_create(org, ns.cluster, f"{org} has no cluster repo named {ns.cluster}: would create it")
        elif len(repos) == 1:
            pick, why = repos[0], f"the only cluster repo of {org}"
        elif not repos:
            import newapp
            return _to_create(org, newapp.default_cluster(org), f"{org} has no cluster repo: would create it")
        else:
            raise PlatformError(f"cannot choose a cluster repo: {org} has several ({', '.join(repos)}) and none lists {system}; pass --cluster <name>")
    return Cluster(pick, why, clusterops.Target(pick), docs.get(pick), pick.split("/", 1)[1])


def _to_create(org: str, name: str, why: str) -> Cluster:
    if not clusterrepo.NAME_RE.match(name):
        raise PlatformError(f"invalid cluster name '{name}'", hint=clusterrepo.NAME_HINT)
    return Cluster(f"{org}/{name}", why, None, None, name, create=True)


class _Created(clusterops.Target):
    """A cluster repo this run created: its working copy is the directory `clusterrepo.create` made."""

    def __init__(self, slug: str, workdir: Path):
        super().__init__(slug)
        self.workdir = workdir

    def work(self):
        import contextlib

        @contextlib.contextmanager
        def cm():
            yield self.workdir
        return cm()


def _add_operators(cdir: Path, installed: dict[str, str], external: dict[str, str]) -> str:
    """List the operators in cluster.yaml (comments kept): installed ones as names, owner-managed ones as `{external: "x.y.z"}`."""
    path = cdir / "cluster.yaml"
    original = path.read_text()
    y = gitops._yaml()
    data = y.load(original)
    listed = data.get("operators")
    if not isinstance(listed, CommentedSeq):
        listed = CommentedSeq(listed or [])
        data["operators"] = listed
    have = {k for e in listed for k in (e if isinstance(e, dict) else [e])}
    listed.extend(o for o in installed if o not in have)
    for op, version in external.items():
        if op not in have:
            inner = CommentedMap([("external", DoubleQuotedScalarString(version))])
            inner.fa.set_flow_style()
            listed.append(CommentedMap([(op, inner)]))
    listed.fa.set_block_style()
    path.write_text(clusterrepo._dump(y, data))
    return original


# ---------------- the system repo pull request ----------------

def _generated(root: Path) -> dict[str, bytes]:
    """applications/ and bootstrap/ of a work tree; each system.yaml is the input, not output."""
    out: dict[str, bytes] = {}
    for top in ("applications", "bootstrap"):
        for p in sorted((root / top).rglob("*")) if (root / top).is_dir() else []:
            rel = p.relative_to(root).as_posix()
            if p.is_file() and not rel.endswith("/system.yaml"):
                out[rel] = p.read_bytes()
    return out


def owner_render(repo: Path, system: str, scripts: Path | None = None) -> dict[str, bytes]:
    """The render of a copy of the system with `operators: owner` in every environment: by the repo's own (5.x) renderer, or, with
    `scripts`, by that `scripts/` directory (the updated repo's: the 6.0 renderer, the release being migrated to)."""
    with tempfile.TemporaryDirectory() as td:
        copy = Path(td) / "copy"
        shutil.copytree(repo, copy, ignore=shutil.ignore_patterns(".git", "operators"))
        if scripts is not None:
            shutil.rmtree(copy / "scripts", ignore_errors=True)
            shutil.copytree(scripts, copy / "scripts", ignore=shutil.ignore_patterns("__pycache__"))
        app = copy / "applications" / system
        y, data = gitops.load(app)
        envs = data.get("environments")
        if not isinstance(envs, CommentedMap):
            envs = CommentedMap()
            data["environments"] = envs
        for env in ENVS:
            if scripts is not None:      # 6.0: the cluster repo installs every operator, so the system is owner-managed without the key (it is gone)
                if isinstance(envs.get(env), CommentedMap):
                    envs[env].pop("operators", None)
                continue
            if not isinstance(envs.get(env), CommentedMap):
                envs[env] = CommentedMap()
            envs[env]["operators"] = "owner"
        gitops.save(app, y, data)
        if scripts is not None:
            answers = copy / ".copier-answers.yml"
            answers.write_text(GONE.sub("", answers.read_text()))
        res = run(script_cmd("scripts/render.py"), cwd=copy, check=False)
        if res.returncode != 0:
            lines = [ln for ln in (res.stderr or res.stdout or "").strip().splitlines() if ln.strip()]
            raise PlatformError("cannot migrate: the render with operators: owner fails: "
                                + re.sub(r"^ERROR:\s*", "", lines[-1] if lines else f"exit {res.returncode}"))
        return _generated(copy)


def strip_inputs(repo: Path, system: str) -> None:
    """Remove operators/, every environments.<env>.operators key and the two answers."""
    app = repo / "applications" / system
    y, data = gitops.load(app)
    for env in (data.get("environments") or {}).values():
        if isinstance(env, dict):
            env.pop("operators", None)
    gitops.save(app, y, data)
    shutil.rmtree(repo / "operators", ignore_errors=True)
    answers = repo / ".copier-answers.yml"
    answers.write_text(GONE.sub("", answers.read_text()))


def system_title(old: str | None, new: str) -> str:
    return f"chore: platform update {old or 'none'} → {new}: the cluster repo installs the operators"


def open_system_pr(ns, req: dict, repo: Path, system: str, cluster_slug: str) -> str:
    """The branch of the regular 6.0 update with the removals, the byte-identical proof, and its pull request (never merged)."""
    cur = run(["git", "symbolic-ref", "--short", "HEAD"], cwd=repo).stdout.strip()
    if cur not in ("main", "master"):
        raise PlatformError(f"cannot migrate: check out main first (this repo is on {cur})")
    if run(["git", "rev-parse", "--verify", "-q", f"refs/heads/{SYSTEM_BRANCH}"], cwd=repo, check=False).returncode == 0:
        raise PlatformError(f"cannot migrate: the branch {SYSTEM_BRANCH} exists but has no open pull request",
                            hint=f"delete it with git branch -D {SYSTEM_BRANCH} (or merge it), then run the migration again")
    before = _generated(repo)
    five_x = owner_render(repo, system)       # the system's own 5.x render with operators: owner: only to list what the templates changed since
    ignored = update._ignored(repo)
    snap_dir = tempfile.TemporaryDirectory()
    snap = Path(snap_dir.name) / "before"      # the system from before the migration: the 6.0 renderer renders it with operators: owner
    shutil.copytree(repo, snap, ignore=shutil.ignore_patterns(".git"))
    run(["git", "checkout", "-q", "-b", SYSTEM_BRANCH], cwd=repo)
    try:
        strip_inputs(repo, system)
        keep_bytecode, sys.dont_write_bytecode = sys.dont_write_bytecode, True      # the update imports the repo's renderer: no scripts/__pycache__ in the commit
        try:
            update.execute(req)
        finally:
            sys.dont_write_bytecode = keep_bytecode
        actual = _generated(repo)
        expected = owner_render(snap, system, scripts=repo / "scripts")       # the same renderer, on the copy from before the migration
        differ = sorted(n for n in {*expected, *actual} if expected.get(n) != actual.get(n))
        if differ:
            raise PlatformError("cannot migrate: the 6.0 render differs from the 5.x render: " + ", ".join(differ),
                                hint="nothing was changed; report it with /issue:report")
        drift = sorted(n for n in {*five_x, *expected} if five_x.get(n) != expected.get(n))      # newer templates, not the migration
        changed = [n for n in run(["git", "diff", "--name-only", cur, SYSTEM_BRANCH, "--", "applications/"], cwd=repo).stdout.split()
                   if not n.endswith("/system.yaml")]
        hook_jobs = [n for n in changed if before.get(n) != five_x.get(n)]      # owner mode renders these differently from install mode
        title = pr_rules.fit(system_title(req["old"], req["new"]))
        body = system_body(system, cluster_slug, hook_jobs, drift, req["old"])
        run(["git", *core.git_identity(repo), "commit", "--amend", "-q", "-s", "-m", f"{title}\n\n{body}"], cwd=repo)
        if ns.cluster_dir:
            url = f"{repo}@{SYSTEM_BRANCH}"
        else:
            run(["git", "push", "-q", "-u", "origin", SYSTEM_BRANCH], cwd=repo)
            out = run(["gh", "pr", "create", "--base", cur, "--title", title, "--body", body], cwd=repo).stdout.strip().splitlines()
            url = out[-1] if out else ""
    except BaseException:
        update.rollback(repo, cur, SYSTEM_BRANCH, True, ignored)
        raise
    finally:
        snap_dir.cleanup()
    run(["git", "checkout", "-q", cur], cwd=repo)
    return url


def system_body(system: str, cluster_slug: str, hook_jobs: list[str], drift: list[str] = (), old: str | None = None) -> str:
    lines = [f"Moves the operators of `{system}` to the cluster repo {cluster_slug}, which installs every operator from 6.0 (spec 247).", "",
             "Removes `operators/`, every `environments.<env>.operators` key and the `property_operators` and `resource_metrics` answers, then "
             "applies the regular platform update. `applications/` and `bootstrap/` render byte for byte as the same renderer renders a "
             "copy of the system from before the migration with `operators: owner` in every environment."]
    if hook_jobs:
        lines += ["", "The hook Jobs that waited for an operator installed in the same rollout are not rendered any more (the cluster repo "
                      "installs every operator before a system deploys); these files of `applications/` changed:", *[f"- {n}" for n in hook_jobs]]
    if drift:
        lines += ["", f"Template changes since {old or 'the 5.x release'} (not caused by the migration): these files differ from the system's "
                      "5.x render with `operators: owner` only because the templates changed:", *[f"- {n}" for n in drift]]
    return "\n".join(lines)


# ---------------- the run ----------------

@dataclass
class Run:
    lines: list[str] = field(default_factory=list)
    steps: dict[str, dict] = field(default_factory=lambda: {k: {"kind": k, "state": "skipped", "url": None} for k in KINDS})
    stopped: str | None = None

    def state(self, kind: str, state: str, url: str | None = None) -> None:
        self.steps[kind] = {"kind": kind, "state": state, "url": url}


def versions_text(installed: dict[str, str]) -> str:
    return ", ".join(f"{op} {v}" for op, v in installed.items())


def ops_title(system: str) -> str:
    return f"feat(cluster): take over the operators of {system}"


def bootstrap_line(ctx: str | None, slug: str, cluster: Cluster) -> str:
    return f"KUBE_CONTEXT={ctx or '<ctx>'} REPO_TOKEN=<read-only token> devbox run bootstrap in {slug}"


def migrate(ns, req: dict) -> tuple[Cluster, Run]:
    repo: Path = req["repo"]
    if ns.no_github and not ns.cluster_dir:
        raise PlatformError("--no-github needs --cluster-dir <path>: the cluster repo's working copy")
    mod = renderer()
    rows = table(mod)
    system = one_system(repo)
    org, slug = system_slug(repo, system)
    cluster = resolve_cluster(ns, repo, system, org, slug)
    default, per_env = parse_contexts(ns.context)
    local = bool(ns.cluster_dir)
    kube = Kube(default, per_env, repo, cluster.name, local)
    installed = installed_by_repo(repo, mod)
    needs = owner_needs(repo, system, mod, installed)
    listed = cluster.listed()
    missing = [op for op in installed if op not in listed]
    missing_ext = {op: envs for op, envs in needs.items() if op not in listed}
    is_listed = clusterops.lists(cluster.doc, slug)
    ops_needed = not is_listed and bool(missing or missing_ext)      # a cluster repo that lists the system provides its operators already (AC-247.9)
    root = (repo / "operators" / "root.yaml").is_file()
    out = Run()
    out.lines.append(f"cluster repo: {cluster.slug} ({cluster.why})")
    target = cluster.target

    if ns.dry_run:
        return cluster, _dry_run(out, ns, repo, system, slug, cluster, installed, missing, missing_ext, needs, kube, rows, root, is_listed, req)

    if ops_needed:
        if target is not None and (url := target.open_url(ops_branch(system))):
            raise PlatformError(f"waiting for {url} to be merged")
        check_versions(repo, installed, mod)
        return cluster, _first_run(out, repo, system, cluster, installed, missing, missing_ext, kube, rows)
    out.state("operators", "done" if target is not None else "skipped")
    if cluster.create:       # a system that installed no operator itself: the cluster repo is still new
        target = _create(cluster, org)
        out.lines.append(f"created the private cluster repo {cluster.slug} (topic {clusterops.TOPIC})")
        out.lines.append(TOKEN_STEP.format(slug=cluster.slug))
    assert target is not None

    system_repo = clusterops.Target(slug, repo if local else None)
    sys_url = system_repo.open_url(SYSTEM_BRANCH)
    if sys_url:      # the takeover was proved by the run that opened it
        out.state("system", "open", sys_url)
        out.state("bootstrap", "done" if root else "skipped")
        out.lines.append(f"the system repo pull request is open: {sys_url}")
    else:
        if root:
            ctx = prove_takeover(kube, cluster.slug)
            if not local:
                settings.record_kube_context(cluster.name, ctx)
            out.state("bootstrap", "done")
            out.lines.append(f"the takeover is proved through {ctx}: platform-operators is synced from {cluster.slug}")
        sys_url = open_system_pr(ns, req, repo, system, cluster.slug)
        out.state("system", "open", sys_url)
        out.lines.append(f"opened {sys_url}")
    if not is_listed:
        out.lines.extend(_register(out, target, system, slug, local))
    out.lines.append(f"merge the pull requests; the cluster repo's check passes once {slug}'s is merged")
    return cluster, out


def _create(cluster: Cluster, org: str) -> clusterops.Target:
    parent = Path(tempfile.mkdtemp(prefix="cplat-migrate-"))
    clusterrepo.create(org, cluster.name, [], {}, True, dir=str(parent))
    return _Created(cluster.slug, parent / cluster.name)


def _register(out: Run, target: clusterops.Target, system: str, slug: str, local: bool) -> list[str]:
    branch = reg_branch(system)
    url = target.open_url(branch)
    if url:
        out.state("register", "open", url)
        return [f"the registration pull request is open: {url}"]
    title = f"feat(cluster): install {system} from {slug}"
    body = f"Registers system `{system}` ({slug}) in cluster.yaml and renders its Argo CD application."
    with target.work() as cdir:
        if local:
            def change(d: Path) -> str:
                original = clusterrepo._edit(d, lambda s: s.__setitem__(system, clusterrepo._block(CommentedMap([("repo", slug)]))))
                clusterrepo._render(d, original)
                return original
            url = target.propose(cdir, branch, title, body, change)
        else:
            url = clusterrepo.register(cdir, slug, system, preflight=False, require_token=False)
    out.state("register", "open", url)
    return [f"opened {url}"]


def _first_run(out: Run, repo: Path, system: str, cluster: Cluster, installed: dict[str, str], missing: list[str],
               missing_ext: dict[str, list[str]], kube: Kube, rows: dict[str, dict]) -> Run:
    this = core.platform_version()
    target = cluster.target
    org = cluster.slug.split("/", 1)[0]
    if target is not None:
        with target.work() as cdir:
            on = core.read_stamp(cdir).get("platform")
            if on != this:
                raise PlatformError(f"cannot migrate: {cluster.slug} is on platform {on or 'none'}, this migration on {this}; "
                                    f"run /platform:update in {cluster.slug} first")
    external = read_externals(missing_ext, kube, rows)
    if cluster.create:
        target = _create(cluster, org)
        out.lines.append(f"created the private cluster repo {cluster.slug} (topic {clusterops.TOPIC})")
    assert target is not None
    shown = {op: v for op, v in installed.items() if op in missing}
    body = (f"{system}'s 5.x repo installs these operators itself; from 6.0 the cluster repo does (spec 247).\n\n"
            f"operators: {versions_text(shown) or 'none'}\nexternal (owner-managed, never taken over): {versions_text(external) or 'none'}")
    with target.work() as cdir:
        def change(d: Path) -> str:
            original = _add_operators(d, shown, external)
            clusterrepo._render(d, original)
            return original
        url = target.propose(cdir, ops_branch(system), ops_title(system), body, change)
    out.state("operators", "open", url)
    out.state("bootstrap", "todo")
    out.lines.append(f"opened {url}")
    out.lines.append(f"operators: {versions_text(shown) or 'none'}; external: {versions_text(external) or 'none'}")
    ctx = kube.for_cluster() if kube.default or kube.per_env else None
    out.lines.append(f"next: merge it, then in {cluster.slug} run {bootstrap_line(ctx, cluster.slug, cluster)}")
    if cluster.create:
        out.lines.append(TOKEN_STEP.format(slug=cluster.slug))
    out.lines.append(f"then run /platform:update --migrate in {repo.name} again")
    out.stopped = f"waiting for {url} to be merged and for the bootstrap"
    return out


def _dry_run(out: Run, ns, repo: Path, system: str, slug: str, cluster: Cluster, installed: dict[str, str], missing: list[str],
             missing_ext: dict[str, list[str]], needs: dict[str, list[str]], kube: Kube, rows: dict[str, dict], root: bool, is_listed: bool,
             req: dict) -> Run:
    out.lines.append("would open, in order:")
    ctx = kube.default
    ops_needed = not is_listed and bool(missing or missing_ext)
    if ops_needed:
        external = read_externals(missing_ext, kube, rows, strict=False) if missing_ext else {}
        shown = {op: v for op, v in installed.items() if op in missing}
        tail = f"operators: {versions_text(shown) or 'none'}" + (f"; external: {versions_text(external)}" if external else "")
        out.lines.append(f"  1. {cluster.slug}: {ops_title(system)} — {tail}")
        out.state("operators", "todo")
    if ops_needed or root:
        out.lines.append(f"  2. bootstrap (a person, after 1 is merged): {bootstrap_line(ctx, cluster.slug, cluster)}")
        out.state("bootstrap", "todo")
    out.lines.append(f"  3. {slug}: {system_title(req['old'], req['new'])}")
    out.state("system", "todo")
    if not is_listed:
        out.lines.append(f"  4. {cluster.slug}: feat(cluster): install {system} from {slug}")
        out.state("register", "todo")
    return out


def emit(ns, cluster: Cluster, out: Run) -> None:
    if ns.json:
        print(json.dumps({"cluster": cluster.slug, "why": cluster.why, "dry_run": ns.dry_run, "steps": [out.steps[k] for k in KINDS],
                          "stopped": out.stopped}, indent=2))
        return
    print("\n".join(out.lines))
    if out.stopped:
        print(f"stopped: {out.stopped}")


def main(argv: list[str]) -> int:
    ns = update.build_parser().parse_args(argv)
    req = update.resolve([a for a in argv if a != "--migrate"], allow6=True)
    cluster, out = migrate(ns, req)
    emit(ns, cluster, out)
    return 0
