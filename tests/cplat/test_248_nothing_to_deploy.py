"""Spec 248 acceptance tests: a system with nothing to deploy is quiet (AC-248.3), and a library with `.platform-app.yml` behaves
as a 5.x library without the file (AC-248.4).

Contract: docs/specs/248-.../design.md ("Nothing to deploy", "Library with `.platform-app.yml`"). A system of only libraries is a
hand-built system repo (a `system.yaml` of `type: library` components, the template's renderer, a git history); the renderer runs as
a script, doctor, status and the token check run in-process. A library repo is a component repo of `templates/library-python`
that names its system repo in `.platform-app.yml`; GitHub is faked with the seams the neighbouring ship tests use."""
import json
import os
import re
import shutil
import stat
import subprocess

import pytest

import core
import doctor
import gitops
import model
import secret_needs
import ship
import status
import system_fixtures as sf
import tokens
from support_248 import NOTHING, SLUG, component_repo, git, libs_doc, renderer, svc_doc, system_repo
from test_ship_checks import GITOPS, gh, repo, to_deploy  # noqa: F401  (fixtures gh and repo)
from waiting import fake_prelude

LIBS_LINE = f"{NOTHING}: libs has only libraries"
RENDER_LINE = f"{NOTHING}: libs has only libraries; no cluster, instance or pin is needed"
TOKEN_LINE = f"{NOTHING}: libs needs no deploy token"
LIBRARY_TOKEN_WHY = "the repo is a library: nothing to deploy"


@pytest.fixture()
def libs(tmp_path):
    """A system repo whose one system holds only a library, the template's renderer inside, all committed."""
    root = system_repo(tmp_path, {"libs": libs_doc()}, "libs-gitops")
    (root / "scripts").mkdir()
    shutil.copy(renderer(), root / "scripts" / "render.py")
    git(root, "add", "-A")
    git(root, "commit", "-qm", "renderer")
    return root


def lines_with(text: str, what: str) -> list[str]:
    return [ln.strip() for ln in text.splitlines() if what in ln]


# ---------------- AC-248.3: the definition ----------------

def test_a_system_of_only_libraries_deploys_nothing_and_one_with_a_service_does(tmp_path):  # AC-248.3
    only = system_repo(tmp_path / "a", {"libs": libs_doc()})
    mixed = system_repo(tmp_path / "b", {"shop": svc_doc()})
    loaded = model.load_dir(gitops.find_app(only))
    assert hasattr(loaded, "deploys"), "model.Model.deploys does not exist yet (design.md)"
    assert loaded.deploys is False
    assert model.load_dir(gitops.find_app(mixed)).deploys is True
    doc = svc_doc()
    doc["components"]["a-lib"] = {"type": "library", "lang": "python", "repo": "acme/a-lib"}
    assert model.load_dir(gitops.find_app(system_repo(tmp_path / "c", {"shop": doc}))).deploys is True


# ---------------- AC-248.3: the renderer, quality and the recipes built on it ----------------

def test_the_renderer_says_nothing_to_deploy_once_and_ends_green(libs):  # AC-248.3
    done = sf.render(libs, script=renderer())
    assert done.returncode == 0, done.stdout + done.stderr
    assert lines_with(done.stdout, NOTHING) == [RENDER_LINE]
    assert "ERROR" not in done.stderr and "WARN" not in done.stdout + done.stderr
    again = sf.render(libs, "--check", script=renderer())
    assert again.returncode == 0, again.stdout + again.stderr
    assert lines_with(again.stdout, NOTHING) == [RENDER_LINE]


def recipe(name: str) -> str:
    """The shell line of a recipe of the system template's devbox.json, `devbox run <other>` steps resolved."""
    scripts = json.loads((sf.ROOT / "templates" / "system" / "devbox.json").read_text())["shell"]["scripts"]
    line = scripts[name]
    while line.startswith("devbox run "):
        line = scripts[line.removeprefix("devbox run ").strip()]
    return line


