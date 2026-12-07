---
spec_id: 235-platform-tokens-warn-before-they-expire
shape: platform
spec_hash: 3bc0c91bd8f0
summary: "A daily token check in every repo that holds a platform token files one platform-token issue per expiring or rejected secret; doctor and next show it first; a 401 names its secret"
tasks:
  - id: t1
    title: "cplat tokens check: registry, probe, issue lifecycle, issue reading"
    files: [scripts/cplat/tokens.py, scripts/cplat/autoissue.py, scripts/cplat/cplat.py, docs/HOW-IT-WORKS.md, docs/changelog.d/235-platform-tokens-warn-before-they-expire.added.md]
    covers: [AC-235.1, AC-235.2, AC-235.3, AC-235.4, AC-235.5, AC-235.6]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t2
    title: "Template token check: tokens.yml and token-check.sh in every holder"
    files: [templates/gitops-app/scripts/token-check.sh, templates/cluster-gitops/scripts/token-check.sh, templates/service-python/scripts/token-check.sh, templates/service-go/scripts/token-check.sh, templates/service-java/scripts/token-check.sh, templates/service-dotnet/scripts/token-check.sh, templates/service-typescript/scripts/token-check.sh, templates/web-nextjs/scripts/token-check.sh, scripts/sync-template-copies.py, templates/gitops-app/.github/workflows/tokens.yml, templates/cluster-gitops/.github/workflows/tokens.yml, templates/service-python/.github/workflows/tokens.yml, templates/service-go/.github/workflows/tokens.yml, templates/service-java/.github/workflows/tokens.yml, templates/service-dotnet/.github/workflows/tokens.yml, templates/service-typescript/.github/workflows/tokens.yml, templates/web-nextjs/.github/workflows/tokens.yml]
    covers: [AC-235.1]
    parallel_safe: true
    depends_on: [t1]
    done: true
  - id: t3
    title: "Template steps name a rejected secret on a 401"
    files: [templates/service-python/.github/workflows/ci.yml, templates/service-go/.github/workflows/ci.yml, templates/service-java/.github/workflows/ci.yml, templates/service-dotnet/.github/workflows/ci.yml, templates/service-typescript/.github/workflows/ci.yml, templates/web-nextjs/.github/workflows/ci.yml, templates/gitops-app/scripts/check-service-crds.py, templates/gitops-app/scripts/check-contract-pins.py, templates/cluster-gitops/scripts/check.py]
    covers: [AC-235.8]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t4
    title: "Run store token check and the platform-side 401 lines (retro, alert poll)"
    files: [scripts/cplat/assets/workflows/cplat-tokens.yml, scripts/cplat/retro_setup.py, scripts/cplat/retro.py, scripts/cplat/alerts.py, docs/unattended-delivery.md]
    covers: [AC-235.1, AC-235.8]
    parallel_safe: true
    depends_on: [t1]
    done: true
  - id: t5
    title: "Doctor shows open token issues first"
    files: [scripts/cplat/doctor.py]
    covers: [AC-235.7]
    parallel_safe: true
    depends_on: [t1]
    done: true
  - id: t6
    title: "cplat next: token items in the first group"
    files: [scripts/cplat/nextstate.py, scripts/cplat/nextscreen.py, scripts/cplat/nextquestions.py]
    covers: [AC-235.7]
    parallel_safe: true
    depends_on: [t1]
    done: true
human_steps:
  - "After the release: run `cplat platform runs init <run-store>` once so the run store gets .github/workflows/cplat-tokens.yml, and renew RETRO_GH_TOKEN there (it is expired, #1262)"
  - "Consumer repos get tokens.yml with /platform:update"
---

# Plan — 235 Platform tokens warn before they expire and name themselves on a 401

The contract is [design.md](design.md). Levels: t1 and t3 first (t3 needs nothing from cplat), then t2, t4, t5 and t6 in
parallel. No plugin, agent or command prompt changes, so no plugin version bump and no rules register entry.

## t1 — cplat tokens check: registry, probe, issue lifecycle, issue reading

