"""Helpers of the spec 247 migration acceptance tests (not a test module, never collected).

A 5.x system repo is built with the 5.x renderer (the template's `render.py` before spec 247, read from git: `REV5`), so that it holds `operators/`
the way a 5.x system that installs its own operators does. The cluster repo is a Copier render of templates/cluster-gitops in a local git repo: with
`--no-github --cluster-dir` (design.md, "Local mode") a pull request is a branch there, and "merged" means that branch is an ancestor of `main`.
`copier` is a PATH stub that brings the template's current `render.py` (the platform update's re-render), `kubectl` answers the takeover proof."""
import json
import os
import shutil
import stat
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

import core
import update
from cluster_fixtures import base, cluster_repo, git_repo, render_ok, write_cluster
from resources_fixtures import comp, db, system
from system_fixtures import ROOT, git, init_git, render, write_system
from waiting import with_prelude

REV5 = "5cf0838b"          # the last commit with the 5.x system renderer, spec 249 included (spec 247 d1)
T = ROOT / "templates" / "system"   # renamed from templates/gitops-app on main (spec 248)
URL_CLUSTER = "https://github.com/acme/home"
OLD = "5.30.0"          # a 5.x release below the checkout's own
ENVS = ("dev", "staging", "prod")

COPIER = """#!{python}
import shutil, sys
from pathlib import Path
args = sys.argv[1:]
if args[:1] == ["copy"] and len(args) > 2 and args[2] == ".":
    shutil.copy({new!r}, Path("scripts") / "render.py")      # the template brings the 6.0 renderer
elif args[:1] == ["copy"] and len(args) > 2:
    Path(args[2]).mkdir(parents=True, exist_ok=True)
    (Path(args[2]) / ".copier-answers.yml").write_text("_src_path: gh:ika100/sdlc-foundry/templates/cluster-gitops\\n")
    (Path(args[2]) / "cluster.yaml").write_text("cluster: acme-cluster\\nowner: acme\\norg: acme\\noperators: []\\nsystems: {{}}\\n")      # the template's own cluster.yaml
    shutil.copytree({scripts!r}, Path(args[2]) / "scripts", dirs_exist_ok=True)      # and its renderer
"""

KUBECTL = """#!{python}
import json, os, sys
a = sys.argv[1:]
with open(os.environ["KUBE_LOG"], "a") as f:
    f.write(" ".join(a) + "\\n")
if os.environ.get("KUBE_DOWN"):
    sys.exit(1)
ctx = None
for i, x in enumerate(a):
    if x == "--context" and i + 1 < len(a):
        ctx = a[i + 1]
    if x.startswith("--context="):
        ctx = x.split("=", 1)[1]
if a[:2] == ["config", "current-context"]:
    cur = os.environ.get("KUBE_CURRENT")
    if cur:
        print(cur)
        sys.exit(0)
    sys.exit(1)
if ctx is None and not os.environ.get("KUBE_CURRENT"):
    sys.exit(1)
doc = {{"spec": {{"source": {{"repoURL": os.environ.get("APP_REPO", "")}}}}, "status": {{"sync": {{"status": os.environ.get("APP_SYNC", "")}}}}}}
out = None
for i, x in enumerate(a):
    if x in ("-o", "--output") and i + 1 < len(a):
        out = a[i + 1]
    elif x.startswith("-o") and len(x) > 2:
        out = x[2:]
    elif x.startswith("--output="):
        out = x.split("=", 1)[1]
if "get" in a and any(x.startswith("deploy") for x in a):
    chart = os.environ.get("DEPLOY_CHART", "")
    if not chart:
        sys.exit(0)
    item = {{"metadata": {{"labels": {{"helm.sh/chart": chart}}}}, "spec": {{"template": {{"spec": {{"containers": [{{"image": "x:1"}}]}}}}}}}}
    print(chart if out and out.startswith("jsonpath") else json.dumps({{"items": [item]}}))
    sys.exit(0)
if "get" in a and any(x.startswith("application") for x in a):
    if out and out.startswith("jsonpath"):
        text = out.split("=", 1)[1].strip("'\\"")
        import re
        def val(m):
            cur = doc
            for k in m.group(1).split("."):
                cur = cur.get(k, "") if isinstance(cur, dict) else ""
            return str(cur)
        print(re.sub(r"\\{{\\.([^}}]+)\\}}", val, text))
    else:
        print(json.dumps(doc))
    sys.exit(0)
sys.exit(0)
"""


def render5_source() -> str:
    got = subprocess.run(["git", "show", f"{REV5}:templates/system/scripts/render.py"], cwd=ROOT, capture_output=True, text=True)
    if got.returncode != 0:
        if "def operator_files" in (T / "scripts" / "render.py").read_text():
            return (T / "scripts" / "render.py").read_text()      # the template is still the 5.x renderer
        pytest.fail(f"commit {REV5} (the 5.x renderer) is not available in this checkout: fetch full history (git fetch --unshallow)")
    return got.stdout


