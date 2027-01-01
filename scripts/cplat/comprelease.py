"""`cplat component release target|wait|gates`: the commit a component release tags (spec 138, #426), the wait for `main`'s
`ci` run on it before the tag (spec 143; refused when its image scan found fixable HIGH/CRITICAL vulnerabilities, #1177),
the wait for the pushed tag's own run (`wait --tag`, #1177: the release is done once its image job passed), and the decision whether that green run stands in for the release gates (`gates`,
spec 186: exit 0 reuse, 1 run them locally, 2 still running).

A release tag never rebuilds: CI gives the `sha-<40>` image of the tagged commit its `X.Y.Z` tags, and prod is refused unless
that digest is the one staging runs (spec 106). So the release tags the commit staging runs; a component without staging (a
library, or a repo not linked to a system repo) tags `main`'s head. The CHANGELOG and the next development version follow in
a PR after the tag (the release agent), never before it.

`target` and `wait` decide only from structured data and answer UNKNOWN (exit 3) with the reason and the re-check command
when a source cannot be read or a job still runs (spec 236, ADR gates-decide-from-structured-data).
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.parse
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

import verdict
import untrusted
import core
from core import PlatformError, run

TARGET_CMD = "cplat component release target"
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


def _one_line(text: str) -> str:
    """The last non-empty line of `text` (a reason fits one line), or "no answer"."""
    found = [ln.strip() for ln in (text or "").splitlines() if ln.strip()]
    return found[-1] if found else "no answer"


def _slug(repo: Path) -> str:
    import ship
    return ship.service_slug(repo)


def shape_of(repo: Path) -> tuple[str, bool]:
    """(shape, deployable) of the repo; tests replace this."""
    import shapecmd
    r = shapecmd.route(repo)
    return r["shape"], bool(r["deployable"])


def staging_pin(repo: Path, apps: list[str], service: str) -> str | None:
    """The image tag the linked system repo pins staging to (sha-<40> for a build of main), or None; tests replace this."""
    import smoke
    return smoke.pinned_image(repo, apps, service, "staging")


def _apps(repo: Path) -> list[str]:
    import ship
    return ship.gitops_apps(repo)   # `target` decides deployable from the shape first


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


def _authored(repo: Path, rng: str) -> list[tuple[str, str]]:
    """`(author e-mail, subject)` of the non-merge commits in `rng`, oldest first."""
    out = _git(repo, "log", "--no-merges", "--reverse", "--format=%ae%x1f%s", rng)
    rows = [ln.split("\x1f", 1) for ln in out.splitlines() if "\x1f" in ln]
    return [(e, t) for e, t in rows if t]


def target(repo: Path) -> dict:
    """The release decision: {"ok": True, "verdict": "ready", ...}, {"ok": False, "verdict": "refused", "reason", "staging",
    "candidate", "next"}, or {"ok": False, "verdict": "unknown", "what", "reason", "recheck"} when a source cannot be read
    (spec 236). Changes nothing but the fetched refs."""
    if run(["git", "remote", "get-url", "origin"], cwd=repo, check=False).returncode == 0:
        fetch = run(["git", "fetch", "-q", "origin", "--tags"], cwd=repo, check=False)
        if fetch.returncode != 0:
            return {"ok": False, **verdict.Unknown(f"origin of {_slug(repo)}", _one_line(fetch.stderr or fetch.stdout),
                                                   TARGET_CMD).data()}
    head = _git(repo, "rev-parse", "--verify", "-q", "origin/main^{commit}", check=False)
    shape, deployable = shape_of(repo)
    service = _service(repo)

    def refuse(reason: str, staging: str | None) -> dict:
        cand = head or "none"
        nxt = (f"promote {cand} to staging in the system repo (/instance:promote {service} --to staging --sha {cand}), "
               "verify it (/instance:verify staging), then run /component:release again.")
        return {"ok": False, "verdict": "refused", "reason": reason, "staging": staging, "candidate": head or None,
                "next": nxt}

    if not head:
        return refuse("no origin/main: fetch the repo's main from GitHub first", None)
    apps = _apps(repo)
    pin: str | None = None
    if not deployable:
        kind = "library" if "library" in shape else shape
        commit, source, why = head, "main", f"a {kind} ({shape}) is not deployed, so it has no staging environment"
    elif not apps:
        commit, source, why = head, "main", "the repo is not linked to a system repo (no .platform-app.yml), so it has no staging"
    else:
        try:
            pin = staging_pin(repo, apps, service)
        except Exception as e:  # noqa: BLE001  (an unreadable pin is UNKNOWN; it never guesses a commit)
            return {"ok": False, **verdict.Unknown(f"the staging pin of {service} in {', '.join(apps)}", _one_line(str(e)),
                                                   TARGET_CMD).data()}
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
    new_rows = [r for r in _authored(repo, rng) if not FOLLOW_UP.match(r[1])]
    new = [r[1] for r in new_rows]
    if not new:
        return refuse(f"nothing new since {previous or 'the start'} but release follow-up commits",
                      commit if source == "staging" else None)
    import releases
    version = "v" + releases.next_version(previous, new).lstrip("v") if previous else "v0.1.0"   # the templates declare 0.1.0
    after_rows = _authored(repo, f"{commit}..origin/main")
    after = [r[1] for r in after_rows]
    return {"ok": True, "verdict": "ready", "commit": commit, "source": source, "why": why, "version": version,
            "previous": previous, "subjects": new, "main": head, "after": after, "staging": pin, "shape": shape,
            "subject_authors": [r[0] for r in new_rows], "after_authors": [r[0] for r in after_rows],
            "version_file": next_dev(version, shape, repo)}


def present(d: dict, repo: Path | None = None) -> dict:
    """`d` with `subjects` and `after` cut to the session's own commits; the others' subjects go into `outside_commits`, one
    fence of kind `commit messages` (None when there are none). A decision without commits is returned as it is."""
    if "subject_authors" not in d:
        return d
    me = untrusted.session_email(repo or Path.cwd())

    def split(texts: list[str], authors: list[str], prefix: str) -> tuple[list[str], list[str]]:
        own: list[str] = []
        outside: list[str] = []
        for text, email in zip(texts, authors, strict=True):
            if me and email.casefold() == me.casefold():
                own.append(text)
            else:
                outside.append(prefix + text)
        return own, outside

    own_s, out_s = split(d["subjects"], d["subject_authors"], "")
    own_a, out_a = split(d["after"], d["after_authors"], "after the tag: ")
    outside = [*out_s, *out_a]
    return {**d, "subjects": own_s, "after": own_a,
            "outside_commits": untrusted.fence("\n".join(outside), kind="commit messages") if outside else None}


def lines(d: dict, repo: Path | None = None) -> list[str]:
    if d.get("verdict") == "unknown":
        return verdict.Unknown(d["what"], d["reason"], d["recheck"]).lines()
    if not d["ok"]:
        return [f"REFUSED: {d['reason']}", f"Staging commit: {d['staging'] or 'none'}",
                f"Candidate commit: {d['candidate'] or 'none'} (main's head)", f"Next: {d['next']}"]
    n = len(d["subjects"])
    k = len(d["after"])
    d = present(d, repo)
    out = [f"Release: {d['version']} (previous {d['previous'] or 'none: the first release'}, {n} commit{'s' if n != 1 else ''})"]
    if d["source"] == "staging":
        out.append(f"Tag: {d['commit']} — {d['why'].replace('its image', 'its image ' + d['version'].lstrip('v'), 1)}")
    else:
        out.append(f"Tag: {d['commit']} — main's head: {d['why']}; tagged after main's ci run on it passed")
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
    if d.get("outside_commits"):
        out += ["Commits by other authors:", *d["outside_commits"].splitlines()]
    return out


# ---------------- wait: main's ci run on the commit to tag (spec 143) ----------------

NO_RUN_GRACE = 120.0
FULL_SHA = re.compile(r"^[0-9a-f]{40}$")
SHORT_SHA = re.compile(r"^[0-9a-f]{4,39}$")
RED_CONCLUSIONS = {"failure", "cancelled", "timed_out", "startup_failure"}
RUNNING = {"queued", "in_progress", "waiting", "pending", "requested"}
RUN_FIELDS = "databaseId,status,conclusion,url"
PUBLISH_JOB = re.compile(r"^docker \(publish\b")
REUSED_PUBLISH_JOB = re.compile(r"^publish-reused\b")
SCAN_NEXT = ("rebuild on a patched base image (bump the Dockerfile's base image, merge, let staging run the new build), or "
             "wait for the upstream fix and rebuild, or, after a review shows the finding does not affect this app, accept it "
             "in .trivyignore.yaml (id, statement, expired_at at most 30 days ahead; spec 232), merge and let staging run that "
             "build; then run /component:release again")


@dataclass
class Outcome:
    """What a wait decided: its exit code, the verdict word, the lines, and the run and findings it is about."""
    code: int
    kind: str                                   # green | red | no_run | no_commit | unknown
    lines: list[str]
    run: dict | None = None
    findings: list[str] = field(default_factory=list)
    unknown: verdict.Unknown | None = None


def _unknown(u: verdict.Unknown, run_info: dict | None = None) -> Outcome:
    import waits
    return Outcome(waits.UNKNOWN, "unknown", u.lines(), run_info, unknown=u)


def _read(call: Callable[[], object], interval: float) -> object:
    """`call()` tried `verdict.SOURCE_TRIES` times in a row, `interval` apart; the last `Unreadable` after that."""
    import waits
    last: verdict.Unreadable | None = None
    for attempt in range(verdict.SOURCE_TRIES):
        if attempt:
            waits.sleep(interval)
        try:
            return call()
        except verdict.Unreadable as e:
            last = e
    assert last is not None
    raise last


def resolve_commit(repo: Path, ref: str) -> str:
    """The full 40-character SHA of `ref` (a full or short SHA, a branch or a tag): GitHub matches `gh run list --commit` only
    on the full SHA, so a short one found no run (#1243). Resolved in the clone first (`<ref>^{commit}`, then `origin/<ref>`),
    then by GitHub. `verdict.NotFound` for a ref nobody knows, `verdict.Unreadable` when GitHub could not be asked."""
    import ship
    given = ref.strip()
    if FULL_SHA.match(given.lower()):
        return given.lower()
    if not given:
        raise verdict.NotFound("no commit given")
    for cand in (given, f"origin/{given}"):
        r = run(["git", "rev-parse", "--verify", "--quiet", "--end-of-options", f"{cand}^{{commit}}"], cwd=repo, check=False)
        full = (r.stdout or "").strip()
        if r.returncode == 0 and FULL_SHA.match(full):
            return full
    if SHORT_SHA.match(given.lower()) and len([ln for ln in _git(repo, "rev-parse", "--disambiguate=" + given.lower(),
                                                                 check=False).splitlines() if ln]) > 1:
        raise PlatformError(f"--commit {given} is ambiguous: several commits start with it",
                            "pass more characters or the full SHA (git rev-parse <ref>)")
    slug = ship.service_slug(repo)
    args = ["api", f"repos/{slug}/commits/{urllib.parse.quote(given, safe='')}", "--jq", ".sha"]
    key = " ".join(args[:2])
    ship.GH_ERRORS.pop(key, None)
    found = (ship.gh(args, cwd=repo, check=False) or "").strip()
    err = ship.GH_ERRORS.get(key, "")
    if err and verdict.NOT_FOUND.search(err):
        raise verdict.NotFound(f"{given} is not a commit known here or on {slug}")
    if err:
        raise verdict.Unreadable(f"the commit {given} in {slug}", err)
    if FULL_SHA.match(found):
        return found
    raise verdict.NotFound(f"{given} is not a commit known here or on {slug}")


def _run_info(r: dict, slug: str, repo: Path | None = None) -> dict:
    rid = r.get("databaseId")
    return {"id": rid, "url": r.get("url") or f"{core.web_url(slug, repo)}/actions/runs/{rid}"}   # the host of origin (#1338)


def _running_job(jobs: list[dict]) -> dict | None:
    return next((j for j in jobs if j.get("status") in RUNNING), None)


def _jobs(repo: Path, slug: str, rid: str, interval: float) -> dict:
    """`gh run view <rid> --json jobs,url` (`verdict.Unreadable` after its tries)."""
    what = f"the jobs of ci run {rid}"
    view = _read(lambda: verdict.gh_json(["run", "view", rid, "-R", slug, "--json", "jobs,url"], cwd=repo, what=what), interval)
    if not isinstance(view, dict):
        raise verdict.Unreadable(what, "the answer is not an object")
    return view


def _unfinished(repo: Path, slug: str, r: dict | None, timeout: float, what: str, recheck: str, sha: str) -> Outcome:
    """UNKNOWN at the time limit: the run, or a job of it, is still going (never ready, never published)."""
    if r is None:
        return _unknown(verdict.Unknown(f"the ci run of {sha} in {slug}", f"no run listed yet after {int(timeout)}s", recheck))
    info = _run_info(r, slug, repo)
    url = info["url"]
    job = None
    try:
        view = verdict.gh_json(["run", "view", str(info["id"]), "-R", slug, "--json", "jobs,url"], cwd=repo,
                               what=f"the jobs of ci run {info['id']}")
        job = _running_job((view.get("jobs") or []) if isinstance(view, dict) else [])
        url = (view.get("url") if isinstance(view, dict) else None) or url
    except PlatformError:
        job = None
    info["url"] = url
    reason = (f"job {job.get('name')} still {job.get('status')} after {int(timeout)}s ({url})" if job
              else f"run still {r.get('status')} after {int(timeout)}s ({url})")
    return _unknown(verdict.Unknown(what, reason, recheck), info)


def _scan_unknown(repo: Path, slug: str, rid: str, sha: str, jobs: list[dict], e: verdict.Unreadable, recheck: str) -> Outcome:
    """UNKNOWN for an image scan result that cannot be read: names the run and the result, re-runs the scan job."""
    import scanresult
    ran = [j for j in _scanned_jobs(jobs) if scanresult.expected_artifact(j.get("name") or "")
           and j.get("conclusion") not in (None, "", "skipped")]
    prefix = "the image scan result "
    if e.what.startswith(prefix):
        what, reason = e.what, e.reason
        name = e.what[len(prefix):].split(" of run ", 1)[0]
        job = next((j for j in ran if scanresult.expected_artifact(j["name"]) == name), None)
    else:
        job = ran[0] if ran else None
        name = scanresult.expected_artifact(job["name"]) if job else None
        what, reason = f"{prefix}{name or ''}{' ' if name else ''}of run {rid}", f"{e.what}: {e.reason}"
    if scanresult.predates(repo, sha):
        reason += (f"; the repo's ci.yml at {sha[:7]} predates the uploaded scan result: run /platform:update, merge, and let "
                   "staging run that build")
    rerun = f"gh run rerun {rid} --job {job['databaseId']} -R {slug}" if job and job.get("databaseId") else \
        f"gh run rerun {rid} -R {slug}"
    return _unknown(verdict.Unknown(what, reason, f"{rerun}, then {recheck}"), {"id": int(rid), "url": f"{core.web_url(slug, repo)}/actions/runs/{rid}"})


def _scanned_jobs(jobs: list[dict]) -> list[dict]:
    """The jobs that scan an image: the template's `docker (publish multi-arch manifest)` job scans nothing (it matches
    `scanresult.expected_artifact` by its name only)."""
    return [j for j in jobs if not PUBLISH_JOB.match(j.get("name") or "")]


def _blocking(reports: dict[str, dict], accepted_ids: set[str]) -> list[str]:
    import scanresult
    ids: list[str] = []
    for report in reports.values():
        ids += [f.id for f in scanresult.blocking(report, accepted_ids) if f.id not in ids]
    return ids


def ci_wait(repo: Path, sha: str, timeout: float, interval: float = 10.0, grace: float = NO_RUN_GRACE) -> Outcome:
    """Wait for `main`'s `ci` push run on `sha` (the full SHA): GREEN 0, RED 1 (with the failed log), NO RUN 1 after `grace`,
    UNKNOWN 3 when a source cannot be read or a job still runs at `timeout`."""
    import ship
    import waits
    slug, s7 = ship.service_slug(repo), sha[:7]
    recheck = f"cplat component release wait --commit {sha}"
    begin, last, known = waits.now(), None, False
    while True:
        what = f"main's ci runs of {sha} in {slug}"
        try:
            rs = _read(lambda: verdict.gh_json(["run", "list", "-R", slug, "--workflow", "ci", "--branch", "main", "--commit",
                                                sha, "--event", "push", "--json", RUN_FIELDS], cwd=repo, what=what), interval)
        except verdict.NotFound:
            rs = []
        except verdict.Unreadable as e:
            return _unknown(verdict.Unknown(e.what, e.reason, recheck))
        if not isinstance(rs, list):
            return _unknown(verdict.Unknown(what, "the answer is not a list", recheck))
        elapsed = waits.now() - begin
        latest = max(rs, key=lambda r: r.get("databaseId") or 0) if rs else None
        if rs:
            seen = ", ".join(f"run {r.get('databaseId')}: {r.get('conclusion') or r.get('status')}" for r in rs)
            if seen != last:
                print(f"{waits.clock()} {seen}", file=sys.stderr, flush=True)
                last = seen
            failed = [r for r in rs if r.get("conclusion") in RED_CONCLUSIONS]
            if failed:
                rid = str(failed[0].get("databaseId"))
                return Outcome(waits.RED, "red", [f"RED: main's ci run {rid} on {sha} {failed[0]['conclusion']}; do not tag",
                                                  *ship.run_logs(repo, [(slug, rid)])], _run_info(failed[0], slug, repo))
            if all(r.get("status") == "completed" for r in rs):
                done = _ci_done(repo, slug, sha, latest or {}, interval, recheck)
                if done is not None:
                    return done
        elif not known:                           # #614: a commit of another repo has no run here either
            args = ["api", f"repos/{slug}/commits/{sha}", "--jq", ".sha"]
            found = ship.gh(args, cwd=repo, check=False) or ""
            if not found.strip().startswith(s7) and re.search(r"No commit found|HTTP 404|HTTP 422",
                                                              ship.GH_ERRORS.get(" ".join(args[:2]), "")):
                return Outcome(waits.RED, "no_commit", [f"NO COMMIT: {s7} is not a commit of {slug}; run this in the repo that "
                                                        "has it (`--repo <clone>`); do not tag"])
            known = found.strip().startswith(s7)       # a network error asks again on the next poll
        if not rs and elapsed >= grace:
            return Outcome(waits.RED, "no_run", [f"NO RUN: no ci run on main for {s7} after {int(grace)}s (a commit that "
                                                 "changes only Markdown builds no image); do not tag"])
        left = timeout - elapsed
        if left <= 0:
            return _unfinished(repo, slug, latest, timeout, f"main's ci run {(latest or {}).get('databaseId')} on {sha}",
                               recheck, sha)
        waits.sleep(min(interval, left))


def _ci_done(repo: Path, slug: str, sha: str, r: dict, interval: float, recheck: str) -> Outcome | None:
    """The verdict for main's finished run `r`, or None while one of its jobs is still queued or running. GREEN unless its
    `.trivyignore.yaml` is refused or its image scan result holds fixable HIGH/CRITICAL findings that are not accepted."""
    import accepted
    import scanresult
    import waits
    rid = str(r.get("databaseId"))
    try:
        view = _jobs(repo, slug, rid, interval)
    except verdict.Unreadable as e:
        return _unknown(verdict.Unknown(e.what, e.reason, recheck))
    jobs = [j for j in view.get("jobs") or [] if isinstance(j, dict)]
    if _running_job(jobs):
        return None
    info = _run_info({**r, "url": view.get("url") or r.get("url")}, slug, repo)
    entries, problems = accepted.parse(accepted.at_commit(repo, sha), accepted.today())
    if problems:                       # spec 232: the tag's release-image job checks the same file and would fail
        return Outcome(waits.RED, "red", [f"RED: {accepted.FILE} on {sha[:7]} has entries the tag's release-image job refuses, "
                                          "so do not tag:", *[f"  {p}" for p in problems],
                                          f"Next: fix the finding or renew the review in {accepted.FILE} on main, let staging "
                                          "run that build, then run /component:release again. No tag is pushed."], info)
    tail = [accepted.summary(entries)] if entries else []
    try:
        ids = _blocking(scanresult.read(repo, slug, rid, _scanned_jobs(jobs)), {e.id for e in entries})
    except verdict.Unreadable as e:
        return _scan_unknown(repo, slug, rid, sha, jobs, e, recheck)
    if ids:
        return Outcome(waits.RED, "red", [f"RED: main's ci run {rid} on {sha} passed, but its image scan found fixable "
                                          f"HIGH/CRITICAL vulnerabilities: {', '.join(ids)}; the tag's release-image job runs "
                                          "the same scan with exit-code 1 and would fail, so do not tag",
                                          f"Next: {SCAN_NEXT}. No tag is pushed."], info, ids)
    return Outcome(waits.REACHED, "green", [f"GREEN: main's ci run {rid} on {sha} passed; its image can be tagged", *tail], info)


# ---------------- wait --tag: the tag's ci run, which gives the image its X.Y.Z tags (#1177) ----------------

RELEASE_JOB = re.compile(r"^(release-image|publish)\b")
# #1365: GitHub refuses artifact attestations for user-owned private repositories; a rerun fails the same way
NO_ATTEST = re.compile(r"attestation: Feature not available\b", re.I)


def tag_wait(repo: Path, tag: str, sha: str, timeout: float, interval: float = 10.0,
             grace: float = NO_RUN_GRACE) -> Outcome:
    """Wait for the `ci` run of the pushed tag `tag` (on commit `sha`): GREEN 0 once it passed and its release-image or publish
    job succeeded (the X.Y.Z artifact exists), RED 1 when it failed, never started or has no such job, UNKNOWN 3 when a
    source cannot be read or a job still runs at `timeout`."""
    import ship
    import waits
    slug, ver = ship.service_slug(repo), tag.lstrip("v")
    recheck = f"cplat component release wait --tag {tag}"
    begin, last = waits.now(), None
    while True:
        what = f"{tag}'s ci runs of {sha} in {slug}"
        try:
            rs = _read(lambda: verdict.gh_json(["run", "list", "-R", slug, "--workflow", "ci", "--branch", tag, "--commit", sha,
                                                "--event", "push", "--json", RUN_FIELDS], cwd=repo, what=what), interval)
        except verdict.NotFound:
            rs = []
        except verdict.Unreadable as e:
            return _unknown(verdict.Unknown(e.what, e.reason, recheck))
        if not isinstance(rs, list):
            return _unknown(verdict.Unknown(what, "the answer is not a list", recheck))
        elapsed = waits.now() - begin
        r = max(rs, key=lambda x: x.get("databaseId") or 0) if rs else None
        if r is not None:
            state = r.get("conclusion") or r.get("status")
            if state != last:
                print(f"{waits.clock()} {tag}: run {r.get('databaseId')}: {state}", file=sys.stderr, flush=True)
                last = state
            if r.get("status") == "completed":
                done = _tag_done(repo, slug, tag, sha, r, interval, recheck)
                if done is not None:
                    return done
        if r is None and elapsed >= grace:
            return Outcome(waits.RED, "no_run", [f"NO RUN: no ci run for the tag {tag} after {int(grace)}s, so no {ver} image "
                                                 f"exists; check that the tag reached GitHub (`git ls-remote --tags origin "
                                                 f"{tag}`) and its Actions run"])
        left = timeout - elapsed
        if left <= 0:
            return _unfinished(repo, slug, r, timeout, f"{tag}'s ci run {(r or {}).get('databaseId')}", recheck, sha)
        waits.sleep(min(interval, left))


def _tag_done(repo: Path, slug: str, tag: str, sha: str, r: dict, interval: float, recheck: str) -> Outcome | None:
    """The verdict for the tag's finished run `r`, or None while one of its jobs is still queued or running."""
    import accepted
    import scanresult
    import ship
    import waits
    ver, rid = tag.lstrip("v"), str(r.get("databaseId"))
    try:
        view = _jobs(repo, slug, rid, interval)
    except verdict.Unreadable as e:
        return _unknown(verdict.Unknown(e.what, e.reason, recheck))
    jobs = [j for j in view.get("jobs") or [] if isinstance(j, dict)]
    if _running_job(jobs):
        return None
    info = _run_info({**r, "url": view.get("url") or r.get("url")}, slug, repo)
    release = [j for j in jobs if RELEASE_JOB.match(j.get("name") or "")]
    names = ", ".join(f"{j.get('name')}: {j.get('conclusion')}" for j in release) or "no release-image or publish job"
    if r.get("conclusion") == "success" and any(j.get("conclusion") == "success" for j in release):
        return Outcome(waits.REACHED, "green", [f"GREEN: {tag}'s ci run {rid} passed ({names}); the {ver} image (or package) is "
                                                "published, so the release is ready for prod promotion"], info)
    if r.get("conclusion") == "success":
        return Outcome(waits.RED, "red", [f"RED: {tag}'s ci run {rid} passed, but its release job did not succeed ({names}); no "
                                          f"{ver} image exists, so the release is not done and not ready for prod",
                                          f"Next: read the run {info['url']}; fix it on main and run /component:release again "
                                          f"(the tag {tag} stays without an image)"], info)
    outl = [f"RED: {tag}'s ci run {rid} {r.get('conclusion')} ({names}); no {ver} image exists, so the release is not done "
            "and not ready for prod"]
    ids: list[str] = []
    try:
        entries, _ = accepted.parse(accepted.at_commit(repo, sha), accepted.today())
        ids = _blocking(scanresult.read(repo, slug, rid, _scanned_jobs(jobs)), {e.id for e in entries})
        if ids:
            outl.append(f"Cause: the image scan found fixable HIGH/CRITICAL vulnerabilities: {', '.join(ids)}")
    except verdict.Unreadable as e:
        outl.append(f"Cause: the scan result could not be read ({e.reason})")
    logs = ship.run_logs(repo, [(slug, rid)])
    if ids:
        nxt = f"Next: {SCAN_NEXT}, which releases the next version; the tag {tag} stays without an image"
    elif any(NO_ATTEST.search(ln) for ln in logs):
        outl.append("Cause: GitHub refuses the build provenance attestation (feature not available for this repository); "
                    "not transient: a rerun fails the same way")
        nxt = ("Next: the package may be published already (see the publish step above); run /platform:update, whose "
               "publish job skips the attestation on user-owned private repositories (#1365), merge it and run "
               "/component:release again")
    else:
        nxt = (f"Next: read the log above; a transient failure: `gh run rerun {rid} --failed -R {slug}`, then this "
               f"wait again; otherwise fix it on main and run /component:release again (the tag {tag} stays "
               "without an image)")
    return Outcome(waits.RED, "red", [*outl, *logs, nxt], info, ids)


