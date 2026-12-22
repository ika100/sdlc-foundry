"""Spec 235 acceptance tests: the token check every holder of a platform token runs (AC-235.1: tokens.yml and token-check.sh per
template, the run store's cplat-tokens.yml installed by `cplat runs init`) and the 401 line of the template steps (AC-235.8:
pin-dev, the Service-ref check, the contract pins, the systems check). Fully offline: fake `gh` / `uv` on PATH, GitHub as a
fake HTTP server on 127.0.0.1."""
import json
import os
import re
import shutil
import stat
import subprocess
import sys
from pathlib import Path

import pytest
import shapes
import yaml

import core
import runs
from test_runs import clock, mem, quiet_doctor, store  # noqa: F401  (fixtures)
from waiting import with_prelude

ROOT = core.PLATFORM_ROOT
TEMPLATES = ROOT / "templates"
SECRETS_OF = {
    "gitops-app": ["SERVICE_REPOS_READ_TOKEN", "ALERTS_TOKEN"],
    "cluster-gitops": ["SYSTEMS_TOKEN"],
    **{t: ["GITOPS_TOKEN"] for t in ("service-python", "service-go", "service-java", "service-dotnet", "service-typescript", "web-nextjs")},
}
COMPONENTS = [t for t, s in SECRETS_OF.items() if s == ["GITOPS_TOKEN"]]
ASSET = ROOT / "scripts" / "cplat" / "assets" / "workflows" / "cplat-tokens.yml"
TOKENS_WORKFLOW = ".github/workflows/cplat-tokens.yml"


def unescape(text: str) -> str:
    """service-python renders every file: undo the Jinja escape of GitHub's expression braces."""
    return text.replace("${{ '{{' }}", "${{").replace("{{ '}}' }}", "}}")


def load(path: Path) -> dict:
    return yaml.safe_load(shapes.drop_migrations(unescape(path.read_text())))


def triggers(doc):
    return doc.get("on", doc.get(True))


# ---------------- AC-235.1: tokens.yml in every holder ----------------

@pytest.mark.parametrize("template", sorted(SECRETS_OF))
def test_the_template_runs_the_token_check_daily_at_0500_and_by_hand(template):  # AC-235.1
    path = TEMPLATES / template / ".github" / "workflows" / "tokens.yml"
    assert path.is_file(), f"missing template file: {path.relative_to(ROOT)}"
    doc = load(path)
    on = triggers(doc)
    assert on["schedule"] == [{"cron": "0 5 * * *"}] and "workflow_dispatch" in on
    assert doc["permissions"] == {"contents": "read", "issues": "write"}
    assert doc["concurrency"]["cancel-in-progress"] is False


@pytest.mark.parametrize("template", sorted(SECRETS_OF))
def test_the_template_passes_exactly_the_secrets_it_holds(template):  # AC-235.1
    path = TEMPLATES / template / ".github" / "workflows" / "tokens.yml"
    assert path.is_file(), f"missing template file: {path.relative_to(ROOT)}"
    doc = load(path)
    (job,) = doc["jobs"].values()
    run_steps = [st for st in job["steps"] if "token-check.sh" in st.get("run", "")]
    assert len(run_steps) == 1
    step = run_steps[0]
    secrets = SECRETS_OF[template]
    env = step["env"]
    assert env["GH_TOKEN"] == "${{ github.token }}"
    for name in secrets:
        assert env[name] == f"${{{{ secrets.{name} }}}}"
    other = {k for k in env if k not in ("GH_TOKEN", "PLATFORM_APP_ID", "PLATFORM_APP_PRIVATE_KEY", *secrets)}  # App env: spec 242
    assert not other, f"unexpected env: {other}"
    assert step["run"].split() == ["bash", "scripts/token-check.sh", *secrets]
    uses = [st["uses"] for st in job["steps"] if "uses" in st]
    assert any(u.startswith("actions/checkout@") for u in uses)


@pytest.mark.parametrize("template", sorted(SECRETS_OF))
def test_every_holder_has_the_same_token_check_script(template):  # AC-235.1
    source = TEMPLATES / "gitops-app" / "scripts" / "token-check.sh"
    copy = TEMPLATES / template / "scripts" / "token-check.sh"
    assert source.is_file() and copy.is_file(), f"missing template file: {copy.relative_to(ROOT)}"
    assert copy.read_text() == source.read_text()


