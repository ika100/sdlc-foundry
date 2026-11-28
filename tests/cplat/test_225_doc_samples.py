"""Spec 225 (PR 1): sample markers, running samples, code references on the reader pages (AC-225.1 to AC-225.6).

The checker and the runner are driven on fixture pages inside a scratch repository root (a copy of `scripts/*.py`
next to links to the real plugins, templates and shape registry), so the tests need no page of the real docs.
"""
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys

import pytest

from system_fixtures import ROOT

SPEC = ROOT / "docs" / "specs" / "225-reader-docs-whose-samples-run-and-that"
RECORD = SPEC / "record"


# ---------------- helpers ----------------

def mini_root(tmp_path):
    """A scratch repository root: copies of the scripts (their ROOT is their parent folder), links to the rest."""
    root = tmp_path / "repo"
    (root / "scripts").mkdir(parents=True)
    for f in (ROOT / "scripts").glob("*.py"):
        shutil.copy(f, root / "scripts" / f.name)
    (root / "scripts" / "cplat").symlink_to(ROOT / "scripts" / "cplat")
    for name in ("plugins", "templates", "shapes.yml", "devbox.json", ".claude-plugin"):
        if (ROOT / name).exists():
            (root / name).symlink_to(ROOT / name)
    (root / "docs").mkdir()
    # the reader pages are the ones sync-docs.mjs publishes, so the fixture pages are listed there
    (root / "site" / "scripts").mkdir(parents=True)
    (root / "site" / "scripts" / "sync-docs.mjs").write_text(
        "export const pages = [\n  { src: 'docs/page.md' },\n  { src: 'docs/shapes.md' },\n]\n")
    (root / "site" / "src" / "content" / "docs").mkdir(parents=True)
    return root


def write_page(root, text, name="docs/page.md"):
    page = root / name
    page.parent.mkdir(parents=True, exist_ok=True)
    page.write_text(text)
    return page


def check(root, *args):
    p = subprocess.run([sys.executable, "scripts/check-docs.py", *args], cwd=root, capture_output=True, text=True)
    return p.returncode, p.stdout + p.stderr


def strict(root, text, name="docs/page.md"):
    write_page(root, text, name)
    return check(root, "--strict", name)


def run_samples(root, page, *args, mode="fast"):
    p = subprocess.run([sys.executable, "scripts/docsamples_run.py", "--mode", mode, *args, page], cwd=root,
                       capture_output=True, text=True, timeout=300)
    return p.returncode, p.stdout + p.stderr


def load_script(name):
    path = ROOT / "scripts" / f"{name}.py"
    assert path.is_file(), f"scripts/{name}.py does not exist yet"
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.path.insert(0, str(ROOT / "scripts"))
    try:
        spec.loader.exec_module(mod)
    finally:
        sys.path.pop(0)
    return mod


def page_of(*parts):
    """The first part starts at line 5; a part is a fence() with an optional marker line before it."""
    return "# Page\n\nA short lead.\n\n" + "\n".join(parts)


def fence(lang, body, marker=None):
    return (f"<!-- sample: {marker} -->\n" if marker else "") + f"```{lang}\n{body}\n```\n"


# ---------------- AC-225.1: markers ----------------

RUNNABLE = ["bash", "sh", "shell", "zsh", "console", "shell-session", "yaml", "yml"]


@pytest.mark.parametrize("lang", RUNNABLE)
def test_an_unmarked_block_fails_with_file_and_line_ac_225_1(tmp_path, lang):  # AC-225.1
    rc, out = strict(mini_root(tmp_path), page_of(fence(lang, "echo hi" if "yaml" not in lang and lang != "yml" else "a: 1")))
    assert rc == 1, out
    assert re.search(rf"docs/page\.md:5: {lang} block has no sample marker", out), out


def test_other_languages_need_no_marker_ac_225_1(tmp_path):  # AC-225.1
    # one page: text and json blocks pass unmarked, the unmarked bash block is the only problem
    rc, out = strict(mini_root(tmp_path), page_of(fence("text", "hello"), fence("json", "{}"), fence("bash", "echo hi")))
    assert rc == 1 and out.count("has no sample marker") == 1 and "bash block has no sample marker" in out, out


