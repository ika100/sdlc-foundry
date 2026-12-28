"""#1383: a red-tests helper import that can never resolve is a test error, and a unit does not escalate a test change
`cplat spec test-diff` accepts.

Journey 40 (taskboard40-web, spec 001, unit task:t6): `tests/support/tasks.ts` had `load(path)` run `import(path)` and the
tests called `load("../app/page")`, which resolves against `tests/support/` (→ `tests/app/page`), so the frozen tests could
never pass; the helper reported "module … is missing", a valid-looking red. The build unit then escalated with cause
`decision` to ask whether it may fix the helper, which test-diff accepts without any approval ("no acceptance test changed").

Seams: `cplat component build tests <spec> --red` and `cplat component build reviewed` (`cplat.main`), and
`cplat component ship escalate` (`ship.main`) on the spec-172 fixture (spec 007 `building` with a plan).
"""
from __future__ import annotations

import pytest

import cplat
import ship
from test_160_lint_suppressions import g
from test_172_build_tests import SPEC_ID, commit, proj, run

WEB_TASKS = """  - {id: t1, title: page, files: [app/page.tsx, lib/tasks/api.ts], covers: [AC-007.1, AC-007.2], parallel_safe: true, depends_on: []}"""
HELPER = """import { vi } from "vitest";

export async function load<T = Record<string, unknown>>(path: string): Promise<T> {
  let mod: T | undefined;
  try {
    mod = (await import(/* @vite-ignore */ path)) as T;
  } catch {
    mod = undefined;
  }
  if (!mod) throw new Error(`module ${path} is missing`);
  return mod;
}
"""


def page_test(target: str, extra: str = "") -> str:
    return (f'import {{ expect, it }} from "vitest";\nimport {{ load }} from "./support/tasks";\n{extra}\n'
            f'it("AC-007.1 lists the tasks", async () => {{\n'
            f'  const mod = await load<{{ default: () => Promise<React.ReactElement> }}>("{target}");\n'
            f'  expect(mod.default).toBeDefined();\n}});\n')


def web(tmp_path, target="../app/page", extra=""):
    root = proj(tmp_path, tasks=WEB_TASKS, shape="web-nextjs", files={
        "tests/page.test.tsx": page_test(target, extra), "tests/support/tasks.ts": HELPER,
        "tests/api.test.ts": '// AC-007.2\nimport { list } from "../lib/tasks/api";\nit("AC-007.2 x", () => { list(); });\n',
        "app/layout.tsx": "export default function L() { return null; }\n"})
    for name in ("spec.md", "plan.md"):                      # the fixture's spec says service-python
        p = root / "docs" / "specs" / SPEC_ID / name
        p.write_text(p.read_text().replace("shape: service-python", "shape: web-nextjs"))
    commit(root, "web shape")
    return root


# ---------------- (a) red-tests: an import that can never resolve is a test error ----------------

def test_a_helper_dynamic_import_against_the_wrong_folder_is_a_test_error(tmp_path, capsys):
    root = web(tmp_path)
    rc, out, err = run(capsys, root, "--red")
    assert rc == 0, err
    lines = out.splitlines()
    assert lines[-1].startswith("none: ")                    # web-nextjs: test-fast runs no pytest, as before
    errors = [ln for ln in lines if ": test error — " in ln]
    assert len(errors) == 1
    assert errors[0].startswith("tests/page.test.tsx: test error — import '../app/page'")
    assert "tests/app/page" in errors[0] and "tests/support/tasks.ts" in errors[0]
    assert "'../../app/page'" in errors[0]                    # the path that resolves to the planned app/page.tsx


def test_the_corrected_path_and_a_planned_static_import_are_a_valid_red(tmp_path, capsys):
    root = web(tmp_path, target="../../app/page")             # app/page.tsx does not exist yet, but t1 creates it
    rc, out, _ = run(capsys, root, "--red")
    assert rc == 0 and ": test error" not in out              # also `../lib/tasks/api` (planned) in tests/api.test.ts


def test_a_missing_local_helper_under_the_test_root_is_a_test_error(tmp_path, capsys):
    root = web(tmp_path, target="../../app/page", extra='import { seed } from "./support/seed";')
    rc, out, _ = run(capsys, root, "--red")
    assert "tests/page.test.tsx: test error — import './support/seed' resolves to tests/support/seed" in out


def test_an_unplanned_module_outside_the_tests_stays_a_valid_red(tmp_path, capsys):
    """A module the feature may create (no plan entry, nothing of that name elsewhere) is not judged a test error."""
    root = web(tmp_path, target="../../app/page", extra='import { fmt } from "../lib/format/date";')
    rc, out, _ = run(capsys, root, "--red")
    assert ": test error" not in out


