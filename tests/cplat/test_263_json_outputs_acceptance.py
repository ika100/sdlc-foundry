"""Spec 263: six cplat --json outputs are public and stable (acceptance tests).

Seam: `json_outputs` (parse the page, check a document, compare pages, `schema_problems` in a tmp git repo), the house rule
`json-schema` of `house_rules.check`, the real page `docs/JSON-OUTPUTS.md` and the fixture documents of
`support_json_outputs.documents`.
"""
import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
NAMES = ("cplat next --json", "cplat needs --json", "cplat dispatch status --json",
         "cplat dispatch plan --json", "cplat dispatch report --json", "cplat runs --json")
HEAD_ROW = "| Field | Type | Null | Meaning |\n|---|---|---|---|\n"
SCHEMA_ROW = ("schema", "integer", "no")


def jo():
    import json_outputs
    return json_outputs


def table(rows):
    return HEAD_ROW + "".join(f"| `{p}` | {t} | {n} | Meaning of {p}. |\n" for p, t, n in rows)


def page(extra=None, schemas=None, only=None):
    """A page with the six outputs; `extra` maps an output name to its rows besides `schema`."""
    extra, schemas = extra or {}, schemas or {}
    out = "# Public JSON outputs\n\nIntro.\n\n## Rules\n\n- A rule.\n\n"
    for name in only or NAMES:
        rows = [SCHEMA_ROW, *extra.get(name, [])]
        out += f"## `{name}`\n\nSchema: {schemas.get(name, 1)}\n\nWhat it is for.\n\n{table(rows)}\n"
    return out


def parsed(text):
    return jo().parse_page(text)


ST = "cplat dispatch status --json"
NX = "cplat next --json"


def out_of(rows, name=ST, schema=1):
    return parsed(page({name: rows}, {name: schema}))[name]


# ---------------------------------------------------------------- AC-263.1: the page


def real_page():
    return parsed((ROOT / jo().PAGE).read_text())


def test_page_names_exactly_the_six_outputs():  # AC-263.1
    assert tuple(real_page()) == NAMES == tuple(jo().OUTPUTS)


def test_page_names_a_schema_number_of_one_for_each_output():  # AC-263.1
    assert {n: o.schema for n, o in real_page().items()} == dict.fromkeys(NAMES, 1)


def test_every_page_row_has_type_null_and_meaning():  # AC-263.1
    for name, output in real_page().items():
        assert output.fields, name
        for path, field in output.fields.items():
            assert field.path == path
            assert field.type in jo().TYPES, (name, path)
            assert field.null in ("no", "yes", "absent"), (name, path)
            assert field.meaning.strip(), (name, path)


def test_every_output_lists_its_schema_field_as_a_non_null_integer():  # AC-263.1
    for name, output in real_page().items():
        f = output.fields["schema"]
        assert (f.type, f.null) == ("integer", "no"), name


def test_page_lists_nested_fields_to_the_depth_a_consumer_reads():  # AC-263.1
    for name, output in real_page().items():
        assert any("." in p or "[]" in p for p in output.fields), name
        assert len(output.fields) >= 3, name
        assert any("." not in p and "[]" not in p and p != "schema" for p in output.fields), name


def test_plan_origin_is_listed_for_dispatch_status_and_plan():  # AC-263.1
    pages = real_page()
    for name in (ST, "cplat dispatch plan --json"):
        assert "plan.origin" in pages[name].fields, name


# ---------------------------------------------------------------- AC-263.2: the rules


def rules_text():
    text = (ROOT / jo().PAGE).read_text()
    m = re.search(r"^## Rules\s*$(.*?)(?=^## )", text, re.M | re.S)
    assert m, "the page has a `## Rules` section"
    return re.sub(r"\s+", " ", m[1].lower())


def test_page_states_other_json_outputs_are_internal():  # AC-263.2
    text = rules_text()
    assert "internal" in text and "other" in text


def test_page_states_fields_may_be_added_and_consumers_ignore_unknown_ones():  # AC-263.2
    text = rules_text()
    assert "added" in text and "ignore" in text


def test_page_states_breaking_changes_raise_schema_and_get_a_changelog_entry():  # AC-263.2
    text = rules_text()
    for word in ("removing", "renaming", "type", "meaning", "schema", "changelog"):
        assert word in text, word


