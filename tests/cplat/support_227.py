"""Shared helpers of the spec 227 acceptance tests (not a test module, never collected).

Contract: docs/specs/227-.../design.md. A cluster repo is a shared Copier render of templates/cluster-gitops (cluster_fixtures);
`cluster.yaml`, `clusters/<name>/cluster.yaml` and the extras directories are written per test and the repo's own `scripts/render.py`
and `scripts/check.py` run as scripts, like `devbox run render` and `devbox run check`. The generated tree is `rendered/` (with
`clusters`: `rendered/<cluster>/`). Everything the feature adds is reached inside the test body, so a missing function, file or key
fails the test and never breaks collection."""
import json
import os
import stat
import subprocess
import sys
from pathlib import Path

import yaml

from cluster_fixtures import NAME, ORG, SERVER, base, git, git_repo, render, script, stubs
from support_201 import HOME, LOCAL, ROOT, TODO_REPO, multi, setup, split_doc, split_repo, todo, user_settings
from waiting import with_prelude

__all__ = ["HOME", "LOCAL", "NAME", "ORG", "ROOT", "SERVER", "TODO_REPO"]

REPO_URL = f"https://github.com/{ORG}/{NAME}"
FINALIZER = "resources-finalizer.argocd.argoproj.io"
UNMANAGED = "UNMANAGED: {c} {a}: its resources stay in the cluster; delete them by hand"


def one(operators=("cloudnative-pg",), **more) -> dict:
    """A `cluster.yaml` document without `clusters`."""
    return base(operators=list(operators), **more)


def app(name: str | None = "demo", namespace: str | None = "argocd", **extra) -> dict:
    """An Argo CD Application document (a hand-written extra)."""
    meta = {} if name is None else {"name": name}
    if namespace is not None:
        meta["namespace"] = namespace
    meta.update(extra.pop("metadata", {}))
    return {"apiVersion": "argoproj.io/v1alpha1", "kind": "Application", "metadata": meta,
            "spec": {"project": "default", "source": {"repoURL": "https://charts.example.org", "chart": name or "x", "targetRevision": "1.0.0"},
                     "destination": {"server": SERVER, "namespace": name or "x"}, **extra}}


def text_of(doc) -> str:
    return doc if isinstance(doc, str) else yaml.safe_dump(doc, sort_keys=False)


def put(repo: Path, rel: str, doc) -> str:
    """Write a hand-edited file (a document or a text); returns the text written."""
    text = text_of(doc)
    path = repo / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return text


def extras_dir(cluster: str | None) -> str:
    return "extras" if cluster is None else f"clusters/{cluster}/extras"


def extra(repo: Path, cluster: str | None, file: str, doc) -> str:
    return put(repo, f"{extras_dir(cluster)}/{file}", doc)


def tree_dir(cluster: str | None) -> str:
    return "rendered" if cluster is None else f"rendered/{cluster}"


def snap(repo: Path, *tops: str) -> dict[str, bytes]:
    """Every file under the given paths (relative to the repo), as bytes; a missing path holds nothing."""
    out = {}
    for top in tops:
        base_path = repo / top
        if base_path.is_file():
            out[top] = base_path.read_bytes()
        for p in sorted(base_path.rglob("*")) if base_path.is_dir() else []:
            if p.is_file():
                out[p.relative_to(repo).as_posix()] = p.read_bytes()
    return out


def whole(repo: Path) -> dict[str, bytes]:
    """Every file of the repo except .git and caches."""
    out = {}
    for p in sorted(repo.rglob("*")):
        rel = p.relative_to(repo).as_posix()
        if p.is_file() and not rel.startswith(".git/") and "__pycache__" not in rel and not rel.startswith(".venv/"):
            out[rel] = p.read_bytes()
    return out


class Tree(dict):
    """A tree listing whose missing file is a failed assertion, never a KeyError."""

    def __missing__(self, key):
        raise AssertionError(f"the rendered tree holds no {key} (it holds {sorted(self)})")


def rtree(repo: Path, cluster: str | None = None) -> dict[str, str]:
    """Files of the generated tree of a cluster, relative to the tree; empty when `rendered/` is missing."""
    top = repo / tree_dir(cluster)
    return Tree({p.relative_to(top).as_posix(): p.read_text() for p in sorted(top.rglob("*")) if p.is_file()} if top.is_dir() else {})


def load(repo: Path, rel: str):
    assert (repo / rel).is_file(), f"{rel} was not written"
    return yaml.safe_load((repo / rel).read_text())


def lines(text: str) -> list[str]:
    return text.strip().splitlines()


def ok_render(repo: Path, doc=None, *args: str):
    p = render(repo, doc, *args)
    assert p.returncode == 0, p.stdout + p.stderr
    return p