def test_the_review_does_not_freeze_tests_with_an_import_that_can_never_resolve(tmp_path, capsys):
    root = web(tmp_path)
    g("checkout", "-qb", f"feature/{SPEC_ID}", cwd=root)
    (root / "tests" / "page.test.tsx").write_text(page_test("../app/page") + "\n")
    commit(root, f"test(007): acceptance tests for {SPEC_ID}")
    capsys.readouterr()
    rc = cplat.main(["component", "build", "reviewed", SPEC_ID, "--repo", str(root)])
    err = capsys.readouterr().err
    assert rc == 1
    assert "can never resolve" in err and "tests/page.test.tsx: test error — import '../app/page'" in err
    assert g("log", "-1", "--format=%s", cwd=root).strip() == f"test(007): acceptance tests for {SPEC_ID}"   # no review commit


def test_a_python_relative_import_of_a_missing_test_helper_is_a_test_error(tmp_path, capsys):
    root = proj(tmp_path, files={
        "tests/__init__.py": "", "tests/support/__init__.py": "",
        "tests/test_acceptance.py": "# AC-007.1\nfrom .support.alerts import seed\nfrom a import x\n\ndef test_a():\n    assert seed()\n",
        "tests/test_hook.py": "# AC-007.2\nfrom .support import helpers\n\ndef test_h():\n    assert helpers\n",
        "a.py": "x = 1\n"})
    rc, out, _ = run(capsys, root, "--red")
    errors = [ln for ln in out.splitlines() if ": test error — " in ln]
    assert len(errors) == 1                                   # `from .support import helpers` names no module path
    assert errors[0].startswith("tests/test_acceptance.py: test error — import '.support.alerts' resolves to tests/support/alerts")


# ---------------- (b) no escalation for a change test-diff accepts ----------------

PY_TESTS = {
    "tests/test_acceptance.py": "# AC-007.1\nfrom tests.support.helpers import load\n\ndef test_a():\n    assert load('a')\n",
    "tests/test_hook.py": "# AC-007.2\ndef test_h():\n    assert h()\n",
    "tests/support/helpers.py": "def load(name):\n    return __import__('tests.' + name)\n",
    "a.py": "x = 1\n",
}
QUESTION = ("May load() in tests/support/helpers.py be changed to import from the repo root, as a helper-only change "
            "recorded by cplat spec test-diff? (suggested: yes)")
REASON = ("t6 built, but tests/test_acceptance.py cannot pass: load() in tests/support/helpers.py imports from tests/; "
          "fixing needs a change to an approved test helper")


@pytest.fixture()
def frozen(tmp_path):
    root = proj(tmp_path, files={"a.py": "x = 1\n"})
    g("checkout", "-qb", f"feature/{SPEC_ID}", cwd=root)
    for rel, text in PY_TESTS.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text)
    commit(root, f"test(007): acceptance tests for {SPEC_ID}")
    ship.save_state(root, {"spec": SPEC_ID, "phase": "build"})
    return root


def escalate(capsys, root, *args):
    capsys.readouterr()
    rc = ship.main(["--repo", str(root), "escalate", *args])
    out = capsys.readouterr()
    return rc, out.out, out.err


def test_an_escalation_for_a_helper_fix_test_diff_accepts_is_refused(frozen, capsys):
    rc, out, err = escalate(capsys, frozen, REASON, "--cause", "decision", "--question", QUESTION)
    assert rc == 1
    assert "test-diff accepts this change: commit it and go on" in err
    assert "tests/support/helpers.py: no frozen acceptance test" in err
    assert "tests/test_acceptance.py" not in err             # the failing frozen test is not the file to change
    assert not ship.load_state(frozen).get("escalated")


def test_the_helper_fix_in_the_working_tree_is_judged_too(frozen, capsys):
    (frozen / "tests" / "support" / "helpers.py").write_text("import importlib\n\ndef load(name):\n    return importlib.import_module(name)\n")
    rc, _, err = escalate(capsys, frozen, "may this helper change stay? it touches no acceptance test", "--cause", "decision")
    assert rc == 1 and "tests/support/helpers.py: no frozen acceptance test" in err


def test_a_change_test_diff_refuses_still_escalates(frozen, capsys):
    (frozen / "tests" / "test_hook.py").write_text("# AC-007.2\ndef test_h():\n    pass\n")      # drops the assertion
    rc, out, err = escalate(capsys, frozen, "tests/test_hook.py needs a change to a frozen acceptance test", "--cause", "decision",
                            "--question", "May the assertion go? (suggested: no)")
    assert rc == 0, err
    assert ship.load_state(frozen)["escalated"].startswith("tests/test_hook.py needs")


@pytest.mark.parametrize("args", [
    [REASON, "--cause", "environment"],                                       # not about the user's decision
    ["the API contract leaves the sort order open", "--cause", "decision"],   # not about a test change
])
def test_other_escalations_go_ahead(frozen, capsys, args):
    rc, _, err = escalate(capsys, frozen, *args)
    assert rc == 0, err
    assert ship.load_state(frozen)["escalated"] == args[0]
