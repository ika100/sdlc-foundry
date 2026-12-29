"""Spec 269 (task t6): the PR block of the spec corrections, the land's waiting lines and the keyed questions (AC-269.5 to AC-269.7).

The land itself (the seam) is covered by test_269_land.py; these tests pin the pieces: the block's text and placement, the lines the
land prints, and the questions it escalates with.
"""
import corrections_pr as cp
import deferred_pr
import runs_built
from support_269 import SLUG, SPEC, entry, write_ledger


def test_section_is_none_without_entries(tmp_path, monkeypatch):
    monkeypatch.setenv("CPLAT_RUNS_DIR", str(tmp_path / "runs"))
    monkeypatch.setattr(cp.td, "repo_slug", lambda _r: SLUG)
    monkeypatch.setattr(cp, "_renames", lambda _r: [])
    assert cp.section(tmp_path, SPEC) is None


def test_section_lists_each_item_with_old_new_and_review(tmp_path, monkeypatch):
    monkeypatch.setenv("CPLAT_RUNS_DIR", str(tmp_path / "runs"))
    monkeypatch.setattr(cp.td, "repo_slug", lambda _r: SLUG)
    monkeypatch.setattr(cp, "_renames", lambda _r: [{"file": "tests/y.py", "old": "templates/a", "new": "templates/b"}])
    write_ledger([entry("C1"), entry("C2", file="docs/specs/008-older-rules/spec.md", kind="follows", follows="#12",
                                     old={"AC-008.1": "an email"}, new={"AC-008.1": None})])
    block = cp.section(tmp_path, SPEC)
    assert block.startswith(cp.START) and block.endswith(cp.END)
    assert "## Spec changes awaiting approval" in block and "## Paths renamed on main" in block
    assert "- **C1** `tests/cplat/test_x.py`" not in block and "(design, task t2, pending)" in block
    assert "(follows #12, task t2, pending)" in block
    assert "  - old: `AC-008.1 an email`" in block and "  - new: `AC-008.1 (removed)`" in block
    assert "  - review: AC-007.1" in block
    assert "- `tests/y.py`: `templates/a` -> `templates/b`" in block


def test_a_block_with_only_renames_has_no_approval_heading(tmp_path, monkeypatch):
    monkeypatch.setenv("CPLAT_RUNS_DIR", str(tmp_path / "runs"))
    monkeypatch.setattr(cp.td, "repo_slug", lambda _r: SLUG)
    monkeypatch.setattr(cp, "_renames", lambda _r: [{"file": "f", "old": "a", "new": "b"}])
    block = cp.section(tmp_path, SPEC)
    assert "Spec changes awaiting approval" not in block and "## Paths renamed on main" in block


def test_apply_replaces_an_earlier_block_and_follows_the_deferred_block():
    block = f"{cp.START}\nnew\n{cp.END}"
    assert cp.apply(f"top\n{cp.START}\nold\n{cp.END}\nend", block) == f"top\n{block}\nend"
    body = f"top\n{deferred_pr.START}\nx\n{deferred_pr.END}\nend"
    out = cp.apply(body, block)
    assert out.index(deferred_pr.END) < out.index(cp.START) < out.index("end")
    body = f"top\n{runs_built.START}\nx\n{runs_built.END}\nend"
    assert cp.apply(body, block).index(runs_built.END) < cp.apply(body, block).index(cp.START)
    assert cp.apply("plain", block) == f"plain\n\n{block}\n"


def test_lines_and_questions_name_each_item_and_its_key():
    items = [entry("C1", file="tests/a.py", reason="why one"), entry("C2", file="tests/b.py", reason="why two")]
    attended = cp.lines(SPEC, items, True)
    assert attended[0] == f"waiting for the person: 2 spec change(s) of {SPEC} need approval before the merge"
    assert attended[1].startswith("  C1 tests/a.py (design): ") and attended[1].endswith(": why one")
    assert attended[-1] == "  answer each: cplat spec corrections approve 007 C1 | reject 007 C1 --reason '<why>'"
    assert not any("answer each" in ln for ln in cp.lines(SPEC, items, False))
    texts, keys = cp.questions(items)
    assert keys == ["C1", "C2"]
    assert texts[0].startswith("C1: approve the change of tests/a.py (design)") and texts[0].endswith("(suggested: approve)")
    assert "because why one?" in texts[0]
