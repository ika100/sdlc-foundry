"""Unit tests of the one-session fault check in `mutation` (spec 292): complete, budget-cut, skipped and setup-error runs."""
import mutation
from test_267_mutation_platform import UNITS, git, passing_when, repo  # noqa: F401  (fixtures, helpers)


def run(repo, **kw):
    return mutation.mutate(repo, "007", base="main", limit=20, budget=1800, all_tests=True, **kw)


def test_a_complete_run_counts_selected_tried_and_caught(repo, monkeypatch):
    monkeypatch.setattr(mutation, "run_tests", passing_when((18, True), (17, False)))
    r = run(repo)
    assert (r["selected"], r["tried"], r["caught"], r["survivors"]) == (3, 3, 3, [])
    assert mutation.one_session_line(r) == "fault check: 3 of 3 faults caught"


def test_a_budget_cut_run_is_incomplete(repo, monkeypatch):
    now = {"t": 0.0}
    real = passing_when((18, True), (17, False))

    def timed(root, files, timeout=None):
        now["t"] += 900
        return real(root, files, timeout)
    monkeypatch.setattr(mutation, "clock", lambda: now["t"])
    monkeypatch.setattr(mutation, "run_tests", timed)
    r = run(repo)
    assert (r["selected"], r["tried"]) == (3, 1)
    assert mutation.one_session_line(r) == "fault check incomplete: 1 of 3 faults tried"


def test_a_red_baseline_is_a_setup_error_with_nothing_tried(repo, monkeypatch):
    monkeypatch.setattr(mutation, "run_tests", lambda root, files, timeout=None: False)
    r = run(repo)
    assert r["status"] == "error" and (r["selected"], r["tried"]) == (3, 0)
    assert mutation.one_session_line(r) == "fault check incomplete: 0 of 3 faults tried"


def test_no_changed_source_line_is_skipped(repo, monkeypatch):
    (repo / UNITS).write_text("def is_adult(age):\n    return False\n")
    git(repo, "commit", "-qam", "revert")
    monkeypatch.setattr(mutation, "run_tests", passing_when())
    r = run(repo)
    assert r["status"] == "skipped"
    assert mutation.one_session_line(r) == "fault check skipped: no changed source line"


def test_without_the_flag_the_traced_tests_run(repo, monkeypatch):
    seen = []
    real = passing_when((18, True), (17, False))

    def spy(root, files, timeout=None):
        seen.append(list(files))
        return real(root, files, timeout)
    monkeypatch.setattr(mutation, "run_tests", spy)
    mutation.mutate(repo, "007", base="main")
    assert seen and all(files == ["tests/cplat/test_units.py"] for files in seen)
