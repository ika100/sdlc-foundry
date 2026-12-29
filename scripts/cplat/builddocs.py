"""cplat component build docs — the docs step of /component:build, checked by cplat, not by the agent (spec 261).

  cplat.py build docs <spec> --start [--json]     open build:docs, export the OpenAPI document, print the brief
  cplat.py build docs <spec> --check [--json]     only README.md blocks and docs/api.md may differ from the base; commit them
  cplat.py build docs <spec> --restore            put every path changed since the base back (commits stay)
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path

import core
import runs
import spec as specmod
import spec_docs
import spec_ux
from core import PlatformError

OPENAPI = "docs/openapi.json"
API_MD = "docs/api.md"
README = "README.md"
BLOCKS = ("features", "usage")
MARKER = re.compile(r"<!--\s*(/?)docs:([a-z]+)\s*-->")
API_LINK = re.compile(r"\]\([^)\s]*openapi\.json[^)]*\)")


def _git(repo: Path, *args: str, check: bool = False):
    return core.run(["git", "-C", str(repo), *args], check=check)


def _out(repo: Path, *args: str) -> str:
    return _git(repo, *args).stdout.strip()


def _state_path(repo: Path, sid: str) -> Path:
    p = Path(_out(repo, "rev-parse", "--git-path", f"cplat-docs-{sid}.json"))
    return p if p.is_absolute() else repo / p


def _sha(path: Path) -> str | None:
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None


def _commit(repo: Path, message: str, *paths: str) -> str:
    _git(repo, "add", "--", *paths, check=True)
    _git(repo, *core.git_identity(repo), "commit", "-q", "-s", "-m", message, check=True)
    return _out(repo, "rev-parse", "HEAD")


# ---------------- blocks ----------------

def parse_blocks(text: str) -> tuple[list[tuple[str, int, int]], list[str]]:
    """([(name, start, end)] of the balanced blocks, markers included, [unbalanced marker texts])."""
    blocks: list[tuple[str, int, int]] = []
    bad: list[str] = []
    opened: tuple[str, int, str] | None = None
    for m in MARKER.finditer(text):
        closing, name = bool(m.group(1)), m.group(2)
        if not closing:
            if opened:
                bad.append(opened[2])
            opened = (name, m.start(), m.group(0))
        elif opened and opened[0] == name:
            blocks.append((name, opened[1], m.end()))
            opened = None
        else:
            bad.append(m.group(0))
    if opened:
        bad.append(opened[2])
    return blocks, bad


def strip_blocks(text: str) -> str:
    """The text with every block removed (markers included) and trailing whitespace stripped."""
    blocks, _ = parse_blocks(text)
    out, pos = [], 0
    for _, a, b in blocks:
        out.append(text[pos:a])
        pos = b
    out.append(text[pos:])
    return "".join(out).rstrip()


def _outside_end(text: str) -> int:
    """Offset just after the last non-whitespace character outside every block."""
    blocks, _ = parse_blocks(text)
    best, pos = 0, 0
    for _, a, b in [*blocks, (None, len(text), len(text))]:
        seg = text[pos:a].rstrip()
        if seg.strip():
            best = pos + len(seg)
        pos = b
    return best


def _readme_errors(base: str | None, now: str) -> list[str]:
    blocks, bad = parse_blocks(now)
    if bad:
        return [f"unbalanced marker {b}" for b in bad]
    errs = [f"unknown block {n}" for n in dict.fromkeys(n for n, _, _ in blocks) if n not in BLOCKS]
    old = base or ""
    a, b = strip_blocks(old).splitlines(), strip_blocks(now).splitlines()
    if a != b:
        n = next((i for i, (x, y) in enumerate(zip(a, b), 1) if x != y), min(len(a), len(b)) + 1)
        errs.append(f"text outside the docs blocks changed (first difference at line {n})")
        return errs
    known = {n for n, _, _ in parse_blocks(old)[0]}
    end = _outside_end(now)
    if any(n not in known and s < end for n, s, _ in blocks):
        errs.append("a new block must be added at the end")
    return errs


# ---------------- state, changes ----------------

def _state(repo: Path, sid: str) -> dict:
    try:
        return json.loads(_state_path(repo, sid).read_text())
    except (OSError, ValueError):
        raise PlatformError("run --start first", hint=f"cplat component build docs {sid} --start") from None


def _changed(repo: Path, base: str) -> list[str]:
    tracked = _out(repo, "diff", "--name-only", base).splitlines()
    fresh = _out(repo, "ls-files", "--others", "--exclude-standard").splitlines()
    return sorted(dict.fromkeys([*tracked, *fresh]))


# ---------------- start ----------------

def _can_export(repo: Path) -> bool:
    try:
        scripts = json.loads((repo / "devbox.json").read_text()).get("shell", {}).get("scripts", {})
    except (OSError, ValueError, AttributeError):
        return False
    return isinstance(scripts, dict) and "openapi-export" in scripts


def start(repo: Path, ref: str, as_json: bool) -> int:
    sp = specmod.find(repo, ref)
    decision = spec_docs.decide(repo, sp)
    if decision["docs"] == "none":
        raise PlatformError(f"{sp.id}: no docs step ({decision['reason']})")
    runs.mark(repo, "build:docs")
    exported = _can_export(repo)
    if exported:
        proc = core.run(["devbox", "run", "openapi-export"], cwd=repo, check=False, repo_command=True)
        if proc.returncode != 0:
            last = (proc.stderr or proc.stdout).strip().splitlines()
            raise PlatformError(f"openapi-export failed: {last[-1] if last else 'exit ' + str(proc.returncode)}")
        if _out(repo, "status", "--porcelain", "--", OPENAPI):
            _commit(repo, f"docs(api): export the OpenAPI document for {sp.id}", OPENAPI)
    base = _out(repo, "rev-parse", "HEAD")
    openapi = OPENAPI if exported and (repo / OPENAPI).is_file() else None
    state = {"base": base, "openapi": openapi, "openapi_sha256": _sha(repo / OPENAPI) if openapi else None}
    path = _state_path(repo, sp.id)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(state))
    shape = specmod.repo_shape(repo) or ""
    design = sp.dir / "design.md"
    contract = "none"
    if design.is_file():
        text = specmod.sections(design.read_text()).get("contract", "").strip()
        contract = text or "none"
    mb = _out(repo, "merge-base", "main", "HEAD") or base
    brief = {"spec": sp.id, "base": base, "shape": shape, "audience": "users" if shape == "web-nextjs" else "consumers",
             "openapi": openapi, "criteria": [{"id": ac, "text": line.strip()} for ac, line in spec_docs._active_criteria(sp)],
             "matched": decision["matched"], "contract": contract, "diff_stat": _out(repo, "diff", "--stat", f"{mb}..HEAD")}
    if as_json:
        print(json.dumps(brief, indent=2))
    else:
        for key, value in brief.items():
            if key == "criteria":
                value = "\n" + "\n".join(f"  {c['id']}: {c['text']}" for c in value)
            elif key == "matched":
                value = ", ".join(f"{k} ({', '.join(v)})" for k, v in value.items()) or "none"
            elif isinstance(value, str) and "\n" in value:
                value = "\n" + value
            print(f"{key}: {value if value is not None else 'none'}")
    return 0


# ---------------- check ----------------

def _show(repo: Path, base: str, path: str) -> str | None:
    p = _git(repo, "show", f"{base}:{path}")
    return p.stdout if p.returncode == 0 else None


def check(repo: Path, ref: str, as_json: bool) -> int:
    sp = specmod.find(repo, ref)
    state = _state(repo, sp.id)
    base = state["base"]
    errors: list[dict] = []

    def fail(file: str, why: str) -> None:
        errors.append({"file": file, "why": why})

    changed = _changed(repo, base)
    for path in changed:
        if path not in (README, API_MD, OPENAPI):
            fail(path, "the docs step may change only README.md blocks and docs/api.md")
    if _sha(repo / OPENAPI) != state.get("openapi_sha256"):
        fail(OPENAPI, "written by cplat, not the agent")
    readme = repo / README
    text = readme.read_text() if readme.is_file() else ""
    if README in changed:
        for why in _readme_errors(_show(repo, base, README), text):
            fail(README, why)
    api = repo / API_MD
    if state.get("openapi") and api.is_file() and not API_LINK.search(api.read_text()):
        fail(API_MD, "must link to openapi.json")
    blocks, _ = parse_blocks(text)
    seen = "\n".join(text[a:b] for _, a, b in blocks) + "\n" + (api.read_text() if api.is_file() else "")
    refs = set(spec_ux.AC_REF.findall(seen))
    covers = [ac for ac, _ in spec_docs._active_criteria(sp) if ac in refs]
    missing = [ac for ac in spec_docs.decide(repo, sp)["matched"] if ac not in covers]
    files = [f for f in (README, API_MD) if f in changed]
    commit = None
    if not errors and files:
        commit = _commit(repo, f"docs: user docs for {sp.id}", *files)
    if as_json:
        print(json.dumps({"ok": not errors, "files": files, "errors": errors, "covers": covers, "missing": missing,
                          "commit": commit}, indent=2))
    elif errors:
        for e in errors:
            print(f"FAIL {e['file']}: {e['why']}")
    else:
        print(f"OK docs: {', '.join(files) or 'none'}; covers {', '.join(covers) or 'none'}; "
              f"missing {', '.join(missing) or 'none'}")
    return 1 if errors else 0


# ---------------- restore ----------------

def restore(repo: Path, ref: str) -> int:
    sp = specmod.find(repo, ref)
    base = _state(repo, sp.id)["base"]
    changed = _changed(repo, base)
    tracked = set(_out(repo, "ls-files").splitlines())
    for path in changed:
        if _git(repo, "cat-file", "-e", f"{base}:{path}").returncode == 0:
            _git(repo, "checkout", base, "--", path, check=True)
        elif path in tracked:
            _git(repo, "rm", "-q", "-f", "--", path, check=True)
        else:
            (repo / path).unlink(missing_ok=True)
    print(f"RESTORED {len(changed)} file(s)")
    return 0


# ---------------- CLI ----------------

def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="cplat component build docs", description=__doc__)
    ap.add_argument("spec")
    ap.add_argument("--repo", default=".")
    mode = ap.add_mutually_exclusive_group(required=True)
    for name in ("start", "check", "restore"):
        mode.add_argument(f"--{name}", action="store_true")
    ap.add_argument("--json", action="store_true")
    ns = ap.parse_args(argv)
    repo = Path(ns.repo).resolve()
    if ns.start:
        return start(repo, ns.spec, ns.json)
    if ns.check:
        return check(repo, ns.spec, ns.json)
    return restore(repo, ns.spec)