def test_page_states_one_schema_per_release_so_consumers_pin():  # AC-263.2
    text = rules_text()
    assert "pin" in text and "schema" in text


# ---------------------------------------------------------------- the grammar (AC-263.3 needs it)


def test_page_parsing_errors_name_the_problem():  # AC-263.3
    bad_row = page().replace("| `schema` | integer | no |", "| `schema` | int | no |", 1)
    with pytest.raises(jo().PageError):
        parsed(bad_row)
    with pytest.raises(jo().PageError):
        parsed(page().replace("Schema: 1\n", "", 1))
    with pytest.raises(jo().PageError):
        parsed(page({NX: [("a", "object", "no"), ("a", "object", "no")]}))
    with pytest.raises(jo().PageError):
        parsed(page({NX: [("a.b", "string", "no")]}))


def test_empty_page_text_parses_to_nothing():  # AC-263.4
    assert parsed("") == {}


# ---------------------------------------------------------------- AC-263.3: the check of one document


def test_a_conforming_document_has_no_problem_and_extra_fields_are_ignored():  # AC-263.3
    o = out_of([("a", "string", "no"), ("b", "object", "no"), ("b.c", "integer", "no")])
    assert jo().check_output(o, {"schema": 1, "a": "x", "b": {"c": 2, "extra": [1]}, "unlisted": True}) == []


def test_a_missing_field_fails_naming_output_and_field():  # AC-263.3
    o = out_of([("a", "string", "no")])
    problems = jo().check_output(o, {"schema": 1})
    assert len(problems) == 1 and ST in problems[0] and "a" in problems[0] and "missing" in problems[0]


def test_a_field_of_another_type_fails_naming_output_and_field():  # AC-263.3
    o = out_of([("a", "string", "no")])
    problems = jo().check_output(o, {"schema": 1, "a": 5})
    assert len(problems) == 1 and ST in problems[0] and "a" in problems[0]
    assert "integer" in problems[0] and "string" in problems[0]


def test_a_bool_is_neither_an_integer_nor_a_number():  # AC-263.3
    o = out_of([("i", "integer", "no"), ("n", "number", "no"), ("b", "boolean", "no")])
    assert len(jo().check_output(o, {"schema": 1, "i": True, "n": False, "b": True})) == 2
    assert jo().check_output(o, {"schema": 1, "i": 1, "n": 1.5, "b": False}) == []
    assert jo().check_output(o, {"schema": 1, "i": 1, "n": 2, "b": False}) == []
    assert len(jo().check_output(o, {"schema": 1, "i": 1.5, "n": 1, "b": 0})) == 2


def test_object_and_array_types_are_checked():  # AC-263.3
    o = out_of([("o", "object", "no"), ("l", "array", "no")])
    assert jo().check_output(o, {"schema": 1, "o": {}, "l": []}) == []
    assert len(jo().check_output(o, {"schema": 1, "o": [], "l": {}})) == 2


def test_null_passes_where_the_page_allows_it_and_fails_where_it_does_not():  # AC-263.3
    o = out_of([("y", "string", "yes"), ("n", "string", "no")])
    assert jo().check_output(o, {"schema": 1, "y": None, "n": "x"}) == []
    problems = jo().check_output(o, {"schema": 1, "y": None, "n": None})
    assert len(problems) == 1 and "n" in problems[0] and "null" in problems[0]
    assert jo().check_output(o, {"schema": 1, "y": None}) != []          # `yes` still needs the key


def test_an_absent_field_may_be_missing_but_not_null():  # AC-263.3
    o = out_of([("p", "string", "absent")])
    assert jo().check_output(o, {"schema": 1}) == []
    assert jo().check_output(o, {"schema": 1, "p": "x"}) == []
    assert len(jo().check_output(o, {"schema": 1, "p": None})) == 1


def test_nested_fields_are_checked_through_objects_and_list_items():  # AC-263.3
    o = out_of([("slots", "object", "no"), ("slots.units", "array", "no"), ("slots.units[].phase", "string", "no")])
    assert jo().check_output(o, {"schema": 1, "slots": {"units": [{"phase": "x"}, {"phase": "y"}]}}) == []
    problems = jo().check_output(o, {"schema": 1, "slots": {"units": [{"phase": "x"}, {"phase": 3}]}})
    assert len(problems) == 1 and "slots.units[].phase" in problems[0]
    problems = jo().check_output(o, {"schema": 1, "slots": {"units": [{}]}})
    assert len(problems) == 1 and "slots.units[].phase" in problems[0]