def check(repo: Path):
    return script(repo, "check.py")


def root_doc(tree: str, server: str = SERVER) -> dict:
    """The `platform-extras` root of design.md, as parsed values."""
    return {"apiVersion": "argoproj.io/v1alpha1", "kind": "Application",
            "metadata": {"name": "platform-extras", "namespace": "argocd", "annotations": {"argocd.argoproj.io/sync-wave": "2"}},
            "spec": {"project": "default", "source": {"repoURL": REPO_URL, "targetRevision": "main", "path": f"{tree}/extras"},
                     "destination": {"server": server, "namespace": "argocd"},
                     "syncPolicy": {"automated": {"prune": True, "selfHeal": True, "allowEmpty": True}}}}


def setup_clusters(repo: Path, **more) -> None:
    """A repo with the clusters local and home, one operator and no systems."""
    setup(repo, multi(operators=("cloudnative-pg",), **more))


# ---------------- a later cluster kept at its release (a full tree, as a real kept renderer writes it) ----------------

KEPT_FULL = '''import json, os, sys
spec = json.load(sys.stdin)
here = os.path.dirname(os.path.abspath(__file__))
with open(os.path.join(here, "stdin.json"), "w") as f:
    json.dump(spec, f)
t = spec["tree"]
print(json.dumps({"files": {
    t + "/operators-root.yaml": "# kept: " + t + "\\n",
    t + "/systems-root.yaml": "# kept systems\\n",
    t + "/kustomization.yaml": "apiVersion: kustomize.config.k8s.io/v1beta1\\nkind: Kustomization\\nresources:\\n- operators-root.yaml\\n- systems-root.yaml\\n",
    t + "/operators/.gitkeep": "",
    t + "/systems/.gitkeep": "",
}}))
'''

KEPT_QUIET = KEPT_FULL.replace(
    'with open(os.path.join(here, "stdin.json"), "w") as f:\n    json.dump(spec, f)\n', "")


def keep(repo: Path, release: str, quiet: bool = False) -> None:
    d = repo / ".platform" / "releases" / release
    d.mkdir(parents=True, exist_ok=True)
    (d / "render.py").write_text(KEPT_QUIET if quiet else KEPT_FULL)


def pin_later(repo: Path, release: str = "5.1.0", later: str = "4.12.0", quiet: bool = False) -> None:
    """`home` is kept at an earlier release, with a renderer kept for it."""
    (repo / ".platform-version").write_text(f"platform: {release}\n")
    (repo / "clusters" / HOME).mkdir(parents=True, exist_ok=True)
    (repo / "clusters" / HOME / "release.yaml").write_text(f"platform: {later}\n")
    keep(repo, later, quiet)


# ---------------- the legacy layout of an earlier release ----------------

def to_legacy(repo: Path) -> None:
    """Turn the generated `rendered/` into the `cluster/` tree of an earlier release (the paths inside the roots follow)."""
    import shutil
    src, dst = repo / "rendered", repo / "cluster"
    if not src.is_dir():
        return    # the render did not write rendered/: the test's own assertions show it
    if dst.exists():
        shutil.rmtree(dst)
    shutil.move(str(src), str(dst))
    for p in dst.rglob("*"):
        if p.is_file():
            p.write_text(p.read_text().replace("rendered/", "cluster/"))


# ---------------- a kubectl that also lists the applications with their resources ----------------

LIST_BRANCH = '''if "get" in a and "applications" in a and fmt == "json" and "raw_apps" in state:
    print(json.dumps({"items": state["raw_apps"]})); sys.exit(0)
'''


def kube_stub_227(tmp_path: Path, monkeypatch, *, reachable=(), state: dict | None = None) -> Path:
    """support_201's per-context kubectl, plus `get applications -o json` answering `state[<ctx>]["raw_apps"]` (full objects)."""
    import support_201
    marker = 'if "platform-operators" in text and fmt.startswith("jsonpath"):'
    assert marker in support_201.KUBECTL
    body = support_201.KUBECTL.replace(marker, LIST_BRANCH + marker, 1)
    bin_dir = tmp_path / "stub-bin"
    bin_dir.mkdir(exist_ok=True)
    p = bin_dir / "kubectl"
    p.write_text(with_prelude(body.replace("{py}", sys.executable)))
    p.chmod(p.stat().st_mode | stat.S_IEXEC)
    log = tmp_path / "kube.log"
    log.touch()
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("KUBE_LOG", str(log))
    monkeypatch.setenv("KUBE_REACHABLE", ",".join(reachable))
    monkeypatch.setenv("KUBE_STATE", json.dumps(state or {}))
    monkeypatch.setenv("KUBE_OPERATORS_SOURCE", "")
    for k in ("KUBE_NO_ARGOCD", "KUBE_NO_CRD", "CPLAT_KUBE_CONTEXT"):
        monkeypatch.delenv(k, raising=False)
    return log


