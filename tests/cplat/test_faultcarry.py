"""Unit tests of the fault keys, the take-over rule and the order of a round (spec 294, AC-294.1, AC-294.3)."""
from __future__ import annotations

from pathlib import Path

import faultcarry
import mutation

SRC = "scripts/cplat/x.py"


def _write(root: Path, text: str, rel: str = SRC) -> None:
    (root / rel).parent.mkdir(parents=True, exist_ok=True)
    (root / rel).write_text(text)


def _faults(root: Path, rel: str = SRC) -> list[dict]:
    n = len((root / rel).read_text().splitlines())
    return faultcarry.keyed(root, mutation.mutants(root, {rel: set(range(1, n + 1))}, limit=1000))


def _fault(file: str, line: int, key: str | None = None) -> dict:
    return {"key": key or f"{file}:{line}", "file": file, "line": line, "what": "w", "source": "s", "result": "untried",
            "by": None, "carried": False, "not_tried_again": False}


def test_a_moved_line_keeps_its_key_and_an_edited_line_gets_a_new_one(tmp_path):
    _write(tmp_path, "def f(a, b):\n    return a < b\n")
    before = [f for f in _faults(tmp_path) if f["what"] == "Lt → GtE"][0]
    _write(tmp_path, "X = 1\n\n\ndef f(a, b):\n    return a < b\n")
    moved = [f for f in _faults(tmp_path) if f["what"] == "Lt → GtE"][0]
    _write(tmp_path, "def f(a, b):\n    return a < b + 0\n")
    edited = [f for f in _faults(tmp_path) if f["what"] == "Lt → GtE"][0]
    assert moved["line"] == before["line"] + 3 and moved["key"] == before["key"]
    assert edited["key"] != before["key"]


def test_equal_faults_on_two_lines_get_different_keys(tmp_path):
    _write(tmp_path, "def f(a, b):\n    if a < b:\n        return 1\n    if a < b:\n        return 2\n")
    keys = [f["key"] for f in _faults(tmp_path) if f["what"] == "Lt → GtE"]
    assert len(keys) == 2 and len(set(keys)) == 2 and all(len(k) == 16 for k in keys)


def test_keyed_records_are_in_file_line_order_with_the_source_text(tmp_path):
    _write(tmp_path, "def f(a):\n    return not a\n")
    records = _faults(tmp_path)
    assert [(r["line"]) for r in records] == sorted(r["line"] for r in records)
    assert records[0]["result"] == "untried" and records[0]["by"] is None and records[0]["carried"] is False
    assert {r["source"] for r in records} == {"return not a"}


def test_test_roots_and_setup_files():
    roots = faultcarry.test_roots(["tests/**/*.py", "tests/cplat/test_*.py", "test_x.py"])
    assert roots == ["tests/", "tests/cplat/"]
    assert faultcarry.is_setup_file("tests/conftest.py", roots)
    assert faultcarry.is_setup_file("conftest.py", roots)
    assert faultcarry.is_setup_file("tests/cplat/helpers.py", roots)
    assert faultcarry.is_setup_file("pyproject.toml", roots) and faultcarry.is_setup_file("devbox.json", roots)
    assert not faultcarry.is_setup_file("tests/cplat/test_a.py", roots)
    assert not faultcarry.is_setup_file("scripts/cplat/x.py", roots)
    assert not faultcarry.is_setup_file("sub/pyproject.toml", roots)


def _prior(**over) -> dict:
    caught = {**_fault("a.py", 1, "k1"), "result": "caught", "by": "tests/test_a.py", **over}
    return {"commit": "abc", "faults": [caught]}


def test_a_catch_is_taken_over_when_nothing_changed():
    queue, carried = faultcarry.plan([_fault("a.py", 5, "k1")], _prior(), set(), False)
    assert queue == [] and carried[0]["carried"] is True and carried[0]["by"] == "tests/test_a.py"
    assert carried[0]["result"] == "caught" and carried[0]["line"] == 5


def test_take_over_is_refused_for_each_of_the_four_reasons():
    faults = [_fault("a.py", 1, "k1")]
    for prior, changed, setup in ((_prior(by=None), set(), False), (_prior(), {"a.py"}, False),
                                  (_prior(), {"tests/test_a.py"}, False), (_prior(), set(), True)):
        queue, carried = faultcarry.plan([dict(f) for f in faults], prior, changed, setup)
        assert carried == [] and [f["key"] for f in queue] == ["k1"]


def test_earlier_survivors_come_first_then_one_fault_per_file():
    prior = {"commit": "abc", "faults": [{**_fault("b.py", 9, "kb"), "result": "survivor"}]}
    faults = [_fault("a.py", 1), _fault("a.py", 2), _fault("b.py", 8), _fault("b.py", 9, "kb"), _fault("c.py", 3), _fault("c.py", 4)]
    queue, _ = faultcarry.plan(faults, prior, set(), False)
    assert [(f["file"], f["line"]) for f in queue] == [("b.py", 9), ("a.py", 1), ("c.py", 3), ("a.py", 2), ("b.py", 8), ("c.py", 4)]


def test_a_first_round_tries_one_fault_per_file_in_its_first_places():
    faults = [_fault(f"{n}.py", i) for n in "abc" for i in (1, 2, 3)]
    queue, carried = faultcarry.plan(faults, None, set(), False)
    assert carried == [] and {f["file"] for f in queue[:3]} == {"a.py", "b.py", "c.py"} and len(queue) == 9
    assert [f["line"] for f in queue if f["file"] == "a.py"] == [1, 2, 3]