def test_children_of_a_null_parent_or_an_empty_list_are_not_checked():  # AC-263.3
    o = out_of([("slots", "object", "yes"), ("slots.units", "array", "no"), ("slots.units[].phase", "string", "no")])
    assert jo().check_output(o, {"schema": 1, "slots": None}) == []
    assert jo().check_output(o, {"schema": 1, "slots": {"units": []}}) == []


def test_a_missing_parent_is_reported_once():  # AC-263.3
    o = out_of([("slots", "object", "no"), ("slots.units", "array", "no"), ("slots.units[].phase", "string", "no")])
    problems = jo().check_output(o, {"schema": 1})
    assert len(problems) == 1 and "slots" in problems[0]


def test_a_list_of_scalars_is_typed_by_its_items():  # AC-263.3
    o = out_of([("u", "array", "no"), ("u[]", "string", "no")])
    assert jo().check_output(o, {"schema": 1, "u": ["a", "b"]}) == []
    assert len(jo().check_output(o, {"schema": 1, "u": ["a", 1]})) == 1


def test_a_different_schema_number_fails_naming_the_output():  # AC-263.3
    o = out_of([])
    problems = jo().check_output(o, {"schema": 2})
    assert len(problems) == 1 and ST in problems[0] and "schema" in problems[0]
    assert "1" in problems[0] and "2" in problems[0]
    assert len(jo().check_output(o, {"schema": "1"})) == 1
    assert len(jo().check_output(o, {})) == 1
    assert jo().check_output(o, {"schema": 1}) == []


def test_reached_lists_the_paths_with_a_non_null_value_in_some_document():  # AC-263.3
    o = out_of([("a", "string", "yes"), ("l", "array", "no"), ("l[].x", "integer", "no"), ("p", "string", "absent")])
    docs = [{"schema": 1, "a": None, "l": []}, {"schema": 1, "a": "v", "l": [{"x": 1}]}]
    assert jo().reached(o, docs) == {"schema", "a", "l", "l[].x"}
    assert jo().reached(o, docs[:1]) == {"schema", "l"}


# ---------------------------------------------------------------- AC-263.4: the comparison with the latest release


def pages_pair(old_rows, new_rows, old_schema=1, new_schema=1):
    return (parsed(page({ST: old_rows}, {ST: old_schema})), parsed(page({ST: new_rows}, {ST: new_schema})))


def test_an_unchanged_page_has_no_difference():  # AC-263.4
    old, new = pages_pair([("a", "string", "no")], [("a", "string", "no")])
    assert jo().compare(old, new, since="v1.0.0") == []


def test_added_fields_never_fail_the_comparison():  # AC-263.4
    old, new = pages_pair([("a", "string", "no")], [("a", "string", "no"), ("b", "string", "no")])
    assert jo().compare(old, new) == []


def test_a_field_removed_from_the_page_fails_without_a_higher_schema():  # AC-263.4
    old, new = pages_pair([("a", "string", "no"), ("b", "string", "no")], [("a", "string", "no")])
    problems = jo().compare(old, new, since="v1.0.0")
    assert len(problems) == 1 and ST in problems[0] and "b" in problems[0] and "v1.0.0" in problems[0]


def test_a_type_change_fails_without_a_higher_schema():  # AC-263.4
    old, new = pages_pair([("a", "string", "no")], [("a", "integer", "no")])
    problems = jo().compare(old, new)
    assert len(problems) == 1 and ST in problems[0] and "a" in problems[0]
    assert "string" in problems[0] and "integer" in problems[0]


def test_a_field_that_may_now_be_null_fails_but_narrowing_to_no_does_not():  # AC-263.4
    old, new = pages_pair([("a", "string", "no")], [("a", "string", "yes")])
    assert len(jo().compare(old, new)) == 1
    old, new = pages_pair([("a", "string", "yes")], [("a", "string", "no")])
    assert jo().compare(old, new) == []