@pytest.mark.parametrize("template", sorted(SECRETS_OF))
def test_the_token_files_are_not_project_owned_so_platform_update_delivers_them(template):  # AC-235.1
    import fnmatch
    answers = yaml.safe_load((TEMPLATES / template / "copier.yml").read_text())
    skip = answers.get("_skip_if_exists", [])
    for rel in (".github/workflows/tokens.yml", "scripts/token-check.sh"):
        hit = [p for p in skip if p == rel or fnmatch.fnmatch(rel, p) or (p.endswith("/**") and rel.startswith(p[:-2]))]
        assert not hit, f"{template}: {rel} is in _skip_if_exists ({hit}), so /platform:update would not deliver it"
        assert (TEMPLATES / template / rel).is_file(), f"missing template file delivered by update: {template}/{rel}"


def _fake_uv(bin_dir: Path, log: Path):
    uv = bin_dir / "uv"
    uv.write_text(with_prelude(f'#!{sys.executable}\nimport json, sys\nopen({str(log)!r}, "a").write(json.dumps(sys.argv[1:]) + "\\n")\n'))
    uv.chmod(uv.stat().st_mode | stat.S_IEXEC)


def _script(tmp_path, monkeypatch, *, platform_has_tokens: bool, args=("GITOPS_TOKEN",)):
    bin_dir, repo, platform = tmp_path / "bin", tmp_path / "repo", tmp_path / "platform"
    for d in (bin_dir, repo, platform / "scripts" / "cplat"):
        d.mkdir(parents=True, exist_ok=True)
    (platform / "scripts" / "cplat" / "cplat.py").write_text("")
    if platform_has_tokens:
        (platform / "scripts" / "cplat" / "tokens.py").write_text("")
    log = tmp_path / "uv.log"
    log.touch()
    _fake_uv(bin_dir, log)
    env = {**os.environ, "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}", "TOKENS_PLATFORM": str(platform)}
    p = subprocess.run(["bash", str(TEMPLATES / "gitops-app" / "scripts" / "token-check.sh"), *args], cwd=repo, env=env,
                       capture_output=True, text=True, timeout=60)
    return p, [json.loads(ln) for ln in log.read_text().splitlines()], platform


def test_token_check_sh_runs_cplat_tokens_check_for_each_secret(tmp_path, monkeypatch):  # AC-235.1
    p, calls, platform = _script(tmp_path, monkeypatch, platform_has_tokens=True, args=("SERVICE_REPOS_READ_TOKEN", "ALERTS_TOKEN"))
    assert p.returncode == 0, p.stderr
    (call,) = calls
    assert call[-8:] == ["tokens", "check", "--repo-dir", ".", "--secret", "SERVICE_REPOS_READ_TOKEN", "--secret", "ALERTS_TOKEN"]
    assert str(platform / "scripts" / "cplat" / "cplat.py") in call


def test_token_check_sh_says_so_when_the_platform_has_no_token_check(tmp_path, monkeypatch):  # AC-235.1
    p, calls, _ = _script(tmp_path, monkeypatch, platform_has_tokens=False)
    assert p.returncode == 0 and calls == []
    assert "has no token check (spec 235); run /platform:update" in p.stdout + p.stderr


# ---------------- AC-235.1: the run store ----------------

def asset():
    return yaml.safe_load(ASSET.read_text())


def test_the_run_store_asset_checks_the_retro_token_daily():  # AC-235.1
    assert ASSET.is_file(), "missing file: scripts/cplat/assets/workflows/cplat-tokens.yml"
    doc = asset()
    on = triggers(doc)
    assert on["schedule"] == [{"cron": "0 5 * * *"}] and "workflow_dispatch" in on
    assert doc["permissions"] == {"contents": "read", "issues": "write"}
    (job,) = doc["jobs"].values()
    assert "self-hosted" in job["runs-on"] and "CI_RUNNER" in job["runs-on"]
    text = ASSET.read_text()
    assert "__PLATFORM_REPO__" in text and "RETRO_GH_TOKEN: ${{ secrets.RETRO_GH_TOKEN }}" in text and "GH_TOKEN: ${{ github.token }}" in text
    (step,) = [st for st in job["steps"] if "tokens check" in st.get("run", "")]
    assert "--secret RETRO_GH_TOKEN" in step["run"] and "platform/scripts/cplat/cplat.py" in step["run"]


