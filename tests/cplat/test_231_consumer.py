"""Spec 231 acceptance tests, consumer side (web-nextjs engine, lib/contract/engine.ts): AC-231.4 (`shown: provider|fixed`, the
code under the rule key, the native shape) and AC-231.7 (a copy written before this spec behaves as before). The engine runs
under node through fixtures/contract_runner_231.mjs (the fake form of the runner reads any error shape)."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest
from support_110 import ROOT, copy_doc, write_copy
from support_231 import CODED_RULES, native

ENGINE = ROOT / "templates" / "web-nextjs" / "lib" / "contract" / "engine.ts"
RUNNER = Path(__file__).parent / "fixtures" / "contract_runner_231.mjs"
P = "003-todos"
RESPONSE_RULES = (("title-max", "title"), ("title-required", "title"), ("status-values", "status"))
UNLISTED = "Something went wrong. Please try again."


def run_engine(tmp_path, root, **options):
    """{case name: {"result": null | message, "fed": [responses]}} of every case under `root/contract`."""
    assert ENGINE.is_file(), "missing template file: templates/web-nextjs/lib/contract/engine.ts"
    work = tmp_path / "engine"
    work.mkdir(exist_ok=True)
    (work / "package.json").write_text('{"type": "module"}')
    shutil.copy(ENGINE, work / "engine.ts")
    proc = subprocess.run(["node", "--no-warnings", str(RUNNER), str(work / "engine.ts"), str(root), json.dumps(options)],
                          capture_output=True, text=True, timeout=60)
    assert proc.returncode == 0, proc.stderr
    return {r["name"]: r for r in json.loads(proc.stdout)}


def _consumer(tmp_path, errors, rules=None):
    root = tmp_path / "todo-web"
    root.mkdir()
    write_copy(root, copy_doc("todo-web", "consumer", rules=rules, errors=errors))
    return root


def _failed(results):
    return {n: r["result"] for n, r in results.items() if r["result"]}


def _code_is_fed(results):
    """The response case of each rule is fed the native item with the rule's code under `type`."""
    for rule in CODED_RULES:
        [fed] = results[f"{P}:{rule['id']}:response"]["fed"]
        assert fed["body"]["detail"][0]["type"] == rule["code"], (rule["id"], fed)


FIXED = {**native(), "shown": "fixed"}        # the copy of a repo that keeps its own messages
PROVIDER = {**native(), "shown": "provider"}
EXPECTED_FIXED = r"expected a non-empty message \(shown: fixed\) at {field}, got "
EXPECTED_PROVIDER = r'expected (message )?"{rule} violated \(contract check\)" at {field}, got '


# ---------------- AC-231.4 ----------------

def test_with_shown_fixed_any_non_empty_message_at_the_field_passes_ac_231_4(tmp_path):  # AC-231.4
    root = _consumer(tmp_path, FIXED, CODED_RULES)
    results = run_engine(tmp_path, root, fixedText="Enter a title of up to 200 characters")
    assert _failed(results) == {}
    assert {f"{P}:{rule}:response" for rule, _ in RESPONSE_RULES} <= set(results)


@pytest.mark.parametrize("placement", ["form", "other", "none"])
def test_with_shown_fixed_a_message_not_at_the_field_fails_naming_the_rule_ac_231_4(tmp_path, placement):  # AC-231.4
    root = _consumer(tmp_path, FIXED, CODED_RULES)
    results = run_engine(tmp_path, root, placement=placement)
    for rule, field in RESPONSE_RULES:
        message = results[f"{P}:{rule}:response"]["result"] or ""
        assert re.match(rf"contract {P} rule {rule} field {field}: response 422: " + EXPECTED_FIXED.format(field=field), message), message