def wait(repo: Path, commit: str | None, tag: str | None, timeout: float, interval: float = 10.0) -> tuple[Outcome, str | None, str | None]:
    """`release wait`: (outcome, the full SHA it read the runs by or None, the header line or None)."""
    import waits
    ref = commit if commit else str(tag)
    recheck = f"cplat component release wait --commit {ref}" if commit else f"cplat component release wait --tag {ref}"
    try:
        sha = resolve_commit(repo, ref)
    except verdict.NotFound as e:
        return Outcome(waits.RED, "no_commit", [f"NO COMMIT: {e}; run this in the repo that has it (`--repo <clone>`) or "
                                                "fetch (git fetch origin) and pass the full SHA (git rev-parse <ref>); "
                                                "do not tag"]), None, None
    except verdict.Unreadable as e:
        return _unknown(verdict.Unknown(e.what, e.reason, recheck)), None, None
    if commit:
        return ci_wait(repo, sha, timeout, interval), sha, f"Commit: {sha}"
    o = tag_wait(repo, str(tag), sha, timeout, interval)
    outcome = {"green": "done", "red": "failed", "no_run": "failed"}.get(o.kind)
    if outcome:                                   # spec 282: UNKNOWN and --commit write nothing
        import events
        events.emit("release-finished", repo=_slug(repo), ref=str(tag), outcome=outcome)
    return o, sha, f"Tag: {tag}"


