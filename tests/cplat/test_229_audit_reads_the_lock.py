"""Spec 229: the `audit` and `deps-findings` recipes of the Python, Java and .NET templates read only the lock file.

Java and .NET scan a staging dir of git-tracked files (AC-229.4); an unreadable or stale lock fails with one line and no
scanner run (AC-229.5); existing repos get the recipes through /platform:update (AC-229.7). The scanners are fakes that
record what they were given; git is real."""

import fnmatch
import json
import os
import re
import shutil
import stat
import subprocess

import pytest
import yaml

import core
import deps
import update
from waiting import with_prelude

TEMPLATES = core.PLATFORM_ROOT / "templates"
JAVA = ["service-java", "library-java"]
DOTNET = ["service-dotnet", "library-dotnet"]
PYTHON = ["service-python", "library-python"]
ALL = PYTHON + JAVA + DOTNET

TRIVY = r"""#!/bin/sh
# records the scan target and the files below it; reports a HIGH finding for every file below the target that holds the
# vulnerable package (marker VULNERABLE-PACKAGE), so scanning an untracked virtualenv or node_modules is a visible finding
log="$FAKE_LOG"
out=""; last=""; code=0
while [ $# -gt 0 ]; do
  [ "$1" = --output ] && out="$2"
  [ "$1" = --exit-code ] && code="$2"
  last="$1"; shift
done
echo "trivy" >> "$log"
echo "pwd $(pwd -P)" >> "$log"
echo "target $last" >> "$log"
(cd "$last" && find . -type f | sed 's|^\./||' | sort | sed 's/^/file /') >> "$log"
results=""
for f in $(cd "$last" && grep -rl VULNERABLE-PACKAGE . 2>/dev/null | sort); do
  v='{"PkgName": "vuln:lib", "InstalledVersion": "1.0.0", "VulnerabilityID": "CVE-2099-0001", "Severity": "HIGH", "FixedVersion": "1.0.1"}'
  results="${results:+$results, }{\"Target\": \"$f\", \"Vulnerabilities\": [$v]}"
done
[ -n "$out" ] && echo "{\"Results\": [$results]}" > "$out"
if [ -n "$results" ]; then
  [ -z "$out" ] && echo "FINDING CVE-2099-0001 vuln:lib 1.0.0"
  exit "$code"
fi
exit 0
"""

MVN = r"""#!/bin/sh
echo "mvn $*" >> "$FAKE_LOG"
[ -n "$MVN_FAIL" ] && { echo "mvn exploded" >&2; exit 1; }
exit 0
"""

DOTNET_FAKE = r"""#!/bin/sh
echo "dotnet $*" >> "$FAKE_LOG"
[ -n "$DOTNET_FAIL" ] && { echo "restore exploded" >&2; exit 1; }
exit 0
"""

UV = r"""#!/bin/sh
if [ "$1" = export ]; then
  echo "uv export $*" >> "$FAKE_LOG"
  [ -n "$UV_EXPORT_FAIL" ] && { echo "uv: lock needs updating" >&2; exit 2; }
  printf 'fastapi==0.120.0\n'; exit 0
fi
echo "unexpected uv $*" >> "$FAKE_LOG"; exit 9
"""

UVX = r"""#!/bin/sh
echo "pip-audit $*" >> "$FAKE_LOG"
while [ $# -gt 0 ]; do
  [ "$1" = -o ] && echo '{"dependencies": [], "fixes": []}' > "$2"
  shift
done
exit 0
"""


def recipe(template, name):  # one line of devbox.json[.jinja]; the Jinja files are not parsed as JSON
    path = next(p for p in (TEMPLATES / template / "devbox.json", TEMPLATES / template / "devbox.json.jinja") if p.is_file())
    line = re.search(rf'^\s*"{name}":\s*(".*"),?$', path.read_text(), re.M).group(1)
    return json.loads(line)


VULNERABLE = "VULNERABLE-PACKAGE\n"  # content of the untracked fixture files: the known-vulnerable package (A5)


