"""Spec 263 and 265: the check that holds the six public `cplat --json` outputs and the claim and outcome to `docs/JSON-OUTPUTS.md`.

The page is parsed by `json_outputs`; the documents come from `support_json_outputs.documents` (the real producers on fixture
inputs). A page row needs a fixture that reaches it with a non-null value (the coverage guard), and the page may not drop or
retype a field of the latest release's page without raising that output's `schema` number.
"""
from pathlib import Path

import pytest

import json_outputs
from support_json_outputs import documents

ROOT = Path(__file__).resolve().parents[2]


def current() -> dict:
    return json_outputs.parse_page((ROOT / json_outputs.PAGE).read_text(), names=json_outputs.PUBLIC)


def test_page_names_exactly_the_public_outputs_with_a_meaning_for_every_row():
    page = current()
    assert tuple(page) == json_outputs.PUBLIC
    for name, output in page.items():
        for path, field in output.fields.items():
            assert field.meaning.strip(), (name, path)


def test_every_output_conforms_to_the_page_and_every_row_is_reached(tmp_path, monkeypatch):
    page, docs = current(), documents(tmp_path, monkeypatch)
    assert set(docs) == set(page)
    for name, output in page.items():
        problems = [p for doc in docs[name] for p in json_outputs.check_output(output, doc)]
        assert problems == []
        assert json_outputs.reached(output, docs[name]) == set(output.fields), name


def test_the_page_keeps_the_fields_of_the_latest_release_or_raises_the_schema():
    tag = json_outputs.latest_release(ROOT)
    if tag is None:
        pytest.skip("no release tag reachable")
    old = json_outputs.parse_page(json_outputs.page_at(ROOT, tag) or "", names=json_outputs.PUBLIC)
    assert json_outputs.compare(old, current(), since=tag) == []
