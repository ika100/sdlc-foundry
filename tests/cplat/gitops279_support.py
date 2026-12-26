"""Spec 279: shared seams of the acceptance tests (not a test module).

`Prs` stands in for `ship.gh` in front of the gitops-task fake of `test_ship_checks.Gh`: it answers the three reads the covers check
makes (design.md, "Covers": `pr view --json state,isDraft,baseRefName`, the paginated `api .../pulls/<n>/files` and
`repo view --json defaultBranchRef`) from a table of PRs, and passes every other `gh` call on. `record_runs` keeps every command
`ship.run` was asked to run.
"""
import json
import re
from pathlib import Path

import pytest

import cplat
import ship
import spec

GITOPS = "acme/shop-gitops"
FILE = "applications/shop/services.yaml"
PAGE = 30  # the page size of the files endpoint: without --paginate only this many entries come back
FILES_API = re.compile(r"^repos/(?P<slug>[^/]+/[^/]+)/pulls/(?P<n>\d+)/files$")


def pr_url(n: int, slug: str = GITOPS, host: str = "github.com") -> str:
    return f"https://{host}/{slug}/pull/{n}"


class Prs:
    """A table of PRs behind `ship.gh`; `calls` holds every call, the ones passed on included."""

    def __init__(self, inner):
        self.inner = inner
        self.prs: dict[str, dict] = {}
        self.default_branch = "main"
        self.calls: list[list[str]] = []

    def add(self, url: str, *, state: str = "OPEN", draft: bool = False, base: str = "main", files=(FILE,), renamed=None):
        """`files` are changed paths; `renamed` maps a new path to the old one it was renamed from."""
        entries = [{"filename": f} for f in files]
        entries += [{"filename": new, "previous_filename": old} for new, old in (renamed or {}).items()]
        self.prs[url] = {"state": state, "isDraft": draft, "baseRefName": base, "entries": entries}
        return url

    def view(self, url: str) -> dict:
        p = self.prs[url]
        return {"state": p["state"], "isDraft": p["isDraft"], "baseRefName": p["baseRefName"], "number": 1, "url": url,
                "title": "t", "body": ""}

    def __call__(self, args, *, cwd, check=True):
        self.calls.append(list(args))
        if args[:2] == ["pr", "view"] and args[2] in self.prs:
            return json.dumps(self.view(args[2]))
        if args[0] == "api":
            hit = next((m for a in args if (m := FILES_API.match(a))), None)
            if hit:
                for url, p in self.prs.items():
                    if url.endswith(f"/{hit['slug']}/pull/{hit['n']}") or f"/{hit['slug']}/pull/{hit['n']}" in url:
                        rows = p["entries"] if "--paginate" in args else p["entries"][:PAGE]   # one page without --paginate
                        out = []
                        for e in rows:                                   # the --jq of the contract
                            out.append(e["filename"])
                            if e.get("previous_filename"):
                                out.append(e["previous_filename"])
                        return "\n".join(out) + "\n"
                return ""
        if args[:2] == ["repo", "view"]:
            return self.default_branch + "\n"
        return self.inner(args, cwd=cwd, check=check)

    def named(self, *words: str) -> list[list[str]]:
        return [c for c in self.calls if c[: len(words)] == list(words)]


def install_prs(monkeypatch, inner) -> Prs:
    prs = Prs(inner)
    monkeypatch.setattr(ship, "gh", prs)
    return prs


def record_runs(monkeypatch) -> list[tuple[list[str], object]]:
    """Every (command, cwd) `ship.run` gets; the command still runs through what was installed before."""
    seen: list[tuple[list[str], object]] = []
    real = ship.run

    def wrapped(cmd, **kw):
        seen.append((list(cmd), kw.get("cwd")))
        return real(cmd, **kw)
    monkeypatch.setattr(ship, "run", wrapped)
    return seen


def set_task(repo: Path, **fields) -> None:
    """Change fields of the gitops task g1 of the plan."""
    sp = spec.find(repo, "7")
    meta, body = sp.plan
    next(t for t in meta["tasks"] if t["id"] == "g1").update(fields)
    spec.save(sp.dir / "plan.md", meta, body)


def add_task(repo: Path, task_id: str, **fields) -> None:
    sp = spec.find(repo, "7")
    meta, body = sp.plan
    base = next(t for t in meta["tasks"] if t["id"] == "g1")
    meta["tasks"] = [*meta["tasks"], {**base, "id": task_id, "title": task_id, **fields}]
    spec.save(sp.dir / "plan.md", meta, body)


def cli(capsys, repo, *args):
    """`cplat component ship --repo REPO <args>` -> (exit code, stdout, stderr); an argparse exit is its code."""
    capsys.readouterr()
    try:
        rc = cplat.main(["component", "ship", "--repo", str(repo), *args])
    except SystemExit as e:
        rc = e.code
    cap = capsys.readouterr()
    return rc, cap.out, cap.err


def use(capsys, repo, url, task="g1"):
    return cli(capsys, repo, "gitops", "use", task, url)


def gitops_state(repo, task="g1") -> dict:
    return (ship.load_state(repo).get("gitops") or {}).get(task) or {}


def system_ship_state(tmp_path: Path, *, joint_pr=None, repos=None) -> Path:
    """A system clone with the state file of a system ship (spec 097): `cplat-app-ship.json` in its git dir."""
    import subprocess
    d = tmp_path / "shop-gitops"
    d.mkdir()
    subprocess.run(["git", "init", "-q", "-b", "main", str(d)], check=True)
    st = {"spec": "012-alerts", "phase": "repos", "repos": repos or {}}
    if joint_pr:
        st["joint_pr"] = joint_pr
    (d / ".git" / "cplat-app-ship.json").write_text(json.dumps(st))
    return d


def link_product(repo, system_dir: Path, *, joint: bool = False) -> None:
    st = ship.load_state(repo)
    st["product"] = {"dir": str(system_dir), "run_id": None, "context": None, **({"joint": True} if joint else {})}
    ship.save_state(repo, st)


@pytest.fixture()
def xdg(tmp_path, monkeypatch):
    """The gitops checkout lives below XDG_STATE_HOME (design.md, Decisions)."""
    d = tmp_path / "xdg-state"
    monkeypatch.setenv("XDG_STATE_HOME", str(d))
    return d