def build(tmp_path, template, tracked, untracked=(), git=True):
    """A work dir with the template's scripts, `tracked` files (git add) and `untracked` files; returns (work, bin, log)."""
    work = tmp_path / "repo"
    shutil.copytree(TEMPLATES / template / "scripts", work / "scripts")
    if git:
        subprocess.run(["git", "init", "-q"], cwd=work, check=True)
    for rel in (*tracked, *untracked):
        (work / rel).parent.mkdir(parents=True, exist_ok=True)
        (work / rel).write_text(VULNERABLE if rel in untracked else "x\n")
    if git and tracked:
        subprocess.run(["git", "add", "-f", *tracked], cwd=work, check=True)
    bindir = tmp_path / "bin"
    bindir.mkdir()
    for name, text in {"trivy": TRIVY, "mvn": MVN, "dotnet": DOTNET_FAKE, "uv": UV, "uvx": UVX}.items():
        (bindir / name).write_text(with_prelude(text))
        (bindir / name).chmod((bindir / name).stat().st_mode | stat.S_IEXEC)
    return work, bindir, tmp_path / "fake.log"


def run(work, bindir, log, script, **env):
    base = {k: v for k, v in os.environ.items() if k not in ("NVD_API_KEY", "VIRTUAL_ENV")}
    base.update({"PATH": f"{bindir}{os.pathsep}{base['PATH']}", "FAKE_LOG": str(log), **env})
    return subprocess.run(["sh", "-c", script], cwd=work, env=base, capture_output=True, text=True, timeout=60)


def calls(log):
    return log.read_text().splitlines() if log.exists() else []


def last_line(proc):
    return proc.stderr.strip().splitlines()[-1] if proc.stderr.strip() else ""


def findings_step(monkeypatch, work, bindir, log, template):
    """`cplat deps findings` over the repo, its deps-findings recipe run through the fakes; returns the findings."""
    log.unlink(missing_ok=True)
    if (work / "pom.xml").is_file():
        (work / "pom.xml").write_text("<project/>\n")  # a manifest the findings step can read
    (work / "devbox.json").write_text(json.dumps({"shell": {"scripts": {"deps-findings": recipe(template, "deps-findings")}}}))

    def devbox(repo, args, timeout=None):
        return run(work, bindir, log, recipe(template, "deps-findings").replace('"$@"', args[-1]))

    monkeypatch.setattr(deps, "devbox", devbox)
    monkeypatch.setattr(deps, "shape_of", lambda repo: template)
    return deps.findings(work)


def files_scanned(log):
    return [c.split(" ", 1)[1] for c in calls(log) if c.startswith("file ")]


# ---------------- AC-229.4: only git-tracked lock files are scanned ----------------

JAVA_TRACKED = ["pom.xml", "module-a/pom.xml", "src/main/App.java", "README.md"]
JAVA_UNTRACKED = [".venv/lib/python3.12/site-packages/vuln/METADATA", "node_modules/left-pad/package.json", "target/classes/A.class"]
DOTNET_TRACKED = ["src/App/packages.lock.json", "src/Lib/packages.lock.json", "src/App/obj/packages.lock.json", "Directory.Packages.props", "src/App/App.csproj"]
DOTNET_UNTRACKED = [".venv/lib/python3.12/site-packages/vuln/METADATA", "node_modules/a/packages.lock.json", "tools/bin/packages.lock.json"]


@pytest.mark.parametrize("name", ["audit", "deps-findings"])
@pytest.mark.parametrize("template", JAVA)
def test_java_scans_only_the_tracked_poms(tmp_path, monkeypatch, template, name):  # AC-229.4
    work, bindir, log = build(tmp_path, template, JAVA_TRACKED, JAVA_UNTRACKED)
    out = tmp_path / "report.json"
    proc = run(work, bindir, log, recipe(template, name).replace('"$@"', str(out)))
    assert proc.returncode == 0, proc.stderr
    assert "CVE-2099" not in proc.stdout + proc.stderr  # the vulnerable package of the untracked dir is no finding
    assert files_scanned(log) == ["module-a/pom.xml", "pom.xml"], calls(log)
    assert f"pwd {os.path.realpath(work)}" in calls(log)  # from the repo root, so .trivyignore keeps applying
    if name == "deps-findings":
        assert json.loads(out.read_text()) == {"Results": []}
    assert findings_step(monkeypatch, work, bindir, log, template) == []  # `cplat deps findings` reports none


