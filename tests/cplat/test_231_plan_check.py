"""Spec 231 acceptance tests, plan side: AC-231.1 (the errors block: `body.rule` optional, a rule `code:`), AC-231.5 (the #985
refusal respects `shown: fixed`, `shown` is validated) and the slice part of AC-231.6 (`plan.py contract` writes codes and the
repo's mode). Plans are built by support_110 / support_231."""
import copy
import json

import pytest
from support_110 import (ERRORS, RULES, contract_cmd, contract_text, error_lines, has_error, plan_file, plan_text, validate,
                         world)
from support_231 import CODED_RULES, NATIVE_ERRORS, native
from test_985_shown_message import A8_J26, RULES_LINE_J26, _spec, _with_prose


@pytest.fixture()
def root(tmp_path):
    return world(tmp_path)


SHOWN = {"todo-web": "fixed"}


def _plan(rules=RULES, errors=ERRORS):
    return plan_text(contract_text(rules, errors))


# ---------------- AC-231.1: the error contract, framework-native ----------------

def test_the_native_block_without_body_rule_passes_ac_231_1(root):  # AC-231.1
    proc = validate(root, _plan(RULES, native(rule=False)))
    assert proc.returncode == 0 and not error_lines(proc), proc.stderr


def test_the_native_block_with_rule_and_codes_passes_ac_231_1(root):  # AC-231.1
    proc = validate(root, _plan(CODED_RULES, native()))
    assert proc.returncode == 0 and not error_lines(proc), proc.stderr
    refused = validate(root, _plan(CODED_RULES, native(rule=False)))                 # the same codes without `body.rule`
    assert refused.returncode == 1 and has_error(refused, "rule title-max: `code:` needs `body.rule`"), refused.stderr


def test_a_numeric_code_passes_ac_231_1(root):  # AC-231.1
    rules = [{**r, "code": 1000 + i} for i, r in enumerate(RULES)]
    proc = validate(root, _plan(rules, native()))
    assert proc.returncode == 0 and not error_lines(proc), proc.stderr
    assert validate(root, _plan(RULES, native(rule=False))).returncode == 0          # and `body.rule` may be left out


def test_a_code_while_the_block_has_no_body_rule_is_refused_naming_the_rule_ac_231_1(root):  # AC-231.1
    rules = copy.deepcopy(RULES)
    rules[0]["code"] = "string_too_long"
    proc = validate(root, _plan(rules, native(rule=False)))
    assert proc.returncode == 1, proc.stderr
    assert has_error(proc, "rule title-max: `code:` needs `body.rule` in `### Errors`"), proc.stderr
    assert not has_error(proc, "rule title-required: `code:`") and not has_error(proc, "rule status-values: `code:`")


@pytest.mark.parametrize("code", ["", "   ", 1.5, True, ["a"], {"a": 1}])
def test_a_code_that_is_not_a_text_or_a_whole_number_is_refused_ac_231_1(root, code):  # AC-231.1
    rules = copy.deepcopy(RULES)
    rules[0]["code"] = code
    proc = validate(root, _plan(rules, native()))
    assert proc.returncode == 1 and has_error(proc, "rule title-max: code must be a non-empty string or a whole number"), proc.stderr


@pytest.mark.parametrize("rule_key", ["", None, 3, ["type"]])
def test_a_body_rule_that_is_not_a_non_empty_text_is_refused_ac_231_1(root, rule_key):  # AC-231.1
    errors = native()
    errors["body"]["rule"] = rule_key
    proc = validate(root, _plan(RULES, errors))
    assert proc.returncode == 1 and has_error(proc, "### Errors: `body.rule` must be a non-empty string"), proc.stderr


@pytest.mark.parametrize("path, message", [
    (("body", "field"), "### Errors: `body.field` is missing"),
    (("body", "message"), "### Errors: `body.message` is missing"),
    (("unlisted", "message"), "### Errors: `unlisted.message` is missing"),
])
def test_field_message_and_unlisted_message_stay_required_ac_231_1(root, path, message):  # AC-231.1
    errors = native(rule=False)
    node = errors
    for key in path[:-1]:
        node = node[key]
    node.pop(path[-1])
    proc = validate(root, _plan(RULES, errors))
    assert proc.returncode == 1 and has_error(proc, message), proc.stderr
    assert not has_error(proc, "`body.rule` is missing"), proc.stderr             # `body.rule` is optional: never the finding


@pytest.mark.parametrize("status", [399, 600, 99, 200])
def test_a_status_outside_400_to_599_is_refused_ac_231_1(root, status):  # AC-231.1
    proc = validate(root, _plan(RULES, {**native(rule=False), "status": status}))
    assert proc.returncode == 1 and has_error(proc, "### Errors: status must be a code 400-599"), proc.stderr
    assert not has_error(proc, "`body.rule` is missing"), proc.stderr


@pytest.mark.parametrize("status", [400, 599])
def test_the_ends_of_the_status_range_pass_ac_231_1(root, status):  # AC-231.1
    proc = validate(root, _plan(RULES, {**native(rule=False), "status": status}))
    assert proc.returncode == 0, proc.stderr


def test_a_rule_without_a_status_is_still_refused_naming_it_ac_231_1(root):  # AC-231.1
    no_status = {k: v for k, v in native(rule=False).items() if k != "status"}
    proc = validate(root, _plan(RULES, no_status))
    assert proc.returncode == 1, proc.stderr
    for rule in RULES:
        assert has_error(proc, f"rule {rule['id']}: no status code for a violation"), proc.stderr
    own = [{**r, "status": 422} for r in RULES[:2]] + [RULES[2]]
    assert has_error(validate(root, _plan(own, no_status)), "rule status-values: no status code for a violation")
    every = [{**r, "status": 422} for r in RULES]                                    # a status on every rule, no `body.rule`
    assert validate(root, _plan(every, no_status)).returncode == 0


