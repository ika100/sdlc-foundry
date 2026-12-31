#!/usr/bin/env python3
"""Keep the dependency pins inside the Copier templates current (issue #56, idea 2).

Dependabot cannot read `pom.xml.jinja`, `package.json.jinja`, `go.mod.jinja` or `Directory.Packages.props.jinja`, so new projects would start with old
versions and receive the update pull requests on day one. This script instead:

  1. renders each template with its defaults into a temporary directory,
  2. lets the real ecosystem tool bump the *rendered* manifest (minor/patch only; majors stay a human decision),
  3. copies every changed line back into the template source when that line is unambiguous (the line appears
     literally, exactly once, with no Jinja on it),
  4. re-renders the changed template and checks that it now equals the bumped manifest.

  bump_template_pins.py [TEMPLATE...]   default: every template listed in UPDATERS
  bump_template_pins.py --list          show what would be handled

Spec 081: it also bumps the devbox pins of the gate tools (GATE_TOOLS) in every template's devbox.json, minor/patch
only (a 0.x tool stays within its 0.minor), using the version resolver devbox itself uses. The Python templates run pip-audit with uvx: its pin
(PIP_AUDIT_VERSION in scripts/deps.sh) follows PyPI under the same rule.

Spec 276: after the pin bumps it regenerates every template's devbox.lock from scratch (refresh_locks), so a moved pin
or a floating tool that moved upstream changes the lock in the same pull request; its `template-install` check then
installs every changed template from the new lock. A failed install keeps the old lock and is noted.

Lines it cannot map back (Jinja on the line, or ambiguous) are reported, never guessed.
"""
from __future__ import annotations

import argparse
import difflib
import json
import re
import urllib.parse
import urllib.request
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "cplat"))

# template -> manifests (relative to the project root) and the commands that bump them there.
UPDATERS: dict[str, dict] = {
    "service-java": {
        "files": ["pom.xml"],
        "commands": [
            ["mvn", "-B", "-q", "versions:update-parent", "-DallowMajorUpdates=false", "-DgenerateBackupPoms=false"],
            ["mvn", "-B", "-q", "versions:update-properties", "-DallowMajorUpdates=false", "-DgenerateBackupPoms=false"],
        ],
    },
    "library-java": {             # no parent POM: every version is a property
        "files": ["pom.xml"],
        "commands": [
            ["mvn", "-B", "-q", "versions:update-properties", "-DallowMajorUpdates=false", "-DgenerateBackupPoms=false"],
        ],
    },
    "web-nextjs": {
        "files": ["package.json"],
        "commands": [["npx", "--yes", "npm-check-updates", "-u", "--target", "minor"]],
    },
    "service-typescript": {
        "files": ["package.json"],
        "commands": [["npx", "--yes", "npm-check-updates", "-u", "--target", "minor"]],
    },
    "library-typescript": {
        "files": ["package.json"],
        "commands": [["npx", "--yes", "npm-check-updates", "-u", "--target", "minor"]],
    },
    "service-dotnet": {
        "files": ["Directory.Packages.props"],
        # minor/patch within the major (dotnet list package --highest-minor); the Jinja-free PackageVersion lines map back
        "commands": [["dotnet", "restore"], [sys.executable, str(ROOT / "scripts" / "dotnet_bump_minor.py")]],
    },
    "library-dotnet": {           # spec 221: the service's tooling, the same Directory.Packages.props mapping
        "files": ["Directory.Packages.props"],
        "commands": [["dotnet", "restore"], [sys.executable, str(ROOT / "scripts" / "dotnet_bump_minor.py")]],
    },
    "service-go": {
        "files": ["go.mod", "go.sum"],
        "atomic": True,           # go.mod and go.sum belong together: apply both or neither
        "commands": [["go", "get", "-u", "./..."], ["go", "mod", "tidy"]],
    },
}
WHOLE_FILE = {"go.sum"}          # generated, no per-line mapping: copied as a whole when the source has no Jinja
JINJA = ("{{", "{%", "{#")
# Lines that move together with something else by hand and are never bumped here (a consistency check requires
# package.json packageManager to equal the pnpm pin in devbox.json).
PROTECTED = ("\"packageManager\"",)


# spec 081: devbox packages whose output decides a gate; they are pinned in the templates and bumped here
GATE_TOOLS = ("detect-secrets", "trivy", "kustomize", "kubeconform", "ruff", "mypy", "golangci-lint",
              "govulncheck", "maven")
RESOLVE = "https://search.devbox.sh/v2/resolve?name={name}&version={version}"


def resolve(name: str, version: str) -> str | None:   # tests replace this
    try:
        url = RESOLVE.format(name=urllib.parse.quote(name), version=urllib.parse.quote(version))
        with urllib.request.urlopen(url, timeout=20) as r:
            return json.load(r).get("version")
    except (OSError, ValueError):
        return None


