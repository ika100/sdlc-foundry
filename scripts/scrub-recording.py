#!/usr/bin/env python3
"""Remove private names from an asciinema recording (spec 225, rule `media` of check-docs.py).

  scrub-recording.py IN OUT [--map OLD=NEW]...

Replaces $HOME with `~`, and the repository's GitHub owner and the git user (name, email, and the login from
`gh api user` when reachable) with `demo-org` / `demo`; `<owner>/sdlc-foundry` and `<owner>.github.io/sdlc-foundry` stay.
`--map` pairs are applied first. IN and OUT may be `.cast` or `.cast.gz`. Exits 1 and names what is left when the
`media` scan of scripts/docmedia.py still finds something.
"""
from __future__ import annotations

import argparse
import gzip
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import docmedia  # noqa: E402


def run(*cmd: str) -> str:
    try:
        p = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return p.stdout.strip() if p.returncode == 0 else ""


def scrub(text: str, maps: list[tuple[str, str]]) -> str:
    for old, new in maps:
        text = text.replace(old, new)
    owner = docmedia.github_owner(ROOT)
    keep: dict[str, str] = {}
    if owner:
        for i, m in enumerate(sorted(set(docmedia.allowed_slug(owner).findall(text)))):
            keep[f"\x00slug{i}\x00"] = m
            text = text.replace(m, f"\x00slug{i}\x00")
    home = os.environ.get("HOME", "")
    if len(home) > 1:
        text = text.replace(home, "~")
    private = {owner: "demo-org"} if owner else {}
    for name in (run("git", "config", "user.name"), run("git", "config", "user.email"), run("gh", "api", "user", "--jq", ".login")):
        if len(name) >= 3:
            private[name] = "demo"
    for old in sorted(private, key=len, reverse=True):
        text = text.replace(old, private[old])
    for token, original in keep.items():
        text = text.replace(token, original)
    return text


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("src")
    ap.add_argument("dst")
    ap.add_argument("--map", action="append", default=[], metavar="OLD=NEW")
    args = ap.parse_args(argv)
    maps = []
    for pair in args.map:
        old, sep, new = pair.partition("=")
        if not sep or not old:
            ap.error(f"--map expects OLD=NEW, got {pair!r}")
        maps.append((old, new))
    text = scrub(docmedia.read_cast(Path(args.src)), maps)
    data = text.encode()
    Path(args.dst).write_bytes(gzip.compress(data) if args.dst.endswith(".gz") else data)
    left = docmedia.scan_text(text, ROOT)
    if left:
        print(f"{args.dst}: still shows {', '.join(left)}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
