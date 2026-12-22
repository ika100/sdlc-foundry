"""#1370: Java repos read private GitHub Packages with PACKAGES_READ_TOKEN (ADR-125), and work unchanged without it.
#1374 (part 1): the compiled shapes' image builds cache their dependency downloads in BuildKit cache mounts.

Seams: the rendered templates (copier, rendered once per process) and the system ship's final report.
"""
import re
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
import yaml

from changelog_support import changelog_entry

ROOT = Path(__file__).resolve().parents[2]
TEMPLATES = ROOT / "templates"
TOKEN = "${{ secrets.PACKAGES_READ_TOKEN }}"
MAVEN_JOBS = ("quality", "test", "security", "ci-extra")


def _render(shared_renders, tmp_path: Path, template: str, name: str) -> Path:
    def render(workdir: Path) -> Path:
        dest = workdir / name
        subprocess.run(["uv", "tool", "run", "--from", "copier", "copier", "copy", str(TEMPLATES / template), str(dest),
                        "--defaults", "--trust", "--skip-tasks", "--data", f"project_name={name}", "--data", "description=check"],
                       check=True, capture_output=True)
        return dest
    return shared_renders.copy(f"1370 {template} {name}", render, tmp_path / name)


@pytest.fixture()
def service(shared_renders, tmp_path):
    return _render(shared_renders, tmp_path, "service-java", "pkg-api")


@pytest.fixture()
def library(shared_renders, tmp_path):
    return _render(shared_renders, tmp_path, "library-java", "pkg-lib")


def _code(text: str) -> list[str]:
    return [ln for ln in text.splitlines() if not ln.lstrip().startswith("#")]


@pytest.mark.parametrize("kind", ["service", "library"])
def test_maven_reads_the_token_from_the_environment_through_the_repo_settings(kind, request):
    repo = request.getfixturevalue(kind)
    # one argument per line: Maven 3.9 rejects "--global-settings .mvn/settings.xml" on one line
    assert (repo / ".mvn" / "maven.config").read_text().splitlines() == ["--global-settings", ".mvn/settings.xml"]
    ns = {"m": "http://maven.apache.org/SETTINGS/1.2.0"}
    servers = ET.parse(repo / ".mvn" / "settings.xml").getroot().findall("m:servers/m:server", ns)
    assert [(s.findtext("m:id", namespaces=ns), s.findtext("m:password", namespaces=ns)) for s in servers] == \
        [("github", "${env.PACKAGES_READ_TOKEN}")]


@pytest.mark.parametrize("kind", ["service", "library"])
def test_every_maven_job_gets_the_secret_on_its_step_only(kind, request):
    ci = yaml.safe_load((request.getfixturevalue(kind) / ".github" / "workflows" / "ci.yml").read_text())
    assert "PACKAGES_READ_TOKEN" not in str(ci.get("env", ""))
    for job in MAVEN_JOBS:
        body = ci["jobs"][job]
        assert "PACKAGES_READ_TOKEN" not in str(body.get("env", "")), job
        # #1375: a docs-only pull request's `devbox run secrets-scan` runs no Maven and gets no token
        runs = [s for s in body["steps"] if str(s.get("run", "")).startswith("devbox run ")
                and not str(s.get("if", "")).endswith("needs.changes.outputs.code == 'false'")]
        assert runs, job
        for s in runs:
            assert s.get("env", {}).get("PACKAGES_READ_TOKEN") == TOKEN, (job, s["run"])


def test_the_image_build_takes_the_token_as_an_optional_build_secret(service):
    text = (service / "Dockerfile").read_text()
    assert text.splitlines()[0] == "# syntax=docker/dockerfile:1.10"   # env= on a secret mount
    lines = _code(text)
    assert "COPY .mvn ./.mvn" in lines
    runs = re.findall(r"^RUN (.*?[^\\])$", "\n".join(lines), re.M | re.S)
    maven = [r for r in runs if "mvn " in r]
    assert len(maven) == 2
    for r in maven:
        assert "--mount=type=secret,id=PACKAGES_READ_TOKEN,env=PACKAGES_READ_TOKEN,required=false" in r, r
        assert "--mount=type=cache,target=/root/.m2/repository" in r, r   # #1374
    for ln in lines:
        if "PACKAGES_READ_TOKEN" in ln:
            assert not ln.startswith(("ARG", "ENV")) and "--build-arg" not in ln, ln
    runtime = "\n".join(_code(text[text.index("AS runtime"):]))
    assert "PACKAGES_READ_TOKEN" not in runtime and ".mvn" not in runtime


