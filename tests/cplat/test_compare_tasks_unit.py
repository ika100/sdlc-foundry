"""Unit tests of compare_tasks (spec 291, t4); the candidate `build` and tmp_path task files only."""
from __future__ import annotations

import json
import re

import compare_tasks as ct
import pytest
from core import PlatformError

GOOD = "# Title\n\n## Problem\n\nSomething.\n\n## Acceptance criteria\n\n- first\n- second\n\n## Out of scope\n\n- nothing\n"


def make_tasks(tmp_path, monkeypatch, statement: str | None, name="t", hidden=None):
    entry = dict(json.loads(ct.TASKS.read_text())["candidates"][0], name=name)
    if statement is not None:
        (tmp_path / "statement.md").write_text(statement)
    entry["statement"] = str(tmp_path / "statement.md")
    if hidden is not None:
        entry["hidden_tests"] = str(hidden)
    f = tmp_path / "tasks.json"
    f.write_text(json.dumps({"version": 1, "limits": {"minutes": 240}, "candidates": [entry]}))
    monkeypatch.setattr(ct, "TASKS", f)
    return f


def build():
    return ct.load("build")[0]


def test_the_build_statement_on_disk_passes_load():
    task = build()
    assert task.name == "build" and task.kind == "todo-api" and task.statement.is_file()
    assert task.limits["cost_usd"] == 15


def test_every_setup_gets_the_same_statement_and_instruction():
    task = build()
    common = ct.common(task)
    assert common.endswith(ct.PR_INSTRUCTION) and common.startswith("# ")
    assert ct.prompts(task, "plain", 7) == [("session", common)] == ct.prompts(task, "light", 7)
    assert ct.prompts(task, "full", 7) == [("plan", f"/component:plan 7\n\n{common}"), ("build", "/component:build 7")]
    assert "/component:" not in common


def test_spec_text_round_trip():
    task = build()
    text = ct.spec_text(task, 12, "count", "service-python")
    front, _, body = text.removeprefix("---\n").partition("\n---\n")
    assert "spec_id: 12-count" in front and "status: approved" in front and "shape: service-python" in front
    assert "title: Count the todos with GET /todos/count" in front
    assert "**AC-12.3** " in body and "**AC-12.4** " not in body
    assert re.sub(r"\*\*AC-12\.\d+\*\* ", "", body).strip("\n") == task.statement.read_text().strip()


def test_load_refuses_an_unknown_name():
    with pytest.raises(PlatformError, match="unknown task nope; candidates: build"):
        ct.load("nope")


def test_load_refuses_a_missing_statement(tmp_path, monkeypatch):
    make_tasks(tmp_path, monkeypatch, None)
    with pytest.raises(PlatformError, match="missing"):
        ct.load("t")


@pytest.mark.parametrize("text", ["# T\n\n## Problem\n\nx\n", GOOD.replace("## Out of scope", "## Non-goals"),
                                  GOOD.replace("- first\n- second\n", "none\n"), "Problem only"])
def test_load_refuses_a_statement_outside_the_format(tmp_path, monkeypatch, text):
    make_tasks(tmp_path, monkeypatch, text)
    with pytest.raises(PlatformError, match="format|bullet"):
        ct.load("t")


@pytest.mark.parametrize("bad,word", [("a spec says", "spec"), ("see the plan", "plan"), ("an ADR", "adr"), ("run cplat", "cplat"),
                                      ("foundry", "foundry"), ("AC-1.2 holds", "AC-"), ("a benchmark", "benchmark"),
                                      ("a bench", "bench"), ("use /component:plan now", "component"),
                                      ("ask svc:coder", "svc:coder")])
def test_load_refuses_a_foundry_term_naming_it(tmp_path, monkeypatch, bad, word):
    make_tasks(tmp_path, monkeypatch, GOOD.replace("Something.", bad))
    with pytest.raises(PlatformError, match=re.escape(word)):
        ct.load("t")


def test_a_good_statement_loads(tmp_path, monkeypatch):
    make_tasks(tmp_path, monkeypatch, GOOD)
    assert ct.load("t")[0].name == "t"


def test_hashes_are_stable_and_twelve_chars(tmp_path, monkeypatch):
    hidden = tmp_path / "hidden"
    (hidden / "sub").mkdir(parents=True)
    (hidden / "test_a.py").write_text("a")
    (hidden / "sub" / "test_b.py").write_text("b")
    make_tasks(tmp_path, monkeypatch, GOOD, hidden=hidden)
    task = ct.load("t")[0]
    s, h = ct.statement_sha(task), ct.hidden_tests_sha(task)
    assert re.fullmatch(r"[0-9a-f]{12}", s) and re.fullmatch(r"[0-9a-f]{12}", h)
    assert (s, h) == (ct.statement_sha(task), ct.hidden_tests_sha(task))
    (hidden / "sub" / "test_b.py").write_text("changed")
    assert ct.hidden_tests_sha(task) != h
    (tmp_path / "statement.md").write_text(GOOD + "\nmore\n")
    assert ct.statement_sha(task) != s


def test_permissions_sha():
    a = ct.permissions_sha({"allow": ["x"], "deny": []})
    assert len(a) == 12 and a == ct.permissions_sha({"deny": [], "allow": ["x"]})
    assert a != ct.permissions_sha({"allow": []})


def test_next_number(tmp_path):
    assert ct.next_number(tmp_path) == 1
    (tmp_path / "docs" / "specs" / "007-a").mkdir(parents=True)
    (tmp_path / "docs" / "specs" / "123-b").mkdir()
    (tmp_path / "docs" / "specs" / "README.md").write_text("x")
    assert ct.next_number(tmp_path) == 124
