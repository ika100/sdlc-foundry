"""Spec 289 acceptance tests: the doc samples of the cluster e2e (AC-289.6 to AC-289.8).

The live cluster e2e proves AC-289.6 in the end; these tests hold its static counterpart: the real reader pages carry at least
3 shell or console blocks marked `e2e` on at least 2 pages, each with output to compare. The checker and the runner are driven
on fixture pages in a scratch repository root (the helpers of the spec 225 tests).
"""
import re

import pytest

from changelog_support import changelog_entry
from system_fixtures import ROOT
from test_225_doc_samples import e2e_run, fence, load_script, mini_root, page_of, run_samples, strict, write_page  # noqa: F401

COVERAGE = ("e2e samples: no shell or console block on a reader page is marked e2e, so the cluster e2e would have nothing to run; "
            "mark a read-only sample e2e and show its output")


def expected_output(blocks, i):
    """What the page shows for e2e block i: the `$`-less lines of a console block, else the next block if it is `output`."""
    b = blocks[i]
    if b.lang in ("console", "shell-session"):
        return "\n".join(ln for ln in b.text.splitlines() if not ln.startswith("$ "))
    nxt = blocks[i + 1] if i + 1 < len(blocks) else None
    return nxt.text if nxt is not None and nxt.marker == "output" else ""


def real_samples():
    ds = load_script("docsamples")
    found = []
    for page in ds.reader_pages(ROOT):
        bl = ds.blocks(page)
        found += [(page.relative_to(ROOT).as_posix(), b, expected_output(bl, i)) for i, b in enumerate(bl)
                  if b.marker == "e2e" and b.lang in ds.SHELL_LANGS]
    return found


# ---------------- AC-289.6: real reader pages carry e2e samples with output ----------------

def test_the_reader_pages_carry_three_e2e_samples_on_two_pages_ac_289_6():  # AC-289.6
    found = real_samples()
    assert len(found) >= 3, f"{len(found)} shell or console blocks marked e2e on the reader pages, need at least 3"
    assert len({page for page, _, _ in found}) >= 2


def test_every_real_e2e_sample_shows_output_with_a_line_other_than_dots_ac_289_6():  # AC-289.6
    found = real_samples()
    assert found, "no e2e sample on any reader page"
    for page, b, shown in found:
        lines = [ln for ln in shown.splitlines() if ln.strip()]
        assert any(ln.strip() != "..." for ln in lines), f"{page}:{b.line}: the e2e block shows no output to compare"


def test_check_docs_passes_on_the_real_pages_with_the_e2e_samples_ac_289_6():  # AC-289.6
    import subprocess
    import sys
    assert real_samples(), "no e2e sample on any reader page"
    p = subprocess.run([sys.executable, "scripts/check-docs.py"], cwd=ROOT, capture_output=True, text=True, timeout=600)
    assert p.returncode == 0, p.stdout + p.stderr


@pytest.mark.parametrize("text", [
    page_of(fence("bash", "echo hi", "e2e")),                                              # no output at all
    page_of(fence("bash", "echo hi", "e2e") + fence("text", "...", "output")),             # only dots
    page_of(fence("bash", "echo hi", "e2e") + fence("text", "...\n\n  ...  ", "output")),  # dots and blanks
    page_of(fence("console", "$ echo hi", "e2e")),                                         # console without output lines
    page_of(fence("console", "$ echo hi\n...", "e2e")),                                    # console with only dots
])
def test_an_e2e_block_without_comparable_output_fails_the_docs_check_ac_289_6(tmp_path, text):  # AC-289.6
    rc, out = strict(mini_root(tmp_path), text)
    assert rc == 1 and re.search(r"docs/page\.md:\d+: e2e block shows no output to compare", out), out


@pytest.mark.parametrize("text", [
    page_of(fence("bash", "echo hi", "e2e") + fence("text", "hi", "output")),
    page_of(fence("bash", "echo hi", "e2e") + fence("text", "...\nhi", "output")),
    page_of(fence("console", "$ echo hi\nhi", "e2e")),
    page_of(fence("bash", "echo hi", "fast")),                                             # not e2e: no output needed
])
def test_an_e2e_block_with_output_passes_the_docs_check_ac_289_6(tmp_path, text):  # AC-289.6
    bad = page_of(fence("bash", "echo hi", "e2e"))
    rc, out = strict(mini_root(tmp_path / "bad"), bad)
    assert rc == 1 and "e2e block shows no output to compare" in out        # the sentinel: the rule exists
    rc, out = strict(mini_root(tmp_path / "good"), text)
    assert rc == 0, out


