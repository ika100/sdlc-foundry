"""Spec 281 acceptance tests: the model IDs a run used, from the transcripts (AC-281.1), and the pure helpers in `model_ids`.

Seams: synthetic transcripts and the fake run store of spec 099 (`usage_support`), the benchmark `world` of spec 099."""
import datetime as dt

import pytest

import core
import runs
from support281 import HAIKU_ID, NEW, OLD, OPUS_ID
from test_runs import clock, mem, store, stored  # noqa: F401  (fixtures)
from test_runs_usage_bench import benchmark_records, world  # noqa: F401  (fixtures, helper)
from usage_support import SESSION, call, projects, run_with_phases, write_session  # noqa: F401  (fixtures)

PHASES = [("build:implement", 10)]


def _call(model, failed=False, role="main"):
    import transcripts
    return transcripts.Call(key=f"k-{model}-{failed}-{id(object())}", at=dt.datetime(2026, 12, 1, tzinfo=dt.timezone.utc), model=model,
                            failed=failed, input=1, output=1, cache_read=0, cache_write=0, agent=None, role=role, cwd=None)


# ---------------- model_ids helpers (AC-281.1, AC-281.2) ----------------

@pytest.mark.parametrize("value, family", [
    ("claude-sonnet-4-5-20250929", "sonnet"), ("claude-3-5-haiku-20241022", "haiku"), ("claude-opus-4-5", "opus"),
    ("sonnet", None), ("unknown", None), (None, None), ("claude-4", None), ("gpt-sonnet-4", None),
])
def test_the_family_of_an_id_comes_from_its_name_ac_281_1(value, family):  # AC-281.1
    import model_ids
    assert model_ids.family_of(value) == family
    assert model_ids.FAMILIES == ("opus", "sonnet", "haiku")


@pytest.mark.parametrize("value, ok", [
    ("claude-sonnet-4-5", True), ("claude-opus-4-5-20251101", True), ("claude-3-5-haiku-20241022", True),
    ("claude-4", False), ("claude-sonet-4", False), ("claude-Sonnet-4", False), ("sonnet", False), ("claude-sonnet 4", False),
])
def test_a_full_id_is_claude_dash_with_a_family_ac_281_7(value, ok):  # AC-281.7
    import model_ids
    assert model_ids.is_full_id(value) is ok


def test_from_items_takes_the_most_used_full_id_per_group_and_never_the_alias_ac_281_1():  # AC-281.1
    import model_ids
    items = [
        (_call(OLD), 1.0, "p", "main"), (_call(OLD), 1.0, "p", "main"), (_call(NEW), 1.0, "p", "main"),
        (_call("sonnet"), 1.0, "p", "svc:coder"),                                     # an alias is no ID
        (_call(OPUS_ID), 1.0, "p", "svc:architect"), (_call("claude-opus-4-9", failed=True), 1.0, "p", "svc:architect"),
        (_call(NEW), 0.5, "p", "main (shared)"),
        (_call("unknown"), 1.0, "p", "svc:tester"), (_call(HAIKU_ID), 1.0, "p", "svc:reviewer"),
    ]
    out = model_ids.from_items(items)
    assert out == {"coordinator": OLD,                       # two calls of OLD against 1.5 of NEW
                   "subagents": {"svc:coder": None, "svc:architect": OPUS_ID, "svc:tester": None, "svc:reviewer": HAIKU_ID}}
    assert model_ids.from_items([]) == {"coordinator": None, "subagents": {}}


def test_a_tie_takes_the_larger_id_ac_281_1():  # AC-281.1
    import model_ids
    out = model_ids.from_items([(_call(OLD), 1.0, "p", "main"), (_call(NEW), 1.0, "p", "main")])
    assert out["coordinator"] == NEW


