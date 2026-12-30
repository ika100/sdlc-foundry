"""Unit tests of the docs rule in pr_rules and of readerpages (spec 289, t1)."""
import pytest

import pr_rules
import readerpages

READERS = {"README.md", "docs/guide.md"}
CODE_FILE = ["scripts/x.py"]


def err(title="feat(x): a change", body="", files=None, added=(), readers=frozenset(READERS)):
    return pr_rules.docs_error(title, body, list(files or CODE_FILE), list(added), set(readers) if readers is not None else None)


@pytest.mark.parametrize("title,added,scope", [
    ("feat: a", [], "feat"),
    ("feat(x): a", [], "feat"),
    ("feat(x)!: a", [], "feat"),
    ("fix(x)!: a", [], "breaking"),
    ("fix(x): a", ["docs/changelog.d/289-x.breaking.md"], "breaking"),
    ("fix(x): a", ["docs/changelog.d/289-x.fixed.md"], None),
    ("revert!: a", [], None),
    ("revert(x)!: a", ["docs/changelog.d/1-x.breaking.md"], None),
    ("chore: a", [], None),
    ("docs: a", [], None),
    ("not a title", [], None),
])
def test_scope(title, added, scope):
    assert pr_rules.docs_scope(title, CODE_FILE, added) == scope


def test_scope_needs_platform_code():
    assert pr_rules.docs_scope("feat: a", ["docs/specs/289-x/spec.md"], []) is None


@pytest.mark.parametrize("body,ok", [
    ("Docs: none, internal", True),
    ("  docs: NONE,   internal  ", True),
    ("Docs: none,", False),
    ("Docs: none, <reason>", False),
    ("<!-- Docs: none, internal -->", False),
    ("<!--\nDocs: none, internal\n-->", False),
    ("text\n<!-- unclosed\nDocs: none, internal", False),
    ("<!-- c -->\nDocs: none, internal", True),
    ("Docs: none, <reason>\nDocs: none, real", True),
])
def test_docs_line(body, ok):
    assert (pr_rules.docs_reason(body) is not None) is ok
    assert (err(body=body) is None) is ok


def test_message_is_one_line_naming_both_ways():
    msg = err(files=[f"scripts/f{i}.py" for i in range(5)])
    assert msg.startswith("docs: this feat PR changes 5 platform file(s) (scripts/f0.py, scripts/f1.py, scripts/f2.py …) but no reader page")
    assert "\n" not in msg and "Docs: none, <reason>" in msg


def test_reader_page_change_passes_and_docs_only_changes_do_not():
    assert err(files=CODE_FILE + ["docs/guide.md"]) is None
    assert err(files=CODE_FILE + ["docs/changelog.d/1-x.added.md", "docs/specs/1-x/spec.md", "docs/adr/001-x.md"])


def test_no_readers_means_no_verdict():
    assert err(readers=None) is None


def test_reader_paths_none_without_sync(tmp_path):
    assert pr_rules.reader_paths(tmp_path) is None


def test_reader_paths_with_sync(tmp_path):
    (tmp_path / "site" / "scripts").mkdir(parents=True)
    (tmp_path / "site" / "scripts" / "sync-docs.mjs").write_text("{ src: 'docs/guide.md' },\n{ src: 'docs/AGENTS.md' },\n")
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "guide.md").write_text("x")
    (tmp_path / "docs" / "AGENTS.md").write_text("x")
    (tmp_path / "README.md").write_text("x")
    assert pr_rules.reader_paths(tmp_path) == {"README.md", "docs/guide.md"}
    assert [p.name for p in readerpages.reader_pages(tmp_path)] == ["README.md", "guide.md"]


def test_with_docs_line_idempotent_and_collapses_whitespace():
    once = pr_rules.with_docs_line("body\n\n", "an   internal\n change")
    assert once == "body\n\nDocs: none, an internal change\n"
    assert pr_rules.with_docs_line(once, "other") == once


@pytest.mark.parametrize("reason", ["", "  ", "<reason>"])
def test_with_docs_line_refuses_a_non_reason(reason):
    with pytest.raises(ValueError, match="needs a reason"):
        pr_rules.with_docs_line("body", reason)


def test_a_hidden_line_does_not_stop_with_docs_line():
    body = "<!-- Docs: none, x -->"
    assert pr_rules.docs_reason(pr_rules.with_docs_line(body, "real")) == "real"