def test_runs_init_adds_the_token_workflow_to_a_new_store(mem, monkeypatch, capsys):  # AC-235.1
    monkeypatch.setattr(runs, "open_store", lambda slug: mem)
    monkeypatch.setenv("CPLAT_FEEDBACK_REPO", "acme/platform")
    assert runs.main(["init", "acme/runs"]) == 0
    out = capsys.readouterr().out
    assert TOKENS_WORKFLOW in mem.files and "token check: added .github/workflows/cplat-tokens.yml (daily 05:00 UTC)" in out
    text = mem.files[TOKENS_WORKFLOW]
    assert "__PLATFORM_REPO__" not in text and "acme/platform" in text
    assert yaml.safe_load(text)["jobs"]


def test_runs_init_adds_only_the_token_workflow_to_a_store_that_has_the_retro(mem, monkeypatch, capsys):  # AC-235.1
    mem.files["runs/2026/10/20/a.json"] = "{}\n"
    mem.files[".github/workflows/cplat-retro.yml"] = "name: retro edited by hand\n"
    monkeypatch.setattr(runs, "open_store", lambda slug: mem)
    assert runs.main(["init", "acme/runs"]) == 0
    assert mem.files[".github/workflows/cplat-retro.yml"] == "name: retro edited by hand\n"
    assert TOKENS_WORKFLOW in mem.files and "token check: added" in capsys.readouterr().out


def test_runs_init_leaves_an_existing_token_workflow_alone(mem, monkeypatch, capsys):  # AC-235.1
    mem.files[".github/workflows/cplat-retro.yml"] = "name: retro edited by hand\n"
    mem.files[TOKENS_WORKFLOW] = "name: tokens edited by hand\n"
    monkeypatch.setattr(runs, "open_store", lambda slug: mem)
    assert runs.main(["init", "acme/runs"]) == 0
    out = capsys.readouterr().out
    assert mem.puts == [] and mem.files[TOKENS_WORKFLOW] == "name: tokens edited by hand\n"
    assert "token check: present (" in out
    assert runs.main(["init", "acme/runs"]) == 0 and mem.puts == []


def test_a_rejected_token_workflow_write_does_not_fail_init(mem, monkeypatch, capsys):  # AC-235.1
    mem.reject = True
    monkeypatch.setattr(runs, "open_store", lambda slug: mem)
    assert runs.main(["init", "acme/runs"]) == 0
    assert TOKENS_WORKFLOW not in mem.files
    assert ASSET.is_file(), "missing file: scripts/cplat/assets/workflows/cplat-tokens.yml"
    assert "token check" in capsys.readouterr().out                      # the attempt was made and reported, not skipped silently


# ---------------- AC-235.8: pin-dev in the component templates ----------------

LINE_GITOPS = ("::error::GITOPS_TOKEN was rejected by GitHub (expired or invalid): renew it with gh secret set GITOPS_TOKEN "
               "-R acme/shop-api")


def pin_dev_script(template: str) -> str:
    doc = load(TEMPLATES / template / ".github" / "workflows" / "ci.yml")
    for job in doc["jobs"].values():
        for st in job.get("steps", []):
            if "dispatches" in st.get("run", ""):
                return st["run"]
    raise AssertionError(f"no pin-dev step in {template}")


def run_pin_dev(template, tmp_path, gh_exit, gh_message):
    bin_dir, repo = tmp_path / "bin", tmp_path / "repo"
    bin_dir.mkdir()
    repo.mkdir()
    (repo / ".platform-app.yml").write_text("apps:\n  - acme/shop-gitops\n")
    gh = bin_dir / "gh"
    body = f'#!{sys.executable}\nimport sys\n'
    if gh_exit:
        body += f'print({gh_message!r}, file=sys.stderr)\nsys.exit({gh_exit})\n'
    gh.write_text(with_prelude(body))
    gh.chmod(gh.stat().st_mode | stat.S_IEXEC)
    env = {**os.environ, "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}", "GH_TOKEN": "tok", "SERVICE": "shop-api",
           "GITHUB_SHA": "a" * 40, "GITHUB_REPOSITORY": "acme/shop-api", "GITHUB_ACTIONS": "true"}
    p = subprocess.run(["bash", "-e", "-c", pin_dev_script(template)], cwd=repo, env=env, capture_output=True, text=True, timeout=60)
    return p, p.stdout + p.stderr


@pytest.mark.parametrize("template", COMPONENTS)
def test_pin_dev_names_the_secret_on_a_401_and_keeps_the_exit_status(template, tmp_path):  # AC-235.8
    p, out = run_pin_dev(template, tmp_path, 4, "gh: Bad credentials (HTTP 401)")
    assert out.count(LINE_GITOPS) == 1, out
    assert "Bad credentials (HTTP 401)" in out                 # gh's own message is still printed
    assert p.returncode == 4                                     # gh's status, as without the line


