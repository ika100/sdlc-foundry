"""Spec 226 acceptance test, AC-226.2: `model.json` in the rendered ConfigMap parses to the value `cplat model show --json` prints
for the same checkout (schema 2), the same pattern as the equality of `autonomy.json` (AC-124.9, test_124_model).

The rendered file must be the same on every machine, so the test suite runs `cplat model show` without a local cluster
(conftest.no_real_docker_port): the port of a `.localhost` host is the default 8088."""
import pytest

from autonomy_support import DEV_URL, PROD_URL, component, rich_auto
from support_226 import ok, show, model_doc
from system_fixtures import PINS


def defaults_only():
    return rich_auto(dev={"engine": DEV_URL})


def declared_improve():
    return rich_auto(dev={"level": "improve", "engine": DEV_URL, "window": {"timezone": "Europe/Berlin"}},
                     staging={"level": "propose", "riskGate": {"maxFiles": 2}}, prod={"level": "act", "engine": PROD_URL})


def paused():
    doc = rich_auto(dev={"level": "act", "engine": DEV_URL})
    doc["autonomy"] = {"paused": True}
    return doc


def instance_max():
    doc = rich_auto(dev={"level": "act", "engine": DEV_URL}, prod={"level": "act"})
    component(doc, "shop-api")["instances"]["prod"]["autonomy"] = {"max": "propose"}
    return doc


CASES = {"defaults": defaults_only, "declared-improve": declared_improve, "paused": paused, "instance-max": instance_max}


@pytest.mark.parametrize("case", CASES)
def test_model_json_parses_to_the_model_report_ac_226_2(tmp_path, capsys, case):  # AC-226.2
    ok(tmp_path, CASES[case](), pins=PINS)
    got = model_doc(tmp_path, "dev")
    assert got["schema"] == 2
    assert got == show(tmp_path, capsys)


def test_model_json_carries_each_environments_and_instances_autonomy_ac_226_2(tmp_path):  # AC-226.2
    ok(tmp_path, instance_max(), pins=PINS)
    got = model_doc(tmp_path, "dev")
    envs = {e["name"]: e["autonomy"] for e in got["environments"]}
    assert (envs["dev"]["declared"], envs["dev"]["effective"], envs["dev"]["paused"]) == ("act", "act", False)
    assert envs["staging"]["declared"] == "observe" and envs["prod"]["promotion"] == "manual"
    inst = next(i for i in got["instances"] if i["component"] == "shop-api" and i["environment"] == "prod")
    assert inst["autonomy"] == {"max": "propose", "effective": "propose"}


def test_model_json_reports_the_pins_the_render_wrote_ac_226_2(tmp_path):  # AC-226.2
    ok(tmp_path, defaults_only(), pins=PINS)
    got = model_doc(tmp_path, "dev")
    tags = {(i["environment"], i["component"]): i["tag"] for i in got["instances"]}
    assert tags[("dev", "shop-api")] == PINS[("dev", "shop-api")] and tags[("staging", "shop-api")] == PINS[("staging", "shop-api")]


def test_every_owning_environment_gets_the_same_whole_document_ac_226_2(tmp_path, capsys):  # AC-226.2
    doc = rich_auto(dev={"level": "act", "engine": DEV_URL}, staging={"level": "act", "engine": DEV_URL}, prod={"level": "act", "engine": PROD_URL})
    for env, c in {"dev": "local", "staging": "home", "prod": "other"}.items():
        doc["environments"][env]["cluster"] = c
    ok(tmp_path, doc, pins=PINS)
    want = show(tmp_path, capsys)
    assert [model_doc(tmp_path, e) for e in ("dev", "staging", "prod")] == [want, want, want]