**Files:** scripts/cplat/tokens.py, scripts/cplat/autoissue.py, scripts/cplat/cplat.py, docs/HOW-IT-WORKS.md, docs/changelog.d/235-platform-tokens-warn-before-they-expire.added.md
**Covers:** AC-235.1, AC-235.2, AC-235.3, AC-235.4, AC-235.5, AC-235.6
**Goal:** the command every holder runs, plus the read side doctor and next use, exactly as the design's contract says.

**Implementation notes:**
- `autoissue.py`: `KINDS` and `SIGNATURE_LINE` get `token`; `EXTRA_LABELS` gets `platform-token`; `GhTracker.edit(repo, number, title, body, timeout)` via `gh issue edit N -R repo --title T --body-file -`.
- `tokens.py`: `SECRETS` registry (needs text, target resolver), `needs()`, `fix()`, `rejected_line()`, `is_rejection()`.
- Targets: `ship.gitops_apps` for GITOPS_TOKEN, `model.load_dir` over `applications/*` for the gitops-app secrets, `cluster.yaml` `systems` for SYSTEMS_TOKEN, the holder for RETRO_GH_TOKEN; URLs reduced to `owner/name`.
- Seams `probe()`, `tracker()` (an `autoissue.GhTracker()` on `GH_TOKEN`) and `now()`; probe with `urllib`, no redirects, expiry header parsed to a UTC date.
- `classify()` in the design's order; `reconcile()` per secret: create, edit (comment only on a changed state key), close duplicates, renew-and-close, leave unknown alone.
- `main(argv)` for `cplat tokens check` with the exact log lines and exit codes 0/1/2; the token value never reaches stdout, an issue or a comment.
- Read side: `holder(repo_dir)`, `open_issues(slug)`, `parse_issue()`, `waiting_items(slug, workflow)` (the next item shape).
- `cplat.py`: plumbing `tokens` and its usage line.
- `docs/HOW-IT-WORKS.md`: a short "Platform tokens" paragraph (the daily check, the issue, renewing); changelog fragment.

**Done when:** the acceptance tests for AC-235.2 to AC-235.6 and the probe/skip part of AC-235.1 pass with `probe` and `tracker` replaced.

## t2 — Template token check: tokens.yml and token-check.sh in every holder

**Files:** templates/gitops-app/scripts/token-check.sh, templates/cluster-gitops/scripts/token-check.sh, templates/service-python/scripts/token-check.sh, templates/service-go/scripts/token-check.sh, templates/service-java/scripts/token-check.sh, templates/service-dotnet/scripts/token-check.sh, templates/service-typescript/scripts/token-check.sh, templates/web-nextjs/scripts/token-check.sh, scripts/sync-template-copies.py, templates/gitops-app/.github/workflows/tokens.yml, templates/cluster-gitops/.github/workflows/tokens.yml, templates/service-python/.github/workflows/tokens.yml, templates/service-go/.github/workflows/tokens.yml, templates/service-java/.github/workflows/tokens.yml, templates/service-dotnet/.github/workflows/tokens.yml, templates/service-typescript/.github/workflows/tokens.yml, templates/web-nextjs/.github/workflows/tokens.yml
**Covers:** AC-235.1
**Goal:** every template repo that holds a platform token runs the check daily at 05:00 UTC and on manual start.

**Implementation notes:**
- `templates/gitops-app/scripts/token-check.sh` is the source (fetch logic of `alert-poll.sh`, `TOKENS_PLATFORM` override, "no token check" exit 0); add the seven copies to `COPIES` in `scripts/sync-template-copies.py` and run it.
- `tokens.yml` per the design: gitops-app passes `SERVICE_REPOS_READ_TOKEN` and `ALERTS_TOKEN`, cluster-gitops `SYSTEMS_TOKEN`, the six component templates `GITOPS_TOKEN`.
- service-python renders every file: use the `${{ '{{' }} … {{ '}}' }}` escape there; the others are copied verbatim.
- Action pins identical to `specs.yml` (the pinned-actions check).

**Done when:** the AC-235.1 template tests pass (workflow triggers, permissions, secrets per shape; `token-check.sh` run against the local platform checkout) and `uv run scripts/sync-template-copies.py --check` is green.

## t3 — Template steps name a rejected secret on a 401

