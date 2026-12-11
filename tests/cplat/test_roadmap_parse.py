"""Unit tests of `roadmap.parse` edge cases (spec 245, t1)."""
import roadmap


def items(doc, section):
    return doc.sections[section]


def test_a_wrapped_goal_is_joined_by_single_spaces():
    doc = roadmap.parse("## Now\n- **a**: first\n    second\n\tthird\n")
    assert items(doc, "Now")[0].goal == "first second third"


def test_open_continuation_and_its_wrapping():
    doc = roadmap.parse("## Now\n- **a**: goal\n  Open: why\n    and how\n")
    item = items(doc, "Now")[0]
    assert (item.goal, item.open) == ("goal", "why and how")


def test_a_blank_line_ends_the_continuation():
    doc = roadmap.parse("## Now\n- **a**: goal\n\n  indented, follows no item\n")
    assert items(doc, "Now")[0].goal == "goal" and doc.errors == []


def test_other_headings_end_a_section_and_are_ignored():
    doc = roadmap.parse("## Now\n- **a**: x\n# Title\n- **b**: y\n## Notes\n- **c**: z\n## Next\n- **d**: w\n")
    assert [i.id for i in items(doc, "Now")] == ["a"] and [i.id for i in items(doc, "Next")] == ["d"]
    assert doc.errors == []


def test_heading_case_is_ignored_and_the_section_is_named_canonically():
    doc = roadmap.parse("## NOW\n- **a**: x\n## later \n- **b**: y\n")
    assert [i.section for i in doc.items()] == ["Now", "Later"]


def test_bullets_outside_the_sections_are_ignored():
    doc = roadmap.parse("- plain\n- **x**: before\n\n## Now\n")
    assert doc.errors == [] and doc.items() == []


def test_a_long_bad_line_is_cut_at_80_characters():
    doc = roadmap.parse("## Now\n* " + "x" * 200 + "\n")
    [err] = doc.errors
    assert f"'* {'x' * 78}' under ## Now" in err and "x" * 79 not in err


def test_html_comments_are_ignored_and_keep_line_numbers():
    doc = roadmap.parse("<!-- a\n- **bad id**: x\n-->\n## Now\n- plain\n")
    assert doc.errors == ["line 5: '- plain' under ## Now is not an item line (- **<item-id>**: <goal>)"]
