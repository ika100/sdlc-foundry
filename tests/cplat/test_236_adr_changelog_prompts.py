"""Spec 236 (#1263), AC-236.8: the ADR (in the ADR index) and the changelog fragment; and the prompts that read the UNKNOWN verdict
(AC-236.1, AC-236.5). Structure, not sentences (spec 168): files, index links, the words a caller must find."""
import re

import core
from changelog_support import changelog_entry

ROOT = core.PLATFORM_ROOT
ADR_DIR = ROOT / "docs" / "adr"


def adr():
    found = sorted(ADR_DIR.glob("*-gates-decide-from-structured-data.md"))
    assert len(found) == 1, "one ADR named gates-decide-from-structured-data"
    return found[0]


def test_an_adr_states_the_rule_and_the_index_lists_it_ac_236_8():  # AC-236.8
    path = adr()
    text = path.read_text()
    assert re.match(r"\d{3}-", path.name)
    assert "UNKNOWN" in text and "Re-check" in text   # interface: the verdict word and the line a caller reads
    assert "## Decision" in text and "## Consequences" in text and "## Context" in text
    index = (ADR_DIR / "README.md").read_text()
    assert f"]({path.name})" in index


def test_the_changelog_fragment_names_the_scan_upload_and_the_update_consequence_ac_236_8():  # AC-236.8
    entries = changelog_entry("image-scan-")
    assert entries, "a changelog entry that mentions the image-scan artifacts"
    text = entries[0]
    assert "UNKNOWN" in text and "/platform:update" in text and "(#1263)" in text
    assert changelog_entry("236", fragment="236-*.changed.md") or changelog_entry("#1263")


def test_the_release_command_reads_unknown_exit_3_and_never_tags_on_it_ac_236_1():  # AC-236.1
    text = (ROOT / "plugins/component/commands/release.md").read_text()
    assert "UNKNOWN:" in text and "Re-check:" in text    # interface: the lines `cplat component release` prints
    assert "TIMEOUT:" not in text                         # interface: `release wait` no longer answers it


def test_the_promote_command_repeats_unknown_lines_with_their_recheck_ac_236_5():  # AC-236.5
    text = (ROOT / "plugins/instance/commands/promote.md").read_text()
    assert "UNKNOWN:" in text and "Re-check:" in text    # interface: the lines the evidence prints
