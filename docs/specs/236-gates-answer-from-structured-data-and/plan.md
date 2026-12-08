---
spec_id: 236-gates-answer-from-structured-data-and
shape: platform
spec_hash: 2749179e9555
summary: "Release target/wait, prod evidence and cplat next decide from structured data (Trivy JSON artifacts, run and job states, full SHAs) and answer UNKNOWN with a reason and one re-check command, exit 3, instead of RED, WARNING or ready"
tasks:
  - id: t1
    title: "Templates: the image scans write Trivy JSON and upload it as image-scan-* artifacts"
    files: [templates/service-python/.github/workflows/ci.yml, templates/service-go/.github/workflows/ci.yml, templates/service-java/.github/workflows/ci.yml, templates/service-typescript/.github/workflows/ci.yml, templates/service-dotnet/.github/workflows/ci.yml, templates/web-nextjs/.github/workflows/ci.yml]
    covers: [AC-236.2, AC-236.3, AC-236.8]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t2
    title: "verdict.py: the shared UNKNOWN verdict, exit 3, and the failed-read exceptions"
    files: [scripts/cplat/verdict.py, scripts/cplat/waits.py]
    covers: [AC-236.1]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t7
    title: "Prompts: release and promote read UNKNOWN and Re-check; rule register; plugin versions"
    files: [plugins/component/commands/release.md, plugins/instance/commands/promote.md, docs/rules/plugins/component/commands/release.yml, docs/rules/plugins/instance/commands/promote.yml, plugins/component/.claude-plugin/plugin.json, plugins/instance/.claude-plugin/plugin.json, .claude-plugin/marketplace.json]
    covers: [AC-236.1, AC-236.5]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t8
    title: "ADR (gates decide from structured sources), ADR index, changelog fragment, template docs"
    files: [docs/adr/README.md, docs/changelog.d/236-gates-answer-unknown.changed.md, docs/templates.md]
    covers: [AC-236.8]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t9
    title: "Captured gate samples from a repo on the current templates, with the freshness check"
    files: [scripts/gate-samples.py, tests/cplat/gate_samples.py, tests/cplat/fixtures/gates/manifest.yml, tests/cplat/fixtures/gates/main-run-list.json, tests/cplat/fixtures/gates/main-run-view.json, tests/cplat/fixtures/gates/main-run-view-in-progress.json, tests/cplat/fixtures/gates/main-run-artifacts.json, tests/cplat/fixtures/gates/image-scan-amd64.json, tests/cplat/fixtures/gates/tag-run-list.json, tests/cplat/fixtures/gates/tag-run-view.json, tests/cplat/fixtures/gates/image-scan-release.json, tests/cplat/fixtures/gates/commit.json, tests/cplat/fixtures/gates/pin-pr-list.json, tests/cplat/fixtures/gates/runstore-ship-record.json, tests/cplat/fixtures/gates/runstore-verify-record.json]
    covers: [AC-236.7]
    parallel_safe: true
    depends_on: [t1]
    done: true
  - id: t3
    title: "scanresult.py: find, download and read the run's Trivy JSON; blocking findings; pre-change template"
    files: [scripts/cplat/scanresult.py]
    covers: [AC-236.2, AC-236.3, AC-236.7]
    parallel_safe: true
    depends_on: [t2, t9]
    done: true
  - id: t5
    title: "Prod evidence: UNKNOWN items with Re-check, WARNING only from data that was read"
    files: [scripts/cplat/evidence.py, scripts/cplat/promote.py, tests/cplat/test_promote_evidence_1196.py, tests/cplat/test_staging_093_evidence.py, tests/cplat/test_122_final_evidence.py]
    covers: [AC-236.5, AC-236.7]
    parallel_safe: true
    depends_on: [t2, t9]
    done: true
  - id: t6
    title: "cplat next: Dev unknown on an unreadable source, never done while a job runs"
    files: [scripts/cplat/nextbuild.py, scripts/cplat/staging.py, tests/cplat/test_next_dev_pin_1236.py]
    covers: [AC-236.4, AC-236.6, AC-236.7]
    parallel_safe: true
    depends_on: [t2, t9]
    done: true
  - id: t4
    title: "release target and wait: UNKNOWN on failed reads and running jobs, full SHA from any ref, scan from JSON, wait --json"
    files: [scripts/cplat/comprelease.py, tests/cplat/test_143_release_wait.py, tests/cplat/test_1177_release_scan.py, tests/cplat/test_1242_release_scan_rows.py, tests/cplat/test_232_accepted_cves.py, tests/cplat/test_release_target_138.py, tests/cplat/trivy_fixtures.py, tests/cplat/fixtures/trivy/clean-scan-run-log.txt, tests/cplat/fixtures/trivy/findings-scan-run-log.txt]
    covers: [AC-236.1, AC-236.2, AC-236.3, AC-236.4, AC-236.7]
    parallel_safe: true
    depends_on: [t2, t3]
    done: true