def test_quality_of_a_system_of_only_libraries_ends_green(libs):  # AC-248.3
    """`devbox run quality` (= validate: render --check, plan validate, label check, kustomize/kubeconform loops with the
    "0 resources" gate, policies), run as the recipe's own shell line with the template's scripts, on a system of one library."""
    shutil.copytree(sf.ROOT / "templates" / "system" / "scripts", libs / "scripts", dirs_exist_ok=True,
                    ignore=shutil.ignore_patterns("__pycache__"))
    first = sf.render(libs, script=renderer())                     # a created system repo is rendered once, like `devbox run render`
    assert first.returncode == 0, first.stdout + first.stderr
    # kubeconform is a devbox package of the system repo, not of this checkout: a stand-in that only counts the documents a file
    # holds and prints kubeconform's summary line, so the recipe's own resource count and its "0 resources" gate run for real.
    bin_dir = libs.parent / "tool-bin"
    bin_dir.mkdir()
    stub = bin_dir / "kubeconform"
    stub.write_text(f"#!/bin/sh\n{fake_prelude('sh')}\nfile=''\nfor a in \"$@\"; do file=\"$a\"; done\n"
                    "n=$(grep -c '^kind:' \"$file\")\necho \"Summary: $n resources found in 1 file - Valid: $n, Invalid: 0, Errors: 0, Skipped: 0\"\n")
    stub.chmod(stub.stat().st_mode | stat.S_IXUSR)
    policy = bin_dir / "kyverno"                                    # the policy gate needs the CLI present; a system of libraries has no workload to apply it to
    policy.write_text(f'#!/bin/sh\n{fake_prelude("sh")}\necho \'kyverno must not be called: a system of libraries has no workload\' >&2\nexit 1\n')
    policy.chmod(policy.stat().st_mode | stat.S_IXUSR)
    for name in ("quality", "test-fast", "validate"):
        done = subprocess.run(["bash", "-c", recipe(name)], cwd=libs, capture_output=True, text=True,
                              env={**os.environ, "GATE_NAME": name, "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}"})
        out = done.stdout + done.stderr
        assert done.returncode == 0, f"{name}: {out}"
        assert "checked nothing" not in out, f"{name}: {out}"
        assert "ERROR" not in out and "WARN" not in out, f"{name}: {out}"
        assert NOTHING in out or name == "test-fast", f"{name}: {out}"


# ---------------- AC-248.3: doctor ----------------

def kubectl_known(monkeypatch):
    monkeypatch.setattr(doctor.shutil, "which", lambda t: f"/bin/{t}")
    monkeypatch.setattr(doctor.settings, "kube_context", lambda r: ("k3d-libs", "user"))
    monkeypatch.setattr(doctor, "_contexts", lambda: set())          # a cluster the doctor would warn about


def test_the_doctor_has_one_deploy_row_and_no_cluster_rows(libs, tmp_path, monkeypatch):  # AC-248.3
    kubectl_known(monkeypatch)
    rows = doctor.check_kube_envs(libs)
    assert [(r["status"], r["name"], r["detail"]) for r in rows] == [("ok", "deploy", LIBS_LINE)]
    shop = doctor.check_kube_envs(system_repo(tmp_path, {"shop": svc_doc()}))      # a system with a service still has a row per environment
    assert shop and all(r["name"].startswith("kube:") and r["status"] == "warn" for r in shop)


