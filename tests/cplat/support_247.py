"""Shared helpers of the spec 247 acceptance tests (not a test module, never collected).

`gh` is the cluster_fixtures PATH stub plus a wrapper: `gh repo list <org> --topic cluster-gitops --json nameWithOwner` is answered from
GH_CLUSTERS, and `gh repo clone <cluster repo>` is a real `git clone` of a local bare repo (GH_CLONES), so that a pull request of the
platform is a real branch there. Every other call goes to the cluster_fixtures stub (fixture repos, `pr create`, ...). Everything the
feature adds is reached inside the test body."""
import json
import os
import stat
import subprocess
import sys

from cluster_fixtures import base, cluster_repo, git_repo, render_ok, stubs, write_cluster
from waiting import with_prelude

WRAP = '''#!{py}
import json, os, subprocess, sys
a = sys.argv[1:]
base = os.environ["GH_BASE"]
def log():
    with open(os.environ["GH_LOG"], "a") as f:
        f.write(" ".join(a) + "\\n")
if a[:2] == ["repo", "list"]:
    log()
    names = json.loads(os.environ.get("GH_CLUSTERS", "[]"))
    if "--jq" in a or "-q" in a:
        print("\\n".join(names))
    else:
        print(json.dumps([{{"nameWithOwner": n}} for n in names]))
    sys.exit(0)
if a[:2] == ["pr", "list"]:
    log()
    open_prs = json.loads(os.environ.get("GH_OPEN_PRS", "{{}}"))
    head = a[a.index("--head") + 1] if "--head" in a else None
    found = [(h, u) for h, u in open_prs.items() if head in (None, h)]
    if "--jq" in a or "-q" in a:
        print("\\n".join(u for _, u in found))
    else:
        print(json.dumps([{{"number": int(u.rsplit("/", 1)[1]), "url": u, "headRefName": h, "labels": []}} for h, u in found]))
    sys.exit(0)
if a[:2] == ["repo", "clone"] and a[2] in json.loads(os.environ.get("GH_CLONES", "{{}}")):
    log()
    sys.exit(subprocess.run(["git", "clone", "-q", json.loads(os.environ["GH_CLONES"])[a[2]], a[3]]).returncode)
os.execv(base, [base, *a])
'''


class GhWorld:
    """The stub GitHub of one test: `.cluster(name, systems=, operators=)` adds a cluster repo `acme/<name>` (fixture + bare origin)."""

    def __init__(self, tmp_path, monkeypatch, shared_renders):
        self.tmp, self.mp, self.shared = tmp_path, monkeypatch, shared_renders
        self.s = stubs(tmp_path, monkeypatch)
        real = self.s["bin"] / "gh"
        base_gh = self.s["bin"] / "gh-base"
        real.rename(base_gh)
        real.write_text(with_prelude(WRAP.format(py=sys.executable)))
        real.chmod(real.stat().st_mode | stat.S_IEXEC)
        monkeypatch.setenv("GH_BASE", str(base_gh))
        self.clusters: list[str] = []
        self.clones: dict[str, str] = {}
        monkeypatch.setenv("GH_CLUSTERS", "[]")
        monkeypatch.setenv("GH_CLONES", "{}")
        monkeypatch.setenv("GH_OPEN_PRS", "{}")
        # a repo the platform creates (`gh repo create`) gets a bare origin, so that `git push` of its PR branch works
        created = tmp_path / "b-created"
        subprocess.run(["git", "init", "-q", "--bare", str(created)], check=True)
        count = int(os.environ.get("GIT_CONFIG_COUNT") or 0)
        monkeypatch.setenv(f"GIT_CONFIG_KEY_{count}", f"url.{created}.insteadOf")
        monkeypatch.setenv(f"GIT_CONFIG_VALUE_{count}", "https://github.com/acme/acme-cluster.git")
        monkeypatch.setenv("GIT_CONFIG_COUNT", str(count + 1))

    def cluster(self, name="home", systems=None, operators=(), platform="6.0.0"):
        slug = f"acme/{name}"
        repo = cluster_repo(self.shared, self.tmp / f"c-{name}", name=name)
        doc = base(operators=list(operators), systems=systems or {})
        doc["cluster"] = name
        write_cluster(repo, doc)
        render_ok(repo, repo.joinpath("cluster.yaml").read_text())
        (repo / ".platform-version").write_text(f"platform: {platform}\n")
        bare = git_repo(repo, self.tmp / f"b-{name}")
        fx = self.s["fixtures"] / slug.replace("/", "__")
        fx.mkdir(parents=True, exist_ok=True)
        (fx / "cluster.yaml").write_text((repo / "cluster.yaml").read_text())
        (fx / ".platform-version").write_text(f"platform: {platform}\n")
        self.clusters.append(slug)
        self.clones[slug] = str(bare)
        self.mp.setenv("GH_CLUSTERS", json.dumps(self.clusters))
        self.mp.setenv("GH_CLONES", json.dumps(self.clones))
        return slug, bare

    def gh(self):
        return self.s["gh_log"].read_text().splitlines()
