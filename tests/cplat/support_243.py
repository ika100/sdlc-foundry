"""Spec 243 test world (not a test module): a repo and the seams of `doctor_delivery`, so that nothing reaches GitHub.

`doctor_delivery` and `secret_needs` are imported inside the helpers, so a missing module fails the test that needs it and
never the collection of the others."""
import datetime as dt
import importlib
import subprocess

SLUG = "acme/shop-gitops"
NOW = dt.datetime(2026, 12, 11, 12, 0, 0, tzinfo=dt.timezone.utc)
FRESH = "2026-12-10T05:00:12Z"       # 1 day old
OLD = "2026-11-20T05:00:12Z"         # 21 days old
SECRET = "SERVICE_REPOS_READ_TOKEN"  # needed by every gitops-app
SECRET_ROW = f"secret {SECRET}"
SERVER_VALUE = "github_pat_11ZZZZZZZ0QzDeliveryValue1234567890xyz"  # pragma: allowlist secret
DELIVERED_ENV = "      DELIVERED_SERVICE_REPOS_READ_TOKEN: ${{ secrets.SERVICE_REPOS_READ_TOKEN != '' }}\n"


def mod(name):
    return importlib.import_module(name)


def make_repo(tmp_path, *, host="github.com", shape="gitops-app", workflow="delivered", slug=SLUG):
    """A git repo with an origin on `host`. shape gitops-app (needs SERVICE_REPOS_READ_TOKEN) or "none" (needs nothing).
    workflow: "delivered" (tokens.yml with a DELIVERED_ line), "old" (tokens.yml without one), "missing"."""
    r = tmp_path / "repo"
    (r / ".github" / "workflows").mkdir(parents=True)
    subprocess.run(["git", "init", "-q", "-b", "main", str(r)], check=True)
    subprocess.run(["git", "remote", "add", "origin", f"https://{host}/{slug}.git"], cwd=r, check=True)
    if shape == "gitops-app":
        (r / "applications" / "shop").mkdir(parents=True)
        (r / "applications" / "shop" / "applicationset.yaml").write_text("kind: ApplicationSet\n")
    if workflow != "missing":
        body = "name: tokens\njobs:\n  check:\n    runs-on: ubuntu-latest\n"
        if workflow == "delivered":
            body += "    env:\n" + DELIVERED_ENV
        (r / ".github" / "workflows" / "tokens.yml").write_text(body)
    return r


def old_row(name=SECRET_ROW, status="warn"):
    return {"status": status, "name": name, "detail": "not set: before this spec", "fix": "the old fix"}


class Seams:
    """The doctor_delivery seams, replaced. `run` = (created_at, log) of the newest completed tokens run."""

    def __init__(self, monkeypatch, *, run=None, run_log_none=False, listed=None, private=True, plan="free",
                 store=None):
        self.dd = mod("doctor_delivery")
        self.calls = []
        self.run = run
        self.log_none = run_log_none
        self.listing = {"secret": {SECRET: {"repo"}}} if listed is None else listed
        self.private, self.plan, self.store = private, plan, store
        mp = monkeypatch
        mp.delenv("CPLAT_RUNS_REPO", raising=False)
        mp.setattr(self.dd, "now", lambda: NOW)
        mp.setattr(self.dd, "last_run", self._last_run)
        mp.setattr(self.dd, "run_log", self._run_log)
        mp.setattr(self.dd, "listed", self._listed)
        mp.setattr(self.dd, "is_private", self._is_private)
        mp.setattr(self.dd, "org_plan", self._org_plan)
        mp.setattr(self.dd, "store_workflow", lambda slug: self.store)

    def _last_run(self, host, slug, workflow):
        self.calls.append(("last_run", slug, workflow))
        return None if self.run is None else {"id": 77, "created_at": self.run[0]}

    def _run_log(self, host, slug, run_id):
        self.calls.append(("run_log", slug, run_id))
        return None if self.log_none or self.run is None else self.run[1]

    def _listed(self, host, slug, kind):
        self.calls.append(("listed", slug, kind))
        return self.listing.get(kind) if kind in self.listing else {}

    def _is_private(self, host, slug):
        self.calls.append(("is_private", slug))
        return self.private

    def _org_plan(self, host, owner):
        self.calls.append(("org_plan", owner))
        return self.plan

    def count(self, what):
        return sum(1 for c in self.calls if c[0] == what)

    def apply(self, repo, rows):
        return self.dd.apply(rows, repo)


def log_of(*pairs, prefix="check\tCheck the platform tokens\t2026-12-10T05:00:12.1234567Z "):
    """A `gh run view --log` excerpt with the verdict lines for (NAME, verdict) pairs."""
    lines = [f"{prefix}##[group]Run bash scripts/token-check.sh"]
    lines += [f"{prefix}{n}: {v}\r" for n, v in pairs]
    lines.append(f"{prefix}SERVICE_REPOS_READ_TOKEN: accepted by GitHub, no expiry")
    return "\n".join(lines) + "\n"


def row_of(rows, name):
    found = [r for r in rows if r["name"] == name]
    assert len(found) == 1, f"want one row {name!r}, have {[r['name'] for r in rows]}"
    return found[0]
