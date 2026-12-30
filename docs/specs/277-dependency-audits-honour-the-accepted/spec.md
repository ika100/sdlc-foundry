---
spec_id: 277-dependency-audits-honour-the-accepted
title: Dependency audits honour the accepted list in every template
status: done
priority: P1
shape: platform
tracks: [1697]
---

# 277 — Dependency audits honour the accepted list in every template

## Problem

A dependency vulnerability with no released fix turns the `security` gate red, and a user could only get past it by editing a platform-owned script that `/platform:update` overwrites (#1697, seen on platform 5.34.0). Since 6.0.0 the two Python templates solve this: their audit reads the repo-owned `.trivyignore.yaml` (spec 232), where each entry has an id, a reason and an expiry at most 30 days ahead. The other eight templates do not:

| Templates | What `devbox run audit` runs today | Accepted list today |
|---|---|---|
| service-typescript, web-nextjs | `pnpm audit --prod --audit-level high` | `.trivyignore.yaml` exists; the audit does not read it |
| library-typescript | the same | no list and no check |
| service-go | `govulncheck ./...` | `.trivyignore.yaml` exists; the audit does not read it |
| service-java | OWASP Dependency-Check with `NVD_API_KEY`, otherwise trivy | `.trivyignore.yaml` exists; the audit does not read it. The template also ships a plain `.trivyignore` for the audit, with no check of reason or expiry |
| library-java | the same | only the plain `.trivyignore` |
| service-dotnet | trivy on the lock files | `.trivyignore.yaml` exists; the audit does not read it |
| library-dotnet | the same | no list and no check |

So an owner can accept a finding for the image scan and still be blocked by the same finding in the audit.

## Stories

- As a component or library owner, I want to accept a reviewed dependency vulnerability for a limited time, so that a finding without a fix does not block unrelated work.
- As a reviewer, I want one list with one set of rules in every repo, so that I know where accepted risks are and that they expire.

## Acceptance criteria

"The eight templates" are service-typescript, web-nextjs, library-typescript, service-go, service-java, library-java, service-dotnet and library-dotnet. "Valid entry" means an entry that passes the rules of AC-232.3.

- **AC-277.1** Given a repo from one of the eight templates whose only audit finding has a valid entry in `.trivyignore.yaml`, when `devbox run audit` runs, then it exits 0 and prints `accepted: <id> (until <date>: <statement>)`. An entry matches by the CVE or GHSA id the scanner reports; for Go also by a CVE or GHSA alias of the reported `GO-` advisory. For Java this holds with and without `NVD_API_KEY`.
- **AC-277.2** Given a valid entry for one finding, when the audit has a second finding at the gate's threshold that is not listed, or the scanner itself fails, then `devbox run audit` exits non-zero and the output names the second finding or the scanner's failure.
- **AC-277.3** Given a `.trivyignore.yaml` in one of the eight templates with an entry that is expired, expires more than 30 days ahead, has no statement or has an id that is neither CVE nor GHSA, when `devbox run audit` runs, then it exits non-zero with the `INVALID:` line of AC-232.3 for each problem and starts no scanner, even when other entries are valid.
- **AC-277.4** Given a TypeScript, Next.js or Go repo whose audit is red, when `devbox run audit` ends, then its output names, for each finding that is not accepted, the id to put in the list: the GHSA id for npm packages, and the CVE or GHSA alias for Go. A Go finding with neither alias is named with its `GO-` id and the text `cannot be accepted: no CVE or GHSA id`.
- **AC-277.5** Given a Java or .NET repo with ids in a plain `.trivyignore`, when `devbox run audit` or `devbox run deps-findings` runs, then in the first minor release with this change they hide findings as before and every audit prints one `WARNING:` line that names the ids, says to move them to `.trivyignore.yaml` with a statement and an expiry, and names the release from which they stop counting; from the next minor release on they hide no finding, and the line still names them.
- **AC-277.6** Given a repo of library-typescript, library-java or library-dotnet, when it is created or `/platform:update` runs on a repo without the list, then it has a `.trivyignore.yaml` with no entries and the same check script as the other templates; a list that already exists is left unchanged by the update.
- **AC-277.7** Given a repo from any of the ten templates with a dependency audit, when the list is missing or has no entries, then `devbox run audit` reaches the same verdict as before this change; and when a finding has a valid entry, `devbox run deps-findings` still reports it. (guard)

## Non-goals

- Making anything else ignorable: secrets, bandit findings, licences and misconfigurations stay as they are.
- A new place or format for the list, such as `.platform-settings.yml`.
- Changing the rules of an entry, the 30-day limit, or the severity threshold of any audit.
- Policing ignore settings the scanners read from other repo-owned files, such as `pnpm-workspace.yaml` or `pom.xml`.
- The automatic patch step (spec 095). It reads the unfiltered report, so when another finding turns the gate red it still escalates on an accepted finding without a fix. This already holds for Python and is proposed as a follow-up.
- The system and cluster repo templates, which have no dependency audit.

## Assumptions

- **A1** The list stays limited to CVE and GHSA ids, and Go advisories match through their aliases, so that one entry serves the image scan and the audit (other option: also allow `GO-` ids, which changes the check in every template; affects AC-277.1, AC-277.4).
- **A2** An npm finding needs its GHSA id. pnpm's audit report carries no CVE ids, while the image scan may name the same finding by its CVE, so such a finding can need two entries (other option: look up the CVE online during the audit; affects AC-277.1, AC-277.4).
- **A3** The plain `.trivyignore` counts for one more minor release with a warning, then stops, because it has no expiry or checked reason (decided by the user 2026-12-26; other option: stop at once; affects AC-277.5).
- **A4** An existing plain `.trivyignore` is left in place and never converted, because a person must supply the reason and expiry (other option: `/platform:update` moves the ids with a 30-day expiry; affects AC-277.5).
- **A5** A valid entry that matches no finding of the audit does not fail it, because the entry may be for the image scan (other option: warn about unused entries; affects AC-277.1).
- **A6** Java honours the list with OWASP Dependency-Check too, so that setting `NVD_API_KEY` does not change what is accepted (other option: only the trivy path; affects AC-277.1).

## Notes for the architect

- `pnpm audit` 11 has no CVE ignore setting; its documented ignore option writes to `pnpm-workspace.yaml`, which the audit must not change.
- `govulncheck` has no ignore option, and its JSON mode exits 0 even with findings, so the verdict has to come from the report. Only a finding whose vulnerable symbol is called fails the gate today.
- trivy reads only the plain `.trivyignore` unless it is given another file, and matches an entry by the one id it reports.
- An entry may carry nested trivy fields such as `paths`; the check skips them. Decide what they mean where the scanner is not trivy.
- The recipe tables in the template guides, the comment at the top of `.trivyignore.yaml` and `docs/templates.md` describe the list as one for image scans. The changelog must name the change in A3 and the release in which the old file stops counting.

## Open questions

- ~~Should ids in a plain `.trivyignore` stop counting at once (A3)?~~ Decided by the user (2026-12-26): warn for one minor release, then stop.

## Changelog

- 2026-12-26 created
- 2026-12-26 priority P1 proposed at the triage
- 2026-12-26 approved
- 2026-12-29 building
- 2026-12-29 done
