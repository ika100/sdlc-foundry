#!/usr/bin/env python3
# /// script
# requires-python = ">=3.11"
# dependencies = ["pyyaml"]
# ///
"""Captured gate samples (spec 236, AC-236.7): real gh and run-store outputs of a repo rendered from this branch's templates.

    uv run scripts/gate-samples.py capture --repo <owner/repo> --commit <sha> --tag <vX.Y.Z> [--out DIR]
                                           [--in-progress-view FILE] [--runs-repo <owner/repo>]
    uv run scripts/gate-samples.py check [--out DIR]

`capture` runs the gh calls the gate readers make, rewrites the owner and repo to `acme/svc`, drops what names a person
(GitHub user objects, API URLs, e-mail addresses) and writes the samples plus `manifest.yml`. A run view taken while the run
was still going cannot be fetched afterwards: pass the file saved then with `--in-progress-view`; without it the old sample
and its manifest entry stay (and `check` names it once the workflow changes). The run-store records come from
`--runs-repo` or `CPLAT_RUNS_REPO`; without one they are not read (the platform workflow produces no run-store records, spec 298).
Every sample a capture does not write keeps its file, gets the current workflow hash and a `restamped_reason`. A stale sample is
refreshed by `cplat platform gate-samples refresh`.

`check` exits 1 and names every sample whose workflow hash differs from the current template workflow.

    uv run scripts/gate-samples.py restamp --since <git-ref> --reason "<why the change cannot affect the samples>" [--out DIR]

`restamp` is for a workflow change that leaves the samples true (say, a step the gates never read). `--since` is a commit whose
workflow the samples match; `restamp` refuses when the diff from it touches a scan, upload or artifact line, and otherwise sets
every sample's hash to the current one and records `restamped_reason` next to it. Anything else needs a `capture`.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = "templates/service-python/.github/workflows/ci.yml"
DEFAULT_OUT = ROOT / "tests" / "cplat" / "fixtures" / "gates"
SLUG = "acme/svc"
RUN_FIELDS = ("attempt,conclusion,createdAt,databaseId,displayTitle,event,headBranch,headSha,name,number,startedAt,status,"
              "updatedAt,url,workflowDatabaseId,workflowName")
VIEW_FIELDS = RUN_FIELDS + ",jobs"
IN_PROGRESS = "main-run-view-in-progress.json"
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
VERSION = re.compile(r"^## \[(\d+\.\d+\.\d+)\]", re.M)


class CaptureError(Exception):
    pass


def workflow_hash() -> str:
    return hashlib.sha256((ROOT / WORKFLOW).read_bytes()).hexdigest()


def platform_version() -> str:
    """The latest released version, as `cplat` reports it (the first `## [x.y.z]` heading of docs/CHANGELOG.md)."""
    m = VERSION.search((ROOT / "docs" / "CHANGELOG.md").read_text())
    return m.group(1) if m else "0.0.0"


def gh(args: list[str]) -> str:
    p = subprocess.run(["gh", *args], capture_output=True, text=True)
    if p.returncode != 0:
        raise CaptureError(f"gh {' '.join(args)}: {p.stderr.strip() or p.returncode}")
    return p.stdout


def gh_json(args: list[str]) -> object:
    return json.loads(gh(args))


class Scrub:
    """Rewrites owner/repo to acme/svc and removes what names a person; `leaks` finds anything left."""

    def __init__(self, repo: str, extra: dict[str, str] | None = None) -> None:
        owner, name = repo.split("/", 1)
        self.pairs = [(repo, SLUG)] + list((extra or {}).items()) + [(name, "svc"), (owner, "acme")]
        if owner.lower() != owner:                                          # GHCR image names are lower case
            self.pairs.append((owner.lower(), "acme"))
        self.words = {owner, owner.lower(), name, *(extra or {})}

    def text(self, s: str) -> str:
        for old, new in self.pairs:
            s = s.replace(old, new)
        return EMAIL.sub("dev@example.invalid", s)

    def __call__(self, v: object) -> object:
        if isinstance(v, dict):
            if "login" in v and ("avatar_url" in v or "html_url" in v):     # a GitHub user object
                return {"login": "acme", "type": v.get("type")}
            out = {}
            for k, x in v.items():
                if k == "verification" and isinstance(x, dict):            # signature payloads carry name and e-mail
                    out[k] = {"verified": x.get("verified"), "reason": x.get("reason")}
                    continue
                if k == "patch":                                            # file contents of a commit: no gate reads them
                    continue
                y = self(x)
                if isinstance(y, str) and re.search(r"api\.github\.com/|avatars\.githubusercontent\.com", y):
                    continue                                                # API links are not read by any gate
                out[self.text(k) if isinstance(k, str) else k] = y
            return out
        if isinstance(v, list):
            return [self(x) for x in v]
        if isinstance(v, str):
            return self.text(v)
        return v

    def leaks(self, text: str) -> list[str]:
        found = [w for w in sorted(self.words) if w and w in text]
        found += [w for w in ("eike", "/Users/") if w.lower() in text.lower()]
        found += [m for m in EMAIL.findall(text) if m != "dev@example.invalid"]
        if re.search(rf"github\.com/(?!{re.escape(SLUG)})", text):
            found.append("a github.com/ link other than github.com/acme/svc")
        return found


def download_report(repo: str, rid: str, name: str) -> dict:
    with tempfile.TemporaryDirectory() as d:
        gh(["run", "download", rid, "-R", repo, "-n", name, "-D", d])
        files = list(Path(d).rglob("*.json"))
        if len(files) != 1:
            raise CaptureError(f"artifact {name} of run {rid} holds {len(files)} JSON files, expected 1")
        return json.loads(files[0].read_text())


def newest_records(runs_repo: str) -> tuple[tuple[str, dict], tuple[str, dict]]:
    """(path, record) of the newest ship record with a smoke section, and of the newest verify record whose smoke names a
    full-sha image in dev or staging (the shape the prod evidence reads)."""
    ship = verify = None
    with tempfile.TemporaryDirectory() as d:
        gh(["repo", "clone", runs_repo, d, "--", "--depth", "1", "-q"])
        for f in sorted(Path(d).glob("runs/*/*/*/*.json"), key=lambda p: p.name, reverse=True):
            try:
                rec = json.loads(f.read_text())
            except ValueError:
                continue
            sm = rec.get("smoke") if isinstance(rec, dict) else None
            rel = f.relative_to(d).as_posix()
            if ship is None and rec.get("kind") == "ship" and sm:
                ship = (rel, rec)
            if (verify is None and rec.get("kind") == "verify" and isinstance(sm, dict) and sm.get("env") in {"dev", "staging"}
                    and re.fullmatch(r"sha-[0-9a-f]{40}", str(sm.get("image")))):
                verify = (rel, rec)
            if ship and verify:
                return ship, verify
    raise CaptureError(f"run store {runs_repo}: no {'ship record with a smoke section' if ship is None else 'verify record'}")


def store_scrub(rec: dict) -> Scrub:
    """A record of another repo: its owner/repo becomes acme/svc, its system name (the repo name without -api/-web) acme."""
    repo = str(rec.get("repo") or "")
    name = repo.split("/", 1)[-1]
    system = name.rsplit("-", 1)[0] if "-" in name else ""
    extra = {name: "svc", system: "acme"} if system else {}
    return Scrub(repo, extra)


def capture(args: argparse.Namespace) -> int:
    repo, sha, tag, out = args.repo, args.commit, args.tag, Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    scrub = Scrub(repo)
    samples: dict[str, tuple[object, str, Scrub]] = {}

    def add(name: str, data: object, source: str, s: Scrub = scrub) -> None:
        samples[name] = (s(data), s.text(source), s)

    a = ["run", "list", "-R", repo, "--workflow", "ci", "--branch", "main", "--commit", sha, "--event", "push", "--json", RUN_FIELDS]
    runs = gh_json(a)
    if not runs:
        raise CaptureError(f"no ci push run on main for {sha}")
    add("main-run-list.json", runs, "gh " + " ".join(a))
    rid = str(max(runs, key=lambda r: r["databaseId"])["databaseId"])
    a = ["run", "view", rid, "-R", repo, "--json", VIEW_FIELDS]
    add("main-run-view.json", gh_json(a), "gh " + " ".join(a))
    a = ["api", f"repos/{repo}/actions/runs/{rid}/artifacts"]
    add("main-run-artifacts.json", gh_json(a), "gh " + " ".join(a) + " (API links dropped)")
    add("image-scan-amd64.json", download_report(repo, rid, "image-scan-amd64"),
        f"gh run download {rid} -R {repo} -n image-scan-amd64 (the Trivy JSON inside)")

    a = ["run", "list", "-R", repo, "--workflow", "ci", "--branch", tag, "--event", "push", "--json", RUN_FIELDS]
    tag_runs = gh_json(a)
    if not tag_runs:
        raise CaptureError(f"no ci push run for tag {tag}")
    add("tag-run-list.json", tag_runs, "gh " + " ".join(a))
    trid = str(max(tag_runs, key=lambda r: r["databaseId"])["databaseId"])
    a = ["run", "view", trid, "-R", repo, "--json", VIEW_FIELDS]
    add("tag-run-view.json", gh_json(a), "gh " + " ".join(a))
    add("image-scan-release.json", download_report(repo, trid, "image-scan-release"),
        f"gh run download {trid} -R {repo} -n image-scan-release (the Trivy JSON inside)")

    a = ["api", f"repos/{repo}/commits/{sha}"]
    add("commit.json", gh_json(a), "gh " + " ".join(a) + " (user objects, signature payload, file patches and API links dropped)")
    name = repo.split("/", 1)[1]
    a = ["pr", "list", "-R", repo, "--state", "all", "--head", f"pin/dev-{name}-{sha[:7]}", "--json", "number,state,url"]
    add("pin-pr-list.json", gh_json(a), "gh " + " ".join(a) + " (the system has no system repo, so the component repo"
        " was asked; no pin PR exists)")

    runs_repo = args.runs_repo or os.environ.get("CPLAT_RUNS_REPO")
    if runs_repo:
        (ship_path, ship_rec), (ver_path, ver_rec) = newest_records(runs_repo)
        for sample, path, rec, what in (("runstore-ship-record.json", ship_path, ship_rec, "newest ship record with a smoke section"),
                                        ("runstore-verify-record.json", ver_path, ver_rec,
                                         "newest verify record with a dev or staging smoke of a sha- image")):
            s = store_scrub(rec)
            samples[sample] = (s(rec), f"run store (CPLAT_RUNS_REPO): {what}, {path}; its repo rewritten to {SLUG}", s)

    if args.in_progress_view:
        raw = json.loads(Path(args.in_progress_view).read_text())
        if raw.get("status") == "completed":
            raise CaptureError(f"{args.in_progress_view} is a finished run, not one still in progress")
        add(IN_PROGRESS, raw, f"gh run view {raw.get('databaseId')} -R {repo} --json {VIEW_FIELDS} (saved live while the run"
            f" was {raw.get('status')})")

    manifest_path = out / "manifest.yml"
    old = yaml.safe_load(manifest_path.read_text()) if manifest_path.is_file() else {}
    entries = dict((old or {}).get("samples") or {})
    meta = {"platform_version": platform_version(), "template_sha256": workflow_hash(),
            "captured_at": dt.date.today().isoformat()}
    problems = []
    for name, (data, source, s) in samples.items():
        text = json.dumps(data, indent=1) + "\n"
        if len(text) > 100_000:                                             # the Trivy reports: one line, as Trivy wrote them
            text = json.dumps(data, separators=(",", ":")) + "\n"
        left = s.leaks(text) + s.leaks(source) + scrub.leaks(text)
        if left:
            problems.append(f"{name}: {sorted(set(left))}")
            continue
        (out / name).write_text(text)
        entries[name] = {**meta, "source": source}
    if not problems:
        why_kept = {"runstore-ship-record.json": "the workflow does not produce run-store records (spec 298)",
                    "runstore-verify-record.json": "the workflow does not produce run-store records (spec 298)",
                    IN_PROGRESS: "the main run finished before a view in progress was read"}
        for name, e in entries.items():
            if name in samples or not (out / name).is_file():
                continue
            e["restamped_reason"] = (f"{meta['captured_at']} kept from {e.get('captured_at')}: "
                                     f"{why_kept.get(name, 'this capture does not produce it')}")
            e["template_sha256"] = meta["template_sha256"]
    manifest_path.write_text(yaml.safe_dump({"template_workflow": WORKFLOW, "samples": dict(sorted(entries.items()))},
                                            sort_keys=False, width=200))
    if problems:
        print("not written, they still name the capture's owner or a person:\n  " + "\n  ".join(problems), file=sys.stderr)
        return 1
    print(f"wrote {len(samples)} samples and manifest.yml to {out}")
    if IN_PROGRESS not in samples:
        print(f"{IN_PROGRESS} kept as it was: pass --in-progress-view with a view saved while a run was going")
    return 0


def check(args: argparse.Namespace) -> int:
    path = Path(args.out) / "manifest.yml"
    if not path.is_file():
        print(f"no {path}: run capture", file=sys.stderr)
        return 1
    m = yaml.safe_load(path.read_text())
    current = (ROOT / m["template_workflow"]).read_bytes()
    digest = hashlib.sha256(current).hexdigest()
    stale = [n for n, s in m["samples"].items() if s.get("template_sha256") != digest or not (Path(args.out) / n).is_file()]
    if stale:
        print(f"stale gate samples ({m['template_workflow']} changed since their capture): {', '.join(stale)}\n"
              "refresh: cplat platform gate-samples refresh (or: uv run scripts/gate-samples.py capture --repo <owner/repo> --commit <sha> "
              "--tag <vX.Y.Z>)", file=sys.stderr)
        return 1
    print(f"{len(m['samples'])} gate samples match {m['template_workflow']}")
    return 0


# `secrets-scan` is the detect-secrets recipe of the security job, which no sample holds (#1375)
SCAN_LINE = re.compile(r"trivy|image-scan|upload-artifact|artifact|sarif|\b(?<!secrets-)scan", re.I)


def restamp(args: argparse.Namespace) -> int:
    path = Path(args.out) / "manifest.yml"
    if not path.is_file():
        print(f"no {path}: run capture", file=sys.stderr)
        return 1
    m = yaml.safe_load(path.read_text())
    diff = subprocess.run(["git", "diff", "-U0", args.since, "--", m["template_workflow"]], cwd=ROOT, capture_output=True, text=True)
    if diff.returncode != 0:
        raise CaptureError(f"git diff {args.since}: {diff.stderr.strip()}")
    touched = [ln for ln in diff.stdout.splitlines() if ln[:1] in "+-" and ln[:3] not in ("+++", "---") and SCAN_LINE.search(ln)]
    if touched:
        print("the change touches scan, upload or artifact lines, so the samples need a recapture:\n  " + "\n  ".join(touched),
              file=sys.stderr)
        return 1
    digest = workflow_hash()
    for s in m["samples"].values():
        s["template_sha256"] = digest
        s["restamped_reason"] = f"{dt.date.today().isoformat()} since {args.since}: {args.reason}"
    path.write_text(yaml.safe_dump(m, sort_keys=False, width=200))
    print(f"restamped {len(m['samples'])} samples to {digest[:12]}")
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("capture")
    c.add_argument("--repo", required=True)
    c.add_argument("--commit", required=True)
    c.add_argument("--tag", required=True)
    c.add_argument("--out", default=str(DEFAULT_OUT))
    c.add_argument("--in-progress-view", help="a `gh run view --json` file saved while main's run was still going")
    c.add_argument("--runs-repo", help="the run store (default: CPLAT_RUNS_REPO)")
    k = sub.add_parser("check")
    k.add_argument("--out", default=str(DEFAULT_OUT))
    r = sub.add_parser("restamp")
    r.add_argument("--since", required=True)
    r.add_argument("--reason", required=True)
    r.add_argument("--out", default=str(DEFAULT_OUT))
    a = p.parse_args(argv)
    try:
        return {"capture": capture, "check": check, "restamp": restamp}[a.cmd](a)
    except CaptureError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
