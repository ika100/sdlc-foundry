"""#936: the Python templates' `audit` and `deps-findings` recipes run pip-audit on an export of uv.lock, never on the
environment that runs it (journey 25: a venv without the dev extra fell back to devbox's pip-audit, which audited its own
Python and blocked the ship on packages the repo does not lock)."""

import json
import os
import re
import shutil
import stat
import subprocess

import pytest

import core
from waiting import with_prelude

TEMPLATES = core.PLATFORM_ROOT / "templates"
PYTHON = ["service-python", "library-python"]

# a stand-in for uv: `uv export` prints the locked requirements; any other uv call (such as `uv run pip-audit`, which
# found devbox's pip-less Nix pip-audit, #1244) is an error
UV = r"""#!/bin/sh
log="$UV_LOG"
if [ "$1" = export ]; then echo "export $*" >> "$log"; printf 'fastapi==0.120.0\nurllib3==2.8.0\n'; exit 0; fi
echo "unexpected uv $*" >> "$log"; exit 9
"""

# a stand-in for uvx: `uvx --from <spec> pip-audit ...` records its arguments and the requirements file it was given,
# and (for -f json -o) writes an empty report
UVX = r"""#!/bin/sh
log="$UV_LOG"
[ "$1" = --from ] || { echo "unexpected uvx $*" >> "$log"; exit 9; }
from="$2"; shift 2
[ "$1" = pip-audit ] || { echo "unexpected uvx $*" >> "$log"; exit 9; }
shift; echo "pip-audit --from $from $*" >> "$log"
while [ $# -gt 0 ]; do
  case "$1" in
    -r) cp "$2" "$UV_LOG.req"; shift ;;
    -o) echo '{"dependencies": [], "fixes": []}' > "$2"; shift ;;
  esac
  shift
done
exit 0
"""


def pinned_pip_audit(template):  # the pip-audit version the template's deps.sh pins
    return re.search(r"^PIP_AUDIT_VERSION=([0-9.]+)", (TEMPLATES / template / "scripts" / "deps.sh").read_text(), re.M).group(1)


def recipe(
    template, name
):  # one line of devbox.json; the service template's file holds Jinja, so it is not parsed as JSON
    line = re.search(
        rf'^\s*"{name}":\s*(".*"),?$',
        (TEMPLATES / template / "devbox.json").read_text(),
        re.M,
    ).group(1)
    return json.loads(line)


def run(template, tmp_path, *args, work=None, fake_uv=True):
    work = work or tmp_path / "repo"
    (work / "scripts").mkdir(parents=True)
    for f in ("deps.sh", "deps_pyproject.py"):
        shutil.copy(TEMPLATES / template / "scripts" / f, work / "scripts" / f)
    shutil.copy(TEMPLATES / template / "devbox.json", work / "devbox.json")
    if not (work / "uv.lock").exists():
        (work / "uv.lock").write_text("version = 1\n")
    bindir = tmp_path / "bin"
    bindir.mkdir()
    fakes = {"uvx": UVX, **({"uv": UV} if fake_uv else {})}
    for name, text in fakes.items():
        (bindir / name).write_text(with_prelude(text))
        (bindir / name).chmod((bindir / name).stat().st_mode | stat.S_IEXEC)
    log = tmp_path / "uv.log"
    env = {
        **os.environ,
        "PATH": f"{bindir}{os.pathsep}{os.environ['PATH']}",
        "UV_LOG": str(log),
    }
    script = tmp_path / "recipe.sh"
    script.write_text(" ".join(args) + "\n")
    proc = subprocess.run(
        ["sh", str(script)],
        cwd=work,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )
    return proc, log.read_text().splitlines(), log.with_name("uv.log.req")


@pytest.mark.parametrize("template", PYTHON)
def test_audit_checks_what_the_lock_pins(tmp_path, template):
    proc, calls, req = run(template, tmp_path, recipe(template, "audit"))
    assert proc.returncode == 0, proc.stderr
    assert (
        calls[0].startswith("export ")
        and "--locked" in calls[0]
        and "--all-extras" in calls[0]
    ), calls
    assert "--all-packages" in calls[0] and "--no-emit-workspace" in calls[0], calls
    audit = calls[1].split()
    assert (
        audit[:3] == ["pip-audit", "--from", f"pip-audit=={pinned_pip_audit(template)}"]
        and "-r" in audit
        and "--no-deps" in audit
        and "--disable-pip" in audit
    ), calls
    assert req.read_text() == "fastapi==0.120.0\nurllib3==2.8.0\n"


@pytest.mark.parametrize("template", PYTHON)
def test_findings_report_is_on_the_lock_too(tmp_path, template):
    out = tmp_path / "report.json"
    proc, calls, req = run(
        template, tmp_path, recipe(template, "deps-findings").replace('"$@"', str(out))
    )
    assert proc.returncode == 0, proc.stderr
    audit = calls[1].split()
    assert "-r" in audit and "-f" in audit and "json" in audit and str(out) in audit, (
        calls
    )
    assert json.loads(out.read_text())["dependencies"] == [] and req.is_file()


# #1244: a uv workspace whose root declares no dependency; its member depends on idna
WORKSPACE = {
    "pyproject.toml": """[project]
name = "ws"
version = "0.1.0"
requires-python = ">=3.12"
dependencies = []

[tool.uv.workspace]
members = ["app"]
""",
    "app/pyproject.toml": """[project]
name = "app"
version = "0.1.0"
requires-python = ">=3.12"
dependencies = ["idna==3.6"]

[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"
""",
    "uv.lock": """version = 1
revision = 3
requires-python = ">=3.12"

[manifest]
members = [
    "app",
    "ws",
]

[[package]]
name = "app"
version = "0.1.0"
source = { editable = "app" }
dependencies = [
    { name = "idna" },
]

[package.metadata]
requires-dist = [{ name = "idna", specifier = "==3.6" }]

[[package]]
name = "idna"
version = "3.6"
source = { registry = "https://pypi.org/simple" }
sdist = { url = "https://files.pythonhosted.org/packages/bf/3f/ea4b9117521a1e9c50344b909be7886dd00a519552724809bb1f486986c2/idna-3.6.tar.gz", hash = "sha256:9ecdbbd083b06798ae1e86adcbfe8ab1479cf864e4ee30fe4e46a003d12491ca", size = 175426 }
wheels = [
    { url = "https://files.pythonhosted.org/packages/c2/e7/a82b05cf63a603df6e68d59ae6a68bf5064484a0718ea5033660af4b54a9/idna-3.6-py3-none-any.whl", hash = "sha256:c05567e9c24a6b9faaa835c4821bad0590fbb9d5779e7caa6e1cc4978e7eb24f", size = 61567 },
]

[[package]]
name = "ws"
version = "0.1.0"
source = { virtual = "." }
""",
}


@pytest.mark.skipif(shutil.which("uv") is None, reason="needs uv to export the lock")
@pytest.mark.parametrize("template", PYTHON)
def test_workspace_members_dependencies_are_audited(tmp_path, template):
    work = tmp_path / "repo"
    for rel, text in WORKSPACE.items():
        (work / rel).parent.mkdir(parents=True, exist_ok=True)
        (work / rel).write_text(text)
    proc, calls, req = run(template, tmp_path, recipe(template, "audit"), work=work, fake_uv=False)
    assert proc.returncode == 0, proc.stderr
    pins = [line.strip() for line in req.read_text().splitlines() if line.strip() and not line.lstrip().startswith("#")]
    assert pins == ["idna==3.6"], req.read_text()  # the member's dependency, no workspace member as a requirement
