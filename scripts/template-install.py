#!/usr/bin/env python3
# /// script
# requires-python = ">=3.11"
# dependencies = ["pyyaml"]
# ///
"""Template install check (spec 276): pick the templates, render one, install it, probe its tools.

    uv run scripts/template-install.py select --event <github event name> [--base <sha>]
    uv run scripts/template-install.py check --template <t> --mode fresh|locked --out <result.json> [--work <dir>]

`fresh` removes the rendered devbox.lock before the install (the daily check); `locked` keeps it (the pull request check).
Exit codes of `check`: 0 installs, 1 a package does not install, 2 usage error.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]
SELF_PATHS = {
    "scripts/template-install.py",
    "scripts/template_install_issues.py",
    ".github/workflows/template-install.yml",
}
LOCK_INPUTS = ("devbox.json", "devbox.json.jinja", "devbox.lock", "copier.yml")
SYSTEMS = ("aarch64-darwin", "x86_64-linux", "aarch64-linux")
NIXPKGS = "github:NixOS/nixpkgs/"
RESOLVED = re.compile(r"^github:NixOS/nixpkgs/[0-9a-f]{40}(#|$)")
DOWNLOAD_ERRORS = [
    r"unable to download",
    r"Could not resolve host",
    r"HTTP error 5\d\d",
    r"Connection reset",
    r"timed out",
    r"curl: \(\d+\)",
    r"error: cannot connect",
]
RETRY_WAITS = (30, 90)
INSTALL_TIMEOUT = 30 * 60
PROBES = {
    "python": "python --version",
    "maven": "mvn -v",
    "nodejs": "node --version",
    "go": "go version",
    "golangci-lint": "golangci-lint version",
    "gotools": "goimports -l .",
    "govulncheck": "govulncheck -version",
    "kustomize": "kustomize version",
    "kubeconform": "kubeconform -v",
    "kyverno": "kyverno version",
    "k3d": "k3d version",
    "kubectl": "kubectl version --client",
    "k9s": "k9s version --short",
}
PROBE_PREFIXES = {"jdk": "java -version", "dotnet-sdk_": "dotnet --version"}
Runner = Callable[..., Any]


def shape_templates() -> list[str]:
    shapes = yaml.safe_load((ROOT / "shapes.yml").read_text())["shapes"]
    return [s["template"] for s in shapes if s.get("template")]


def select_templates(event: str, changed: list[str], templates: list[str]) -> list[str]:
    if event != "pull_request":
        return list(templates)
    if any(p in SELF_PATHS for p in changed):
        return list(templates)
    return [t for t in templates if any(p.startswith(f"templates/{t}/") and p.split("/", 2)[2] in LOCK_INPUTS for p in changed)]


def package_name(entry: str) -> str:
    """`pip-audit@2.10.1` -> `pip-audit`; a `github:` flake reference keeps its name."""
    return entry if entry.startswith("github:") else entry.split("@", 1)[0]


def probe_command(name: str) -> str:
    if name in PROBES:
        return PROBES[name]
    for prefix, command in PROBE_PREFIXES.items():
        if name.startswith(prefix):
            return command
    return f"{name} --version"


def read_packages(project: Path) -> list[str]:
    data = json.loads((project / "devbox.json").read_text())
    packages = data.get("packages", [])
    if isinstance(packages, dict):
        return [f"{k}@{v}" if isinstance(v, str) else k for k, v in packages.items()]
    return [str(p) for p in packages]


def lock_problems(project: Path) -> list[str]:
    """Why the project's devbox.lock does not serve its devbox.json (empty when it does)."""
    lock_path = project / "devbox.lock"
    if not lock_path.is_file():
        return ["devbox.lock is missing"]
    try:
        entries = json.loads(lock_path.read_text())["packages"]
        wanted = read_packages(project)
        if not isinstance(entries, dict):
            raise TypeError("packages is not a mapping")
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        return [f"devbox.lock cannot be read: {exc}"]
    problems = [f"{p}: no entry in devbox.lock" for p in wanted if p not in entries]
    for key, value in entries.items():
        if key.startswith(NIXPKGS):
            continue
        if key not in wanted:
            problems.append(f"{key}: lock entry without a package in devbox.json")
            continue
        resolved = value.get("resolved", "") if isinstance(value, dict) else ""
        if not RESOLVED.match(str(resolved)):
            problems.append(f"{key}: resolved is no nixpkgs commit: {resolved!r}")
        systems = value.get("systems", {}) if isinstance(value, dict) else {}
        jdk = package_name(key).startswith("jdk")
        for system in SYSTEMS:
            if system == "aarch64-darwin" and jdk:
                continue
            if system not in systems:
                problems.append(f"{key}: no {system} in systems")
    return problems


def last_lines(text: str, n: int = 30) -> str:
    return "\n".join(text.rstrip().splitlines()[-n:])


def is_download_error(output: str) -> bool:
    return any(re.search(p, output) for p in DOWNLOAD_ERRORS)


