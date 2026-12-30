"""Spec 276: scripts/template-install.py (select, check, lock_problems) and the lock every template ships.

Nothing here needs the network, devbox or copier: `check` runs against fake `uvx`, `copier` and `devbox` programs on the PATH.
"""

import importlib.util
import json
import os
import runpy
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

import core
from waiting import with_prelude

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "template-install.py"
SHAPES = ROOT / "shapes.yml"
HEX = "a" * 40
SYSTEMS = ("aarch64-darwin", "x86_64-linux", "aarch64-linux")
PKGS = ["python@3.12", "uv@latest", "pip-audit@2.10.1", "ruff@0.16.10"]


def all_templates() -> list[str]:
    shapes = yaml.safe_load(SHAPES.read_text())["shapes"]
    return [s["template"] for s in shapes if s.get("template")]


@pytest.fixture()
def tool():
    """The script module, loaded by path (hyphenated name); a missing script fails the test that uses it."""

    class Lazy:
        def __getattr__(self, name):
            assert SCRIPT.is_file(), "scripts/template-install.py does not exist"
            spec = importlib.util.spec_from_file_location("template_install", SCRIPT)
            mod = importlib.util.module_from_spec(spec)
            sys.modules.setdefault("template_install", mod)
            spec.loader.exec_module(mod)
            return getattr(mod, name)

    return Lazy()


def entry(name: str, commit: str = HEX, systems=SYSTEMS) -> dict:
    return {
        "resolved": f"github:NixOS/nixpkgs/{commit}#{name.split('@')[0]}",
        "source": "devbox-search",
        "version": "1.0",
        "systems": {s: {"outputs": [{"name": "out", "path": f"/nix/store/x-{name}", "default": True}]} for s in systems},
    }


def make_lock(pkgs=PKGS) -> dict:
    packages = {p: entry(p) for p in pkgs}
    packages[f"github:NixOS/nixpkgs/{HEX}"] = {"resolved": f"github:NixOS/nixpkgs/{HEX}?lastModified=1&narHash=sha256-x"}
    return {"lockfile_version": "1", "packages": packages}


def make_project(path: Path, pkgs=PKGS, lock: dict | None = None) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    (path / "devbox.json").write_text(json.dumps({"packages": list(pkgs)}))
    if lock is not None:
        (path / "devbox.lock").write_text(json.dumps(lock))
    return path


# ---------------- lock_problems (AC-276.5) ----------------


def test_a_complete_lock_has_no_problem(tool, tmp_path):  # AC-276.5
    assert tool.lock_problems(make_project(tmp_path / "p", lock=make_lock())) == []


def test_a_missing_lock_is_a_problem(tool, tmp_path):  # AC-276.5
    assert tool.lock_problems(make_project(tmp_path / "p"))


def test_an_unparsable_lock_is_a_problem(tool, tmp_path):  # AC-276.5
    p = make_project(tmp_path / "p")
    (p / "devbox.lock").write_text("{not json")
    assert tool.lock_problems(p)


def test_a_package_without_an_entry_is_named(tool, tmp_path):  # AC-276.5
    lock = make_lock()
    del lock["packages"]["uv@latest"]
    problems = tool.lock_problems(make_project(tmp_path / "p", lock=lock))
    assert len(problems) == 1 and "uv@latest" in problems[0]


def test_an_entry_without_a_package_is_named(tool, tmp_path):  # AC-276.5
    lock = make_lock()
    lock["packages"]["ruff@0.1.0"] = entry("ruff@0.1.0")
    problems = tool.lock_problems(make_project(tmp_path / "p", lock=lock))
    assert len(problems) == 1 and "ruff@0.1.0" in problems[0]


@pytest.mark.parametrize("resolved", ["github:NixOS/nixpkgs/abc123#uv", "github:NixOS/nixpkgs/" + "g" * 40 + "#uv", "nothing"])
def test_a_resolved_value_that_is_no_nixpkgs_commit_is_named(tool, tmp_path, resolved):  # AC-276.5
    lock = make_lock()
    lock["packages"]["uv@latest"]["resolved"] = resolved
    problems = tool.lock_problems(make_project(tmp_path / "p", lock=lock))
    assert len(problems) == 1 and "uv@latest" in problems[0]