def test_every_marker_kind_is_accepted_ac_225_1(tmp_path):  # AC-225.1
    text = page_of(
        fence("bash", "echo hi", "fast"), fence("text", "hi", "output"),
        fence("bash", "cplat system status", "e2e"),
        fence("bash", "echo <name>", "illustration"), fence("yaml", "a: 1", "illustration"),
        fence("bash", "gh repo create", "manual: needs a GitHub account"))
    rc, out = strict(mini_root(tmp_path), text)
    assert rc == 0, out
    page = tmp_path / "repo" / "docs" / "page.md"
    assert [b.marker for b in load_script("docsamples").blocks(page) if b.lang != "text"] == [
        "fast", "e2e", "illustration", "illustration", "manual"]


def test_manual_without_a_reason_fails_ac_225_1(tmp_path):  # AC-225.1
    rc, out = strict(mini_root(tmp_path), page_of(fence("bash", "gh x", "manual")))
    assert rc == 1 and re.search(r"docs/page\.md:6: sample marker manual needs a reason", out), out


def test_an_unknown_marker_fails_ac_225_1(tmp_path):  # AC-225.1
    rc, out = strict(mini_root(tmp_path), page_of(fence("bash", "echo", "maybe")))
    assert rc == 1 and re.search(r"docs/page\.md:6: unknown sample marker 'maybe'", out), out


def test_an_illustration_must_still_parse_or_hold_a_placeholder_ac_225_1(tmp_path):  # AC-225.1
    root = mini_root(tmp_path)
    rc, out = strict(root, page_of(fence("yaml", "a: [1, 2", "illustration")))
    assert rc == 1 and "docs/page.md:6: illustration is not valid YAML" in out, out
    rc, out = strict(root, page_of(fence("bash", "cplat system status", "illustration")))
    assert rc == 1 and re.search(r"docs/page\.md:6: bash illustration has no <placeholder>", out), out
    rc, out = strict(root, page_of(fence("console", "$ cplat system status", "illustration")))
    assert rc == 1 and "console illustration has no <placeholder>" in out, out


def test_a_system_manifest_illustration_is_validated_ac_225_1(tmp_path):  # AC-225.1
    bad = "system: shop\nowner: me\ncomponents:\n  - {name: shop-api, description: API, shape: service-go}"
    root = mini_root(tmp_path)
    rc, out = strict(root, page_of(fence("yaml", bad, "illustration")))
    assert rc == 1 and "docs/page.md:6: invalid system manifest" in out, out
    problems = load_script("docsamples").check_samples(root / "docs" / "page.md", "docs/page.md")
    assert any(p.startswith("docs/page.md:6: invalid system manifest") for p in problems), problems


def test_an_output_block_must_follow_a_block_ac_225_1(tmp_path):  # AC-225.1
    rc, out = strict(mini_root(tmp_path), page_of(fence("text", "hi", "output")))
    assert rc == 1 and "docs/page.md:6: output block follows no block" in out, out


def test_blocks_api_reads_markers_and_attributes_ac_225_1(tmp_path):  # AC-225.1
    ds = load_script("docsamples")
    page = tmp_path / "p.md"
    page.write_text(
        "# T\n\n<!-- sample: fast repo=service-python file=a.yaml -->\n```bash\nls\n```\n\n"
        "<!-- sample: manual: needs GitHub -->\n```bash\ngh x\n```\n\n```bash\nbare\n```\n")
    first, second, third = ds.blocks(page)
    assert (first.marker, first.line, first.lang, first.attrs) == (
        "fast", 4, "bash", {"repo": "service-python", "file": "a.yaml"})
    assert (second.marker, second.reason, second.line) == ("manual", "needs GitHub", 9)
    assert third.marker is None


def test_the_mdx_marker_form_is_read_ac_225_1(tmp_path):  # AC-225.1
    ds = load_script("docsamples")
    page = tmp_path / "p.mdx"
    page.write_text("# T\n\n{/* sample: fast */}\n```bash\nls\n```\n\n{/* sample: manual: paid service */}\n```bash\nx\n```\n")
    first, second = ds.blocks(page)
    assert first.marker == "fast" and (second.marker, second.reason) == ("manual", "paid service")


def test_list_cli_prints_markers_as_text_and_json_ac_225_1(tmp_path):  # AC-225.1
    root = mini_root(tmp_path)
    write_page(root, page_of(fence("bash", "ls", "fast"), fence("bash", "echo <x>", "illustration")))
    run = lambda *a: subprocess.run([sys.executable, "scripts/docsamples.py", "list", *a, "docs/page.md"],
                                    cwd=root, capture_output=True, text=True)
    p = run()
    assert p.returncode == 0 and "docs/page.md:6 fast bash" in p.stdout and "illustration bash" in p.stdout, p.stdout + p.stderr
    rows = json.loads(run("--json").stdout)
    assert [(r["page"], r["line"], r["marker"], r["lang"]) for r in rows] == [
        ("docs/page.md", 6, "fast", "bash"), ("docs/page.md", 11, "illustration", "bash")]
    only = json.loads(run("--json", "--marker", "fast").stdout)
    assert [r["marker"] for r in only] == ["fast"]


