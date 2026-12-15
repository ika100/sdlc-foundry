"""Spec 242 acceptance tests: the template side. The workflows mint an installation token with `scripts/app-token.sh` when the repo
variable `PLATFORM_APP_ID` is set (AC-242.3, AC-242.4), keep the old token path when it is not (AC-242.5), and the daily token
check of every holder gets the App credentials (AC-242.8).

Workflows are parsed as YAML (the Jinja escapes of the rendered templates undone); the token expression of each step is evaluated
for a repo with and without the App. `app-token.sh` runs against a fake `uv` and a fake platform checkout. Offline."""
import json
import os
import re
import stat
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

import core
from waiting import with_prelude

ROOT = core.PLATFORM_ROOT
TEMPLATES = ROOT / "templates"
COMPONENTS = ["service-python", "service-go", "service-java", "service-dotnet", "service-typescript", "web-nextjs"]
HOLDERS = [*COMPONENTS, "gitops-app", "cluster-gitops"]
MINTING = [*HOLDERS, "library-python"]
MINT_IF = "vars.PLATFORM_APP_ID != ''"


def unreused(cond):
    """A step `if` without the reuse form's leading `env.REUSED != 'true' && ` (spec 255) and the parentheses around the rest."""
    prefix = "env.REUSED != 'true' && "
    cond = str(cond)
    if cond.startswith(prefix):
        cond = cond[len(prefix):]
        if cond.startswith("(") and cond.endswith(")"):
            cond = cond[1:-1]
    return cond



def unescape(text: str) -> str:
    return text.replace("${{ '{{' }}", "${{").replace("{{ '}}' }}", "}}")


def load(template: str, workflow: str) -> dict:
    path = TEMPLATES / template / ".github" / "workflows" / workflow
    assert path.is_file(), f"missing template file: {path.relative_to(ROOT)}"
    return yaml.safe_load(unescape(path.read_text()))


def evaluate(expr: str, *, app_id: str, token: str, secrets: dict[str, str]):
    """The value of a GitHub expression made of `&&`, `||`, `vars.PLATFORM_APP_ID != ''`, steps.app.outputs.token, secrets.X, github.token."""
    m = re.fullmatch(r"\$\{\{\s*(.*?)\s*\}\}", expr.strip(), re.S)
    assert m, f"not a single expression: {expr!r}"
    py = re.sub(r"vars\.PLATFORM_APP_ID\s*!=\s*''", repr(bool(app_id)), m.group(1))
    py = py.replace("steps.app.outputs.token", repr(token)).replace("github.token", repr("ghs_builtin"))
    py = re.sub(r"secrets\.(\w+)", lambda x: repr(secrets.get(x.group(1), "")), py)
    py = py.replace("&&", " and ").replace("||", " or ")
    return eval(py, {"__builtins__": {}}, {})  # noqa: S307 - a test of our own template text


# (templates, workflow, job or None, env var, purpose, old secrets, what the old expression gives with no secret, consumers)
TARGETS = [
    (COMPONENTS, "ci.yml", "pin-dev", "GH_TOKEN", "pin-dev", {"GITOPS_TOKEN"}, "", 1),
    (["gitops-app"], "ci.yml", None, "SERVICE_REPOS_READ_TOKEN", "service-repos", {"SERVICE_REPOS_READ_TOKEN"}, "ghs_builtin", 2),
    (["gitops-app"], "alerts.yml", None, "ALERTS_TOKEN", "alerts", {"ALERTS_TOKEN"}, "", 1),
    (["cluster-gitops"], "ci.yml", "check", "GH_TOKEN", "systems", {"SYSTEMS_TOKEN"}, "", 1),
]
CASES = [(t, *rest) for ts, *rest in TARGETS for t in ts]
IDS = [f"{c[0]}:{c[1]}:{c[4]}" for c in CASES]


def consumers(doc: dict, job: str | None, var: str):
    found = []
    for key, j in doc["jobs"].items():
        if job and key != job:
            continue
        for i, st in enumerate(j.get("steps", [])):
            if var in (st.get("env") or {}) and "app-token.sh" not in st.get("run", ""):
                found.append((j["steps"], i, st))
    return found


def mint_before(steps, i, purpose):
    mints = [(k, st) for k, st in enumerate(steps[:i]) if st.get("id") == "app"]
    assert len(mints) == 1, f"want one step with id app before step {i}"
    k, st = mints[0]
    assert (st.get("run") or "").split() == ["bash", "scripts/app-token.sh", purpose]
    return k, st


# ---------------- AC-242.3 / AC-242.4: scripts/app-token.sh ----------------

