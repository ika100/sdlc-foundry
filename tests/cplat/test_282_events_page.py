"""Spec 282 acceptance tests: the event lines on the public JSON page (AC-282.2).

Seam: `json_outputs` (the page grammar of spec 263, extended by `STREAMS` and `PUBLIC` as spec 265 extended it by `DOCUMENTS`), the
real page `docs/JSON-OUTPUTS.md` and the lines the real command prints. The expected rows are written by hand from the tables of
design.md "Lines on stdout", so a page that drifts from the design fails here.
"""
import re
from pathlib import Path

import pytest

import support_282 as s

ROOT = Path(__file__).resolve().parents[2]
EVENT, CONTROL = "cplat events", "cplat events (control line)"

EVENT_FIELDS = {
    "schema": ("integer", "no"), "kind": ("string", "no"), "position": ("string", "no"), "list": ("string", "no"),
    "seq": ("integer", "no"), "at": ("string", "no"), "repo": ("string", "yes"), "ref": ("string", "yes"),
    "run_kind": ("string", "yes"), "outcome": ("string", "no")}
CONTROL_FIELDS = {"schema": ("integer", "no"), "kind": ("string", "no"), "position": ("string", "no"), "reason": ("string", "absent")}
OUTCOMES = {"run-ended": ("done", "escalated", "failed", "abandoned", "ready-to-land", "unfinished", "usage-limit", "lost"),
            "drained": ("done",), "pr-merged": ("merged",), "release-finished": ("done", "failed"),
            "benchmark-finished": ("done", "failed")}


def jo():
    import json_outputs
    return json_outputs


def page_text() -> str:
    return (ROOT / jo().PAGE).read_text()


def pages():
    j = jo()
    page = j.parse_page(page_text(), names=(*j.OUTPUTS, *j.DOCUMENTS, EVENT, CONTROL))
    missing = [n for n in (EVENT, CONTROL) if n not in page]
    assert not missing, f"the page has no section for {missing}"
    return page


def section(name: str) -> str:
    m = re.search(rf"^## `{re.escape(name)}`\s*$(.*?)(?=^## |\Z)", page_text(), re.M | re.S)
    assert m, f"the page has no section `{name}`"
    return m[1]


def real_lines():
    """The lines the command prints: an event with every field set, a drained, a start, an expired gap and a replaced gap."""
    s.write_list([s.stored(4, ref="run-4"), s.stored(5, kind="drained", repo="acme/shop-api", ref="x", run_kind=None)], pruned_through=3)
    s.emit("run-ended", repo="acme/shop-api", ref="run-6", run_kind="ship", outcome="escalated")
    lines = s.cli().lines + s.cli("--after", f"{s.LIST}:1").lines + s.cli("--after", f"{'cd' * 16}:1").lines
    return [ln for ln in lines if ln["kind"] not in s.CONTROL], [ln for ln in lines if ln["kind"] in s.CONTROL]


def test_public_is_the_six_outputs_the_documents_and_the_event_lines_ac_282_2():  # AC-282.2
    assert tuple(jo().STREAMS) == (EVENT, CONTROL)
    assert tuple(jo().PUBLIC) == tuple(jo().OUTPUTS) + tuple(jo().DOCUMENTS) + tuple(jo().STREAMS)
    assert len(jo().OUTPUTS) == 6 and len(jo().DOCUMENTS) == 2


def test_the_page_lists_both_sections_each_with_its_schema_number_ac_282_2():  # AC-282.2
    page = pages()
    assert tuple(page) == jo().PUBLIC
    assert page[EVENT].schema == 1 and page[CONTROL].schema == 1
    assert tuple(jo().parse_page(page_text())) == tuple(jo().OUTPUTS)          # spec 263's reading of the page stays


@pytest.mark.parametrize("name, expected", [(EVENT, EVENT_FIELDS), (CONTROL, CONTROL_FIELDS)])
def test_every_field_is_listed_with_type_nullability_and_a_meaning_ac_282_2(name, expected):  # AC-282.2
    fields = pages()[name].fields
    assert set(fields) == set(expected), name
    for path, (type_, null) in expected.items():
        assert (fields[path].type, fields[path].null) == (type_, null), (name, path)
        assert fields[path].meaning.strip(), (name, path)


