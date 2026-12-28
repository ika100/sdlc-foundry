"""Shared data of the spec 231 acceptance tests (not a test module, never collected): the framework-native error block of the
spec (FastAPI 422 with Pydantic codes), rules with a `code:` and the `shown` mapping. Builds on support_110."""
import copy

from support_110 import ERRORS, RULES  # noqa: F401  (re-exported for the tests)

CODES = {"title-max": "string_too_long", "title-required": "missing", "status-values": "literal_error"}
CODED_RULES = [{**r, "code": CODES[r["id"]]} for r in RULES]
NATIVE_ERRORS = {"status": 422,
                 "body": {"list": "detail", "field": "loc", "rule": "type", "message": "msg"},
                 "unlisted": {"message": "Something went wrong. Please try again."}}


def native(shown=None, *, rule=True) -> dict:
    """The native errors block; `shown` is the plan's mapping repo-id -> mode; `rule=False` leaves out `body.rule`."""
    block = copy.deepcopy(NATIVE_ERRORS)
    if not rule:
        block["body"].pop("rule")
    if shown is not None:
        block["shown"] = shown
    return block
