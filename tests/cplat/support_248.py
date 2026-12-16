"""Shared helpers of the spec 248 acceptance tests (not a test module, never collected).

Contract: docs/specs/248-.../design.md ("Contract"). Every component belongs to one system, a repo holds one system, and the
template and shape `gitops-app` are called `system`. Fixtures build system repos and component repos by hand (a `system.yaml`
per system, a `.copier-answers.yml`, a git history), and fake GitHub at the seams the contract names: `systemrepo.gh` (a
GitHub that serves system repos and their permissions), `systemrepo.clone`, `compose.gh`, `newsvc.run` and `gitops._create_pr`.
The new modules (`systemrepo`, `splitsteps`) are imported inside the tests, never at module level, so a missing module fails
the test and never breaks collection. The renderer is the template's, whichever folder it is in (`templates/system` after the
rename, `templates/gitops-app` before), so a test reaches its behaviour and does not stop at a missing folder."""
import base64
import contextlib
import copy
import importlib
import json
import shutil
import subprocess
from pathlib import Path

import yaml

import core
from system_fixtures import ROOT, git, init_git, tiny, write_system

ORG = "acme"
SLUG = f"{ORG}/shop-gitops"
SERVICE_SLUG = f"{ORG}/shop-api"
SERVER = "https://github.com"
SYSTEM_TEMPLATE = ROOT / "templates" / "system"
OLD_TEMPLATE = ROOT / "templates" / "gitops-app"
RENDERERS = [SYSTEM_TEMPLATE / "scripts" / "render.py", OLD_TEMPLATE / "scripts" / "render.py"]
GUIDE = "https://github.com/ika100/sdlc-foundry/blob/main/docs/CLUSTERS.md#splitting-a-repo-with-several-systems"
NOTHING = "nothing to deploy"
REASONS = {
    "missing": "not found or not readable with this gh login",
    "not-a-system": "is not a system repo (no applications/<system>/system.yaml)",
    "no-write": "you cannot open a pull request in it (no write access)",
}
ENVIRONMENTS = {"dev": {"host": "{component}.{system}-dev.localhost"}, "staging": {}, "prod": {}}


def mod(name: str):
    return importlib.import_module(name)


def renderer() -> Path:
    found = next((p for p in RENDERERS if p.is_file()), None)
    assert found, "the system template has no scripts/render.py"
    return found


def several_line(names: list[str]) -> str:
    """The one line of design.md "One system per repo" (the systems sorted by name)."""
    names = sorted(names)
    return f"this repo holds {len(names)} systems ({', '.join(names)}): from 6.0 a repo holds one system; split it as the cluster guide describes: {GUIDE}"


# ---------------- documents ----------------

def libs_doc(system: str = "libs", libs: tuple[str, ...] = ("retry-lib",), owner: str = ORG) -> dict:
    """A system whose components are all libraries: it has nothing to deploy."""
    return {"system": system, "owner": owner, "environments": copy.deepcopy(ENVIRONMENTS),
            "components": {n: {"type": "library", "lang": "python", "repo": f"{owner}/{n}"} for n in libs}}


def svc_doc(system: str = "shop", name: str = "api") -> dict:
    doc = tiny()
    doc["system"] = system
    doc["components"] = {name: doc["components"]["api"]}
    doc["components"][name]["repo"] = f"{ORG}/{name}"
    doc["components"][name]["image"] = f"ghcr.io/{ORG}/{name}"
    return doc


# ---------------- repos on disk ----------------