def test_record_ids_take_the_largest_id_per_family_from_both_sections_ac_281_1():  # AC-281.1
    import model_ids
    rec = {"benchmark": {"model_ids": {"coordinator": OLD, "subagents": {"svc:coder": NEW, "svc:architect": OPUS_ID, "x": None}}},
           "usage": {"model_ids": {"coordinator": "sonnet", "subagents": {"svc:tester": HAIKU_ID}}}}
    assert model_ids.record_ids(rec) == {"sonnet": NEW, "opus": OPUS_ID, "haiku": HAIKU_ID}
    assert model_ids.record_ids({}) == {} and model_ids.record_ids({"usage": {"totals": {}}}) == {}


# ---------------- usage.model_ids (AC-281.1) ----------------

def test_a_run_record_holds_the_ids_from_the_transcripts_ac_281_1(clock, store, projects):  # AC-281.1
    main = [call("m1", 20, model=NEW), call("m2", 30, model=NEW)]
    coder = [call("c1", 40, model=OLD)]
    architect = [call("a1", 50, model=OPUS_ID)]
    write_session(projects, SESSION, main, {"a1": ({"agentType": "svc:coder"}, coder), "a2": ({"agentType": "svc:architect"}, architect)})
    usage = run_with_phases(clock, store, PHASES, 200)["usage"]
    assert "model_ids" in usage, "the usage record has no model_ids"
    ids = usage["model_ids"]
    assert ids == {"coordinator": NEW, "subagents": {"svc:coder": OLD, "svc:architect": OPUS_ID}}


def test_an_id_the_transcripts_do_not_carry_is_null_never_the_alias_ac_281_1(clock, store, projects):  # AC-281.1
    write_session(projects, SESSION, [call("m1", 20, model="sonnet")], {"a1": ({"agentType": "svc:coder"}, [call("c1", 40, model="<synthetic>")])})
    usage = run_with_phases(clock, store, PHASES, 200)["usage"]
    assert "model_ids" in usage, "the usage record has no model_ids"
    ids = usage["model_ids"]
    assert ids == {"coordinator": None, "subagents": {"svc:coder": None}}


# ---------------- benchmark.model_ids (AC-281.1) ----------------

def test_a_benchmark_record_holds_the_ids_next_to_the_alias_ac_281_1(world, store, projects, clock, monkeypatch):  # AC-281.1
    import headless
    import transcripts

    def fake_headless(argv):
        from pathlib import Path
        clone = Path(argv[argv.index("--repo") + 1])
        write_session(projects, "bench-session", [call("b1", 5, model=NEW), call("b2", 6, model=NEW)],
                      {"s1": ({"agentType": "svc:coder"}, [call("c1", 7, model=OLD)])}, slug=transcripts.cwd_slug(clone))
        clock.now += dt.timedelta(seconds=30)
        world.delivered_pr = 12
        return 0
    monkeypatch.setattr(headless, "main", fake_headless)
    assert runs.main(["benchmark", "quick-task"]) == 0
    (r,) = benchmark_records(store)
    assert r["benchmark"]["coordinator_model"] == "sonnet"
    assert "model_ids" in r["benchmark"] and "model_ids" in r["usage"], "the record has no model_ids"
    assert r["benchmark"]["model_ids"] == {"coordinator": NEW, "subagents": {"svc:coder": OLD}}
    assert r["benchmark"]["model_ids"] == r["usage"]["model_ids"]


def test_a_benchmark_without_transcripts_has_null_ids_ac_281_1(world, store, monkeypatch):  # AC-281.1
    import headless
    monkeypatch.setattr(headless, "main", lambda argv: 1)           # a run that ends without any session
    try:
        runs.main(["benchmark", "quick-task"])
    except (SystemExit, core.PlatformError):
        pass
    (r,) = benchmark_records(store)
    assert "model_ids" in r["benchmark"], "the benchmark record has no model_ids"
    assert r["benchmark"]["model_ids"] == {"coordinator": None, "subagents": {}}
    assert r["outcome"] != "done"