def same_line(version: str) -> str:
    """The version prefix a bump stays within: the major, or 0.<minor> for a 0.x tool."""
    parts = version.split(".")
    return parts[0] if parts[0] != "0" or len(parts) < 2 else f"0.{parts[1]}"


def bump_devbox(templates_dir: Path) -> tuple[list[str], list[str]]:
    """Bump every pinned gate tool in templates/*/devbox.json[.jinja]; returns (changes, notes)."""
    changes, notes, cache = [], [], {}
    for f in sorted(templates_dir.glob("*/devbox.json*")):
        text = f.read_text()
        for name, have in re.findall(r'"([a-z0-9-]+)@(\d[\w.]*)"', text):
            if name not in GATE_TOOLS:
                continue
            key = (name, same_line(have))
            if key not in cache:
                cache[key] = resolve(*key)
            new = cache[key]
            if not new:
                notes.append(f"{f.parent.name}: could not resolve {name}@{key[1]}")
            elif new != have:
                text = text.replace(f'"{name}@{have}"', f'"{name}@{new}"')
                changes.append(f"{f.parent.name}: {name} {have} -> {new}")
        f.write_text(text)
    return changes, notes


PIP_AUDIT_PIN = re.compile(r"^PIP_AUDIT_VERSION=(\d[\w.]*)", re.M)


def pypi_version(name: str) -> str | None:   # tests replace this
    """The newest release of a package on PyPI (never a pre-release), None when PyPI gives no answer."""
    try:
        with urllib.request.urlopen(f"https://pypi.org/pypi/{urllib.parse.quote(name)}/json", timeout=20) as r:
            return json.load(r)["info"]["version"]
    except (OSError, ValueError, KeyError, TypeError):
        return None


def bump_pip_audit(templates_dir: Path) -> tuple[list[str], list[str]]:
    """Bump PIP_AUDIT_VERSION in templates/*/scripts/deps.sh within its major; returns (changes, notes)."""
    changes, notes = [], []
    files = [f for f in sorted(templates_dir.glob("*/scripts/deps.sh")) if PIP_AUDIT_PIN.search(f.read_text())]
    new = pypi_version("pip-audit") if files else None
    for f in files:
        text, name = f.read_text(), f.parent.parent.name
        have = PIP_AUDIT_PIN.search(text).group(1)
        if not new:
            notes.append(f"{name}: could not resolve pip-audit on PyPI")
        elif same_line(new) != same_line(have):
            notes.append(f"{name}: pip-audit {new} is a new major, kept {have}")
        elif new != have:
            f.write_text(text.replace(f"PIP_AUDIT_VERSION={have}", f"PIP_AUDIT_VERSION={new}", 1))
            changes.append(f"{name}: pip-audit {have} -> {new}")
    return changes, notes


def lock_packages(path: Path) -> object:
    try:
        return json.loads(path.read_text()).get("packages")
    except (OSError, ValueError, AttributeError):
        return None


def refresh_locks(templates_dir: Path, copier: list[str], run=subprocess.run) -> tuple[list[str], list[str]]:
    """Spec 276: regenerate the devbox.lock of every template from scratch; returns (changes, notes).

    The defaults are rendered, the rendered lock is deleted and `devbox install` resolves it anew, so a floating tool
    (`@latest`) moves and a moved pin is locked. The lock is copied back only when its `packages` differ.
    """
    changes, notes = [], []
    for f in sorted(templates_dir.glob("*/devbox.json*")):
        name, committed = f.parent.name, f.parent / "devbox.lock"
        if not committed.is_file():
            continue
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / "project"
            try:
                render(f.parent, project, copier)
            except (subprocess.CalledProcessError, OSError) as e:
                notes.append(f"{name}: render failed, kept the old lock: {(str(e).strip().splitlines() or [''])[-1][:150]}")
                continue
            (project / "devbox.lock").unlink(missing_ok=True)
            res = run(["devbox", "install"], cwd=project, capture_output=True, text=True)
            fresh = project / "devbox.lock"
            if res.returncode != 0 or not fresh.is_file():
                lines = ((res.stderr or res.stdout or "").strip().splitlines() or ["no output"])
                notes.append(f"{name}: devbox install failed, kept the old lock: {lines[-1]}")
            elif lock_packages(fresh) != lock_packages(committed):
                committed.write_text(fresh.read_text())
                changes.append(f"{name}: devbox.lock refreshed")
    return changes, notes


def source_of(template_dir: Path, rel: str) -> Path | None:
    for candidate in (template_dir / rel, template_dir / f"{rel}.jinja"):
        if candidate.is_file():
            return candidate
    return None


