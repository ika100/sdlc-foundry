"""Unit tests of `json_outputs` (spec 263, t1): the row grammar, the check's edge cases, the baseline in a tmp git repo."""
import subprocess

import pytest

import json_outputs as jo

NAME = "cplat runs --json"
HEAD = "| Field | Type | Null | Meaning |\n|---|---|---|---|\n"


def page(rows, schema=1, others=True):
    text = ""
    for name in jo.OUTPUTS if others else (NAME,):
        body = rows if name == NAME else "| `schema` | integer | no | The number. |\n"
        text += f"## `{name}`\n\nSchema: {schema if name == NAME else 1}\n\nFor x.\n\n{HEAD}{body}\n"
    return text


def row(path, type_="string", null="no"):
    return f"| `{path}` | {type_} | {null} | Meaning. |\n"


SCHEMA = row("schema", "integer")


def out(*rows, schema=1):
    return jo.parse_page(page(SCHEMA + "".join(rows), schema))[NAME]


@pytest.mark.parametrize("bad", [
    "| `a` | int | no | m |\n",                   # unknown type
    "| `a` | string | maybe | m |\n",             # unknown null
    "| `a` | string | no |  |\n",                 # no meaning
    "| a | string | no | m |\n",                  # path without backticks
    row("a") + row("a"),                           # duplicate
    row("a.b"),                                    # parent missing
    row("a[].b") + row("a", "array"),              # parent after child
])
def test_a_bad_row_is_a_page_error_with_a_line_number(bad):
    with pytest.raises(jo.PageError, match="line "):
        jo.parse_page(page(SCHEMA + bad))


def test_a_section_without_a_schema_line_is_a_page_error():
    with pytest.raises(jo.PageError, match="Schema"):
        jo.parse_page(page(SCHEMA).replace("Schema: 1\n", "", 1))


def test_other_headings_end_the_sections_and_their_tables_are_ignored():
    text = page(SCHEMA) + "## Background\n\n| `x` | nonsense |\n"
    assert tuple(jo.parse_page(text)) == jo.OUTPUTS


def test_parent_rows_of_list_items_and_scalars():
    o = out(row("u", "array"), row("u[]"), row("l", "array"), row("l[].a"), row("l[].o", "object"), row("l[].o.k"))
    assert list(o.fields) == ["schema", "u", "u[]", "l", "l[].a", "l[].o", "l[].o.k"]


def test_fields_keep_page_order():
    assert list(out(row("b"), row("a")).fields) == ["schema", "b", "a"]


def test_bool_is_not_a_number_and_an_int_is():
    o = out(row("n", "number"), row("i", "integer"))
    assert jo.check_output(o, {"schema": 1, "n": True, "i": 2}) != []
    assert jo.check_output(o, {"schema": 1, "n": 3, "i": True}) != []
    assert jo.check_output(o, {"schema": 1, "n": 3, "i": 2}) == []
    assert jo.check_output(o, {"schema": True}) != []


def test_absent_and_yes_differ_on_a_missing_key():
    o = out(row("p", "string", "absent"), row("q", "string", "yes"))
    assert jo.check_output(o, {"schema": 1, "q": None}) == []
    assert jo.check_output(o, {"schema": 1}) == ["cplat runs --json: q: missing"]
    assert jo.check_output(o, {"schema": 1, "p": None, "q": None}) == [
        "cplat runs --json: p: null, the page lists string without null"]


def test_nothing_is_checked_below_a_null_parent_or_an_empty_list():
    o = out(row("o", "object", "yes"), row("o.k"), row("l", "array"), row("l[].a"))
    assert jo.check_output(o, {"schema": 1, "o": None, "l": []}) == []
    assert jo.reached(o, [{"schema": 1, "o": None, "l": []}]) == {"schema", "l"}


def test_a_wrong_typed_parent_is_reported_once_and_hides_children():
    o = out(row("o", "object"), row("o.k"))
    assert jo.check_output(o, {"schema": 1, "o": []}) == ["cplat runs --json: o: array where the page lists object"]


def test_a_null_item_of_a_scalar_list_is_a_problem():
    o = out(row("u", "array"), row("u[]"))
    assert len(jo.check_output(o, {"schema": 1, "u": ["a", None]})) == 1


def test_schema_mismatch_line():
    assert jo.check_output(out(), {"schema": 2}) == ["cplat runs --json: schema: the page names 1, the output carries 2"]


