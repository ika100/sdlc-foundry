"""#1371: `cplat system ship start` checks every repo's setup before any repo starts and reports all problems at once; a repo
session whose `cplat component ship start` refused escalates with that refusal, not "the session ended 2 times".

Seams: the system ship world of spec 097 (`w`), `ship.gh` for the secret lists, `preflight_trust.config_file` for Claude Code's
trust record (the conftest's file in tmp_path; the developer's is never read), the environment for the package token.
"""
import json

import pytest

import appship_preflight
import appship_proc
import appship_state
import preflight_trust
import ship
from test_155_repo_sessions import running, started_api, w  # noqa: F401  (fixture)
from test_appship_097 import GITOPS

PLAN = [(GITOPS, "gitops-app", [], ["AC-012.1"], False),
        ("shop-api", "service-java", ["shop-lib"], ["AC-012.1"], False),
        ("shop-lib", "library-java", [], ["AC-012.3"], False)]


@pytest.fixture()
def setup(w, monkeypatch):
    """Preflight on; secrets per repo in `secrets` (None: gh cannot read the list); the trust record in `trusted`."""
    monkeypatch.setenv(appship_preflight.SWITCH, "1")
    for v in appship_preflight.TOKEN_ENV:
        monkeypatch.delenv(v, raising=False)
    secrets: dict = {"acme/shop-api": [], "acme/shop-lib": []}
    calls: list = []

    def gh(args, *, cwd, check=True):
        calls.append(args)
        if args[:2] == ["secret", "list"]:
            names = secrets.get(args[args.index("-R") + 1])
            return "not json" if names is None else json.dumps([{"name": n} for n in names])
        return "[]"
    monkeypatch.setattr(ship, "gh", gh)
    config = preflight_trust.config_file()               # the conftest points it into tmp_path
    w.set_plan(PLAN)

    def trust(*folders):
        projects = {str(f.resolve()): {"hasTrustDialogAccepted": True} for f in folders}
        config.write_text(json.dumps({"projects": projects}))
    trust()
    return {"secrets": secrets, "trust": trust, "calls": calls}


def test_start_reports_every_problem_of_every_repo_at_once_and_starts_nothing(w, setup):
    r = w.app("start", "012-shop", "--context", "kind-shop")
    assert r.rc == 1
    out = r.out
    assert "preflight: 4 problem(s) before any repo starts" in out
    assert "shop-api: secret GITOPS_TOKEN is not set" in out and "gh secret set GITOPS_TOKEN -R acme/shop-api" in out
    assert "shop-api: secret PACKAGES_READ_TOKEN is not set" in out             # it depends on a Maven library
    assert "shop-lib: secret" not in out                                        # a library pins nothing and consumes nothing here
    assert "shop-api, shop-lib: the clone is not trusted by Claude Code" in out and "accept the trust dialog" in out
    assert "shop-api: the local image build reads private packages" in out and "gh auth token" in out
    assert not w.state_file.exists() and appship_proc.SPAWNED == []
    assert "--no-preflight" in out


def test_a_set_up_system_starts(w, setup, monkeypatch):
    setup["secrets"]["acme/shop-api"] = ["GITOPS_TOKEN", "PACKAGES_READ_TOKEN"]
    setup["trust"](w.gitops.parent)                       # one trusted parent covers every clone
    monkeypatch.setenv("GITHUB_TOKEN", "x")
    r = w.app("start", "012-shop", "--context", "kind-shop")
    assert r.rc == 0, r.out


def test_an_unreadable_secret_list_is_not_a_problem(w, setup, monkeypatch):
    setup["secrets"]["acme/shop-api"] = None
    setup["trust"](w.gitops.parent)
    monkeypatch.setenv("PACKAGES_READ_TOKEN", "x")
    assert w.app("start", "012-shop", "--context", "kind-shop").rc == 0


@pytest.mark.parametrize("how", ["flag", "env"])
def test_the_preflight_can_be_skipped(w, setup, monkeypatch, how):
    args = ["start", "012-shop", "--context", "kind-shop"]
    if how == "flag":
        args.append("--no-preflight")
    else:
        monkeypatch.setenv(appship_preflight.SWITCH, "0")
    assert w.app(*args).rc == 0 and setup["calls"] == []


