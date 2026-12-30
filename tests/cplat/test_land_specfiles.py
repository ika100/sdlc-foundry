"""Unit tests of land_specfiles, the text-only settlement of a spec's own spec.md and plan.md (spec 266, AC-266.8)."""
import pytest

import land_specfiles
import spec
from test_spec import PLAN, SPEC

BASE = SPEC.format(status="approved", questions="None.")
BLOCK_PLAN = """---
spec_id: 007-price-alerts
spec_hash: 0123456789ab
tasks:
  - id: t1
    title: model
    files: [a.py]
    covers: [AC-007.1]
  - id: t2
    title: hook
    files: [b.py]
    covers: [AC-007.2]
---

Prose.
"""


def test_owns_matches_exactly_the_two_files_and_never_an_empty_folder():
    assert land_specfiles.owns("docs/specs/007-x", "docs/specs/007-x/spec.md")
    assert land_specfiles.owns("docs/specs/007-x", "docs/specs/007-x/plan.md")
    assert not land_specfiles.owns("docs/specs/007-x", "docs/specs/007-x/design.md")
    assert not land_specfiles.owns("docs/specs/007-x", "docs/specs/007-xy/spec.md")
    assert not land_specfiles.owns("", "/spec.md")


def test_main_changed_the_assumptions_and_the_branch_the_status_and_the_changelog():
    ours = BASE.replace("status: approved", "status: building") + "- 2026-12-01 building\n"
    theirs = BASE.replace("## Open questions\n\nNone.", "## Open questions\n\nWhich channel?") + "- 2026-12-02 reworded\n"
    merged = land_specfiles.merge_spec(BASE, ours, theirs)
    lines = merged.splitlines()
    assert "status: building" in lines and "Which channel?" in lines
    assert lines.count("- 2026-12-01 building") == 1 and lines.count("- 2026-12-02 reworded") == 1
    assert lines.count("- 2026-10-01 created") == 1


def test_a_changelog_line_both_sides_have_is_kept_once():
    both = BASE + "- 2026-12-01 same\n"
    merged = land_specfiles.merge_spec(BASE, both, both.replace("None.", "Later."))
    assert merged.splitlines().count("- 2026-12-01 same") == 1


def test_both_sides_changing_one_criterion_differs_and_names_it():
    ours = BASE.replace("an email is sent", "two emails are sent")
    theirs = BASE.replace("an email is sent", "a push is sent")
    with pytest.raises(land_specfiles.Differs) as exc:
        land_specfiles.merge_spec(BASE, ours, theirs)
    assert exc.value.criteria == ("AC-007.1",)


def test_both_sides_changing_different_sections_differs_with_the_section_names():
    ours = BASE.replace("- SMS\n", "- SMS\n- Fax\n")
    theirs = BASE.replace("Traders miss moves.", "Traders lose money.")
    with pytest.raises(land_specfiles.Differs) as exc:
        land_specfiles.merge_spec(BASE, ours, theirs)
    assert set(exc.value.what) >= {"non-goals", "problem"} and exc.value.criteria == ()


def test_a_missing_stage_differs():
    with pytest.raises(land_specfiles.Differs):
        land_specfiles.merge_spec(BASE, "", BASE)
    with pytest.raises(land_specfiles.Differs):
        land_specfiles.merge_plan(PLAN, PLAN, "")


@pytest.mark.parametrize("plan", [PLAN.format(hash="0123456789ab"), BLOCK_PLAN], ids=["flow", "block"])
def test_plan_takes_mains_prose_and_keeps_the_done_marks_of_the_run(plan):
    base = plan
    ours = spec._set_done_in_text(base, "t1")
    theirs = base.rstrip("\n") + "\n\nMain's note.\n"
    merged = land_specfiles.merge_plan(base, ours, theirs)
    assert "Main's note." in merged
    meta = spec.FRONT.match(merged).group(1)
    import yaml
    tasks = {t["id"]: t for t in yaml.safe_load(meta)["tasks"]}
    assert tasks["t1"]["done"] is True and not tasks["t2"].get("done")


def test_a_plan_changed_on_both_sides_differs():
    base = BLOCK_PLAN
    ours = base.replace("title: model", "title: models")
    theirs = base.replace("title: model", "title: schema")
    with pytest.raises(land_specfiles.Differs) as exc:
        land_specfiles.merge_plan(base, ours, theirs)
    assert exc.value.what == ("plan.md",)


def test_a_plan_changed_only_by_ours_is_ours():
    ours = BLOCK_PLAN.replace("title: model", "title: models")
    assert land_specfiles.merge_plan(BLOCK_PLAN, ours, BLOCK_PLAN) == ours


def _hash_of(text: str) -> str:
    return land_specfiles._criteria_hash(text)


def test_the_hash_guard_passes_for_a_matching_plan_and_names_the_criteria_otherwise():
    plan = BLOCK_PLAN.replace("0123456789ab", _hash_of(BASE))
    land_specfiles.check_hash(BASE, BASE, plan)
    merged = BASE.replace("an email is sent", "a push is sent")
    with pytest.raises(land_specfiles.Differs) as exc:
        land_specfiles.check_hash(BASE, merged, plan)
    assert exc.value.criteria == ("AC-007.1",) and exc.value.what == ("acceptance criteria hash",)


def test_the_hash_guard_reads_an_all_digit_hash_as_text():
    digits = _hash_of(BASE)
    if digits.isdigit():
        land_specfiles.check_hash(BASE, BASE, BLOCK_PLAN.replace("0123456789ab", digits))
    plan = BLOCK_PLAN.replace("0123456789ab", "123456789012")
    with pytest.raises(land_specfiles.Differs):
        land_specfiles.check_hash(BASE, BASE, plan)
