"""Spec 261: the system repo's README lists components, environments and URLs, written by cplat on every render (AC-261.10), and the
template parts of AC-261.8 and AC-261.14.

Seams: `cplat.main(["component", ...])` on the spec 114 system repo checkout (real `render.py`, `gh` faked), as in test_commands_114;
`system_readme.write` and `gitops.discard_changes` / `gitops.open_pr` on the same checkout. Contract: design.md, "System README block"."""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest
import yaml

import core
import gitops
from system_fixtures import git
from test_commands_114 import APP, commit, gitops5, run, sysdoc  # noqa: F401  (gitops5 is a fixture)

ROOT = core.PLATFORM_ROOT
OPEN, CLOSE = "<!-- system:overview -->", "<!-- /system:overview -->"
OUR_TEXT = "# shop-gitops\n\nOur own words about the shop.\n"


def readme(repo: Path) -> str:
    assert (repo / "README.md").is_file(), "the command wrote no README.md"
    return (repo / "README.md").read_text()


def block(repo: Path) -> str:
    text = readme(repo)
    assert text.count(OPEN) == 1 and text.count(CLOSE) == 1, text
    return text[text.index(OPEN):text.index(CLOSE) + len(CLOSE)]


def outside(text: str) -> str:
    return re.sub(re.escape(OPEN) + r".*?" + re.escape(CLOSE), "", text, flags=re.S).strip()


def rows(text: str, heading: str) -> list[list[str]]:
    """The table rows under `## heading` of the block, cells split."""
    part = text.split(f"## {heading}\n", 1)[1].split("\n## ", 1)[0].split(CLOSE, 1)[0]
    return [[c.strip() for c in ln.strip("|").split("|")] for ln in part.splitlines() if ln.startswith("|")][2:]


def readme_repo(gitops5):
    (gitops5 / "README.md").write_text(OUR_TEXT)
    commit(gitops5, "readme")
    return gitops5


# ---------------- AC-261.10: the block, rewritten from system.yaml ----------------

def test_a_component_add_writes_the_block_into_a_new_readme(gitops5):  # AC-261.10
    assert run("component", "add", "todo-api", "--repo-dir", gitops5) == 0
    text = readme(gitops5)
    assert text.strip().startswith(OPEN) and text.strip().endswith(CLOSE)
    comps = rows(text, "Components")
    assert [r[0] for r in comps] == ["todo-api"]
    assert comps[0][1] == "service" and "todo-api" in comps[0][2] and comps[0][3] == "dev"
    assert "## Environments\n\ndev, staging, prod" in text


def test_the_text_outside_the_block_is_unchanged_by_add_set_and_remove(gitops5):  # AC-261.10
    readme_repo(gitops5)
    assert run("component", "add", "todo-api", "--repo-dir", gitops5) == 0
    assert readme(gitops5).startswith(OUR_TEXT.rstrip()) and outside(readme(gitops5)) == OUR_TEXT.strip()
    commit(gitops5)
    assert run("component", "set", "todo-api", "--expose", "api", "--repo-dir", gitops5) == 0
    assert outside(readme(gitops5)) == OUR_TEXT.strip()
    commit(gitops5)
    assert run("component", "remove", "todo-api", "--repo-dir", gitops5) == 0
    assert outside(readme(gitops5)) == OUR_TEXT.strip()
    assert readme(gitops5).count(OPEN) == 1


def test_a_set_that_exposes_a_component_lists_its_url_without_a_port(gitops5, monkeypatch):  # AC-261.10
    monkeypatch.setenv("LOCAL_HTTP_PORT", "9999")                   # a machine-specific port must never reach the README
    assert run("component", "add", "todo-api", "--repo-dir", gitops5) == 0
    assert "No component is exposed." in block(gitops5) and ".localhost" not in block(gitops5).split("## URLs")[1]
    commit(gitops5)
    assert run("component", "set", "todo-api", "--expose", "api", "--repo-dir", gitops5) == 0
    text = block(gitops5)
    assert rows(text, "URLs") == [["todo-api", "dev", "http://api.shop-dev.localhost"]]
    assert "9999" not in text and "No component is exposed." not in text
    assert "Hosts ending in `.localhost` answer on the local cluster's Gateway port." in text


def test_a_remove_drops_the_component_from_the_block(gitops5):  # AC-261.10
    assert run("component", "add", "todo-api", "--repo-dir", gitops5) == 0
    commit(gitops5)
    assert run("component", "remove", "todo-api", "--repo-dir", gitops5) == 0
    text = block(gitops5)                                   # the Contract states no empty-table form: assert only the removal
    assert "todo-api" not in text and text.startswith(OPEN)


def test_a_promote_adds_the_environment_to_the_components_row(gitops5):  # AC-261.10
    assert run("component", "add", "todo-api", "--repo-dir", gitops5) == 0
    commit(gitops5)
    assert run("instance", "promote", "todo-api", "--to", "staging", "--sha", "d" * 40, "--no-verify", "--repo-dir", gitops5) == 0
    row = next(r for r in rows(block(gitops5), "Components") if r[0] == "todo-api")
    assert row[3] == "dev, staging"


