"""Spec 248 acceptance tests: the words `gitops-app` stay only for the repo topic and in history (AC-248.9), the domain model of
6.0 (AC-248.10), and the guide and prompts the refusals point to (AC-248.1, AC-248.5, AC-248.6).

Contract: docs/specs/248-.../design.md ("Decisions" 3 and 13). History is the specs, the ADRs, the changelog and the changelog
fragments, the e2e notes and the old plans: they are not searched. A line may name `gitops-app` when it is about the repo topic, the
Kubernetes label `app.kubernetes.io/managed-by`, or the former id and the former template path (`formerly`, `renamed`, detection of
`templates/gitops-app`); the 4.x reference renderer `scripts/cplat/assets/render_v4.py` is a frozen copy."""
import re
from pathlib import Path

import pytest

from changelog_support import changelog_entry
from support_248 import GUIDE, ROOT

ALLOWED = ("topic", "managed-by", "formerly", "renamed", "was called")
FORMER_PATH = "templates/gitops-app"
FROZEN = {"scripts/cplat/assets/render_v4.py"}
SKIP_DIRS = {".git", "node_modules", "dist", "__pycache__", ".venv", ".astro"}
TEXT = {".md", ".mdx", ".yml", ".yaml", ".json", ".py", ".sh", ".jinja", ".mjs", ".toml", ".svg", ".txt", ""}


def files(*roots: str, top_only: bool = False, skip: tuple[str, ...] = ()):
    for root in roots:
        base = ROOT / root
        paths = [base] if base.is_file() else sorted(base.glob("*") if top_only else base.rglob("*"))
        for p in paths:
            rel = p.relative_to(ROOT).as_posix()
            if not p.is_file() or SKIP_DIRS & set(p.parts) or rel in FROZEN or rel in skip or p.suffix not in TEXT:
                continue
            yield p


def offenders(paths, former_path_ok: bool = False) -> list[str]:
    found = []
    for p in paths:
        try:
            text = p.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        for n, line in enumerate(text.splitlines(), 1):
            low = line.lower()
            if "gitops-app" not in low or any(w in low for w in ALLOWED) or (former_path_ok and FORMER_PATH in line):
                continue
            found.append(f"{p.relative_to(ROOT).as_posix()}:{n}: {line.strip()[:110]}")
    return found


# ---------------- AC-248.9 ----------------

def test_the_user_docs_say_system_repo_not_gitops_app():  # AC-248.9
    paths = [*files("README.md", "CONTRIBUTING.md", "CLAUDE.md"),
             *files("docs", top_only=True, skip=("docs/CHANGELOG.md", "docs/backlog.md")),
             *files("docs/requirements"), *files("site/src/content/docs")]
    found = offenders(paths)
    assert not found, f"{len(found)} line(s) still say gitops-app:\n" + "\n".join(found[:25])


def test_the_command_prompts_and_the_rules_that_guard_them_say_system_repo():  # AC-248.9
    # interface: the search of the prompts for a name, not a pin of their wording
    paths = [*files("plugins"), *files(".claude-plugin"), *files("docs/rules")]
    found = offenders(paths)
    assert not found, f"{len(found)} line(s) still say gitops-app:\n" + "\n".join(found[:25])


def test_the_messages_of_cplat_and_the_scripts_say_system_repo():  # AC-248.9
    found = offenders([*files("scripts/cplat"), *files("scripts", top_only=True), *files("shapes.yml")], former_path_ok=True)
    assert not found, f"{len(found)} line(s) still say gitops-app:\n" + "\n".join(found[:25])
    switcher = (ROOT / "scripts" / "cplat" / "console" / "switcher.py").read_text()      # the repo topic keeps its name
    assert re.search(r'^TOPIC\s*=\s*"gitops-app"', switcher, re.M)


def test_the_templates_say_system_repo():  # AC-248.9
    assert not (ROOT / "templates" / "gitops-app").exists()
    found = offenders(files("templates"))
    assert not found, f"{len(found)} line(s) still say gitops-app:\n" + "\n".join(found[:25])


# ---------------- AC-248.10: the domain model ----------------

MODEL = ROOT / "docs" / "DOMAIN-MODEL.md"
ADR = ROOT / "docs" / "adr" / "150-domains-are-github-orgs-built-when-needed.md"