def wait_data(o: Outcome, sha: str | None, tag: str | None) -> dict:
    """The `--json` document of a wait."""
    u = o.unknown
    return {"verdict": o.kind, "commit": sha, "tag": tag, "run": o.run, "lines": o.lines,
            "reason": u.reason if u else None, "recheck": u.recheck if u else None, "what": u.what if u else None,
            "findings": o.findings}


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
    if any(REUSED_PUBLISH_JOB.match(j["name"]) and j["conclusion"] == "success" for j in jobs):
        # spec 255 (AC-255.13): on the reused path publish-reused published the image, and docker-publish is skipped
        jobs = [j for j in jobs if not (PUBLISH_JOB.match(j["name"]) and j["conclusion"] == "skipped")]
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
    g.add_argument("--commit", help="the commit to tag: a full or short SHA, a branch or a tag (read by its full SHA)")
    g.add_argument("--tag", help="the pushed release tag vX.Y.Z: wait until its release-image (or publish) job passed")
    p.add_argument("--timeout", type=float, default=540.0)
    p.add_argument("--interval", type=float, default=10.0, help=argparse.SUPPRESS)
    p.add_argument("--repo", default=".")
    p.add_argument("--json", action="store_true")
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
        tag = "v" + ns.tag.lstrip("v") if ns.tag else None

        def body() -> tuple[int, str]:
            o, sha, header = wait(repo, ns.commit, tag, ns.timeout, ns.interval)
            if ns.json:
                print(json.dumps(wait_data(o, sha, tag), indent=2), flush=True)
            else:
                print("\n".join([*([header] if header else []), *o.lines]), flush=True)
            return o.code, waits.RESULTS[o.code]
        return waits.record(repo, "component release wait", body)
    repo = Path(ns.repo).resolve()
    d = target(repo)
    if ns.json:
        print(json.dumps({**present(d, repo), "route": shape_route(repo), "lines": lines(d, repo)}, indent=2))
    else:
        print("\n".join(lines(d, repo)))
    return verdict.UNKNOWN_EXIT if d.get("verdict") == "unknown" else (0 if d["ok"] else 1)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