def test_a_block_without_yaml_is_refused_and_names_the_optional_rule_ac_231_1(root):  # AC-231.1
    proc = validate(root, plan_text(contract_text(errors_part="problem+json\n")))
    assert proc.returncode == 1, proc.stderr
    [line] = [ln for ln in error_lines(proc) if "### Errors has no yaml block with `errors:`" in ln]
    assert "rule optional" in line and "(spec 110)" in line


# ---------------- AC-231.5: #985 respects `shown: fixed`; `shown` is validated ----------------

def test_fixed_messages_are_refused_without_shown_fixed_naming_repo_clause_and_both_ways_out_ac_231_5(root):  # AC-231.5
    _spec(root, A8_J26)
    proc = validate(root, _plan(CODED_RULES, native()))
    assert proc.returncode == 1, proc.stderr
    [line] = [ln for ln in error_lines(proc) if "(#985)" in ln]
    assert "repo todo-web: assumption A8 of docs/specs/003-todos/spec.md" in line
    assert "The board checks the title before sending" in line
    assert "show the provider's `msg` at the field" in line and "or change the contract" in line
    assert "shown: {todo-web: fixed}" in line and "AC-110.7" in line and "AC-231.4" in line


def test_the_same_clause_passes_when_the_plan_states_shown_fixed_ac_231_5(root):  # AC-231.5
    _spec(root, A8_J26)
    proc = validate(root, _plan(CODED_RULES, native({"todo-web": "fixed"})))
    assert proc.returncode == 0 and not error_lines(proc), proc.stderr


def test_the_contract_line_that_hides_the_detail_passes_with_shown_fixed_ac_231_5(root):  # AC-231.5
    proc = validate(root, _with_prose("Rules", RULES_LINE_J26))
    assert proc.returncode == 1 and any("(#985)" in ln for ln in error_lines(proc))
    fixed = plan_text(contract_text(RULES, native({"todo-web": "fixed"})))
    text = fixed.replace("\n### Timeouts", "\n" + RULES_LINE_J26 + "\n### Timeouts", 1)
    proc = validate(root, text)
    assert proc.returncode == 0 and not error_lines(proc), proc.stderr


def test_shown_provider_does_not_excuse_the_clause_ac_231_5(root):  # AC-231.5
    _spec(root, A8_J26)
    proc = validate(root, _plan(CODED_RULES, native({"todo-web": "provider"})))
    assert proc.returncode == 1 and any("(#985)" in ln for ln in error_lines(proc)), proc.stderr
    assert any("shown: {todo-web: fixed}" in ln for ln in error_lines(proc)), proc.stderr     # and the refusal names the way out


def test_shown_values_and_repos_are_validated_ac_231_5(root):  # AC-231.5
    assert has_error(validate(root, _plan(RULES, native({"todo-web": "fixd"}))),
                     "### Errors: shown for todo-web: 'fixd' must be provider or fixed")
    assert has_error(validate(root, _plan(RULES, native("fixed"))), "### Errors: `shown` must map repo ids to provider or fixed")
    assert has_error(validate(root, _plan(RULES, native({"todo-x": "fixed"}))),
                     "### Errors: shown names 'todo-x', which is not a repo of this plan")
    assert has_error(validate(root, _plan(RULES, native({"todo-api": "fixed"}))),
                     "### Errors: shown names 'todo-api', which consumes no rule")
    assert validate(root, _plan(RULES, native({"todo-web": "provider"}))).returncode == 0


# ---------------- AC-231.6: the slice carries the codes and the repo's mode ----------------

def _slice(root, repo):
    proc = contract_cmd(root, str(plan_file(root)), repo)
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout)


def test_the_slice_of_the_named_repo_carries_codes_and_its_mode_ac_231_6(root):  # AC-231.6
    plan_file(root).write_text(_plan(CODED_RULES, native({"todo-web": "fixed"})))
    doc = _slice(root, "todo-web")
    assert doc["errors"] == {**NATIVE_ERRORS, "shown": "fixed"}                  # the mapping is replaced by this repo's mode
    assert {r["id"]: r["code"] for r in doc["rules"]} == {r["id"]: r["code"] for r in CODED_RULES}


def test_the_slice_of_a_repo_the_plan_does_not_name_has_no_mode_ac_231_6(root):  # AC-231.6
    plan_file(root).write_text(_plan(CODED_RULES, native({"todo-web": "fixed"})))
    doc = _slice(root, "todo-api")
    assert doc["errors"] == NATIVE_ERRORS and "shown" not in doc["errors"]
    assert {r["id"]: r["code"] for r in doc["rules"]} == {r["id"]: r["code"] for r in CODED_RULES}


def test_a_plan_with_neither_codes_nor_shown_gives_the_old_slice_ac_231_6(root):  # AC-231.6
    plan_file(root).write_text(_plan(RULES, ERRORS))
    doc = _slice(root, "todo-web")
    assert doc["errors"] == ERRORS and all("code" not in r for r in doc["rules"])
    plan_file(root).write_text(_plan(RULES, {**ERRORS, "shown": SHOWN}))             # the same plan stating a mode for the web repo
    assert _slice(root, "todo-web")["errors"] == {**ERRORS, "shown": "fixed"}
    assert "shown" not in _slice(root, "todo-api")["errors"]
