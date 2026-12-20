"""Unit tests of the model's schedule and suspend fields (spec 258, task t2): the lenient edges the acceptance tests do not cover."""
from support258 import CRON, built, doc_with_job


def test_a_malformed_schedule_is_ignored_by_the_model():
    doc = doc_with_job()
    doc["components"]["report"]["schedule"] = 5
    m = built(doc)
    assert m.component("report").schedule is None
    assert m.no_url_reason("report") is None
    assert m.instance("report", "dev").schedule is None


def test_a_non_boolean_suspend_is_ignored():
    m = built(doc_with_job(prod={"suspend": "true"}))
    assert m.instance("report", "prod").suspended is False


def test_an_empty_instance_schedule_falls_back_to_the_components():
    m = built(doc_with_job(staging={"schedule": ""}))
    assert m.instance("report", "staging").schedule == CRON


def test_suspend_on_a_component_without_schedule_is_ignored():
    doc = doc_with_job()
    doc["components"]["api"].setdefault("instances", {})["dev"] = {"suspend": True}
    inst = built(doc).instance("api", "dev")
    assert (inst.schedule, inst.suspended) == (None, False)


def test_an_unknown_component_has_no_url_reason():
    assert built().no_url_reason("nope") is None
