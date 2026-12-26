"""Unit tests of the figures rule (spec 260, AC-260.5): hand-typed run figures fail, generated ones and versions pass."""
import sys

import pytest

from system_fixtures import ROOT

sys.path.insert(0, str(ROOT / "scripts"))
import docfigures  # noqa: E402

REL = "site/src/content/docs/index.mdx"


def problems(tmp_path, body):
    page = tmp_path / "page.mdx"
    page.write_text("---\ntitle: T\n---\n\n" + body)
    return docfigures.check_figures(page, REL)


@pytest.mark.parametrize("line,match", [
    ("It takes 84 min.", "84 min"),
    ("It costs USD 12.93.", "USD 1"),
    ("Tokens fell by −75 % since then.", "−75 %"),
    ("It has 11,000 tests.", "11,000 tests"),
])
def test_hand_typed_figures_fail(tmp_path, line, match):
    found = problems(tmp_path, line + "\n")
    assert len(found) == 1 and f"{REL}:5: run figure '{match}'" in found[0]


@pytest.mark.parametrize("body", [
    'It takes <Measure k="latest.minutes"/> min.\n',
    'More than <Measure k="tests.atLeast"/> tests.\n',
    "Release 5.42.1 came out on 2026-12-18.\n",
    "[Proof](/sdlc-foundry/proof/84-min/) and https://example.com/12-min\n",
    "```text\n84 min\n```\n",
    "<!-- 84 min -->\n",
    "{/* 84 min */}\n",
    "<JourneyTable />\n",
])
def test_generated_figures_versions_and_code_pass(tmp_path, body):
    assert problems(tmp_path, body) == []
