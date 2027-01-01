#!/usr/bin/env python3
"""Keep template script copies equal to their system repo sources (spec 125 design decision 13; spec 130 gate.sh).

  sync-template-copies.py --check   exit 1 naming each copy that differs and the fix
  sync-template-copies.py           rewrite the copies from their sources
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TEMPLATES = ROOT / "templates"
APP, CLUSTER = TEMPLATES / "system" / "scripts", TEMPLATES / "cluster-gitops" / "scripts"
# (source, copy) pairs; a pair whose source does not exist is skipped.
COPIES: list[tuple[Path, Path]] = [
    (APP / "render.py", CLUSTER / "system_render.py"),
    (APP / "local-cluster.sh", CLUSTER / "local-cluster.sh"),
    (APP / "ports.sh", CLUSTER / "ports.sh"),
    (APP / "operator-handover.sh", CLUSTER / "operator-handover.sh"),   # local-cluster.sh calls it (#425)
    (APP / "uv-script.sh", CLUSTER / "uv-script.sh"),   # spec 209: inline scripts keyed by their dependencies
    (APP / "uv-script.sh", ROOT / "scripts" / "uv-script.sh"),
    (TEMPLATES / "service-python" / "scripts" / "pytest_limit" / "platform_test_limit.py",
     TEMPLATES / "library-python" / "scripts" / "pytest_limit" / "platform_test_limit.py"),   # spec 197
    (TEMPLATES / "service-python" / "scripts" / "pytest_limit" / "platform_test_limit.py",
     ROOT / "scripts" / "pytest_limit" / "platform_test_limit.py"),   # #1633: the platform's own test runs have the hung-test watch
] + [
    (APP / "gate.sh", TEMPLATES / t / "scripts" / "gate.sh")
    for t in ("cluster-gitops", "service-python", "library-python", "service-go", "service-java", "web-nextjs", "service-typescript", "library-typescript", "service-dotnet",
              "library-dotnet",
              "library-java")
] + [
    (TEMPLATES / "service-python" / "scripts" / "accepted-cves.sh", TEMPLATES / t / "scripts" / "accepted-cves.sh")   # spec 232
    for t in ("service-go", "service-java", "web-nextjs", "service-typescript", "service-dotnet", "library-python",
              "library-typescript", "library-java", "library-dotnet")   # spec 277: libraries get the list check too
] + [
    (TEMPLATES / "service-typescript" / "scripts" / name, TEMPLATES / t / "scripts" / name)   # spec 277: one audit helper and verdict
    for name, targets in (
        ("audit-accepted.sh", ("web-nextjs", "library-typescript", "service-go", "service-java", "library-java",
                               "service-dotnet", "library-dotnet")),
        ("deps.sh", ("web-nextjs", "library-typescript")),
        ("audit-verdict.mjs", ("web-nextjs", "library-typescript")),
    )
    for t in targets
] + [
    (TEMPLATES / "service-python" / "scripts" / "deps.sh", TEMPLATES / "library-python" / "scripts" / "deps.sh"),   # #1625
] + [
    (TEMPLATES / "service-python" / "scripts" / name, TEMPLATES / t / "scripts" / name)   # spec 255, spec 280
    for name in ("image-reuse.sh", "image-attest.sh")
    for t in ("service-go", "service-java", "web-nextjs", "service-typescript", "service-dotnet")
] + [
    (TEMPLATES / "service-dotnet" / name, TEMPLATES / "library-dotnet" / name)   # spec 221: one .NET deps recipe and style
    for name in ("scripts/deps.sh", ".editorconfig")
] + [
    (TEMPLATES / "service-java" / "scripts" / name, TEMPLATES / "library-java" / "scripts" / name)   # spec 217: one Maven deps recipe
    for name in ("deps.sh", "PomDeps.java")
] + [
    (APP / "token-check.sh", TEMPLATES / t / "scripts" / "token-check.sh")   # spec 235: one token check for every holder
    for t in ("cluster-gitops", "service-python", "service-go", "service-java", "service-dotnet", "service-typescript", "web-nextjs")
]


def differing() -> list[tuple[Path, Path]]:
    return [(s, d) for s, d in COPIES if s.is_file() and (not d.is_file() or d.read_bytes() != s.read_bytes())]


def main(argv: list[str]) -> int:
    bad = differing()
    if "--check" in argv:
        for src, dst in bad:
            print(f"{dst.relative_to(ROOT)} differs from {src.relative_to(ROOT)}; fix: uv run scripts/sync-template-copies.py", file=sys.stderr)
        return 1 if bad else 0
    for src, dst in bad:
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(src.read_bytes())
        print(f"rewrote {dst.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