def test_a_whole_doctor_run_has_no_warning_or_failure_for_the_idle_parts(libs, monkeypatch):  # AC-248.3
    import doctor_app
    import doctor_packages
    import gates
    import notify_config
    kubectl_known(monkeypatch)
    for name in ("check_tools", "check_gh", "check_docker", "check_kube", "plugin_rows", "check_platform_source", "check_session",
                 "check_migration", "check_repo", "check_retro_schedule", "check_ci_runner"):
        monkeypatch.setattr(doctor, name, lambda *a, **k: [])
    monkeypatch.setattr(doctor, "check_run_store", lambda: doctor.check(doctor.OK, "run store", "stub"))
    monkeypatch.setattr(doctor_app, "check_app", lambda repo: [])
    monkeypatch.setattr(doctor_packages, "check_packages_token", lambda repo: [])
    monkeypatch.setattr(gates, "check_gates", lambda repo: [])
    monkeypatch.setattr(notify_config, "doctor_checks", lambda: [])
    monkeypatch.setattr(ship, "secret_names", lambda repo: [])      # no secret is set anywhere
    rows = doctor._all_checks(libs)
    assert [r for r in rows if r["status"] in ("warn", "fail")] == []
    assert not [r for r in rows if r["name"].startswith("kube:") or r["name"].startswith("secret ")]
    assert [r["detail"] for r in rows if NOTHING in r["detail"]] == [LIBS_LINE]


# ---------------- AC-248.3: the secrets a system repo needs ----------------

def test_a_system_of_libraries_needs_no_deploy_secret(libs, tmp_path):  # AC-248.3
    for name in ("GITOPS_TOKEN", "SERVICE_REPOS_READ_TOKEN", "ALERTS_TOKEN"):
        assert secret_needs.is_needed(name, libs, "github.com") is False, name
    shop = system_repo(tmp_path / "shop", {"shop": svc_doc()})
    assert secret_needs.is_needed("SERVICE_REPOS_READ_TOKEN", shop, "github.com") is True


def test_the_token_check_says_nothing_to_deploy_once_before_its_other_lines(libs, capsys, monkeypatch):  # AC-248.3
    for name in ("GITOPS_TOKEN", "SERVICE_REPOS_READ_TOKEN", "ALERTS_TOKEN"):
        monkeypatch.delenv(name, raising=False)
    capsys.readouterr()
    rc = tokens.main(["check", "--secret", "GITOPS_TOKEN", "--secret", "SERVICE_REPOS_READ_TOKEN", "--secret", "ALERTS_TOKEN",
                      "--repo-dir", str(libs), "--repo", "acme/libs-gitops"])
    seen = capsys.readouterr()
    out = seen.out
    assert rc == 0, out
    assert lines_with(out, NOTHING) == [TOKEN_LINE]
    assert out.splitlines()[0].strip() == TOKEN_LINE
    assert not [ln for ln in (out + seen.err).splitlines() if re.search(r"warn", ln, re.I)], out + seen.err


# ---------------- AC-248.3: system status ----------------

def shim_tools(tmp_path, monkeypatch, tools):
    """Shims for `tools` first on PATH: each logs its call into the returned log and fails. A tool that must not be called leaves
    the log absent."""
    bin_dir, log = tmp_path / "shim-bin", tmp_path / "shim-calls.log"
    bin_dir.mkdir(exist_ok=True)
    for tool in tools:
        shim = bin_dir / tool
        shim.write_text(f'#!/bin/sh\n{fake_prelude("sh")}\necho "{tool} $*" >> "{log}"\nexit 1\n')
        shim.chmod(shim.stat().st_mode | stat.S_IXUSR)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '')}")
    return log


def forbid_cluster_reads(tmp_path, monkeypatch):
    return shim_tools(tmp_path, monkeypatch, ("kubectl", "argocd", "helm"))


def test_the_status_says_nothing_to_deploy_and_lists_the_components(libs, tmp_path, capsys, monkeypatch):  # AC-248.3
    calls = forbid_cluster_reads(tmp_path, monkeypatch)
    capsys.readouterr()
    assert status.main(["--repo-dir", str(libs)]) == 0
    seen = capsys.readouterr()
    out = seen.out
    assert lines_with(out, NOTHING) == [LIBS_LINE]
    assert "retry-lib" in out
    assert not re.search(r"\b(dev|staging|prod)\b", out), out          # no instance table: no environment column
    assert not re.search(r"warn", out + seen.err, re.I), out + seen.err
    assert not calls.exists(), calls.read_text()                       # a system with nothing to deploy reads no cluster


