"""Spec 231 acceptance tests, provider side (service-python engine, scripts/contract_pytest.py): AC-231.2 (the rule key is optional,
`code:` is matched before the rule id, the field may be a path), AC-231.3 (a real FastAPI app with the default error handler
passes the native block) and AC-231.7 (a copy written before this spec behaves as before). The engine is loaded as in
test_110_provider."""
import re
from typing import Literal

import pytest
from pydantic import BaseModel, Field
from support_110 import copy_doc, write_copy
from support_231 import native
from test_110_provider import by_id, engine, failure

PLAN = "003-todos"


def _provider(tmp_path, rules, errors):
    root = tmp_path / "todo-api"
    root.mkdir(parents=True)
    write_copy(root, copy_doc("todo-api", "provider", rules=rules, errors=errors))
    return root


def _rule(rid, field, kind, value, code=None, endpoint="POST /todos"):
    rule = {"id": rid, "endpoint": endpoint, "field": field, "kind": kind, "value": value, "provider": "todo-api",
            "consumers": ["todo-web"]}
    if code is not None:
        rule["code"] = code
    return rule


def _api(*, field=("body", "title"), key="type", rule_value="string_too_long", message="too long", status=422, put_rule=True):
    """A send function answering every request that exceeds 200 characters like a framework would."""
    def send(endpoint, body):
        if len(body.get("title", "")) <= 200:
            return 200, {}
        entry = {"loc": list(field) if isinstance(field, tuple) else field, "msg": message}
        if put_rule:
            entry[key] = rule_value
        return status, {"detail": [entry]}
    return send


def base(endpoint):
    return {"title": "x"}


# ---------------- AC-231.2 ----------------

def test_a_rejection_without_a_rule_entry_matches_when_the_block_states_no_body_rule_ac_231_2(tmp_path):  # AC-231.2
    root = _provider(tmp_path, [_rule("title-max", "title", "max_length", 200)], native(rule=False))
    mod = engine()
    for case in mod.contract_cases(root):
        mod.check_case(case, _api(put_rule=False), base)


def test_the_code_is_matched_under_the_rule_key_ac_231_2(tmp_path):  # AC-231.2
    root = _provider(tmp_path, [_rule("title-max", "title", "max_length", 200, "string_too_long")], native())
    mod = engine()
    for case in mod.contract_cases(root):
        mod.check_case(case, _api(), base)
    past = by_id(mod, root)[f"{PLAN}:title-max:past-limit"]
    message = failure(past, _api(rule_value="title-max"), mod)                         # the id is not the code
    assert re.search(r"contract 003-todos rule title-max field title: past-limit \(.*\) on POST /todos: "
                     r"expected rejected 422 with loc=title type=string_too_long and a message, got 422 ", message), message


def test_a_numeric_code_is_matched_ac_231_2(tmp_path):  # AC-231.2
    root = _provider(tmp_path, [_rule("title-max", "title", "max_length", 200, 1001)], native())
    mod = engine()
    past = by_id(mod, root)[f"{PLAN}:title-max:past-limit"]
    mod.check_case(past, _api(rule_value=1001), base)
    assert "type=1001" in failure(past, _api(rule_value="1001"), mod)


def test_without_a_code_the_rule_id_is_expected_ac_231_2(tmp_path):  # AC-231.2
    root = _provider(tmp_path, [_rule("title-max", "title", "max_length", 200)], native())
    mod = engine()
    past = by_id(mod, root)[f"{PLAN}:title-max:past-limit"]
    mod.check_case(past, _api(rule_value="title-max"), base)
    assert "type=title-max" in failure(past, _api(rule_value="string_too_long"), mod)
    plain = _provider(tmp_path / "plain", [_rule("title-max", "title", "max_length", 200)], native(rule=False))
    mod.check_case(by_id(mod, plain)[f"{PLAN}:title-max:past-limit"], _api(rule_value="string_too_long"), base)   # no body.rule: no id


def test_the_failure_without_body_rule_names_no_rule_part_ac_231_2(tmp_path):  # AC-231.2
    root = _provider(tmp_path, [_rule("title-max", "title", "max_length", 200)], native(rule=False))
    mod = engine()
    past = by_id(mod, root)[f"{PLAN}:title-max:past-limit"]
    message = failure(past, lambda endpoint, body: (200, {}), mod)
    assert re.search(r"contract 003-todos rule title-max field title: past-limit \(.*\) on POST /todos: "
                     r"expected rejected 422 with loc=title and a message, got 200 ", message), message


