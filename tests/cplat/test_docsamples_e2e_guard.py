"""Unit tests of the e2e doc sample guards (spec 289): the empty-run failure, the output rule and the coverage rule."""
import subprocess
import sys

from system_fixtures import ROOT
from test_225_doc_samples import e2e_run, fence, load_script, mini_root, page_of, run_samples, write_page

NOTHING = "doc samples: checked nothing: no `e2e` sample ran"


def test_an_e2e_run_of_zero_blocks_fails_and_keeps_the_count_line_last(tmp_path):
    rc, out = e2e_run(mini_root(tmp_path), page_of(fence("bash", "echo hi", "fast")))
    lines = out.strip().splitlines()
    assert rc == 1 and NOTHING in out
    assert lines[-1] == "doc blocks: 0 run, 0 failed"
    assert lines.index(next(ln for ln in lines if ln.startswith(NOTHING))) < len(lines) - 1


def test_a_fast_run_of_zero_blocks_passes(tmp_path):
    root = mini_root(tmp_path)
    write_page(root, page_of(fence("bash", "echo hi", "e2e") + fence("text", "hi", "output")))
    rc, out = run_samples(root, "docs/page.md", mode="fast")
    assert rc == 0 and "checked nothing" not in out and out.strip().splitlines()[-1] == "doc blocks: 0 run, 0 failed"


def test_an_e2e_run_with_a_block_passes(tmp_path):
    rc, out = e2e_run(mini_root(tmp_path), page_of(fence("bash", "echo hi", "e2e") + fence("text", "hi", "output")))
    assert rc == 0 and "checked nothing" not in out


def test_check_samples_demands_output_for_an_e2e_shell_block(tmp_path):
    ds = load_script("docsamples")
    root = mini_root(tmp_path)

    def problems(*blocks):
        page = write_page(root, page_of(*blocks))
        return ds.check_samples(page, "docs/page.md")

    assert problems(fence("bash", "echo hi", "e2e"))
    assert problems(fence("bash", "echo hi", "e2e") + fence("text", "...", "output"))
    assert problems(fence("console", "$ echo hi\n...", "e2e"))
    assert not problems(fence("console", "$ echo hi\nhi", "e2e"))
    assert not problems(fence("bash", "echo hi", "e2e") + fence("text", "...\nhi", "output"))
    assert not problems(fence("bash", "echo hi", "fast"))


def test_e2e_coverage_counts_shell_and_console_blocks_only(tmp_path):
    ds = load_script("docsamples")
    root = mini_root(tmp_path)
    none = write_page(root, page_of(fence("bash", "echo hi", "fast")), "docs/none.md")
    yml = write_page(root, page_of(fence("yaml", "a: 1", "e2e")), "docs/yaml.md")
    console = write_page(root, page_of(fence("console", "$ echo hi\nhi", "e2e")), "docs/console.md")
    assert ds.e2e_coverage([none]) == [ds.E2E_COVERAGE]
    assert ds.e2e_coverage([yml]) == [ds.E2E_COVERAGE]
    assert ds.e2e_coverage([none, console]) == []


def test_docsamples_still_exports_the_reader_page_names():
    ds = load_script("docsamples")
    sys.path.insert(0, str(ROOT / "scripts" / "cplat"))
    try:
        import readerpages
    finally:
        sys.path.pop(0)
    assert ds.EXCLUDED is readerpages.EXCLUDED and ds.SITE_GENERATED is readerpages.SITE_GENERATED
    assert ds.EXCLUDED_DIRS is readerpages.EXCLUDED_DIRS
    assert ds.reader_pages(ROOT) == readerpages.reader_pages(ROOT)


def test_run_sh_is_valid_bash():
    assert subprocess.run(["bash", "-n", str(ROOT / "tests" / "e2e" / "run.sh")]).returncode == 0