def devbox_install(project: Path, run: Runner, sleep: Callable[[float], None] | None = None,
                   retry: bool = True) -> tuple[bool, str, int]:
    """Run `devbox install`; download errors are retried after 30 s and 90 s. Returns (ok, output, attempts)."""
    sleeper = sleep or time.sleep
    attempts = 0
    output = ""
    for wait in (None, *RETRY_WAITS):
        if wait is not None:
            sleeper(wait)
        attempts += 1
        try:
            proc = run(["devbox", "install"], cwd=project, capture_output=True, text=True,
                       timeout=INSTALL_TIMEOUT, check=False)
            output = (proc.stdout or "") + (proc.stderr or "")
            if proc.returncode == 0:
                return True, output, attempts
        except subprocess.TimeoutExpired:
            return False, "devbox install exceeded 30 minutes", attempts
        except OSError as exc:
            return False, f"devbox install could not start: {exc}", attempts
        if not retry or not is_download_error(output):
            break
    return False, output, attempts


def _filtered_lock(lock: dict, entry: str) -> dict:
    packages = {k: v for k, v in lock.get("packages", {}).items() if k == entry or k.startswith(NIXPKGS)}
    return {**lock, "packages": packages}


def isolate(project: Path, mode: str, scratch: Path, run: Runner) -> list[tuple[str, str]]:
    """Install each package alone; returns (entry, output) of the ones that fail."""
    lock: dict | None = None
    if mode == "locked" and (project / "devbox.lock").is_file():
        lock = json.loads((project / "devbox.lock").read_text())
    failed = []
    for i, entry in enumerate(read_packages(project)):
        probe_dir = scratch / f"isolate-{i}"
        probe_dir.mkdir(parents=True, exist_ok=True)
        (probe_dir / "devbox.json").write_text(json.dumps({"packages": [entry]}))
        if lock is not None:
            (probe_dir / "devbox.lock").write_text(json.dumps(_filtered_lock(lock, entry)))
        ok, output, _ = devbox_install(probe_dir, run, retry=False)
        if not ok:
            failed.append((entry, output))
    return failed


def probe_script(entries: list[str]) -> str:
    lines = ["set +e"]
    for entry in entries:
        name = package_name(entry)
        lines.append(f'out=$({probe_command(name)} 2>&1)')
        lines.append("rc=$?")
        lines.append(f'echo "PROBE {name} $rc"')
        lines.append(f'if [ "$rc" != 0 ]; then printf "%s\\n" "$out" | sed "s/^/OUT:{name}:/"; fi')
    return "\n".join(lines) + "\n"


def run_probes(project: Path, entries: list[str], scratch: Path, run: Runner) -> dict[str, tuple[bool, str]]:
    """name -> (ok, output) for every package, from the PROBE lines of one script run."""
    script = scratch / "probes.sh"
    script.write_text(probe_script(entries))
    try:
        proc = run(["devbox", "run", "--", "bash", str(script)], cwd=project, capture_output=True, text=True,
                   timeout=INSTALL_TIMEOUT, check=False)
        stdout, stderr = proc.stdout or "", proc.stderr or ""
    except (subprocess.TimeoutExpired, OSError) as exc:
        stdout, stderr = "", f"devbox run failed: {exc}"
    codes: dict[str, str] = {}
    outs: dict[str, list[str]] = {}
    for line in stdout.splitlines():
        if line.startswith("PROBE "):
            _, name, code = line.split(maxsplit=2)
            codes[name] = code.strip()
        elif line.startswith("OUT:"):
            _, name, text = line.split(":", 2)
            outs.setdefault(name, []).append(text)
    result = {}
    for entry in entries:
        name = package_name(entry)
        if name not in codes:
            result[name] = (False, last_lines(stdout + stderr) or f"no PROBE line for {name}")
        elif codes[name] == "0":
            result[name] = (True, "")
        else:
            result[name] = (False, last_lines("\n".join(outs.get(name, []))) or f"{probe_command(name)} exited {codes[name]}")
    return result


def lock_resolved(project: Path) -> dict[str, str]:
    try:
        entries = json.loads((project / "devbox.lock").read_text())["packages"]
    except (OSError, ValueError, KeyError):
        return {}
    return {k: str(v.get("resolved", "")) for k, v in entries.items() if not k.startswith(NIXPKGS) and isinstance(v, dict)}


def _pkg(entry: str, ok: bool = True, stage: str = "", error: str = "", attempts: int = 1) -> dict:
    return {"name": package_name(entry), "entry": entry, "ok": ok, "stage": stage, "attempts": attempts, "error": error}


def _pseudo(name: str, stage: str, error: str, attempts: int = 1) -> dict:
    return _pkg(name, False, stage, error, attempts)