def test_a_sample_that_answers_with_an_error_page_fails_though_its_command_exits_0_ac_289_6(tmp_path):  # AC-289.6
    # the sample is only comparable when the page shows output for it: the docs check demands that (static half)
    rc, out = strict(mini_root(tmp_path / "bare"), page_of(fence("bash", "echo '<html>502</html>'", "e2e")))
    assert rc == 1 and "e2e block shows no output to compare" in out, out
    root = mini_root(tmp_path / "run")
    text = page_of(fence("bash", "echo '<html>502 Bad Gateway</html>'", "e2e") + fence("text", "ok: 3 components", "output"))
    rc, out = e2e_run(root, text)
    assert rc == 1 and re.search(r"FAIL docs/page\.md:\d+", out), out
    assert out.strip().splitlines()[-1] == "doc blocks: 1 run, 1 failed"


# ---------------- AC-289.7: an e2e run that ran 0 blocks fails ----------------

def test_an_e2e_run_of_zero_blocks_fails_with_the_checked_nothing_line_ac_289_7(tmp_path):  # AC-289.7
    root = mini_root(tmp_path)
    rc, out = e2e_run(root, page_of(fence("bash", "echo only-fast", "fast")))
    assert rc == 1, out
    assert "doc samples: checked nothing: no `e2e` sample ran" in out
    assert out.strip().splitlines()[-1] == "doc blocks: 0 run, 0 failed"           # the count line is still the last line


def test_a_yaml_e2e_block_does_not_count_as_a_run_ac_289_7(tmp_path):  # AC-289.7
    root = mini_root(tmp_path)
    rc, out = e2e_run(root, page_of(fence("yaml", "a: 1", "e2e")))
    assert rc == 1 and "checked nothing" in out and out.strip().splitlines()[-1] == "doc blocks: 0 run, 0 failed", out


def test_a_fast_run_of_zero_blocks_still_passes_ac_289_7(tmp_path):  # AC-289.7
    root = mini_root(tmp_path)
    bad_rc, bad_out = e2e_run(root, page_of(fence("bash", "echo only-fast", "fast")))
    assert bad_rc == 1 and "checked nothing" in bad_out                        # the sentinel: the e2e side fails
    write_page(root, page_of(fence("bash", "echo only-e2e", "e2e") + fence("text", "only-e2e", "output")))
    rc, out = run_samples(root, "docs/page.md", mode="fast")
    assert rc == 0 and out.strip().splitlines()[-1] == "doc blocks: 0 run, 0 failed", out
    assert "checked nothing" not in out


def test_an_e2e_run_with_a_block_still_passes_ac_289_7(tmp_path):  # AC-289.7
    root = mini_root(tmp_path)
    rc, out = e2e_run(root, page_of(fence("bash", "echo hi", "e2e") + fence("text", "hi", "output")))
    assert rc == 0 and "checked nothing" not in out and out.strip().splitlines()[-1] == "doc blocks: 1 run, 0 failed"
    rc, out = e2e_run(mini_root(tmp_path / "again"), page_of(fence("bash", "echo hi", "fast")))
    assert rc == 1                                                              # the sentinel: 0 blocks fail in e2e mode


def test_the_cluster_e2e_script_fails_with_the_checked_nothing_line_ac_289_7():  # AC-289.7
    import subprocess
    run_sh = (ROOT / "tests" / "e2e" / "run.sh").read_text()
    assert 'fail "doc block ' in run_sh                                         # the failing-block message stays
    step = run_sh.split('step "Doc blocks of the reader pages (e2e markers)"', 1)[1].split("fi  # end part", 1)[0]
    code = [ln for ln in step.splitlines() if ln.strip() and not ln.lstrip().startswith("#")]
    branch = [ln for ln in code if '"$doc_rc"' in ln and "fail " in ln or "checked nothing" in ln]
    assert any("checked nothing" in ln for ln in branch), "run.sh never reads the `checked nothing` line outside a comment"
    # the `checked nothing` line of the log is what `fail` reports when the doc step failed (not a comment, not another step)
    fail_at = next(i for i, ln in enumerate(code) if "fail " in ln and "doc block " in ln)
    nothing_at = next(i for i, ln in enumerate(code) if "checked nothing" in ln)
    assert abs(fail_at - nothing_at) <= 3 and 'doc_log' in code[nothing_at]
    assert subprocess.run(["bash", "-n", str(ROOT / "tests" / "e2e" / "run.sh")]).returncode == 0


