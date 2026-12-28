---
spec_id: 232-accepted-vulnerabilities-at-release
title: Accepted vulnerabilities at release
status: done
priority: P1
shape: platform
tracks: [1224]
---

# 232 — Accepted vulnerabilities at release

## Problem

A component's release image is refused by its own image scan when the base image carries a fixable HIGH or CRITICAL finding that has no patched base yet (journey 35, #1224: two libssl CVEs in the distroless base of a website). After a review shows the app is not affected, the owner has no supported way to accept the finding: the tag's `release-image` job has no checkout, so a `.trivyignore` in the repo is never read, and `ci.yml` is a platform-owned file that `/platform:update` restores. The only choices left are to wait for upstream or leave the component out of prod. An accepted finding must also stay visible and temporary, so that it is reviewed again instead of hidden for good.

## Stories

- As a component owner, I want to accept a reviewed vulnerability with a reason and an expiry, so that a release is not blocked by a finding that does not affect my app.
- As a reviewer of a prod promotion, I want the accepted vulnerabilities named in the release and in the evidence, so that I know what ships with a known finding.
- As a component owner, I want an expired acceptance to fail the build, so that no finding stays accepted without a new review.

## Acceptance criteria

- **AC-232.1** Given a component created or updated from a template whose CI scans an image (service-python, service-java, service-go, service-typescript, service-dotnet, web-nextjs), when it is rendered, then it has a repo-owned `.trivyignore.yaml` in Trivy's YAML ignore format (`vulnerabilities: []` with a comment explaining an entry: `id`, `statement`, `expired_at`) listed in `_skip_if_exists`, and a platform-owned `scripts/accepted-cves.sh`, byte-identical in every such template.
- **AC-232.2** Given that `ci.yml`, when the `docker` job (pull requests, main) and the tag's `release-image` job run, then both run `scripts/accepted-cves.sh` before their image scan, and both vulnerability scans read `.trivyignore.yaml` (`trivyignores`); the `release-image` job gets the two files by a sparse checkout.
- **AC-232.3** Given `.trivyignore.yaml`, when `scripts/accepted-cves.sh` runs, then it exits 1 with one `INVALID:` line per problem for an entry whose id is not a CVE or GHSA id, that has no statement, whose `expired_at` is not an unquoted date, is today or earlier (expired), or is more than 30 days after today, and for a top-level key other than `vulnerabilities`; otherwise it exits 0 and prints one `accepted: <id> (until <date>: <statement>)` line per entry. A missing file is written as `vulnerabilities: []` and passes.
- **AC-232.4** Given a repo, when `cplat component release accepted [--commit <sha>] [--json]` runs, then it applies the rules of AC-232.3 to the file in the working tree or at that commit, prints the same `INVALID:` and `accepted:` lines (or one line saying none are accepted), and exits 1 on any problem.
- **AC-232.5** Given main's passed `ci` run on the commit to tag, when `cplat component release wait --commit <sha>` runs, then a `.trivyignore.yaml` at that commit with a problem (AC-232.3) gives `RED:` naming each problem and no tag; image scan findings whose ids are accepted there do not block; and a GREEN result with accepted entries adds one line `ACCEPTED: <id> (until <date>: <statement>); … (reviewed in .trivyignore.yaml; not blocking)`. The `Next:` line of a scan refusal names accepting a reviewed finding as one way on.
- **AC-232.6** Given a release whose `wait` printed an `ACCEPTED:` line, when `/component:release` briefs the release agent, then the CHANGELOG entry gets a `### Accepted vulnerabilities` section with that line.
- **AC-232.7** Given a prod promotion, when `cplat instance promote … --to prod` builds the evidence of a component, then it reads `.trivyignore.yaml` of the component repo at the evidence commit and lists the valid entries in one line `- accepted vulnerabilities (.trivyignore.yaml, reviewed, not blocking): <id> (until <date>: <statement>); …`, adds a `WARNING:` line per entry that is no longer valid, and its JSON carries `accepted`; a repo without the file or entries adds no line, and an unreadable file never blocks the promotion.
- **AC-232.8** Given this change, when it is released, then `docs/templates.md` documents the file and the check, the template `CLAUDE.md` files name `.trivyignore.yaml`, and a changelog fragment describes the change, including that the image scans of the Java templates now read `.trivyignore.yaml` instead of the plain `.trivyignore`.

## Non-goals

- Accepting findings of the dependency audits (`devbox run security`), misconfigurations, secrets or licences; only image scan vulnerabilities.
- The local `devbox run image-scan` recipe; it keeps reporting every finding.
- An approval workflow for entries beyond the pull request that adds them.

## Assumptions

- **A1** The list lives in `.trivyignore.yaml`, Trivy's own YAML ignore format, so the scans need no translation and Trivy itself stops ignoring an entry at `expired_at` (other option: `security.accepted_cves` in `.platform-settings.yml`, which needs a generated ignore file in CI; affects AC-232.1, AC-232.2).
- **A2** The CI check is a shell and awk script shipped with the template, because the image jobs run without devbox or Python on self-hosted runners (other option: a devbox recipe; affects AC-232.2, AC-232.3).
- **A3** An entry expires at the start of its `expired_at` day, as Trivy reads it (other option: at its end; affects AC-232.3).
- **A4** The release notes are the CHANGELOG entry the release agent writes (other option: the tag annotation; affects AC-232.6).

## Open questions

None open. The design was approved by the user 2026-12-05 via the #1224 design question ("Accepted list w/ expiry": a repo-owned list of accepted CVEs with reason and an expiry at most 30 days ahead, read by both scans; an expired entry fails the build; the ids named in the release notes and the prod PR's evidence).

## Changelog

- 2026-12-05 created
- 2026-12-05 priority P1 given by you
- 2026-12-05 approved
- 2026-12-05 building
- 2026-12-05 done
