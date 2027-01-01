"""#1839: the eval gate reads the token totals under the names the benchmark records use."""
import datetime

import evalgate
import usage_cost
from support281 import base_bench
from support281 import graded_bench as new_bench
from transcripts import Call


def written_totals(**tokens):
    """`usage.totals` exactly as a run record gets it: from the function that writes it."""
    call = Call(key="k", at=datetime.datetime(2026, 12, 29, tzinfo=datetime.timezone.utc), model="claude-opus-5-5", failed=False,
                agent=None, role="coordinator", cwd=None, **tokens)
    return usage_cost.section([(call, 1.0, None, "coordinator")], usage_cost.load_prices())["totals"]


def verdict(have, base):
    recs = [{**base_bench("build"), "usage": {"totals": base}}, {**new_bench("build", "c" * 40, None), "usage": {"totals": have}}]
    return evalgate.verdict_runs(recs, head_tree="T", tree_of=lambda c: "T", baseline_version="1.0.0", workflows=("build",))


def test_tokens_adds_up_the_four_fields_a_record_is_written_with():
    totals = written_totals(input=1, output=20, cache_read=300, cache_write=4000)
    assert evalgate.tokens({"usage": {"totals": totals}}) == 4321


def test_the_limit_fails_a_costly_run_with_written_totals():
    base = written_totals(input=100, output=100, cache_read=700, cache_write=100)
    fails, passed = verdict(written_totals(input=100, output=100, cache_read=1201, cache_write=100), base)
    assert passed == {} and len(fails) == 1 and "1,501 tokens" in fails[0] and "median of 1,000" in fails[0]
    assert verdict(written_totals(input=100, output=100, cache_read=1200, cache_write=100), base)[0] == []


def test_totals_without_a_known_field_are_not_read_as_zero():
    assert evalgate.tokens({"usage": {"totals": {"input_tokens": 5}}}) is None
    fails, passed = verdict({"input_tokens": 5}, {"input": 1000})
    assert passed == {} and fails == [f"build: the token totals of run new-build-cccc have none of the fields "
                                      f"{', '.join(evalgate.TOKEN_FIELDS)}, so the token limit cannot be checked"]


def test_a_run_without_recorded_usage_still_passes():
    assert evalgate.tokens({"usage": None}) is None and evalgate.tokens({"usage": {"totals": {}}}) is None
    assert verdict({}, {"input": 1000}) == ([], {"build": "new-build-cccc"})
