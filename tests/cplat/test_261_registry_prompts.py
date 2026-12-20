"""Spec 261: the registry flag `docs_writer`, its routing, the six `docs-writer` agents, and the prompts of the step
(AC-261.5, the agent half of AC-261.7, the prompt halves of AC-261.6, AC-261.9 and AC-261.11).

The decision and the checks are code: `scripts/shapes.py`, `shapecmd.route` on repos named by their `.copier-answers.yml`.
The prompts are tested for structure only (spec 168, ADR-103): what they point to, their headings, front matter and files."""
from __future__ import annotations

import copy

import pytest
import yaml

import cplat
import core
import shapecmd
import shapes
import structure
from changelog_support import changelog_entry

ROOT = core.PLATFORM_ROOT
FLAGGED = ["service-python", "service-java", "service-go", "service-typescript", "service-dotnet", "web-nextjs"]
PLUGINS = {"service-python": "svc", "service-java": "svc-java", "service-go": "svc-go", "service-typescript": "svc-ts",
           "service-dotnet": "svc-dotnet", "web-nextjs": "web"}
BUILD = "plugins/component/commands/build.md"
BUILD_DOCS = "plugins/component/references/build-docs.md"
REVIEWER = "plugins/svc/agents/reviewer.md"
PM = "plugins/svc/agents/product-manager.md"


def agent(plugin: str) -> str:
    return f"plugins/{plugin}/agents/docs-writer.md"


def text(rel: str) -> str:
    assert (ROOT / rel).is_file(), f"{rel} is missing"
    return (ROOT / rel).read_text()


def front(rel: str) -> dict:
    return yaml.safe_load(text(rel).split("---\n")[1])



def repo(tmp_path, template: str):
    root = tmp_path / template
    root.mkdir()
    (root / ".copier-answers.yml").write_text(f"_src_path: gh:ika100/sdlc-foundry/templates/{template}\n")
    return root


# ---------------- AC-261.5: the registry flag, its check and the routing ----------------

def test_only_the_service_shapes_and_the_website_declare_the_docs_writer():  # AC-261.5
    flagged = [s["id"] for s in shapes.load_all() if s.get("docs_writer")]
    assert sorted(flagged) == sorted(FLAGGED)
    assert shapes.validate(shapes.load_all()) == []


def test_a_flag_without_the_agent_fails_the_registry_check():  # AC-261.5
    entry = copy.deepcopy(shapes.get("service-java"))
    entry["plugin"] = "shared"                      # a plugin with no docs-writer agent
    entry["docs_writer"] = True
    errs = [e for e in shapes.validate([entry]) if "docs_writer" in e]
    assert errs == ["service-java: docs_writer needs the agent plugins/shared/agents/docs-writer.md (spec 261)"]


@pytest.mark.parametrize("sid", ["library-python", "library-typescript", "system"])
def test_a_library_or_non_deployable_shape_cannot_declare_it(sid):  # AC-261.5
    entry = copy.deepcopy(shapes.get(sid))
    entry["docs_writer"] = True
    errs = [e for e in shapes.validate([entry]) if "docs_writer" in e]
    assert f"{sid}: docs_writer is only for deployable, non-library shapes (spec 261)" in errs


@pytest.mark.parametrize("template", FLAGGED)
def test_a_flagged_shape_routes_its_plugins_docs_writer(tmp_path, template):  # AC-261.5
    assert shapecmd.route(repo(tmp_path, template))["agents"].get("docs-writer") == f"{PLUGINS[template]}:docs-writer"


def test_every_other_shape_has_no_docs_writer_key():  # AC-261.5
    assert shapecmd.agents_for("service-python").get("docs-writer") == "svc:docs-writer"
    for s in shapes.load_all():
        if s["id"] not in FLAGGED:
            assert "docs-writer" not in shapecmd.agents_for(s["id"]), s["id"]


# ---------------- AC-261.7: the agent writes only the blocks ----------------

