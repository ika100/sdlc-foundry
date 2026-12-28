"""#1660: the release version reads the changelog fragments, not only the commit subjects."""
from __future__ import annotations

import subprocess

import platrelease_state as st
import pytest
from test_changelog_fragments_132 import rows_world
from test_upgrade_121_ops import rows_check, run_script

import core

BREAKING = "**BREAKING: the pull secret moves (#249).** Text.\n"


def needs_major_lines(root) -> list[str]:
    return st.breaking_fragments(root)


def test_a_breaking_fragment_makes_the_next_version_a_major_one_1660(tmp_path):
    root = rows_world(tmp_path, {"249-pull-secret.breaking.md": BREAKING, "250-a-fix.fixed.md": "**Fix (#250).** x.\nCaused by: unknown\n"})
    lines = needs_major_lines(root)
    assert any("docs/changelog.d/249-pull-secret.breaking.md" in ln for ln in lines), lines
    version, reason = st.proposal("v5.3.0", lines)
    assert version == "6.0.0" and "249-pull-secret.breaking.md" in reason


def test_without_a_breaking_fragment_no_major_is_needed_1660(tmp_path):
    root = rows_world(tmp_path, {"250-a-fix.fixed.md": "**Fix (#250).** x.\nCaused by: unknown\n"})
    assert needs_major_lines(root) == []


@pytest.mark.parametrize("text", ["**BREAKING: x.** y\n", "BREAKING x\n", "  * **BREAKING** x\n"])
def test_a_changed_fragment_starting_with_breaking_fails_the_rows_check_1660(tmp_path, text):
    root = rows_world(tmp_path, {"248-systems.changed.md": text})
    rc, out = rows_check(root)
    assert rc == 1 and "docs/changelog.d/248-systems.changed.md" in out and "248-systems.breaking.md" in out, out


def test_a_breaking_fragment_does_not_fail_the_rows_check_1660(tmp_path):
    from test_upgrade_121_ops import KEDA_LINE
    root = rows_world(tmp_path, {"249-pull-secret.breaking.md": BREAKING, "400-keda.added.md": KEDA_LINE + "\n"})
    rc, out = rows_check(root)
    assert rc == 0, out


def test_a_version_below_the_needed_major_is_refused_with_the_reason_1660(tmp_path):
    root = rows_world(tmp_path, {"249-pull-secret.breaking.md": BREAKING})
    lines = needs_major_lines(root)
    with pytest.raises(core.PlatformError, match=r"needs a major.*249-pull-secret\.breaking\.md"):
        st.check_version("5.4.0", st.State(tag="v5.3.0"), lines)
    st.check_version("6.0.0", st.State(tag="v5.3.0"), lines)


def _repo(tmp_path):
    for cmd in (["init", "-q", "-b", "main"],):
        subprocess.run(["git", *cmd], cwd=tmp_path, check=True)
    (tmp_path / "plugins").mkdir()
    (tmp_path / "plugins" / "README.md").write_text("The old command is removed in 6.0.\nIt leaves the marketplace in 7.0.\n")
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "CHANGELOG.md").write_text("removed in 6.0\n")
    subprocess.run(["git", "add", "-A"], cwd=tmp_path, check=True)
    return tmp_path


def test_a_major_release_lists_promised_removals_that_are_still_there_1660(tmp_path):
    repo = _repo(tmp_path)
    found = st.removal_promises(repo, "v5.43.0", "6.0.0")
    assert found == ["plugins/README.md:1:The old command is removed in 6.0."], found
    assert st.removal_promises(repo, "v5.43.0", "5.44.0") == []
