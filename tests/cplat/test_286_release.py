"""Spec 286 acceptance tests: `cplat platform release` judges quick-task and build on three graded runs and names them in the
release PR body (AC-286.8, AC-286.9).

Seams (as in the spec 281 and 284 release tests): `evalgate.check`, `evalgate.release_models`, `evalgate.release_benchmarks`,
`evalgate.release_injection` and `ship.gh` replaced; git and the checks inside `_prepare` replaced."""
import pytest

import core
import evalgate
import platrelease
import platrelease_state as st
import ship


def preflight_world(monkeypatch, check):
    def fake_git(repo, *args, check=True):
        if args[0] == "config":
            return "x"
        if args[0] == "rev-parse":
            return "abc"
        if args[0] == "show":
            return "## [Unreleased]\n\ncontent\n"
        return ""
    monkeypatch.setattr(platrelease, "_git", fake_git)
    monkeypatch.setattr(platrelease, "_fragments_at", lambda repo, ref: [])
    monkeypatch.setattr(evalgate, "check", check)


def test_the_preflight_asks_for_three_trials_of_quick_task_and_build_ac_286_8(monkeypatch, tmp_path):  # AC-286.8
    seen = []
    preflight_world(monkeypatch, lambda repo, *a, **kw: seen.append(kw) or ([], []))
    platrelease._preflight(tmp_path)
    assert seen == [{"trials": {"quick-task": 3, "build": 3}}] and seen[0]["trials"] == evalgate.RELEASE_TRIALS


def test_a_failing_gate_keeps_the_message_form_and_the_skip_hint_ac_286_8(monkeypatch, tmp_path):  # AC-286.8
    line = "quick-task: pass^3 no, pass@3 yes (2 of 3 passed; runs q3, q2, q1)"
    preflight_world(monkeypatch, lambda repo, **kw: (["plugins/svc/agents/coder.md"], [line]))
    with pytest.raises(core.PlatformError) as e:
        platrelease._preflight(tmp_path)
    assert f"eval gate: 1 prompt file(s) changed since the last release and {line}" in str(e.value)
    assert "--skip-eval" in (e.value.hint or "")
    assert hasattr(evalgate, "RELEASE_TRIALS")


def test_skip_eval_does_not_run_the_gate_ac_286_8(monkeypatch, tmp_path):  # AC-286.8
    preflight_world(monkeypatch, lambda repo, **kw: pytest.fail("the gate must not run"))
    platrelease._preflight(tmp_path, "benchmark sample repo is down")
    assert hasattr(evalgate, "release_benchmarks")


@pytest.fixture()
def prepared(monkeypatch, tmp_path):
    (tmp_path / "docs").mkdir()
    (tmp_path / platrelease.CHANGELOG).write_text("# C\n")
    calls = []
    monkeypatch.setattr(platrelease, "_git", lambda repo, *args, check=True: "0" if args[0] == "rev-list" else "")
    monkeypatch.setattr(platrelease, "_check", lambda *a: None)
    monkeypatch.setattr(platrelease.changelog, "read_fragments", lambda repo: [])
    monkeypatch.setattr(platrelease.changelog, "move_unreleased", lambda *a: "# C\n")
    monkeypatch.setattr(st, "today", lambda: __import__("datetime").date(2026, 1, 1))
    monkeypatch.setattr(ship, "gh", lambda args, cwd, check=True: calls.append(list(args)) or "https://x/pull/1\n")
    monkeypatch.setattr(evalgate, "release_injection", lambda repo, rev=None, **k: [])

    def run(lines, models=(), skip=None):
        seen = []
        monkeypatch.setattr(evalgate, "release_models", lambda repo, rev=None, skipped=False, **k: list(models))
        assert hasattr(evalgate, "release_benchmarks"), "evalgate.release_benchmarks is missing"
        monkeypatch.setattr(evalgate, "release_benchmarks", lambda repo, rev=None, **k: seen.append(rev) or list(lines))
        platrelease._prepare(tmp_path, st.State(phase=st.IDLE, tag="v1.0.0"), "1.1.0", skip)
        a = calls[-1]
        return a[a.index("--body") + 1], seen
    return run


LINES = ["Benchmark: quick-task pass^3 yes, pass@3 yes (runs q3, q2, q1)", "Benchmark: build pass^3 yes, pass@3 yes (runs b3, b2, b1)"]


def test_the_body_carries_one_benchmark_line_per_workflow_ac_286_9(prepared):  # AC-286.9
    body, seen = prepared(LINES)
    assert "\n".join(LINES) in body and seen == ["origin/main"]
    assert body.index("Opened by cplat platform release.") < body.index(LINES[0]) < body.index(LINES[1])


def test_the_benchmark_lines_come_after_the_model_lines_ac_286_9(prepared):  # AC-286.9
    body, _ = prepared(LINES, models=["Models: sonnet a -> b; benchmark runs: q3, b3"])
    assert body.index("Models: sonnet") < body.index(LINES[0])


def test_the_body_without_lines_is_unchanged_ac_286_9(prepared):
    body, _ = prepared([])      # AC-286.9
    assert "Benchmark:" not in body and body.endswith("Opened by cplat platform release.")


def test_skip_eval_writes_no_benchmark_lines_ac_286_9(prepared):  # AC-286.9
    body, seen = prepared(LINES, skip="by hand")
    assert "Benchmark:" not in body and seen == []
    assert body.endswith("Eval gate skipped (spec 151): by hand")