@pytest.mark.parametrize("template", MINTING)
def test_every_minting_template_has_the_same_app_token_script(template):  # AC-242.3
    source = TEMPLATES / "gitops-app" / "scripts" / "app-token.sh"
    copy = TEMPLATES / template / "scripts" / "app-token.sh"
    assert source.is_file() and copy.is_file(), f"missing template file: {copy.relative_to(ROOT)}"
    assert copy.read_bytes() == source.read_bytes()


@pytest.mark.parametrize("template", MINTING)
def test_the_app_token_files_reach_the_repos_on_update(template):  # AC-242.3
    import fnmatch
    answers = yaml.safe_load((TEMPLATES / template / "copier.yml").read_text())
    skip = answers.get("_skip_if_exists", [])
    rel = "scripts/app-token.sh"
    assert (TEMPLATES / template / rel).is_file()
    assert not [p for p in skip if p == rel or fnmatch.fnmatch(rel, p) or (p.endswith("/**") and rel.startswith(p[:-2]))]


def _run_script(tmp_path, *, platform_has_app: bool, args=("pin-dev",), uv_exit=0):
    bin_dir, repo, platform = tmp_path / "bin", tmp_path / "repo", tmp_path / "platform"
    for d in (bin_dir, repo, platform / "scripts" / "cplat"):
        d.mkdir(parents=True, exist_ok=True)
    (platform / "scripts" / "cplat" / "cplat.py").write_text("")
    if platform_has_app:
        (platform / "scripts" / "cplat" / "ghapp.py").write_text("")
    (repo / ".platform-version").write_text("ref: v9.9.9\n")
    log = tmp_path / "uv.log"
    log.touch()
    uv = bin_dir / "uv"
    uv.write_text(with_prelude(f'#!{sys.executable}\nimport json, sys\nopen({str(log)!r}, "a").write(json.dumps(sys.argv[1:]) + "\\n")\nsys.exit({uv_exit})\n'))
    uv.chmod(uv.stat().st_mode | stat.S_IEXEC)
    env = {**os.environ, "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}", "APP_TOKEN_PLATFORM": str(platform),
           "GITHUB_REPOSITORY": "acme/shop-api"}
    p = subprocess.run(["bash", str(TEMPLATES / "gitops-app" / "scripts" / "app-token.sh"), *args], cwd=repo, env=env,
                       capture_output=True, text=True, timeout=60)
    return p, [json.loads(ln) for ln in log.read_text().splitlines()], platform


def test_a_platform_without_app_support_fails_the_step_and_runs_nothing(tmp_path):  # AC-242.4
    p, calls, _ = _run_script(tmp_path, platform_has_app=False)
    assert p.returncode == 1 and calls == []
    assert p.stdout.strip() == ("::error::GitHub App cannot mint a token for acme/shop-api: platform v9.9.9 has no GitHub App "
                                "support; run /platform:update")


@pytest.mark.parametrize("args,extra", [(("pin-dev",), []), (("wheels", "--netrc"), ["--netrc"])])
def test_the_script_runs_the_app_token_command_of_the_platform(tmp_path, args, extra):  # AC-242.3
    p, calls, platform = _run_script(tmp_path, platform_has_app=True, args=args)
    assert p.returncode == 0, p.stdout + p.stderr
    assert calls == [["run", "--quiet", f"{platform}/scripts/cplat/cplat.py", "platform", "app", "token", "--purpose", args[0],
                      "--repo-dir", ".", "--github-output", "token", *extra]]


def test_a_failed_mint_fails_the_script_with_the_exit_code_of_the_command(tmp_path):  # AC-242.4
    p, calls, _ = _run_script(tmp_path, platform_has_app=True, uv_exit=1)
    assert p.returncode == 1 and len(calls) == 1


# ---------------- AC-242.3: the mint step and the token expression ----------------

@pytest.mark.parametrize("template,workflow,job,var,purpose,old,fallback,count", CASES, ids=IDS)
def test_the_step_mints_a_token_for_its_purpose_when_the_app_variable_is_set(template, workflow, job, var, purpose, old, fallback, count):  # AC-242.3
    steps_of = consumers(load(template, workflow), job, var)
    assert len(steps_of) == count
    for steps, i, _ in steps_of:
        k, mint = mint_before(steps, i, purpose)
        assert MINT_IF in unreused(mint["if"])
        assert mint["name"].startswith(f"GitHub App token ({purpose}")
        assert mint["env"] == {"PLATFORM_APP_ID": "${{ vars.PLATFORM_APP_ID }}",
                               "PLATFORM_APP_PRIVATE_KEY": "${{ secrets.PLATFORM_APP_PRIVATE_KEY }}"}
        uv = [st for st in steps[:k] if str(st.get("uses", "")).startswith("astral-sh/setup-uv@")]
        assert uv and unreused(uv[-1].get("if")) == MINT_IF
    if purpose == "pin-dev":
        _, mint = mint_before(steps_of[0][0], steps_of[0][1], purpose)
        assert "hashFiles('.platform-app.yml') != ''" in unreused(mint["if"])