NOTE_SCRIPT = """
import { pathToFileURL } from 'node:url';
const mod = await import(pathToFileURL(process.argv[1]).href);
const tree = { type: 'root', children: [
  { type: 'html', value: '<!-- sample: manual: needs a GitHub account -->' },
  { type: 'code', lang: 'bash', value: 'gh repo create' },
  { type: 'html', value: '<!-- sample: fast -->' },
  { type: 'code', lang: 'bash', value: 'echo hi' },
] };
const attacher = mod.default ?? Object.values(mod).find((v) => typeof v === 'function');
const transform = attacher();
await transform(tree);
console.log(JSON.stringify(tree));
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_the_site_shows_the_reason_of_a_manual_block_ac_225_1():  # AC-225.1
    plugin = ROOT / "site" / "src" / "plugins" / "remark-sample-notes.mjs"
    assert plugin.is_file(), "site/src/plugins/remark-sample-notes.mjs does not exist yet"
    assert "remark-sample-notes" in (ROOT / "site" / "astro.config.mjs").read_text()
    p = subprocess.run(["node", "--input-type=module", "-e", NOTE_SCRIPT, str(plugin)], cwd=ROOT / "site",
                       capture_output=True, text=True, timeout=60)
    assert p.returncode == 0, p.stderr
    kids = json.loads(p.stdout)["children"]
    codes = [i for i, k in enumerate(kids) if k["type"] == "code"]
    assert len(codes) == 2, kids
    assert "Not run automatically: needs a GitHub account" in json.dumps(kids[codes[0] - 1]), kids
    assert not any("sample:" in json.dumps(k) for k in kids), "a marker is left in the output"
    assert "Not run automatically" not in json.dumps(kids[codes[1] - 1])


def test_every_block_on_the_real_reader_pages_is_marked_ac_225_1():  # AC-225.1
    ds = load_script("docsamples")
    langs = set(RUNNABLE)
    unmarked = [f"{b.page.relative_to(ROOT)}:{b.line}" for p in ds.reader_pages() for b in ds.blocks(p)
                if b.lang in langs and b.marker is None]
    assert not unmarked, unmarked[:20]


OWN_PROBLEMS = re.compile(
    r"has no sample marker|sample marker manual|unknown sample marker|illustration is not valid|illustration has no <placeholder>"
    r"|output block follows no block|is not a cplat command|is cplat .* since 5\.0|cplat .* has no verb|cplat .* has no --"
    r"|is not in shapes\.yml|names no agent|generated .* list is out of date")


def test_the_real_reader_pages_have_no_samples_or_code_refs_problem_ac_225_1():  # AC-225.1
    load_script("docsamples")  # the rule needs the marker module
    # not --strict: the advisory rules of later pull requests may warn, these two rules must not (advisory or blocking)
    p = subprocess.run([sys.executable, "scripts/check-docs.py"], cwd=ROOT, capture_output=True, text=True)
    own = [line for line in (p.stdout + p.stderr).splitlines() if OWN_PROBLEMS.search(line)]
    assert not own, own[:20]
    assert p.returncode == 0, (p.stdout + p.stderr)[-3000:]


def test_the_reader_pages_exclude_internal_documents_ac_225_1():  # AC-225.1
    ds = load_script("docsamples")
    rel = {p.relative_to(ROOT).as_posix() for p in ds.reader_pages()}
    assert {"README.md", "docs/QUICKSTART.md", "docs/GLOSSARY.md" if (ROOT / "docs/GLOSSARY.md").exists() else "docs/console.md"} <= rel
    assert not rel & {"docs/AGENTS.md", "docs/BASELINES.md", "docs/PERFORMANCE.md", "docs/CHANGELOG.md", "docs/backlog.md",
                      "docs/STYLE-GUIDE.md"}
    assert not any(r.startswith(("docs/adr/", "docs/specs/", "plugins/")) for r in rel)


# ---------------- AC-225.2: running fast blocks ----------------

def fast_page(root, *blocks):
    write_page(root, page_of(*blocks))
    return "docs/page.md"


def test_a_passing_block_is_counted_and_named_ac_225_2(tmp_path):  # AC-225.2
    root = mini_root(tmp_path)
    rc, out = run_samples(root, fast_page(root, fence("bash", "echo hi", "fast")))
    assert rc == 0, out
    assert "==> doc block docs/page.md:6" in out and out.strip().splitlines()[-1] == "doc blocks: 1 run, 0 failed"


def test_a_block_that_exits_non_zero_fails_with_page_and_line_ac_225_2(tmp_path):  # AC-225.2
    root = mini_root(tmp_path)
    rc, out = run_samples(root, fast_page(root, fence("bash", "echo oops\nexit 3", "fast")))
    assert rc == 1 and re.search(r"FAIL docs/page\.md:6: exit 3", out), out
    assert out.strip().splitlines()[-1] == "doc blocks: 1 run, 1 failed"


def test_shown_output_is_compared_after_normalising_ac_225_2(tmp_path):  # AC-225.2
    root = mini_root(tmp_path)
    ok = fence("bash", "echo took 12.5s at 10:42:01 id abcdef1", "fast") + fence("text", "took 3s at 09:00:00 id 1234567", "output")
    rc, out = run_samples(root, fast_page(root, ok))
    assert rc == 0, out
    bad = fence("bash", "echo hello", "fast") + fence("text", "goodbye", "output")
    rc, out = run_samples(root, fast_page(root, bad))
    assert rc == 1 and re.search(r"FAIL docs/page\.md:6: output differs", out), out


def test_an_ellipsis_line_matches_any_lines_ac_225_2(tmp_path):  # AC-225.2
    root = mini_root(tmp_path)
    text = fence("bash", "echo a\necho b\necho c\necho d", "fast") + fence("text", "a\n...\nd", "output")
    rc, out = run_samples(root, fast_page(root, text))
    assert rc == 0, out


def test_each_block_runs_in_a_fresh_scratch_area_ac_225_2(tmp_path):  # AC-225.2
    root = mini_root(tmp_path)
    text = fence("bash", "touch leftover", "fast") + fence("bash", "test ! -e leftover", "fast")
    rc, out = run_samples(root, fast_page(root, text))
    assert rc == 0, out


def test_blocks_run_without_network_ac_225_2(tmp_path):  # AC-225.2
    root = mini_root(tmp_path)
    body = ('test "$HTTP_PROXY" = http://127.0.0.1:9\ntest "$UV_OFFLINE" = 1\n'
            'if gh api user >/dev/null 2>&1; then exit 1; fi\nunset HTTP_PROXY HTTPS_PROXY ALL_PROXY\n'
            'out=$(gh api user 2>&1 || true)\necho "$out"')
    text = fence("bash", body, "fast") + fence("text", "gh: no network in a fast sample", "output")
    rc, out = run_samples(root, fast_page(root, text))
    assert rc == 0, out


def test_a_yaml_file_block_feeds_the_later_blocks_ac_225_2(tmp_path):  # AC-225.2
    root = mini_root(tmp_path)
    text = fence("yaml", "key: value", "fast file=conf.yaml") + fence("bash", "grep -q 'key: value' conf.yaml", "fast")
    rc, out = run_samples(root, fast_page(root, text))
    assert rc == 0, out


def test_invalid_fast_yaml_fails_ac_225_2(tmp_path):  # AC-225.2
    root = mini_root(tmp_path)
    rc, out = run_samples(root, fast_page(root, fence("yaml", "a: [1, 2", "fast")))
    assert rc == 1 and "FAIL docs/page.md:6:" in out, out


def test_console_blocks_run_their_commands_and_compare_the_output_ac_225_2(tmp_path):  # AC-225.2
    root = mini_root(tmp_path)
    rc, out = run_samples(root, fast_page(root, fence("console", "$ echo one\none\n$ echo two \\\n  three\ntwo three", "fast")))
    assert rc == 0, out
    rc, out = run_samples(root, fast_page(root, fence("console", "$ echo one\nwrong", "fast")))
    assert rc == 1 and "output differs" in out, out


def test_an_unknown_repo_shape_fails_ac_225_2(tmp_path):  # AC-225.2
    root = mini_root(tmp_path)
    rc, out = run_samples(root, fast_page(root, fence("bash", "true", "fast repo=no-such-shape")))
    assert rc == 1 and "unknown shape no-such-shape" in out, out


def test_a_repo_block_runs_in_a_generated_repository_ac_225_2(tmp_path):  # AC-225.2
    if shutil.which("uv") is None:  # copier runs as `uv tool run --from copier copier`, as in cluster_fixtures._copier
        if os.environ.get("CI"):
            pytest.fail("uv is required in CI")
        pytest.skip("uv is not installed")
    root = mini_root(tmp_path)
    rc, out = run_samples(root, fast_page(root, fence("bash", "test -d .git\ntest -f devbox.json", "fast repo=service-python")))
    assert rc == 0, out


def test_normalise_and_matches_api_ac_225_2(tmp_path):  # AC-225.2
    run = load_script("docsamples_run")
    scratch = tmp_path / "scratch"
    norm = run.normalise
    assert norm(f"in {scratch}/x  \n\n", scratch=scratch) == "in <tmp>/x"
    assert norm("2026-11-28T10:00:00Z", scratch=None) == "<time>"
    assert norm("took 1.5 s, 20ms", scratch=None) == "took <duration>, <duration>"
    assert norm("id 123e4567-e89b-12d3-a456-426614174000", scratch=None) == "id <id>"
    assert norm("commit 0123abc", scratch=None) == "commit <hash>"
    assert run.matches("a\nb\nc", "a\n...\nc") and run.matches("a\nc", "a\n...\nc") and not run.matches("a\nb", "a\nc")


def test_the_fast_suite_has_one_case_per_reader_page_with_fast_blocks_ac_225_2():  # AC-225.2
    ds = load_script("docsamples")
    suite = ROOT / "tests" / "cplat" / "test_doc_samples_pages.py"
    assert suite.is_file(), "tests/cplat/test_doc_samples_pages.py does not exist yet"
    expected = {p.relative_to(ROOT).as_posix() for p in ds.reader_pages() if any(b.marker == "fast" for b in ds.blocks(p))}
    p = subprocess.run([sys.executable, "-m", "pytest", "--collect-only", "-q", "-p", "no:cacheprovider", str(suite)],
                       cwd=ROOT, capture_output=True, text=True, timeout=120)
    ids = set(re.findall(r"test_fast_blocks_pass\[(.+?)\]", p.stdout))
    assert ids == expected, (sorted(expected - ids)[:10], sorted(ids - expected)[:10], p.stdout[-500:])


# ---------------- AC-225.3: e2e blocks ----------------

def e2e_run(root, text, *extra):
    work = root / "work"
    (work / "e2e-gitops").mkdir(parents=True, exist_ok=True)
    write_page(root, text)
    return run_samples(root, "docs/page.md", "--work", str(work), "--system", "e2e", "--port", "8099", *extra, mode="e2e")


def test_e2e_blocks_run_in_page_order_and_are_counted_ac_225_3(tmp_path):  # AC-225.3
    root = mini_root(tmp_path)
    text = page_of(
        "<!-- sample-system: taskboard -->\n", fence("bash", "echo skipped-fast", "fast"),
        fence("bash", "echo first", "e2e"), fence("bash", "echo second", "e2e"))
    rc, out = e2e_run(root, text)
    assert rc == 0, out
    marks = re.findall(r"==> doc block docs/page\.md:(\d+)", out)
    assert len(marks) == 2 and int(marks[0]) < int(marks[1]), out
    assert out.strip().splitlines()[-1] == "doc blocks: 2 run, 0 failed"


def test_e2e_blocks_use_the_e2e_system_port_and_folder_ac_225_3(tmp_path):  # AC-225.3
    root = mini_root(tmp_path)
    text = page_of(
        "<!-- sample-system: taskboard -->\n",
        fence("bash", "echo taskboard-api localhost:8088\nbasename \"$PWD\"", "e2e")
        + fence("text", "e2e-api localhost:8099\ne2e-gitops", "output"))
    rc, out = e2e_run(root, text)
    assert rc == 0, out


def test_a_failing_e2e_block_fails_with_page_and_line_ac_225_3(tmp_path):  # AC-225.3
    root = mini_root(tmp_path)
    rc, out = e2e_run(root, page_of(fence("bash", "true", "e2e"), fence("bash", "exit 1", "e2e")))
    assert rc == 1 and re.search(r"FAIL docs/page\.md:11: exit 1", out), out
    assert out.strip().splitlines()[-1] == "doc blocks: 2 run, 1 failed"


def test_the_cluster_e2e_runs_the_doc_blocks_and_fails_on_one_ac_225_3():  # AC-225.3
    run_sh = (ROOT / "tests" / "e2e" / "run.sh").read_text()
    assert 'step "Doc blocks of the reader pages (e2e markers)"' in run_sh
    assert run_sh.count("docsamples_run.py") == 1
    assert re.search(r'docsamples_run\.py"? --mode e2e --work "\$work" --system e2e --port "\$port"', run_sh)
    assert run_sh.index("Doc blocks of the reader pages") > run_sh.index('step "Probe through the Gateway"')
    assert re.search(r'fail "doc block ', run_sh)
    assert subprocess.run(["bash", "-n", str(ROOT / "tests" / "e2e" / "run.sh")]).returncode == 0


# ---------------- AC-225.4 / AC-225.5: the verification record ----------------

def table_rows(path):
    rows = []
    for line in path.read_text().splitlines():
        if line.startswith("|"):
            cells = [c.strip().strip("`") for c in line.strip().strip("|").split("|")]
            if cells and not set(cells[0]) <= {"-", ":", " "} and cells[0].lower() != "page":
                rows.append(cells)
    return rows


def record_commit():
    """The commit the real run used, from the header of record/README.md ("commit <sha>")."""
    readme = RECORD / "README.md"
    assert readme.is_file(), "record/README.md does not exist yet"
    m = re.search(r"commit[:\s`]*([0-9a-f]{7,40})\b", readme.read_text(), re.I)
    assert m, "record/README.md names no commit of the run"
    return m.group(1)


def blocks_at(commit, tmp_path):
    """(rel page, block) of every reader page as it was at the commit of the run, so later edits do not turn the record red."""
    ds = load_script("docsamples")
    known = subprocess.run(["git", "cat-file", "-e", f"{commit}^{{commit}}"], cwd=ROOT, capture_output=True)
    assert known.returncode == 0, f"record commit {commit} is not in this clone; pin the record to a commit on main"
    found = []
    for p in ds.reader_pages():
        rel = p.relative_to(ROOT).as_posix()
        shown = subprocess.run(["git", "show", f"{commit}:{rel}"], cwd=ROOT, capture_output=True, text=True)
        if shown.returncode != 0:
            continue  # the page did not exist at the run
        copy = tmp_path / "at" / rel
        copy.parent.mkdir(parents=True, exist_ok=True)
        copy.write_text(shown.stdout)
        found.append((rel, ds.blocks(copy)))
    return found


def test_the_record_names_version_date_and_links_ac_225_4():  # AC-225.4
    readme = RECORD / "README.md"
    assert readme.is_file(), "record/README.md does not exist yet"
    text = readme.read_text()
    assert re.search(r"\b\d+\.\d+\.\d+\b", text) and re.search(r"\b20\d\d-\d\d-\d\d\b", text), "version and date missing"
    assert "blocks.md" in text
    record_commit()


def test_the_record_lists_every_marked_block_with_a_result_ac_225_4(tmp_path):  # AC-225.4
    blocks_md = RECORD / "blocks.md"
    assert blocks_md.is_file(), "record/blocks.md does not exist yet"
    ds = load_script("docsamples")
    expected = {(rel, str(b.line), b.marker) for rel, bs in blocks_at(record_commit(), tmp_path) for b in bs if b.marker}
    rows = table_rows(blocks_md)
    listed = {(r[0], r[1], r[2]) for r in rows}
    assert not expected - listed, f"blocks missing from the record: {sorted(expected - listed)[:10]}"
    assert not listed - expected, f"record rows without a block: {sorted(listed - expected)[:10]}"
    for page, line, marker, result, *_ in rows:
        assert re.fullmatch(r"passed|fixed: .+|manual: .+", result), f"{page}:{line} result {result!r}"
        if marker == "manual":
            assert result.startswith("manual: "), f"{page}:{line}"


def test_every_reader_page_is_judged_in_a_pages_record_ac_225_5():  # AC-225.5
    files = sorted(RECORD.glob("pages-*.md"))
    assert files, "no record/pages-<group>.md exists yet"
    commit = record_commit()
    results = {}
    for f in files:
        text = f.read_text()
        assert re.search(r"plugins/|scripts/cplat|templates/|shapes\.yml|devbox\.json", text), f"{f.name} names no source"
        for r in table_rows(f):
            results[r[0]] = r[1]
    ds = load_script("docsamples")
    pages = {p.relative_to(ROOT).as_posix() for p in ds.reader_pages()
             if subprocess.run(["git", "cat-file", "-e", f"{commit}:{p.relative_to(ROOT).as_posix()}"], cwd=ROOT).returncode == 0}
    assert not pages - set(results), f"pages without a result: {sorted(pages - set(results))[:10]}"
    for page, result in results.items():
        assert re.fullmatch(r"consistent|fixed: .+|not checkable: .+", result), f"{page}: {result!r}"


# ---------------- AC-225.6: code references ----------------

def test_an_unknown_cplat_subcommand_fails_in_blocks_and_spans_ac_225_6(tmp_path):  # AC-225.6
    root = mini_root(tmp_path)
    rc, out = strict(root, page_of(fence("bash", "cplat frobnicate now", "fast")))
    assert rc == 1 and "docs/page.md:7: cplat frobnicate is not a cplat command" in out, out
    rc, out = strict(root, "# Page\n\nA lead.\n\nRun `cplat frobnicate` first.\n")
    assert rc == 1 and re.search(r"docs/page\.md:5: cplat frobnicate is not a cplat command", out), out


def test_a_moved_cplat_command_names_its_new_form_ac_225_6(tmp_path):  # AC-225.6
    rc, out = strict(mini_root(tmp_path), "# Page\n\nA lead.\n\nRun `cplat compose add x`.\n")
    assert rc == 1 and re.search(r"docs/page\.md:5: cplat compose is cplat component add\|set\|remove since 5\.0", out), out


def test_an_unknown_verb_lists_the_verbs_ac_225_6(tmp_path):  # AC-225.6
    rc, out = strict(mini_root(tmp_path), "# Page\n\nA lead.\n\nRun `cplat system frob`.\n")
    assert rc == 1 and re.search(r"docs/page\.md:5: cplat system has no verb frob \(verbs: .*new.*status", out), out


def test_a_flag_the_parser_does_not_accept_fails_ac_225_6(tmp_path):  # AC-225.6
    root = mini_root(tmp_path)
    rc, out = strict(root, page_of(fence("bash", "cplat system new <manifest> --bogus-flag", "fast")))
    assert rc == 1 and re.search(r"docs/page\.md:7: cplat .* has no --bogus-flag", out), out


def test_real_commands_flags_and_help_pass_ac_225_6(tmp_path):  # AC-225.6
    body = ("cplat system new <manifest> --no-github\ncplat system status\ncplat runs\n"
            "cplat quiet test-fast\ncplat system ship --help\ncplat component add <name> | cat")
    # the real references pass; the one bad flag on the same page is the only problem
    rc, out = strict(mini_root(tmp_path), page_of(fence("bash", body + "\ncplat system status --no-such-flag", "illustration")))
    problems = [line for line in out.splitlines() if line.startswith("docs/page.md:")]
    assert rc == 1 and len(problems) == 1 and "--no-such-flag" in problems[0], out


@pytest.mark.parametrize("snippet, found", [
    ("shape: nonexistent-shape", "shape nonexistent-shape is not in shapes.yml"),
    ("cplat adopt --type bogus-shape <dir>", "shape bogus-shape is not in shapes.yml"),
    ("see templates/service-cobol <x>", "shape service-cobol is not in shapes.yml"),
])
def test_an_unknown_shape_fails_with_the_registry_ids_ac_225_6(tmp_path, snippet, found):  # AC-225.6
    rc, out = strict(mini_root(tmp_path), page_of(fence("bash", snippet, "illustration")))
    assert rc == 1 and f"docs/page.md:7: {found}" in out and "service-python" in out, out


def test_a_registered_shape_passes_ac_225_6(tmp_path):  # AC-225.6
    page = "# Page\n\nA lead.\n\nUse `service-python` or `templates/library-python`, not `service-cobol`.\n"
    rc, out = strict(mini_root(tmp_path), page)
    problems = [line for line in out.splitlines() if line.startswith("docs/page.md:")]
    assert rc == 1 and len(problems) == 1 and "shape service-cobol is not in shapes.yml" in problems[0], out


def test_a_plugin_agent_that_does_not_exist_fails_ac_225_6(tmp_path):  # AC-225.6
    root = mini_root(tmp_path)
    rc, out = strict(root, "# Page\n\nA lead.\n\nAsk `shared:no-such-agent` for it.\n")
    assert rc == 1 and "docs/page.md:5: shared:no-such-agent names no agent (plugins/shared/agents/no-such-agent.md)" in out, out
    rc, out = strict(root, "# Page\n\nA lead.\n\nAsk `shared:quality` for it.\n")
    assert rc == 0, out


STALE_STARTER = "# Page\n\nA lead.\n\nInstall <!-- generated: starter -->`old`<!-- /generated: starter --> now.\n"
STALE_SHAPES = "# Page\n\nA lead.\n\n<!-- generated: shapes -->\n| Shape | x |\n|---|---|\n| nothing | here |\n<!-- /generated: shapes -->\n"


@pytest.mark.parametrize("text, name", [(STALE_STARTER, "starter"), (STALE_SHAPES, "shapes")])
def test_a_stale_generated_list_fails_ac_225_6(tmp_path, text, name):  # AC-225.6
    rc, out = strict(mini_root(tmp_path), text)
    assert rc == 1 and re.search(rf"docs/page\.md:\d+: generated {name} list is out of date: run python scripts/check-docs\.py "
                                 r"--write-generated", out), out


def test_write_generated_renders_the_starter_set_and_shapes_ac_225_6(tmp_path):  # AC-225.6
    root = mini_root(tmp_path)
    write_page(root, STALE_STARTER)
    shapes_page = write_page(root, STALE_SHAPES, "docs/shapes.md")
    rc, out = check(root, "--write-generated")
    assert "wrote docs/page.md" in out and "wrote docs/shapes.md" in out, out
    assert "`shared`, `system`, `component` and `platform`" in (root / "docs/page.md").read_text()
    rendered = shapes_page.read_text()
    assert "| Shape | What it is | Deployable | Status |" in rendered
    assert "service-python" in rendered and "nothing" not in rendered
    rc, out = check(root, "--strict", "docs/page.md", "docs/shapes.md")
    assert rc == 0, out


def registered_shape_ids():
    import yaml

    return [e["id"] for e in yaml.safe_load((ROOT / "shapes.yml").read_text())["shapes"]
            if not e.get("detection", {}).get("declared")]


@pytest.mark.parametrize("sentence", [
    "The starter set is `shared`, `system`, `component` and `platform`.",
    "You install shared, system, component and platform first.",
    "- shared\n- system\n- component\n- platform",
])
def test_a_hand_written_starter_set_outside_a_generated_region_fails_ac_225_6(tmp_path, sentence):  # AC-225.6
    rc, out = strict(mini_root(tmp_path), f"# Page\n\nA lead.\n\n{sentence}\n")
    assert rc == 1 and re.search(r"docs/page\.md:[5-8]: .*generated starter", out), out


@pytest.mark.parametrize("as_list", [False, True])
def test_a_hand_written_shape_list_outside_a_generated_region_fails_ac_225_6(tmp_path, as_list):  # AC-225.6
    ids = registered_shape_ids()
    body = "\n".join(f"- `{i}`" for i in ids) if as_list else "Shapes: " + ", ".join(f"`{i}`" for i in ids) + "."
    rc, out = strict(mini_root(tmp_path), f"# Page\n\nA lead.\n\n{body}\n")
    assert rc == 1 and re.search(r"docs/page\.md:\d+: .*generated shapes", out), out


def test_the_real_pages_hold_no_hand_written_starter_set_or_shape_list_ac_225_6():  # AC-225.6
    docrefs = load_script("docrefs")  # the rule lives in docrefs.py
    assert docrefs is not None
    ds = load_script("docsamples")
    region = re.compile(r"<!-- generated: (\w+) -->.*?<!-- /generated: \1 -->|\{/\* generated: (\w+) \*/\}.*?\{/\* /generated: \2 \*/\}", re.S)
    ids, found = registered_shape_ids(), []
    for page in ds.reader_pages():
        text = region.sub(lambda m: "\n" * m.group(0).count("\n"), page.read_text())
        for n, line in enumerate(text.splitlines(), 1):
            where = f"{page.relative_to(ROOT).as_posix()}:{n}"
            if all(re.search(rf"\b{w}\b", line) for w in ("shared", "system", "component", "platform")):
                found.append(f"{where} starter set")
            if sum(i in line for i in ids) >= 8:
                found.append(f"{where} shape list")
    assert not found, f"hand-written lists outside a generated region: {found}"
    p = subprocess.run([sys.executable, "scripts/check-docs.py"], cwd=ROOT, capture_output=True, text=True)
    own = [line for line in (p.stdout + p.stderr).splitlines() if re.search(r"generated (starter|shapes)", line)]
    assert not own, own[:20]