@pytest.mark.parametrize("sid", FLAGGED)
def test_the_agent_is_a_small_sonnet_writer_that_runs_nothing(sid):  # AC-261.7
    meta = front(agent(PLUGINS[sid]))
    tools = {t.strip() for t in meta["tools"].split(",")}
    assert meta["name"] == "docs-writer" and meta["model"] == "sonnet"
    assert tools == {"Read", "Write", "Edit", "Glob", "Grep"}


@pytest.mark.parametrize("sid", FLAGGED)
def test_the_agent_names_the_blocks_and_the_api_file_by_audience(sid):  # AC-261.7
    body = text(agent(PLUGINS[sid]))
    assert "docs:features" in body and "docs:usage" in body and "README.md" in body
    assert ("docs/api.md" in body) == (sid != "web-nextjs")
    assert "covers:" in body


@pytest.mark.parametrize("sid", FLAGGED)
def test_the_agent_has_register_entries_and_passes_the_rules_check(sid):  # AC-261.7
    rel = agent(PLUGINS[sid])
    assert (ROOT / "docs/rules" / rel.replace(".md", ".yml")).is_file()
    assert cplat.main(["platform", "rules", "check", "--repo", str(ROOT), "--only", rel]) == 0


# ---------------- AC-261.6: the build command runs the step after verification ----------------

def test_the_build_command_points_to_the_docs_reference_between_verification_and_the_pr():  # AC-261.6
    assert structure.points_to(BUILD, BUILD_DOCS)
    body = text(BUILD)
    assert body.index("## Phase 4") < body.index("build-docs.md") < body.index("## Phase 5")


def test_the_reference_asks_cplat_first_and_runs_the_agent_only_for_needed():  # AC-261.6
    assert (ROOT / BUILD_DOCS).is_file(), f"{BUILD_DOCS} is missing"
    assert structure.points_to(BUILD_DOCS, "cplat spec docs")
    assert structure.points_to(BUILD_DOCS, "cplat component build docs")
    body = text(BUILD_DOCS)
    for token in ("--start", "--check", "--restore", "agents.docs-writer", "sonnet", "Docs mode", "none"):
        assert token in body, token


# ---------------- AC-261.9: the reviewer, the product manager and the spec format ----------------

def test_the_reviewer_has_a_docs_mode_and_the_verification_format_a_docs_section():  # AC-261.9
    assert "Docs mode" in text(REVIEWER) and "DEVIATIONS" in text(REVIEWER)
    fmt = text("plugins/svc/skills/spec-format/references/verification.md")
    assert "## Docs" in fmt and "Docs updated" in fmt


def test_the_product_manager_sets_the_docs_field_and_the_spec_format_lists_it():  # AC-261.1
    assert "docs: needed" in text(PM) and "docs: none" in text(PM)
    assert "\ndocs:" in text("plugins/svc/skills/spec-format/references/spec.md")


# ---------------- AC-261.11: register entries, baseline, docs, changelog ----------------

def test_every_new_prompt_has_a_register_file():  # AC-261.11
    for rel in (BUILD_DOCS, *(agent(p) for p in PLUGINS.values())):
        reg = ROOT / "docs/rules" / rel.replace(".md", ".yml")
        assert reg.is_file(), reg
        rules = yaml.safe_load(reg.read_text())["rules"]
        assert rules and all(r["text"] and r["source"] for r in rules), reg


def test_the_rules_check_passes_and_the_baseline_was_raised_through_rebaseline():  # AC-261.11
    assert cplat.main(["platform", "rules", "check", "--repo", str(ROOT)]) == 0
    history = yaml.safe_load(text("docs/rules/register.yml"))["baseline"]["history"]
    last = history[-1]
    assert "261" in last["reason"] and len(last["benchmark_runs"]) == 2 and last["new"] > last["old"]


def test_the_docs_are_current_and_the_change_has_a_fragment_and_an_adr():  # AC-261.11
    assert "docs-writer" in text("docs/AGENTS.md")
    for plugin in PLUGINS.values():
        assert "docs-writer" in text(f"plugins/{plugin}/README.md"), plugin
    assert "docs step" in text("plugins/component/README.md").lower()
    assert changelog_entry("docs", fragment="261-*.added.md")
    assert list((ROOT / "docs" / "adr").glob("*readme-docs-blocks*"))