@pytest.mark.parametrize("name", ["audit", "deps-findings"])
@pytest.mark.parametrize("template", DOTNET)
def test_dotnet_scans_only_the_tracked_lock_files(tmp_path, monkeypatch, template, name):  # AC-229.4
    work, bindir, log = build(tmp_path, template, DOTNET_TRACKED, DOTNET_UNTRACKED)
    out = tmp_path / "report.json"
    proc = run(work, bindir, log, recipe(template, name).replace('"$@"', str(out)))
    assert proc.returncode == 0, proc.stderr
    assert "CVE-2099" not in proc.stdout + proc.stderr
    assert files_scanned(log) == ["src/App/packages.lock.json", "src/Lib/packages.lock.json"], calls(log)
    assert f"pwd {os.path.realpath(work)}" in calls(log)
    if name == "deps-findings":
        assert json.loads(out.read_text()) == {"Results": []}
    assert findings_step(monkeypatch, work, bindir, log, template) == []  # `cplat deps findings` reports none


@pytest.mark.parametrize("template", JAVA)
def test_java_audit_recipe_is_the_platform_owned_script(template):  # AC-229.4
    assert recipe(template, "audit") == "bash scripts/deps.sh audit"


# ---------------- AC-229.5: an unreadable or stale lock fails with one line, no scanner ----------------

LINE = re.compile(r"^(audit|deps-findings): (uv\.lock|pom\.xml|packages\.lock\.json): .+ failed( \(.+\))?$")


def assert_failed(proc, log, out, expected):
    assert proc.returncode == 1, (proc.returncode, proc.stderr)
    assert last_line(proc) == expected, proc.stderr
    assert LINE.match(expected)
    scanner = re.compile(r"\b(trivy|pip-audit|uvx)\b|^unexpected uvx? ")
    assert not [c for c in calls(log) if scanner.search(c)], calls(log)  # no scanner ran, no stray uv/uvx call
    assert not out.exists()  # and no report


@pytest.mark.parametrize("name", ["audit", "deps-findings"])
@pytest.mark.parametrize("template", PYTHON)
def test_python_without_uv_lock_fails_naming_it(tmp_path, template, name):  # AC-229.5
    work, bindir, log = build(tmp_path, template, [], ["pyproject.toml"], git=False)
    out = tmp_path / "report.json"
    proc = run(work, bindir, log, recipe(template, name).replace('"$@"', str(out)))
    assert_failed(proc, log, out, f"{name}: uv.lock: read failed (missing)")


@pytest.mark.parametrize("name", ["audit", "deps-findings"])
@pytest.mark.parametrize("template", PYTHON)
def test_python_with_a_stale_uv_lock_fails_naming_the_step(tmp_path, template, name):  # AC-229.5
    work, bindir, log = build(tmp_path, template, [], ["pyproject.toml", "uv.lock"], git=False)
    out = tmp_path / "report.json"
    proc = run(work, bindir, log, recipe(template, name).replace('"$@"', str(out)), UV_EXPORT_FAIL="1")
    assert_failed(
        proc, log, out,
        f"{name}: uv.lock: uv export --locked failed (out of date with pyproject.toml, or unreadable)",
    )
    assert any(c.startswith("uv export") and "--locked" in c.split() for c in calls(log)), calls(log)


@pytest.mark.parametrize("name", ["audit", "deps-findings"])
@pytest.mark.parametrize("template", JAVA)
@pytest.mark.parametrize("case", ["absent", "untracked"])
def test_java_without_a_tracked_pom_fails_naming_it(tmp_path, template, name, case):  # AC-229.5
    untracked = ["pom.xml"] if case == "untracked" else []
    work, bindir, log = build(tmp_path, template, ["README.md"], untracked)
    out = tmp_path / "report.json"
    proc = run(work, bindir, log, recipe(template, name).replace('"$@"', str(out)))
    assert_failed(proc, log, out, f"{name}: pom.xml: read failed (missing or not tracked by git)")


@pytest.mark.parametrize("name", ["audit", "deps-findings"])
@pytest.mark.parametrize("template", JAVA)
def test_java_with_a_failing_resolve_fails_naming_the_step(tmp_path, template, name):  # AC-229.5
    work, bindir, log = build(tmp_path, template, ["pom.xml"])
    out = tmp_path / "report.json"
    proc = run(work, bindir, log, recipe(template, name).replace('"$@"', str(out)), MVN_FAIL="1")
    assert_failed(proc, log, out, f"{name}: pom.xml: mvn dependency:resolve failed")


