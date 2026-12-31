"""Cluster repos from a system's side (spec 247): which cluster repo lists a system, which operators it provides per environment,
which operators a system needs and the cluster repo lacks, and the pull request that adds them.

Every GitHub access of the 6.0 flows (system commands, /system:ship, /system:new, the migration) goes through here. A `Target` is
either GitHub or a local cluster repo (`--no-github --cluster-dir`, the end-to-end test): a pull request there is a commit on a
named branch, and "merged" means that branch is an ancestor of `main`.
"""
from __future__ import annotations

import base64
import contextlib
import json
import shutil
import tempfile
from collections.abc import Callable, Iterator
from pathlib import Path

import yaml

import clusterrepo
import core
import ghaccess
import model
import pr_rules
from core import PlatformError, run

TOPIC = "cluster-gitops"
ENVS = model.ENVIRONMENTS
BRANCH_PREFIX = "cluster/operators-"


# ---------------- discovery ----------------

def _login(slug: str):
    """The full login for a call to the cluster repo `slug` (no-op for a repo of the session or an unlimited session)."""
    return ghaccess.full_login_for(slug, f"open a pull request in the cluster repo {slug}")


def cluster_repos(org: str) -> list[str]:
    """The cluster repos (`owner/name`) of an organization: the repos with the topic `cluster-gitops`."""
    with _login(org):
        res = run(["gh", "repo", "list", org, "--topic", TOPIC, "--json", "nameWithOwner", "--limit", "1000"], check=False)
    if res.returncode != 0:
        raise PlatformError(f"cannot list the cluster repos of {org}: {_first_line(res)}", hint="check gh auth status and the organization name")
    try:
        found = json.loads(res.stdout or "[]")
    except ValueError:
        raise PlatformError(f"cannot list the cluster repos of {org}: unexpected answer from gh") from None
    return sorted(e["nameWithOwner"] for e in found if isinstance(e, dict) and e.get("nameWithOwner"))


def _first_line(res) -> str:
    lines = (res.stderr or res.stdout or "").strip().splitlines()
    return lines[0] if lines else f"gh exited {res.returncode}"


def cluster_yaml(cluster: str) -> dict | None:
    """cluster.yaml on the main branch of a cluster repo, or None when it cannot be read (best effort)."""
    with _login(cluster):
        res = run(["gh", "api", f"repos/{cluster}/contents/cluster.yaml?ref=main"], check=False)
    if res.returncode != 0:
        return None
    try:
        doc = yaml.safe_load(base64.b64decode(json.loads(res.stdout)["content"]).decode())
    except (ValueError, KeyError, TypeError, yaml.YAMLError):
        return None
    return doc if isinstance(doc, dict) else None


def lists(doc: dict | None, slug: str) -> bool:
    systems = (doc or {}).get("systems")
    return isinstance(systems, dict) and any(isinstance(e, dict) and e.get("repo") == slug for e in systems.values())


def listing(org: str, slug: str) -> list[str]:
    """The cluster repos of `org` whose cluster.yaml on main lists the system repo `slug`."""
    return [c for c in cluster_repos(org) if lists(cluster_yaml(c), slug)]


def clone(slug: str, dest: Path) -> Path:
    with _login(slug):
        res = run(["gh", "repo", "clone", slug, str(dest)], check=False)
    if res.returncode != 0:
        raise PlatformError(f"cannot clone {slug}: {_first_line(res)}", hint="check that your gh login can read it")
    return dest


@contextlib.contextmanager
def checkout(slug: str) -> Iterator[Path]:
    tmp = Path(tempfile.mkdtemp(prefix="cplat-cluster-"))
    try:
        yield clone(slug, tmp / "cluster")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# ---------------- what is provided, what is needed ----------------

def _module(name: str, path: Path):
    import doctor    # late: doctor reads this module too
    return doctor._load_module(name, path)


def provided(cluster_dir: Path, slug: str) -> dict[str, set[str]]:
    """env -> operators the cluster repo gives the system whose repo is `slug` (installed or declared external); {} for an unlisted system."""
    eff = _module("cplat_clusterops_cluster_render", Path(cluster_dir) / "scripts" / "render.py").effective()
    out: dict[str, set[str]] = {}
    for c in eff["clusters"]:
        for s in c["systems"]:
            if s["repo"] != slug:
                continue
            for env in (ENVS if s["environments"] is None else s["environments"]):
                out.setdefault(env, set()).update(c["operators"], c["external"])
    return out


def systems_of(repo: Path) -> list[str]:
    return sorted(p.parent.name for p in (Path(repo) / "applications").glob("*/system.yaml"))


def needs(repo: Path, system: str | None = None, metrics_server: bool = False) -> dict[str, set[str]]:
    """env -> operators the system repo's environments need (`operator_needs` of its own renderer); every system of the repo
    unless `system` names one."""
    repo = Path(repo)
    mod = _module("cplat_clusterops_system_render", repo / "scripts" / "render.py")
    if not hasattr(mod, "operator_needs"):    # a 5.x renderer (#1758): refuse with the way forward, no traceback
        raise PlatformError("this system repo's renderer is older than 6.0 (it has no operator_needs)",
                            hint="/platform:update --migrate (merge its PR), or run with CPLAT_REF=<the repo's platform version>")
    out: dict[str, set[str]] = {env: set() for env in ENVS}
    for name in ([system] if system else systems_of(repo)):
        got = mod.operator_needs(mod.load_system(repo / "applications" / name), metrics_server)
        for env, ops in got.items():
            out.setdefault(env, set()).update(ops)
    return out