def test_the_status_json_says_the_system_does_not_deploy(libs, tmp_path, capsys, monkeypatch):  # AC-248.3
    calls = forbid_cluster_reads(tmp_path, monkeypatch)
    capsys.readouterr()
    assert status.main(["--repo-dir", str(libs), "--json"]) == 0
    doc = json.loads(capsys.readouterr().out)
    assert doc.get("system") == "libs" and doc.get("deploys") is False and doc.get("instances") == []
    assert "retry-lib" in [c if isinstance(c, str) else c.get("name") for c in doc["components"]]
    assert not calls.exists(), calls.read_text()


# ---------------- AC-248.4: a library that names its system repo ----------------

def lib(tmp_path, link=SLUG):
    return component_repo(tmp_path, "retry-lib", "library-python", link=link)


def test_a_library_with_the_link_file_deploys_to_nothing(tmp_path):  # AC-248.4
    assert ship.gitops_apps(lib(tmp_path)) == [SLUG]                  # the file is read as before ("which system?")
    deploy_targets = getattr(ship, "deploy_targets", None)
    assert deploy_targets, "ship.deploy_targets does not exist yet (design.md)"
    assert deploy_targets(lib(tmp_path / "a")) == []
    assert deploy_targets(component_repo(tmp_path / "b", "shop-api", "service-go")) == [SLUG]
    assert deploy_targets(component_repo(tmp_path / "c", "retry-lib", "library-python", link=None)) == []
    bare = tmp_path / "d"
    bare.mkdir()
    (bare / ".platform-app.yml").write_text(f"gitops_apps:\n  - {SLUG}\n")
    assert deploy_targets(bare) == [SLUG]                              # a shape that cannot be resolved keeps its links


def test_a_library_needs_no_gitops_token_and_is_not_refused_for_one(tmp_path, monkeypatch):  # AC-248.4
    repo_ = lib(tmp_path)
    monkeypatch.setattr(ship, "secret_names", lambda r: [])            # no secret is set, the organization has none either
    assert ship.missing_gitops_token(repo_) is False
    assert secret_needs.is_needed("GITOPS_TOKEN", repo_, "github.com") is False
    assert [r for r in doctor.check_gitops_token(repo_) if r["status"] == "fail"] == []
    service = component_repo(tmp_path / "svc", "shop-api", "service-go")
    assert ship.missing_gitops_token(service) is True                  # control: a deployable component still needs it
    assert secret_needs.is_needed("GITOPS_TOKEN", service, "github.com") is True


def test_the_token_checks_of_a_library_have_no_deployment_target(tmp_path, monkeypatch, capsys):  # AC-248.4
    repo_ = lib(tmp_path)
    assert tokens.SECRETS["GITOPS_TOKEN"].target(repo_, "acme/retry-lib") == (None, LIBRARY_TOKEN_WHY)
    assert tokens.SECRETS["GITOPS_TOKEN"].target(component_repo(tmp_path / "svc", "shop-api", "service-go"), "acme/shop-api") == (SLUG, "")
    monkeypatch.setenv("GITOPS_TOKEN", "not-a-real-token")

    def never(*a, **k):
        raise AssertionError("the token of a library is probed against no deployment repo")
    monkeypatch.setattr(tokens, "probe", never)
    capsys.readouterr()
    assert tokens.main(["check", "--secret", "GITOPS_TOKEN", "--repo-dir", str(repo_), "--repo", "acme/retry-lib"]) == 0
    assert f"no repo to check it against ({LIBRARY_TOKEN_WHY}); skipped" in capsys.readouterr().out


