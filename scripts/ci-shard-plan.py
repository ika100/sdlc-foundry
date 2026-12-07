#!/usr/bin/env python3
"""Spec 238: write shard-plan.json for the ci test shards.

The quarantine comes from the open `flaky` issues, the durations from the last green ci run on main. A source that cannot be read
becomes null with its note, so the shards fall back to all-blocking and round-robin. Always exits 0.

Usage: ci-shard-plan.py --repo OWNER/REPO --out PATH
"""
import argparse
import json
import re
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "cplat"))

import autoissue  # noqa: E402
from citests import NO_DURATIONS, NO_QUARANTINE  # noqa: E402

SIGNATURE = re.compile(r"^Signature: (flaky:[0-9a-f]{16})$", re.MULTILINE)
ARTIFACT = "cplat-test-durations"


def read_quarantine(repo: str) -> dict[str, int] | None:
    try:
        issues = autoissue.GhTracker().open_issues(repo, ["flaky"], 30.0)
        found: dict[str, int] = {}
        for issue in sorted(issues, key=lambda i: i.number):
            m = SIGNATURE.search(issue.body or "")
            if m and m.group(1) not in found:
                found[m.group(1)] = issue.number
        return found
    except Exception:  # noqa: BLE001
        return None


def _api(path: str) -> dict:
    code, out, err = autoissue.gh(["api", path], timeout=30.0)
    if code != 0:
        raise RuntimeError(err.strip() or f"gh exit {code}")
    return json.loads(out)


def _number(v: object) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def read_durations(repo: str) -> tuple[dict[str, float], dict[str, str]] | None:
    try:
        runs = _api(f"repos/{repo}/actions/workflows/ci.yml/runs?branch=main&event=push&status=success&per_page=10")["workflow_runs"]
        for run in runs:
            run_id = run["id"]
            arts = _api(f"repos/{repo}/actions/runs/{run_id}/artifacts?name={ARTIFACT}")["artifacts"]
            if not any(a.get("name") == ARTIFACT and not a.get("expired") for a in arts):
                continue
            with tempfile.TemporaryDirectory() as tmp:
                code, _, _ = autoissue.gh(["run", "download", str(run_id), "-R", repo, "-n", ARTIFACT, "-D", tmp], timeout=60.0)
                if code != 0:
                    return None
                doc = json.loads((Path(tmp) / "durations.json").read_text(encoding="utf-8"))
            durations = doc["durations"]
            if not isinstance(durations, dict) or not all(isinstance(k, str) and _number(v) for k, v in durations.items()):
                return None
            return durations, {"run_id": str(run_id), "sha": str(run.get("head_sha") or doc.get("sha") or "")}
        return None
    except Exception:  # noqa: BLE001
        return None


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--repo", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args(argv)
    notes: list[str] = []
    lines: list[str] = []

    quarantine = read_quarantine(args.repo)
    if quarantine is None:
        notes.append(NO_QUARANTINE)
        lines.append(NO_QUARANTINE)
    else:
        nums = ", ".join(f"#{n}" for n in sorted(quarantine.values()))
        lines.append(f"quarantined: {len(quarantine)} tests" + (f" ({nums})" if nums else ""))

    got = read_durations(args.repo)
    if got is None:
        notes.append(NO_DURATIONS)
        lines.append(NO_DURATIONS)
        durations, source = None, None
    else:
        durations, source = got
        lines.append(f"durations: {len(durations)} tests from run {source['run_id']}")

    plan = {"schema": 1, "quarantine": quarantine, "durations": durations, "durations_source": source, "notes": notes}
    try:
        Path(args.out).write_text(json.dumps(plan, indent=2) + "\n", encoding="utf-8")
    except OSError as e:
        lines.append(f"could not write {args.out}: {e}")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