@pytest.mark.parametrize("template", COMPONENTS)
def test_pin_dev_prints_no_line_for_another_failure_and_the_same_status(template, tmp_path):  # AC-235.8
    p, out = run_pin_dev(template, tmp_path, 4, "gh: Not Found (HTTP 404)")
    assert "was rejected by GitHub" not in out and "Not Found (HTTP 404)" in out and p.returncode == 4
    (tmp_path / "again").mkdir()
    p, out = run_pin_dev(template, tmp_path / "again", 4, "gh: Bad credentials (HTTP 401)")   # positive control: a 401 prints the line
    assert out.count(LINE_GITOPS) == 1 and p.returncode == 4


@pytest.mark.parametrize("template", COMPONENTS)
def test_pin_dev_prints_no_line_when_it_works(template, tmp_path):  # AC-235.8
    p, out = run_pin_dev(template, tmp_path, 0, "")
    assert p.returncode == 0 and "was rejected by GitHub" not in out and "asked acme/shop-gitops to pin dev to shop-api:sha-" in out
    (tmp_path / "again").mkdir()
    p, out = run_pin_dev(template, tmp_path / "again", 4, "gh: Bad credentials (HTTP 401)")   # positive control: a 401 prints the line
    assert out.count(LINE_GITOPS) == 1 and p.returncode == 4


# ---------------- AC-235.8: the Service-ref check (check-service-crds.py) ----------------

from test_service_crds import SCRIPT as CRDS_SCRIPT, TOKEN, Fake as CrdsFake, component, gitops, write  # noqa: E402,F401  (fixture)

LINE_READ = ("::error::SERVICE_REPOS_READ_TOKEN was rejected by GitHub (expired or invalid): renew it with gh secret set "
             "SERVICE_REPOS_READ_TOKEN -R acme/shop-gitops")


def run_crds(root, url, *, actions=True):
    env = {k: v for k, v in os.environ.items() if not k.startswith(("GITHUB_", "PR_BODY", "SERVICE_REPOS"))}
    env.update(PR_BODY="Service-ref: acme/shop-api@feature/x", SERVICE_REPOS_READ_TOKEN=TOKEN, GITHUB_API_URL=url)
    if actions:
        env.update(GITHUB_ACTIONS="true", GITHUB_REPOSITORY="acme/shop-gitops")
    p = subprocess.run(["uv", "run", "scripts/check-service-crds.py"], cwd=root, env=env, capture_output=True, text=True, timeout=120)
    return p, p.stdout + p.stderr


def test_the_service_ref_check_names_the_secret_on_a_401(gitops):  # AC-235.8
    write(gitops, "applications/shop/pkg/a.yaml", component("a"))
    with CrdsFake() as fake:
        fake.status[""] = 401
        p, out = run_crds(gitops, fake.url)
        quiet, out_quiet = run_crds(gitops, fake.url, actions=False)
    assert out.count(LINE_READ) == 1, out
    assert p.returncode != 0 and p.returncode == quiet.returncode            # the status is the one without the line
    assert "was rejected by GitHub" not in out_quiet                          # the secret name means nothing on a laptop
    assert TOKEN not in out


def test_the_service_ref_check_prints_no_line_for_a_404_or_a_good_run(gitops):  # AC-235.8
    write(gitops, "applications/shop/pkg/a.yaml", component("a"))
    with CrdsFake() as fake:
        p, out = run_crds(gitops, fake.url)
        assert p.returncode == 0 and "was rejected by GitHub" not in out
        fake.status["/branches/feature%2Fx"] = 404
        fake.status["/branches/feature/x"] = 404
        fake.status["/repos/acme/shop-api"] = 404
        p, out = run_crds(gitops, fake.url)
    assert p.returncode != 0 and "was rejected by GitHub" not in out
    with CrdsFake() as fake:                                             # positive control: a 401 prints the line
        fake.status[""] = 401
        p, out = run_crds(gitops, fake.url)
    assert out.count(LINE_READ) == 1, out


# ---------------- AC-235.8: the contract pins check (check-contract-pins.py) ----------------

from test_110_pins import Fake as PinsFake, gitops as pins_gitops, pin  # noqa: E402,F401  (fixture)


class Pins401(PinsFake):
    def handle(self, raw):
        return 401, {"message": "Bad credentials"}


