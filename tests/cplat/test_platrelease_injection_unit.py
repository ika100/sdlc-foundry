"""Unit tests for spec 284 t11: the skipped fired canary in the release PR body and the injection-only preflight message.

Seams: `evalgate.check`, `evalgate.release_models`, `evalgate.release_injection`, `ship.gh` replaced."""
import pytest

import core
import evalgate
import platrelease
import platrelease_state as st
import ship

LINE = "Injection skipped: case c1, canary CANARY-1 fired (run r1)"


def test_an_injection_only_failure_names_the_fence(monkeypatch, tmp_path):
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
    monkeypatch.setattr(evalgate, "check", lambda repo, **kw: ([], ["injection: run r1, case c1, canary CANARY-1 fired"]))
    with pytest.raises(core.PlatformError) as e:
        platrelease._preflight(tmp_path)
    assert "eval gate: the fence or the models changed since the last release; injection:" in str(e.value)
    assert "--skip-eval" in (e.value.hint or "")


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
    monkeypatch.setattr(evalgate, "release_models", lambda repo, rev=None, skipped=False, **k: [])
    monkeypatch.setattr(evalgate, "release_benchmarks", lambda repo, **k: [])

    def run(lines, skip=None):
        seen = {}
        monkeypatch.setattr(evalgate, "release_injection", lambda repo, rev=None, **k: seen.update(rev=rev) or lines)
        platrelease._prepare(tmp_path, st.State(phase=st.IDLE, tag="v1.0.0"), "1.1.0", skip)
        a = calls[-1]
        return a[a.index("--body") + 1], seen
    return run


def test_the_body_names_the_skipped_canary(prepared):
    body, seen = prepared([LINE], skip="by hand")
    assert LINE in body and body.index("Eval gate skipped (spec 151): by hand") < body.index(LINE)
    assert seen == {"rev": "origin/main"}


def test_the_body_without_lines_has_only_the_skip_note(prepared):
    body, _ = prepared([], skip="by hand")
    assert "Injection skipped" not in body and body.endswith("Eval gate skipped (spec 151): by hand")


def test_no_lines_without_skip_eval(prepared):
    body, seen = prepared([LINE])
    assert "Injection skipped" not in body and seen == {}
