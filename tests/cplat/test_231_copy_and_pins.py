"""Spec 231 acceptance tests, AC-231.6 (the copy written by `cplat spec new --from-plan` carries the codes and the repo's `shown`
mode; the system repo pin check fails a pinned copy whose code or mode differs from the plan) and the pin side of AC-231.7 (a copy
written before this spec still matches a plan that states neither)."""
import json

import pytest
from support_110 import commit_all, copy_doc, plan_file, plan_text, contract_text, world
from support_231 import CODED_RULES, CODES, native
from test_110_pins import PINNED_API, PINNED_WEB, NEW, Fake, errors, gitops, pin, rule_of, run  # noqa: F401

import spec

SHOWN = {"todo-web": "fixed"}


def _plan(rules=CODED_RULES, shown=SHOWN):
    return plan_text(contract_text(rules, native(shown)))


# ---------------- AC-231.6: the copy ----------------

@pytest.fixture()
def product(tmp_path):
    root = world(tmp_path, _plan())
    commit_all(root)
    return root


def _write(repo, plan, repo_id, capsys):
    repo.mkdir()
    capsys.readouterr()
    assert spec.main(["--repo", str(repo), "new", "--no-shape", "--from-plan", str(plan), repo_id]) == 0
    return json.loads((repo / "contract" / "003-todos.json").read_text())


def test_the_web_copy_carries_the_codes_and_the_shown_mode_ac_231_6(tmp_path, product, capsys):  # AC-231.6
    doc = _write(tmp_path / "todo-web", plan_file(product), "todo-web", capsys)
    assert doc["errors"]["shown"] == "fixed"
    assert {r["id"]: r["code"] for r in doc["rules"]} == CODES


def test_a_repo_the_plan_does_not_name_gets_codes_but_no_mode_ac_231_6(tmp_path, product, capsys):  # AC-231.6
    doc = _write(tmp_path / "todo-api", plan_file(product), "todo-api", capsys)
    assert "shown" not in doc["errors"]
    assert {r["id"]: r["code"] for r in doc["rules"]} == CODES


def test_the_spec_lists_the_codes_in_its_contract_rules_ac_231_6(tmp_path, product, capsys):  # AC-231.6
    web = tmp_path / "todo-web"
    web_doc = _write(web, plan_file(product), "todo-web", capsys)
    api = tmp_path / "todo-api"
    api_doc = _write(api, plan_file(product), "todo-api", capsys)
    assert web_doc["errors"]["shown"] == "fixed" and "shown" not in api_doc["errors"]       # the mode lives in the JSON copy

    def part(repo):
        (spec_dir,) = (repo / "docs" / "specs").iterdir()
        ctx = spec.sections(spec.read(spec_dir).body)["system context"]
        return ctx[ctx.index("### Contract rules"):]

    for code in CODES.values():
        assert code in part(web) and code in part(api)


# ---------------- AC-231.6: the pin check ----------------

def _plan_in_gitops(gitops, **kw):
    plan_file(gitops).write_text(_plan(**kw))
    commit_all(gitops, "plan with codes")


def _doc(repo, role, *, shown=None, codes=None):
    rules = [{**r, "code": (codes or CODES)[r["id"]]} for r in CODED_RULES]
    doc = copy_doc(repo, role, rules=rules, errors=native())
    if shown is not None:
        doc["errors"]["shown"] = shown
    return doc


def test_a_pinned_copy_with_the_plans_codes_and_mode_passes_ac_231_6(gitops):  # AC-231.6
    _plan_in_gitops(gitops)
    pin(gitops, "todo-web")
    with Fake() as fake:
        fake.serve("acme/todo-web", NEW, _doc("todo-web", "consumer", shown="fixed"))
        proc = run(gitops, fake)
        assert proc.returncode == 0 and not errors(proc), proc.lines
        fake.serve("acme/todo-web", NEW, _doc("todo-web", "consumer", shown="fixed", codes={**CODES, "title-max": "x"}))
        other = run(gitops, fake)                                                  # the same copy with another code
    assert other.returncode == 1 and any("rule title-max" in ln and "code=" in ln for ln in errors(other)), other.lines