---

# Plan — 236 Gates answer from structured data and say UNKNOWN instead of guessing

The contract is in [design.md](design.md). Levels: t1, t2, t7, t8 → t9 → t3, t5, t6 → t4. t9 comes before the readers because their acceptance tests for AC-236.7 load its captured samples.

## t1 — Templates: the image scans write Trivy JSON and upload it as image-scan-* artifacts

**Files:** the six service/web `ci.yml` files
**Covers:** AC-236.2, AC-236.3, AC-236.8
**Goal:** Main's `docker` jobs and the tag's `release-image` job leave a machine-readable scan result that cplat can read (design, "Template scan steps").

**Implementation notes:**
- In the `docker` job's scan step, add `format: json` and `output: image-scan-${{ matrix.arch }}.json`. Leave every other input and the `if` unchanged.
- Add "Show the scan findings" (a jq one-liner, `|| true`) and an `actions/upload-artifact` step named `image-scan-${{ matrix.arch }}`. Both get `if: always() && env.PUBLISH == 'true'`. Use the same upload-artifact pin as the SBOM step, `if-no-files-found: ignore`, and no `retention-days`.
- `release-image`: the same changes with `output: image-scan-release.json`, artifact `image-scan-release` and `if: always()`.
- service-python keeps its Jinja escapes. Render it once with copier and check the YAML parses.
- The existing template tests (`test_232_accepted_cves.py`, `test_189_template_image_scan.py`, `scripts/check-pinned-actions` or equivalent) must stay green.

**Done when:** the template acceptance tests for AC-236.2 and AC-236.3 (the steps and artifact names) pass, and `devbox run validate` and the pinned-action check pass.

## t2 — verdict.py: the shared UNKNOWN verdict, exit 3, and the failed-read exceptions

**Files:** scripts/cplat/verdict.py, scripts/cplat/waits.py
**Covers:** AC-236.1
**Goal:** One place defines `UNKNOWN_EXIT = 3`, `Unreadable`, `NotFound`, `Unknown.lines()/data()` and `gh_json` (design, "verdict.py"). It also adds `waits.UNKNOWN = 3` and `RESULTS[3] = "unknown"`.

**Implementation notes:**
- `gh_json` uses `ship.gh(check=False)` and reads `ship.GH_ERRORS`. On HTTP 404, `No commit found` or 422 it raises `NotFound`. On any other error, an empty answer or an answer that is not JSON it raises `Unreadable(what, last stderr line)`.
- `reason` is always one line.
- `waits.record` already records any result word, and an `unknown` own run finishes `failed`. Extend the module docstring's exit-code list.

**Done when:** the unit acceptance tests of `verdict` pass, along with `devbox run test-fast`.

## t7 — Prompts: release and promote read UNKNOWN and Re-check; rule register; plugin versions

**Files:** release.md, promote.md, their two register files, two plugin.json files, marketplace.json
**Covers:** AC-236.1, AC-236.5
**Goal:** The release orchestrator never tags on UNKNOWN, and the prod gate shows UNKNOWN lines next to WARNING lines.

**Implementation notes:**
- In release.md Phase 5, replace the `TIMEOUT:` (exit 2) sentence with: `UNKNOWN:` (exit 3) → run its `Re-check:` command, at most twice; after that, stop and report it (cause `environment`, or `/platform:update` when the reason names it); do not tag. The same applies to `--tag`: never report the release done or ready for prod. In Phase 1, add that exit 3 of `release target` stops the release like a refusal.
- promote.md, production gate: repeat any `WARNING:` line, and also any `UNKNOWN:` line with its `Re-check:`.
- Add a register entry with its reason for each changed rule (spec 168). Keep both prompts within the recorded size by replacing words instead of adding them. `cplat platform rules check` must pass with no rebaseline.
- Bump component to 1.31.0 and instance to 1.8.3, in both plugin.json and marketplace.json.

**Done when:** `cplat platform rules check` passes, `devbox run validate` passes, and the prompt-structure acceptance tests pass.

## t8 — ADR (gates decide from structured sources), ADR index, changelog fragment, template docs

**Files:** docs/adr/README.md, docs/changelog.d/236-gates-answer-unknown.changed.md, docs/templates.md, plus the new ADR file
**Covers:** AC-236.8
**Goal:** The decision outlives this spec, and the person sees the upgrade consequence.

