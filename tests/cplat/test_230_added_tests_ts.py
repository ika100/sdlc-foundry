"""Spec 230 acceptance tests: `testdiff_added.judge` accepts whole tests added to a frozen TypeScript/JavaScript file (AC-230.7).

Seam: `testdiff_added.judge(old, new, name, active)` on file contents, as in test_230_added_tests.py.
"""
import pytest

import testdiff_added

ACTIVE = {"AC-007.1", "AC-007.2"}
NAME = "e2e/smoke.spec.ts"

OLD = """import { test, expect } from '@playwright/test';

// AC-007.1
test('home loads @smoke', async ({ page }) => {
  await page.goto('/');
  await expect(page).toHaveTitle(/Home/);
});
"""
NEW_TEST = """
// AC-007.2
test('saves a note @smoke @writes', async ({ page }) => {
  await page.goto('/notes');
  await expect(page.getByText('saved (ok)')).toBeVisible();
});
"""

DESCRIBE_OLD = """import { test, expect } from '@playwright/test';

test.describe('notes', () => {
  // AC-007.1
  test('lists', async ({ page }) => {
    await page.goto('/notes');
  });
});
"""


def judge(old, new, name=NAME, active=ACTIVE):
    return testdiff_added.judge(old, new, name, active)


def test_one_added_smoke_test_passes_ac_230_7():  # AC-230.7
    assert judge(OLD, OLD + NEW_TEST) == "added tests only: saves a note @smoke @writes"


@pytest.mark.parametrize("name", ["a.ts", "a.tsx", "a.js", "a.jsx", "a.mts", "a.mjs"])
def test_every_listed_extension_passes_ac_230_7(name):  # AC-230.7
    assert judge(OLD, OLD + NEW_TEST, name).startswith("added tests only: ")


def test_an_import_line_and_an_it_call_pass_ac_230_7():  # AC-230.7
    new = OLD.replace("\n// AC-007.1", "import { helper } from './helper';\n\n// AC-007.1", 1) + NEW_TEST.replace("test(", "it(")
    assert judge(OLD, new) == "added tests only: saves a note @smoke @writes"


def test_a_test_inside_an_existing_describe_passes_ac_230_7():  # AC-230.7
    added = "\n  // AC-007.2\n  test('adds', async ({ page }) => {\n    await page.goto('/notes/new');\n  });\n"
    new = DESCRIBE_OLD.replace("  });\n});\n", "  });\n" + added + "});\n")
    assert judge(DESCRIBE_OLD, new) == "added tests only: adds"


def test_a_test_before_an_identical_closing_line_passes_ac_230_7():  # AC-230.7
    new = OLD.replace("\n// AC-007.1", NEW_TEST.lstrip("\n") + "\n// AC-007.1", 1)
    assert judge(OLD, new) == "added tests only: saves a note @smoke @writes"


def _bad(text):
    return OLD + text


@pytest.mark.parametrize("new", [
    _bad(NEW_TEST.replace("test(", "test.skip(")),
    _bad(NEW_TEST.replace("test(", "test.only(")),
    _bad(NEW_TEST.replace("test(", "test.fixme(")),
    _bad(NEW_TEST.replace("test(", "test.fail(")),
    _bad(NEW_TEST.replace("test(", "it.todo(")),
    _bad(NEW_TEST.replace("await page.goto", "test.skip(); await page.goto")),
    _bad(NEW_TEST.replace("await page.goto", "test.fixme(true); await page.goto")),
    _bad(NEW_TEST.replace("test(", "xit(")),
], ids=["skip", "only", "fixme", "fail", "todo", "skip-in-body", "fixme-in-body", "xit"])
def test_a_skip_only_fixme_todo_or_fail_is_refused_ac_230_7(new):  # AC-230.7
    assert judge(OLD, new) is None


@pytest.mark.parametrize("text", [
    "\ntest.beforeEach(async ({ page }) => {\n  await page.goto('/');\n});\n",
    "\nbeforeEach(() => {\n  reset();\n});\n",
    "\nafterAll(() => {\n  reset();\n});\n",
])
def test_a_hook_is_refused_ac_230_7(text):  # AC-230.7
    assert judge(OLD, _bad(text)) is None


@pytest.mark.parametrize("text", [
    "\nconst x = 1;\n",
    "\nprocess.env.MODE = 'x';\n",
    "\ntest.use({ locale: 'de' });\n",
    "\ntest.describe('new', () => {\n  // AC-007.2\n  test('inner', () => {});\n});\n",
    "\n// AC-007.2\ntest('half', async () => {\n",
    "\n// AC-007.2\ntest('no title ' + x, () => {});\n",
])
def test_another_statement_or_an_unreadable_addition_is_refused_ac_230_7(text):  # AC-230.7
    assert judge(OLD, _bad(text)) is None


def test_a_test_inside_an_existing_test_is_refused_ac_230_7():  # AC-230.7
    new = OLD.replace("  await page.goto('/');\n", "  await page.goto('/');\n  test('inner', () => {});  // AC-007.2\n")
    assert judge(OLD, new) is None


def test_a_test_naming_no_active_criterion_is_refused_ac_230_7():  # AC-230.7
    assert judge(OLD, _bad(NEW_TEST.replace("AC-007.2", "AC-999.1"))) is None
    assert judge(OLD, _bad(NEW_TEST.replace("// AC-007.2\n", ""))) is None


def test_a_name_already_in_the_file_is_refused_ac_230_7():  # AC-230.7
    assert judge(OLD, _bad(NEW_TEST.replace("saves a note @smoke @writes", "home loads @smoke"))) is None
    assert judge(OLD, _bad(NEW_TEST + NEW_TEST)) is None


def test_a_changed_or_removed_frozen_line_is_refused_ac_230_7():  # AC-230.7
    assert judge(OLD, (OLD + NEW_TEST).replace("toHaveTitle(/Home/)", "toHaveTitle(/Other/)")) is None
    assert judge(OLD, NEW_TEST) is None


def test_brackets_in_strings_regexes_templates_and_comments_do_not_pass_a_broken_block_ac_230_7():  # AC-230.7
    broken = "\n// AC-007.2 } ) {\ntest('x', () => {\n  const s = '})';\n  const r = /\\)\\}/;\n  const t = `${'}'}`;\n"
    assert judge(OLD, _bad(broken)) is None
    assert judge(OLD, _bad("\n// AC-007.2\ntest('x', () => { const s = '})'; });\n}); // }\n")) is None


def test_brackets_in_strings_inside_an_added_test_are_fine_ac_230_7():  # AC-230.7
    ok = "\n// AC-007.2\ntest('x', () => {\n  const s = '})';\n  const r = /\\)\\}/;\n  const t = `${'}'}`; // }\n});\n"
    assert judge(OLD, _bad(ok)) == "added tests only: x"


def test_a_directive_comment_is_refused_ac_230_7():  # AC-230.7
    assert judge(OLD, _bad("\n// @ts-nocheck\n")) is None
    assert judge(OLD, _bad("\n/* eslint-disable */\n")) is None


def test_other_languages_keep_the_refusal_ac_230_7():  # AC-230.7
    assert judge(OLD, OLD + NEW_TEST, "a_test.go") is None
    assert judge(OLD, OLD + NEW_TEST, "A.java") is None
