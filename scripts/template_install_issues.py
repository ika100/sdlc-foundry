#!/usr/bin/env python3
"""Turn the result files of the daily template install jobs into issues (spec 276, AC-276.3).

  template_install_issues.py --results <dir> [--repo ika100/sdlc-foundry] [--today YYYY-MM-DD]

One open issue per broken package lists the templates it breaks; a later red run comments at most once a day; the first
green run says the package installs again. It reuses autoissue's tracker, renderer and signature, not `autoissue.file`
(whose +1 on every call would break the daily limit and which has no green comment). A GitHub error exits 1.
"""
from __future__ import annotations

import argparse
import datetime
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "cplat"))

import autoissue  # noqa: E402

DEFAULT_REPO = "ika100/sdlc-foundry"
RED = "**Still red on "
GREEN = "**Installs again on "
SIGNATURE = re.compile(r"^Signature: (install:[0-9a-f]{16})$", re.M)


def package_name(entry: str) -> str:
    """`pip-audit@2.10.1` -> `pip-audit`."""
    return entry.split("@", 1)[0]


def collect(results: list[dict]) -> dict[str, dict]:
    """name -> {"templates": {template: stage}, "entries": [..], "error": first failing error, "run_url": url}."""
    red: dict[str, dict] = {}
    for res in results:
        for pkg in res.get("packages", []):
            if pkg.get("ok"):
                continue
            name = package_name(str(pkg.get("name") or pkg.get("entry") or ""))
            item = red.setdefault(name, {"templates": {}, "entries": [], "error": "", "run_url": ""})
            item["templates"].setdefault(str(res.get("template")), str(pkg.get("stage") or ""))
            entry = str(pkg.get("entry") or name)
            if entry not in item["entries"]:
                item["entries"].append(entry)
            if not item["error"]:
                item["error"] = str(pkg.get("error") or "")
            item["run_url"] = item["run_url"] or str(res.get("run_url") or "")
    return red


def template_lines(templates: dict[str, str]) -> list[str]:
    return [f"- {t}: {stage}" for t, stage in sorted(templates.items())]


def listed_templates(body: str) -> dict[str, str]:
    """The `- <template>: <stage>` lines of the `## Templates` section of an issue body."""
    found: dict[str, str] = {}
    inside = False
    for line in body.splitlines():
        if line.startswith("## "):
            inside = line.strip() == "## Templates"
        elif inside and line.startswith("- "):
            name, _, stage = line[2:].partition(":")
            found[name.strip()] = stage.strip()
    return found


def issue_body(name: str, sig: str, item: dict, run_url: str) -> tuple[str, str]:
    # Not autoissue.render: its scrub reads `pip-audit@2.10.1` as an e-mail address; only the evidence is scrubbed here.
    evidence = autoissue.scrub(autoissue.feedback.tail(item["error"])) if item["error"].strip() else "(none)"
    fence = autoissue._fence(evidence)
    parts = ["## Package", f"- package: `{name}`", *(f"- failing entry: `{e}`" for e in item["entries"]), "",
             "## Templates", *template_lines(item["templates"]), "",
             "## Evidence", f"{fence}text", evidence, fence, "",
             "## Run", f"- {run_url or 'none'}", "",
             "_Filed automatically by the daily template install check (spec 276)._", "", f"Signature: {sig}"]
    return f"[auto] template install: {name} does not install", "\n".join(parts)


def _prefixed(comments: list[str], marker: str) -> bool:
    return any(c.startswith(marker) for c in comments)


def _report(results: list[dict], tracker, repo: str, today: str, actions: list[str]) -> None:
    timeout = autoissue.TIMEOUT_S
    red = collect(results)
    run_url = next((str(r.get("run_url")) for r in results if r.get("run_url")), "")
    seen = {str(r.get("template")) for r in results}
    by_sig: dict[str, list] = {}
    for issue in tracker.open_issues(repo, ["auto-filed"], timeout):
        m = SIGNATURE.search(issue.body or "")
        if m:
            by_sig.setdefault(m.group(1), []).append(issue)
    red_sigs = set()
    for name, item in sorted(red.items()):
        sig = autoissue.signature("install", name)
        red_sigs.add(sig)
        url = item["run_url"] or run_url
        open_ones = sorted(by_sig.get(sig, []), key=lambda i: i.number)
        if not open_ones:
            title, body = issue_body(name, sig, item, url)
            created = tracker.create(repo, title, body, autoissue.BASE_LABELS + autoissue.KIND_LABELS["install"], timeout)
            actions.append(f"filed {name}: {created}")
            continue
        issue = open_ones[0]
        if listed_templates(issue.body) != item["templates"]:
            title, body = issue_body(name, sig, item, url)
            tracker.edit(repo, issue.number, issue.title or title, body, timeout)
            actions.append(f"updated templates of #{issue.number} ({name})")
        if (issue.created_at or "").startswith(today):
            continue
        if _prefixed(tracker.comments(repo, issue.number, timeout), f"{RED}{today}**"):
            continue
        text = "\n".join([f"{RED}{today}**", "", *template_lines(item["templates"]), "", f"Run: {url or 'none'}"])
        tracker.comment(repo, issue.number, text, timeout)
        actions.append(f"commented still red on #{issue.number} ({name})")
    for sig, issues in sorted(by_sig.items()):
        if sig in red_sigs:
            continue
        for issue in issues:
            named = listed_templates(issue.body)
            if not named or not set(named) <= seen:
                continue                        # a missing result proves nothing
            marks = [c for c in tracker.comments(repo, issue.number, timeout) if c.startswith((RED, GREEN))]
            if marks and marks[-1].startswith(GREEN):
                continue
            tracker.comment(repo, issue.number, f"{GREEN}{today}**\n\nRun: {run_url or 'none'}", timeout)
            actions.append(f"commented installs again on #{issue.number}")


def report(results: list[dict], tracker, repo: str, today: str) -> list[str]:
    """The lines of what was done; a TrackerError propagates."""
    actions: list[str] = []
    _report(results, tracker, repo, today, actions)
    return actions


def load_results(directory: Path) -> list[dict]:
    return [json.loads(p.read_text(encoding="utf-8")) for p in sorted(directory.rglob("*.json"))]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--results", type=Path, required=True)
    ap.add_argument("--repo", default=DEFAULT_REPO)
    ap.add_argument("--today", default=datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d"))
    args = ap.parse_args(argv)
    actions: list[str] = []
    try:
        _report(load_results(args.results), autoissue.GhTracker(), args.repo, args.today, actions)
    except autoissue.TrackerError as exc:
        for line in actions:
            print(line)
        print(f"GitHub error: {exc}", file=sys.stderr)
        return 1
    for line in actions or ["nothing to report"]:
        print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main())