@pytest.mark.parametrize("send, why", [
    (_api(status=400), "wrong status"),
    (_api(field=("body", "name")), "a path that ends in another field"),
    (_api(field=("title", "body")), "the field is not the end of the path"),
    (_api(message=""), "empty message"),
    (_api(message=None), "no text message"),
])
def test_every_other_difference_still_fails_ac_231_2(tmp_path, send, why):  # AC-231.2
    root = _provider(tmp_path, [_rule("title-max", "title", "max_length", 200, "string_too_long")], native())
    mod = engine()
    past = by_id(mod, root)[f"{PLAN}:title-max:past-limit"]
    mod.check_case(past, _api(), base)                                           # the framework's own answer passes
    assert "contract 003-todos rule title-max field title" in failure(past, send, mod), why


def test_a_path_ending_in_the_field_names_it_and_a_plain_name_does_too_ac_231_2(tmp_path):  # AC-231.2
    root = _provider(tmp_path, [_rule("title-max", "title", "max_length", 200, "string_too_long")], native())
    mod = engine()
    past = by_id(mod, root)[f"{PLAN}:title-max:past-limit"]
    mod.check_case(past, _api(field=("body", "title")), base)
    mod.check_case(past, _api(field=("query", "x", "title")), base)
    mod.check_case(past, _api(field="title"), base)


def test_a_rule_status_overrides_the_block_status_ac_231_2(tmp_path):  # AC-231.2
    rule = {**_rule("title-max", "title", "max_length", 200, "string_too_long"), "status": 400}
    root = tmp_path / "todo-api"
    root.mkdir()
    doc = copy_doc("todo-api", "provider", rules=[rule], errors=native())
    doc["rules"][0]["status"] = 400
    write_copy(root, doc)
    mod = engine()
    past = by_id(mod, root)[f"{PLAN}:title-max:past-limit"]
    mod.check_case(past, _api(status=400), base)
    assert "expected rejected 400" in failure(past, _api(status=422), mod)


@pytest.mark.parametrize("send, why", [
    (_api(put_rule=False, status=400), "wrong status"),
    (_api(put_rule=False, field=("body", "name")), "wrong field"),
    (_api(put_rule=False, message=""), "empty message"),
])
def test_without_body_rule_status_field_and_message_are_still_checked_ac_231_2(tmp_path, send, why):  # AC-231.2
    root = _provider(tmp_path, [_rule("title-max", "title", "max_length", 200)], native(rule=False))
    mod = engine()
    past = by_id(mod, root)[f"{PLAN}:title-max:past-limit"]
    mod.check_case(past, _api(put_rule=False), base)                             # a good answer without a rule entry passes
    assert "contract 003-todos rule title-max field title: past-limit" in failure(past, send, mod), why


def test_without_body_rule_a_differing_rule_entry_is_not_compared_ac_231_2(tmp_path):  # AC-231.2
    root = _provider(tmp_path, [_rule("title-max", "title", "max_length", 200, "string_too_long")], native(rule=False))
    mod = engine()
    past = by_id(mod, root)[f"{PLAN}:title-max:past-limit"]
    mod.check_case(past, _api(rule_value="something-else"), base)               # the entry says type=something-else: ignored


# ---------------- AC-231.3: a real FastAPI app, default error handler ----------------

class Todo(BaseModel):
    title: str = Field(max_length=200)
    name: str = Field(min_length=3)
    status: Literal["open", "done"]
    age: int = Field(ge=18)
    qty: int = Field(le=10)


RULES_231_3 = [
    _rule("title-max", "title", "max_length", 200, "string_too_long"),
    _rule("title-required", "title", "required", True, "missing"),
    _rule("name-min", "name", "min_length", 3, "string_too_short"),
    _rule("status-values", "status", "allowed", ["open", "done"], "literal_error"),
    _rule("age-min", "age", "min_value", 18, "greater_than_equal"),
    _rule("qty-max", "qty", "max_value", 10, "less_than_equal"),
]
VALID = {"title": "x", "name": "xxx", "status": "open", "age": 18, "qty": 10}


def _fastapi_send():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    app = FastAPI()

    @app.post("/todos")
    def create(todo: Todo):           # the rules are enforced by the request model alone
        return {"ok": True}

    client = TestClient(app)

    def send(endpoint, body):
        method, path = endpoint.split(" ", 1)
        response = client.request(method, path, json=body)
        return response.status_code, response.json()
    return send


