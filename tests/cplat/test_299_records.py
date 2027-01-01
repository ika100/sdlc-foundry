"""Spec 299 acceptance tests: the checks, the reader pages and the records after the explore commands are retired (AC-299.8).

Seams: `cplat platform rules check` and `scripts/check-docs.py` on the real tree, the byte count `cplat platform rules check` uses
(`promptrules.prompt_bytes`), the register, the reader pages, ADR-107 and the changelog fragment (found with `changelog_entry`)."""
import re
import subprocess
import sys

import yaml

import cplat
import promptrules
from changelog_support import changelog_entry
from system_fixtures import ROOT

BEFORE = 428015            # the prompt size when the spec was written
LIMIT = 428035             # the recorded limit, not to be raised
READER_PAGES = ["docs/ADOPTING.md", "docs/AGENTS.md", "docs/DOMAIN-MODEL.md", "docs/USER-JOURNEY.md", "docs/spec-documents.md",
                "docs/img/spec-documents.svg", "site/src/content/docs/compare.md", "site/src/content/docs/concepts/domain-model.md",
                "plugins/component/README.md", "plugins/system/README.md", "plugins/issue/README.md"]
USABLE = re.compile(r"/(component|system):explore|explore first|DECIDED:")


def test_the_prompts_are_6000_bytes_smaller_and_the_limit_is_not_raised_ac_299_8():  # AC-299.8
    assert promptrules.prompt_bytes(ROOT) <= BEFORE - 6000
    register = yaml.safe_load((ROOT / "docs" / "rules" / "register.yml").read_text())
    assert register["baseline"]["prompt_bytes"] <= LIMIT


def test_rules_check_and_the_docs_check_pass_ac_299_8(capsys):  # AC-299.8
    assert (ROOT / "plugins" / "component" / "commands" / "explore.md").is_file()
    assert "moved-to" in (ROOT / "plugins" / "component" / "commands" / "explore.md").read_text()   # the end state: the tombstones exist
    p = subprocess.run([sys.executable, "scripts/check-docs.py"], cwd=ROOT, capture_output=True, text=True)
    assert p.returncode == 0, p.stdout + p.stderr
    assert cplat.main(["platform", "rules", "check", "--repo", str(ROOT)]) == 0
    capsys.readouterr()


def test_no_reader_page_presents_an_explore_command_as_usable_ac_299_8():  # AC-299.8
    hits = [rel for rel in READER_PAGES if USABLE.search((ROOT / rel).read_text())]
    assert hits == []
    assert "Exploration" not in (ROOT / "docs" / "img" / "spec-documents.svg").read_text()


def test_adr_107_says_it_is_retired_with_the_figures_ac_299_8():  # AC-299.8
    text = (ROOT / "docs" / "adr" / "107-explore-hands-its-decisions-to-the-spec-inline.md").read_text()
    assert re.search(r"(?m)^\*\*Status:\*\* Retired", text)
    for figure in ("17", "0.12", "0.10", "87", "6.18", "2.40", "428,015", "428,035", "1811"):
        assert figure in text, figure
    index = [ln for ln in (ROOT / "docs" / "adr" / "README.md").read_text().splitlines() if "107" in ln and "explore" in ln.lower()]
    assert index and "retired" in index[0].lower()


FRAGMENT = {          # what the fragment names, and what each must be followed by on its line
    "/component:explore": ("/component:spec",),
    "/system:explore": ("/system:spec",),
    "cplat explore": ('cplat spec related',),
    "--explored": ("no replacement",),
    "cplat spec discard": ("no replacement",),
    "explore-stop": ("no replacement",),
}


def test_a_breaking_fragment_names_every_removed_part_with_its_replacement_ac_299_8():  # AC-299.8
    entries = [e for e in changelog_entry("no replacement", fragment="299-*.breaking.md") if "explore-stop" in e]
    assert entries, "docs/changelog.d/299-retire-the-explore-commands.breaking.md"
    entry = entries[0]
    for name, replacements in FRAGMENT.items():
        lines = [ln for ln in entry.splitlines() if name in ln]
        assert lines, name
        assert any(r in ln for ln in lines for r in replacements), (name, lines)