def missing(repo: Path, cluster_dir: Path, system: str, metrics_server: bool = False, slug: str | None = None) -> dict[str, set[str]]:
    """env -> operators `system` needs that the cluster repo in `cluster_dir` does not provide (only environments with a gap)."""
    have = provided(cluster_dir, slug or repo_slug(repo))
    gap = {env: ops - have.get(env, set()) for env, ops in needs(repo, system, metrics_server).items()}
    return {env: ops for env, ops in gap.items() if ops}


def repo_slug(repo: Path) -> str:
    import appship_state
    found = appship_state.slug(Path(repo))
    if not found or "/" not in found:
        raise PlatformError(f"{repo} has no GitHub origin, so no cluster repo can list it", hint="git remote add origin https://github.com/<owner>/<repo>.git")
    return found


# ---------------- targets: GitHub or a local cluster repo ----------------

class Target:
    """A cluster repo to change: `Target("acme/home")` on GitHub, `Target("acme/home", cluster_dir=path)` for the local mode."""

    def __init__(self, slug: str, cluster_dir: Path | None = None):
        self.slug = slug
        self.dir = Path(cluster_dir) if cluster_dir else None

    @property
    def local(self) -> bool:
        return self.dir is not None

    def open_url(self, branch: str) -> str | None:
        """The pull request open on `branch` (local: the branch exists and is not merged), else None."""
        if self.local:
            return f"{self.dir}@{branch}" if self._branch_exists(branch) and not self.merged(branch) else None
        with _login(self.slug):
            res = run(["gh", "pr", "list", "-R", self.slug, "--head", branch, "--state", "open", "--json", "url", "--jq", ".[].url"], check=False)
        urls = [ln.strip() for ln in (res.stdout or "").splitlines() if ln.strip()] if res.returncode == 0 else []
        return urls[0] if urls else None

    def merged(self, branch: str) -> bool:
        if self.local:
            return self._branch_exists(branch) and run(["git", "merge-base", "--is-ancestor", branch, "main"], cwd=self.dir, check=False).returncode == 0
        with _login(self.slug):
            res = run(["gh", "pr", "list", "-R", self.slug, "--head", branch, "--state", "merged", "--json", "url", "--jq", ".[].url"], check=False)
        return res.returncode == 0 and bool((res.stdout or "").strip())

    def _branch_exists(self, branch: str) -> bool:
        return run(["git", "rev-parse", "--verify", "-q", f"refs/heads/{branch}"], cwd=self.dir, check=False).returncode == 0

    @contextlib.contextmanager
    def work(self) -> Iterator[Path]:
        """A working copy of the cluster repo on main: a clone, or the local directory itself."""
        if self.local:
            yield self.dir
        else:
            with checkout(self.slug) as d:
                yield d

    def propose(self, repo: Path, branch: str, title: str, body: str, change: Callable[[Path], object]) -> str:
        """Run `change(repo)` (edits and renders; returns nothing the caller needs) on a new branch and open the pull request."""
        if not self.local:
            change(repo)
            with _login(self.slug):
                return clusterrepo._pr(repo, branch, title, body)
        run(["git", "checkout", "-q", "-b", branch], cwd=repo)
        try:
            change(repo)
            tree = [p for p in ("cluster.yaml", "rendered", "cluster") if (repo / p).exists()]
            run(["git", "add", "-A", "--", *tree], cwd=repo)
            run(["git", *core.git_identity(repo), "commit", "-q", "-s", "-m", title], cwd=repo)
        finally:
            run(["git", "checkout", "-q", "main"], cwd=repo, check=False)
        return f"{repo}@{branch}"

    def extend(self, repo: Path, branch: str, ops: list[str], change: Callable[[Path, list[str]], None], title: str, body: str) -> str:
        """Put the `ops` the open `branch` lacks into it (pushed on GitHub); "already in" when it has them all. The branch takes in
        main first, because an old pull request may list what main got another way; main wins a conflict and the render is redone."""
        if self.local:
            run(["git", "checkout", "-q", branch], cwd=repo)
        else:
            with _login(self.slug):
                run(["git", "fetch", "-q", "origin", branch], cwd=repo)
            run(["git", "checkout", "-q", "-B", branch, f"origin/{branch}"], cwd=repo)
        try:
            had = _listed_operators(repo)
            if set(ops) <= set(had):
                return "already in"
            who = core.git_identity(repo)
            merge = run(["git", *who, "merge", "-q", "--no-edit", "--signoff", "-X", "theirs", "main" if self.local else "origin/main"],
                        cwd=repo, check=False)
            if merge.returncode != 0:
                run(["git", "merge", "--abort"], cwd=repo, check=False)
                raise PlatformError(f"{branch} of {self.slug} conflicts with main")
            change(repo, [*had, *(o for o in ops if o not in had)])
            tree = [p for p in ("cluster.yaml", "rendered", "cluster") if (repo / p).exists()]
            run(["git", "add", "-A", "--", *tree], cwd=repo)
            run(["git", *who, "commit", "-q", "-s", "-m", pr_rules.fit(title)], cwd=repo)
            if not self.local:
                with _login(self.slug):
                    run(["git", "push", "-q", "origin", branch], cwd=repo)
                    run(["gh", "pr", "edit", branch, "-R", self.slug, "--title", pr_rules.fit(title), "--body", body], cwd=repo, check=False)
            return "added to"
        finally:
            if self.local:
                run(["git", "checkout", "-q", "main"], cwd=repo, check=False)


