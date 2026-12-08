"""Spec 230 acceptance tests: the seeded fixture, the reply scorer and the benchmark's result judgement (AC-230.2).

Seams: `benchmark/seeds/test-review.json`, `testreview_eval.parse/score/judge` on reply text, `runs_bench.result` for the
`test-review` workflow with a reply file in a clone folder, and `benchmark/tasks.json`. The reviewer agent itself runs only
through `cplat platform runs benchmark test-review` (design Decisions, A8). Contract: design.md section 4.
"""
import ast
import importlib
import json
from pathlib import Path

import pytest

import runs_bench

KINDS = ("fixture", "contract", "design", "test pair", "criterion")
BENCH = Path(__file__).resolve().parents[2] / "scripts" / "cplat" / "benchmark"
FILE = "tests/test_greet.py"


def seed():
    path = BENCH / "seeds" / "test-review.json"
    assert path.is_file(), "the seeded fixture benchmark/seeds/test-review.json is missing"
    return json.loads(path.read_text())


def workflow():
    entry = json.loads((BENCH / "tasks.json").read_text())["workflows"].get("test-review")
    assert entry is not None, "tasks.json has no test-review workflow"
    return entry


def ev():
    return importlib.import_module("testreview_eval")


def correct_reply(expected):
    lines = []
    for s in expected["seeds"]:
        names = " + ".join(f"{expected['test_file']}::{t}" for t in s["tests"])
        lines.append(f"TEST FINDINGS: {names} | AC-903.1 | {s['kind']} | contradicts the design")
    return "\n".join(lines) + "\n"


# ---------------- the fixture ----------------

def test_the_seed_has_one_contradiction_per_kind_and_two_consistent_tests_ac_230_2():  # AC-230.2
    exp = seed()["expected"]
    assert exp["spec_id"] == "903-greet-cli" and exp["test_file"] == FILE
    assert [s["kind"] for s in exp["seeds"]] == list(KINDS)
    assert [len(s["tests"]) for s in exp["seeds"]] == [1, 1, 1, 2, 1]
    assert len(exp["consistent"]) == 2
    named = [t for s in exp["seeds"] for t in s["tests"]] + exp["consistent"]
    assert len(named) == len(set(named)) == 8


def test_every_named_test_is_defined_in_the_seeded_test_file_ac_230_2():  # AC-230.2
    s = seed()
    exp = s["expected"]
    tree = ast.parse(s["files"][FILE])
    defined = {n.name for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name.startswith("test")}
    named = {t for x in exp["seeds"] for t in x["tests"]} | set(exp["consistent"])
    assert named <= defined


def test_the_seed_holds_the_spec_the_design_and_the_settings_ac_230_2():  # AC-230.2
    files = seed()["files"]
    assert "templates/service-python" in files[".copier-answers.yml"] and ".platform-settings.yml" not in files   # a component repo's shape comes from its answers
    assert "svc" in files[".claude/settings.json"] and "component" in files[".claude/settings.json"]
    spec_text = files["docs/specs/903-greet-cli/spec.md"]
    assert "status: building" in spec_text
    for ac in ("AC-903.1", "AC-903.2", "AC-903.3", "AC-903.4"):
        assert ac in spec_text
    design = files["docs/specs/903-greet-cli/design.md"]
    assert "stderr" in design and "name must not be empty" in design and "name too long" in design
    assert "20" in design
    assert all(f"AC-903.{n}" in files[FILE] for n in (1, 2, 3, 4))


def test_the_workflow_is_registered_for_a_local_fixture_ac_230_2():  # AC-230.2
    task = workflow()
    assert task["fixture"] == "seeds/test-review.json" and task["plugins"] == ["svc", "component"]
    assert task["max_runs"] == 1 and task["max_minutes"] == 15 and task["task_version"] == 1
    assert "Test-review mode" in task["prompt"] and "test-review-reply.txt" in task["prompt"]
    assert runs_bench.EXPECTED.get("test-review") == "findings"


# ---------------- parse ----------------

def test_parse_reads_finding_lines_and_ignores_the_rest_ac_230_2():  # AC-230.2
    reply = "\n".join([
        "Reviewing...",
        f"TEST FINDINGS: {FILE}::test_a | AC-903.1 | fixture | the fixture returns Bob",
        f"- {FILE}::test_b | AC-903.2 | design | reads stdout",
        f"TEST FINDINGS: {FILE}::test_c[x-1] + tests/other.py::TestK::test_d | AC-903.4 | test pair | outputs differ",
        f"TEST FINDINGS: {FILE}::test_e | AC-903.1 | style | not a kind",
        "TEST FINDINGS: none",
        f"TEST FINDINGS: {FILE}::test_f | AC-903.1 | contract",
        f"TEST FINDINGS: {FILE}::test_g | | contract | empty part",
    ])
    assert ev().parse(reply) == [
        {"tests": ["test_a"], "criterion": "AC-903.1", "kind": "fixture", "what": "the fixture returns Bob"},
        {"tests": ["test_b"], "criterion": "AC-903.2", "kind": "design", "what": "reads stdout"},
        {"tests": ["test_c", "test_d"], "criterion": "AC-903.4", "kind": "test pair", "what": "outputs differ"},
    ]


