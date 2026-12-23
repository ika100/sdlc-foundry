"""Unit tests of the admission step (spec 265, AC-265.12)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

import dispatch_admission as da


def _answer(monkeypatch, text, code=0):
    seen = {}

    def run(cmd, stdin_text, cwd, timeout):
        seen.update(cmd=cmd, stdin=stdin_text, cwd=cwd, timeout=timeout)
        return code, text

    monkeypatch.setattr(da, "run", run)
    return seen


def test_command_flag_then_env_then_none(monkeypatch):
    monkeypatch.delenv(da.ENV, raising=False)
    assert da.command(None) is None
    monkeypatch.setenv(da.ENV, "a b")
    assert da.command(None) == ["a", "b"]
    assert da.command("c 'd e'") == ["c", "d e"]


def test_no_command_approves_without_value(tmp_path):
    assert da.ask(None, {}, tmp_path) == da.Verdict(True)


def test_approve_with_value_and_issue(monkeypatch, tmp_path):
    seen = _answer(monkeypatch, json.dumps({"admit": True, "value": "v", "issue": {"title": "t", "body": "b"}}))
    verdict = da.ask(["x"], {"item": "#1"}, tmp_path)
    assert verdict == da.Verdict(True, "v", {"title": "t", "body": "b"})
    assert json.loads(seen["stdin"]) == {"item": "#1"}
    assert seen["cwd"] == tmp_path and seen["timeout"] == 120


def test_approve_plain(monkeypatch, tmp_path):
    _answer(monkeypatch, '{"admit": true}')
    assert da.ask(["x"], {}, tmp_path) == da.Verdict(True)


def test_decline(monkeypatch, tmp_path):
    _answer(monkeypatch, '{"admit": false, "reason": "no"}')
    assert da.ask(["x"], {}, tmp_path) == da.Verdict(False, reason="no")


@pytest.mark.parametrize(
    ("text", "why"),
    [
        ("nope", "answer is not a JSON object"),
        ("[1]", "answer is not a JSON object"),
        ('{"admit": "yes"}', "admit is not true or false"),
        ('{}', "admit is not true or false"),
        (json.dumps({"admit": True, "value": "x" * 4097}), "value is longer than 4096 characters"),
        ('{"admit": true, "issue": {"title": "t"}}', "issue needs a title and a body"),
    ],
)
def test_failures(monkeypatch, tmp_path, text, why):
    _answer(monkeypatch, text)
    with pytest.raises(da.Failed, match=why):
        da.ask(["x"], {}, tmp_path)


def test_value_at_limit_is_fine(monkeypatch, tmp_path):
    _answer(monkeypatch, json.dumps({"admit": True, "value": "x" * 4096}))
    assert len(da.ask(["x"], {}, tmp_path).value) == 4096


def test_run_exit_code_and_first_stderr_line(tmp_path):
    code = "import sys; sys.stderr.write('bad\\nmore'); sys.exit(3)"
    with pytest.raises(da.Failed, match=r"^exit 3: bad$"):
        da.run([sys.executable, "-c", code], "", tmp_path, 10)


def test_run_timeout_and_missing_command(tmp_path):
    with pytest.raises(da.Failed, match=r"timed out after 1 s"):
        da.run([sys.executable, "-c", "import time; time.sleep(5)  # fake-delay: outlives the 1 s timeout"], "", tmp_path, 1)
    with pytest.raises(da.Failed):
        da.run([str(Path(tmp_path) / "missing")], "", tmp_path, 1)


def test_run_passes_stdin(tmp_path):
    code = "import sys; sys.stdout.write(sys.stdin.read())"
    assert da.run([sys.executable, "-c", code], "hi", tmp_path, 10) == (0, "hi")
