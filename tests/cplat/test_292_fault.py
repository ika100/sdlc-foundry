"""Spec 292 acceptance tests: the fault check of the one-session path (AC-292.5).

Seams as in spec 267: a real git repo with `scripts/cplat/` changed on a feature branch, `spec.repo_shape` set to platform,
`mutation.run_tests` and `mutation.clock` replaced. `--one-session` runs the whole fast suite per fault, at most 20 faults,
within 1,800 s, and says in one line how many faults it tried.
"""
import json

import cplat
import mutation
from test_267_mutation_platform import UNITS, BASE, git, passing_when, repo  # noqa: F401  (fixtures, helpers)

STRONG = ((18, True), (17, False))


def one_session(repo, **kw):
    return mutation.mutate(repo, "007", base="main", limit=20, budget=1800, all_tests=True, **kw)


def line(result):
    fn = getattr(mutation, "one_session_line", None)
    assert fn is not None, "mutation.one_session_line does not exist yet (spec 292)"
    return fn(result)


def test_every_fault_is_tried_and_counted_with_the_whole_suite_ac_292_5(repo, monkeypatch):  # AC-292.5
    seen = []
    real = passing_when(*STRONG)

    def run(root, files, timeout=None):
        seen.append(list(files))
        return real(root, files, timeout)
    monkeypatch.setattr(mutation, "run_tests", run)
    r = one_session(repo)
    assert (r["selected"], r["tried"], r["caught"], r["survivors"]) == (3, 3, 3, [])
    assert seen and all(files == [] for files in seen)                  # no traced-test list: the whole fast suite
    assert line(r) == "fault check: 3 of 3 faults caught"
    assert (repo / UNITS).read_text() != BASE                           # the working tree is as it was


def test_the_check_needs_no_test_that_names_a_criterion_ac_292_5(repo, monkeypatch):  # AC-292.5
    git(repo, "rm", "-q", "tests/cplat/test_units.py")
    git(repo, "commit", "-qm", "no test names a criterion")
    monkeypatch.setattr(mutation, "run_tests", passing_when(*STRONG))
    r = one_session(repo)
    assert r["status"] == "done" and r["tried"] == 3


def test_each_survivor_is_reported_and_the_build_is_not_stopped_by_the_score_ac_292_5(repo, monkeypatch):  # AC-292.5
    monkeypatch.setattr(mutation, "run_tests", passing_when((30, True)))
    r = one_session(repo)
    assert r["tried"] == r["selected"] == 3 and r["caught"] < 3
    assert f"{UNITS}:2 18 → 19" in r["survivors"]
    assert line(r) == f"fault check: {r['caught']} of 3 faults caught"


def test_a_run_that_cannot_try_them_all_says_how_many_it_tried_ac_292_5(repo, monkeypatch):  # AC-292.5
    now = {"t": 0.0}
    real = passing_when(*STRONG)

    def run(root, files, timeout=None):
        now["t"] += 900                                                  # the baseline and each fault take 15 minutes
        return real(root, files, timeout)
    monkeypatch.setattr(mutation, "clock", lambda: now["t"])
    monkeypatch.setattr(mutation, "run_tests", run)
    r = one_session(repo)
    assert r["selected"] == 3 and r["tried"] == 1
    assert line(r) == "fault check incomplete: 1 of 3 faults tried"


def test_without_a_changed_source_line_the_check_is_skipped_with_its_line_ac_292_5(repo, monkeypatch):  # AC-292.5
    (repo / UNITS).write_text(BASE)                                       # the feature changes only a prompt
    (repo / "plugins/component/prompt.md").write_text("two\n")
    git(repo, "commit", "-qam", "prompt only")
    monkeypatch.setattr(mutation, "run_tests", passing_when(*STRONG))
    r = one_session(repo)
    assert r["status"] == "skipped"
    assert line(r) == "fault check skipped: no changed source line"


def test_the_flag_sets_20_faults_and_1800_seconds_ac_292_5(repo, monkeypatch, capsys):  # AC-292.5
    monkeypatch.setattr(mutation, "run_tests", passing_when(*STRONG))
    rc = cplat.main(["spec", "--repo", str(repo), "mutate", "007", "--base", "main", "--one-session", "--json"])
    out = capsys.readouterr().out
    assert rc == 0, out
    r = json.loads(out)
    assert r["budget"] == 1800 and r["selected"] == 3 and r["tried"] == 3
