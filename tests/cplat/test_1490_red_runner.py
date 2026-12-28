"""#1490: the red check runs on every shape whose test-fast runs vitest, go, maven or dotnet, not only pytest.

Seams: `cplat.main(["component", "build", "tests", <spec>, "--red"])` on the spec 172 `proj` repo with a non-Python shape, and
`quiet.main(["test-fast", "--red", "--", <files>])` with a fake `devbox` on PATH that replays a canned runner report: vitest's
JSON report (written where `--outputFile.json=` says), go's `-v` lines, surefire XML, or dotnet's console lines. The fake records
the arguments it got, so the runner's own selection is checked too. The record is the one the freeze gate reads (spec 205).
"""
import json
import os
import stat

import pytest

import cplat
import quiet
from test_160_lint_suppressions import g
from test_172_build_tests import SPEC_ID, commit, proj
from waiting import with_prelude

GATE = "SMOKE_BASE_URL= bash scripts/gate.sh tests test-fast {runner} -- {cmd} \"$@\""
CMDS = {"vitest": "pnpm test:fast", "go": "go test -v ./...", "maven": "mvn -B test", "dotnet": "dotnet test"}

FAKE_DEVBOX = """#!/bin/sh
shift 2
[ "$1" = "--" ] && shift
printf '%s\\n' "$@" > "$FAKE_DIR/args"
for a in "$@"; do
  case "$a" in --outputFile.json=*) cp "$FAKE_DIR/report.json" "${a#--outputFile.json=}" ;; esac
done
if [ -d "$FAKE_DIR/surefire" ]; then mkdir -p target/surefire-reports && cp "$FAKE_DIR"/surefire/* target/surefire-reports/; fi
[ -f "$FAKE_DIR/out" ] && cat "$FAKE_DIR/out"
exit 1
"""


def repo(tmp_path, shape, runner, files):
    root = proj(tmp_path, shape=shape, files=files)
    for doc in ("spec.md", "plan.md"):                     # the spec is for this shape
        p = root / "docs" / "specs" / SPEC_ID / doc
        p.write_text(p.read_text().replace("shape: service-python", f"shape: {shape}"))
    (root / "devbox.json").write_text(json.dumps({"shell": {"scripts": {
        "test-fast": GATE.format(runner=runner, cmd=CMDS[runner])}}}))
    commit(root, "devbox")
    return root


