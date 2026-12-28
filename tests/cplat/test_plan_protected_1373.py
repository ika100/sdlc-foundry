"""#1373: Claude Code protects files under `.claude/`, so a plan task naming one holds every unattended ship for a person.
`cplat spec check` refuses such a task in a plan not yet built and names the notes file agents can write."""
import pytest

import spec
from test_spec import edit_plan, make

T1 = "{id: t1, title: model, files: [a.py], covers: [AC-007.1], parallel_safe: true, depends_on: []}"


@pytest.fixture(autouse=True)
def no_shape(monkeypatch):
    monkeypatch.setattr(spec, "repo_shape", lambda root: None)


def plan_errors(s):
    return spec.check_plan(s, *s.plan)


@pytest.mark.parametrize("path", [".claude/project-notes.md", "./.claude/settings.json"])
def test_a_task_writing_under_dot_claude_is_refused_with_the_replacement(tmp_path, path):
    make(tmp_path, status="approved")
    s = edit_plan(tmp_path, T1, T1.replace("files: [a.py]", f"files: [a.py, '{path}']"))
    errs = plan_errors(s)
    assert len(errs) == 1 and errs[0].startswith(f"task t1: {path} ")
    assert "docs/project-notes.md" in errs[0]


@pytest.mark.parametrize("path", ["docs/project-notes.md", "templates/x/.claude/settings.json", "src/claude/a.py"])
def test_other_paths_pass(tmp_path, path):
    make(tmp_path, status="approved")
    s = edit_plan(tmp_path, T1, T1.replace("files: [a.py]", f"files: [a.py, '{path}']"))
    assert plan_errors(s) == []


@pytest.mark.parametrize("status", ["building", "done"])
def test_a_plan_already_building_is_left_alone(tmp_path, status):
    make(tmp_path, status=status)
    s = edit_plan(tmp_path, T1, T1.replace("files: [a.py]", "files: [a.py, .claude/project-notes.md]"))
    assert plan_errors(s) == []
