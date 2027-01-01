"""Unit tests for spec 281 t5: the model-only preflight message and the model lines in the release PR body.

Seams: `evalgate.check`, `evalgate.release_models`, `ship.gh` replaced; git and the checks inside `_prepare` replaced."""
import pytest

import core
import evalgate
import platrelease
import platrelease_state as st
import ship


def _preflight_world(monkeypatch, tmp_path, check):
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


def test_a_model_only_failure_says_the_models_changed(monkeypatch, tmp_path):
    _preflight_world(monkeypatch, tmp_path, lambda repo, **kw: ([], ["model sonnet: a -> b", "build: run it"]))
    with pytest.raises(core.PlatformError) as e:
        platrelease._preflight(tmp_path)
    assert "eval gate: the models changed since the last release; model sonnet: a -> b; build: run it" in str(e.value)
    assert "--skip-eval" in (e.value.hint or "")


def test_a_prompt_failure_keeps_its_message(monkeypatch, tmp_path):
    _preflight_world(monkeypatch, tmp_path, lambda repo, **kw: (["p.md"], ["build: run it"]))
    with pytest.raises(core.PlatformError) as e:
        platrelease._preflight(tmp_path)
    assert "eval gate: 1 prompt file(s) changed since the last release and build: run it" in str(e.value)


@pytest.fixture()
def prepared(monkeypatch, tmp_path):
    (tmp_path / "docs").mkdir()
    (tmp_path / platrelease.CHANGELOG).write_text("# C\n")
    calls = []

    def fake_git(repo, *args, check=True):
        return "0" if args[0] == "rev-list" else ""
    monkeypatch.setattr(platrelease, "_git", fake_git)
    monkeypatch.setattr(platrelease, "_check", lambda *a: None)
    monkeypatch.setattr(platrelease.changelog, "read_fragments", lambda repo: [])
    monkeypatch.setattr(platrelease.changelog, "move_unreleased", lambda *a: "# C\n")
    monkeypatch.setattr(st, "today", lambda: __import__("datetime").date(2026, 1, 1))
    monkeypatch.setattr(ship, "gh", lambda args, cwd, check=True: calls.append(list(args)) or "https://x/pull/1\n")

    monkeypatch.setattr(evalgate, "release_benchmarks", lambda repo, **k: [])   # spec 286: own tests in the trials file

    def run(lines, skip=None):
        seen = {}
        monkeypatch.setattr(evalgate, "release_models",
                            lambda repo, rev=None, skipped=False, **k: seen.update(rev=rev, skipped=skipped) or lines)
        platrelease._prepare(tmp_path, st.State(phase=st.IDLE, tag="v1.0.0"), "1.1.0", skip)
        a = calls[-1]
        return a[a.index("--body") + 1], seen
    return run


def test_the_body_carries_the_model_lines(prepared):
    body, seen = prepared(["Models: sonnet a -> b; benchmark runs: r1"])
    assert body.endswith("\n\nModels: sonnet a -> b; benchmark runs: r1")
    assert seen == {"rev": "origin/main", "skipped": False}


def test_the_body_without_lines_is_unchanged(prepared):
    body, _ = prepared([])
    assert "Models:" not in body and body.endswith("Opened by cplat platform release.")


def test_skip_eval_lines_come_before_the_skip_note(prepared):
    body, seen = prepared(["Models: sonnet a -> b; benchmark runs: none"], skip="by hand")
    assert seen["skipped"] is True
    assert body.index("Models:") < body.index("Eval gate skipped (spec 151): by hand")
