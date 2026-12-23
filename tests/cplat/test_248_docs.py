"""Spec 248 acceptance tests: the words `gitops-app` stay only for the repo topic and in history (AC-248.9), the domain model of
6.0 (AC-248.10), and the guide and prompts the refusals point to (AC-248.1, AC-248.5, AC-248.6).

Contract: docs/specs/248-.../design.md ("Decisions" 3 and 13). History is the specs, the ADRs, the changelog and the changelog
fragments, the e2e notes and the old plans: they are not searched. A line may name `gitops-app` when it is about the repo topic, the
Kubernetes label `app.kubernetes.io/managed-by`, or the former id and the former template path (`formerly`, detection of
`templates/gitops-app`); the 4.x reference renderer `scripts/cplat/assets/render_v4.py` is a frozen copy."""
import re
from pathlib import Path

import pytest

from changelog_support import changelog_entry
from support_248 import GUIDE, ROOT

FORMER_PATH = "templates/gitops-app"
FROZEN = {"scripts/cplat/assets/render_v4.py"}
SKIP_DIRS = {".git", "node_modules", "dist", "__pycache__", ".venv", ".astro"}
TEXT = {".md", ".mdx", ".yml", ".yaml", ".json", ".py", ".sh", ".jinja", ".mjs", ".toml", ".svg", ".txt", ""}
HISTORY = ("docs/CHANGELOG.md", "docs/backlog.md", "docs/adr", "docs/specs", "docs/changelog.d", "docs/e2e", "docs/plan", "docs/spikes")
# the three things a line may say about `gitops-app`: the repo topic, the Kubernetes label value, the former id (history)
TOPIC = re.compile(r"topics?\W+(\w+\W+){0,3}gitops-app|gitops-app\W+(\w+\W+){0,2}topic", re.I)
LABEL = re.compile(r"managed-by\W+gitops-app", re.I)
FORMER = re.compile(r"formerly|history", re.I)


def files(*roots: str, top_only: bool = False, skip: tuple[str, ...] = ()):
    for root in roots:
        base = ROOT / root
        paths = [base] if base.is_file() else sorted(base.glob("*") if top_only else base.rglob("*"))
        for p in paths:
            rel = p.relative_to(ROOT).as_posix()
            skipped = any(rel == s or rel.startswith(s + "/") for s in skip)
            if not p.is_file() or SKIP_DIRS & set(p.parts) or rel in FROZEN or skipped or p.suffix not in TEXT:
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
            if "gitops-app" not in line.lower() or TOPIC.search(line) or LABEL.search(line) or FORMER.search(line) \
                    or (former_path_ok and FORMER_PATH in line):
                continue
            found.append(f"{p.relative_to(ROOT).as_posix()}:{n}: {line.strip()[:110]}")
    return found


# ---------------- AC-248.9 ----------------

def test_the_user_docs_say_system_repo_not_gitops_app():  # AC-248.9
    paths = [*files("README.md", "CONTRIBUTING.md", "CLAUDE.md"),
             *files("docs", skip=HISTORY),                                # every folder of the user docs, the guides included
             # the ADR pages and the changelog are the generated copy of docs/adr and docs/CHANGELOG.md: history, exempt like the source
             *files("site/src/content/docs", skip=("site/src/content/docs/reference/adr",
                                                   "site/src/content/docs/reference/changelog.md"))]
    found = offenders(paths)
    assert not found, f"{len(found)} line(s) still say gitops-app:\n" + "\n".join(found[:25])


def test_the_command_prompts_and_the_rules_that_guard_them_say_system_repo():  # AC-248.9
    paths = [*files("plugins"), *files(".claude-plugin"), *files("docs/rules")]
    found = offenders(paths)
    assert not found, f"{len(found)} line(s) still say gitops-app:\n" + "\n".join(found[:25])


