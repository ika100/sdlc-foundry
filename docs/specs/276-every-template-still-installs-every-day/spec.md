---
spec_id: 276-every-template-still-installs-every-day
title: Every template still installs, checked every day
status: done
priority: P1
shape: platform
---

# 276 — Every template still installs, checked every day

## Problem

A new repo installs its tools with `devbox install`. The templates pin a tool's version, but not the package source commit it comes from, and ship no `devbox.lock`, so devbox decides at creation time. A change upstream can therefore break a released platform with no change on our side.

- **2026-12-25 (#1703):** devbox moved `pip-audit@2.10.1` to a source commit where it does not build. From then on no new Python service or library could be created, on 6.0.1 and on older releases.
- **Nobody was told.** Main and all nightly runs were green. Journey 53 found it by chance on the same day.
- **It can happen again.** The 12 templates list 22 tools; 8 of them float (`@latest`). No scheduled run installs a freshly rendered template.

## Stories

As a user of the platform, I want a repo I create today to install the tools the release was tested with, so that an upstream change cannot stop me.

As the maintainer, I want to hear within a day when a template no longer installs from fresh sources, so that I fix it before the next release or tool update needs it.

**Repos:** sdlc-foundry.

## Acceptance criteria

The daily check.

- **AC-276.1** Given every shape in `shapes.yml` that has a template, when the scheduled workflow runs once a day, then it renders each template with its defaults, removes `devbox.lock`, and runs `devbox install` and one command of each tool the template pins, on Linux, one job per template, without a cache of earlier installs.
- **AC-276.2** Given a template that does not install, when its job ends, then the job is red and names the template, the package and the last error lines; the other templates' jobs still finish.
- **AC-276.3** Given a red job, when the run ends, then exactly one open issue per package exists (labels `bug`, `triage`, `auto-filed`), listing the templates it breaks; a later red run comments on that issue at most once a day, and the first green run comments that it installs again. A download that fails is tried twice more before the job is red.
- **AC-276.4** Given a new template in `shapes.yml`, when the workflow runs, then the template is checked with no change to the workflow.

The locked tools.

- **AC-276.5** Given a release, when a repo is created from any template with its default answers, then it contains a `devbox.lock` that names the source commit of every package in its `devbox.json`, and `devbox install` uses these commits on macOS (arm64) and Linux (x86_64 and arm64).
- **AC-276.6** Given an answer that changes a package (for example another Python version), when the repo is created, then only that package is resolved live and every other package keeps its locked commit.
- **AC-276.7** Given the weekly pin update, when it moves a tool or refreshes a floating one, then it updates the template's lock in the same pull request, and the pull request's CI installs every changed template from the new lock.
- **AC-276.8** Given an existing repo, when it runs `/platform:update`, then its own `devbox.lock` is refreshed as today and never replaced by the template's file (guard).

## Non-goals

- Existing repos: their committed `devbox.lock` already protects them.
- Installing on macOS in the daily check; the lock covers macOS.
- Dependencies of the generated code (`uv.lock`, `pnpm-lock.yaml`, Maven); Dependabot handles them.
- Replacing devbox.

## Assumptions

- **A1** Once a day, at night (other option: weekly, cheaper, but a break can last a week; affects AC-276.1).
- **A2** The issue is filed as `triage`, so a person decides about it (other option: straight to the dispatcher as P1; affects AC-276.3).
- **A3** Each template holds its own lock file next to `devbox.json` (other option: one shared list that the render turns into locks; affects AC-276.5, AC-276.7).
- Decided by the user (2026-12-30, stop of spec-276.2): Widen AC-238.2 and its test_238_workflow test to also allow template-install.yml report job with issues: write, or have report use a separate token secret as GH_TOKEN? Answer: "Approved by the user (2026-12-30): the report job of template-install.yml may write issues too. AC-238.2 and its test are changed on this branch. Go on with t4. ADR-178 of this branch is taken on main: renumber it with cplat spec adr-next."
- Decided by the user (2026-12-30, stop of spec-276.2): Also: ADR-178 number clashes with 178-ship-units-run-in-parallel-slots on feature/270 branch; renumber via cplat spec adr-next before the PR? Answer: "yes"
- Decided by the user (2026-12-30, stop of spec-276.3): verification unit: cplat quiet test-fast hangs (detached pid 54602, >27 min, exit 2 on every follow; it passed in 6s at session start); needs someone to inspect/kill pid 54602 and rerun Answer: "The test run did not hang: it ran the whole suite in 28 minutes (20500 passed) and has ended. Its two failures are the known flaky tests of test_172_quiet.py; rerun alone they pass (2 passed). Merge main first, then go on with the verification."
- Decided by the user (2026-12-30, stop of spec-276.4): branch is 26 commits behind origin/main; the answer says merge main first, but git merge is refused in this session (needs approval); a person merges main or allows it, then rerun the land unit Answer: "No merge of main is needed in the session: only docs/adr/README.md and docs/backlog.md differ in a conflicting way, both generated, and cplat component ship pr and land settle them. Open the pull request and land it. The added devbox test of AC-276.6 (75c504f3) only adds a check."
- Decided by the user (2026-12-31, stop of spec-276.5): PR #1893 land: the CodeQL run 52785337626 is cancelled and cplat reports its 3 Analyze jobs as red (BlobNotFound logs); no rerun is possible from the session, a person reruns it: gh run rerun 52785337626 -R ika100/sdlc-foundry, then land again Answer: "Decided by the maintainer: PR #1893 now conflicts with main only in docs/adr/README.md and docs/backlog.md. Go on: merge main into the branch, settle the two index files (keep both sides' rows, regenerate the backlog with cplat spec index), push and land again. The push starts a new CodeQL run, so the cancelled run 52785337626 needs no rerun."
- Decided by the user (2026-12-31, stop of spec-276.6): PR #1893: the three CodeQL Analyze checks fail twice with an Azure BlobNotFound log body (GitHub-side); rerun failed jobs of run 52785337626 once GitHub recovers, then land again Answer: "Not a GitHub outage: the three red CodeQL checks belong to the old head ec5284cc (cancelled run of 2026-12-30). The local branch has merged main (87061621) but was never pushed (43 commits ahead of origin). Run 'cplat component ship pr' so that the branch is pushed, confirm that the head of PR #1893 changed, then land; the new head gets its own CodeQL run. Do not rerun 52785337626."

## Risks

- A locked tool gets old and may carry a known vulnerability. The weekly update (AC-276.7) and the daily check without a lock (AC-276.1) keep it moving.
- Rendering with a lock must not make creation slower; journey records already measure the create step.

## Open questions

- ~~Should the templates ship locked tools (AC-276.5 to AC-276.7), or is the daily check enough?~~ Decided by the user (2026-12-26): both parts.

## Changelog

- 2026-12-26 draft, after journey 53 (#1703)
- 2026-12-26 approved by the user, both parts
- 2026-12-26 approved
- 2026-12-29 building
- 2026-12-30 answer to the stop of spec-276.2 approved by the user: "Approved by the user (2026-12-30): the report job of template-install.yml may write issues too. AC-238.2 and its test are changed on this branch. Go on with t4. ADR-178 of this branch is taken on main: renumber it with cplat spec adr-next."
- 2026-12-30 answer to the stop of spec-276.2 approved by the user: "yes"
- 2026-12-30 answer to the stop of spec-276.3 approved by the user: "The test run did not hang: it ran the whole suite in 28 minutes (20500 passed) and has ended. Its two failures are the known flaky tests of test_172_quiet.py; rerun alone they pass (2 passed). Merge main first, then go on with the verification."
- 2026-12-30 done
- 2026-12-30 answer to the stop of spec-276.4 approved by the user: "No merge of main is needed in the session: only docs/adr/README.md and docs/backlog.md differ in a conflicting way, both generated, and cplat component ship pr and land settle them. Open the pull request and land it. The added devbox test of AC-276.6 (75c504f3) only adds a check."
- 2026-12-31 answer to the stop of spec-276.5 approved by the user: "Decided by the maintainer: PR #1893 now conflicts with main only in docs/adr/README.md and docs/backlog.md. Go on: merge main into the branch, settle the two index files (keep both sides' rows, regenerate the backlog with cplat spec index), push and land again. The push starts a new CodeQL run, so the cancelled run 52785337626 needs no rerun."
- 2026-12-31 answer to the stop of spec-276.6 approved by the user: "Not a GitHub outage: the three red CodeQL checks belong to the old head ec5284cc (cancelled run of 2026-12-30). The local branch has merged main (87061621) but was never pushed (43 commits ahead of origin). Run 'cplat component ship pr' so that the branch is pushed, confirm that the head of PR #1893 changed, then land; the new head gets its own CodeQL run. Do not rerun 52785337626."