# ---------------- AC-289.8: a docs check that leaves no e2e sample fails ----------------

def test_e2e_coverage_names_what_is_missing_ac_289_8(tmp_path):  # AC-289.8
    ds = load_script("docsamples")
    assert hasattr(ds, "e2e_coverage"), "docsamples.e2e_coverage does not exist yet (spec 289)"
    root = mini_root(tmp_path)
    pages = {
        "none": write_page(root, page_of(fence("bash", "echo hi", "fast")), "docs/none.md"),
        "yaml": write_page(root, page_of(fence("yaml", "a: 1", "e2e")), "docs/yaml.md"),
        "illustration": write_page(root, page_of(fence("bash", "echo <name>", "illustration")), "docs/ill.md"),
        "manual": write_page(root, page_of(fence("bash", "gh x", "manual: needs GitHub")), "docs/manual.md"),
        "text": write_page(root, page_of(fence("text", "hi", "e2e")), "docs/text.md"),
        "console": write_page(root, page_of(fence("console", "$ echo hi\nhi", "e2e")), "docs/console.md"),
        "bash": write_page(root, page_of(fence("bash", "echo hi", "e2e") + fence("text", "hi", "output")), "docs/bash.md"),
    }
    for name in ("none", "yaml", "illustration", "manual"):
        assert ds.e2e_coverage([pages[name]]) == [COVERAGE], name
    assert ds.e2e_coverage([]) == [COVERAGE]
    assert ds.e2e_coverage([pages["none"], pages["console"]]) == []
    assert ds.e2e_coverage([pages["bash"]]) == []


def test_the_whole_site_check_fails_when_no_reader_page_has_an_e2e_shell_block_ac_289_8(tmp_path):  # AC-289.8
    root = mini_root(tmp_path)
    write_page(root, page_of(fence("bash", "echo hi", "fast")))
    from test_225_doc_samples import check
    rc, out = check(root)
    assert "e2e-samples" in out and "nothing to run" in out, out
    assert rc == 1


def test_the_whole_site_check_does_not_name_the_rule_when_a_sample_exists_ac_289_8(tmp_path):  # AC-289.8
    from test_225_doc_samples import check
    bare = mini_root(tmp_path / "bare")
    write_page(bare, page_of(fence("bash", "echo hi", "fast")))
    assert "e2e-samples" in check(bare)[1]                                     # the sentinel: the rule exists
    root = mini_root(tmp_path / "ok")
    write_page(root, page_of(fence("console", "$ echo hi\nhi", "e2e")))
    assert "e2e-samples" not in check(root)[1]


def test_yaml_only_e2e_blocks_do_not_keep_the_check_green_ac_289_8(tmp_path):  # AC-289.8
    from test_225_doc_samples import check
    root = mini_root(tmp_path)
    write_page(root, page_of(fence("yaml", "a: 1", "e2e")))
    assert "e2e-samples" in check(root)[1]


def test_a_page_run_of_the_check_does_not_apply_the_whole_site_rule_ac_289_8(tmp_path):  # AC-289.8
    from test_225_doc_samples import check
    bare = mini_root(tmp_path / "bare")
    write_page(bare, page_of(fence("bash", "echo hi", "fast")))
    assert "e2e-samples" in check(bare)[1]                                     # the sentinel: the rule exists
    assert "e2e-samples" not in check(bare, "docs/page.md")[1]


def test_the_docs_check_of_the_real_repo_has_an_e2e_sample_ac_289_8():  # AC-289.8
    ds = load_script("docsamples")
    assert hasattr(ds, "e2e_coverage"), "docsamples.e2e_coverage does not exist yet (spec 289)"
    assert ds.e2e_coverage(ds.reader_pages(ROOT)) == []


def test_the_changelog_names_the_empty_sample_run_ac_289_8():  # AC-289.8
    assert changelog_entry(re.compile(r"doc samples?.*(0 blocks|nothing|none ran|no `?e2e`? sample)", re.I | re.S), fragment="289-*.md")