def test_the_page_names_the_kinds_with_their_outcomes_and_says_positions_are_opaque_ac_282_2():  # AC-282.2
    text = section(EVENT)
    every_outcome = {o for outs in OUTCOMES.values() for o in outs}
    for kind, outcomes in OUTCOMES.items():
        assert f"`{kind}`" in text, kind
        others = every_outcome - set(outcomes)
        # one line (table row or sentence) of the section names this kind with exactly its outcomes: no other kind, no other outcome
        lines = [ln for ln in text.splitlines() if f"`{kind}`" in ln and all(f"`{o}`" in ln for o in outcomes)
                 and not any(f"`{o}`" in ln for o in others) and not any(f"`{k}`" in ln for k in OUTCOMES if k != kind)]
        assert lines, f"no line of the page gives `{kind}` its outcomes {outcomes}"
    body = section(EVENT) + section(CONTROL)
    assert "opaque" in body.lower() and "--after" in body
    assert "`start`" in section(CONTROL) and "`gap`" in section(CONTROL)
    assert "`expired`" in section(CONTROL) and "`replaced`" in section(CONTROL)


def test_the_page_says_a_release_may_add_kinds_without_a_new_schema_number_ac_282_2():  # AC-282.2
    flat = re.sub(r"\s+", " ", page_text().lower())
    assert "may add event kinds without a new `schema` number" in flat
    assert "ignore kinds they do not know" in flat


def test_the_intro_counts_the_event_lines_next_to_the_outputs_and_documents_ac_282_2():  # AC-282.2
    head = re.sub(r"\s+", " ", page_text().split("## `cplat next --json`")[0].lower())
    assert "six outputs, two documents and the lines of `cplat events`" in head


def test_hand_made_lines_conform_to_the_page_ac_282_2():  # AC-282.2
    page = pages()
    event = s.stored(3)
    event["position"] = f"{s.LIST}:3"
    drained = {**event, "kind": "drained", "repo": None, "ref": None, "run_kind": None}
    for doc in (event, drained):
        assert jo().check_output(page[EVENT], doc) == []
    assert jo().check_output(page[EVENT], {**event, "schema": 2}) != []
    assert jo().check_output(page[EVENT], {k: v for k, v in event.items() if k != "seq"}) != []
    assert jo().check_output(page[CONTROL], {"schema": 1, "kind": "start", "position": f"{s.LIST}:3"}) == []
    assert jo().check_output(page[CONTROL], {"schema": 1, "kind": "gap", "position": f"{s.LIST}:3", "reason": "expired"}) == []
    assert jo().check_output(page[CONTROL], {"schema": 1, "kind": "start", "position": f"{s.LIST}:3", "text": "x"}) != []


def test_the_lines_the_command_prints_conform_to_the_page_and_reach_every_row_ac_282_2():  # AC-282.2
    page = pages()
    events, controls = real_lines()
    assert events and controls
    assert [p for doc in events for p in jo().check_output(page[EVENT], doc)] == []
    assert [p for doc in controls for p in jo().check_output(page[CONTROL], doc)] == []
    assert jo().reached(page[EVENT], events) == set(page[EVENT].fields)
    assert jo().reached(page[CONTROL], controls) == set(page[CONTROL].fields)


def test_the_comparison_with_a_release_covers_the_event_lines_ac_282_2():  # AC-282.2
    new = pages()
    assert jo().compare(dict(new), new, since="v1") == []
    changed = jo().parse_page(page_text().replace("| `run_kind` |", "| `run_kind_x` |", 1), names=tuple(new))
    problems = jo().compare(dict(new), changed, since="v1")
    assert len(problems) == 1 and EVENT in problems[0] and "run_kind" in problems[0]


def test_a_changelog_entry_names_the_command_and_the_five_kinds_ac_282_2():  # AC-282.2
    from changelog_support import changelog_entry
    entries = [e for kind in ("*.added.md", "*.changed.md") for e in changelog_entry(re.compile(r"cplat events"), fragment=kind)]
    assert any(all(k in e for k in s.KINDS) for e in entries)
