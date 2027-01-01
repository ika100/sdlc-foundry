"""Internals of scripts/template-install.py: probe choice, template selection, download detection, probe script."""

import importlib.util
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "template-install.py"
_spec = importlib.util.spec_from_file_location("template_install_internals_mod", SCRIPT)
assert _spec and _spec.loader
ti = importlib.util.module_from_spec(_spec)
sys.modules.setdefault("template_install_internals_mod", ti)
_spec.loader.exec_module(ti)


@pytest.mark.parametrize(("name", "command"), [
    ("python", "python --version"),
    ("jdk21", "java -version"),
    ("dotnet-sdk_10", "dotnet --version"),
    ("go", "go version"),
    ("golangci-lint", "golangci-lint version"),
    ("uv", "uv --version"),
])
def test_probe_command(name, command):
    assert ti.probe_command(name) == command


def test_package_name_is_the_part_before_the_at():
    assert ti.package_name("pip-audit@2.10.1") == "pip-audit"
    assert ti.package_name("jdk21") == "jdk21"


@pytest.mark.parametrize("text", ["error: unable to download 'x'", "curl: (6) boom", "HTTP error 503", "Connection reset by peer"])
def test_download_errors_are_recognised(text):
    assert ti.is_download_error(text)


def test_a_build_error_is_no_download_error():
    assert not ti.is_download_error("error: build of 'x' failed")


def test_select_ignores_unrelated_template_files_on_a_pull_request():
    chosen = ti.select_templates("pull_request", ["templates/a/README.md", "templates/b/devbox.lock"], ["a", "b"])
    assert chosen == ["b"]


def test_probe_script_prints_one_probe_line_per_package():
    script = ti.probe_script(["python@3.12", "jdk21"])
    assert 'echo "PROBE python $rc"' in script and "java -version" in script