def test_the_messages_of_cplat_and_the_scripts_say_system_repo():  # AC-248.9
    found = offenders([*files("scripts/cplat"), *files("scripts", top_only=True), *files("shapes.yml")], former_path_ok=True)
    assert not found, f"{len(found)} line(s) still say gitops-app:\n" + "\n".join(found[:25])
    named = [p for p in files("scripts/cplat") if p.suffix == ".py" and any(TOPIC.search(ln) or re.search(r"\bTOPIC\b.*gitops-app", ln)
                                                                         for ln in p.read_text(encoding="utf-8").splitlines())]
    assert named, "no module of cplat names the repo topic gitops-app any more (it keeps its name, A7)"


def test_the_templates_say_system_repo():  # AC-248.9
    assert not (ROOT / "templates" / "gitops-app").exists()
    found = offenders(files("templates"))
    assert not found, f"{len(found)} line(s) still say gitops-app:\n" + "\n".join(found[:25])


# ---------------- AC-248.10: the domain model ----------------

def the_one(pattern: str) -> Path:
    found = [p for p in (ROOT / "docs").glob("*.md") if re.fullmatch(pattern, p.name, re.I)]
    assert len(found) == 1, f"expected one file like {pattern} in docs/, found {found}"
    return found[0]


def lines(path: Path) -> list[str]:
    return path.read_text(encoding="utf-8").splitlines()


def test_the_domain_model_shows_the_domain_as_decided_with_its_three_triggers():  # AC-248.10
    model = the_one(r"domain[-_ ]model\.md")
    low = model.read_text().lower()
    assert any("domain" in ln.lower() and "decided" in ln.lower() and "built" in ln.lower() for ln in lines(model))
    assert "adr-150" in low
    assert "second team" in low and "enterprise" in low and "paid plan" in low        # the three triggers of ADR-150


def test_the_domain_model_says_every_component_belongs_to_one_system_and_a_repo_holds_one():  # AC-248.10
    text = the_one(r"domain[-_ ]model\.md").read_text()
    for noun in ("System", "Component", "API", "Resource", "Cluster"):           # the nouns as built stay in the docs
        assert re.search(rf"\b{noun}\b", text), noun
    low = text.lower()
    assert "every component belongs to one system" in low
    assert "a repo holds one system" in low


def test_the_domain_model_picture_shows_the_domain_as_decided():  # AC-248.10
    model = the_one(r"domain[-_ ]model\.md")
    pictures = [model.parent / m for m in re.findall(r"\]\((img/[^)\s]+\.svg)\)", model.read_text())]
    words = " ".join(w for pic in pictures if pic.is_file() for w in re.findall(r">([^<]+)<", pic.read_text()))
    assert "Domain" in words and "decided" in words.lower(), "no picture of the domain model shows the Domain as decided"
    for noun in ("System", "Component", "API", "Resource", "Cluster"):
        assert noun in words, noun


def test_adr_150_says_the_6_0_layout_is_what_the_domain_builds_on():  # AC-248.10
    adr = next(iter(sorted((ROOT / "docs" / "adr").glob("150-*.md"))))
    hits = [ln for ln in lines(adr) if "6.0" in ln]
    assert any("Domain" in ln and "minor release" in ln for ln in hits), hits


def test_the_changelog_lists_the_change_in_the_breaking_section():  # AC-248.10
    this_change = re.compile(r"every component belongs to (exactly )?one system|one system per repo", re.I)
    entries = [e for e in changelog_entry(re.compile(r"BREAKING")) if this_change.search(e)]
    assert len(entries) == 1, entries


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
    assert re.search(r"--system\s+(<owner>/<repo>|OWNER/REPO)", text, re.I)
    assert "any directory" in text.lower()


@pytest.mark.parametrize("prompt", ["component/commands/new.md", "system/commands/new.md"])
def test_the_prompts_that_create_components_say_every_component_has_a_system(prompt):  # AC-248.1
    text = (ROOT / "plugins" / prompt).read_text()
    assert "/system:new" in text and ("--system" in text or "system.yaml" in text)
    assert "gitops-app" not in text.replace("deployable-service", "")
