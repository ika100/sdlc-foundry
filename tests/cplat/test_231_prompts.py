"""Spec 231 acceptance tests, AC-231.8: the planner agent and ADR-011 show the FastAPI-native `errors:` block (a `service-python`
provider), the optional `body.rule` and `code:`, and `shown: fixed` for a web repo that keeps its own messages. The tests read the
structure (fenced yaml, keys, comments) and run the example through plan-check; they pin no prompt sentence."""
import re

import pytest
import yaml
from support_110 import error_lines, plan_text, validate, world
from support_231 import CODES, NATIVE_ERRORS
from test_110_prompts import ADR, FENCE, PLANNER, blocks

AMENDMENT = "## Amendment (spec 231)"
SIX_CODES = {"string_too_long", "string_too_short", "missing", "literal_error", "greater_than_equal", "less_than_equal"}


def _text(path):
    text = path.read_text()
    if path == ADR:
        assert AMENDMENT in text, f"ADR-011 has no `{AMENDMENT}` section"
        text = text[text.index(AMENDMENT):]
    return text


def _errors(path):
    found = blocks(_text(path), "errors")
    assert found, f"{path.name} shows no yaml block with `errors:`"
    return found


def _rules(path):
    found = blocks(_text(path), "rules")
    assert found, f"{path.name} shows no yaml block with `rules:`"
    return found[0]


@pytest.mark.parametrize("path", [PLANNER, ADR], ids=["planner", "adr-011"])
def test_the_errors_example_is_the_fastapi_native_block_ac_231_8(path):  # AC-231.8
    errors = _errors(path)[0] if path == PLANNER else next(e for e in _errors(path) if e.get("body", {}).get("list") == "detail")
    assert errors["status"] == NATIVE_ERRORS["status"]
    assert errors["body"] == NATIVE_ERRORS["body"]
    assert errors["unlisted"]["message"]


@pytest.mark.parametrize("path", [PLANNER, ADR], ids=["planner", "adr-011"])
def test_the_rules_example_states_codes_ac_231_8(path):  # AC-231.8
    rules = _rules(path)
    stated = {r["code"] for r in rules if "code" in r}
    assert stated & SIX_CODES, "no rule states a code from the six"
    assert stated <= SIX_CODES, stated - SIX_CODES


@pytest.mark.parametrize("path", [PLANNER, ADR], ids=["planner", "adr-011"])
def test_a_web_repo_that_keeps_its_own_messages_is_shown_with_shown_fixed_ac_231_8(path):  # AC-231.8
    errors = next((e for e in _errors(path) if "shown" in e), None)
    assert errors is not None, f"{path.name} shows no `errors:` block with `shown:`"
    rules = _rules(path)
    consumers = {c for r in rules for c in r["consumers"]}
    assert errors["shown"] and set(errors["shown"]) <= consumers
    assert "fixed" in errors["shown"].values()


@pytest.mark.parametrize("path", [PLANNER, ADR], ids=["planner", "adr-011"])
def test_body_rule_and_code_are_marked_optional_ac_231_8(path):  # AC-231.8
    text = _text(path)
    lines = text.splitlines()
    assert any(re.search(r"\brule:", ln) and "optional" in ln.lower() for ln in lines), "no `rule:` line marked optional"
    assert any(re.search(r"\bcode:", ln) and "optional" in ln.lower() for ln in lines), "no `code:` line marked optional"


@pytest.mark.parametrize("path", [PLANNER, ADR], ids=["planner", "adr-011"])
def test_the_native_example_passes_plan_check_ac_231_8(tmp_path, path):  # AC-231.8
    errors = next((e for e in _errors(path) if "shown" in e), None)
    assert errors is not None, f"{path.name} shows no `errors:` block with `shown:` to check"
    rules = _rules(path)
    provider = rules[0]["provider"]
    consumers = sorted({c for r in rules for c in r["consumers"]})
    repos = "".join(f"  - {{id: {rid}, shape: {shape}, summary: {rid}, acs: [{ac}], depends_on: [], done: false}}\n"
                    for rid, shape, ac in [(provider, "service-python", "AC-003.1"), (consumers[0], "web-nextjs", "AC-003.2")]
                    + [(c, "web-nextjs", "") for c in consumers[1:]])
    head = plan_text().split("repos:\n")[0] + "repos:\n" + repos + "---\n"
    contract = ("\n## Contract\n\n### Rules\n\n```yaml\n" + yaml.safe_dump({"rules": rules}, sort_keys=False) + "```\n\n### Errors\n\n"
                "```yaml\n" + yaml.safe_dump({"errors": errors}, sort_keys=False) + "```\n\n### Timeouts\n\n3 s\n")
    root = world(tmp_path)
    proc = validate(root, head + contract)
    assert proc.returncode == 0 and not error_lines(proc), proc.stderr


@pytest.mark.parametrize("path", [PLANNER, ADR], ids=["planner", "adr-011"])
def test_the_native_block_is_tied_to_a_service_python_provider_ac_231_8(path):  # AC-231.8
    text = _text(path)
    for match in FENCE.finditer(text):
        try:
            doc = yaml.safe_load(match.group(1))
        except yaml.YAMLError:
            continue
        if isinstance(doc, dict) and doc.get("errors", {}).get("body", {}).get("list") == "detail":
            window = "\n".join(text[:match.end()].splitlines()[-12:])             # the lines before the fence, and the fence
            assert "service-python" in window, "the native block is not tied to a `service-python` provider"
            return
    pytest.fail(f"{path.name} shows no native `errors:` block")


def test_the_adr_amendment_lists_the_codes_of_the_six_kinds_ac_231_8():  # AC-231.8
    text = _text(ADR)
    for code in SIX_CODES:
        assert code in text, code
    assert set(CODES.values()) <= SIX_CODES
    assert len(FENCE.findall(text)) >= 2