@pytest.mark.parametrize("system", SYSTEMS[1:])
def test_an_entry_missing_a_platform_is_named(tool, tmp_path, system):  # AC-276.5
    lock = make_lock()
    del lock["packages"]["uv@latest"]["systems"][system]
    problems = tool.lock_problems(make_project(tmp_path / "p", lock=lock))
    assert len(problems) == 1 and "uv@latest" in problems[0] and system in problems[0]


def test_a_jdk_entry_without_the_macos_build_is_no_problem(tool, tmp_path):  # AC-276.5
    pkgs = ["jdk21", "uv@latest"]
    lock = make_lock(pkgs)
    lock["packages"]["jdk21"] = entry("jdk21", systems=SYSTEMS[1:])
    assert tool.lock_problems(make_project(tmp_path / "p", pkgs=pkgs, lock=lock)) == []


def test_a_non_jdk_entry_without_the_macos_build_is_a_problem(tool, tmp_path):  # AC-276.5
    lock = make_lock()
    del lock["packages"]["uv@latest"]["systems"]["aarch64-darwin"]
    assert tool.lock_problems(make_project(tmp_path / "p", lock=lock))


def render_default(template: str, dest: Path, *data: str) -> Path:
    cmd = [*core.find_copier(), "copy", str(ROOT / "templates" / template), str(dest), "--defaults", "--trust", "--skip-tasks",
           "--data", "project_name=lock-probe", *[a for d in data for a in ("--data", d)]]
    subprocess.run(cmd, check=True, capture_output=True, text=True, timeout=300)
    return dest


@pytest.mark.parametrize("template", all_templates())
def test_every_template_renders_with_a_complete_lock(tool, tmp_path, template):  # AC-276.5
    """A repo created with the default answers holds a devbox.lock naming a commit for every package of its devbox.json."""
    project = render_default(template, tmp_path / "p")
    assert (project / "devbox.lock").is_file()
    assert tool.lock_problems(project) == []


def test_another_python_version_leaves_only_the_python_entries_stale(tool, tmp_path):  # AC-276.6
    """The lock of the default render still serves every package except the one the answer changed.

    Accepted gap: only the python entries are asserted stale; that the other entries keep their commit is not asserted.
    """
    project = render_default("service-python", tmp_path / "p", "python_version=3.13")
    assert (project / "devbox.lock").read_bytes() == (ROOT / "templates" / "service-python" / "devbox.lock").read_bytes()
    problems = tool.lock_problems(project)
    assert problems and all("python" in p for p in problems)


@pytest.mark.timeout(1800)
@pytest.mark.skipif(shutil.which("devbox") is None, reason="devbox is missing")
def test_another_python_version_keeps_every_other_locked_commit_after_install(tool, tmp_path):  # AC-276.6
    """A real devbox install of python_version=3.13 resolves python live and leaves every other locked commit as it was."""
    project = render_default("service-python", tmp_path / "p", "python_version=3.13")
    before = json.loads((project / "devbox.lock").read_text())["packages"]
    subprocess.run(["devbox", "install"], cwd=project, check=True, capture_output=True, text=True, timeout=1800)
    after = json.loads((project / "devbox.lock").read_text())["packages"]
    others = {k for k in before if "python" not in k}
    assert others, "the lock holds no non-python package"
    for key in others:
        assert after[key]["resolved"] == before[key]["resolved"], key
    assert any("python" in k for k in after), "python was not resolved"


# ---------------- select (AC-276.1, AC-276.4, AC-276.7) ----------------


def run_select(*args: str, cwd: Path = ROOT, script: Path = SCRIPT) -> dict[str, str]:
    assert SCRIPT.is_file(), "scripts/template-install.py does not exist"
    proc = subprocess.run([sys.executable, str(script), "select", *args], capture_output=True, text=True, timeout=60, cwd=cwd)
    assert proc.returncode == 0, proc.stderr
    return dict(line.split("=", 1) for line in proc.stdout.splitlines() if "=" in line)


@pytest.mark.parametrize("event", ["schedule", "workflow_dispatch"])
def test_select_takes_every_template_of_shapes_yml(event):  # AC-276.4
    """The list comes from shapes.yml, so a new template is checked without a change to the workflow."""
    out = run_select("--event", event)
    assert json.loads(out["templates"]) == all_templates()
    assert out["mode"] == "fresh" and out["any"] == "true"
    assert "platform" not in json.loads(out["templates"])


