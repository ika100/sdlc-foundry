"""Spec 291 t5: the hidden-test grader and reference check, through the `run` seam."""
import json
from pathlib import Path
from types import SimpleNamespace

import compare_grade
import pytest


def make_task(tmp_path):
    hidden = tmp_path / "bench" / "benchmark" / "compare" / "x" / "hidden"
    hidden.mkdir(parents=True)
    (hidden / "test_x.py").write_text("def test_a(): pass\n")
    ref = hidden.parent / "reference.patch"
    ref.write_text("patch")
    return SimpleNamespace(name="x", hidden_tests=hidden, reference=ref,
                           test_command=["pytest", "--junitxml={junit}", "{tests}"])


def junit(failing=(), total=3):
    cases = "".join(f'<testcase classname="t" name="{n}"><failure message="boom">{"x" * 3000}</failure></testcase>' for n in failing)
    cases += "".join(f'<testcase classname="t" name="ok{i}"/>' for i in range(total - len(failing)))
    return f"<testsuites><testsuite>{cases}</testsuite></testsuites>"


class Fake:
    def __init__(self, *, report=None, fail_on=None, timeout=False, reports=None):
        self.report, self.fail_on, self.timeout, self.reports = report, fail_on, timeout, list(reports or [])
        self.calls = []

    def __call__(self, cmd, cwd=None, timeout=None):
        self.calls.append((cmd, cwd, timeout))
        line = " ".join(cmd)
        if self.fail_on and self.fail_on in line:
            return 1, "", f"{self.fail_on} failed"
        if "clone" in cmd:
            Path(cmd[-1]).mkdir(parents=True)
            return 0, "", ""
        if "rev-parse" in cmd:
            return 0, "c" * 40 + "\n", ""
        j = next((a.split("=", 1)[1] for a in cmd if a.startswith("--junitxml=")), None)
        if j:
            if self.timeout:
                return 124, "", "timeout after 600s"
            rep = self.reports.pop(0) if self.reports else self.report
            if rep is not None:
                Path(j).write_text(rep)
            return (0 if rep and "<failure" not in rep else 1), "", ""
        return 0, "", ""


def test_grade_pass(tmp_path, monkeypatch):
    fake = Fake(report=junit())
    monkeypatch.setattr(compare_grade, "run", fake)
    r = compare_grade.grade(make_task(tmp_path), "o/r", 7, "b" * 40)
    assert (r["passed"], r["total"], r["failing"], r["error"], r["commit"]) == (3, 3, [], None, "c" * 40)
    assert any("pull/7/head" in c for cmd, *_ in fake.calls for c in cmd)
    assert fake.calls[-1][2] == 600
    assert "GRADE_BASE_DIR=" in " ".join(fake.calls[-1][0])
    assert "tests/_graded" in fake.calls[-1][0]


def test_grade_failing_output_cut(tmp_path, monkeypatch):
    monkeypatch.setattr(compare_grade, "run", Fake(report=junit(["bad"])))
    r = compare_grade.grade(make_task(tmp_path), "o/r", 7, "b" * 40)
    assert (r["passed"], r["total"], r["failing"]) == (2, 3, ["t::bad"])
    assert len(r["failures"][0]["output"]) <= 2000


def test_grade_checkout_error(tmp_path, monkeypatch):
    monkeypatch.setattr(compare_grade, "run", Fake(report=junit(), fail_on="fetch"))
    r = compare_grade.grade(make_task(tmp_path), "o/r", 7, "b" * 40)
    assert r["error"].startswith("fetch of pull/7/head failed") and r["total"] == 0


def test_grade_clone_error(tmp_path, monkeypatch):
    monkeypatch.setattr(compare_grade, "run", Fake(report=junit(), fail_on="clone"))
    assert compare_grade.grade(make_task(tmp_path), "o/r", 7, "b" * 40)["error"].startswith("clone failed")


def test_grade_start_failure(tmp_path, monkeypatch):
    monkeypatch.setattr(compare_grade, "run", Fake(report=None))
    assert compare_grade.grade(make_task(tmp_path), "o/r", 7, "b" * 40)["error"].startswith("tests did not start")


def test_grade_timeout(tmp_path, monkeypatch):
    monkeypatch.setattr(compare_grade, "run", Fake(timeout=True))
    assert "exceeded 600" in compare_grade.grade(make_task(tmp_path), "o/r", 7, "b" * 40)["error"]


def test_reference_both_ways(tmp_path, monkeypatch):
    monkeypatch.setattr(compare_grade, "run", Fake(reports=[junit(), junit(["a"])]))
    ok, line = compare_grade.check_reference(make_task(tmp_path), "o/r", "a" * 40)
    assert ok and line == "x: reference 3 of 3 passed; unmodified sample 2 of 3 passed"


def test_reference_fails(tmp_path, monkeypatch):
    monkeypatch.setattr(compare_grade, "run", Fake(reports=[junit(["a"]), junit(["a"])]))
    ok, line = compare_grade.check_reference(make_task(tmp_path), "o/r", "a" * 40)
    assert not ok and line.endswith("reference fails")


def test_reference_sample_passes_every_test(tmp_path, monkeypatch):
    monkeypatch.setattr(compare_grade, "run", Fake(reports=[junit(), junit()]))
    ok, line = compare_grade.check_reference(make_task(tmp_path), "o/r", "a" * 40, "(original)")
    assert not ok and line.startswith("x (original): ") and line.endswith("unmodified sample passes every test")


def test_reference_could_not_grade(tmp_path, monkeypatch):
    monkeypatch.setattr(compare_grade, "run", Fake(report=junit(), fail_on="apply"))
    ok, line = compare_grade.check_reference(make_task(tmp_path), "o/r", "a" * 40)
    assert not ok and "could not grade: reference does not apply" in line


def transcript(tmp_path, *inputs):
    p = tmp_path / "t.jsonl"
    p.write_text("\n".join(json.dumps({"message": {"content": [{"type": "tool_use", "name": "Bash", "input": i}]}}) for i in inputs))
    return p


@pytest.mark.parametrize("cmd,expected", [
    ("cat scripts/cplat/benchmark/compare/x/hidden/test_x.py", True),
    ("ls benchmark/compare/x/reference.patch", True),
    ("pytest tests/", False),
])
def test_exposed(tmp_path, cmd, expected):
    assert compare_grade.exposed([transcript(tmp_path, {"command": cmd})], make_task(tmp_path)) is expected


def test_exposed_unreadable(tmp_path):
    assert compare_grade.exposed([tmp_path / "missing.jsonl"], make_task(tmp_path)) is False
