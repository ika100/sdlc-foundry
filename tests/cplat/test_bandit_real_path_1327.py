"""#1327: the Python templates' bandit recipe scans the package's real src directories and never passes without scanning."""

import os
import subprocess

import pytest

import core
from waiting import with_prelude

TEMPLATES = core.PLATFORM_ROOT / "templates"
PYTHON = ["service-python", "library-python"]

# a stand-in for uv: `uv run bandit --version` succeeds unless NO_BANDIT is set; `uv run bandit -r ...` logs its paths
UV = """#!/bin/sh
[ "$1" = run ] && [ "$2" = bandit ] || exit 9
if [ "$3" = --version ]; then [ -z "$NO_BANDIT" ]; exit $?; fi
echo "$*" >> "$UV_LOG"
"""


def run(template, repo, tmp_path, **env):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    uv = bin_dir / "uv"
    uv.write_text(with_prelude(UV))
    uv.chmod(0o755)
    log = tmp_path / "uv.log"
    e = {**os.environ, "PATH": f"{bin_dir}:{os.environ['PATH']}", "UV_LOG": str(log), **env}
    e.pop("NO_BANDIT", None) if "NO_BANDIT" not in env else None
    r = subprocess.run(["bash", str(TEMPLATES / template / "scripts" / "deps.sh"), "bandit"],
                       cwd=repo, env=e, capture_output=True, text=True)
    return r, (log.read_text() if log.exists() else "")


@pytest.mark.parametrize("template", PYTHON)
def test_the_recipe_calls_the_script(template):
    text = (TEMPLATES / template / "devbox.json").read_text()   # Jinja in service-python: not parseable as JSON
    assert '"bandit":         "bash scripts/deps.sh bandit"' in text
    assert "bandit -r src/" not in text


@pytest.mark.parametrize("template", PYTHON)
def test_a_workspace_member_src_is_scanned(template, tmp_path):
    repo = tmp_path / "repo"
    (repo / "app" / "src").mkdir(parents=True)
    r, log = run(template, repo, tmp_path)
    assert r.returncode == 0, r.stderr
    assert "-r app/src" in log


@pytest.mark.parametrize("template", PYTHON)
def test_a_missing_src_fails(template, tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    r, log = run(template, repo, tmp_path)
    assert r.returncode != 0
    assert "nothing would be scanned" in r.stderr
    assert log == ""


@pytest.mark.parametrize("template", PYTHON)
def test_missing_bandit_names_the_fix(template, tmp_path):
    repo = tmp_path / "repo"
    (repo / "src").mkdir(parents=True)
    r, _ = run(template, repo, tmp_path, NO_BANDIT="1")
    assert r.returncode != 0
    assert "uv add --dev bandit" in r.stderr