def git(repo: Path, *args: str) -> str:
    env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com", "GIT_COMMITTER_NAME": "t",
           "GIT_COMMITTER_EMAIL": "t@example.com", "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull}
    return subprocess.run(["git", *args], cwd=repo, env=env, check=True, capture_output=True, text=True).stdout.strip()


def pr_select(tmp_path: Path, changed: list[str]) -> dict[str, str]:
    repo = tmp_path / "repo"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    (repo / "README.md").write_text("x")
    # The scratch repo has the real layout (shapes.yml at its root, the scripts beside it), so the script finds its shapes.yml
    # whether it resolves it from the repository root or from its own location.
    shutil.copy(SHAPES, repo / "shapes.yml")
    shutil.copytree(ROOT / "scripts", repo / "scripts", ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "base")
    base = git(repo, "rev-parse", "HEAD")
    for rel in changed:
        (repo / rel).parent.mkdir(parents=True, exist_ok=True)
        if (repo / rel).is_file():
            with (repo / rel).open("a") as fh:   # a changed script must stay a runnable script
                fh.write("\n# changed\n")
        else:
            (repo / rel).write_text("changed")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "change")
    return run_select("--event", "pull_request", "--base", base, cwd=repo, script=repo / "scripts" / "template-install.py")


@pytest.mark.parametrize("name", ["devbox.json", "devbox.json.jinja", "devbox.lock", "copier.yml"])
def test_select_pr_takes_the_template_whose_lock_inputs_changed(tmp_path, name):  # AC-276.7
    out = pr_select(tmp_path, [f"templates/service-go/{name}"])
    assert json.loads(out["templates"]) == ["service-go"] and out["mode"] == "locked" and out["any"] == "true"


def test_select_pr_keeps_the_order_of_shapes_yml(tmp_path):  # AC-276.7
    out = pr_select(tmp_path, ["templates/service-go/devbox.lock", "templates/library-java/copier.yml", "templates/service-python/devbox.json"])
    order = all_templates()
    chosen = json.loads(out["templates"])
    assert sorted(chosen, key=order.index) == chosen and set(chosen) == {"service-go", "library-java", "service-python"}


def test_select_pr_ignores_other_files_of_a_template(tmp_path):  # AC-276.7
    out = pr_select(tmp_path, ["templates/service-go/README.md", "docs/x.md"])
    assert json.loads(out["templates"]) == [] and out["any"] == "false" and out["mode"] == "locked"


@pytest.mark.parametrize("path", ["scripts/template-install.py", "scripts/template_install_issues.py", ".github/workflows/template-install.yml"])
def test_select_pr_changing_the_check_itself_takes_all(tmp_path, path):  # AC-276.7
    out = pr_select(tmp_path, [path])
    assert json.loads(out["templates"]) == all_templates() and out["any"] == "true"


# ---------------- check (AC-276.1, AC-276.2, AC-276.3) ----------------

FAKE_COPIER = """#!{python}
import json, os, shutil, sys
argv = sys.argv[1:]
if argv and argv[0] == "copier":
    argv = argv[1:]
with open(os.environ["FAKE_LOG"], "a") as fh:
    fh.write(json.dumps({{"copier": argv}}) + "\\n")
if os.environ.get("FAKE_RENDER_FAIL"):
    print("copier: boom while rendering", file=sys.stderr)
    sys.exit(1)
i = argv.index("copy")
shutil.copytree(os.environ["FAKE_PROJECT"], argv[i + 2], dirs_exist_ok=True)
"""