def open_operator_pr(cluster_slug: str, system: str, ops: list[str], branch: str, title: str, body: str,
                     target: Target | None = None) -> str:
    """Make the pull request on `branch` carry `ops` and return its URL (see `operator_pr`)."""
    return operator_pr(cluster_slug, system, ops, branch, title, body, target)[0]


def _listed_operators(repo: Path) -> list[str]:
    try:
        doc = yaml.safe_load((Path(repo) / "cluster.yaml").read_text())
    except (OSError, yaml.YAMLError):
        return []
    listed = doc.get("operators") if isinstance(doc, dict) else None
    return [o for o in listed if isinstance(o, str)] if isinstance(listed, list) else []


def operator_pr(cluster_slug: str, system: str, ops: list[str], branch: str, title: str, body: str,
                target: Target | None = None) -> tuple[str, str]:
    """Add `ops` to the cluster repo's operators in a pull request on `branch`; returns (URL, what happened): "opened" a new one,
    "added to" an open one on that branch or "already in" it (#1745)."""
    target = target or Target(cluster_slug)

    def change(d: Path, wanted: list[str]) -> None:
        clusterrepo._render(d, clusterrepo._edit(d, lambda s: None, wanted))

    url = target.open_url(branch)
    with target.work() as repo:
        if not url:
            return target.propose(repo, branch, title, body, lambda d: change(d, ops)), "opened"
        return url, target.extend(repo, branch, ops, change, title, body)


# ---------------- the report of the system commands (AC-247.4) ----------------

def operator_branch(system: str) -> str:
    return f"{BRANCH_PREFIX}{system}"


def report_missing(repo: Path, report: core.Report, target: Target | None = None) -> dict[str, dict[str, set[str]]]:
    """After a command rendered `repo`, name every operator an environment needs that no cluster repo provides: one line per operator and
    environment in `report.did`. When exactly one cluster repo lists the system, open its pull request or add them to the open one. Returns system ->
    env -> missing operators. Without GitHub, the operators and the cluster repo to change are named and no pull request is opened."""
    repo = Path(repo)
    slug = repo_slug(repo)
    org = slug.split("/", 1)[0]
    gh_ok = target is not None or core.has_gh()
    try:
        clusters = [target.slug] if target else (listing(org, slug) if gh_ok else [])
    except PlatformError:
        clusters, gh_ok = [], False
    out: dict[str, dict[str, set[str]]] = {}
    for system in systems_of(repo):
        have: dict[str, set[str]] = {}
        for c in clusters:
            t = target or Target(c)
            try:
                with t.work() as cdir:
                    for env, ops in provided(cdir, slug).items():
                        have.setdefault(env, set()).update(ops)
            except Exception:    # noqa: BLE001  (a cluster repo that cannot be read provides nothing we can name)
                continue
        metrics = "metrics-server" in set().union(*have.values()) if have else False
        gap = {env: ops - have.get(env, set()) for env, ops in needs(repo, system, metrics).items()}
        gap = {env: ops for env, ops in gap.items() if ops}
        if not gap:
            continue
        out[system] = gap
        done = f"add it to {clusters[0]}'s cluster.yaml" if len(clusters) == 1 else ""
        if len(clusters) == 1 and gh_ok:
            ops = sorted(set().union(*gap.values()))
            try:
                url, how = operator_pr(clusters[0], system, ops, operator_branch(system), f"feat(cluster): add {', '.join(ops)} for {system}",
                                       f"{slug} needs {', '.join(ops)} in {', '.join(sorted(gap))}; the cluster repo installs every operator (spec 247).",
                                       target)
                done = f"{how} {url}"
            except PlatformError as e:    # the operator is still missing: say so instead of dropping the lines
                done = f"no pull request carries it ({e}): {done}"
        for env in ENVS:
            for op in sorted(gap.get(env, ())):
                if len(clusters) == 1:
                    tail = f"{clusters[0]} does not provide it; {done}"
                elif not clusters:
                    tail = f"no cluster repo lists {slug}: register it with /cluster:add {slug} in the cluster repo"
                else:
                    tail = f"{', '.join(clusters)} list {slug}; add it to the one that runs {env}"
                report.did.append(f"operator {op} ({env}): {tail}")
    return out