def live(name: str, sync: str = "Synced", health: str = "Healthy", resources=()) -> dict:
    """An Application object as `kubectl get applications -o json` lists it."""
    return {"metadata": {"name": name, "namespace": "argocd"},
            "status": {"sync": {"status": sync}, "health": {"status": health},
                       "resources": [{"group": "argoproj.io", "version": "v1alpha1", "kind": "Application", "namespace": "argocd", "name": r}
                                     for r in resources]}}


# ---------------- /cluster:promote ----------------

APPS_OK = {"operator-cloudnative-pg": "Synced Healthy"}
LOCAL_CTX, HOME_CTX = "k3d-local", "k3d-home"


def promote_world(shared_renders, tmp_path, monkeypatch, *, later=None, prepare=None, clusters=(LOCAL, HOME), apps=None, smoke=(True, "3 passed")):
    """Cluster repo (local, home) on release 5.1.0 with `home` kept at `later`; `prepare(repo)` writes extras before the render."""
    import upgradeverify
    from cluster_fixtures import cluster_repo
    import support_201
    monkeypatch.delenv("CPLAT_HEADLESS", raising=False)
    monkeypatch.delenv("CPLAT_UNIT", raising=False)
    repo = cluster_repo(shared_renders, tmp_path / "w")
    s = stubs(tmp_path, monkeypatch)
    split_repo(s["fixtures"], split_doc())
    ctxs = {LOCAL: LOCAL_CTX, HOME: HOME_CTX, "edge": "k3d-edge"}
    state = {ctxs[c]: {"apps": APPS_OK if apps is None else apps} for c in clusters}
    support_201.kube_stub(tmp_path, monkeypatch, reachable=tuple(state), state=state)
    user_settings(tmp_path, monkeypatch, "kube_contexts: {" + ", ".join(f"{c}: {ctxs[c]}" for c in clusters) + "}\n")
    setup(repo, multi(clusters=clusters, operators=["cloudnative-pg"], systems=todo()))
    (repo / ".platform-version").write_text("platform: 5.1.0\n")
    for cluster, release in (later or {}).items():
        (repo / "clusters" / cluster / "release.yaml").write_text(f"platform: {release}\n")
        keep(repo, release, quiet=True)
    if prepare:
        prepare(repo)
    p = subprocess.run([sys.executable, "scripts/render.py"], cwd=repo, capture_output=True, text=True)
    assert p.returncode == 0, p.stdout + p.stderr
    git_repo(repo, tmp_path)
    calls = []
    monkeypatch.setattr(upgradeverify, "run_component_smoke", lambda m, comp, env, dirs: calls.append((comp.name, env)) or smoke)
    return repo, s, calls


def promote(repo, capsys, cluster=HOME, *args):
    import cplat
    code = cplat.main(["cluster", "promote", cluster, "--repo-dir", str(repo), *args])
    out = capsys.readouterr()
    return code, out.out, out.err


def pr_creates(s) -> list[str]:
    return [ln for ln in s["gh_log"].read_text().splitlines() if ln.startswith("pr create")]


def changed(repo: Path, branch: str) -> set[str]:
    return {ln.split("\t", 1)[1] for ln in git(repo, "diff", "--name-status", f"main..{branch}").splitlines()}


# ---------------- /platform:update ----------------

def update_world(shared_renders, tmp_path, monkeypatch, *, clusters=(LOCAL, HOME), legacy=True, prepare=None):
    """A cluster repo on an earlier release (`legacy`: its generated tree is still cluster/), committed on main with a bare origin."""
    import update
    from cluster_fixtures import cluster_repo
    repo = cluster_repo(shared_renders, tmp_path / "w")
    if clusters:
        setup(repo, multi(clusters=clusters, operators=["cloudnative-pg"]))
    else:
        (repo / "cluster.yaml").write_text(yaml.safe_dump(one(), sort_keys=False))
    if prepare:
        prepare(repo)
    (repo / ".platform-version").write_text("# Written by /component:new and /platform:update; read by /platform:doctor.\n"
                                            "platform: 5.0.0\nshape: cluster-gitops\nref: main\n")
    p = script(repo, "render.py")
    assert p.returncode == 0, p.stdout + p.stderr
    if legacy:
        to_legacy(repo)
    git_repo(repo, tmp_path / "w")
    monkeypatch.setattr(update, "refresh_devbox_lock", lambda *a, **k: None)
    return repo


def run_update(repo):
    import update
    return update.execute(update.resolve(["--repo", str(repo)]))