def test_the_ci_docker_builds_and_the_local_build_pass_the_secret(service):
    steps = {s.get("id"): s for s in yaml.safe_load((service / ".github" / "workflows" / "ci.yml").read_text())["jobs"]["docker"]["steps"]}
    for name in ("build-try", "build-retry"):
        step = steps[name]
        assert step["env"]["PACKAGES_READ_TOKEN"] == TOKEN
        assert step["with"]["secret-envs"] == "PACKAGES_READ_TOKEN=PACKAGES_READ_TOKEN"
        assert "secrets" not in step["with"] and "PACKAGES_READ_TOKEN" not in str(step["with"].get("build-args", ""))
    devbox = (service / "devbox.json").read_text()
    assert '"image-build":  "docker build --secret id=PACKAGES_READ_TOKEN,env=PACKAGES_READ_TOKEN -t pkg-api:scan ."' in devbox


@pytest.mark.parametrize("kind", ["service", "library"])
def test_the_guide_never_offers_github_token_for_a_maven_package(kind, request):
    text = (request.getfixturevalue(kind) / "CLAUDE.md").read_text()
    assert "PACKAGES_READ_TOKEN" in text and "read:packages" in text
    assert "can never read" in text
    assert "GITHUB_TOKEN` when this package grants" not in text


def test_the_go_image_build_caches_modules_and_builds():  # #1374
    text = (TEMPLATES / "service-go" / "Dockerfile.jinja").read_text()
    runs = re.findall(r"^RUN (.*?[^\\])$", "\n".join(_code(text)), re.M | re.S)
    download = next(r for r in runs if "go mod download" in r)
    build = next(r for r in runs if "go build" in r)
    assert "--mount=type=cache,target=/go/pkg/mod" in download
    assert "--mount=type=cache,target=/go/pkg/mod" in build and "--mount=type=cache,target=/root/.cache/go-build" in build


# ---------------- the system ship's report ----------------

def test_plan_steps_written_before_the_specs_last_change_are_marked():
    import appship_report
    st = {"spec": "007-shop", "repos": {"shop-api": {"state": "passed", "human_steps": ["set the secret"]}}}
    plain = appship_report.final_report(st, "Shop", ["grant Manage Actions access"])
    head = [i for i, ln in enumerate(plain) if ln.startswith("Human steps")]
    assert len(head) == 1 and "check each is still needed" in plain[head[0]]
    assert plain[head[0] + 1:head[0] + 3] == ["- [ ] set the secret", "- [ ] grant Manage Actions access"]
    stale = appship_report.final_report(st, "Shop", ["grant Manage Actions access"], plan_stale=True)
    i = [i for i, ln in enumerate(stale) if ln.startswith("Human steps")][0]
    assert stale[i + 1] == "- [ ] set the secret"                     # a repo's own step is not the system plan's
    assert stale[i + 2].startswith("- [ ] grant Manage Actions access (from the plan, written before the spec's last change")


def _git(repo: Path, *args: str, when: str = "") -> None:
    env = {"GIT_AUTHOR_DATE": when, "GIT_COMMITTER_DATE": when} if when else {}
    import os
    subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", *args], cwd=repo, check=True, capture_output=True,
                   env={**os.environ, **env})


@pytest.mark.parametrize("spec_last, stale", [(False, False), (True, True)])
def test_a_spec_committed_after_the_plan_makes_the_plan_stale(tmp_path, spec_last, stale):
    import appship
    _git(tmp_path, "init", "-q", "-b", "main")
    (tmp_path / "docs" / "specs" / "007-shop").mkdir(parents=True)
    (tmp_path / "docs" / "plan").mkdir(parents=True)
    spec, plan = tmp_path / "docs" / "specs" / "007-shop" / "spec.md", tmp_path / "docs" / "plan" / "007-shop.md"
    spec.write_text("v1\n")
    plan.write_text("p1\n")
    _git(tmp_path, "add", "-A")
    _git(tmp_path, "commit", "-qm", "spec and plan", when="2026-12-01T10:00:00Z")
    (spec if spec_last else plan).write_text("v2\n")
    _git(tmp_path, "commit", "-qam", "amend", when="2026-12-02T10:00:00Z")
    assert appship._plan_older_than_spec(tmp_path, "007-shop") is stale


def test_changelog_entries_name_the_fixes():
    assert changelog_entry(re.compile(r"PACKAGES_READ_TOKEN.*service-java", re.S))
    assert changelog_entry(re.compile(r"cache mount", re.S))