@pytest.mark.parametrize("text", ["", "   "])
def test_with_shown_fixed_an_empty_message_at_the_field_fails_ac_231_4(tmp_path, text):  # AC-231.4
    root = _consumer(tmp_path, FIXED, CODED_RULES)
    results = run_engine(tmp_path, root, fixedText=text)
    for rule, field in RESPONSE_RULES:
        assert f"rule {rule} field {field}: response 422" in (results[f"{P}:{rule}:response"]["result"] or "")
    assert _failed(run_engine(tmp_path, root, fixedText="Own text")) == {}               # a non-empty text passes


def test_with_shown_provider_the_message_at_the_field_passes_ac_231_4(tmp_path):  # AC-231.4
    for name, errors in (("stated", PROVIDER), ("default", native())):
        sub = tmp_path / name
        sub.mkdir()
        root = _consumer(sub, errors, CODED_RULES)
        results = run_engine(sub, root)
        assert _failed(results) == {}, name
        _code_is_fed(results)


@pytest.mark.parametrize("name, errors", [("stated", PROVIDER), ("default", native())])
def test_with_shown_provider_another_text_at_the_field_fails_ac_231_4(tmp_path, name, errors):  # AC-231.4
    root = _consumer(tmp_path, errors, CODED_RULES)
    results = run_engine(tmp_path, root, fixedText="Enter a title")
    for rule, field in RESPONSE_RULES:
        message = results[f"{P}:{rule}:response"]["result"] or ""
        assert re.match(rf"contract {P} rule {rule} field {field}: response 422: " + EXPECTED_PROVIDER.format(rule=rule, field=field),
                        message), message
    _code_is_fed(results)


@pytest.mark.parametrize("placement", ["form", "other", "none"])
def test_with_shown_provider_a_message_not_at_the_field_fails_ac_231_4(tmp_path, placement):  # AC-231.4
    root = _consumer(tmp_path, native(), CODED_RULES)
    results = run_engine(tmp_path, root, placement=placement)
    for rule, field in RESPONSE_RULES:
        assert f"rule {rule} field {field}: response 422" in (results[f"{P}:{rule}:response"]["result"] or "")
    _code_is_fed(results)


def test_an_unlisted_status_still_shows_the_unlisted_message_at_form_level_in_both_modes_ac_231_4(tmp_path):  # AC-231.4
    for mode, errors in (("fixed", FIXED), ("provider", PROVIDER)):
        sub = tmp_path / mode
        sub.mkdir()
        root = _consumer(sub, errors, CODED_RULES)
        ok = run_engine(sub, root, fixedText="Own text")
        for endpoint in ("POST /todos", "PATCH /todos/{id}"):
            assert ok[f"{P}:{endpoint}:unlisted"]["result"] is None, mode
        if mode == "fixed":
            assert _failed(ok) == {}                                  # the whole run passes with the form's own text at the fields
        bad = run_engine(sub, root, fixedText="Own text", unlisted="Oops")
        for endpoint in ("POST /todos", "PATCH /todos/{id}"):
            message = bad[f"{P}:{endpoint}:unlisted"]["result"] or ""
            assert message.startswith(f"contract {P} {endpoint}: unlisted response 500: expected form message "
                                      f'"{UNLISTED}", got '), message
        leaking = run_engine(sub, root, fixedText="Own text", unlistedAtField=True)       # right form text, but also a field message
        for endpoint in ("POST /todos", "PATCH /todos/{id}"):
            assert f"{endpoint}: unlisted response 500" in (leaking[f"{P}:{endpoint}:unlisted"]["result"] or ""), mode


def test_the_engine_feeds_the_native_shape_with_the_code_under_the_rule_key_ac_231_4(tmp_path):  # AC-231.4
    root = _consumer(tmp_path, native(), CODED_RULES)
    results = run_engine(tmp_path, root)
    for rule in CODED_RULES:
        [fed] = results[f"{P}:{rule['id']}:response"]["fed"]
        assert fed["status"] == 422
        assert fed["body"] == {"detail": [{"loc": rule["field"], "type": rule["code"],
                                           "msg": f"{rule['id']} violated (contract check)"}]}