def system_repo(tmp_path: Path, docs: dict[str, dict], name: str = "shop-gitops", *, owner: str = ORG, origin: bool = True,
                src: str = "templates/system", shape: str = "system", release: str = "5.40.0") -> Path:
    """A system repo with one `applications/<system>/system.yaml` per doc, a stamp, its answers and a git history."""
    root = tmp_path / name
    root.mkdir(parents=True)
    for system, doc in docs.items():
        write_system(root, doc, system)
    first = next(iter(docs))
    (root / ".copier-answers.yml").write_text(f"_src_path: gh:ika100/sdlc-foundry/{src}\nproject_name: {name}\napp_name: {first}\ngithub_org: {owner}\n")
    (root / ".platform-version").write_text(f"platform: {release}\nshape: {shape}\nref: main\n")
    init_git(root)
    if origin:
        git(root, "remote", "add", "origin", f"{SERVER}/{owner}/{name}.git")
    return root


def component_repo(tmp_path: Path, name: str = "shop-api", template: str = "service-go", link: str | None = SLUG, owner: str = ORG) -> Path:
    """A component repo made from `template`; `link` is the system repo `.platform-app.yml` names (None: no file)."""
    root = tmp_path / name
    root.mkdir(parents=True)
    (root / ".copier-answers.yml").write_text(f"_src_path: gh:ika100/sdlc-foundry/templates/{template}\nproject_name: {name}\ngithub_org: {owner}\n")
    (root / ".platform-version").write_text(f"platform: {core.platform_version()}\nshape: {template}\nref: main\n")
    if link:
        (root / ".platform-app.yml").write_text(f"gitops_apps:\n  - {link}\n")
    init_git(root)
    git(root, "remote", "add", "origin", f"{SERVER}/{owner}/{name}.git")
    return root


def tree(root: Path) -> dict[str, bytes]:
    """Every file of the working tree (not .git): what "changes nothing" compares."""
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in sorted(root.rglob("*"))
            if p.is_file() and ".git" not in p.relative_to(root).parts}


def clean(root: Path) -> bool:
    return not git(root, "status", "--porcelain").strip()


# ---------------- GitHub as the `systemrepo.gh` seam sees it ----------------

class SystemGh:
    """`systemrepo.gh(args) -> str`: GitHub's `api repos/<slug>` (permissions), the contents of `applications/` and of each
    `system.yaml`. A repo that is not added is not found. Any `-q/--jq` filter is applied with the real `jq`, as `gh` does."""

    def __init__(self) -> None:
        self.repos: dict[str, dict] = {}
        self.calls: list[list[str]] = []

    def add(self, slug: str, docs: dict[str, dict] | None = None, *, push: bool = True, extra: dict[str, str] | None = None) -> None:
        """A readable repo; `docs` maps system name -> system.yaml document (None: no `applications/` folder)."""
        self.repos[slug.lower()] = {"slug": slug, "docs": docs, "push": push, "extra": extra or {}}

    @staticmethod
    def _missing() -> core.PlatformError:
        return core.PlatformError("gh: Not Found (HTTP 404)")

    @staticmethod
    def _filter(text: str, args: list[str]) -> str:
        for flag in ("-q", "--jq"):
            if flag in args and args.index(flag) + 1 < len(args):
                done = subprocess.run(["jq", "-r", args[args.index(flag) + 1]], input=text, text=True, capture_output=True)
                return done.stdout
        return text

    def __call__(self, args: list[str]) -> str:
        args = list(args)
        self.calls.append(args)
        if args[:2] == ["repo", "view"]:
            repo = self.repos.get(args[2].lower())
            if repo is None:
                raise self._missing()
            return self._filter(json.dumps({"nameWithOwner": repo["slug"], "viewerPermission": "WRITE" if repo["push"] else "READ"}), args)
        path = next((a.lstrip("/") for a in args[1:] if a.lstrip("/").startswith("repos/")), None)
        if args[0] != "api" or path is None:
            raise AssertionError(f"unexpected gh call {args}")
        parts = path.split("?")[0].split("/")
        repo = self.repos.get("/".join(parts[1:3]).lower())
        if repo is None:
            raise self._missing()
        rest = "/".join(parts[3:])
        raw = "raw" in " ".join(args)
        if not rest:
            perms = {"admin": False, "maintain": False, "push": repo["push"], "pull": True}
            return self._filter(json.dumps({"full_name": repo["slug"], "permissions": perms}), args)
        docs = repo["docs"]
        if rest == "contents/applications":
            if not docs:
                raise self._missing()
            return self._filter(json.dumps([{"name": s, "type": "dir", "path": f"applications/{s}"} for s in sorted(docs)]), args)
        for system, doc in (docs or {}).items():
            if rest == f"contents/applications/{system}":
                return self._filter(json.dumps([{"name": "system.yaml", "type": "file", "path": f"applications/{system}/system.yaml"}]), args)
            if rest == f"contents/applications/{system}/system.yaml":
                return self._file(yaml.safe_dump(doc, sort_keys=False), raw, args)
        key = rest.removeprefix("contents/")
        if key in repo["extra"]:
            return self._file(repo["extra"][key], raw, args)
        raise self._missing()

    def _file(self, text: str, raw: bool, args: list[str]) -> str:
        if raw:
            return text
        return self._filter(json.dumps({"type": "file", "encoding": "base64", "content": base64.b64encode(text.encode()).decode()}), args)


