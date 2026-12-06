"""`cplat component release target|wait|gates`: the commit a component release tags (spec 138, #426), the wait for `main`'s
`ci` run on it before the tag (spec 143; refused when its image scan found fixable HIGH/CRITICAL vulnerabilities, #1177),
the wait for the pushed tag's own run (`wait --tag`, #1177: the release is done once its image job passed), and the decision whether that green run stands in for the release gates (`gates`,
spec 186: exit 0 reuse, 1 run them locally, 2 still running).

A release tag never rebuilds: CI gives the `sha-<40>` image of the tagged commit its `X.Y.Z` tags, and prod is refused unless
that digest is the one staging runs (spec 106). So the release tags the commit staging runs; a component without staging (a
library, or a repo not linked to a gitops-app) tags `main`'s head. The CHANGELOG and the next development version follow in
a PR after the tag (the release agent), never before it.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from core import PlatformError, run

SHA_PIN = re.compile(r"^sha-([0-9a-f]{40})$")
RELEASE_TAG = "v[0-9]*.[0-9]*.[0-9]*"
FOLLOW_UP = re.compile(r"^chore\(release\)", re.I)
SEMVER = re.compile(r"^v?(\d+)\.(\d+)\.(\d+)$")
AFTER_SHOWN = 10


def _git(repo: Path, *args: str, check: bool = True) -> str:
    r = run(["git", *args], cwd=repo, check=False)
    if check and r.returncode != 0:
        raise PlatformError(f"git {' '.join(args)} failed: {(r.stderr or r.stdout).strip()}")
    return r.stdout.strip() if r.returncode == 0 else ""


def shape_of(repo: Path) -> tuple[str, bool]:
    """(shape, deployable) of the repo; tests replace this."""
    import shapecmd
    r = shapecmd.route(repo)
    return r["shape"], bool(r["deployable"])


def staging_pin(repo: Path, apps: list[str], service: str) -> str | None:
    """The image tag the linked gitops-app pins staging to (sha-<40> for a build of main), or None; tests replace this."""
    import smoke
    return smoke.pinned_image(repo, apps, service, "staging")


def _apps(repo: Path) -> list[str]:
    import ship
    return ship.gitops_apps(repo)


def _service(repo: Path) -> str:
    import ship
    return ship.service_name(repo)


def no_staging(service: str, apps: list[str]) -> str:
    """The refusal of a deployable component that has no staging instance yet (`cplat next` keeps it from offering a release, #920)."""
    return f"no staging instance of {service} in {', '.join(apps)}"


def released_as(repo: Path, commit: str) -> str | None:
    """The release tag on `commit`, or None: a commit already released is not released again (local git only)."""
    return next((t for t in _git(repo, "tag", "--points-at", commit, "--list", RELEASE_TAG, check=False).splitlines() if t), None)


def next_dev(version: str, shape: str, repo: Path) -> dict | None:
    """The version file and the next development version the follow-up PR writes after tag `version`, or None (Go, and a
    library that reads its version from the tag)."""
    m = SEMVER.match(version)
    if not m:
        raise PlatformError(f"not a release version: {version}")
    major, minor, patch = map(int, m.groups())
    base = f"{major}.{minor}.{patch + 1}"
    if shape in ("service-python", "library-python"):
        py = repo / "pyproject.toml"
        project = py.read_text().split("[project]", 1)[-1].split("\n[", 1)[0] if py.is_file() else ""
        if re.search(r"^dynamic\s*=.*\bversion\b", project, re.M):
            return None
        return {"file": "pyproject.toml", "next": f"{base}.dev0"}
    if shape == "service-java":
        return {"file": "pom.xml", "next": f"{base}-SNAPSHOT"}
    if shape in ("web-nextjs", "service-typescript"):
        return {"file": "package.json", "next": f"{base}-dev.0"}
    return None


def target(repo: Path) -> dict:
    """The release decision: {"ok": True, ...} or {"ok": False, "reason", "staging", "candidate", "next"}. Changes nothing
    but the fetched refs."""
    _git(repo, "fetch", "-q", "origin", "--tags", check=False)
    head = _git(repo, "rev-parse", "--verify", "-q", "origin/main^{commit}", check=False)
    shape, deployable = shape_of(repo)
    service = _service(repo)

    def refuse(reason: str, staging: str | None) -> dict:
        cand = head or "none"
        nxt = (f"promote {cand} to staging in the gitops-app (/instance:promote {service} --to staging --sha {cand}), "
               "verify it (/instance:verify staging), then run /component:release again.")
        return {"ok": False, "reason": reason, "staging": staging, "candidate": head or None, "next": nxt}

    if not head:
        return refuse("no origin/main: fetch the repo's main from GitHub first", None)
    apps = _apps(repo)
    pin: str | None = None
    if not deployable:
        kind = "library" if "library" in shape else shape
        commit, source, why = head, "main", f"a {kind} ({shape}) is not deployed, so it has no staging environment"
    elif not apps:
        commit, source, why = head, "main", "the repo is not linked to a gitops-app (no .platform-app.yml), so it has no staging"
    else:
        try:
            pin = staging_pin(repo, apps, service)
        except Exception as e:  # noqa: BLE001  (an unreadable pin refuses; it never guesses a commit)
            return refuse(f"cannot read the staging pin of {service}: {e}", None)
        if not pin:
            return refuse(no_staging(service, apps), None)
        m = SHA_PIN.match(pin)
        if not m:
            return refuse(f"staging pins {pin}, not a sha-<40> build of main", pin)
        commit, source = m.group(1), "staging"
        why = (f"the commit staging runs ({pin}): CI re-tags its image without a rebuild, so prod gets the digest staging "
               "tested (spec 106)")
        if _git(repo, "cat-file", "-t", commit, check=False) != "commit" or \
                run(["git", "merge-base", "--is-ancestor", commit, "origin/main"], cwd=repo, check=False).returncode != 0:
            return refuse(f"staging runs {commit}, which is not on main", commit)
    if tagged := released_as(repo, commit):
        return refuse(f"{commit} is already released as {tagged}", commit if source == "staging" else None)
    previous = _git(repo, "describe", "--tags", "--abbrev=0", "--match", RELEASE_TAG, commit, check=False) or None
    rng = f"{previous}..{commit}" if previous else commit
    subjects = [s for s in _git(repo, "log", "--no-merges", "--reverse", "--format=%s", rng).splitlines() if s]
    new = [s for s in subjects if not FOLLOW_UP.match(s)]
    if not new:
        return refuse(f"nothing new since {previous or 'the start'} but release follow-up commits",
                      commit if source == "staging" else None)
    import releases
    version = "v" + releases.next_version(previous, new).lstrip("v") if previous else "v0.1.0"   # the templates declare 0.1.0
    after = [s for s in _git(repo, "log", "--no-merges", "--reverse", "--format=%s", f"{commit}..origin/main").splitlines() if s]
    return {"ok": True, "commit": commit, "source": source, "why": why, "version": version, "previous": previous,
            "subjects": new, "main": head, "after": after, "staging": pin, "shape": shape,
            "version_file": next_dev(version, shape, repo)}


def lines(d: dict) -> list[str]:
    if not d["ok"]:
        return [f"REFUSED: {d['reason']}", f"Staging commit: {d['staging'] or 'none'}",
                f"Candidate commit: {d['candidate'] or 'none'} (main's head)", f"Next: {d['next']}"]
    n = len(d["subjects"])
    out = [f"Release: {d['version']} (previous {d['previous'] or 'none: the first release'}, {n} commit{'s' if n != 1 else ''})"]
    if d["source"] == "staging":
        out.append(f"Tag: {d['commit']} — {d['why'].replace('its image', 'its image ' + d['version'].lstrip('v'), 1)}")
    else:
        out.append(f"Tag: {d['commit']} — main's head: {d['why']}; tagged after main's ci run on it passed")
    k = len(d["after"])
    if k:
        out.append(f"Main: {d['main']} — {k} commit{'s' if k != 1 else ''} after the tagged commit {'are' if k != 1 else 'is'} "
                   "not in this release")
        out += [f"  - {s}" for s in d["after"][:AFTER_SHOWN]]
        if k > AFTER_SHOWN:
            out.append(f"  … and {k - AFTER_SHOWN} more")
    else:
        out.append(f"Main: {d['main']} — nothing after the tagged commit")
    vf = d["version_file"]
    rel = d["version"].lstrip("v")
    if vf:
        out.append(f"Version file: {vf['file']} → {vf['next']} in the follow-up PR; the tagged commit's file shows the previous "
                   f"development version, the release version is the tag, the image's {rel} tag and the CHANGELOG")
    else:
        out.append(f"Version file: none (the version comes from the tag at build time); the release version is the tag, "
                   f"the image's {rel} tag and the CHANGELOG")
    return out


# ---------------- wait: main's ci run on the commit to tag (spec 143) ----------------

NO_RUN_GRACE = 120.0
FULL_SHA = re.compile(r"^[0-9a-f]{40}$")
SHORT_SHA = re.compile(r"^[0-9a-f]{4,39}$")


def resolve_commit(repo: Path, sha: str) -> str:
    """The full 40-character SHA of `sha`: GitHub matches `gh run list --commit` only on the full SHA, so a short one found
    no run (#1243). Resolved in the clone first, then by GitHub; an ambiguous or unknown prefix is refused at once."""
    import ship
    given = sha.strip().lower()
    if FULL_SHA.match(given):
        return given
    if not SHORT_SHA.match(given):
        raise PlatformError(f"--commit {sha!r} is not a commit SHA", "pass the full 40-character SHA (git rev-parse <ref>)")
    r = run(["git", "rev-parse", "--verify", "--quiet", "--end-of-options", f"{given}^{{commit}}"], cwd=repo, check=False)
    full = (r.stdout or "").strip()
    if r.returncode == 0 and FULL_SHA.match(full):
        return full
    if len([ln for ln in _git(repo, "rev-parse", "--disambiguate=" + given, check=False).splitlines() if ln]) > 1:
        raise PlatformError(f"--commit {given} is ambiguous: several commits start with it",
                            "pass more characters or the full SHA (git rev-parse <ref>)")
    slug = ship.service_slug(repo)
    found = (ship.gh(["api", f"repos/{slug}/commits/{given}", "--jq", ".sha"], cwd=repo, check=False) or "").strip()
    if FULL_SHA.match(found) and found.startswith(given):
        return found
    raise PlatformError(f"--commit {given} is not a commit known here or on {slug}",
                        "fetch (git fetch origin) and pass the full SHA (git rev-parse <ref>), in the repo that has it")
RED_CONCLUSIONS = {"failure", "cancelled", "timed_out", "startup_failure"}


def ci_wait(repo: Path, sha: str, timeout: float, interval: float = 10.0, grace: float = NO_RUN_GRACE) -> tuple[int, list[str]]:
    """Wait for `main`'s `ci` push run on `sha`: GREEN 0, RED 1 (with the failed log), NO RUN 1 after `grace`, TIMEOUT 2."""
    import ship
    import waits
    slug, s7 = ship.service_slug(repo), sha[:7]
    begin, last, known = waits.now(), None, False
    while True:
        out = ship.gh(["run", "list", "-R", slug, "--workflow", "ci", "--branch", "main", "--commit", sha, "--event", "push",
                       "--json", "databaseId,status,conclusion"], cwd=repo, check=False)
        try:
            rs = json.loads(out or "[]")
        except ValueError:
            rs = []
        elapsed = waits.now() - begin
        if rs:
            seen = ", ".join(f"run {r.get('databaseId')}: {r.get('conclusion') or r.get('status')}" for r in rs)
            if seen != last:
                print(f"{waits.clock()} {seen}", file=sys.stderr, flush=True)
                last = seen
            failed = [r for r in rs if r.get("conclusion") in RED_CONCLUSIONS]
            if failed:
                rid = str(failed[0].get("databaseId"))
                return waits.RED, [f"RED: main's ci run {rid} on {s7} {failed[0]['conclusion']}; do not tag",
                                   *ship.run_logs(repo, [(slug, rid)])]
            if all(r.get("status") == "completed" for r in rs):
                rid = str(max(rs, key=lambda r: r.get("databaseId") or 0).get("databaseId"))
                return _scanned(repo, slug, rid, s7, sha)
        elif not known:                           # #614: a commit of another repo has no run here either
            args = ["api", f"repos/{slug}/commits/{sha}", "--jq", ".sha"]
            found = ship.gh(args, cwd=repo, check=False) or ""
            if not found.strip().startswith(s7) and re.search(r"No commit found|HTTP 404|HTTP 422",
                                                              ship.GH_ERRORS.get(" ".join(args[:2]), "")):
                return waits.RED, [f"NO COMMIT: {s7} is not a commit of {slug}; run this in the repo that has it "
                                   "(`--repo <clone>`); do not tag"]
            known = found.strip().startswith(s7)       # a network error asks again on the next poll
        if not rs and elapsed >= grace:
            return waits.RED, [f"NO RUN: no ci run on main for {s7} after {int(grace)}s (a commit that changes only Markdown "
                               "builds no image); do not tag"]
        left = timeout - elapsed
        if left <= 0:
            return waits.TIMEOUT, [f"TIMEOUT: main's ci run on {s7} is still running after {int(timeout)}s",
                                   "run the same wait again"]
        waits.sleep(min(interval, left))


# ---------------- the image scan of a ci run (#1177) ----------------
# main's docker jobs scan the image with exit-code 0 (they only report); the tag's release-image job runs the same scan with
# exit-code 1. So a finding in main's run means the tag job will fail: `wait` refuses the tag instead of giving GREEN.

SCAN_TOTAL = re.compile(r"^Total:\s*(\d+)\s*\(")
VULN_ID = re.compile(r"CVE-\d{4}-\d{4,}|GHSA(?:-[0-9a-z]{4}){3}")
SEVERE = re.compile(r"HIGH|CRITICAL")
# `gh run view --log` starts every line with `<job>\t<step>\t<timestamp> ` (the first line of a step with a BOM); the step
# is named "Scan the image for fixable HIGH/CRITICAL vulnerabilities" and prints .trivyignore.yaml, so only the text after
# the prefix is read, and only Trivy's table rows count (#1242).
LOG_PREFIX = re.compile(r"^[^\t]*\t[^\t]*\t\ufeff?\d{4}-\d\d-\d\dT[0-9:.]+Z ?")
CELL_EDGE = re.compile(r"[│├┤┼]")
IMAGE_JOB = re.compile(r"^(docker|release-image)\b")
SCAN_READ_TRIES = 2
SCAN_NEXT = ("rebuild on a patched base image (bump the Dockerfile's base image, merge, let staging run the new build), or "
             "wait for the upstream fix and rebuild, or, after a review shows the finding does not affect this app, accept it "
             "in .trivyignore.yaml (id, statement, expired_at at most 30 days ahead; spec 232), merge and let staging run that "
             "build; then run /component:release again")


def scan_findings(log: str) -> tuple[int, list[str]]:
    """(findings, their ids in order) in the log of a job that ran the image scan: Trivy's table prints
    `Total: N (HIGH: h, CRITICAL: c)` per target and one row per finding (only fixable ones: `ignore-unfixed`). An id counts
    only in a vulnerability table row (columns from its `Vulnerability`/`Severity` header; Trivy leaves a merged severity or
    fixed version blank on the next rows) with severity HIGH or CRITICAL and a fixed version; a commented or printed file
    line never counts (#1242)."""
    total, ids = 0, []
    cols: tuple[int, int, int | None] | None = None
    sev = fixed = ""
    for raw in log.splitlines():
        ln = LOG_PREFIX.sub("", raw, count=1).strip()
        if m := SCAN_TOTAL.match(ln):
            total += int(m.group(1))
            continue
        if not ln.startswith(("│", "├")):
            if not ln.startswith("┌"):
                cols = None                        # a table ended (└) or other output: no row continues
            continue
        cells = [c.strip() for c in CELL_EDGE.split(ln)[1:-1]]
        if "Vulnerability" in cells and "Severity" in cells:
            cols = (cells.index("Vulnerability"), cells.index("Severity"),
                    cells.index("Fixed Version") if "Fixed Version" in cells else None)
            sev = fixed = ""
            continue
        if cols is None or len(cells) <= max(c for c in cols if c is not None):
            continue
        vi, si, fi = cols
        rule = lambda c: bool(c) and set(c) == {"─"}  # noqa: E731  (a separator cell: the merged value above ends)
        sev = "" if rule(cells[si]) else (cells[si] or sev)
        fixed = "n/a" if fi is None else "" if rule(cells[fi]) else (cells[fi] or fixed)
        if VULN_ID.fullmatch(cells[vi]) and SEVERE.fullmatch(sev) and fixed and cells[vi] not in ids:
            ids.append(cells[vi])
    return total, ids


def image_scan(repo: Path, slug: str, rid: str) -> tuple[int, list[str], str]:
    """The image scan findings of ci run `rid`: (count, ids, "") or (0, [], why the logs could not be read). A run without an
    image job has none. A failed read is tried again once, so a network blip does not decide."""
    import ship
    import waits
    err = ""
    for attempt in range(SCAN_READ_TRIES):
        if attempt:
            waits.sleep(5)
        try:
            view = _gh_json(repo, ["run", "view", rid, "-R", slug, "--json", "jobs"])
            jobs = [j for j in view.get("jobs") or []                                    # type: ignore[union-attr]
                    if IMAGE_JOB.match(j.get("name") or "") and j.get("conclusion") not in (None, "", "skipped")]
            count, ids = 0, []
            for j in jobs:
                ship.GH_ERRORS.pop("run view", None)
                log = ship.gh(["run", "view", "-R", slug, "--job", str(j["databaseId"]), "--log"], cwd=repo, check=False)
                failed = ship.GH_ERRORS.get("run view", "")
                if failed or not log:
                    raise PlatformError(f"log of job {j.get('name')}: {(failed or 'empty').splitlines()[-1]}")
                n, found = scan_findings(log)
                count += n
                ids += [i for i in found if i not in ids]
            return count, ids, ""
        except (PlatformError, AttributeError, KeyError, TypeError) as e:
            err = str(e)
    return 0, [], err


def _named(count: int, ids: list[str]) -> str:
    return ", ".join(ids) if ids else f"{count} finding{'s' if count != 1 else ''} (ids not readable from the log)"


def _scanned(repo: Path, slug: str, rid: str, s7: str, sha: str = "") -> tuple[int, list[str]]:
    """GREEN for main's passed run `rid`, unless its image scan reported fixable HIGH/CRITICAL findings (RED, no tag)."""
    import accepted
    import waits
    green = f"GREEN: main's ci run on {s7} passed; its image can be tagged"
    entries, problems = accepted.parse(accepted.at_commit(repo, sha) if sha else None, accepted.today())
    if problems:                       # spec 232: the tag's release-image job checks the same file and would fail
        return waits.RED, [f"RED: {accepted.FILE} on {s7} has entries the tag's release-image job refuses, so do not tag:",
                           *[f"  {p}" for p in problems],
                           f"Next: fix the finding or renew the review in {accepted.FILE} on main, let staging run that "
                           "build, then run /component:release again. No tag is pushed."]
    known = {e.id for e in entries}
    tail = [accepted.summary(entries)] if entries else []
    count, ids, err = image_scan(repo, slug, rid)
    if err:
        return waits.REACHED, [green, *tail, f"WARNING: cannot read the image scan of ci run {rid} ({err}); the tag's own scan "
                                             "decides, so wait for the tag's image job after the tag (cplat component release "
                                             "wait --tag vX.Y.Z)"]
    blocking = [i for i in ids if i not in known]
    if blocking or (count and not ids):
        return waits.RED, [f"RED: main's ci run {rid} on {s7} passed, but its image scan found fixable HIGH/CRITICAL "
                           f"vulnerabilities: {_named(count, blocking)}; the tag's release-image job runs the same scan with "
                           "exit-code 1 and would fail, so do not tag",
                           f"Next: {SCAN_NEXT}. No tag is pushed."]
    return waits.REACHED, [green, *tail]


# ---------------- wait --tag: the tag's ci run, which gives the image its X.Y.Z tags (#1177) ----------------

RELEASE_JOB = re.compile(r"^(release-image|publish)\b")


def tag_wait(repo: Path, tag: str, timeout: float, interval: float = 10.0,
             grace: float = NO_RUN_GRACE) -> tuple[int, list[str]]:
    """Wait for the `ci` run of the pushed tag `tag`: GREEN 0 once it passed (its release-image or publish job made the
    X.Y.Z artifact), RED 1 when it failed (with the cause and the next step) or never started, TIMEOUT 2."""
    import ship
    import waits
    slug, ver = ship.service_slug(repo), tag.lstrip("v")
    begin, last = waits.now(), None
    while True:
        out = ship.gh(["run", "list", "-R", slug, "--workflow", "ci", "--branch", tag, "--event", "push",
                       "--json", "databaseId,status,conclusion"], cwd=repo, check=False)
        try:
            rs = json.loads(out or "[]")
        except ValueError:
            rs = []
        elapsed = waits.now() - begin
        if rs:
            r = max(rs, key=lambda x: x.get("databaseId") or 0)
            rid, state = str(r.get("databaseId")), r.get("conclusion") or r.get("status")
            if state != last:
                print(f"{waits.clock()} {tag}: run {rid}: {state}", file=sys.stderr, flush=True)
                last = state
            if r.get("status") == "completed":
                try:
                    view = _gh_json(repo, ["run", "view", rid, "-R", slug, "--json", "jobs"])
                    jobs = [j for j in view.get("jobs") or [] if RELEASE_JOB.match(j.get("name") or "")]  # type: ignore[union-attr]
                except (PlatformError, AttributeError):
                    jobs = []
                names = ", ".join(f"{j.get('name')}: {j.get('conclusion')}" for j in jobs) or "no release-image job read"
                if r.get("conclusion") == "success":
                    return waits.REACHED, [f"GREEN: {tag}'s ci run {rid} passed ({names}); the {ver} image (or package) is "
                                           "published, so the release is ready for prod promotion"]
                count, ids, _ = image_scan(repo, slug, rid)
                outl = [f"RED: {tag}'s ci run {rid} {r.get('conclusion')} ({names}); no {ver} image exists, so the release "
                        "is not done and not ready for prod"]
                if count or ids:
                    outl.append(f"Cause: the image scan found fixable HIGH/CRITICAL vulnerabilities: {_named(count, ids)}")
                    nxt = f"Next: {SCAN_NEXT}, which releases the next version; the tag {tag} stays without an image"
                else:
                    nxt = (f"Next: read the log above; a transient failure: `gh run rerun {rid} --failed -R {slug}`, then this "
                           f"wait again; otherwise fix it on main and run /component:release again (the tag {tag} stays "
                           "without an image)")
                return waits.RED, [*outl, *ship.run_logs(repo, [(slug, rid)]), nxt]
        if not rs and elapsed >= grace:
            return waits.RED, [f"NO RUN: no ci run for the tag {tag} after {int(grace)}s, so no {ver} image exists; check that "
                               f"the tag reached GitHub (`git ls-remote --tags origin {tag}`) and its Actions run"]
        left = timeout - elapsed
        if left <= 0:
            return waits.TIMEOUT, [f"TIMEOUT: {tag}'s ci run is still running after {int(timeout)}s", "run the same wait again"]
        waits.sleep(min(interval, left))


# ---------------- gates: reuse main's green ci run or run the gates locally (spec 186) ----------------

MAX_AGE_DAYS = 7
GATES = ("quality", "test", "security")


def _gh_json(repo: Path, args: list[str]) -> object:
    import ship
    key = " ".join(args[:2])
    ship.GH_ERRORS.pop(key, None)
    out = ship.gh(args, cwd=repo, check=False)
    err = ship.GH_ERRORS.get(key, "")
    if err or not out:
        raise PlatformError((err or "no answer from gh").splitlines()[-1])
    try:
        return json.loads(out)
    except ValueError as e:
        raise PlatformError(f"unreadable answer from gh: {e}") from e


def _decision(reuse: bool, reason: str | None, run: dict | None = None, jobs: list[dict] | None = None,
              line: str | None = None) -> dict:
    return {"reuse": reuse, "line": line or f"gates: run locally ({reason})", "reason": reason, "run": run,
            "jobs": jobs or []}


def gates(repo: Path, sha: str, timeout: float, interval: float = 10.0, now: datetime | None = None) -> tuple[int, dict]:
    """Decide whether `main`'s `ci` run on `sha` stands in for the release gates: (0, reuse), (1, run locally), (2, timeout)."""
    import ship
    import waits
    slug, s7 = ship.service_slug(repo), sha[:7]
    begin = waits.now()
    try:
        while True:
            runs = _gh_json(repo, ["run", "list", "-R", slug, "--workflow", "ci", "--branch", "main", "--commit", sha,
                                   "--event", "push", "--json", "databaseId,status,conclusion,attempt,updatedAt,url"])
            if not isinstance(runs, list) or not runs:
                return 1, _decision(False, f"no ci run on main for {s7}")
            latest = max(runs, key=lambda r: r.get("databaseId") or 0)
            if latest.get("status") == "completed":
                break
            left = timeout - (waits.now() - begin)
            if left <= 0:
                return 2, {"timeout": [f"TIMEOUT: main's ci run on {s7} is still running after {int(timeout)}s",
                                       "run the same call again"]}
            waits.sleep(min(interval, left))
        rid = latest["databaseId"]
        view = _gh_json(repo, ["run", "view", str(rid), "-R", slug, "--json",
                               "databaseId,attempt,conclusion,updatedAt,url,jobs"])
        if not isinstance(view, dict):
            raise PlatformError("unreadable run view")
        finished = view.get("updatedAt") or latest.get("updatedAt") or ""
        info = {"id": rid, "url": view.get("url") or latest.get("url"), "attempt": view.get("attempt"),
                "conclusion": view.get("conclusion"), "finished_at": finished}
        jobs = [{"name": j.get("name", ""), "conclusion": j.get("conclusion")} for j in view.get("jobs") or []]
    except (PlatformError, KeyError, TypeError, ValueError) as e:
        return 1, _decision(False, f"cannot read the ci runs: {e}")

    def local(reason: str) -> tuple[int, dict]:
        return 1, _decision(False, reason, info, jobs)
    if info["conclusion"] != "success":
        return local(f"ci run {rid} {info['conclusion']} on attempt {info['attempt']}")
    try:
        age = (now or datetime.now(timezone.utc)) - datetime.fromisoformat(finished.replace("Z", "+00:00"))
    except ValueError:
        return local(f"cannot read the ci runs: bad finish time {finished!r}")
    if age > timedelta(days=MAX_AGE_DAYS):
        return local(f"ci run {rid} finished {age.days} days ago (more than {MAX_AGE_DAYS})")
    wanted = list(GATES)
    if run(["git", "cat-file", "-e", f"{sha}:Dockerfile"], cwd=repo, check=False).returncode == 0:
        wanted.append("docker")
    used: list[str] = []
    for g in wanted:
        mine = [j for j in jobs if j["name"] == g or j["name"].startswith(g + " ")]
        if not mine:
            return local(f"gate {g} has no job in ci run {rid}")
        for j in mine:
            if j["conclusion"] != "success":
                return local(f"gate job {j['name']} {j['conclusion']} in ci run {rid}")
        used += [j["name"] for j in mine]
    order = [j["name"] for j in jobs if j["name"] in used]
    line = f"gates: reused CI run {info['url']} on {s7} ({', '.join(order)})"
    return 0, _decision(True, None, info, jobs, line)


def shape_route(repo: Path) -> dict:
    """`cplat shape`'s routing (shape, plugin, deployable, library, agents), so the release needs no `cplat shape` call
    first (journey 35); {"error": …} when the shape does not resolve."""
    import shapecmd
    try:
        return shapecmd.route(repo)
    except PlatformError as e:
        return {"error": str(e) + (f" ({e.hint})" if getattr(e, "hint", None) else "")}


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="cplat component release", description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("target", help="the commit to tag (staging's, or main's head without staging) and the version")
    p.add_argument("--repo", default=".")
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("wait", help="wait for main's ci run on the commit to tag (spec 143), or for the pushed tag's run (--tag)")
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--commit")
    g.add_argument("--tag", help="the pushed release tag vX.Y.Z: wait until its release-image (or publish) job passed")
    p.add_argument("--timeout", type=float, default=540.0)
    p.add_argument("--interval", type=float, default=10.0, help=argparse.SUPPRESS)
    p.add_argument("--repo", default=".")
    p = sub.add_parser("gates", help="reuse main's green ci run on the commit as the release gates, or run them locally (spec 186)")
    p.add_argument("--commit", required=True)
    p.add_argument("--timeout", type=float, default=540.0)
    p.add_argument("--interval", type=float, default=10.0, help=argparse.SUPPRESS)
    p.add_argument("--repo", default=".")
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("issues", help="comment on and close the issues a release fixes (spec 158)")
    p.add_argument("--version", required=True)
    p.add_argument("--previous")
    p.add_argument("--repo", default=".")
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("accepted", help="check .trivyignore.yaml, the accepted vulnerabilities, and list them (spec 232)")
    p.add_argument("--commit", help="read the file at this commit (default: the working tree)")
    p.add_argument("--today", help=argparse.SUPPRESS)
    p.add_argument("--repo", default=".")
    p.add_argument("--json", action="store_true")
    ns = ap.parse_args(argv)
    if ns.cmd == "accepted":
        import accepted
        today = datetime.strptime(ns.today, "%Y-%m-%d").date() if ns.today else accepted.today()
        entries, problems = accepted.parse(accepted.at_commit(Path(ns.repo).resolve(), ns.commit), today)
        if ns.json:
            print(json.dumps({"ok": not problems, "accepted": [e.data() for e in entries], "problems": problems}, indent=2))
        else:
            print("\n".join(accepted.lines(entries, problems)))
        return 1 if problems else 0
    if ns.cmd == "issues":
        import milestones_release as mr
        repo, version = Path(ns.repo).resolve(), "v" + ns.version.lstrip("v")
        if not mr.tag_exists(repo, version):
            print(f"ERROR: tag {version} not found")
            return 2
        res = mr.released(repo, version, ns.previous)
        if ns.json:
            print(json.dumps({"version": version, "issues": res.issues, "notes": res.notes, "summary": res.summary}, indent=2))
        else:
            print("\n".join([*res.lines, res.summary]))
        return 0
    if ns.cmd == "gates":
        import waits
        repo = Path(ns.repo).resolve()

        sha = resolve_commit(repo, ns.commit)

        def decide() -> tuple[int, str]:
            code, d = gates(repo, sha, ns.timeout, ns.interval)
            if code == 2:
                print("\n".join(d["timeout"]), flush=True)
            else:
                print(json.dumps(d, indent=2) if ns.json else d["line"], flush=True)
            return code, "timeout" if code == 2 else ("reached" if code == 0 else "red")
        return waits.record(repo, "component release gates", decide)
    if ns.cmd == "wait":
        import waits
        repo = Path(ns.repo).resolve()
        sha = resolve_commit(repo, ns.commit) if ns.commit else ""

        def body() -> tuple[int, str]:
            if ns.tag:
                code, out = tag_wait(repo, "v" + ns.tag.lstrip("v"), ns.timeout, ns.interval)
            else:
                code, out = ci_wait(repo, sha, ns.timeout, ns.interval)
            print("\n".join(out), flush=True)
            return code, waits.RESULTS[code]
        return waits.record(repo, "component release wait", body)
    repo = Path(ns.repo).resolve()
    d = target(repo)
    print(json.dumps({**d, "route": shape_route(repo), "lines": lines(d)}, indent=2) if ns.json else "\n".join(lines(d)))
    return 0 if d["ok"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
