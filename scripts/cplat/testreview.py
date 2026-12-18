"""cplat component build reviewed — the commit that freezes the acceptance tests after their one review (spec 179).

  cplat.py build reviewed <spec> [--repo DIR] [--findings N] [--finding '<kind>']... [--unresolved '<test> | <AC id> | <what>']...
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path

import core
import spec as specmod
from core import PlatformError

REVIEWED_MSG = "reviewed acceptance tests for"
ACCEPTANCE_MSG = "acceptance tests for"
KINDS = ("fixture", "contract", "design", "test pair", "criterion")


def _git(repo: Path, *args: str) -> tuple[int, str]:
    proc = core.run(["git", "-C", str(repo), *args], check=False)
    return proc.returncode, proc.stdout.strip()


def _range(repo: Path, head: str) -> str:
    for ref in ("main", "origin/main"):
        code, out = _git(repo, "merge-base", ref, head)
        if code == 0 and out:
            return f"{out}..{head}"
    return head


def _find(repo: Path, spec_id: str, msg: str, head: str) -> list[str]:
    code, out = _git(repo, "log", f"--grep={msg} {spec_id}", "--format=%H", _range(repo, head))
    return out.split() if code == 0 and out else []


def _acceptance(repo: Path, sp, head: str = "HEAD") -> list[str]:
    code, out = _git(repo, "log", "--no-merges", "--format=%H%x09%s", _range(repo, head))
    if code != 0 or not out:
        return []
    ac = re.compile(rf"(?<![\w-])AC-{re.escape(str(sp.number))}\.")
    found = []
    for line in out.splitlines():
        sha, _, subject = line.partition("\t")
        if ACCEPTANCE_MSG not in subject or REVIEWED_MSG in subject:
            continue
        if sp.id in subject or ac.search(subject):
            found.append(sha)
    return found


def reviewed_commit(repo: Path, spec_id: str, head: str = "HEAD") -> str | None:
    shas = _find(repo, spec_id, REVIEWED_MSG, head)
    return shas[0] if shas else None


def unresolved(repo: Path, spec_id: str, head: str = "HEAD") -> list[dict]:
    sha = reviewed_commit(repo, spec_id, head)
    if not sha:
        return []
    _, body = _git(repo, "log", "-1", "--format=%b", sha)
    found = []
    for line in body.splitlines():
        if not line.startswith("unresolved:"):
            continue
        parts = [p.strip() for p in line[len("unresolved:"):].split("|", 2)]
        if len(parts) == 3:
            found.append({"test": parts[0], "criterion": parts[1], "what": parts[2]})
    return found


def _parse(value: str, active: list[str]) -> str:
    parts = [p.strip() for p in value.split("|", 2)]
    if len(parts) != 3 or not all(parts):
        raise PlatformError(f"--unresolved {value!r} needs three non-empty parts",
                            hint="use '<test> | <AC id> | <what>'")
    if parts[1] not in active:
        raise PlatformError(f"--unresolved names {parts[1]}, which is not an active criterion of the spec",
                            hint="use an AC id of the spec that is not withdrawn")
    return " | ".join(parts)


def _red_gate(repo: Path, sp) -> None:
    """Spec 205: where the red check runs (pytest; vitest, go, maven, dotnet, #1490) the tests freeze only after a red check
    that exited 0 on their current content. #1383: in every shape they never freeze with a relative import that cannot
    resolve."""
    import buildtests
    import quiet_red
    doc = buildtests.build_tests(repo, sp.id, None, False, None, red=True)
    if doc.get("imports"):                         # #1383: in every shape, also where test-fast runs no pytest
        raise PlatformError("an acceptance test imports a path that can never resolve, so it can never pass:\n  "
                            + "\n  ".join(doc["imports"]),
                            hint="send these `test error` lines back to the tester (Acceptance mode), then record the review again")
    if doc.get("rules"):                           # spec 240: a finding of the repo's test-file rules blocks the freeze
        raise PlatformError("the acceptance tests have rules findings, so they cannot freeze:\n  "
                            + "\n  ".join(doc["rules"]),
                            hint="send these rules: lines back to the tester (Acceptance mode), then record the review again")
    if doc.get("approved"):                        # #1512: a build never changes an approved spec's criteria
        raise PlatformError("the build changed approved criteria, so the acceptance tests cannot freeze:\n  "
                            + "\n  ".join(doc["approved"]),
                            hint="undo those edits as each line says; a criterion change needs `/component:spec --amend` "
                                 "and the user's approval, never the build")
    if not doc["command"]:
        return
    refusal = PlatformError("the red check has not passed on the current acceptance tests",
                            hint=f"run the line `cplat component build tests {sp.id} --red` prints; it must exit 0")
    gd = core.git_dir(repo)
    try:
        rec = json.loads(((gd if gd.is_absolute() else repo / gd) / quiet_red.RECORD_FILE).read_text()) if gd else None
    except (OSError, ValueError):
        rec = None
    if not isinstance(rec, dict) or rec.get("exit") != 0 or not isinstance(rec.get("files"), dict):
        raise refusal
    for f in doc["files"]:
        p = repo / f
        if not p.is_file() or rec["files"].get(f) != hashlib.sha256(p.read_bytes()).hexdigest():
            raise refusal


def findings_line(n: int, kinds: list[str] | None) -> str:
    for k in kinds or []:
        if k not in KINDS:
            raise PlatformError(f"unknown finding kind '{k}'; allowed kinds: {', '.join(KINDS)}",
                                hint="use one of the allowed kinds exactly")
    if not kinds:
        return f"findings: {n}"
    counts = ", ".join(f"{k} {kinds.count(k)}" for k in KINDS if k in kinds)
    return f"findings: {len(kinds)} ({counts})"


def commit(repo: Path, spec_ref: str, findings: int, unresolved: list[str],
           kinds: list[str] | None = None) -> str:
    sp = specmod.find(repo, spec_ref)
    _red_gate(repo, sp)
    code, out = _git(repo, "status", "--porcelain", "--untracked-files=no")
    if out:
        raise PlatformError("tracked files have uncommitted changes", hint="commit the tests first")
    if not _acceptance(repo, sp):
        raise PlatformError(f"no commit '{ACCEPTANCE_MSG} {sp.id}' on this branch",
                            hint="run the red-tests step and commit the acceptance tests first")
    lines = [findings_line(findings, kinds)] + [f"unresolved: {_parse(v, sp.active_acs())}" for v in unresolved]
    subject = f"test({sp.number}): {REVIEWED_MSG} {sp.id}"
    proc = core.run(["git", "-C", str(repo), *core.git_identity(repo), "commit", "-s", "--allow-empty",
                     "-m", subject, "-m", "\n".join(lines)], check=False)
    if proc.returncode != 0:
        raise PlatformError(f"git commit failed: {(proc.stderr or proc.stdout).strip()}")
    return _git(repo, "rev-parse", "HEAD")[1]


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="cplat component build reviewed", description=__doc__)
    ap.add_argument("spec")
    ap.add_argument("--repo", default=".")
    ap.add_argument("--findings", type=int, default=None)
    ap.add_argument("--finding", action="append", default=[])
    ap.add_argument("--unresolved", action="append", default=[])
    ns = ap.parse_args(argv)
    findings_line(len(ns.finding), ns.finding)
    if ns.finding and ns.findings is not None and ns.findings != len(ns.finding):
        raise PlatformError(f"--findings {ns.findings} does not match the {len(ns.finding)} --finding values")
    n = len(ns.finding) if ns.finding else (ns.findings or 0)
    repo = Path(ns.repo).resolve()
    sp = specmod.find(repo, ns.spec)
    if (sha := reviewed_commit(repo, sp.id)):
        print(f"already reviewed at {sha[:7]}")
        return 0
    sha = commit(repo, ns.spec, n, ns.unresolved, ns.finding or None)
    print(f"REVIEWED {sha[:7]}: {n} findings, {len(ns.unresolved)} unresolved")
    return 0