def test_a_higher_schema_allows_removal_and_type_change():  # AC-263.4
    old, new = pages_pair([("a", "string", "no"), ("b", "string", "no")], [("a", "integer", "no")], new_schema=2)
    assert jo().compare(old, new) == []


def test_a_lower_schema_does_not_count_as_raised():  # AC-263.4
    old, new = pages_pair([("b", "string", "no")], [], old_schema=2, new_schema=1)
    assert len(jo().compare(old, new)) == 1


def test_an_output_missing_from_the_new_page_counts_as_not_raised():  # AC-263.4
    old = parsed(page({ST: [("a", "string", "no")]}))
    new = parsed(page(only=[n for n in NAMES if n != ST]))
    problems = jo().compare(old, new)
    assert problems and all(ST in p for p in problems)


def test_an_empty_baseline_has_no_difference():  # AC-263.4
    assert jo().compare({}, parsed(page())) == []


def test_raised_lists_outputs_whose_schema_went_up():  # AC-263.4
    old = parsed(page())
    new = parsed(page(schemas={ST: 2, NX: 3}))
    assert jo().raised(old, new) == {ST: (1, 2), NX: (1, 3)}
    assert jo().raised(new, old) == {}
    assert jo().raised({}, new) == {}


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.com",
                           "-c", "commit.gpgsign=false", "-c", "tag.gpgsign=false", *args],
                          capture_output=True, text=True, check=True).stdout


@pytest.fixture
def repo(tmp_path):
    git(tmp_path, "init", "-q", "-b", "main")
    (tmp_path / "README.md").write_text("x\n")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-q", "-m", "init")
    return tmp_path


def write_page(repo, text):
    (repo / "docs").mkdir(exist_ok=True)
    (repo / jo().PAGE).write_text(text)


def commit_all(repo, msg="c"):
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", msg)


def test_latest_release_is_the_newest_v_tag_reachable_and_none_without_one(repo):  # AC-263.4
    assert jo().latest_release(repo) is None
    git(repo, "tag", "v1.0.0")
    (repo / "a").write_text("a")
    commit_all(repo)
    git(repo, "tag", "v1.1.0")
    git(repo, "tag", "other-tag")
    assert jo().latest_release(repo) == "v1.1.0"
    assert jo().latest_release(repo / "does-not-exist") is None


def test_page_at_returns_the_page_text_at_a_ref_or_none(repo):  # AC-263.4
    git(repo, "tag", "v1.0.0")
    assert jo().page_at(repo, "v1.0.0") is None
    write_page(repo, page())
    commit_all(repo)
    git(repo, "tag", "v1.1.0")
    assert jo().page_at(repo, "v1.1.0") == page()
    assert jo().page_at(repo, "v1.0.0") is None
    assert jo().page_at(repo, "no-such-ref") is None


# ---------------------------------------------------------------- AC-263.5: the house rule


def test_names_raise_wants_the_output_and_its_new_number_ignoring_case():  # AC-263.5
    text = "**`cplat dispatch status --json` now carries Schema 2.** Field x is gone."
    assert jo().names_raise(text, ST, 2)
    assert not jo().names_raise(text, ST, 3)
    assert not jo().names_raise(text, NX, 2)
    assert not jo().names_raise("cplat dispatch status --json is better", ST, 2)
    assert jo().names_raise("cplat next --json: schema 2", NX, 2)


def released(repo, text=None):
    write_page(repo, text or page({ST: [("a", "string", "no")]}))
    commit_all(repo, "page")
    git(repo, "tag", "v1.0.0")


def fragment(repo, text, name="263-raise.changed.md"):
    d = repo / "docs" / "changelog.d"
    d.mkdir(parents=True, exist_ok=True)
    (d / name).write_text(text)


def test_a_raised_schema_without_a_fragment_is_a_problem(repo):  # AC-263.5
    released(repo)
    write_page(repo, page({ST: []}, {ST: 2}))
    problems = jo().schema_problems(repo)
    assert len(problems) == 1
    assert ST in problems[0] and "schema 2" in problems[0] and "v1.0.0" in problems[0]
    assert problems[0].startswith("json-schema")


