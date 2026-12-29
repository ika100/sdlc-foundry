"""#1708: a smoke browser that cannot start is an environment failure with the install command, not a code failure."""
import pytest

import smoke as _smoke


def mod(name):
    return _smoke

OUT = {
    "libs": "browserType.launch: error while loading shared libraries: libatk-1.0.so.0 (exit code 127)",
    "fonts": "Fontconfig error: Cannot load default config file\nFATAL:third_party/skia/src/ports/x.cpp:163] Not implemented.",
}


def attempt(output, *kinds):
    smoke = mod("smoke")
    return smoke.Attempt(1, [(k, f"t{i}") for i, k in enumerate(kinds)], kinds.count("PASS"), kinds.count("FAIL"), 0, output, 0.0)


@pytest.mark.parametrize("case", ["libs", "fonts"])
def test_a_broken_browser_is_environment_even_when_the_url_answers(monkeypatch, case):
    monkeypatch.setattr(mod("smoke"), "status", lambda *a, **k: 200)
    assert mod("smoke").classify("http://x", attempt(OUT[case], "FAIL", "FAIL")) == "environment"


def test_a_passing_test_or_plain_output_stays_application(monkeypatch):
    monkeypatch.setattr(mod("smoke"), "status", lambda *a, **k: 200)
    assert mod("smoke").classify("http://x", attempt(OUT["libs"], "PASS", "FAIL")) == "application"
    assert mod("smoke").classify("http://x", attempt("expected 1 got 2", "FAIL")) == "application"


def test_the_result_names_the_install_command(tmp_path, monkeypatch):
    smoke = mod("smoke")
    res = smoke._result(tmp_path, None, "dev", "http://x", attempt(OUT["libs"], "FAIL"), "red", failure_class="environment")
    assert "playwright install --with-deps chromium" in res.reason
    assert any("playwright install" in ln for ln in res.lines())