DESIGN_EXPRESSION = {
    "pin-dev": "${{ vars.PLATFORM_APP_ID != '' && steps.app.outputs.token || secrets.GITOPS_TOKEN }}",
    "service-repos": "${{ vars.PLATFORM_APP_ID != '' && steps.app.outputs.token || secrets.SERVICE_REPOS_READ_TOKEN || github.token }}",
    "alerts": "${{ vars.PLATFORM_APP_ID != '' && steps.app.outputs.token || secrets.ALERTS_TOKEN }}",
    "systems": "${{ vars.PLATFORM_APP_ID != '' && steps.app.outputs.token || secrets.SYSTEMS_TOKEN }}",
}


@pytest.mark.parametrize("template,workflow,job,var,purpose,old,fallback,count", CASES, ids=IDS)
def test_the_token_expression_is_the_one_of_the_design(template, workflow, job, var, purpose, old, fallback, count):  # AC-242.3
    for _, _, st in consumers(load(template, workflow), job, var):
        assert " ".join(st["env"][var].split()) == DESIGN_EXPRESSION[purpose]


@pytest.mark.parametrize("template,workflow,job,var,purpose,old,fallback,count", CASES, ids=IDS)
def test_the_step_uses_the_minted_token_and_never_the_old_secret_when_the_app_is_set(template, workflow, job, var, purpose, old, fallback, count):  # AC-242.3
    for _, _, st in consumers(load(template, workflow), job, var):
        value = evaluate(st["env"][var], app_id="123", token="ghs_app", secrets={n: "OLD_TOKEN" for n in old})
        assert value == "ghs_app"


# ---------------- AC-242.5: a repo without the App is unchanged ----------------

@pytest.mark.parametrize("template,workflow,job,var,purpose,old,fallback,count", CASES, ids=IDS)
def test_without_the_app_the_step_uses_the_old_token_as_before(template, workflow, job, var, purpose, old, fallback, count):  # AC-242.5
    steps_of = consumers(load(template, workflow), job, var)
    assert len(steps_of) == count
    for _, _, st in steps_of:
        assert evaluate(st["env"][var], app_id="", token="", secrets={n: "OLD_TOKEN" for n in old}) == "OLD_TOKEN"
        assert evaluate(st["env"][var], app_id="", token="", secrets={}) == fallback


@pytest.mark.parametrize("template", COMPONENTS)
def test_pin_dev_keeps_its_notice_warning_and_401_line(template):  # AC-242.5
    (_, _, st), = consumers(load(template, "ci.yml"), "pin-dev", "GH_TOKEN")
    run = st["run"]
    assert "::notice::no .platform-app.yml: dev is not pinned automatically" in run
    assert "::warning::GITOPS_TOKEN is not set, so dev is not pinned automatically." in run
    assert "*\"HTTP 401\"*) echo \"::error::GITOPS_TOKEN was rejected by GitHub (expired or invalid): renew it with gh secret set GITOPS_TOKEN -R $GITHUB_REPOSITORY\"" in run
    assert st["env"]["SERVICE"] == "${{ github.event.repository.name }}"


def test_the_alert_poll_keeps_the_builtin_token_for_gh():  # AC-242.5
    (_, _, st), = consumers(load("gitops-app", "alerts.yml"), None, "ALERTS_TOKEN")
    assert st["env"]["GH_TOKEN"] == "${{ github.token }}" and st["run"] == "devbox run alert-poll"


@pytest.mark.parametrize("template", ["service-java", "web-nextjs", "service-typescript"])
def test_a_github_packages_read_keeps_the_classic_token_exactly_as_before(template):  # AC-242.5
    doc = load(template, "ci.yml")
    seen = 0
    for job in doc["jobs"].values():
        for st in job.get("steps", []):
            env = st.get("env") or {}
            for name in ("PACKAGES_READ_TOKEN", "NODE_AUTH_TOKEN"):
                if name in env:
                    seen += 1
                    assert env[name] == "${{ secrets.PACKAGES_READ_TOKEN }}"
            if "secret-envs" in (st.get("with") or {}):
                assert st["with"]["secret-envs"] == "PACKAGES_READ_TOKEN=PACKAGES_READ_TOKEN"
    assert seen >= 4