def test_a_numeric_code_is_fed_as_a_number_ac_231_4(tmp_path):  # AC-231.4
    rules = [{**r, "code": 1000 + i} for i, r in enumerate(CODED_RULES)]
    root = _consumer(tmp_path, native(), rules)
    [fed] = run_engine(tmp_path, root)[f"{P}:title-max:response"]["fed"]
    assert fed["body"]["detail"][0]["type"] == 1000


def test_without_body_rule_the_item_has_no_rule_entry_ac_231_4(tmp_path):  # AC-231.4
    root = _consumer(tmp_path, native(rule=False), CODED_RULES[:1])
    results = run_engine(tmp_path, root)
    [fed] = results[f"{P}:title-max:response"]["fed"]
    assert fed["body"] == {"detail": [{"loc": "title", "msg": "title-max violated (contract check)"}]}
    assert results[f"{P}:title-max:response"]["result"] is None


def test_a_rule_status_is_the_status_fed_ac_231_4(tmp_path):  # AC-231.4
    doc = copy_doc("todo-web", "consumer", rules=CODED_RULES, errors=native())
    doc["rules"][0]["status"] = 400
    root = tmp_path / "todo-web"
    root.mkdir()
    write_copy(root, doc)
    results = run_engine(tmp_path, root)
    [fed] = results[f"{P}:{doc['rules'][0]['id']}:response"]["fed"]
    assert fed["status"] == 400
    assert fed["body"]["detail"][0]["type"] == doc["rules"][0]["code"]


# ---------------- AC-231.7: an old copy (body.rule set, no codes, no shown) ----------------

OLD_ERRORS = {"status": 422, "body": {"list": "errors", "field": "field", "rule": "rule", "message": "message"},
              "unlisted": {"message": UNLISTED}}


def test_an_old_copy_feeds_the_rule_id_and_passes_ac_231_7(tmp_path):  # AC-231.7
    root = _consumer(tmp_path, OLD_ERRORS)
    results = run_engine(tmp_path, root)
    assert _failed(results) == {}
    [fed] = results[f"{P}:title-max:response"]["fed"]
    assert fed["body"] == {"errors": [{"field": "title", "rule": "title-max", "message": "title-max violated (contract check)"}]}
    sub = tmp_path / "coded"
    sub.mkdir()
    coded = run_engine(sub, _consumer(sub, OLD_ERRORS, CODED_RULES))                  # the same block, rules that state a code
    [fed] = coded[f"{P}:title-max:response"]["fed"]
    assert fed["body"]["errors"][0]["rule"] == "string_too_long" and _failed(coded) == {}


def test_an_old_copy_fails_on_the_same_cases_as_before_ac_231_7(tmp_path):  # AC-231.7
    root = _consumer(tmp_path, OLD_ERRORS)
    for options in ({"placement": "form"}, {"fixedText": "Own text"}):                # a message not at the field / another text
        results = run_engine(tmp_path, root, **options)
        for rule, field in RESPONSE_RULES:
            message = results[f"{P}:{rule}:response"]["result"] or ""
            assert re.match(rf"contract {P} rule {rule} field {field}: response 422: "
                            + EXPECTED_PROVIDER.format(rule=rule, field=field), message), message
    assert "past-limit" in (run_engine(tmp_path, root, titleMax=250)[f"{P}:title-max:past-limit"]["result"] or "")
    assert re.fullmatch(rf"contract {P} POST /todos: unlisted response 500: expected form message \"{UNLISTED}\", got .*",
                        run_engine(tmp_path, root, unlisted="Oops")[f"{P}:POST /todos:unlisted"]["result"] or "")
    sub = tmp_path / "fixed"
    sub.mkdir()
    assert _failed(run_engine(sub, _consumer(sub, {**OLD_ERRORS, "shown": "fixed"}), fixedText="Own text")) == {}   # a copy that states the mode