**Implementation notes:**
- Run `cplat adr add gates-decide-from-structured-data --decision "A gate decides only from structured sources and answers UNKNOWN with a reason and one re-check command, never RED, WARNING or ready, on missing or running data"`. Never write the ADR by hand, because other branches may hold the next number. Fill in its MADR sections: Context (#1263 and the six false verdicts), Decision (structured sources only, exit 3, a failed read is not "no record", no log fallback), Consequences (repos not yet updated answer UNKNOWN on scan findings until `/platform:update`; captured samples must be recaptured when the service-python workflow changes; other gates follow in later specs). Check that the index in `docs/adr/README.md` lists it.
- The fragment describes the four gates, exit 3, `release wait --json`, that the image scan jobs now upload `image-scan-*` results, and that a release of a repo not yet updated answers UNKNOWN on scan findings, with `/platform:update` as the fix.
- docs/templates.md: one line on the new artifacts in the CI job description.

**Done when:** the AC-236.8 acceptance tests pass, along with `scripts/check-docs.py` (or `devbox run quality`) and the Markdown link check.

## t9 — Captured gate samples from a repo on the current templates, with the freshness check

**Files:** scripts/gate-samples.py, tests/cplat/gate_samples.py, tests/cplat/fixtures/gates/*
**Covers:** AC-236.7
**Goal:** Real outputs of a repo rendered from this branch's templates, each tied to the platform version and the sha256 of `templates/service-python/.github/workflows/ci.yml` (design, "Captured samples").

**Implementation notes:**
- `scripts/gate-samples.py` (stdlib and PyYAML, like `template-image-scan.py`): `capture --repo --commit --tag [--out]` runs the gh calls listed in design.md and rewrites owner/repo to `acme/svc`. It also reads the newest ship record with a smoke section and the newest verify record from the configured run store, scrubbed the same way, and writes `manifest.yml`. `check` exits 1 and names every stale sample.
- `tests/cplat/gate_samples.py`: `load`, `load_json`, `stale`. A stale sample fails with its name and the recapture command (design).
- Capture: render `service-python` from this worktree with copier, push it to a private scratch repo under the gh user (`gh repo create --private`), and set `CI_RUNNER` / `CI_DOCKER_MATRIX` to the self-hosted runners the journeys use. Wait for main's ci run, saving one `run view` while it is still in progress. Tag `v0.1.0`, wait for the tag run, then run `capture`. Leave the repo in place for later recaptures.
- No owner, user or repo name of the person goes into the committed samples.

**Done when:** `uv run scripts/gate-samples.py check` exits 0, and the AC-236.7 freshness acceptance tests pass. A changed workflow hash makes them fail and name the sample.

## t3 — scanresult.py: find, download and read the run's Trivy JSON; blocking findings; pre-change template

**Files:** scripts/cplat/scanresult.py
**Covers:** AC-236.2, AC-236.3, AC-236.7
**Goal:** The only scan reader. It turns a run's artifacts into reports and reports into blocking findings, or raises `Unreadable` (design, "scanresult.py").

**Implementation notes:**
- `blocking(report, accepted)` counts only HIGH or CRITICAL findings that have a non-empty `FixedVersion` and are not accepted, deduplicated by id in report order.
- `expected_artifact(job_name)`, `read(repo, slug, rid, jobs)` (artifact list API, `expired`, `gh run download -n <name> -D <tempdir>` into a fresh temp dir), and `predates(repo, sha)` (local `git show`).
- `gh run download` is already retried by `core.run` (`_GH_SAFE`). A failure after that raises `Unreadable` naming the artifact and the run.

**Done when:** the AC-236.2 and AC-236.3 reader tests pass on `image-scan-amd64.json` / `image-scan-release.json` and on synthetic reports, including the UNKNOWN path (missing, expired, unreadable).

## t5 — Prod evidence: UNKNOWN items with Re-check, WARNING only from data that was read

**Files:** scripts/cplat/evidence.py, scripts/cplat/promote.py, three existing evidence test modules
**Covers:** AC-236.5, AC-236.7
**Goal:** A failed read becomes an `unknown` item with `Re-check: cplat instance promote --refresh-evidence <PR>`, never a `WARNING:` line. The PR still opens (design, "Prod evidence").

**Implementation notes:**
- `_release_commit` and `_staging_commit` tell `NotFound` (stays None) apart from a failed read (an unknown item). `_records` returns why the store was unreadable or not configured, and both become unknown.
- The registry digest, issues and accepted-file failures each add an unknown item. `issues_error` and `accepted_error` stay in `data()` for compatibility.
- `_warning` only uses data that was read. Remove `UNCHECKED`. "no staging smoke record" requires a store read that worked and a known evidence commit.
- `Evidence.lines(pr=None)` puts the UNKNOWN and Re-check lines first. `data()["unknown"]`.
- promote.py: `_unchecked` → any `unknown`. `evidence_section` and next steps name `refresh_command(url)`. The body still says `<this PR>` before the PR exists. `_refresh_evidence` reports any unknown items that remain.
- Update the existing tests that pinned the old `could not be checked` WARNING to the UNKNOWN form.

**Done when:** the AC-236.5 acceptance tests pass (including one fed from `runstore-*-record.json`), and so do the updated existing evidence tests.

## t6 — cplat next: Dev unknown on an unreadable source, never done while a job runs

**Files:** scripts/cplat/nextbuild.py, scripts/cplat/staging.py, tests/cplat/test_next_dev_pin_1236.py
**Covers:** AC-236.4, AC-236.6, AC-236.7
**Goal:** The Dev step is `unknown: <reason>` with `cplat next` as the re-check, and is listed under `unavailable`, whenever its source cannot be read. It is never done, and no staging is offered, while a job runs (design, "cplat next dev state").

**Implementation notes:**
- `staging.resolve(slug, tag, repo, strict=False)`: with `strict=True`, a failed API read raises `verdict.Unreadable`. A tag that names no commit still returns None. Other callers are unchanged.
- `_dev_check` reads through `verdict.gh_json` (run list for the full `head`, pin PR list). `Unreadable` gives `{"state": "unknown", …}`. Pass `src` into `_deploy` and `_dev_check` so they can `src.fail("dev", …, ["promote"])`.
- No run for a head younger than `comprelease.NO_RUN_GRACE` (from `git log -1 --format=%ct`) → `deploying`.
- `dev_item` makes the Dev item for `stopped` and `unknown`. For unknown, `command` is `cplat next`.
- Keep the #1236 tests green, and extend `test_next_dev_pin_1236.py`'s Journey fake where it now needs a gh answer to be readable.

**Done when:** the AC-236.6 and AC-236.4 (`cplat next` part) acceptance tests pass, including one fed from `main-run-list.json` / `pin-pr-list.json`, along with the #1236 tests.

## t4 — release target and wait: UNKNOWN on failed reads and running jobs, full SHA from any ref, scan from JSON, wait --json

**Files:** scripts/cplat/comprelease.py and the existing release/scan tests and fixtures listed
**Covers:** AC-236.1, AC-236.2, AC-236.3, AC-236.4, AC-236.7
**Goal:** `release target` and `release wait` follow the verdict table in design.md: a source that cannot be read gives exit 3, and every verdict comes from structured data.

**Implementation notes:**
- `target`: a failed `git fetch` and an unreadable staging pin → UNKNOWN (`verdict: unknown`, `what`, `reason`, `recheck`). `verdict` is added to ready and refused. `main` exits 3.
- `resolve_commit`: accepts a branch or tag (local `^{commit}`, then `origin/<ref>`, then the GitHub commits API). A failed API read → UNKNOWN, not "not a commit".
- `ci_wait` / `tag_wait` use `verdict.gh_json` for run lists. After `SOURCE_TRIES` failed polls in a row → UNKNOWN. NO RUN only after reads that worked. Time limit with a job still queued or in progress → UNKNOWN naming the job and the run URL (job read through `run view --json jobs,url`).
- Scan: `scanresult.read` + `blocking` with the accepted ids at the commit. `Unreadable` → UNKNOWN with the `gh run rerun <rid> --job <id>` re-check, and the `/platform:update` tail when `scanresult.predates`. Remove `scan_findings`, `image_scan`, `LOG_PREFIX`, `CELL_EDGE`, `SCAN_TOTAL` and `_named`'s log fallback.
- `tag_wait`: success needs a release-image/publish job with conclusion `success` (absent or skipped → RED, unreadable → UNKNOWN). `Cause:` from `image-scan-release`.
- Output starts with `Commit: <sha40>` or `Tag: <tag>`. Add `wait --json` (design schema). Exit codes are 0, 1 and 3.
- Delete `test_1242_release_scan_rows.py` and the two log fixtures. Move `test_1177_release_scan.py`, `test_232_accepted_cves.py` (its release-wait part) and `trivy_fixtures.py` from log text to JSON reports. Change `test_143_release_wait.py`'s TIMEOUT cases to UNKNOWN exit 3, and `test_release_target_138.py`'s unreadable-pin refusal to UNKNOWN.

**Done when:** the AC-236.1 to AC-236.4 acceptance tests pass, including ones fed from `main-run-*.json`, `tag-run-*.json`, `commit.json` and the scan samples, along with the updated existing release tests and `devbox run test-fast`.
