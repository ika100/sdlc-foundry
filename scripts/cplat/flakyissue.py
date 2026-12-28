"""Spec 238: a test that failed and passed on its rerun is filed as `[auto] flaky test: <id>` through `autoissue`.

The 24 h cap is counted on GitHub (the CI runner has no ledger). `file_flaky` never raises.
"""
from __future__ import annotations

import datetime
import json

import autoissue
import citests


def draft(test_id: str, shard: int, sha: str, run_url: str, run_id: str, failure: str) -> autoissue.Draft:
    today = autoissue.now().astimezone(datetime.timezone.utc)
    return autoissue.Draft(
        kind="flaky", signature=citests.signature(test_id, failure), title=citests.title(test_id, failure), repo=autoissue.default_repo(),
        reason=f"flaky test: {test_id} failed and passed on its rerun at the same commit", command="pytest tests/cplat",
        phase=f"shard {shard}/4", evidence=citests.tail(failure), run_id=run_id, shape="platform", environment=[],
        sections=[("Test", f"- test id: `{test_id}`\n- shard: {shard}/4\n- commit: {sha}\n- ci run: {run_url}")],
        comment_lines=[f"- date: {today:%Y-%m-%d}", f"- commit: {sha}", f"- ci run: {run_url}"])


def github_cap_count(repo: str, window: float) -> int:
    """Flaky issues created in the last `window` seconds; raises `autoissue.TrackerError` when GitHub does not answer."""
    since = (autoissue.now() - datetime.timedelta(seconds=window)).astimezone(datetime.timezone.utc)
    query = f"repo:{repo} is:issue label:auto-filed label:flaky created:>={since:%Y-%m-%dT%H:%M:%SZ}"
    code, out, err = autoissue.gh(["api", "-X", "GET", "search/issues", "-f", f"q={query}", "-f", "per_page=1"])
    autoissue._check(code, err)
    try:
        return int(json.loads(out)["total_count"])
    except (ValueError, KeyError, TypeError) as e:
        raise autoissue.TrackerError("GitHub answered with unreadable JSON") from e


def file_flaky(d: autoissue.Draft) -> tuple[str, str]:
    """(line, result): `filed <url> new|+1` or `not filed: <reason>`; result is the outcome's result. Never raises."""
    try:
        out, reason = autoissue.file_once(d, cap_count=github_cap_count)
    except Exception as e:  # noqa: BLE001  (a filing never changes the job result)
        return f"not filed: {type(e).__name__}: {e}", "pending"
    if out.result in ("new", "+1"):
        return f"filed {out.url} {out.result}", out.result
    if out.result == "suppressed":
        return f"not filed: suppressed by #{out.number} (wontfix)", out.result
    return f"not filed: {reason or out.result}", out.result
