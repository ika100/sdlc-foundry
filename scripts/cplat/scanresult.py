"""The image scan result of a CI run (spec 236, AC-236.2, AC-236.3): Trivy's JSON report, uploaded by the templates as an
`image-scan-*` artifact. The verdict of a scan comes from this data, never from a log; a result that cannot be read raises
`verdict.Unreadable`."""
from __future__ import annotations

import json
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path

import ship
from core import run
from verdict import Unreadable, gh_json

ARTIFACT_PREFIX = "image-scan-"
RELEASE_ARTIFACT = "image-scan-release"
BLOCKING_SEVERITIES = {"HIGH", "CRITICAL"}
JOB_NAME = re.compile(r"^(docker|release-image)\s*\(([^,)\s]*)")


@dataclass
class Finding:
    id: str
    severity: str
    pkg: str
    installed: str
    fixed: str


def blocking(report: dict, accepted: set[str]) -> list[Finding]:
    """Fixable HIGH/CRITICAL findings that are not accepted, one per id, in report order."""
    if not isinstance(report, dict) or "Results" not in report:
        raise Unreadable("the image scan report", "it is not a Trivy report (no Results)")
    found: dict[str, Finding] = {}
    for result in report.get("Results") or []:
        for v in (result or {}).get("Vulnerabilities") or []:
            vid = v.get("VulnerabilityID") or ""
            if (v.get("Severity") not in BLOCKING_SEVERITIES or not v.get("FixedVersion") or not vid
                    or vid in accepted or vid in found):
                continue
            found[vid] = Finding(vid, v["Severity"], v.get("PkgName") or "", v.get("InstalledVersion") or "",
                                 v["FixedVersion"])
    return list(found.values())


def expected_artifact(job_name: str) -> str | None:
    """The artifact an image job uploads, or None for any other job."""
    m = JOB_NAME.match(job_name or "")
    if not m:
        return None
    if m.group(1) == "release-image":
        return RELEASE_ARTIFACT
    return f"{ARTIFACT_PREFIX}{m.group(2)}" if m.group(2) else None


def _download(repo: Path, slug: str, rid: str, name: str) -> dict:
    what = f"the image scan result {name} of run {rid}"
    with tempfile.TemporaryDirectory(prefix="cplat-scan-") as tmp:
        key = "run download"
        ship.GH_ERRORS.pop(key, None)
        ship.gh(["run", "download", rid, "-R", slug, "-n", name, "-D", tmp], cwd=repo, check=False)
        err = ship.GH_ERRORS.get(key, "")
        if err:
            raise Unreadable(what, err)
        files = sorted(Path(tmp).rglob("*.json"))
        if len(files) != 1:
            raise Unreadable(what, f"the artifact holds {len(files)} JSON files, not one")
        try:
            data = json.loads(files[0].read_text())
        except (ValueError, OSError) as exc:
            raise Unreadable(what, f"the file is not JSON ({exc})") from exc
    if not isinstance(data, dict) or "Results" not in data:
        raise Unreadable(what, "the file is not a Trivy report (no Results)")
    return data


def read(repo: Path, slug: str, rid: str, jobs: list[dict]) -> dict[str, dict]:
    """Artifact name -> parsed report, for every image job of `jobs` that ran."""
    names = []
    for job in jobs:
        name = expected_artifact(job.get("name") or "")
        if name and job.get("conclusion") not in (None, "", "skipped") and name not in names:
            names.append(name)
    if not names:
        return {}
    answer = gh_json(["api", f"repos/{slug}/actions/runs/{rid}/artifacts?per_page=100"], cwd=repo,
                     what=f"the artifact list of run {rid}")
    artifacts = answer.get("artifacts") if isinstance(answer, dict) else None
    by_name = {a.get("name"): a for a in artifacts or [] if isinstance(a, dict)}
    out: dict[str, dict] = {}
    for name in names:
        what = f"the image scan result {name} of run {rid}"
        art = by_name.get(name)
        if art is None:
            raise Unreadable(what, "the run has no such artifact")
        if art.get("expired"):
            raise Unreadable(what, "the artifact has expired")
        out[name] = _download(repo, slug, rid, name)
    return out


def predates(repo: Path, sha: str) -> bool:
    """True when the workflow at `sha` has no image scan artifact step (a repo from an older template)."""
    proc = run(["git", "show", f"{sha}:.github/workflows/ci.yml"], cwd=repo, check=False)
    return ARTIFACT_PREFIX not in (proc.stdout or "")