def install_stubs(tmp_path, monkeypatch):
    bin_dir = tmp_path / "mig-bin"
    bin_dir.mkdir()
    log = tmp_path / "kubectl.log"
    log.touch()
    for name, body in (("copier", COPIER.format(python=sys.executable, new=str(T / "scripts" / "render.py"),
                                                          scripts=str(T.parent / "cluster-gitops" / "scripts"))),
                       ("kubectl", KUBECTL.format(python=sys.executable))):
        p = bin_dir / name
        p.write_text(with_prelude(body))
        p.chmod(p.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("KUBE_LOG", str(log))
    for k in ("KUBE_DOWN", "KUBE_CURRENT", "APP_REPO", "APP_SYNC", "DEPLOY_CHART"):
        monkeypatch.delenv(k, raising=False)
    for k, v in (("GIT_AUTHOR_NAME", "t"), ("GIT_AUTHOR_EMAIL", "t@t"), ("GIT_COMMITTER_NAME", "t"), ("GIT_COMMITTER_EMAIL", "t@t")):
        monkeypatch.setenv(k, v)
    monkeypatch.setattr(update, "render_baseline", lambda *a, **k: None)
    return log


def own_doc(backup=False, lgtm=False) -> dict:
    """shop: an in-cluster database (and, with `backup`, an in-cluster bucket the database is backed up to) in every environment;
    with `lgtm`, dev has `observability: {ui: lgtm}` (the 5.x system then installs LGTM under operators/)."""
    if backup:
        from backup_fixtures import bdoc
        doc = bdoc(dbb={e: {"to": "backups"} for e in ENVS})
    else:
        doc = system({"orders-db": db()}, {"api": comp("api", ["orders-db"])})
    if lgtm:
        doc["environments"]["dev"]["observability"] = {"ui": "lgtm"}
    return doc


def owner_dev_doc() -> dict:
    """shop: dev is run by an owner (`operators: owner`), the only database runs in dev, staging and prod have none."""
    doc = system({"orders-db": db()}, {"api": comp("api", envs=("staging", "prod")), "batch": comp("batch", ["orders-db"], envs=("dev",))})
    doc["environments"]["dev"]["operators"] = "owner"
    return doc


def differing_5x(text: str) -> str:
    """The 5.x renderer with one label changed: its render can no longer equal the 6.0 template's (a real difference for the proof)."""
    changed = text.replace('"app.kubernetes.io/managed-by": "gitops-app"', '"app.kubernetes.io/managed-by": "gitops-app-5x"')
    assert changed != text
    return changed


def five_x_repo(tmp_path, doc=None, answers="property_operators: install\nresource_metrics: provided\n", name="shop-gitops", patch=None) -> Path:
    """A committed 5.x gitops-app repo rendered by the 5.x renderer (`patch` changes the renderer's text first)."""
    repo = tmp_path / name
    repo.mkdir()
    write_system(repo, doc if doc is not None else own_doc())
    (repo / "scripts").mkdir()
    (repo / "scripts" / "render.py").write_text(patch(render5_source()) if patch else render5_source())
    (repo / ".copier-answers.yml").write_text("_src_path: gh:ika100/sdlc-foundry/templates/gitops-app\ngithub_org: acme\napp_name: shop\n"
                                              "project_name: shop-gitops\n" + answers)
    (repo / ".platform-version").write_text(f"platform: {OLD}\nshape: gitops-app\nref: main\n")
    (repo / "devbox.json").write_text(json.dumps({"shell": {"scripts": {"ci": "true"}}}))
    done = subprocess.run([sys.executable, "scripts/render.py"], cwd=repo, capture_output=True, text=True)
    assert done.returncode == 0, done.stdout + done.stderr
    return init_git(repo)


def cluster_dir(shared_renders, tmp_path, systems=None, operators=(), platform=None, name="home") -> Path:
    repo = cluster_repo(shared_renders, tmp_path / "c", name=name)
    doc = base(operators=list(operators), systems=systems or {})
    doc["cluster"] = name
    write_cluster(repo, doc)
    render_ok(repo, repo.joinpath("cluster.yaml").read_text())
    (repo / ".platform-version").write_text(f"platform: {platform or core.platform_version()}\n")
    git_repo(repo, tmp_path / "remote")
    return repo


def snapshot(*repos: Path) -> dict:
    """Every file of the work trees and the branch list of every repo: a refusal and a dry run leave it as it is."""
    out = {}
    for r in repos:
        out[str(r)] = ({p.relative_to(r).as_posix(): p.read_bytes() for p in sorted(r.rglob("*")) if p.is_file() and ".git" not in p.relative_to(r).parts},
                       git(r, "branch", "--list", "--format=%(refname:short)"), git(r, "rev-parse", "HEAD"))
    return out


def owner_render_of(repo: Path, tmp_path: Path) -> dict[str, str]:
    """The 5.x render of the same system with `operators: owner` in every environment (the proof of AC-247.9): applications/ and bootstrap/."""
    copy = tmp_path / "owner-copy"
    shutil.copytree(repo, copy, ignore=shutil.ignore_patterns(".git", "operators"))
    f = copy / "applications" / "shop" / "system.yaml"
    doc = yaml.safe_load(f.read_text())
    for e in doc["environments"]:
        doc["environments"][e]["operators"] = "owner"
    f.write_text(yaml.safe_dump(doc, sort_keys=False))
    done = subprocess.run([sys.executable, "scripts/render.py"], cwd=copy, capture_output=True, text=True)
    assert done.returncode == 0, done.stdout + done.stderr
    out = {}
    for b in ("applications", "bootstrap"):
        for p in sorted((copy / b).rglob("*")):
            rel = p.relative_to(copy).as_posix()
            if p.is_file() and not rel.endswith("/system.yaml"):
                out[rel] = p.read_text()
    return out


def tree_of(repo: Path, branch: str, *prefixes: str) -> dict[str, str]:
    """The files of `branch` under the prefixes (everything but each system.yaml, which is the input), read from git."""
    names = git(repo, "ls-tree", "-r", "--name-only", branch).splitlines()
    return {n: git(repo, "show", f"{branch}:{n}") for n in names if n.startswith(prefixes) and not n.endswith("/system.yaml")}


def branches(repo: Path) -> list[str]:
    return git(repo, "branch", "--list", "--format=%(refname:short)").split()


def back_to_main(*repos: Path) -> None:
    for r in repos:
        subprocess.run(["git", "checkout", "-q", "main"], cwd=r, capture_output=True)


__all__ = ["render"]
