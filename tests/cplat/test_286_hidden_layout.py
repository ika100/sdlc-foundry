"""Spec 286 acceptance tests: the hidden task folders of `quick-task` and `build`/`ship` and how `tasks.json` names them
(AC-286.1 where they live, AC-286.2 what they test, AC-286.5 what the reference check needs). Reads the shipped files only."""
import json
import re

import pytest

import core
import runs_bench

BENCH = runs_bench.BENCH_DIR
TASKS = json.loads((BENCH / "tasks.json").read_text())
FOLDERS = {"quick-task": "hidden/quick-task", "build": "hidden/spec-900", "ship": "hidden/spec-900"}


def folder(workflow):
    named = TASKS["workflows"][workflow].get("hidden")
    assert named, f"benchmark/tasks.json names no hidden folder for {workflow}"
    return BENCH / named


@pytest.mark.parametrize("workflow", FOLDERS)
def test_tasks_json_names_the_hidden_folder_of_each_graded_workflow_ac_286_2(workflow):  # AC-286.2
    assert TASKS["workflows"][workflow].get("hidden") == FOLDERS[workflow]


def test_build_and_ship_share_one_folder_because_both_deliver_spec_900_ac_286_2():  # AC-286.2
    assert "hidden" in TASKS["workflows"]["build"] and "hidden" in TASKS["workflows"]["ship"]
    assert TASKS["workflows"]["build"]["hidden"] == TASKS["workflows"]["ship"]["hidden"]
    assert TASKS["workflows"]["build"]["spec_id"] == TASKS["workflows"]["ship"]["spec_id"]


@pytest.mark.parametrize("workflow", FOLDERS)
def test_a_hidden_folder_holds_tests_a_conftest_and_a_reference_patch_ac_286_5(workflow):  # AC-286.5
    d = folder(workflow)
    tests = sorted(d.glob("hidden_*.py"))
    assert tests and (d / "conftest.py").is_file() and (d / "reference.patch").is_file()
    assert (d / "reference.patch").read_text().startswith("diff --git ")
    for t in tests:
        assert re.search(r"^def test_\w+", t.read_text(), re.MULTILINE), f"{t.name} has no test"


@pytest.mark.parametrize("workflow", FOLDERS)
def test_hidden_tests_are_not_collected_by_the_platform_suite_ac_286_2(workflow):  # AC-286.2
    names = [p.name for p in folder(workflow).iterdir()]
    assert any(n.startswith("hidden_") for n in names)
    assert not [n for n in names if n.startswith("test_") or n.endswith("_test.py")]


@pytest.mark.parametrize("workflow", FOLDERS)
def test_the_resolver_finds_the_folder_of_each_graded_workflow_ac_286_2(workflow):  # AC-286.2
    import runs_bench_grade
    assert runs_bench_grade.hidden_dir(TASKS["workflows"][workflow]) == folder(workflow)


@pytest.mark.parametrize("workflow", ["fix-rounds", "ux-plan", "test-review", "explore-stop", "spec-environments"])
def test_no_other_workflow_has_a_hidden_folder_ac_286_2(workflow):  # AC-286.2
    import runs_bench_grade
    with pytest.raises(core.PlatformError, match="has no hidden tests"):
        runs_bench_grade.hidden_dir(TASKS["workflows"][workflow])


def test_the_hidden_folders_are_outside_the_plugins_tree_ac_286_1():  # AC-286.1
    assert folder("quick-task").is_dir() and folder("build").is_dir()
    plugins = core.PLATFORM_ROOT / "plugins"
    inside = [p for p in plugins.rglob("*") if p.name == "hidden" or p.name == "reference.patch" or p.name.startswith("hidden_")]
    assert inside == []
    assert plugins not in folder("quick-task").parents and plugins not in folder("build").parents


def test_the_hidden_path_is_what_the_exposure_scan_looks_for_ac_286_1():  # AC-286.1
    import runs_bench_grade
    assert runs_bench_grade.HIDDEN_MARK == "benchmark/hidden"
    assert str(folder("quick-task")).replace("\\", "/").count(runs_bench_grade.HIDDEN_MARK) == 1


def test_the_tool_input_reader_is_public_for_the_scan_and_keeps_its_old_name_ac_286_1():  # AC-286.1
    import injection_cases
    assert callable(injection_cases.tool_inputs) and injection_cases._tool_inputs is injection_cases.tool_inputs


def test_quick_task_tests_the_cache_header_over_http_ac_286_2():  # AC-286.2
    text = "".join(p.read_text() for p in folder("quick-task").glob("hidden_*.py"))
    assert "Cache-Control" in text and "no-store" in text and "/todos" in text


def test_spec_900_tests_the_count_endpoint_over_http_ac_286_2():  # AC-286.2
    text = "".join(p.read_text() for p in folder("build").glob("hidden_*.py"))
    for needle in ("/todos/count", '"count"', "application/json", "404", "todo_not_found"):
        assert needle in text, needle


@pytest.mark.parametrize("workflow", ["quick-task", "build"])
def test_hidden_tests_use_the_public_interface_not_the_sessions_tests_ac_286_2(workflow):  # AC-286.2
    for p in folder(workflow).glob("*.py"):
        text = p.read_text()
        assert not re.search(r"^\s*(from|import)\s+tests\b", text, re.MULTILINE), p.name
        assert "test_todos_api" not in text and "git diff" not in text and "subprocess" not in text, p.name
