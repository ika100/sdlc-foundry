# Design — 236 Gates answer from structured data and say UNKNOWN instead of guessing

## Decisions

- One small module, `verdict.py`, holds the UNKNOWN verdict for all four gates: the exit code, the two lines, the JSON fields, and the "read that failed" exception. Each gate turns an `Unreadable` into its own UNKNOWN, so the wording and the exit code stay the same everywhere (AC-236.1, AC-236.5, AC-236.6). ADR: created in t8 with `cplat adr add gates-decide-from-structured-data` (AC-236.8).
- UNKNOWN exits 3 (A1). `release wait` that reaches its time limit while a job still runs now answers UNKNOWN (exit 3), not TIMEOUT (exit 2) (AC-236.4). `release wait` no longer exits 2. `release gates` keeps its codes because it is not one of the four gates.
- A read "fails" when it still fails after its retries: `core.run` already retries network errors for up to `NETWORK_RETRY_MAX_WAIT`, and a polling wait also allows `SOURCE_TRIES` = 3 failed polls in a row. A 404 or 422 "no commit" answer counts as a read that worked and found nothing (`verdict.NotFound`), never as UNKNOWN (A4).
- The scan verdict comes only from Trivy's JSON report, uploaded as an artifact (A2). The log-table reader of #1242 (`scan_findings`, `LOG_PREFIX`, the `fixtures/trivy/*-run-log.txt` samples) is removed and has no fallback: a run without a readable report is UNKNOWN (A3).
- The template's scan step writes `--format json` to a file and uploads it with `if: always()`, so a failed release-image scan still leaves its report. A step after it prints one line per finding with `jq`, so a person reading the log still sees the findings.
- A repo whose `.github/workflows/ci.yml` at the commit has no `image-scan-` upload predates this change. Its UNKNOWN reason names `/platform:update` (AC-236.3).
- Evidence: "no run store configured" is also UNKNOWN now (reason `no run store configured: set CPLAT_RUNS_REPO`), because no data was read, and AC-236.5 allows a WARNING only from data that was read. A store that was read and holds no record still gives AC-093.12's WARNING (A4).
- `cplat next`: a main head with no CI run that is younger than `comprelease.NO_RUN_GRACE` (120 s) counts as `deploying`. Without this, the gap before GitHub creates the run would mark Dev done (AC-236.6). An older head with no run is still a docs-only commit (#1236).
- Captured samples (AC-236.7) all come from one capture session against a private scratch repo rendered from the current `service-python` template. Every sample names the platform version and the sha256 of `templates/service-python/.github/workflows/ci.yml` (A6). Run-store records are written by cplat, not by a workflow. They are captured in the same session, from the configured run store, and carry the same hash, so one recapture refreshes everything.

## Modules

| Module | Responsibility | New / changed |
|---|---|---|
| `scripts/cplat/verdict.py` | `Unreadable`, `NotFound`, `Unknown`, `UNKNOWN_EXIT`, `gh_json` read helper | new (t2) |
| `scripts/cplat/waits.py` | `UNKNOWN = 3`, `RESULTS[3] = "unknown"` | changed (t2) |
| `scripts/cplat/scanresult.py` | finds a run's scan artifacts, downloads and parses Trivy JSON, finds blocking findings, detects a pre-change template | new (t3) |
| `scripts/cplat/comprelease.py` | `target`, `resolve_commit`, `ci_wait`, `tag_wait`, `wait --json`; log scan reader removed | changed (t4) |
| `scripts/cplat/evidence.py`, `promote.py` | `Evidence.unknown`, UNKNOWN lines, WARNING only from data that was read | changed (t5) |
| `scripts/cplat/nextbuild.py`, `staging.py` | dev state `unknown`, `unavailable` entry, strict tag resolution | changed (t6) |
| `templates/{service-python,service-go,service-java,service-typescript,service-dotnet,web-nextjs}/.github/workflows/ci.yml` | scan writes JSON and uploads `image-scan-*` | changed (t1) |
| `scripts/gate-samples.py`, `tests/cplat/gate_samples.py`, `tests/cplat/fixtures/gates/` | capture tool, sample loader with freshness check, samples and manifest | new (t9) |
| `plugins/component/commands/release.md`, `plugins/instance/commands/promote.md` | read `UNKNOWN:` and `Re-check:` | changed (t7) |

## Contract

### verdict.py (t2)

```python
UNKNOWN_EXIT = 3
SOURCE_TRIES = 3

class Unreadable(PlatformError):          # a read that failed after its retries
    what: str                             # "main's ci runs of <sha40> in <slug>"
    reason: str                           # one line: the last stderr line, or "timed out", "HTTP 502", …
    def __init__(self, what: str, reason: str): ...

class NotFound(PlatformError): ...        # the read worked and the thing does not exist (HTTP 404, "No commit found", 422)

@dataclass(frozen=True)
class Unknown:
    what: str
    reason: str
    recheck: str                          # one command, runnable as written
    def lines(self) -> list[str]          # [f"UNKNOWN: {what}: {reason}", f"Re-check: {recheck}"]
    def data(self) -> dict                # {"verdict": "unknown", "what", "reason", "recheck"}

def gh_json(args: list[str], *, cwd: Path, what: str) -> object
    # ship.gh(check=False) + ship.GH_ERRORS: NotFound on 404/422-no-commit, Unreadable on any other error,
    # an empty answer, or an answer that is not JSON
```

`reason` is always one line with no newline. `what` names the source and the object (run id, commit, file, repo).

### Template scan steps (t1)

These six templates change: service-python, service-go, service-java, service-typescript, service-dotnet, web-nextjs.

- Job `docker`, step "Scan the image for fixable HIGH/CRITICAL vulnerabilities": add `format: json` and `output: image-scan-${{ matrix.arch }}.json`. Keep `severity`, `ignore-unfixed`, `trivyignores`, `exit-code` and `if` as they are. Then add:
  - "Show the scan findings" (`if: always() && env.PUBLISH == 'true'`): `jq -r '.Results[]?.Vulnerabilities[]? | "\(.Severity) \(.VulnerabilityID) \(.PkgName) \(.InstalledVersion) -> \(.FixedVersion // "no fix")"' image-scan-<arch>.json || true`
  - `actions/upload-artifact` (same pin as the SBOM upload) with `if: always() && env.PUBLISH == 'true'`, `name: image-scan-${{ matrix.arch }}`, `path: image-scan-${{ matrix.arch }}.json`, `if-no-files-found: ignore`. Retention is GitHub's default, so no `retention-days`.
- Job `release-image`, the same scan step: add `format: json` and `output: image-scan-release.json`, and the same two steps with `if: always()`, artifact `image-scan-release`.
- service-python keeps its `${{ '{{' }} … {{ '}}' }}` escapes.

### scanresult.py (t3)

```python
ARTIFACT_PREFIX = "image-scan-"
RELEASE_ARTIFACT = "image-scan-release"

@dataclass
class Finding: id: str; severity: str; pkg: str; installed: str; fixed: str

def blocking(report: dict, accepted: set[str]) -> list[Finding]
    # every Results[].Vulnerabilities[] entry with Severity in {"HIGH","CRITICAL"}, a non-empty FixedVersion,
    # and VulnerabilityID not in `accepted`; one Finding per id, in report order.
    # Results or Vulnerabilities that are null or missing give no findings. A report that is not a dict with a
    # "Results" key raises Unreadable.

def expected_artifact(job_name: str) -> str | None
    # "docker (amd64, ubuntu-latest)" → "image-scan-amd64" (the first word inside the parentheses);
    # "release-image (…)" → "image-scan-release"; any other job → None

def read(repo: Path, slug: str, rid: str, jobs: list[dict]) -> dict[str, dict]
    # artifact name → parsed report, one per image job of `jobs` that ran (conclusion not None/""/"skipped").
    # Lists artifacts with `gh api repos/{slug}/actions/runs/{rid}/artifacts`, downloads with
    # `gh run download {rid} -R {slug} -n {name} -D <tmp>`, and reads the one JSON file in it.
    # Raises Unreadable(what=f"the image scan result {name} of run {rid}", reason) for a missing artifact,
    # `expired: true`, a failed list or download, or JSON that cannot be read.

def predates(repo: Path, sha: str) -> bool
    # True when `git show {sha}:.github/workflows/ci.yml` has no "image-scan-" (local git, no network)
```

### `cplat component release target` (t4)

| Case | Text (first line) | Exit | `--json` `verdict` |
|---|---|---|---|
| ready | `Release: …` (unchanged) | 0 | `"ready"` |
| refused (read data says no) | `REFUSED: …` (unchanged) | 1 | `"refused"` |
| a source could not be read | `UNKNOWN: <what>: <reason>` then `Re-check: cplat component release target` | 3 | `"unknown"` |

UNKNOWN sources: `git fetch origin --tags` failed (what `origin of <slug>`), and the staging pin could not be read (what `the staging pin of <service> in <apps>`; this used to be a REFUSED). The `--json` output for unknown is `{"ok": false, "verdict": "unknown", "what", "reason", "recheck", "lines", "route"}`, with no `commit` and no `version`. In the other two cases, `--json` is the existing document plus `verdict`.

### `cplat component release wait` (t4)

The `--commit` argument takes a full SHA, a short SHA, a branch or a tag. `resolve_commit` resolves it to the 40-character SHA in the clone (`<ref>^{commit}`, then `origin/<ref>^{commit}`) and then through `repos/{slug}/commits/{ref}`. A ref nobody knows → refusal, exit 1 (unchanged). A failed GitHub read → UNKNOWN (what `the commit <ref> in <slug>`).

Text output: the first line is `Commit: <sha40>` (`--commit`) or `Tag: <vX.Y.Z>` (`--tag`). Then the verdict lines. Runs are always listed with `--commit <sha40>`.

| Verdict | First verdict line | Exit | `verdict` |
|---|---|---|---|
| green | `GREEN: main's ci run <rid> on <sha40> passed; its image can be tagged` / `GREEN: <tag>'s ci run <rid> passed (<release job>: success); the X.Y.Z image (or package) is published, so the release is ready for prod promotion` | 0 | `"green"` |
| red | `RED: …` (failed run, blocking scan findings, refused `.trivyignore.yaml`, tag run failed, or a tag run whose release-image/publish job is absent or skipped) | 1 | `"red"` |
| no run | `NO RUN: …` (list reads worked and found no run for `grace`) | 1 | `"no_run"` |
| no commit | `NO COMMIT: …` | 1 | `"no_commit"` |
| unknown | `UNKNOWN: <what>: <reason>` + `Re-check: <command>` | 3 | `"unknown"` |

UNKNOWN cases and their re-check:

| Case | what | Re-check |
|---|---|---|
| run list failed `SOURCE_TRIES` polls in a row | `main's ci runs of <sha40> in <slug>` (`<tag>'s ci runs` with `--tag`) | the same wait command |
| time limit reached, a job still queued or in progress | `main's ci run <rid> on <sha40>` | the same wait command |
| run view (jobs) not readable | `the jobs of ci run <rid>` | the same wait command |
| scan result missing, expired or not readable | `the image scan result <artifact> of run <rid>` | `gh run rerun <rid> --job <job-id> -R <slug>, then cplat component release wait --commit <sha40>` |

For the time-limit case, the reason is `job <name> still <queued|in_progress> after <n>s (<run url>)`. If the jobs cannot be read, it is `run still <status> after <n>s (<run url>)`. For a template that predates the change, the scan reason ends with `; the repo's ci.yml at <sha7> predates the uploaded scan result: run /platform:update, merge, and let staging run that build`.

Scan decision in `ci_wait`: findings = `scanresult.blocking(report, {e.id for e in accepted entries at <sha>})` over every report of the run. If there are none, the answer is GREEN; otherwise it is RED with the ids (the `SCAN_NEXT` text is unchanged). A log never changes the verdict. In `tag_wait`, a failed run is RED from its conclusion. Its `Cause:` line lists the blocking ids of `image-scan-release`. If that report cannot be read, the line is `Cause: the scan result could not be read (<reason>)`.

`--json` (new on `wait`): `{"verdict", "commit": sha40|null, "tag": str|null, "run": {"id": int, "url": str}|null, "lines": [...], "reason": str|null, "recheck": str|null, "what": str|null, "findings": [ids]}`. Unless `--json` is given, it prints the text output.

### Prod evidence (t5)

`Evidence.unknown: list[dict]` holds the items `{"what", "reason", "recheck"}`. `recheck` is `cplat instance promote --refresh-evidence <PR>`, where `<PR>` is the number once it is known and the literal `<this PR>` in a body written before the PR exists. `data()` adds `"unknown"`. `lines(pr: str | None = None)` puts each `UNKNOWN: <what>: <reason>` line first, then one `Re-check:` line, then the existing `evidence for …` block. An unreadable value shows `unknown` in its own row.

| Read that failed | what |
|---|---|
| tag commit (non-404) | `the release commit of <version> in <repo>` |
| staging tag → commit (non-404) | `the commit of staging's tag <tag> in <repo>` |
| run store (after `_read_store` retries), or no store configured | `the smoke records in the run store <store or "(none)">` |
| registry digest of the staging tag | `the staging image digest of <image>:<tag>` |
| open issues | `the open smoke-failure and alert issues of <repo>` |
| `.trivyignore.yaml` (non-404) | `.trivyignore.yaml at <sha7> of <repo>` |
| any other exception in `summary` | `the evidence of <service> <version>` |

`warning` (the `WARNING:` line) is set only from data that was read: the staging commit differs from the evidence commit (both read), the staging smoke is red, timed out or not run, or "no staging smoke record" (the store was read, the evidence commit is known, and no record was found). The `UNCHECKED` prefix is removed. `promote._unchecked` becomes "any summary has `unknown`". The PR still opens (non-goal). `--json` lists `evidence.<component>.unknown`.

### `cplat next` dev state (t6)

`build.deploy.dev` gains state `unknown`: `{"state": "unknown", "reason": "<what>: <reason>", "command": "cplat next", "url": null}`. When it is set:

- `deploy.step` is `"dev"` and no staging promote item is made.
- `nextbuild.dev_item` makes the Dev item for `unknown` as well as `stopped`: `reason: "unknown: <what>: <reason>"`, `command: "cplat next"`. The bar then marks Dev as "here" and never "done".
- `src.fail("dev", "<what>: <reason>", ["promote"])` adds `{"source": "dev", "error", "kinds": ["promote"]}` to `unavailable` (AC-203.5). `"dev"` is not in `PARTIAL_SOURCES`, so the Dev item is still shown.

UNKNOWN sources: resolving the dev tag (`staging.resolve(..., strict=True)` raises `Unreadable` on a failed read, and still returns None for a tag that names no commit), main's run list for `head`, and the pin PR list. A queued or in-progress run gives `deploying`, as it does today. `head` is the full SHA from `git rev-parse origin/main`.

### Captured samples (t9)

`tests/cplat/fixtures/gates/manifest.yml`:

```yaml
template_workflow: templates/service-python/.github/workflows/ci.yml
samples:
  <file>: {platform_version: "5.x.y", template_sha256: "<64 hex>", captured_at: "YYYY-MM-DD", source: "<the gh/store call>"}
```

Samples (owner/repo rewritten to `acme/svc`; ids and timestamps kept):

- `main-run-list.json`, `main-run-view.json`, `main-run-view-in-progress.json` (captured while the run was still going), `main-run-artifacts.json`, `image-scan-amd64.json`
- `tag-run-list.json`, `tag-run-view.json`, `image-scan-release.json`
- `commit.json`, `pin-pr-list.json`
- `runstore-ship-record.json`, `runstore-verify-record.json`

`tests/cplat/gate_samples.py` (a support module, never collected):

- `load(name) -> str` and `load_json(name) -> object`. Both call `pytest.fail(f"gate sample {name} is stale: {template_workflow} changed since its capture (platform {v}); recapture: uv run scripts/gate-samples.py capture --repo <owner/repo> --commit <sha> --tag <vX.Y.Z>")` when the sha256 of the workflow file differs from the manifest.
- `stale() -> list[str]`: the names of every stale sample.

`scripts/gate-samples.py capture --repo <owner/repo> --commit <sha> --tag <tag> [--out tests/cplat/fixtures/gates]` writes the samples and the manifest. `check` exits 1 and names every stale sample.

## Data

There is no new state file. Evidence JSON and `cplat next` JSON only gain fields. Run records keep `SCHEMA = 1`. A `wait` run record may now carry result `unknown`.