def test_a_raised_schema_with_a_fragment_naming_output_and_number_passes(repo):  # AC-263.5
    released(repo)
    write_page(repo, page({ST: []}, {ST: 2}))
    fragment(repo, f"**`{ST}` raised to schema 2 (#1).** Field a is gone.\n")
    assert jo().schema_problems(repo) == []


def test_a_fragment_for_another_output_or_number_does_not_count(repo):  # AC-263.5
    released(repo)
    write_page(repo, page({ST: []}, {ST: 2}))
    fragment(repo, f"**`{NX}` raised to schema 2 (#1).** x.\n", "263-a.changed.md")
    fragment(repo, f"**`{ST}` raised to schema 3 (#1).** x.\n", "263-b.changed.md")
    assert len(jo().schema_problems(repo)) == 1


def test_each_raised_output_needs_its_own_fragment(repo):  # AC-263.5
    released(repo)
    write_page(repo, page({ST: []}, {ST: 2, NX: 2}))
    fragment(repo, f"**`{ST}` raised to schema 2.** x.\n")
    problems = jo().schema_problems(repo)
    assert len(problems) == 1 and NX in problems[0]


def test_an_unchanged_or_lower_schema_is_no_problem(repo):  # AC-263.5
    released(repo)
    write_page(repo, page({ST: [("a", "string", "no")]}))
    assert jo().schema_problems(repo) == []


def test_no_page_no_tag_or_no_page_at_the_tag_is_no_problem(repo):  # AC-263.5
    assert jo().schema_problems(repo) == []                     # no page, no tag
    write_page(repo, page({ST: []}, {ST: 2}))
    assert jo().schema_problems(repo) == []                     # a page, no tag


def test_a_tag_without_the_page_is_an_empty_baseline(repo):  # AC-263.5
    git(repo, "tag", "v1.0.0")
    write_page(repo, page({ST: []}, {ST: 2}))
    commit_all(repo)
    assert jo().schema_problems(repo) == []


def test_a_current_page_that_does_not_parse_is_one_problem(repo):  # AC-263.5
    released(repo)
    write_page(repo, page().replace("| `schema` | integer | no |", "| `schema` | int | no |", 1))
    problems = jo().schema_problems(repo)
    assert len(problems) == 1 and problems[0].startswith("json-schema: docs/JSON-OUTPUTS.md")


def check(repo, rules=("json-schema",)):
    import house_rules
    return house_rules.check(repo, title="feat(x): y", body="", labels=[], base="HEAD", fix=False, rules=rules)[1]


def test_house_rule_json_schema_is_registered():  # AC-263.5
    import house_rules
    assert "json-schema" in house_rules.RULES
    assert "json-schema" in house_rules.PR_OPEN_RULES


def test_house_rule_fails_a_raised_schema_without_a_fragment_and_passes_with_one(repo):  # AC-263.5
    released(repo)
    write_page(repo, page({ST: []}, {ST: 2}))
    problems = check(repo)
    assert len(problems) == 1 and ST in problems[0] and "schema 2" in problems[0]
    fragment(repo, f"**`{ST}` raised to schema 2 (#1).** Field a is gone.\n")
    assert check(repo) == []


def test_house_rule_only_runs_when_named_and_when_the_page_exists(repo):  # AC-263.5
    released(repo)
    write_page(repo, page({ST: []}, {ST: 2}))
    assert check(repo, rules=("pr-title",)) == []
    (repo / jo().PAGE).unlink()
    assert check(repo) == []


# ---------------------------------------------------------------- AC-263.6: the release guard


def test_guard_the_producers_of_the_six_outputs_keep_schema_one():  # AC-263.6 (guard)
    # The documents against the page are held by the coders' check (tests/cplat/test_json_outputs_contract.py, fixture
    # documents of support_json_outputs); this guard holds the number the producers print today.
    import dispatch_view
    import needs
    import nextcmd
    import runlist
    for module in (nextcmd, needs, dispatch_view, runlist):
        assert module.SCHEMA == 1 and not isinstance(module.SCHEMA, bool), module.__name__


def test_guard_the_plan_usage_source_stays_in_the_plan_document():  # AC-263.6 (guard)
    from types import SimpleNamespace

    import dispatch_pace
    document = dispatch_pace.doc(dispatch_pace.Pace(source="reading", origin="statusline"), SimpleNamespace(values={}))
    assert document["origin"] == "statusline"
