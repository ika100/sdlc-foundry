"""Unit tests of testdiff_retag: one-to-one retag pairs and their record in a spec on the default branch (spec 275)."""
from __future__ import annotations

import subprocess
from pathlib import Path

import testdiff_retag as rt


def _t(*ids: str) -> str:
    return "\n".join(f"def test_{i}():  # {i}" for i in ids) + "\n"


def test_equal_ids_need_no_pair():
    assert rt.pairs(_t("AC-001.1", "AC-001.2"), _t("AC-001.2", "AC-001.1")) == []


def test_one_pair():
    assert rt.pairs(_t("AC-001.1", "AC-001.2"), _t("AC-002.7", "AC-001.2")) == [("AC-001.1", "AC-002.7")]


def test_two_pairs_sorted_by_old_id():
    old, new = _t("AC-001.6", "AC-001.4"), _t("AC-002.8", "AC-002.7")
    assert rt.pairs(old, new) == [("AC-001.4", "AC-002.7"), ("AC-001.6", "AC-002.8")]


def test_a_repeated_id_meets_the_same_partner():
    assert rt.pairs(_t("AC-001.1", "AC-001.1"), _t("AC-002.1", "AC-002.1")) == [("AC-001.1", "AC-002.1")]


def test_merged_dropped_added_and_swapped_ids_are_no_retag():
    assert rt.pairs(_t("AC-001.1", "AC-001.2"), _t("AC-003.1", "AC-003.1")) is None  # merged
    assert rt.pairs(_t("AC-001.1", "AC-001.2"), _t("AC-001.2")) is None  # dropped
    assert rt.pairs(_t("AC-001.2"), _t("AC-001.2", "AC-001.9")) is None  # added
    assert rt.pairs(_t("AC-001.1", "AC-001.1"), _t("AC-002.1", "AC-002.2")) is None  # one old, two new
    assert rt.pairs(_t("AC-001.1", "AC-001.2"), _t("AC-001.2", "AC-001.1", "AC-001.3")) is None
    assert rt.pairs(_t("AC-001.1", "AC-001.2", "AC-001.3"), _t("AC-001.2", "AC-001.1", "AC-001.9")) is None  # swap + new


def test_ids_that_share_a_prefix_stay_apart():
    assert rt.pairs(_t("AC-007.1", "AC-007.10"), _t("AC-007.10", "AC-007.1")) == []
    assert rt.pairs(_t("AC-007.1"), _t("AC-007.10")) == [("AC-007.1", "AC-007.10")]
    assert rt.apply("AC-007.1 AC-007.10 AC-007.1", [("AC-007.1", "AC-008.2")]) == "AC-008.2 AC-007.10 AC-008.2"


def test_apply_and_describe():
    ps = [("AC-001.4", "AC-002.7"), ("AC-001.6", "AC-002.8")]
    assert rt.apply("# AC-001.6 AC-001.4 AC-001.5", ps) == "# AC-002.8 AC-002.7 AC-001.5"
    assert rt.describe(ps) == "AC-001.4 -> AC-002.7, AC-001.6 -> AC-002.8"


def _spec(status: str, *bullets: str) -> str:
    return f"---\nid: x\nstatus: {status}\n---\n# X\n\n## Acceptance criteria\n\n" + "\n".join(bullets) + "\n\n## Non-goals\n"


def _repo(tmp_path: Path, files: dict[str, str], branch_files: dict[str, str] | None = None) -> Path:
    def git(*a: str) -> None:
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *a], cwd=tmp_path, check=True, capture_output=True)

    git("init", "-q", "-b", "main")
    for name, text in files.items():
        p = tmp_path / "docs" / "specs" / name / "spec.md"
        p.parent.mkdir(parents=True)
        p.write_text(text)
    git("add", ".")
    git("commit", "-qm", "main")
    if branch_files:
        git("checkout", "-qb", "feature")
        for name, text in branch_files.items():
            p = tmp_path / "docs" / "specs" / name / "spec.md"
            p.parent.mkdir(parents=True)
            p.write_text(text)
        git("add", ".")
        git("commit", "-qm", "feature")
    return tmp_path


def test_a_strike_line_on_the_default_branch_records_the_pair(tmp_path):
    root = _repo(tmp_path, {
        "001-old": _spec("done", "- ~~**AC-001.1**~~ superseded by AC-002.1 on 2026-01-01: text"),
        "002-new": _spec("approved", "- **AC-002.1** text"),
    })
    assert rt.recorded_in(root, ("AC-001.1", "AC-002.1"), "main") == "001-old"
    assert rt.recorded_in(root, ("AC-001.1", "AC-002.2"), "main") is None
    assert rt.recorded_in(root, ("AC-001.1", "AC-002.1"), None) is None


def test_a_marker_on_the_active_bullet_records_the_pair(tmp_path):
    root = _repo(tmp_path, {"002-new": _spec("building", "- **AC-002.1** text (replaces AC-001.1)")})
    assert rt.recorded_in(root, ("AC-001.1", "AC-002.1"), "main") == "002-new"
    assert rt.recorded_in(root, ("AC-001.2", "AC-002.1"), "main") is None


def test_a_draft_spec_records_nothing(tmp_path):
    root = _repo(tmp_path, {"002-new": _spec("draft", "- **AC-002.1** text (replaces AC-001.1)")})
    assert rt.recorded_in(root, ("AC-001.1", "AC-002.1"), "main") is None


def test_a_spec_found_only_on_the_feature_branch_records_nothing(tmp_path):
    root = _repo(tmp_path, {"001-old": _spec("done", "- **AC-001.1** x")},
                 {"002-new": _spec("approved", "- **AC-002.1** text (replaces AC-001.1)")})
    assert rt.recorded_in(root, ("AC-001.1", "AC-002.1"), "main") is None
    assert rt.recorded_in(root, ("AC-001.1", "AC-002.1"), "feature") == "002-new"