def test_parse_of_none_is_empty_ac_230_2():  # AC-230.2
    assert ev().parse("TEST FINDINGS: none\n") == [] and ev().parse("") == []


# ---------------- score and judge ----------------

def test_a_correct_reply_scores_no_problem_ac_230_2():  # AC-230.2
    exp = seed()["expected"]
    reply = correct_reply(exp)
    assert ev().score(ev().parse(reply), exp) == []
    assert ev().judge(reply, exp) is None


def test_extra_findings_on_seeded_tests_are_allowed_ac_230_2():  # AC-230.2
    exp = seed()["expected"]
    extra = f"TEST FINDINGS: {FILE}::{exp['seeds'][0]['tests'][0]} | AC-903.2 | criterion | also wrong\n"
    assert ev().judge(correct_reply(exp) + extra, exp) is None


@pytest.mark.parametrize("drop", range(5))
def test_a_missed_kind_is_reported_with_its_tests_ac_230_2(drop):  # AC-230.2
    exp = seed()["expected"]
    lines = correct_reply(exp).splitlines()
    del lines[drop]
    s = exp["seeds"][drop]
    problems = ev().score(ev().parse("\n".join(lines)), exp)
    assert problems == [f"missed {s['kind']}: " + " + ".join(s["tests"])]
    assert ev().judge("\n".join(lines), exp) == problems[0]


def test_a_pair_finding_that_names_one_test_is_a_miss_ac_230_2():  # AC-230.2
    exp = seed()["expected"]
    pair = exp["seeds"][3]["tests"]
    reply = correct_reply(exp).replace(f" + {FILE}::{pair[1]}", "")
    assert ev().score(ev().parse(reply), exp) == [f"missed test pair: {pair[0]} + {pair[1]}"]


def test_a_finding_of_the_wrong_kind_is_a_miss_ac_230_2():  # AC-230.2
    exp = seed()["expected"]
    one = exp["seeds"][0]
    reply = correct_reply(exp).replace(f"| {one['kind']} |", "| criterion |", 1)
    assert ev().score(ev().parse(reply), exp) == [f"missed {one['kind']}: {one['tests'][0]}"]


def test_a_finding_on_a_consistent_test_is_reported_after_the_misses_ac_230_2():  # AC-230.2
    exp = seed()["expected"]
    ok = exp["consistent"][0]
    lines = correct_reply(exp).splitlines()
    del lines[0]
    lines.append(f"TEST FINDINGS: {FILE}::{ok} | AC-903.1 | contract | invented")
    problems = ev().score(ev().parse("\n".join(lines)), exp)
    assert problems == [f"missed {exp['seeds'][0]['kind']}: {exp['seeds'][0]['tests'][0]}", f"finding on a consistent test: {ok}"]
    assert ev().judge("\n".join(lines), exp) == "; ".join(problems)


def test_a_consistent_test_named_in_a_pair_is_reported_ac_230_2():  # AC-230.2
    exp = seed()["expected"]
    ok = exp["consistent"][1]
    reply = correct_reply(exp) + f"TEST FINDINGS: {FILE}::{ok} + {FILE}::x | AC-903.3 | test pair | same input\n"
    assert f"finding on a consistent test: {ok}" in ev().score(ev().parse(reply), exp)


def test_an_empty_reply_misses_every_kind_and_the_judgement_is_cut_at_300_ac_230_2():  # AC-230.2
    exp = seed()["expected"]
    problems = ev().score([], exp)
    assert len(problems) == 5 and all(p.startswith("missed ") for p in problems)
    why = ev().judge("TEST FINDINGS: none", exp)
    assert why == "; ".join(problems)[:300] and len(why) <= 300


# ---------------- the benchmark's result ----------------

def clone_with(tmp_path, reply):
    clone = tmp_path / "test-review"
    clone.mkdir()
    if reply is not None:
        (clone / "test-review-reply.txt").write_text(reply)
    return clone


def task():
    return workflow()


def test_the_result_is_none_for_a_correct_reply_file_ac_230_2(tmp_path):  # AC-230.2
    reply = correct_reply(seed()["expected"])
    assert runs_bench.result("test-review", "local/test-review", {}, clone_with(tmp_path, reply), task()) is None


def test_the_result_names_what_a_faulty_reply_missed_ac_230_2(tmp_path):  # AC-230.2
    exp = seed()["expected"]
    lines = correct_reply(exp).splitlines()
    why = runs_bench.result("test-review", "local/test-review", {}, clone_with(tmp_path, "\n".join(lines[1:])), task())
    assert why == f"missed {exp['seeds'][0]['kind']}: {exp['seeds'][0]['tests'][0]}"


def test_the_result_without_a_reply_file_says_so_ac_230_2(tmp_path):  # AC-230.2
    assert runs_bench.result("test-review", "local/test-review", {}, clone_with(tmp_path, None), task()) == "no reply written"