def test_a_pinned_code_that_differs_fails_naming_service_rule_and_both_values_ac_231_6(gitops):  # AC-231.6
    _plan_in_gitops(gitops)
    pin(gitops, "todo-api")
    with Fake() as fake:
        fake.serve("acme/todo-api", NEW, _doc("todo-api", "provider", codes={**CODES, "title-max": "string_max"}))
        proc = run(gitops, fake)
    assert proc.returncode == 1
    assert errors(proc) == [f"ERROR: todo-api: plan 003-todos rule title-max: plan code=string_too_long, "
                            f"pinned {PINNED_API} code=string_max"], proc.lines


def test_a_pinned_mode_that_differs_fails_naming_service_errors_and_both_values_ac_231_6(gitops):  # AC-231.6
    _plan_in_gitops(gitops)
    pin(gitops, "todo-web")
    with Fake() as fake:
        fake.serve("acme/todo-web", NEW, _doc("todo-web", "consumer"))             # the copy still says provider
        proc = run(gitops, fake)
    assert proc.returncode == 1
    assert errors(proc) == [f"ERROR: todo-web: plan 003-todos rule errors: plan errors.shown=fixed, "
                            f"pinned {PINNED_WEB} errors.shown=provider"], proc.lines


def test_the_reverse_mode_difference_fails_too_ac_231_6(gitops):  # AC-231.6
    _plan_in_gitops(gitops, shown=None)
    pin(gitops, "todo-web")
    with Fake() as fake:
        fake.serve("acme/todo-web", NEW, _doc("todo-web", "consumer", shown="fixed"))
        proc = run(gitops, fake)
    assert proc.returncode == 1
    assert errors(proc) == [f"ERROR: todo-web: plan 003-todos rule errors: plan errors.shown=provider, "
                            f"pinned {PINNED_WEB} errors.shown=fixed"], proc.lines


# ---------------- AC-231.7: an old copy against a plan that states neither ----------------

def test_an_old_copy_matches_a_plan_without_codes_and_mode_ac_231_7(gitops):  # AC-231.7
    pin(gitops, "todo-api")
    with Fake() as fake:
        fake.serve("acme/todo-api", NEW, copy_doc("todo-api", "provider"))
        proc = run(gitops, fake)
        assert proc.returncode == 0 and not errors(proc), proc.lines
        coded = copy_doc("todo-api", "provider")
        rule_of(coded, "title-max")["code"] = "string_too_long"
        fake.serve("acme/todo-api", NEW, coded)
        other = run(gitops, fake)                                                  # a code the plan does not state
    assert other.returncode == 1 and any("rule title-max" in ln and "code=string_too_long" in ln for ln in errors(other)), other.lines


def test_a_stated_default_mode_equals_no_mode_ac_231_7(gitops):  # AC-231.7
    pin(gitops, "todo-web")
    doc = copy_doc("todo-web", "consumer")
    doc["errors"]["shown"] = "provider"
    with Fake() as fake:
        fake.serve("acme/todo-web", NEW, doc)
        proc = run(gitops, fake)
        assert proc.returncode == 0 and not errors(proc), proc.lines
        doc["errors"]["shown"] = "fixed"
        fake.serve("acme/todo-web", NEW, doc)
        fixed = run(gitops, fake)                                                  # but `fixed` differs from the plan's default
    assert errors(fixed) == [f"ERROR: todo-web: plan 003-todos rule errors: plan errors.shown=provider, "
                             f"pinned {PINNED_WEB} errors.shown=fixed"], fixed.lines


def test_an_old_copy_still_fails_on_a_changed_value_ac_231_7(gitops):  # AC-231.7
    pin(gitops, "todo-api")
    doc = copy_doc("todo-api", "provider")
    rule_of(doc, "title-max")["value"] = 120
    doc["errors"]["shown"] = "fixed"                                               # and a mode the plan does not state
    with Fake() as fake:
        fake.serve("acme/todo-api", NEW, doc)
        proc = run(gitops, fake)
    assert sorted(errors(proc)) == sorted([
        f"ERROR: todo-api: plan 003-todos rule errors: plan errors.shown=provider, pinned {PINNED_API} errors.shown=fixed",
        f"ERROR: todo-api: plan 003-todos rule title-max: plan value=200, pinned {PINNED_API} value=120"]), proc.lines