class Sources:
    """The `src` of `nextbuild.collect`: it records the sources that failed."""

    def __init__(self):
        self.failed = []

    def fail(self, name, error, kinds):
        self.failed.append((name, str(error)))


def test_the_next_step_of_a_library_has_no_deploy_document(tmp_path, monkeypatch):  # AC-248.4
    import nextbuild
    import staging
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    repo_ = lib(tmp_path)
    assert ship.deploy_targets(repo_) == []                            # design.md: the decision lives in `deploy_targets`

    def find(*a, **k):
        raise AssertionError("a library with the link file is not looked up as a deployed component of its system")
    monkeypatch.setattr(staging, "_find", find)
    src = Sources()
    build = nextbuild.collect(repo_, "acme/retry-lib", "library-python", {}, [], src)
    assert "deploy" not in (build or {}), build
    assert not [f for f in src.failed if f[0] == "gitops-app"], src.failed


def test_a_library_has_no_smoke_run_against_its_system(tmp_path, monkeypatch, capsys):  # AC-248.4
    import smoke
    repo_ = lib(tmp_path)
    assert ship.deploy_targets(repo_) == []
    calls = shim_tools(tmp_path, monkeypatch, ("gh", "kubectl", "argocd", "helm"))
    monkeypatch.setattr(smoke, "record", lambda *a, **k: None)
    capsys.readouterr()
    smoke.main(["run", "--repo", str(repo_)])
    assert not calls.exists(), calls.read_text()                       # no GitHub, cluster or Argo CD call at all


def release_clone(tmp_path):
    """A library repo with `.platform-app.yml` and a real origin carrying one feature commit on main."""
    origin, root = tmp_path / "o.git", tmp_path / "retry-lib"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(origin)], check=True)
    subprocess.run(["git", "clone", "-q", str(origin), str(root)], check=True, capture_output=True)
    (root / ".copier-answers.yml").write_text("_src_path: gh:ika100/sdlc-foundry/templates/library-python\nproject_name: retry-lib\ngithub_org: acme\n")
    (root / ".platform-version").write_text(f"platform: {core.platform_version()}\nshape: library-python\nref: main\n")
    (root / ".platform-app.yml").write_text(f"gitops_apps:\n  - {SLUG}\n")
    (root / "pyproject.toml").write_text('[project]\nname = "retry-lib"\nversion = "0.2.1.dev0"\n')
    git(root, "add", "-A")
    git(root, "commit", "-qm", "feat: retries")
    git(root, "push", "-q", "origin", "main")
    return root


def test_a_library_with_the_link_file_is_released_from_main_like_a_5x_library(tmp_path, monkeypatch):  # AC-248.4
    import comprelease
    repo_ = release_clone(tmp_path)
    assert ship.deploy_targets(repo_) == []

    def never(*a, **k):
        raise AssertionError("a library has no staging pin to read")
    monkeypatch.setattr(comprelease, "staging_pin", never)
    got = comprelease.target(repo_)
    assert got["ok"] is True and got["verdict"] == "ready", got
    assert got["source"] == "main" and got["commit"] == got["main"] and got["staging"] is None
    assert got["subjects"] == ["feat: retries"]


def test_a_library_ship_waits_for_no_pin_pull_request_and_no_argo(repo, gh, monkeypatch):  # AC-248.4
    (repo / ".copier-answers.yml").write_text("_src_path: gh:ika100/sdlc-foundry/templates/library-python\nproject_name: shop-api\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "a library")
    gh.secrets = []                                                    # no GITOPS_TOKEN: a library is not refused for it
    to_deploy(repo)
    ok, lines = ship.deploy(repo, timeout=1800, interval=20, context=None)
    assert ok, lines
    assert "not deployable (library): nothing to deploy" in lines
    assert not [c for c in gh.calls if GITOPS in c and c[:2] in (["pr", "list"], ["pr", "create"], ["run", "list"])], gh.calls
