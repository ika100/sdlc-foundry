"""Spec 230 acceptance tests: the review before the freeze checks the whole design and the other tests, and records kinds
(AC-230.1, AC-230.3).

Seams: `testreview.KINDS` / `findings_line` / `commit`, `cplat component build reviewed ... --finding` (spec 179's `world`
repo), and the structure of `reviewer.md` and the build command's Phase 1. Contract: design.md sections 1 and 2. The
agent's own behaviour is proved by the seeded benchmark (AC-230.2, test_230_seed_eval.py), never by prompt wording.
"""
import importlib
import re

import pytest

from core import PlatformError
from changelog_support import changelog_entry
from test_179_test_review import SUBJECT, body_of, phase, read, reviewed, world  # noqa: F401  (fixture, helpers)
from units131_support import SPEC_ID, git, head


def tr():
    return importlib.import_module("testreview")

KINDS = ("fixture", "contract", "design", "test pair", "criterion")
UNKNOWN = "ERROR: unknown finding kind '{}'; allowed kinds: fixture, contract, design, test pair, criterion"


# ---------------- AC-230.1: the five kinds ----------------

def test_the_five_kinds_are_defined_once_in_this_order_ac_230_1():  # AC-230.1
    assert tr().KINDS == KINDS


def test_the_reviewer_names_every_kind_in_order_and_the_reply_format_ac_230_1():  # AC-230.1
    text = read("plugins/svc/agents/reviewer.md")
    mode = text[text.index("**Test-review mode.**"):]
    assert all(f"`{k}`" in mode for k in KINDS), "the reviewer does not name all five kinds"
    at = [mode.index(f"`{k}`") for k in KINDS]  # interface: the kinds are exact strings the build passes to --finding
    assert at == sorted(at), dict(zip(KINDS, at))
    assert "TEST FINDINGS: " in mode and "TEST FINDINGS: none" in mode  # interface: the reply lines the build parses
    assert "`+`" in mode or " + " in mode        # a test pair names both tests


def test_the_reviewer_reads_the_whole_design_and_the_other_tests_ac_230_1():  # AC-230.1
    text = read("plugins/svc/agents/reviewer.md")
    mode = text[text.index("**Test-review mode.**"):]
    first = mode.split("\n\n")[0] if "Design" in mode.split("\n\n")[0] else mode
    assert "Design" in first and "TRACE" in first and "Criteria" in first  # interface: the input names the build passes
    assert re.search(r"design\.md|whole design|every section", mode, re.I)
    assert re.search(r"other (?:traced )?tests|each other|all (?:traced )?tests", mode, re.I)


def test_build_phase_1_passes_the_whole_design_to_the_reviewer_ac_230_1():  # AC-230.1
    bullet = next(ln for ln in phase(1).splitlines() if "**Test-review mode.**" in ln)
    assert "`Design`" in bullet and "`Contract`" not in bullet   # interface: the input name of the reviewer's mode
    assert re.search(r"whole|verbatim|every section", bullet, re.I)
    assert "none" in bullet                      # a spec without a design.md


def test_build_phase_1_maps_findings_to_the_flag_and_skips_the_tester_on_none_ac_230_1():  # AC-230.1
    p1 = phase(1)
    reviewed_bullet = next(ln for ln in p1.splitlines() if "cplat component build reviewed" in ln)
    assert "--finding '<kind>'" in reviewed_bullet and "--findings" not in reviewed_bullet.replace("--finding '", "")
    assert re.search(r"no finding|without finding|TEST FINDINGS: none", p1)   # interface: the reply the build reads


def test_a_changelog_entry_names_the_change_ac_230_1():  # AC-230.1
    assert changelog_entry(re.compile(r"#1046\b"))


# ---------------- AC-230.3: findings_line and the command ----------------

@pytest.mark.parametrize("n,kinds,line", [
    (0, None, "findings: 0"), (2, None, "findings: 2"), (0, [], "findings: 0"),
    (3, ["fixture", "test pair", "fixture"], "findings: 3 (fixture 2, test pair 1)"),
    (2, ["criterion", "design"], "findings: 2 (design 1, criterion 1)"),
    (5, list(KINDS), "findings: 5 (fixture 1, contract 1, design 1, test pair 1, criterion 1)"),
])
def test_findings_line_counts_kinds_in_kind_order_ac_230_3(n, kinds, line):  # AC-230.3
    assert tr().findings_line(n, kinds) == line