def test_a_clone_naming_a_github_packages_registry_consumes_private_packages(w, setup):
    w.set_plan([(GITOPS, "gitops-app", [], ["AC-012.1"], False), ("shop-api", "service-python", [], ["AC-012.1"], False)])
    clone = w.gitops.parent / "shop-api"
    clone.mkdir(exist_ok=True)
    (clone / ".npmrc").write_text("@acme:registry=https://npm.pkg.github.com\n")
    lines = appship_preflight.problems(w.gitops, "012-shop")
    assert any("PACKAGES_READ_TOKEN" in ln for ln in lines) and any("local image build" in ln for ln in lines)


def test_the_trust_record_is_only_read(w, setup):
    f = preflight_trust.config_file()
    before = f.read_text()
    appship_preflight.problems(w.gitops, "012-shop")
    assert f.read_text() == before


# ---------------- a refused `component ship start` carries its reason ----------------

def test_a_refused_component_ship_start_escalates_with_its_reason_at_once(w, monkeypatch):
    import appship_sched
    started_api(w)
    clone = w.clone("shop-api")
    appship_proc.record_refusal(clone, "this repo is linked to a gitops-app, but the secret GITOPS_TOKEN is not set",
                                "gh secret set GITOPS_TOKEN -R acme/shop-api")
    monkeypatch.setattr(appship_proc, "alive", lambda pid: False)
    line = appship_sched.check_session(w.gitops, "shop-api", None)
    e = w.state()["repos"]["shop-api"]
    assert e["state"] == "escalated" and e["cause"] == "environment"
    assert "GITOPS_TOKEN is not set" in e["reason"] and "fix: gh secret set GITOPS_TOKEN" in e["reason"]
    assert "ended" not in e["reason"] and "GITOPS_TOKEN" in line
    assert len(appship_proc.SPAWNED) == 1                 # not started again: it would refuse again


def test_an_old_refusal_does_not_count(w, monkeypatch):
    import appship_sched
    started_api(w)
    clone = w.clone("shop-api")
    (appship_proc._refused_file(clone)).write_text(json.dumps({"at": "2020-01-01T00:00:00", "error": "old"}))
    monkeypatch.setattr(appship_proc, "alive", lambda pid: False)
    assert "started again" in appship_sched.check_session(w.gitops, "shop-api", None)


def test_component_ship_start_records_its_refusal_only_in_a_system_ship_session(tmp_path, monkeypatch):
    import core
    import subprocess
    repo = tmp_path / "r"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)

    def refuse(*a, **k):
        raise core.PlatformError("the secret GITOPS_TOKEN is not set", hint="gh secret set GITOPS_TOKEN -R acme/r")
    monkeypatch.setattr(ship, "start_plain", refuse)
    with pytest.raises(core.PlatformError):
        ship.main(["--repo", str(repo), "start", "7"])
    assert appship_proc.refusal(repo, None) is None
    monkeypatch.setenv("CPLAT_SYSTEM_DIR", str(tmp_path))
    with pytest.raises(core.PlatformError):
        ship.main(["--repo", str(repo), "start", "7"])
    assert "GITOPS_TOKEN is not set; fix: gh secret set GITOPS_TOKEN -R acme/r" in appship_proc.refusal(repo, None)
    monkeypatch.setattr(ship, "start_plain", lambda *a, **k: 0)
    assert ship.main(["--repo", str(repo), "start", "7"]) == 0
    assert appship_proc.refusal(repo, None) is None


# ---------------- the kube context refusal names the local cluster ----------------

def test_no_kube_context_suggests_the_local_cluster(w, monkeypatch):
    monkeypatch.setattr(appship_state, "run", lambda *a, **k: type("P", (), {"returncode": 1, "stdout": "", "stderr": ""})())
    with pytest.raises(Exception) as e:
        appship_state.resolve_context(w.gitops, None)
    assert "devbox run cluster-up" in e.value.hint