def test_reached_counts_a_value_in_any_document_and_skips_absent_keys():
    o = out(row("a", "string", "yes"), row("p", "string", "absent"))
    assert jo.reached(o, [{"schema": 1, "a": None}, {"schema": 1, "a": "x"}]) == {"schema", "a"}
    assert jo.reached(o, []) == set()


def test_compare_reports_a_null_change_only_when_it_widens():
    old = jo.parse_page(page(SCHEMA + row("a", "string", "absent")))
    wider = jo.parse_page(page(SCHEMA + row("a", "string", "yes")))
    assert len(jo.compare(old, wider, since="v1")) == 1
    assert jo.compare(wider, jo.parse_page(page(SCHEMA + row("a"))), since="v1") == []


def test_public_adds_the_two_documents_and_parse_page_reads_the_names_it_is_given():
    assert jo.PUBLIC == jo.OUTPUTS + jo.DOCUMENTS + jo.STREAMS and len(jo.DOCUMENTS) == 2
    doc = jo.DOCUMENTS[0]
    text = page(SCHEMA) + f"## `{doc}`\n\nSchema: 1\n\nFor x.\n\n{HEAD}{SCHEMA}"
    assert tuple(jo.parse_page(text)) == jo.OUTPUTS
    assert tuple(jo.parse_page(text, names=jo.PUBLIC)) == (*jo.OUTPUTS, doc)
    assert jo.compare(jo.parse_page(text, names=jo.PUBLIC), jo.parse_page(page(SCHEMA), names=jo.PUBLIC))


def test_a_raised_document_schema_needs_a_fragment(repo):
    doc = jo.DOCUMENTS[1]
    section = f"## `{doc}`\n\nSchema: {{n}}\n\nFor x.\n\n{HEAD}{SCHEMA}"
    set_page(repo, page(SCHEMA + row("a")) + section.format(n=1))
    git(repo, "commit", "-q", "-am", "doc")
    git(repo, "tag", "v1.0.0")
    set_page(repo, page(SCHEMA + row("a")) + section.format(n=2))
    (problem,) = jo.schema_problems(repo)
    assert f"{doc} raised to schema 2" in problem


def test_names_raise_matches_the_number_as_a_whole_word():
    assert jo.names_raise(f"`{NAME}` goes to SCHEMA 2", NAME, 2)
    assert not jo.names_raise(f"`{NAME}` goes to schema 20", NAME, 2)
    assert not jo.names_raise(f"`{NAME}` schema 2", "cplat next --json", 2)


# ---- git


def git(repo, *args):
    subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.com",
                    "-c", "commit.gpgsign=false", "-c", "tag.gpgsign=false", *args],
                   capture_output=True, text=True, check=True)


@pytest.fixture
def repo(tmp_path):
    git(tmp_path, "init", "-q", "-b", "main")
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "JSON-OUTPUTS.md").write_text(page(SCHEMA + row("a")))
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-q", "-m", "page")
    return tmp_path


def set_page(repo, text):
    (repo / jo.PAGE).write_text(text)


def test_no_tag_gives_no_problem(repo):
    set_page(repo, page(SCHEMA, 2))
    assert jo.latest_release(repo) is None
    assert jo.schema_problems(repo) == []


def test_a_raise_needs_a_fragment_naming_output_and_number(repo):
    git(repo, "tag", "v1.0.0")
    set_page(repo, page(SCHEMA, 2))
    (problem,) = jo.schema_problems(repo)
    assert problem.startswith(f"json-schema: {NAME} raised to schema 2 (v1.0.0: 1); add a fragment")
    frag = repo / "docs" / "changelog.d"
    frag.mkdir()
    (frag / "9-x.changed.md").write_text(f"**`{NAME}` raised to schema 2 (#9).** a is gone.\n")
    assert jo.schema_problems(repo) == []


def test_an_unparsable_baseline_is_empty_and_a_missing_page_is_quiet(repo):
    set_page(repo, "## `cplat runs --json`\n\n| `x` | bad |\n")
    git(repo, "commit", "-q", "-am", "broken")
    git(repo, "tag", "v1.0.0")
    set_page(repo, page(SCHEMA, 2))
    assert jo.schema_problems(repo) == []
    (repo / jo.PAGE).unlink()
    assert jo.schema_problems(repo) == []