def lines(path: Path) -> list[str]:
    return path.read_text(encoding="utf-8").splitlines()


def test_the_domain_model_docs_are_the_model_of_6_0_with_the_built_nouns():  # AC-248.10
    status = next(ln for ln in lines(MODEL) if ln.startswith("**Status:**"))
    assert "6.0" in status
    text = MODEL.read_text()
    for noun in ("System", "Component", "API", "Resource", "Cluster"):
        assert re.search(rf"\b{noun}\b", text), noun


def test_the_domain_model_shows_the_domain_as_decided_with_its_three_triggers():  # AC-248.10
    text = MODEL.read_text()
    low = text.lower()
    assert any("domain" in ln.lower() and "decided" in ln.lower() and "built" in ln.lower() for ln in lines(MODEL))
    assert "adr-150" in low
    assert "second team" in low and "enterprise" in low and "paid plan" in low        # the three triggers of ADR-150
    assert "organization with its own owners" in low or "own owners" in low


def test_the_domain_model_says_every_component_belongs_to_one_system_and_a_repo_holds_one():  # AC-248.10
    low = MODEL.read_text().lower()
    assert "every component belongs to one system" in low
    assert "a repo holds one system" in low


def test_the_domain_model_picture_shows_the_domain_as_decided():  # AC-248.10
    words = " ".join(re.findall(r">([^<]+)<", (ROOT / "docs" / "img" / "model-system.svg").read_text()))
    assert "Domain" in words and "decided" in words.lower()
    for noun in ("System", "Component", "API", "Resource", "Cluster"):
        assert noun in words, noun


def test_adr_150_says_the_6_0_layout_is_what_the_domain_builds_on():  # AC-248.10
    hits = [ln for ln in lines(ADR) if "6.0" in ln]
    assert any("Domain" in ln and "minor release" in ln for ln in hits), hits


def test_the_changelog_lists_the_change_in_the_breaking_section():  # AC-248.10
    entries = [e for e in changelog_entry(re.compile(r"BREAKING")) if "every component belongs to one system" in e]
    assert len(entries) == 1, entries
    entry = entries[0]
    for needle in ("/component:new", "--system", "system", "gitops-app", "**Action:**"):
        assert needle in entry, needle
    assert "split" in entry and "/platform:update" in entry and "/component:add" in entry


# ---------------- the guide and the prompts the refusals point to ----------------

CLUSTERS = ROOT / "docs" / "CLUSTERS.md"


def section() -> str:
    text = CLUSTERS.read_text()
    m = re.search(r"^## Splitting a repo with several systems\s*$(.*?)(?=^## |\Z)", text, re.M | re.S)
    assert m, "docs/CLUSTERS.md has no section `## Splitting a repo with several systems`"
    return m.group(1)


def test_the_cluster_guide_has_the_section_the_refusal_links_to():  # AC-248.5
    section()
    assert GUIDE.endswith("#splitting-a-repo-with-several-systems")


def test_the_guide_gives_the_five_steps_the_keeper_rule_and_the_prune_warning():  # AC-248.6
    body = section()
    for needle in ("/cluster:remove", "/cluster:add", "/component:add", "<system>-gitops", "prune", "render"):
        assert needle in body, needle
    steps = re.findall(r"^\s*[1-5]\.\s", body, re.M)
    assert len(steps) >= 5
    assert "first" in body.lower() and "name" in body.lower()                    # the system that stays: the repo's name, else the first


def test_the_prompt_of_component_add_takes_the_system_repo_from_any_directory():  # AC-248.7
    text = (ROOT / "plugins" / "component" / "commands" / "add.md").read_text()
    # interface: the prompt documents the flag and its argument
    assert re.search(r"--system\s+(<owner>/<repo>|OWNER/REPO)", text, re.I)
    assert "any directory" in text.lower()


@pytest.mark.parametrize("prompt", ["component/commands/new.md", "system/commands/new.md"])
def test_the_prompts_that_create_components_say_every_component_has_a_system(prompt):  # AC-248.1
    text = (ROOT / "plugins" / prompt).read_text()
    # interface: the prompt documents the flag and the command that makes a system
    assert "/system:new" in text and ("--system" in text or "system.yaml" in text)
    assert "gitops-app" not in text.replace("deployable-service", "")
