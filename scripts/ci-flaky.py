#!/usr/bin/env python3
"""Spec 238: the CI side of flaky platform tests. Always exits 0: it must never change the job result.

  ci-flaky.py file REPORT...                                      file each test the reruns reported `flaky`, one line per test
  ci-flaky.py record REPORT... --durations-out P --reruns-out P   write durations.json and (when a test was rerun) reruns.json
  ci-flaky.py quarantine-log REPORT                               print the quarantined tests with their issues and results

Environment: GITHUB_SHA, GITHUB_RUN_ID, RUN_URL, GH_TOKEN, GITHUB_EVENT_NAME, FORK (`true`: no GitHub call).
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "cplat"))

FORK_REASON = "pull request from a fork has a read-only token"


def load(path: str) -> dict | None:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def reruns_of(report: dict) -> list[dict]:
    items = report.get("rerun")
    return [r for r in items if isinstance(r, dict) and "id" in r] if isinstance(items, list) else []


def cmd_file(paths: list[str]) -> None:
    sha, run_id, run_url = (os.environ.get(k, "") for k in ("GITHUB_SHA", "GITHUB_RUN_ID", "RUN_URL"))
    fork = os.environ.get("FORK", "").strip().lower() == "true"
    seen: set[str] = set()
    for path in paths:
        report = load(path)
        if report is None:
            continue
        for r in reruns_of(report):
            test_id = str(r["id"])
            if r.get("result") != "flaky" or test_id in seen:
                continue
            seen.add(test_id)
            import citests
            changed = citests.checkout_paths(str(r.get("tail") or ""))   # #1751: one changed path, one issue
            if changed:
                key = "checkout:" + "\n".join(changed)
                if key in seen:
                    print(f"{test_id}: not filed: the checkout change {', '.join(changed)} is filed once")
                    continue
                seen.add(key)
            if fork:
                print(f"{test_id}: not filed: {FORK_REASON}")
                continue
            try:
                import flakyissue
                d = flakyissue.draft(test_id, int(report.get("shard") or 0), sha, run_url, run_id, str(r.get("tail") or ""))
                line, _ = flakyissue.file_flaky(d)
            except Exception as e:  # noqa: BLE001  (a filing never changes the job result)
                line = f"not filed: {type(e).__name__}: {e}"
            print(f"{test_id}: {line}")


def cmd_record(paths: list[str], durations_out: str | None, reruns_out: str | None) -> None:
    sha, run_id = os.environ.get("GITHUB_SHA", ""), os.environ.get("GITHUB_RUN_ID", "")
    durations: dict[str, float] = {}
    reruns: list[dict] = []
    for path in paths:
        report = load(path)
        if report is None:
            continue
        if isinstance(report.get("durations"), dict):
            durations.update(report["durations"])
        for r in reruns_of(report):
            reruns.append({"id": r["id"], "shard": report.get("shard"), "result": r.get("result")})
    try:
        if durations_out:
            Path(durations_out).write_text(json.dumps({"schema": 1, "sha": sha, "run_id": run_id, "durations": durations}), encoding="utf-8")
        if reruns_out and reruns:
            Path(reruns_out).write_text(json.dumps({"schema": 1, "sha": sha, "run_id": run_id,
                                                    "event": os.environ.get("GITHUB_EVENT_NAME", ""), "reruns": reruns}), encoding="utf-8")
    except OSError as e:
        print(f"not recorded: {e}")


def cmd_quarantine_log(path: str) -> None:
    report = load(path)
    if report is None:
        print(f"no quarantine report: {path} is missing or unreadable")
        return
    quarantined = report.get("quarantined") or []
    issues = report.get("quarantine_issues") or {}
    ran, failed = set(report.get("ran") or []), report.get("failed") or {}
    print(f"quarantined tests: {len(quarantined)}")
    for test_id in quarantined:
        result = "passed" if test_id in ran and test_id not in failed else "failed"
        print(f"#{issues.get(test_id, '?')} {result} {test_id}")


def option(args: list[str], name: str) -> tuple[list[str], str | None]:
    if name not in args:
        return args, None
    i = args.index(name)
    value = args[i + 1] if i + 1 < len(args) else None
    return args[:i] + args[i + 2:], value


def main(argv: list[str]) -> int:
    try:
        cmd, args = (argv[0] if argv else ""), argv[1:]
        if cmd == "file":
            cmd_file(args)
        elif cmd == "record":
            args, durations_out = option(args, "--durations-out")
            args, reruns_out = option(args, "--reruns-out")
            cmd_record(args, durations_out, reruns_out)
        elif cmd == "quarantine-log" and args:
            cmd_quarantine_log(args[0])
        else:
            print("usage: ci-flaky.py file REPORT... | record REPORT... --durations-out P --reruns-out P | quarantine-log REPORT")
    except Exception as e:  # noqa: BLE001  (never changes the job result)
        print(f"ci-flaky: {type(e).__name__}: {e}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
