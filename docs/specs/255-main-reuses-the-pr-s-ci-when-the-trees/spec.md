---
spec_id: 255-main-reuses-the-pr-s-ci-when-the-trees
title: Main reuses the PR's CI when the trees match
status: building
priority: P1
shape: platform
---

# 255 — Main reuses the PR's CI when the trees match

## Problem

After a component PR is squash-merged, the `ci` workflow on `main` runs every job again: `quality`, `test`, `security`, `ci-extra`, and `docker` for both architectures (amd64 and arm64, push by digest, Trivy scan, SBOM), then `docker-publish` (the multi-arch manifest tagged `sha-<40>`, `sha-<7>`, `latest`) and `pin-dev`. The PR's run had already passed `quality`, `test`, `security` and an amd64 `docker` build on the same tree: `cplat` merges only a PR that is up to date with `main` (`land_merge.CATCH_UP`), so the squash commit's tree equals the tree the PR's run checked out (`refs/pull/<n>/merge`).

Journey 46 (5.40.4), component `taskboard46-api`: main's run took 01:26:12–01:28:16, about 2 minutes on the critical path between the merge and the dev pin, for checks whose result was already known. The same holds in every service template.

The platform already reuses a tested result twice: a release tag never rebuilds, `release-image` re-tags the `sha-<40>` manifest main built (spec 106, guarded by `main-ci`, #1375), and `cplat`'s `ci_reuse` skips a local `devbox run ci` when only docs changed. This spec does the same for main: build the image in the PR, and on `main` re-tag it when the trees are equal; run in full when they are not.

## Stories

As someone shipping a component, I want dev to be pinned within a minute of the merge, so that the deploy and smoke steps start two minutes earlier.

As a security reviewer, I want every image on `main` to be traceable to the run that built and tested it, so that reuse never puts an untested or foreign image in dev, staging or prod.

As the release, I want the gates I read on main's run (`main-ci`, `cplat component release wait --commit`, the release's gate reuse) to mean what they mean today, so that nothing downstream changes.

## Acceptance criteria