def run_pins(root, fake, *, actions=True):
    env = {k: v for k, v in os.environ.items() if not k.startswith(("GITHUB_", "SERVICE_REPOS", "BASE_REF"))}
    env.update(BASE_REF="main", GITHUB_API_URL=fake.url, GITHUB_STEP_SUMMARY=str(root.parent / "summary.md"), SERVICE_REPOS_READ_TOKEN=TOKEN)
    if actions:
        env.update(GITHUB_ACTIONS="true", GITHUB_REPOSITORY="acme/shop-gitops")
    p = subprocess.run(["uv", "run", "scripts/check-contract-pins.py"], cwd=root, env=env, capture_output=True, text=True, timeout=180)
    return p, p.stdout + p.stderr


def test_the_contract_pins_check_names_the_secret_once_on_a_401(pins_gitops):  # AC-235.8
    pin(pins_gitops, "todo-api")
    pin(pins_gitops, "todo-web")
    with Pins401() as fake:
        p, out = run_pins(pins_gitops, fake)
        quiet, out_quiet = run_pins(pins_gitops, fake, actions=False)
    assert out.count(LINE_READ) == 1, out
    assert p.returncode == 1 and quiet.returncode == 1
    assert "was rejected by GitHub" not in out_quiet and TOKEN not in out


def test_the_contract_pins_check_prints_no_line_for_a_404(pins_gitops):  # AC-235.8
    pin(pins_gitops, "todo-api")
    with PinsFake() as fake:
        p, out = run_pins(pins_gitops, fake)
    assert p.returncode == 1 and "was rejected by GitHub" not in out
    with Pins401() as fake:                                              # positive control: a 401 prints the line
        p, out = run_pins(pins_gitops, fake)
    assert out.count(LINE_READ) == 1, out


# ---------------- AC-235.8: the systems check of a cluster repo ----------------

from cluster_fixtures import base, cluster_repo, render_ok, script, stubs, sys_doc, system_repo, write_cluster  # noqa: E402,F401

ALPHA, BETA = "acme/alpha-gitops", "acme/beta-gitops"
LINE_SYSTEMS = ("::error::SYSTEMS_TOKEN was rejected by GitHub (expired or invalid): renew it with gh secret set SYSTEMS_TOKEN "
                "-R acme/home")


@pytest.fixture()
def cluster(shared_renders, tmp_path, monkeypatch):
    repo = cluster_repo(shared_renders, tmp_path)
    s = stubs(tmp_path, monkeypatch)
    (repo / ".platform-version").write_text("platform: 5.1.0\n")
    write_cluster(repo, base(operators=[], systems={"alpha": {"repo": ALPHA}, "beta": {"repo": BETA}}))
    render_ok(repo, repo.joinpath("cluster.yaml").read_text())
    return repo, s


def reject_clones(bin_dir: Path, message: str):
    gh = bin_dir / "gh"
    gh.write_text(with_prelude(f'#!{sys.executable}\nimport sys\nprint({message!r}, file=sys.stderr)\nsys.exit(1)\n'))


def check_systems(repo, *, actions=True):
    env = {"GITHUB_ACTIONS": "true", "GITHUB_REPOSITORY": "acme/home"} if actions else {"GITHUB_ACTIONS": "", "GITHUB_REPOSITORY": ""}
    p = script(repo, "check.py", env=env)
    return p, p.stdout + p.stderr


def test_the_systems_check_names_the_secret_once_per_run_on_a_401(cluster):  # AC-235.8
    repo, s = cluster
    reject_clones(s["bin"], "gh: Bad credentials (HTTP 401)")
    p, out = check_systems(repo)
    quiet, out_quiet = check_systems(repo, actions=False)
    assert out.count(LINE_SYSTEMS) == 1, out                    # two systems, one line
    assert p.returncode == 1 and quiet.returncode == 1
    assert f"ERROR: alpha: cannot read {ALPHA}" in out and f"ERROR: beta: cannot read {BETA}" in out
    assert "was rejected by GitHub" not in out_quiet


def test_the_systems_check_prints_no_line_for_another_clone_failure(cluster):  # AC-235.8
    repo, s = cluster
    p, out = check_systems(repo)                                 # the stub gh finds no fixture: not found, not a 401
    assert p.returncode == 1 and "was rejected by GitHub" not in out
    reject_clones(s["bin"], "gh: Bad credentials (HTTP 401)")    # positive control: a 401 prints the line once
    p, out = check_systems(repo)
    assert out.count(LINE_SYSTEMS) == 1, out
