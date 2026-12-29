"""Spec 289 t3 unit tests: `--docs-none` on `cplat pr open` and `cplat component ship pr` (AC-289.5 details).

Fixtures follow the spec 126 tests: the fake git and gh of `pr_open`, and a platform repo with a `sync-docs.mjs`.
"""
import subprocess

import pytest

import pr as prmod
import pr_open
import pr_rules
from test_pr_open import allow, env  # noqa: F401  (fixtures, helpers)
from test_ship_pr_126 import Fake2

SYNC = "export const pages = [\n  { src: 'docs/guide.md' },\n]\n"
LINE = "Docs: none, internal change"


@pytest.fixture()
def pro(tmp_path, monkeypatch):
    (tmp_path / ".git").mkdir()
    (tmp_path / ".git" / "PR_BODY.md").write_text("## Summary\n\nText\n")  # interface: the body template cplat stages
    (tmp_path / ".platform-settings.yml").write_text("shape: platform\n")
    (tmp_path / "site" / "scripts").mkdir(parents=True)
    (tmp_path / "site" / "scripts" / "sync-docs.mjs").write_text(SYNC)
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "guide.md").write_text("# Guide\n")
    (tmp_path / "README.md").write_text("# Readme\n")
    fake = Fake2(tmp_path)
    fake.diff_files, fake.porcelain = ["scripts/x.py", "docs/specs/289-x/spec.md"], []
    monkeypatch.setattr(pr_open, "run", fake)
    allow(tmp_path, ["Bash(gh pr create *)"])
    return fake


def open_cmd(fake, capsys, *extra, title="feat(api): add the thing"):
    code = prmod.main(["open", "--title", title, "--repo", str(fake.repo), *extra])
    cap = capsys.readouterr()
    return code, cap.out + cap.err


def staged(fake):
    return (fake.repo / ".git" / "PR_BODY.md").read_text()


def test_the_refusal_commits_and_pushes_nothing_and_names_the_option(pro, capsys):
    code, out = open_cmd(pro, capsys)
    assert code == 2 and "ERROR: docs: this feat PR" in out and "  fix: " in out and "--docs-none" in out
    assert not pro.has("add") and not pro.has("commit") and not pro.has("push")


def test_a_rerun_with_the_option_adds_the_line_and_opens(pro, capsys):
    assert open_cmd(pro, capsys)[0] == 2
    code, out = open_cmd(pro, capsys, "--docs-none", "internal  change")
    assert code == 0, out
    assert staged(pro).count(LINE) == 1 and pro.has("push")


def test_running_twice_with_the_option_keeps_one_line(pro, capsys):
    assert open_cmd(pro, capsys, "--docs-none", "internal change", "--no-pr")[0] == 0
    pro.open_pr = None
    assert open_cmd(pro, capsys, "--docs-none", "internal change", "--no-pr")[0] == 0
    assert staged(pro).count(LINE) == 1


def test_an_uncommitted_added_breaking_fragment_brings_a_fix_into_scope(pro, capsys, monkeypatch):
    pro.diff_files = ["scripts/x.py"]
    monkeypatch.setattr(pr_open, "_uncommitted_added", lambda repo: ["docs/changelog.d/9-x.breaking.md"])
    code, out = open_cmd(pro, capsys, title="fix(api): drop a flag")
    assert code == 2 and "docs: this breaking PR" in out


def test_a_fix_without_breaking_marks_is_out_of_scope(pro, capsys):
    pro.diff_files = ["scripts/x.py"]
    assert open_cmd(pro, capsys, title="fix(api): a bug")[0] == 0


def test_outside_the_platform_repo_the_note_appears_and_the_body_is_unchanged(pro, capsys):
    (pro.repo / ".platform-settings.yml").unlink()
    code, out = open_cmd(pro, capsys, "--docs-none", "internal")
    assert code in (0, 1) and "note: --docs-none ignored, only the platform repo has the docs rule" in out
    assert "Docs: none" not in staged(pro)


def test_uncommitted_added_reads_new_and_untracked_files(tmp_path, monkeypatch):
    out = "A  scripts/a.py\n?? docs/new.md\n M scripts/b.py\n"
    monkeypatch.setattr(pr_open, "run", lambda *a, **k: subprocess.CompletedProcess(a, 0, out, ""))
    assert pr_open._uncommitted_added(tmp_path) == ["scripts/a.py", "docs/new.md"]
    assert pr_rules.DOCS_PLACEHOLDER == "<reason>"