FAKE_DEVBOX = """#!{python}
import json, os, subprocess, sys
from pathlib import Path
argv = sys.argv[1:]
log = os.environ["FAKE_LOG"]
if argv[:1] == ["run"]:
    rest = [a for a in argv[1:] if a != "--"]
    script = Path(rest[1]).read_text() if rest[:1] == ["bash"] and len(rest) > 1 and Path(rest[1]).is_file() else ""
    env = {{**os.environ, "PATH": os.environ["FAKE_TOOLS"] + os.pathsep + os.environ["PATH"]}}
    proc = subprocess.run(rest, env=env, capture_output=True, text=True)
    sys.stdout.write(proc.stdout)
    sys.stderr.write(proc.stderr)
    probes = [ln.split()[1:] for ln in proc.stdout.splitlines() if ln.startswith("PROBE ")]
    with open(log, "a") as fh:
        fh.write(json.dumps({{"run": rest, "script": script, "probes": probes}}) + "\\n")
    sys.exit(proc.returncode)
cwd = Path.cwd()
pkgs = json.loads((cwd / "devbox.json").read_text())["packages"]
names = [p.split("@")[0] for p in pkgs]
lock = cwd / "devbox.lock"
with open(log, "a") as fh:
    fh.write(json.dumps({{"install": str(cwd), "packages": names, "lock": lock.exists()}}) + "\\n")
counter = Path(os.environ.get("FAKE_COUNTER", "/nonexistent-counter"))
limit = int(os.environ.get("FAKE_DOWNLOAD_FAILS", "0"))
done = int(counter.read_text()) if counter.exists() else 0
if done < limit:
    counter.write_text(str(done + 1))
    print("error: unable to download 'https://cache.nixos.org/x.narinfo': HTTP error 503")
    sys.exit(1)
broken = [n for n in names if n in os.environ.get("FAKE_BROKEN", "").split(",")]
if broken:
    print("building '/nix/store/abc.drv'...")
    print(f"error: build of '{{broken[0]}}' failed: {{broken[0]}} broke")
    sys.exit(1)
if os.environ.get("FAKE_COMBO") and len(names) > 1:
    print("error: collision between two packages")
    sys.exit(1)
move = os.environ.get("FAKE_MOVE")
if lock.exists() and move:
    data = json.loads(lock.read_text())
    for k, v in data["packages"].items():
        if k.split("@")[0] == move:
            v["resolved"] = "github:NixOS/nixpkgs/" + "b" * 40 + "#" + move
    lock.write_text(json.dumps(data))
if not lock.exists():
    lock.write_text(json.dumps({{"lockfile_version": "1", "packages": {{}}}}))
"""

FAKE_TOOL = """#!/bin/sh
case " $FAKE_PROBE_FAIL " in
  *" $(basename "$0") "*) echo "$(basename "$0"): boom, cannot run"; exit 3;;
esac
echo ok
"""

TOOL_NAMES = ["python", "uv", "pip-audit", "ruff", "java", "mvn", "node", "dotnet", "go", "golangci-lint", "goimports", "govulncheck",
              "kustomize", "kubeconform", "kyverno", "k3d", "kubectl", "k9s", "mypy", "trivy", "detect-secrets", "git", "gh"]


