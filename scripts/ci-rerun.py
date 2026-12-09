#!/usr/bin/env python3
"""Spec 238: rerun the 1 to 5 failed tests of a shard once; a test that passes on the rerun is flaky, not a failure.

Usage: ci-rerun.py --report PATH --exit-code RC -- <pytest argv...>
"""
import argparse
import json
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts", "cplat"))

import citests  # noqa: E402


def _load(path: str) -> dict | None:
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _header(data: dict) -> list[str]:
    ran = len(data.get("ran") or [])
    collected = len(data.get("collected") or [])
    head = f"shard {data.get('shard')}/{data.get('total')}: {ran} of {collected} tests"
    estimate = data.get("estimate_s")
    if data.get("split") == "duration" and isinstance(estimate, (int, float)):
        lines = [f"{head}, estimated {estimate:.1f} s"]
    else:
        lines = [head]
        if data.get("split") != "duration" and citests.NO_DURATIONS not in (data.get("notes") or []):
            lines.append(citests.NO_DURATIONS)
    return lines + [str(n) for n in data.get("notes") or []]


def _write(path: str, data: dict) -> None:
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(os.path.abspath(path)), prefix=".rerun-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def _node(root: str, test_id: str) -> str:
    """The id as seen from the working folder: pytest reports ids relative to its root folder (tests/cplat)."""
    return f"{root}/{test_id}" if root else test_id


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--report", required=True)
    ap.add_argument("--exit-code", type=int, required=True)
    ap.add_argument("argv", nargs="*")
    args = ap.parse_args()
    rc = args.exit_code
    data = _load(args.report)
    if data is None:
        print(f"shard report unreadable: {args.report}")
        return rc or 1
    print("\n".join(_header(data)), flush=True)
    failed = data.get("failed")
    failed = failed if isinstance(failed, dict) else {}
    if rc != 1 or not failed:
        return rc
    if len(failed) > citests.RERUN_LIMIT:
        print(f"no rerun: {len(failed)} tests failed (more than {citests.RERUN_LIMIT})")
        return 1
    root = data.get("root")
    root = root if isinstance(root, str) else ""
    results = []
    for test_id in sorted(failed):
        proc = subprocess.run([*args.argv, "-n", "0", "-p", "no:cacheprovider", _node(root, test_id)], cwd=ROOT, check=False)
        results.append({"id": test_id, "result": "flaky" if proc.returncode == 0 else "failed", "tail": failed[test_id]})
    data["rerun"] = results
    _write(args.report, data)
    for r in results:
        print(f"{r['result']} {r['id']}")
    return 0 if all(r["result"] == "flaky" for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