- **AC-255.1** Given a same-repository PR in a repo from `service-python`, `service-go`, `service-java`, `service-typescript`, `service-dotnet` or `web-nextjs`, when its `ci` run builds the image, then it builds both architectures (from `vars.CI_DOCKER_MATRIX` when set, as today), pushes them to GHCR by digest only (no tag), scans and writes the SBOM per architecture as main does today (report only, exit code 0), and uploads one record artifact `image-record` with the digests, the commit it built (`github.sha`), that commit's tree (`git rev-parse HEAD^{tree}`), the PR number and the run id.
- **AC-255.2** Given a PR from a fork or from Dependabot (no `packages: write`), when its run builds the image, then it builds amd64 without pushing, as today, writes no `image-record`, and its merge later gets a full main run. (guard)
- **AC-255.3** Given a push to `main`, when its `ci` run starts, then a first job `reuse` decides in under 30 s: it finds the PR merged as this commit (`GET /repos/{repo}/commits/{sha}/pulls`), that PR's latest successful `ci` run on its last head, and its `image-record`, and reuses only when all hold: the run concluded `success`; its `quality`, `test`, `security`, `ci-extra` and every `docker` job concluded `success`; the record's tree equals `HEAD^{tree}` of main's commit; every recorded digest resolves in GHCR; and the PR changed no file under `.github/workflows/`, no `Dockerfile` and no `.trivyignore.yaml`. It writes its decision and the first failed condition to the job summary (`reuse: PR #12 run 123 on tree 4f1c…` or `full run: <reason>`).
- **AC-255.4** Given `reuse` decided to reuse, when main's run continues, then `quality`, `test`, `security`, `ci-extra` and `docker` skip their work and conclude `success` under the names `quality (reused from PR #<n> run <id>)`, and likewise for the others, so that `main-ci`, `comprelease.gates` and `comprelease.ci_wait`, which match a gate by its name or its name followed by a space, read them unchanged; `docker-publish` creates the multi-arch manifest from the recorded digests with today's tags (`sha-<40>` and `sha-<7>` of main's commit, `latest`); main's run re-scans the reused digests with today's settings and uploads the SBOM; and `pin-dev` dispatches `sha-<40>` of main's commit as today.
- **AC-255.5** Given `reuse` decided on a full run (any condition of AC-255.3 fails, or the lookup itself fails), when main's run continues, then every job runs as today; a failed lookup never fails the run. (guard)
- **AC-255.6** Given a reused run, when the gates of a release read it (`cplat component release wait --commit`, `release-image`'s `main-ci` job, and the release's gate reuse `comprelease.gates`), then they accept it exactly as a full run, and the run's summary names the PR run whose jobs stand behind each reused gate, so that a gate's evidence is one click away.
- **AC-255.7** Given a reused run, when the pin-dev dispatch is measured from the push to `main`, then it happens within 60 s in a recorded journey (journey 46, `taskboard46-api`: about 2 minutes 4 s).
- **AC-255.8** Given the Go template, which passes `VERSION=${{ github.ref_name }}` as a build argument, when a PR builds the image, then it passes the value a main build would pass (`main`), so that a reused image is byte-for-byte what main would have built from that tree; any other template value that depends on the ref or the event, found while building this, is treated the same way or makes `reuse` decide on a full run.
- **AC-255.9** Given a repository where GitHub stores artifact attestations (organization-owned or public), when the PR's `docker` job pushes a digest, then it attests its build provenance (`actions/attest-build-provenance`, pushed to the registry), and main's `reuse` job verifies each digest with `gh attestation verify --repo <repo> --signer-workflow <repo>/.github/workflows/ci.yml` before it reuses; in a user-owned private repository (no attestations, #1365) it notes `no attestation: reuse rests on the run record` and goes on.
- **AC-255.10** Given an existing repository, when `/platform:update` brings this template change, then it arrives as an ordinary template update, and `cplat platform doctor`'s gate checks (spec 081) still find every gate in the workflow. (guard)
- **AC-255.11** Given the `library-*` templates and the `gitops-app` template, when this spec ships, then their workflows are unchanged. (guard)

## Non-goals

- Skipping CI on the PR, or reusing a PR run whose tree differs from main's (no "close enough").
- Release tags: they already re-tag (spec 106).
- Library publishing, the gitops-app's CI, and the platform repo's own CI.
- A GHCR retention policy for untagged PR digests (see Q2).
- GitHub merge queues or branch protection (GitHub Free).

## Assumptions

- **A1** The reused gate jobs still run as named, empty jobs, so every reader of main's run stays unchanged (other option: one `reuse` job only and teach `main-ci`, `comprelease` and `gates` to accept it; saves a few runner seconds, changes three readers; affects AC-255.4, AC-255.6).
- **A2** Main re-scans the reused digests: the vulnerability database changes daily, and a scan of an existing image takes seconds (other option: trust the PR's scan; affects AC-255.4).
- **A3** A PR that changes the workflow, the Dockerfile or the accepted vulnerabilities always gets a full main run, because those files decide what the PR run itself checked (other option: reuse those too, relying on review; affects AC-255.3).
- **A4** Tree equality is the test, not commit equality: the squash commit is new, but its tree is the one the PR's run checked out when the PR was up to date (other option: compare the PR head's tree; wrong when the PR run built the merge ref; affects AC-255.3).
- **A5** The PR builds both architectures in parallel; the PR's wall time grows by the push (seconds), its runner minutes by one arm64 build per PR run (other option: build arm64 only on the PR's last run before the merge; affects AC-255.1).
- Decided by the user (2026-12-16, stop of spec-255.1): Apply to tests/cplat/test_255_reuse_workflows.py:293: substitute ${{ matrix.arch }} with amd64 in the base literal before evaluating (+2/-1 lines, no assertion dropped) Answer: "Approved by the user on 2026-12-16: fix the frozen test test_empty_reuse_outputs_give_todays_names_and_no_reuse_ac_255_5 so both job names are evaluated with the same matrix context (arch amd64 and arm64), keeping its intent (the name equals today's literal name). Then mark t3 done and continue."
- Decided by the user (2026-12-17, stop of spec-255.2): frozen test fix for t3 (tests/cplat/test_255_reuse_workflows.py:293) approved by the user in spec.md (2026-12-16) but cplat spec test-diff --defer refuses it twice: "no answer names this file"; t3 not marked done, t4-t8 untouched Answer: "Approved by the user on 2026-12-16: the frozen-test fix of tests/cplat/test_255_reuse_workflows.py for task t3 (evaluate both names with the same matrix context). Defer-approve test_255_reuse_workflows.py for t3 and continue with t3-t8."
- Decided by the user (2026-12-18, stop of spec-255.3): Apply the proposed change to tests/cplat/test_255_reuse_workflows.py: test_empty_reuse_outputs_give_todays_names_and_no_reuse_ac_255_5 substitutes ${{ matrix.arch }} in the base literal name before comparing, so both names are evaluated with the same matrix context (+2/-1 lines); the answer must name the file path tests/cplat/test_255_reuse_workflows.py and the test, so that --defer accepts it Answer: "Yes, apply it, as the user approved on 2026-12-16 (spec.md Changelog) and confirmed on 2026-12-18: the change to tests/cplat/test_255_reuse_workflows.py in test_empty_reuse_outputs_give_todays_names_and_no_reuse_ac_255_5 (substitute ${{ matrix.arch }} in the base literal name so both names are evaluated with the same matrix context, +2/-1 lines, no assertion dropped). The platform now runs #1529, so --defer finds this answer. Then continue with t3-t8."
- Decided by the user (2026-12-19, stop of spec-255.4): Unit verification of 255 stuck at build phase 2.5: `cplat quiet test-fast` runs detached as pid 35864 for 18+ min with no result (it took 10 s at session start); the diagnose agent could not inspect it (Bash denied). Someone must check or kill pid 35864 and rerun test-fast, then resume the verification unit. Answer: "Checked by the user's session on 2026-12-19: the detached test-fast (pid 35864) is no longer running. Rerun cplat quiet test-fast and resume the verification unit. If test-fast hangs again (no result after 15 min), escalate with its log path and the pid instead of waiting."

## Security and supply chain

- **Trust boundary.** Only same-repository PRs push images; fork and Dependabot PRs have no `packages: write` and get a full main run (AC-255.2). A PR's workflow runs the PR's own `ci.yml`, so a PR author could push any image and forge the record; A3 refuses reuse when the PR touches the workflow, and on GitHub Free (no branch protection) anyone who can open a same-repo PR can already push to `main`, so reuse adds no new path for them.
- **Digest provenance.** The manifest main publishes points at the PR run's digests; the record ties each digest to the commit and tree it was built from, and AC-255.9 adds a signed provenance where GitHub allows it. BuildKit's own provenance attestation names the PR's merge ref and run, which is the truth: that run built the image.
- **Gates and pins.** `main-ci` and `cplat component release` read main's run; `pin-dev` and, after the dev smoke, `pin-staging` (spec 093) pin the same `sha-<40>` tag of main's commit as today, so the dev pin and the staging promotion see no difference; the reused jobs carry the PR run's id, so the evidence chain is main's run, then the PR run, then the digest (AC-255.6). The re-tag on a release tag (spec 106) is unchanged and still scans before tagging.

## Open questions

None. Decided by the user on 2026-12-14, as suggested: Q1 private repos without attestations reuse the image with the run-record check; Q2 untagged PR images get a weekly cleanup (older than 14 days, unreferenced) in a follow-up spec; Q3 arm64 is built on every PR run.

<!-- Priority levels (spec 196) for the product-manager's PRIORITY line: P0 an outage, data loss, a security problem, or something that blocks all other work; P1 a normal bug or feature; the fallback when nothing signals urgency; P2 cosmetic, a convenience, or something with an easy workaround. A reason is "P<n>: <phrase>", one of: P0: outage, data loss, security problem, blocks all other work; P1: normal bug or feature; P2: cosmetic, convenience, easy workaround. -->

## Changelog

- 2026-12-14 created
- 2026-12-14 priority P1 proposed: P1: normal bug or feature
- 2026-12-14 approved
- 2026-12-15 building
- 2026-12-16 answer to the stop of spec-255.1 approved by the user: "Approved by the user on 2026-12-16: fix the frozen test test_empty_reuse_outputs_give_todays_names_and_no_reuse_ac_255_5 so both job names are evaluated with the same matrix context (arch amd64 and arm64), keeping its intent (the name equals today's literal name). Then mark t3 done and continue."
- 2026-12-17 answer to the stop of spec-255.2 approved by the user: "Approved by the user on 2026-12-16: the frozen-test fix of tests/cplat/test_255_reuse_workflows.py for task t3 (evaluate both names with the same matrix context). Defer-approve test_255_reuse_workflows.py for t3 and continue with t3-t8."
- 2026-12-18 answer to the stop of spec-255.3 approved by the user: "Yes, apply it, as the user approved on 2026-12-16 (spec.md Changelog) and confirmed on 2026-12-18: the change to tests/cplat/test_255_reuse_workflows.py in test_empty_reuse_outputs_give_todays_names_and_no_reuse_ac_255_5 (substitute ${{ matrix.arch }} in the base literal name so both names are evaluated with the same matrix context, +2/-1 lines, no assertion dropped). The platform now runs #1529, so --defer finds this answer. Then continue with t3-t8."
- 2026-12-19 answer to the stop of spec-255.4 approved by the user: "Checked by the user's session on 2026-12-19: the detached test-fast (pid 35864) is no longer running. Rerun cplat quiet test-fast and resume the verification unit. If test-fast hangs again (no result after 15 min), escalate with its log path and the pid instead of waiting."
