"""Unit tests of the one-session lines in `mutation` (spec 294, AC-294.1, AC-294.3) and of today's path without the flag.

The runs of the one-session path (complete, cut by the time limit, red baseline, skipped) are tested in test_294_fault.py.
"""
import mutation
from test_267_mutation_platform import passing_when, repo  # noqa: F401  (fixtures, helpers)


def result(status="done", selected=3, tried=3, caught=3, carried=0):
    return {"spec": "007", "status": status, "selected": selected, "tried": tried, "caught": caught, "carried": carried}


def test_the_lines_of_the_check():  # AC-294.1
    line = mutation.one_session_line
    assert line(result()) == "fault check: 3 of 3 faults tried, 3 caught"
    assert line(result(tried=1, caught=1)) == "fault check incomplete: 1 of 3 faults tried, 1 caught"
    assert line(result(status="error", tried=0, caught=0)) == "fault check incomplete: 0 of 3 faults tried, 0 caught"
    assert line({"spec": "007", "status": "skipped", "reason": "no changed source line to mutate"}) == \
        "fault check skipped: no changed source line"


def test_taken_over_faults_end_the_line_with_their_count():  # AC-294.3
    line = mutation.one_session_line
    assert line(result(carried=2)) == "fault check: 3 of 3 faults tried, 3 caught (2 from an earlier round)"
    assert line(result(tried=2, caught=2, carried=2)) == \
        "fault check incomplete: 2 of 3 faults tried, 2 caught (2 from an earlier round)"


def test_without_the_flag_the_traced_tests_run(repo, monkeypatch):
    seen = []
    real = passing_when((18, True), (17, False))

    def spy(root, files, timeout=None):
        seen.append(list(files))
        return real(root, files, timeout)
    monkeypatch.setattr(mutation, "run_tests", spy)
    mutation.mutate(repo, "007", base="main")
    assert seen and all(files == ["tests/cplat/test_units.py"] for files in seen)
