"""#1188: a platform update of a uv-workspace python service keeps what the repo relies on.

- devbox's shell.init_hook: a replaced hook is named, and the template's hook syncs every workspace member.
- .dockerignore: the repo's own entries are kept below the template's (like .gitignore, #1173).
- the platform-owned python scripts pass stricter ruff rule sets than the template's own.

Every update test fakes `update.render_baseline` (CI checkouts may have no tags), as in test_update_lost.py.
"""
import json
import os
import re
import shutil
import subprocess

import pytest

import update
import updatesafety
from waiting import with_prelude

NAME = "upd-1188"
OLD_HOOK = "uv sync --frozen --all-packages --all-extras --group dev 2>/dev/null || true"
OWN_DOCKER = ["**/data", "**/*.db", "**/.env"]


def git(repo, *a):
    return subprocess.run(["git", *a], cwd=repo, text=True, capture_output=True, check=True).stdout.strip()


def commit(repo, msg="own changes"):
    git(repo, "add", "-A")
    git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", msg)


def render(new_service, parent):
    new_service([NAME, "desc", "--type", "service", "--lang", "python", "--no-github", "--skip-tasks", "--dir", str(parent),
                 "--org", "acme"])
    return parent / NAME


@pytest.fixture()
def repo(tmp_path, new_service):
    """A 4.x python service with its own init_hook and its own .dockerignore entries (the stock-manager layout)."""
    r = render(new_service, tmp_path)
    if git(r, "symbolic-ref", "--short", "HEAD") != "main":
        git(r, "branch", "-M", "main")
    (r / ".platform-version").write_text("platform: 4.2.1\nshape: service-python\nref: main\n")
    d = json.loads((r / "devbox.json").read_text())
    d["shell"]["init_hook"] = [OLD_HOOK]
    (r / "devbox.json").write_text(json.dumps(d, indent=2) + "\n")
    (r / ".dockerignore").write_text(".venv/\n# local data and secrets\n" + "\n".join(OWN_DOCKER) + "\n")
    commit(r, "old stamp, own hook and docker ignores")
    return r


def go(repo, monkeypatch, capsys, baseline=None):
    monkeypatch.setattr(update, "render_baseline", lambda *a, **k: baseline)
    capsys.readouterr()
    assert update.main(["--repo", str(repo), "--skip-tasks", "--json", "--migrate"]) == 0
    return json.loads(capsys.readouterr().out)


# ---------------- item 1: init_hook ----------------

def test_a_replaced_init_hook_is_named_with_its_old_lines(repo, monkeypatch, capsys):
    out = go(repo, monkeypatch, capsys)
    entry = next(e for e in out["lost"] if e["file"] == "devbox.json" and e["entry"] == update.INIT_HOOK)
    assert entry["was"] == OLD_HOOK and "shell.init_hook" in entry["where"]
    assert {"entry": update.INIT_HOOK, "was": OLD_HOOK} in out["devbox"]["replaced"]
    assert any(OLD_HOOK in s and "replaced in devbox.json" in s for s in out["next"])


def test_an_init_hook_equal_to_the_old_template_is_a_template_change():
    template = {"shell": {"init_hook": ["new"], "scripts": {}}}
    assert update.merge_devbox({"shell": {"init_hook": ["old"]}}, template, {"shell": {"init_hook": ["old"]}})[2] == []
    assert update.merge_devbox({"shell": {"init_hook": ["new"]}}, template)[2] == []
    assert update.merge_devbox({"shell": {"init_hook": "mine"}}, template)[2] == [(update.INIT_HOOK, "mine")]


@pytest.mark.parametrize("template", ["service-python", "library-python"])
@pytest.mark.parametrize("workspace", [True, False])
def test_the_template_hook_syncs_all_workspace_members(template, workspace, tmp_path):
    text = (update.PLATFORM_ROOT / "templates" / template / "devbox.json").read_text()   # Jinja elsewhere in the file
    hook = json.loads(re.search(r'"init_hook":\s*(\[.*\])', text).group(1))
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "uv").write_text(with_prelude('#!/bin/sh\necho "uv $*" >> "$UV_LOG"\n'))
    (bin_dir / "uv").chmod(0o755)
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "x"\n'
                                             + ('\n[tool.uv.workspace]\nmembers = ["app"]\n' if workspace else ""))
    env = {**os.environ, "PATH": f"{bin_dir}:{os.environ['PATH']}", "UV_LOG": str(tmp_path / "uv.log")}
    for line in hook:
        subprocess.run(["bash", "-c", line], cwd=tmp_path, env=env, check=True)
    args = (tmp_path / "uv.log").read_text().split()
    assert args[:2] == ["uv", "sync"] and "--all-extras" in args
    assert ("--all-packages" in args) is workspace


# ---------------- item 2: .dockerignore ----------------

def test_the_update_keeps_the_repos_dockerignore_entries(repo, monkeypatch, capsys):
    out = go(repo, monkeypatch, capsys)
    lines = (repo / ".dockerignore").read_text().splitlines()
    assert all(e in lines for e in OWN_DOCKER) and "tests/" in lines        # the template's entries plus the repo's own
    assert out["dockerignore"]["kept"] == OWN_DOCKER
    assert any(d.startswith("kept in .dockerignore: **/data") for d in out["did"])
    assert not [e for e in out["lost"] if e["file"] == ".dockerignore"]
    assert git(repo, "status", "--porcelain") == ""


def test_old_template_dockerignore_entries_are_not_kept(tmp_path):
    (tmp_path / ".dockerignore").write_text(".venv/\n")
    kept = updatesafety.merge_gitignore_file(tmp_path, "README.md\n**/.env\n", updatesafety.DOCKERIGNORE, "README.md\n")
    assert kept == ["**/.env"]
    text = (tmp_path / ".dockerignore").read_text()
    assert "README.md" not in text and text.endswith("(#1188)\n**/.env\n")
    assert updatesafety.merge_gitignore_file(tmp_path, text, updatesafety.DOCKERIGNORE, "README.md\n") == []   # a 2nd run


# ---------------- item 3: the platform-owned scripts under stricter ruff rules ----------------

@pytest.mark.skipif(not shutil.which("ruff"), reason="ruff is not installed")
def test_platform_scripts_pass_stricter_ruff_rules(tmp_path, new_service):
    r = render(new_service, tmp_path)
    scripts = sorted(str(p) for p in (r / "scripts").glob("*.py"))
    # UP and FURB modernise, EXE checks shebangs, I sorts imports: the rule sets the stock-manager repo selects
    got = subprocess.run(["ruff", "check", "--isolated", "--preview", "--target-version", "py312", "--line-length", "100",
                          "--select", "UP,FURB,EXE,I", *scripts], cwd=r, text=True, capture_output=True)
    assert got.returncode == 0, got.stdout