**Files:** templates/service-python/.github/workflows/ci.yml, templates/service-go/.github/workflows/ci.yml, templates/service-java/.github/workflows/ci.yml, templates/service-dotnet/.github/workflows/ci.yml, templates/service-typescript/.github/workflows/ci.yml, templates/web-nextjs/.github/workflows/ci.yml, templates/gitops-app/scripts/check-service-crds.py, templates/gitops-app/scripts/check-contract-pins.py, templates/cluster-gitops/scripts/check.py
**Covers:** AC-235.8
**Goal:** pin-dev, the Service-ref and contract-pins checks and the systems check print the one `::error::` line on a 401 and keep their exit status.

**Implementation notes:**
- pin-dev (6 files, service-python escaped): capture `gh api …/dispatches` output; on failure echo it, add the GITOPS_TOKEN line when it contains `HTTP 401`, `exit` with gh's status.
- `check-service-crds.py` / `check-contract-pins.py`: on `ApiError.status == 401` and `GITHUB_ACTIONS=true` print the SERVICE_REPOS_READ_TOKEN line once, then fail as today.
- cluster `check.py`: keep `clone`'s full error text for the test; print the SYSTEMS_TOKEN line once per run when a failure holds `HTTP 401` or `Bad credentials` (in Actions).

**Done when:** the AC-235.8 template tests pass (line present on a faked 401, absent otherwise, exit status unchanged).

## t4 — Run store token check and the platform-side 401 lines (retro, alert poll)

**Files:** scripts/cplat/assets/workflows/cplat-tokens.yml, scripts/cplat/retro_setup.py, scripts/cplat/retro.py, scripts/cplat/alerts.py, docs/unattended-delivery.md
**Covers:** AC-235.1, AC-235.8
**Goal:** `cplat runs init` gives the run store its daily RETRO_GH_TOKEN check; the retro and the alert poll name their rejected secret.

**Implementation notes:**
- `cplat-tokens.yml` asset per the design (`__PLATFORM_REPO__` replaced as in `workflow_text`).
- `retro_setup.install_schedule`: add the token workflow when missing, leave an existing one alone, print its line; never raises.
- `retro.main`: catch `PlatformError` whose text `tokens.is_rejection()`, print `tokens.rejected_line("RETRO_GH_TOKEN", $GITHUB_REPOSITORY)` in Actions, re-raise.
- `alerts.py`: once per poll, when `ALERTS_TOKEN` is set and an error or reroute for a non-gitops repo is a rejection, add the ALERTS_TOKEN line; the exit code stays as computed.
- `docs/unattended-delivery.md`: the retro setup line names the token check.

**Done when:** the AC-235.1 run store test and the AC-235.8 retro and alert poll tests pass.

## t5 — Doctor shows open token issues first

**Files:** scripts/cplat/doctor.py
**Covers:** AC-235.7
**Goal:** `cplat platform doctor` fails for a rejected and warns for an expiring token, with the issue URL and the fix, first in its list.

**Implementation notes:**
- `check_token_issues(repo)` from `tokens.holder` + `tokens.open_issues`; rows as in the design.
- `run_checks`: token rows first, replacing same-named rows; OK `secret <S>` rows of registry secrets read `set; no expiry warning open` when the list was read.
- SERVICE_REPOS/ALERTS/retro fix texts from `tokens.fix` (`check_retro_schedule` uses the registry text for RETRO_GH_TOKEN).

**Done when:** the doctor part of AC-235.7 passes; existing doctor tests updated only where the OK text changed.

## t6 — cplat next: token items in the first group

**Files:** scripts/cplat/nextstate.py, scripts/cplat/nextscreen.py, scripts/cplat/nextquestions.py
**Covers:** AC-235.7
**Goal:** an open token issue appears in the first group with stopped runs, stuck runs and a reached budget.

**Implementation notes:**
- `nextstate`: a `tokens` source task (`tokens.holder` + `tokens.waiting_items`, source `github`, kinds `["token"]`); `GROUP_OF`, `KINDS`, `what()`.
- `nextscreen`: head lines, token item lines, `_ALSO["token"]`, the token "Your part" text.
- `nextquestions`: the `Token` question with `Check again` and `Later`; `actions()` returns `[]` for it.

**Done when:** the next part of AC-235.7 passes and the spec 192 screen tests still pass.
