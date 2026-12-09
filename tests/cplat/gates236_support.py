"""Shared fakes of the spec 236 acceptance tests (not a test module, never collected).

`ReleaseWorld` is a component clone with an origin and a fake `ship.gh` that answers the calls of `cplat component release
target|wait` from plain data: run lists, `run view --json`, the artifact list, `run download` (writes the report into `-D`) and
the commits API. A read fails when its key is in `fail`: the call then leaves the stderr line in `ship.GH_ERRORS` and prints
nothing, as `ship.gh(check=False)` does. New modules are imported inside the tests, so a missing one fails that test only."""
import json
import subprocess
from pathlib import Path

import ship

IGNORE = """vulnerabilities:
  - id: CVE-2026-107494
    statement: libssl in the distroless base; the app does not use QUIC
    expired_at: 2026-12-20
    paths:
      - usr/lib/libssl.so.3
"""


def report(*vulns) -> dict:
    """A Trivy JSON report; `vulns` are (id, severity, fixed) tuples."""
    return {"SchemaVersion": 2, "Results": [{"Target": "img (debian 13)", "Vulnerabilities": [
        {"VulnerabilityID": i, "PkgName": "libssl3", "InstalledVersion": "3.5.1-1", "FixedVersion": fixed, "Severity": sev}
        for i, sev, fixed in vulns]}]}


def git(repo, *args):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=repo, check=True,
                          capture_output=True, text=True).stdout.strip()


class ReleaseWorld:
    def __init__(self, tmp_path, monkeypatch):
        self.repo = repo = tmp_path / "web"
        repo.mkdir()
        git(repo, "init", "-q", "-b", "main")
        git(repo, "remote", "add", "origin", "https://github.com/acme/web.git")
        (repo / ".trivyignore.yaml").write_text(IGNORE)
        (repo / ".github" / "workflows").mkdir(parents=True)
        (repo / ".github" / "workflows" / "ci.yml").write_text("jobs:\n  docker:\n    steps:\n      - uses: x/upload-artifact\n"
                                                              "        with:\n          name: image-scan-${{ matrix.arch }}\n")
        git(repo, "add", "-A")
        git(repo, "commit", "-q", "-m", "c")
        self.sha = git(repo, "rev-parse", "HEAD")
        git(repo, "branch", "feature")
        git(repo, "tag", "v0.1.0")
        self.clock = {"now": 100.0}
        monkeypatch.setattr("waits.now", lambda: self.clock["now"])
        monkeypatch.setattr("waits.sleep", lambda s: self.clock.__setitem__("now", self.clock["now"] + s))
        import accepted
        import datetime as dt
        monkeypatch.setattr(accepted, "today", lambda: dt.date(2026, 12, 5))
        self.runs = [{"databaseId": 42, "status": "completed", "conclusion": "success"}]
        self.tag_runs = [{"databaseId": 43, "status": "completed", "conclusion": "success"}]
        self.jobs = [{"databaseId": 7, "name": "docker (amd64, ubuntu-latest)", "status": "completed", "conclusion": "success"}]
        self.artifacts = [{"name": "image-scan-amd64", "expired": False}]
        self.reports = {"image-scan-amd64": report()}
        self.fail: dict[str, str] = {}              # "run list" / "run view" / "api" / "run download" -> stderr line
        self.calls: list[list[str]] = []
        self.logs = ""
        monkeypatch.setattr(ship, "gh", self._gh)

    def _gh(self, args, *, cwd=None, check=True):
        self.calls.append(list(args))
        key = "api" if args[0] == "api" else " ".join(args[:2])
        ship.GH_ERRORS[" ".join(args[:2])] = self.fail.get(key, "")
        if key in self.fail:
            return ""
        if key == "run list":
            return json.dumps(self.tag_runs if "--event" in args and "v0.1.0" in args else self.runs)
        if key == "run download":
            name, out = args[args.index("-n") + 1], Path(args[args.index("-D") + 1])
            out.mkdir(parents=True, exist_ok=True)
            body = self.reports[name]            # a str is written as it is (text that may not be JSON)
            (out / f"{name}.json").write_text(body if isinstance(body, str) else json.dumps(body))
            return ""
        if key == "run view" and "--json" in args:
            return json.dumps({"url": "https://github.com/acme/web/actions/runs/42", "jobs": self.jobs})
        if key == "run view":
            return self.logs
        if args[0] == "api" and "/artifacts" in args[1]:
            return json.dumps({"artifacts": self.artifacts})
        if args[0] == "api":
            ref = args[1].rsplit("/", 1)[-1]
            if ref == self.sha or ref == self.sha[:7]:
                return self.sha + "\n"
            ship.GH_ERRORS[" ".join(args[:2])] = f"gh: No commit found for SHA: {ref} (HTTP 422)"
            return ""
        return ""

    def wait(self, capsys, *args, commit=None):
        import cplat
        capsys.readouterr()
        rc = cplat.main(["component", "release", "wait", "--repo", str(self.repo), *(args or ["--commit", commit or self.sha])])
        return rc, capsys.readouterr().out