def install_systemrepo(monkeypatch, gh: SystemGh | None = None) -> SystemGh:
    """Replace the `systemrepo.gh` seam (the module is the feature's: a missing module fails the calling test)."""
    gh = gh or SystemGh()
    monkeypatch.setattr(mod("systemrepo"), "gh", gh)
    return gh


# ---------------- /component:new and /component:add against fake GitHub ----------------

class World:
    """A GitHub with system repos (a bare origin each), the gh calls `component new` makes, and the pull requests opened."""

    def __init__(self, tmp_path: Path, monkeypatch, capsys) -> None:
        self.tmp, self.mp, self.capsys = tmp_path, monkeypatch, capsys
        self.calls: list[list[str]] = []          # every gh command run through newsvc.run
        self.prs: list[tuple[str, str]] = []      # (repo directory name, title) of every pull request opened
        self.pr_error: str | None = None
        self.origins: dict[str, Path] = {}
        self.answers: dict[str, str] = {}
        self.topics: dict[str, list[str]] = {}
        self.clones = 0
        self.seen_at_create: int | None = None
        self.sysgh = SystemGh()
        self.installed = False
        import compose
        import gitops
        import newsvc
        monkeypatch.setattr(core, "has_gh", lambda: True)
        monkeypatch.setattr(newsvc, "run", self._run)
        monkeypatch.setattr(newsvc, "push_main", lambda target: None)
        monkeypatch.setattr(compose, "gh", self._compose_gh)
        monkeypatch.setattr(gitops, "_create_pr", self._create_pr)
        monkeypatch.chdir(tmp_path)

    def install(self) -> None:
        """Replace the seams of the new module `systemrepo` (first thing a test does with the World: a missing module fails it)."""
        if not self.installed:
            systemrepo = mod("systemrepo")
            self.mp.setattr(systemrepo, "gh", self.sysgh)
            self.mp.setattr(systemrepo, "clone", self._clone)
            self.installed = True

    # -- building --
    def system(self, docs: dict[str, dict] | None = None, slug: str = SLUG, *, push: bool = True) -> Path:
        """A system repo on GitHub: readable by `systemrepo`, with a bare origin a clone is cut from."""
        self.install()
        docs = docs or {"shop": svc_doc()}
        work = system_repo(self.tmp / "seed", docs, slug.split("/")[1], owner=slug.split("/")[0], origin=False)
        (work / "scripts").mkdir(exist_ok=True)
        shutil.copy(renderer(), work / "scripts" / "render.py")
        git(work, "add", "-A")
        git(work, "commit", "-qm", "scripts")
        bare = self.tmp / "origins" / (slug.replace("/", "__") + ".git")
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(bare)], check=True)
        git(work, "remote", "add", "origin", str(bare))
        git(work, "push", "-q", "origin", "main")
        self.origins[slug] = bare
        self.sysgh.add(slug, docs, push=push)
        return work

    def other_repo(self, slug: str, docs: dict[str, dict] | None = None, *, push: bool = True) -> None:
        self.install()
        self.sysgh.add(slug, docs, push=push)

    # -- the seams --
    def _run(self, cmd, **kw):
        if cmd[0] == "gh":
            self.calls.append(list(cmd))
            if cmd[:3] == ["gh", "repo", "create"]:
                self.seen_at_create = len(self.sysgh.calls)      # what the system repo check had asked before the repo was created
            return subprocess.CompletedProcess(cmd, 0, "", "")
        return core.run(cmd, **kw)

    def _compose_gh(self, args):
        if args[:2] == ["repo", "view"]:
            topics = self.topics.get(args[2], ["deployable-service"])
            return json.dumps({"repositoryTopics": [{"name": t} for t in topics]})
        if args[0] == "api" and ".copier-answers.yml" in args[1]:
            slug = args[1].split("repos/", 1)[1].split("/contents/", 1)[0]
            text = self.answers.get(slug) or (self.tmp / slug.split("/")[1] / ".copier-answers.yml").read_text()
            return base64.b64encode(text.encode()).decode()
        raise core.PlatformError("404")

    def _create_pr(self, repo: Path, title: str, body: str) -> str:
        self.prs.append((core.run(["git", "remote", "get-url", "origin"], cwd=repo).stdout.strip(), title))
        if self.pr_error:
            raise core.PlatformError(self.pr_error)
        return f"{SERVER}/{SLUG}/pull/7"

    @contextlib.contextmanager
    def _clone(self, slug: str):
        self.clones += 1
        dest = self.tmp / f"clone-{self.clones}"
        subprocess.run(["git", "clone", "-q", str(self.origins[slug]), str(dest)], check=True, capture_output=True)
        git(dest, "config", "user.name", "t")
        git(dest, "config", "user.email", "t@t")
        try:
            yield dest
        finally:
            shutil.rmtree(dest, ignore_errors=True)

    # -- running --
    def cplat(self, *argv: str) -> tuple[int, str, str]:
        import cplat
        self.install()
        self.capsys.readouterr()
        rc = cplat.main([str(a) for a in argv])
        cap = self.capsys.readouterr()
        return rc, cap.out, cap.err

    def new(self, *flags: str, name: str = "shop-api", system: str | None = SLUG, type_: str = "service", lang: str = "go"):
        argv = ["component", "new", name, "A thing", "--type", type_, "--lang", lang, "--skip-tasks", "--dir", str(self.tmp / "out"), *flags]
        if system:
            argv += ["--system", system]
        return self.cplat(*argv)

    def created(self) -> list[list[str]]:
        return [c for c in self.calls if c[:3] == ["gh", "repo", "create"]]

    def target(self, name: str = "shop-api") -> Path:
        return self.tmp / "out" / name

    def listed(self, slug: str = SLUG) -> dict:
        """The components of the system.yaml on the pull request branch of the system repo's origin (the one pushed)."""
        bare = self.origins[slug]
        branches = [b for b in git(bare, "branch", "--format=%(refname:short)").split() if b != "main"]
        assert len(branches) == 1, f"expected one pull request branch, found {branches}"
        listing = git(bare, "ls-tree", "-r", "--name-only", branches[0]).split()
        files = [f for f in listing if f.endswith("/system.yaml")]
        assert len(files) == 1, files
        return yaml.safe_load(git(bare, "show", f"{branches[0]}:{files[0]}")).get("components") or {}


def errors(stderr: str) -> list[str]:
    return [ln for ln in stderr.splitlines() if ln.startswith("ERROR:")]


def fixes(stderr: str) -> list[str]:
    return [ln.strip() for ln in stderr.splitlines() if ln.strip().startswith("fix:")]
