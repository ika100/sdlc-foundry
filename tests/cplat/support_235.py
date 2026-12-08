"""Spec 235 test world (not a test module): a fake GitHub for `cplat tokens check`.

`tokens.probe` (the one authenticated request), `tokens.tracker` (issues of the holding repo) and `tokens.now` (the clock) are
replaced; nothing reaches the network. `tokens` is imported inside the helpers, so a missing module fails the test that needs it
and never the collection of the others."""
import datetime as dt
import importlib
import json
import re

import autoissue
from alerts_fakes import FakeTracker

HOLDER = "acme/shop-api"
GITOPS = "acme/shop-gitops"
NOW = dt.datetime(2026, 12, 6, 5, 0, 12, tzinfo=dt.timezone.utc)
TODAY = NOW.date()
# recognisable fake values: they must never show up anywhere
VALUES = {"GITOPS_TOKEN": "github_pat_11AAAAAAA0QzGitopsValue1234567890xyz",
          "SERVICE_REPOS_READ_TOKEN": "github_pat_11BBBBBBB0QzReadValue1234567890xyz",
          "ALERTS_TOKEN": "github_pat_11CCCCCCC0QzAlertsValue1234567890xyz",
          "SYSTEMS_TOKEN": "github_pat_11DDDDDDD0QzSystemsValue1234567890xyz",
          "RETRO_GH_TOKEN": "github_pat_11EEEEEEE0QzRetroValue1234567890xyz"}
BUILTIN = "ghs_BuiltInWorkflowTokenValue0123456789abcd"  # pragma: allowlist secret


def tokens():
    return importlib.import_module("tokens")


def probe_result(status=200, days=None, *, expires=None, rate_limited=False, error=""):
    """A `tokens.Probe`; `days` = days from today until the expiry date."""
    t = tokens()
    if days is not None:
        expires = TODAY + dt.timedelta(days=days)
    return t.Probe(status=status, expires=expires, rate_limited=rate_limited, error=error)


class Tracker(FakeTracker):
    """FakeTracker plus `edit` (the new method of GhTracker)."""

    def edit(self, repo, number, title, body, timeout):
        self._enter("edit", repo, number, title, body)
        issue = self.get(repo, number)
        issue.title, issue.body = title, body

    def writes(self):
        return [c for c in self.calls if c[0] in ("create", "comment", "close", "reopen", "edit")]

    def open_ones(self, repo=HOLDER):
        return [i for i in self.issues.get(repo, []) if i.state == "open"]

    def all_text(self):
        """Every title, body and comment ever written."""
        out = [c[2] for c in self.calls if c[0] == "create"] + [c[3] for c in self.calls if c[0] == "create"]
        out += [c[3] for c in self.calls if c[0] == "comment"]
        out += [f"{c[3]}\n{c[4]}" for c in self.calls if c[0] == "edit"]
        return "\n".join(map(str, out))


class World:
    def __init__(self, tmp_path, monkeypatch, capsys):
        self.tmp, self.mp, self.capsys = tmp_path, monkeypatch, capsys
        self.tr = Tracker()
        self.answers: dict[str, object] = {}          # target -> Probe, or a callable(token) -> Probe
        self.probes: list[tuple[str, str]] = []        # (token, target)
        self.repo_dir = tmp_path / "holder"
        self.repo_dir.mkdir()
        t = tokens()
        monkeypatch.setattr(t, "probe", self._probe)
        monkeypatch.setattr(t, "tracker", lambda *a, **k: self.tr)
        monkeypatch.setattr(t, "now", lambda: NOW)
        monkeypatch.setattr(autoissue, "now", lambda: NOW)
        for name in VALUES:
            monkeypatch.delenv(name, raising=False)
        monkeypatch.setenv("GH_TOKEN", BUILTIN)
        monkeypatch.setenv("GITHUB_REPOSITORY", HOLDER)
        monkeypatch.delenv("GITHUB_TOKEN", raising=False)

    def _probe(self, token, target, timeout=10.0, **kw):
        self.probes.append((token, target))
        answer = self.answers.get(target)
        if answer is None:
            raise AssertionError(f"unexpected probe of {target}")
        return answer(token) if callable(answer) else answer

    # ---- the holding repo
    def component_repo(self, gitops=GITOPS):
        (self.repo_dir / ".platform-app.yml").write_text(f"apps:\n  - {gitops}\n  - acme/other-gitops\n")

    def gitops_repo(self, apps=(("shop", ("acme/shop-api", "acme/shop-web")),)):
        from alerts_fakes import make_app
        for app, repos in apps:
            make_app(self.repo_dir, addon=None, app=app, services=[{"name": r.split("/")[1], "repo": r} for r in repos])

    def cluster_repo(self, systems):
        lines = "".join(f"  {n}:\n    repo: {r}\n" for n, r in systems.items())
        (self.repo_dir / "cluster.yaml").write_text(f"org: acme\nsystems:\n{lines}")

    def set_secret(self, *names):
        for n in names:
            self.mp.setenv(n, VALUES[n])

    # ---- running
    def check(self, *secrets, repo=HOLDER, extra=()):
        t = tokens()
        argv = ["check", *[a for s in secrets for a in ("--secret", s)], "--repo", repo, "--repo-dir", str(self.repo_dir), *extra]
        self.capsys.readouterr()
        code = t.main(argv)
        out = self.capsys.readouterr()
        return code, out.out + out.err

    # ---- reading what was written
    def titles(self, repo=HOLDER):
        return [i.title for i in self.tr.issues.get(repo, [])]

    def one(self, repo=HOLDER):
        (issue,) = self.tr.open_ones(repo)
        return issue

    def comments(self, issue, repo=HOLDER):
        return self.tr.cmts.get((repo, issue.number), [])

    def no_value_anywhere(self, out):
        text = self.tr.all_text() + "\n" + out + "\n" + json.dumps(self.tr.calls, default=str)
        for value in (*VALUES.values(), BUILTIN):
            assert value not in text
            for i in range(0, len(value) - 8, 4):
                assert value[i:i + 9] not in text, f"a part of a token value appears: {value[i:i + 9]}"


def signature_line(body):
    m = re.search(r"^Signature: (token:[0-9a-f]{16})$", body, re.M)
    return m.group(1) if m else None