def test_the_block_is_rewritten_not_duplicated_and_stable(gitops5):  # AC-261.10
    import system_readme
    assert run("component", "add", "todo-api", "--repo-dir", gitops5) == 0
    first = readme(gitops5)
    assert system_readme.write(gitops5) is False and readme(gitops5) == first


def test_write_creates_a_missing_readme_and_appends_a_missing_block(gitops5):  # AC-261.10
    import system_readme
    assert not (gitops5 / "README.md").exists()
    assert system_readme.write(gitops5) is True
    assert readme(gitops5).strip().startswith(OPEN) and readme(gitops5).strip().endswith(CLOSE)
    (gitops5 / "README.md").write_text(OUR_TEXT)
    assert system_readme.write(gitops5) is True
    text = readme(gitops5)
    assert text.startswith(OUR_TEXT) and text.index(OUR_TEXT) < text.index(OPEN) and text.rstrip().endswith(CLOSE)


def test_components_are_listed_sorted_by_name(gitops5):  # AC-261.10
    assert run("component", "add", "todo-web", "--from-k8s", "--repo-dir", gitops5) == 0
    commit(gitops5)
    assert run("component", "add", "todo-api", "--repo-dir", gitops5) == 0
    comps = rows(block(gitops5), "Components")
    assert [r[0] for r in comps] == ["todo-api", "todo-web"]
    assert comps[1][1] == "website"


def test_discarding_a_failed_command_restores_the_readme(gitops5):  # AC-261.10
    readme_repo(gitops5)
    assert run("component", "add", "todo-api", "--repo-dir", gitops5) == 0
    assert OPEN in readme(gitops5)
    gitops.discard_changes(gitops5)
    assert readme(gitops5) == OUR_TEXT


def test_a_pull_request_commits_the_readme_with_the_generated_folders(gitops5, monkeypatch):  # AC-261.10
    readme_repo(gitops5)
    remote = gitops5.parent / "origin.git"
    subprocess.run(["git", "init", "-q", "--bare", str(remote)], check=True)
    git(gitops5, "remote", "add", "origin", str(remote))
    git(gitops5, "push", "-q", "origin", "main")
    git(gitops5, "fetch", "-q", "origin")
    assert run("component", "add", "todo-api", "--repo-dir", gitops5) == 0
    monkeypatch.setattr(gitops, "_create_pr", lambda repo, title, body: "https://github.com/acme/shop-gitops/pull/1")
    assert gitops.open_pr(gitops5, "component/add-todo-api", "feat(component): add todo-api", "body").endswith("/pull/1")
    changed = subprocess.run(["git", "show", "--name-only", "--format=", "HEAD"], cwd=gitops5, capture_output=True, text=True, check=True).stdout
    assert "README.md" in changed.split()
    assert subprocess.run(["git", "status", "--porcelain"], cwd=gitops5, capture_output=True, text=True, check=True).stdout == ""


# ---------------- templates: empty blocks, the recipe row, existing READMEs stay project-owned ----------------

SERVICES = {"service-python": "README.md", "service-go": "README.md.jinja", "service-java": "README.md.jinja",
            "service-typescript": "README.md.jinja", "service-dotnet": "README.md.jinja", "web-nextjs": "README.md.jinja"}


@pytest.mark.parametrize("template,name", SERVICES.items())
def test_a_new_service_or_website_readme_starts_with_the_two_empty_blocks(template, name):  # AC-261.14
    text = (ROOT / "templates" / template / name).read_text()
    assert re.search(r"<!-- docs:features -->\s*<!-- /docs:features -->", text)
    assert re.search(r"<!-- docs:usage -->\s*<!-- /docs:usage -->", text)
    assert text.index("docs:features") < text.index("docs:usage")


@pytest.mark.parametrize("template", SERVICES)
def test_the_readme_stays_project_owned_in_every_template(template):  # AC-261.14
    answers = yaml.safe_load((ROOT / "templates" / template / "copier.yml").read_text())
    assert "README.md" in answers["_skip_if_exists"]
    assert "docs:features" in (ROOT / "templates" / template / SERVICES[template]).read_text()   # new repos get the blocks, old ones keep their README


@pytest.mark.parametrize("template,name", [(t, "CLAUDE.md" if t == "service-python" else "CLAUDE.md.jinja") for t in SERVICES])
def test_the_claude_md_tells_where_the_docs_step_writes_and_how_to_opt_out(template, name):  # AC-261.14
    text = (ROOT / "templates" / template / name).read_text()
    assert "docs:" in text and ".platform-settings.yml" in text
    if template != "web-nextjs":                              # only services have docs/api.md
        assert "docs/api.md" in text


def test_the_system_template_readme_has_an_empty_overview_block():  # AC-261.10
    text = (ROOT / "templates" / "system" / "README.md.jinja").read_text()
    assert re.search(re.escape(OPEN) + r"\s*" + re.escape(CLOSE), text)


def test_service_python_ships_the_export_recipe_and_documents_it():  # AC-261.8
    devbox = (ROOT / "templates" / "service-python" / "devbox.json").read_text()
    assert '"openapi-export"' in devbox
    assert "openapi-export" in (ROOT / "templates" / "service-python" / "CLAUDE.md").read_text()