@pytest.fixture()
def world(tmp_path, monkeypatch):
    """Fake copier, uvx, devbox and tools on the PATH; `project` is what the fake render produces."""
    bin_dir, tools = tmp_path / "bin", tmp_path / "tools"
    bin_dir.mkdir()
    tools.mkdir()
    for name, text in (("copier", FAKE_COPIER), ("uvx", FAKE_COPIER), ("devbox", FAKE_DEVBOX)):
        (bin_dir / name).write_text(with_prelude(text.format(python=sys.executable)))
        (bin_dir / name).chmod(0o755)
    for name in TOOL_NAMES:
        (tools / name).write_text(with_prelude(FAKE_TOOL))
        (tools / name).chmod(0o755)
    project = make_project(tmp_path / "project", lock=make_lock())
    log = tmp_path / "log.jsonl"
    log.write_text("")
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("FAKE_LOG", str(log))
    monkeypatch.setenv("FAKE_TOOLS", str(tools))
    monkeypatch.setenv("FAKE_PROJECT", str(project))
    monkeypatch.setenv("FAKE_COUNTER", str(tmp_path / "counter"))
    for var in ("FAKE_BROKEN", "FAKE_COMBO", "FAKE_MOVE", "FAKE_PROBE_FAIL", "FAKE_DOWNLOAD_FAILS", "FAKE_RENDER_FAIL", "GITHUB_STEP_SUMMARY"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.chdir(ROOT)
    sleeps: list[float] = []
    # Patched before runpy imports the script, so `time.sleep(...)` and `from time import sleep` both reach the fake.
    # Stdlib internals (subprocess timeout waits) sleep for milliseconds; only the script's retry waits count.
    monkeypatch.setattr("time.sleep", lambda s: sleeps.append(s) if s >= 1 else None)

    class World:
        pass

    w = World()
    w.tmp, w.project, w.log, w.sleeps, w.mp = tmp_path, project, log, sleeps, monkeypatch
    w.events = lambda: [json.loads(line) for line in log.read_text().splitlines() if line.strip()]
    w.installs = lambda: [e for e in w.events() if "install" in e]
    return w


def run_check(w, capsys, template="service-python", mode="fresh", extra=()):
    assert SCRIPT.is_file(), "scripts/template-install.py does not exist"
    out = w.tmp / "result.json"
    argv = ["template-install.py", "check", "--template", template, "--mode", mode, "--out", str(out), "--work", str(w.tmp / "work"), *extra]
    w.mp.setattr(sys, "argv", argv)
    try:
        runpy.run_path(str(SCRIPT), run_name="__main__")
        code = 0
    except SystemExit as exc:
        code = exc.code if isinstance(exc.code, int) else (0 if exc.code is None else 1)
    stdout = capsys.readouterr().out
    result = json.loads(out.read_text()) if out.is_file() else None
    return code, stdout, result


def pkg(result, name):
    return next(p for p in result["packages"] if p["name"] == name)


def test_check_fresh_renders_removes_the_lock_installs_and_probes(world, capsys):  # AC-276.1
    code, out, result = run_check(world, capsys)
    assert code == 0, out
    assert f"service-python: installs ({len(PKGS)} packages, mode fresh)" in out
    copier = [e["copier"] for e in world.events() if "copier" in e][0]
    assert "./templates/service-python" in copier and "--defaults" in copier and "--trust" in copier and "--skip-tasks" in copier
    assert "project_name=install-service-python" in copier
    full = [i for i in world.installs() if len(i["packages"]) == len(PKGS)]
    assert full and full[0]["lock"] is False                       # the lock of the render was removed before the install
    runs = [e["run"] for e in world.events() if "run" in e]
    assert runs and runs[0][0] == "bash"                          # one shell script with every probe
    run = [e for e in world.events() if "run" in e][0]
    for command in ("python --version", "uv --version", "pip-audit --version", "ruff --version"):
        assert command in run["script"], f"the probe script does not run `{command}`"
    assert sorted(run["probes"]) == sorted([n, "0"] for n in ("python", "uv", "pip-audit", "ruff"))   # PROBE <name> <exit code>
    assert result["ok"] is True and result["template"] == "service-python" and result["mode"] == "fresh"
    assert [p["name"] for p in result["packages"]] == ["python", "uv", "pip-audit", "ruff"]
    assert all(p["ok"] and not p["error"] and not p["stage"] for p in result["packages"])


def test_check_result_file_holds_the_run_url(world, capsys):  # AC-276.2
    world.mp.setenv("GITHUB_SERVER_URL", "https://github.com")
    world.mp.setenv("GITHUB_REPOSITORY", "ika100/sdlc-foundry")
    world.mp.setenv("GITHUB_RUN_ID", "4242")
    _, _, result = run_check(world, capsys)
    assert result["run_url"] == "https://github.com/ika100/sdlc-foundry/actions/runs/4242"


def test_check_names_the_package_that_does_not_install(world, capsys):  # AC-276.2
    summary = world.tmp / "summary.md"
    world.mp.setenv("GITHUB_STEP_SUMMARY", str(summary))
    world.mp.setenv("FAKE_BROKEN", "pip-audit")
    code, out, result = run_check(world, capsys)
    assert code == 1
    assert "::error title=service-python: pip-audit does not install::install: error: build of 'pip-audit' failed: pip-audit broke" in out
    assert result["ok"] is False
    bad = pkg(result, "pip-audit")
    assert bad["ok"] is False and bad["stage"] == "install" and bad["entry"] == "pip-audit@2.10.1"
    assert bad["error"].splitlines()[-1] == "error: build of 'pip-audit' failed: pip-audit broke"
    assert bad["attempts"] == 1                                   # a build failure is not retried
    assert all(pkg(result, n)["ok"] for n in ("python", "uv", "ruff"))
    assert "pip-audit" in summary.read_text()
    assert len([i for i in world.installs() if len(i["packages"]) == len(PKGS)]) == 1


def test_check_names_every_broken_package(world, capsys):  # AC-276.2
    world.mp.setenv("FAKE_BROKEN", "uv,ruff")
    code, out, result = run_check(world, capsys)
    assert code == 1
    assert "uv does not install" in out and "ruff does not install" in out
    assert not pkg(result, "uv")["ok"] and not pkg(result, "ruff")["ok"] and pkg(result, "python")["ok"]


def test_check_reports_a_combination_when_no_package_fails_alone(world, capsys):  # AC-276.2
    world.mp.setenv("FAKE_COMBO", "1")
    code, out, result = run_check(world, capsys)
    assert code == 1
    combo = pkg(result, "(combination)")
    assert combo["ok"] is False and all(pkg(result, n)["ok"] for n in ("python", "uv", "pip-audit", "ruff"))
    assert "::error title=service-python: (combination) does not install::" in out


def test_check_names_a_package_whose_probe_fails(world, capsys):  # AC-276.2
    world.mp.setenv("FAKE_PROBE_FAIL", "uv")
    code, out, result = run_check(world, capsys)
    assert code == 1
    bad = pkg(result, "uv")
    assert bad["ok"] is False and bad["stage"] == "probe" and "boom, cannot run" in bad["error"]
    assert "::error title=service-python: uv does not install::probe:" in out
    probes = [e["probes"] for e in world.events() if "run" in e][0]
    assert ["uv", "3"] in probes and ["python", "0"] in probes     # the PROBE lines of the script drive the result
    assert pkg(result, "python")["ok"]


def test_check_a_failed_render_is_stage_render_of_setup(world, capsys):  # AC-276.2
    world.mp.setenv("FAKE_RENDER_FAIL", "1")
    code, out, result = run_check(world, capsys)
    assert code == 1
    bad = pkg(result, "(setup)")
    assert bad["ok"] is False and bad["stage"] == "render" and "boom while rendering" in bad["error"]
    assert "::error title=service-python: (setup) does not install::render:" in out
    assert world.installs() == []


def test_check_retries_a_failed_download_twice_after_30_and_90_seconds(world, capsys):  # AC-276.3
    world.mp.setenv("FAKE_DOWNLOAD_FAILS", "2")
    code, out, result = run_check(world, capsys)
    assert code == 0, out
    assert world.sleeps[:2] == [30, 90]
    assert len([i for i in world.installs() if len(i["packages"]) == len(PKGS)]) == 3
    assert result["ok"] is True


def test_check_is_red_after_three_failed_downloads(world, capsys):  # AC-276.3
    world.mp.setenv("FAKE_DOWNLOAD_FAILS", "99")
    code, _, result = run_check(world, capsys)
    assert code == 1 and result["ok"] is False
    assert len([i for i in world.installs() if len(i["packages"]) == len(PKGS)]) == 3
    assert world.sleeps[:2] == [30, 90]


def test_check_locked_installs_from_the_lock(world, capsys):  # AC-276.7
    code, out, result = run_check(world, capsys, mode="locked")
    assert code == 0, out
    assert f"service-python: installs ({len(PKGS)} packages, mode locked)" in out
    full = [i for i in world.installs() if len(i["packages"]) == len(PKGS)]
    assert full and full[0]["lock"] is True
    assert result["mode"] == "locked" and result["ok"] is True


def test_check_locked_stops_at_a_lock_problem(world, capsys):  # AC-276.7
    lock = make_lock()
    del lock["packages"]["uv@latest"]
    (world.project / "devbox.lock").write_text(json.dumps(lock))
    code, out, result = run_check(world, capsys, mode="locked")
    assert code == 1
    bad = pkg(result, "(lock)")
    assert bad["ok"] is False and bad["stage"] == "lock" and "uv@latest" in bad["error"]
    assert "::error title=service-python: (lock) does not install::lock:" in out
    assert world.installs() == []


def test_check_locked_is_red_when_the_install_moves_a_locked_entry(world, capsys):  # AC-276.7
    world.mp.setenv("FAKE_MOVE", "uv")
    code, out, result = run_check(world, capsys, mode="locked")
    assert code == 1
    bad = pkg(result, "uv")
    assert bad["ok"] is False and bad["stage"] == "lock"
    assert "::error title=service-python: uv does not install::lock:" in out


def test_check_with_an_unknown_mode_is_a_usage_error(world, capsys):
    code, _, _ = run_check(world, capsys, mode="sideways")
    assert code == 2