def run_check(template: str, mode: str, work: Path, run: Runner = subprocess.run,
              sleep: Callable[[float], None] | None = None) -> tuple[list[dict], int]:
    """Render, install and probe one template; returns (package results, number of packages of the render)."""
    copier = [shutil.which("copier")] if shutil.which("copier") else ["uvx", "copier"]
    project = work / template
    shutil.rmtree(project, ignore_errors=True)
    work.mkdir(parents=True, exist_ok=True)
    try:
        proc = run([*copier, "copy", f"./templates/{template}", str(project), "--defaults", "--trust", "--skip-tasks",
                    "--data", f"project_name=install-{template}"], capture_output=True, text=True, check=False)
        rendered = proc.returncode == 0
        output = (proc.stdout or "") + (proc.stderr or "")
    except OSError as exc:
        rendered, output = False, str(exc)
    if rendered:
        try:
            entries = read_packages(project)
        except (OSError, ValueError, AttributeError) as exc:
            rendered, output = False, f"rendered devbox.json cannot be read: {exc}"
    if not rendered:
        return [_pseudo("(setup)", "render", last_lines(output))], 0
    results = [_pkg(e) for e in entries]

    def fail(entry_name: str, stage: str, error: str, attempts: int = 1) -> None:
        for r in results:
            if r["name"] == entry_name and r["ok"]:
                r.update(ok=False, stage=stage, error=error, attempts=attempts)
                return
        if not any(r["name"] == entry_name for r in results):
            results.append(_pseudo(entry_name, stage, error, attempts))

    before: dict[str, str] = {}
    if mode == "fresh":
        (project / "devbox.lock").unlink(missing_ok=True)
    else:
        problems = lock_problems(project)
        if problems:
            results.append(_pseudo("(lock)", "lock", "\n".join(problems)))
            return results, len(entries)
        before = lock_resolved(project)
    scratch = Path(tempfile.mkdtemp(prefix="isolate-", dir=work))
    ok, output, attempts = devbox_install(project, run, sleep)
    if not ok:
        if is_download_error(output):
            fail_error = last_lines(output)
            results.append(_pseudo("(setup)", "install", fail_error, attempts))
            return results, len(entries)
        failed = isolate(project, mode, scratch, run)
        for entry, out in failed:
            fail(package_name(entry), "install", last_lines(out))
        if not failed:
            results.append(_pseudo("(combination)", "install", last_lines(output), attempts))
        return results, len(entries)
    if mode == "locked":
        after = lock_resolved(project)
        for key, resolved in before.items():
            if after.get(key) != resolved:
                fail(package_name(key), "lock", f"{key}: resolved moved from {resolved} to {after.get(key, '(removed)')}")
    probes = run_probes(project, entries, scratch, run)
    for name, (pok, out) in probes.items():
        if not pok:
            fail(name, "probe", out)
    return results, len(entries)


def run_url() -> str:
    server, repo, run_id = (os.environ.get(k, "") for k in ("GITHUB_SERVER_URL", "GITHUB_REPOSITORY", "GITHUB_RUN_ID"))
    return f"{server}/{repo}/actions/runs/{run_id}" if server and repo and run_id else ""


def _cmd_select(args: argparse.Namespace) -> int:
    changed: list[str] = []
    if args.event == "pull_request":
        if not args.base:
            print("select: --base is required for pull_request", file=sys.stderr)
            return 2
        proc = subprocess.run(["git", "diff", "--name-only", f"{args.base}...HEAD"], capture_output=True, text=True, check=False)
        if proc.returncode != 0:
            print(f"select: git diff failed: {proc.stderr.strip()}", file=sys.stderr)
            return 2
        changed = proc.stdout.splitlines()
    chosen = select_templates(args.event, changed, shape_templates())
    print("templates=" + json.dumps(chosen, separators=(",", ":")))
    print("mode=" + ("locked" if args.event == "pull_request" else "fresh"))
    print("any=" + ("true" if chosen else "false"))
    return 0


def _cmd_check(args: argparse.Namespace) -> int:
    if args.template not in shape_templates():
        print(f"check: unknown template {args.template!r}", file=sys.stderr)
        return 2
    work = Path(args.work) if args.work else Path(tempfile.mkdtemp(prefix="template-install-"))
    packages, count = run_check(args.template, args.mode, work)
    bad = [p for p in packages if not p["ok"]]
    result = {"template": args.template, "mode": args.mode, "ok": not bad, "packages": packages, "run_url": run_url()}
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=2) + "\n")
    if not bad:
        print(f"{args.template}: installs ({count} packages, mode {args.mode})")
        return 0
    summary = [f"### {args.template} does not install ({args.mode})"]
    for p in bad:
        error = p["error"].strip()
        last = error.splitlines()[-1] if error else ""
        print(f"::error title={args.template}: {p['name']} does not install::{p['stage']}: {last}")
        print(error)
        summary += [f"- `{p['name']}` ({p['stage']})", "", "```", error, "```"]
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if path:
        with open(path, "a") as fh:
            fh.write("\n".join(summary) + "\n")
    return 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("select")
    s.add_argument("--event", required=True)
    s.add_argument("--base")
    c = sub.add_parser("check")
    c.add_argument("--template", required=True)
    c.add_argument("--mode", required=True, choices=["fresh", "locked"])
    c.add_argument("--out", required=True)
    c.add_argument("--work")
    args = parser.parse_args(argv)
    return _cmd_select(args) if args.cmd == "select" else _cmd_check(args)


if __name__ == "__main__":
    sys.exit(main())
