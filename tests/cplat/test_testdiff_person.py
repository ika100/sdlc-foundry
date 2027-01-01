"""testdiff_person (spec 296): unit tests of the helpers that need no git repository."""
import pytest

import testdiff_person as tp

DIGEST = "c" * 64


@pytest.mark.parametrize("old, new, expected", [
    ("a\nb\n", "a\nB\n", "2"),
    ("a\nb\nc\n", "a\nX\nY\n", "2-3"),
    ("a\nb\n", "a\nb\nc\n", "3"),
    ("a\nb\nc\n", "a\nc\n", "after 1"),
    ("a\nb\n", None, "deleted"),
    (None, "a\nb\n", "1-2"),
    ("a\n", "a\n", ""),
])
def test_line_ranges(old, new, expected):
    assert tp.line_ranges(old, new) == expected


def test_the_suffix_round_trips_when_the_ranges_hold_a_comma():
    m = tp.BOUND.match("approve" + tp.suffix("tests/t.py", "12-14, 40", DIGEST))
    assert m and (m["text"], m["file"], m["lines"], m["sha"]) == ("approve", "tests/t.py", "12-14, 40", DIGEST)


@pytest.mark.parametrize("why, expected", [
    ("assertion lines changed (x)", False),
    ("criterion ids changed: ['A'] (no spec or answer records A -> B)", False),
    ("criterion ids changed: ['A']", True),
    ("adds a skip", True),
])
def test_person_only(why, expected):
    assert tp.person_only(why) is expected


def test_proposal_encoding_round_trips_and_a_deleted_file_keeps_none():
    assert tp.decode(tp.encode(b"x = 1\n")) == b"x = 1\n"
    assert tp.encode(None) is None