def test_the_native_block_passes_against_fastapis_default_422_ac_231_3(tmp_path):  # AC-231.3
    root = _provider(tmp_path, RULES_231_3, native())
    mod = engine()
    send = _fastapi_send()
    status, body = send("POST /todos", {**VALID, "title": "x" * 201})
    assert status == 422 and body["detail"][0]["loc"] == ["body", "title"] and body["detail"][0]["type"] == "string_too_long"
    cases = mod.contract_cases(root)
    assert len(cases) == 13
    for case in cases:
        mod.check_case(case, send, lambda endpoint: dict(VALID))


def test_a_wrong_code_fails_against_fastapi_naming_the_rule_ac_231_3(tmp_path):  # AC-231.3
    rules = [{**RULES_231_3[0], "code": "string_too_short"}]
    root = _provider(tmp_path, rules, native())
    mod = engine()
    past = by_id(mod, root)[f"{PLAN}:title-max:past-limit"]
    message = failure_with(past, _fastapi_send(), mod)
    assert "rule title-max field title: past-limit" in message and "type=string_too_short" in message and "string_too_long" in message


def failure_with(case, send, mod):
    with pytest.raises(AssertionError) as err:
        mod.check_case(case, send, lambda endpoint: dict(VALID))
    return str(err.value)


# ---------------- AC-231.7: a copy written before this spec behaves as before ----------------

OLD_ERRORS = {"status": 422, "body": {"list": "errors", "field": "field", "rule": "rule", "message": "message"},
              "unlisted": {"message": "Something went wrong. Please try again."}}


def _old_api(rule="title-max", message="too long", status=422):
    def send(endpoint, body):
        if len(body.get("title", "")) <= 200:
            return 200, {}
        return status, {"errors": [{"field": "title", "rule": rule, "message": message}]}
    return send


def test_an_old_copy_passes_and_fails_on_the_same_cases_ac_231_7(tmp_path):  # AC-231.7
    root = _provider(tmp_path, [_rule("title-max", "title", "max_length", 200)], OLD_ERRORS)
    mod = engine()
    cases = by_id(mod, root)
    for case in cases.values():
        mod.check_case(case, _old_api(), base)
    past = cases[f"{PLAN}:title-max:past-limit"]
    for send in (_old_api(rule="string_too_long"), _old_api(message=""), _old_api(status=400)):
        assert "contract 003-todos rule title-max field title" in failure(past, send, mod)
    coded = _provider(tmp_path / "coded", [_rule("title-max", "title", "max_length", 200, "string_too_long")], OLD_ERRORS)
    mod.check_case(by_id(mod, coded)[f"{PLAN}:title-max:past-limit"], _old_api(rule="string_too_long"), base)   # a code replaces the id


def test_an_old_copy_still_names_the_rule_id_in_the_failure_ac_231_7(tmp_path):  # AC-231.7
    root = _provider(tmp_path, [_rule("title-max", "title", "max_length", 200)], OLD_ERRORS)
    mod = engine()
    past = by_id(mod, root)[f"{PLAN}:title-max:past-limit"]
    message = failure(past, lambda endpoint, body: (200, {}), mod)
    assert re.search(r"expected rejected 422 with field=title rule=title-max and a message, got 200 ", message), message
    coded = _provider(tmp_path / "coded", [_rule("title-max", "title", "max_length", 200, "string_too_long")], OLD_ERRORS)
    message = failure(by_id(mod, coded)[f"{PLAN}:title-max:past-limit"], lambda endpoint, body: (200, {}), mod)
    assert "expected rejected 422 with field=title rule=string_too_long and a message, got 200 " in message


def test_an_old_copy_with_a_plain_field_name_needs_no_path_ac_231_7(tmp_path):  # AC-231.7
    root = _provider(tmp_path, [_rule("title-max", "title", "max_length", 200)], OLD_ERRORS)
    mod = engine()
    past = by_id(mod, root)[f"{PLAN}:title-max:past-limit"]
    mod.check_case(past, _old_api(), base)
    path_form = lambda endpoint, body: (422, {"errors": [{"field": ["body", "title"], "rule": "title-max", "message": "m"}]})  # noqa: E731
    mod.check_case(past, path_form, base)                      # a path ending in the field matched before this spec too
    no_rule = {**OLD_ERRORS, "body": {k: v for k, v in OLD_ERRORS["body"].items() if k != "rule"}}
    plain = _provider(tmp_path / "plain", [_rule("title-max", "title", "max_length", 200)], no_rule)
    mod.check_case(by_id(mod, plain)[f"{PLAN}:title-max:past-limit"], _old_api(rule="anything"), base)   # the key may now be left out
