"""Unit tests for spec 286 t6: the release judges three graded runs and names them in the PR body.

Seams: `evalgate.check`, `evalgate.release_models`, `evalgate.release_benchmarks`, `ship.gh` replaced."""
import evalgate
import platrelease
import platrelease_state as st
import ship


def test_preflight_passes_the_release_trials(monkeypatch, tmp_path):
    def fake_git(repo, *args, check=True):
        if args[0] == "config":
            return "x"
        if args[0] == "rev-parse":
            return "abc"
        if args[0] == "show":
            return "## [Unreleased]\n\ncontent\n"
        return ""
    seen = {}
    monkeypatch.setattr(platrelease, "_git", fake_git)
    monkeypatch.setattr(platrelease, "_fragments_at", lambda repo, ref: [])
    monkeypatch.setattr(evalgate, "check", lambda repo, **kw: seen.update(kw) or ([], []))
    platrelease._preflight(tmp_path)
    assert seen == {"trials": evalgate.RELEASE_TRIALS}
    assert evalgate.RELEASE_TRIALS == {"quick-task": 3, "build": 3}


def _prepare(monkeypatch, tmp_path, bench, skip=None):
    (tmp_path / "docs").mkdir(exist_ok=True)
    (tmp_path / platrelease.CHANGELOG).write_text("# C\n")
    calls = []
    monkeypatch.setattr(platrelease, "_git", lambda repo, *args, check=True: "0" if args[0] == "rev-list" else "")
    monkeypatch.setattr(platrelease, "_check", lambda *a: None)
    monkeypatch.setattr(platrelease.changelog, "read_fragments", lambda repo: [])
    monkeypatch.setattr(platrelease.changelog, "move_unreleased", lambda *a: "# C\n")
    monkeypatch.setattr(st, "today", lambda: __import__("datetime").date(2026, 1, 1))
    monkeypatch.setattr(ship, "gh", lambda args, cwd, check=True: calls.append(list(args)) or "https://x/pull/1\n")
    monkeypatch.setattr(evalgate, "release_models", lambda repo, **k: [])
    monkeypatch.setattr(evalgate, "release_injection", lambda repo, **k: [])
    monkeypatch.setattr(evalgate, "release_benchmarks", lambda repo, **k: bench)
    platrelease._prepare(tmp_path, st.State(phase=st.IDLE, tag="v1.0.0"), "1.1.0", skip)
    a = calls[-1]
    return a[a.index("--body") + 1]


def test_the_body_holds_one_benchmark_line_per_workflow(monkeypatch, tmp_path):
    lines = ["Benchmark: quick-task pass^3 yes, pass@3 yes (runs a, b, c)",
             "Benchmark: build pass^3 no, pass@3 yes (runs d, e, f)"]
    body = _prepare(monkeypatch, tmp_path, lines)
    assert all(ln in body for ln in lines)


def test_skip_eval_writes_no_benchmark_line(monkeypatch, tmp_path):
    body = _prepare(monkeypatch, tmp_path, ["Benchmark: build pass^3 yes, pass@3 yes (runs a, b, c)"], skip="by hand")
    assert "Benchmark:" not in body