@pytest.mark.parametrize("name", ["audit", "deps-findings"])
@pytest.mark.parametrize("template", DOTNET)
def test_dotnet_without_a_tracked_lock_fails_naming_it(tmp_path, template, name):  # AC-229.5
    work, bindir, log = build(tmp_path, template, ["App.csproj"], ["src/App/packages.lock.json"])
    out = tmp_path / "report.json"
    proc = run(work, bindir, log, recipe(template, name).replace('"$@"', str(out)))
    assert_failed(proc, log, out, f"{name}: packages.lock.json: read failed (none tracked by git)")


@pytest.mark.parametrize("name", ["audit", "deps-findings"])
@pytest.mark.parametrize("template", DOTNET)
def test_dotnet_with_a_stale_lock_fails_naming_the_step(tmp_path, template, name):  # AC-229.5
    work, bindir, log = build(tmp_path, template, ["src/App/packages.lock.json"])
    out = tmp_path / "report.json"
    proc = run(work, bindir, log, recipe(template, name).replace('"$@"', str(out)), DOTNET_FAIL="1")
    assert_failed(
        proc, log, out,
        f"{name}: packages.lock.json: dotnet restore --locked-mode failed (out of date with the project files)",
    )
    assert any(c.startswith("dotnet restore") and "--locked-mode" in c for c in calls(log)), calls(log)


# ---------------- AC-229.7: existing repos get the recipes through /platform:update ----------------

# what the shipped deps.sh must contain once it reads only the lock (design.md Contract table)
LOCK_MARKERS = {
    "python": ["uv.lock: read failed (missing)", "uv export --locked"],
    "java": ["pom.xml: read failed"],
    "dotnet": ["packages.lock.json: read failed (none tracked by git)", "--locked-mode"],
}


def shipped_lock_read(template):
    shape = template.split("-")[1]
    script = (TEMPLATES / template / "scripts" / "deps.sh").read_text()
    return [m for m in LOCK_MARKERS[shape] if m not in script]


@pytest.mark.parametrize("template", ALL)
def test_update_does_not_skip_deps_sh_or_the_recipes(template):  # AC-229.7
    skip = yaml.safe_load((TEMPLATES / template / "copier.yml").read_text()).get("_skip_if_exists", [])
    for target in ("scripts/deps.sh", "devbox.json"):
        assert not [p for p in skip if fnmatch.fnmatch(target, p)], f"{template}: {target} is skipped on update"
    # what update delivers is the lock-reading deps.sh, not the old one
    assert shipped_lock_read(template) == [], f"{template}: deps.sh lacks the lock-read failure lines"


@pytest.mark.parametrize("template", ALL)
def test_every_template_ships_the_recipes_that_read_the_lock(template):  # AC-229.7
    assert shipped_lock_read(template) == [], f"{template}: deps.sh lacks the lock-read failure lines"
    assert recipe(template, "audit") == "bash scripts/deps.sh audit"
    assert recipe(template, "deps-findings") == 'bash scripts/deps.sh findings "$@"'
    script = (TEMPLATES / template / "scripts" / "deps.sh").read_text()
    assert re.search(r"^\s*audit\)", script, re.M), f"{template}: deps.sh has no audit subcommand"


OLD_AUDIT = (
    'if [ -n "$NVD_API_KEY" ]; then mvn -B org.owasp:dependency-check-maven:check -DfailBuildOnCVSS=7 -DnvdApiKey=$NVD_API_KEY; '
    "else mvn -B -q dependency:resolve && trivy fs --offline-scan --scanners vuln --severity HIGH,CRITICAL --exit-code 1 "
    "--skip-dirs target --skip-dirs .devbox .; fi"
)


@pytest.mark.parametrize("template", JAVA)
def test_update_merge_replaces_the_old_inline_audit_recipe(template):  # AC-229.7
    new = {"shell": {"scripts": {"audit": recipe(template, "audit"), "deps-findings": recipe(template, "deps-findings")}}}
    old = {"shell": {"scripts": {"audit": OLD_AUDIT, "deps-findings": 'bash scripts/deps.sh findings "$@"'}}}
    merged, _, replaced = update.merge_devbox(json.loads(json.dumps(old)), new, old)  # old = the previous release's template
    assert merged["shell"]["scripts"]["audit"] == recipe(template, "audit") == "bash scripts/deps.sh audit"
    assert replaced == []  # a template change, not a hand edit