def test_findings_line_refuses_an_unknown_kind_ac_230_3():  # AC-230.3
    with pytest.raises(PlatformError):
        tr().findings_line(1, ["style"])


def test_the_commit_records_the_kinds_ac_230_3(world):  # AC-230.3
    try:
        sha = tr().commit(world, SPEC_ID, 2, [], ["design", "design"])
    except TypeError as e:
        raise AssertionError(f"commit takes no kinds yet: {e}") from None
    assert sha == head(world)
    assert body_of(world).splitlines()[0] == "findings: 2 (design 2)"


def test_the_command_records_each_kind_found_ac_230_3(world, capsys):  # AC-230.3
    rc, out, err = reviewed(capsys, world, "--finding", "fixture", "--finding", "test pair", "--finding", "fixture")
    assert rc == 0, err
    assert git(world, "log", "-1", "--format=%s") == SUBJECT
    assert body_of(world).splitlines()[0] == "findings: 3 (fixture 2, test pair 1)"
    assert out.strip() == f"REVIEWED {head(world)[:7]}: 3 findings, 0 unresolved"


def test_the_command_lists_kinds_in_kind_order_and_keeps_unresolved_lines_ac_230_3(world, capsys):  # AC-230.3
    unresolved = "tests/test_alerts.py::test_alert | AC-007.1 | design: the fixture sends nothing"
    rc, out, err = reviewed(capsys, world, "--finding", "criterion", "--finding", "contract", "--unresolved", unresolved)
    assert rc == 0, err
    lines = body_of(world).splitlines()
    assert lines[0] == "findings: 2 (contract 1, criterion 1)"
    assert f"unresolved: {unresolved}" in lines
    assert out.strip() == f"REVIEWED {head(world)[:7]}: 2 findings, 1 unresolved"


@pytest.mark.parametrize("extra", [[], ["--finding", "fixture"], ["--findings", "1", "--finding", "fixture"]])
def test_an_unknown_kind_exits_1_naming_the_kinds_and_commits_nothing_ac_230_3(world, capsys, extra):  # AC-230.3
    before = head(world)
    rc, out, err = reviewed(capsys, world, *extra, "--finding", "style")
    assert rc == 1
    assert UNKNOWN.format("style") in err
    assert head(world) == before and out.strip() == ""


def test_an_unknown_kind_is_refused_before_the_already_reviewed_check_ac_230_3(world, capsys):  # AC-230.3
    reviewed(capsys, world)
    tip = head(world)
    rc, out, err = reviewed(capsys, world, "--finding", "Test Pair")
    assert rc == 1 and UNKNOWN.format("Test Pair") in err
    assert head(world) == tip


def test_a_count_that_differs_from_the_kinds_is_refused_ac_230_3(world, capsys):  # AC-230.3
    before = head(world)
    rc, out, err = reviewed(capsys, world, "--findings", "2", "--finding", "fixture", "--finding", "design", "--finding", "design")
    assert rc == 1 and "ERROR: --findings 2 does not match the 3 --finding values" in err
    assert head(world) == before


def test_a_count_equal_to_the_kinds_is_accepted_ac_230_3(world, capsys):  # AC-230.3
    rc, out, err = reviewed(capsys, world, "--findings", "2", "--finding", "fixture", "--finding", "design")
    assert rc == 0, err
    assert body_of(world).splitlines()[0] == "findings: 2 (fixture 1, design 1)"


def test_findings_without_kinds_is_still_accepted_ac_230_3(world, capsys):  # AC-230.3
    assert tr().KINDS == KINDS   # the kinds exist, yet a bare count is still accepted
    rc, out, err = reviewed(capsys, world, "--findings", "4")
    assert rc == 0, err
    assert body_of(world).splitlines()[0] == "findings: 4"
    assert out.strip() == f"REVIEWED {head(world)[:7]}: 4 findings, 0 unresolved"