@pytest.fixture()
def fake(tmp_path, monkeypatch):
    bindir, d = tmp_path / "bin", tmp_path / "fake"
    bindir.mkdir()
    d.mkdir()
    exe = bindir / "devbox"
    exe.write_text(with_prelude(FAKE_DEVBOX))
    exe.chmod(exe.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("PATH", f"{bindir}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    monkeypatch.setenv("FAKE_DIR", str(d))
    return d


def red(capsys, monkeypatch, root, *files):
    monkeypatch.chdir(root)
    capsys.readouterr()
    rc = quiet.main(["test-fast", "--red", "--", *files])
    out = capsys.readouterr()
    rows = [ln for ln in out.out.splitlines() if not ln.startswith(("red check:", "on escalation:"))]
    return rc, rows, out


def record(root):
    return json.loads((root / ".git" / "cplat-red-check.json").read_text())


def build_red(capsys, root):
    capsys.readouterr()
    rc = cplat.main(["component", "build", "tests", SPEC_ID, "--red", "--repo", str(root)])
    return rc, capsys.readouterr().out


# ---------------- build tests --red names the red check on non-pytest shapes ----------------

@pytest.mark.parametrize("shape,runner,files,test_file", [
    ("web-nextjs", "vitest", {"tests/board.test.tsx": "// AC-007.1\nit('shows', () => { expect(1).toBe(1) })\n"},
     "tests/board.test.tsx"),
    ("service-go", "go", {"internal/a/a_test.go": "// AC-007.1\nfunc TestA(t *testing.T) {}\n"}, "internal/a/a_test.go"),
    ("service-java", "maven", {"src/test/java/FooTest.java": "// AC-007.1\nclass FooTest {}\n"}, "src/test/java/FooTest.java"),
    ("service-dotnet", "dotnet", {"tests/A.Tests/OrdersTests.cs": "// AC-007.1\npublic class OrdersTests {}\n"},
     "tests/A.Tests/OrdersTests.cs"),
])
def test_build_tests_red_prints_the_red_check_for_each_runner(tmp_path, capsys, shape, runner, files, test_file):
    rc, out = build_red(capsys, repo(tmp_path, shape, runner, files))
    assert rc == 0
    assert out.splitlines()[-1] == f"cplat quiet test-fast --red -- {test_file}"


def test_a_runner_that_does_not_fit_the_shape_prints_none(tmp_path, capsys):
    root = repo(tmp_path, "web-nextjs", "go", {"tests/board.test.tsx": "// AC-007.1\nit('x', () => {})\n"})
    rc, out = build_red(capsys, root)
    assert rc == 0 and out.splitlines()[-1].startswith("none: ")


# ---------------- vitest ----------------

def vitest_report(root, d):
    d.joinpath("report.json").write_text(json.dumps({"testResults": [
        {"name": str(root / "tests" / "board.test.tsx"), "status": "failed", "message": "", "assertionResults": [
            {"title": "shows the board", "ancestorTitles": ["board"], "status": "failed",
             "failureMessages": ["AssertionError: expected 0 to be 3\n    at tests/board.test.tsx:4"]},
            {"title": "keeps the header", "ancestorTitles": ["board"], "status": "passed", "failureMessages": []}]},
        {"name": str(root / "tests" / "new.test.ts"), "status": "failed", "assertionResults": [],
         "message": 'Failed to resolve import "@/lib/cards" from "tests/new.test.ts". Does the file exist?'},
        {"name": str(root / "tests" / "broken.test.ts"), "status": "failed", "assertionResults": [],
         "message": "Transform failed with 1 error: Expected \";\" but found \"x\""}]}))


VITEST_FILES = {"tests/board.test.tsx": "// AC-007.1\nit('shows the board', () => {})\nit('keeps the header', () => {})\n",
                "tests/new.test.ts": "// AC-007.2\nit('adds a card', () => {})\n",
                "tests/broken.test.ts": "// AC-007.2\nit('moves a card', () => {})\n"}


def test_vitest_rows_classes_and_record(tmp_path, capsys, monkeypatch, fake):
    root = repo(tmp_path, "web-nextjs", "vitest", VITEST_FILES)
    vitest_report(root, fake)
    rc, rows, _ = red(capsys, monkeypatch, root, *VITEST_FILES)
    assert rows == [
        "tests/board.test.tsx::board > keeps the header: passes",
        "tests/board.test.tsx::board > shows the board: missing behaviour — AssertionError: expected 0 to be 3",
        'tests/broken.test.ts::moves a card: test error — Transform failed with 1 error: Expected ";" but found "x"',
        'tests/new.test.ts::adds a card: missing behaviour — Failed to resolve import "@/lib/cards" from '
        '"tests/new.test.ts". Does the file exist?']
    assert rc == 1 and record(root)["exit"] == 1 and sorted(record(root)["files"]) == sorted(VITEST_FILES)
    args = (fake / "args").read_text().splitlines()
    assert sorted(VITEST_FILES) == sorted(a for a in args if a.startswith("tests/")) and "--reporter=json" in args


def test_vitest_all_failing_for_missing_behaviour_exits_0(tmp_path, capsys, monkeypatch, fake):
    files = {"tests/new.test.ts": VITEST_FILES["tests/new.test.ts"]}
    root = repo(tmp_path, "web-nextjs", "vitest", files)
    vitest_report(root, fake)
    rc, rows, _ = red(capsys, monkeypatch, root, "tests/new.test.ts")
    assert rc == 0 and [r.split(": ", 1)[1].split(" — ")[0] for r in rows] == ["missing behaviour"]
    assert record(root)["exit"] == 0


# ---------------- go ----------------

GO_FILES = {"internal/a/a_test.go": "// AC-007.1\nfunc TestAdd(t *testing.T) {}\nfunc TestKeep(t *testing.T) {}\n",
            "internal/b/b_test.go": "// AC-007.2\nfunc TestNew(t *testing.T) {}\n"}
GO_OUT = """=== RUN   TestAdd
    a_test.go:5: got 0, want 3
--- FAIL: TestAdd (0.00s)
=== RUN   TestKeep
--- PASS: TestKeep (0.00s)
FAIL
FAIL\texample.com/svc/internal/a\t0.01s
# example.com/svc/internal/b [example.com/svc/internal/b.test]
internal/b/b_test.go:3:9: undefined: NewThing
FAIL\texample.com/svc/internal/b [build failed]
"""


def test_go_rows_from_the_verbose_lines_and_build_errors(tmp_path, capsys, monkeypatch, fake):
    root = repo(tmp_path, "service-go", "go", GO_FILES)
    fake.joinpath("out").write_text(GO_OUT)
    rc, rows, _ = red(capsys, monkeypatch, root, *GO_FILES)
    assert rows == ["internal/a/a_test.go::TestAdd: missing behaviour — a_test.go:5: got 0, want 3",
                    "internal/a/a_test.go::TestKeep: passes",
                    "internal/b/b_test.go::TestNew: missing behaviour — b_test.go: undefined: NewThing"]
    assert rc == 1
    assert (fake / "args").read_text().splitlines() == ["-run", "^(TestAdd|TestKeep|TestNew)$"]


def test_go_syntax_error_in_a_test_is_a_test_error(tmp_path, capsys, monkeypatch, fake):
    files = {"internal/b/b_test.go": GO_FILES["internal/b/b_test.go"]}
    root = repo(tmp_path, "service-go", "go", files)
    fake.joinpath("out").write_text("internal/b/b_test.go:3:1: syntax error: unexpected }\n"
                                    "FAIL\texample.com/svc/internal/b [setup failed]\n")
    rc, rows, _ = red(capsys, monkeypatch, root, *files)
    assert rc == 1 and rows == ["internal/b/b_test.go::TestNew: test error — b_test.go: syntax error: unexpected }"]


# ---------------- maven ----------------

JAVA_FILES = {"src/test/java/com/x/FooTest.java": "// AC-007.1\nclass FooTest {\n  @Test\n  void adds() {}\n  @Test\n  void keeps() {}\n}\n",
              "src/test/java/com/x/BarTest.java": "// AC-007.2\nclass BarTest {\n  @Test\n  void bars() {}\n}\n"}
SUREFIRE = """<?xml version="1.0" encoding="UTF-8"?>
<testsuite name="com.x.FooTest" tests="2" failures="1" errors="0" skipped="0">
  <testcase name="adds" classname="com.x.FooTest"><failure message="expected: &lt;3&gt; but was: &lt;0&gt;"/></testcase>
  <testcase name="keeps()" classname="com.x.FooTest"/>
</testsuite>
"""


def test_maven_rows_from_surefire_and_compile_errors(tmp_path, capsys, monkeypatch, fake):
    root = repo(tmp_path, "service-java", "maven", JAVA_FILES)
    (fake / "surefire").mkdir()
    (fake / "surefire" / "TEST-com.x.FooTest.xml").write_text(SUREFIRE)
    fake.joinpath("out").write_text(
        f"[ERROR] {root}/src/test/java/com/x/BarTest.java:[4,5] cannot find symbol\n")
    rc, rows, _ = red(capsys, monkeypatch, root, *JAVA_FILES)
    assert rows == ["src/test/java/com/x/BarTest.java::bars: missing behaviour — BarTest.java: cannot find symbol",
                    "src/test/java/com/x/FooTest.java::adds: missing behaviour — expected: <3> but was: <0>",
                    "src/test/java/com/x/FooTest.java::keeps: passes"]
    assert rc == 1 and (fake / "args").read_text().splitlines()[0] == "-Dtest=BarTest,FooTest"


# ---------------- dotnet ----------------

CS_FILES = {"tests/A.Tests/OrdersTests.cs": "// AC-007.1\npublic class OrdersTests {\n  [Fact]\n  public void Adds() {}\n}\n",
            "tests/A.Tests/CartTests.cs": "// AC-007.2\npublic class CartTests {\n  [Fact]\n  public async Task Totals() {}\n}\n"}
DOTNET_OUT = """  Failed A.Tests.OrdersTests.Adds [12 ms]
  Error Message:
   Assert.Equal() Failure: Expected 3, Actual 0
  Passed A.Tests.Other.Unrelated [1 ms]
tests/A.Tests/CartTests.cs(4,20): error CS0246: The type or namespace name 'Cart' could not be found [/x/A.Tests.csproj]
"""


def test_dotnet_rows_from_console_lines_and_compile_errors(tmp_path, capsys, monkeypatch, fake):
    root = repo(tmp_path, "service-dotnet", "dotnet", CS_FILES)
    fake.joinpath("out").write_text(DOTNET_OUT)
    rc, rows, _ = red(capsys, monkeypatch, root, *CS_FILES)
    assert rows == ["tests/A.Tests/CartTests.cs::Totals: missing behaviour — CartTests.cs: CS0246: The type or namespace "
                    "name 'Cart' could not be found",
                    "tests/A.Tests/OrdersTests.cs::Adds: missing behaviour — Assert.Equal() Failure: Expected 3, Actual 0"]
    assert rc == 0 and record(root)["exit"] == 0
    args = (fake / "args").read_text().splitlines()
    assert args[:2] == ["--filter", "FullyQualifiedName~.CartTests.|FullyQualifiedName~.OrdersTests."]
    assert "console;verbosity=normal" in args


# ---------------- the freeze gate reads the record on a non-pytest shape ----------------

def test_the_freeze_gate_needs_the_red_check_on_a_web_repo(tmp_path, capsys, monkeypatch, fake):
    files = {"tests/new.test.ts": VITEST_FILES["tests/new.test.ts"]}
    root = repo(tmp_path, "web-nextjs", "vitest", files)
    g("checkout", "-qb", f"feature/{SPEC_ID}", cwd=root)
    g("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", f"test(007): acceptance tests for {SPEC_ID}",
      "--allow-empty", cwd=root)

    def reviewed():
        capsys.readouterr()
        try:
            return cplat.main(["component", "build", "reviewed", SPEC_ID, "--repo", str(root)])
        except SystemExit as e:
            return e.code

    assert reviewed() != 0                                     # no red check yet: refused
    vitest_report(root, fake)
    assert red(capsys, monkeypatch, root, "tests/new.test.ts")[0] == 0
    assert reviewed() == 0
    assert g("log", "-1", "--format=%s", cwd=root).strip() == f"test(007): reviewed acceptance tests for {SPEC_ID}"