def copy_back(old: str, new: str, source: str) -> tuple[str, list[str]]:
    """Apply the line changes old->new (both rendered) to the template `source`. Returns (new source, skipped notes)."""
    skipped: list[str] = []
    lines = source.split("\n")
    old_lines, new_lines = old.split("\n"), new.split("\n")
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(a=old_lines, b=new_lines, autojunk=False).get_opcodes():
        if tag == "equal":
            continue
        if tag != "replace" or (i2 - i1) != (j2 - j1):
            skipped.append(f"not a one-to-one line change: {' | '.join(old_lines[i1:i2])[:80]!r}")
            continue
        for before, after in zip(old_lines[i1:i2], new_lines[j1:j2]):
            if any(p in before for p in PROTECTED):
                continue
            hits = [n for n, line in enumerate(lines) if line == before]
            if len(hits) != 1 or any(t in before for t in JINJA):
                skipped.append(f"{before.strip()[:70]!r}: {'appears ' + str(len(hits)) + ' times in the template' if not any(t in before for t in JINJA) else 'contains Jinja'}")
                continue
            lines[hits[0]] = after
    return "\n".join(lines), skipped


def render(template_dir: Path, dest: Path, copier: list[str]) -> None:
    subprocess.run([*copier, "copy", str(template_dir), str(dest), "--defaults", "--trust", "--skip-tasks", "--data", "project_name=pin-probe"],
                   check=True, capture_output=True, text=True)


def bump(name: str, template_dir: Path, copier: list[str], run=subprocess.run) -> tuple[list[str], list[str]]:
    """Bump one template in place. Returns (changed template files, skipped notes). `run` is injectable for tests."""
    spec = UPDATERS[name]
    changed: list[str] = []
    skipped: list[str] = []
    with tempfile.TemporaryDirectory() as tmp:
        project = Path(tmp) / "project"
        render(template_dir, project, copier)
        before = {f: (project / f).read_text() for f in spec["files"] if (project / f).is_file()}
        for cmd in spec["commands"]:
            res = run(cmd, cwd=project, capture_output=True, text=True)
            if res.returncode != 0:
                skipped.append(f"{' '.join(cmd[:3])} failed: {(res.stderr or res.stdout).strip()[-200:]}")
        updated: dict[str, str] = {}
        originals: dict[Path, str] = {}
        for rel, old in before.items():
            new = (project / rel).read_text()
            if new == old:
                continue
            src = source_of(template_dir, rel)
            if src is None:
                skipped.append(f"{rel}: no template source")
                continue
            text = src.read_text()
            if rel in WHOLE_FILE:
                if any(t in text for t in JINJA):
                    skipped.append(f"{rel}: template source has Jinja, not copied")
                    continue
                result, notes = new, []
            else:
                result, notes = copy_back(old, new, text)
            skipped += [f"{rel}: {n}" for n in notes]
            if result != text:
                updated[rel] = result
                originals[src] = text
                src.write_text(result)
                changed.append(str(src.relative_to(template_dir.parent.parent)))
        if spec.get("atomic") and updated and skipped:
            for src, text in originals.items():
                src.write_text(text)
            return [], skipped + [f"rolled back: {name} is all-or-nothing and part of the update could not be applied"]
        if updated:   # the re-render must reproduce the bumped manifests
            verify = Path(tmp) / "verify"
            render(template_dir, verify, copier)
            for rel in updated:
                want = (project / rel).read_text()
                if rel not in WHOLE_FILE and (verify / rel).read_text() != want:
                    skipped.append(f"{rel}: re-render differs from the bumped manifest (review the diff)")
    return changed, skipped


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("templates", nargs="*", help=f"default: {', '.join(UPDATERS)}")
    ap.add_argument("--list", action="store_true")
    args = ap.parse_args(argv)
    if args.list:
        for n, s in UPDATERS.items():
            print(f"{n}: {', '.join(s['files'])}")
        return 0
    names = args.templates or list(UPDATERS)
    unknown = [n for n in names if n not in UPDATERS]
    if unknown:
        print(f"ERROR: unknown template(s): {', '.join(unknown)}", file=sys.stderr)
        return 2
    import core
    copier = core.find_copier()
    total = 0
    if not args.templates:
        changes, notes = bump_devbox(ROOT / "templates")
        more, more_notes = bump_pip_audit(ROOT / "templates")
        changes, notes = changes + more, notes + more_notes
        total += len(changes)
        print(f"gate tools: {len(changes)} pin(s) bumped" + "".join(f"\n  {c}" for c in changes))
        for n in notes:
            print(f"  note: {n}")
        if shutil.which("devbox") is None:
            print("devbox locks: skipped, devbox is not installed")
        else:
            locks, lock_notes = refresh_locks(ROOT / "templates", copier)
            total += len(locks)
            print(f"devbox locks: {len(locks)} refreshed" + "".join(f"\n  {c}" for c in locks))
            for n in lock_notes:
                print(f"  note: {n}")
    for n in names:
        tool = UPDATERS[n]["commands"][0][0]
        if shutil.which(tool) is None:
            print(f"{n}: skipped, '{tool}' is not installed")
            continue
        changed, skipped = bump(n, ROOT / "templates" / n, copier)
        total += len(changed)
        print(f"{n}: {len(changed)} file(s) bumped" + (f" ({', '.join(changed)})" if changed else ""))
        for s in skipped:
            print(f"  note: {s}")
    print(f"{total} template file(s) changed")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