@pytest.mark.parametrize("template", ["service-java", "web-nextjs", "service-typescript"])
def test_a_registry_job_mints_no_wheel_token_and_keeps_the_packages_token(template):  # AC-242.3
    doc = load(template, "ci.yml")
    assert not [n for n, j in doc["jobs"].items() for st in j.get("steps", []) if "app-token.sh wheels" in str(st.get("run", ""))]
    assert consumers(doc, "pin-dev", "GH_TOKEN") and mint_before(*[(s, i) for s, i, _ in consumers(doc, "pin-dev", "GH_TOKEN")][0], "pin-dev")


# ---------------- AC-242.3: private wheels ----------------

@pytest.mark.parametrize("template,jobs", [("service-python", ["quality", "test", "docker"]), ("library-python", ["quality", "test"])])
def test_the_install_jobs_mint_a_wheels_token_and_write_the_netrc(template, jobs):  # AC-242.3
    doc = load(template, "ci.yml")
    for name in jobs:
        steps = doc["jobs"][name]["steps"]
        mints = [(k, st) for k, st in enumerate(steps) if st.get("id") == "app"]
        assert len(mints) == 1, f"{template}/{name}: want one mint step"
        k, st = mints[0]
        assert st["run"].split() == ["bash", "scripts/app-token.sh", "wheels", "--netrc"] and unreused(st["if"]) == MINT_IF
        assert st["env"] == {"PLATFORM_APP_ID": "${{ vars.PLATFORM_APP_ID }}", "PLATFORM_APP_PRIVATE_KEY": "${{ secrets.PLATFORM_APP_PRIVATE_KEY }}"}
        assert any(str(p.get("uses", "")).startswith("astral-sh/setup-uv@") and unreused(p.get("if")) == MINT_IF for p in steps[:k])
        assert any(str(p.get("uses", "")).startswith("actions/checkout@") for p in steps[:k]), "the script comes from the checkout"


def test_the_image_build_gets_the_netrc_as_a_secret_file_only_when_it_exists():  # AC-242.3
    steps = load("service-python", "ci.yml")["jobs"]["docker"]["steps"]
    builds = [st for st in steps if str(st.get("uses", "")).startswith("docker/build-push-action@")]
    assert len(builds) == 2
    for st in builds:
        files = st["with"].get("secret-files", "")
        assert "netrc=" in files and "steps.app.outputs.netrc" in files


def test_the_dockerfile_reads_the_netrc_secret_on_both_syncs_and_builds_without_it():  # AC-242.3
    text = (TEMPLATES / "service-python" / "Dockerfile").read_text()
    syncs = [ln for ln in text.splitlines() if "uv sync" in ln]
    assert len(syncs) == 2
    for ln in syncs:
        assert "--mount=type=secret,id=netrc,target=/root/.netrc,required=false" in ln
    assert not [ln for ln in text.splitlines() if "netrc" in ln and "uv sync" not in ln and not ln.lstrip().startswith("#")]


# ---------------- AC-242.8: the daily token check of every holder gets the App credentials ----------------

@pytest.mark.parametrize("template", HOLDERS)
def test_the_token_check_reports_and_uses_the_app_credentials(template):  # AC-242.8
    doc = load(template, "tokens.yml")
    (job,) = doc["jobs"].values()
    env = job.get("env", {})
    assert env.get("DELIVERED_PLATFORM_APP_ID") == "${{ vars.PLATFORM_APP_ID != '' }}"
    assert env.get("DELIVERED_PLATFORM_APP_PRIVATE_KEY") == "${{ secrets.PLATFORM_APP_PRIVATE_KEY != '' }}"
    (step,) = [st for st in job["steps"] if "token-check.sh" in st.get("run", "")]
    assert step["env"].get("PLATFORM_APP_ID") == "${{ vars.PLATFORM_APP_ID }}"
    assert step["env"].get("PLATFORM_APP_PRIVATE_KEY") == "${{ secrets.PLATFORM_APP_PRIVATE_KEY }}"
    assert step["env"]["GH_TOKEN"] == "${{ github.token }}"
    # the script of the check does not change: the App is handled by the platform's cplat
    source = (TEMPLATES / "gitops-app" / "scripts" / "token-check.sh").read_text()
    assert 'exec uv run --quiet "$dir/scripts/cplat/cplat.py" tokens check --repo-dir . "${args[@]}"' in source
    assert "ghapp" not in source and "PLATFORM_APP" not in source
