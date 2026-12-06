---
spec_id: 229-security-audit-checks-only-the-exported
title: Security audit checks only the exported lock file
status: done
priority: P1
shape: platform
tracks: [1046]
---

# 229 — Security audit checks only the exported lock file

## Problem

The security gate of a generated repo sometimes reports vulnerable packages that the repo's lock file does not hold: packages of the Python that runs the audit (devbox's own, cplat's own environment, an ambient `VIRTUAL_ENV`) or of a virtualenv or site-packages directory lying in the working tree. No dependency bump can clear such a finding, yet the run stops and asks a person for a pin decision that changes nothing in the repo. In week 2026-W47 this caused five code escalations, one platform and one environment escalation (#1046), after the earlier fixes for the Python recipe (#936) and for cplat's own environment (#941) and the pin case in #935. The audit must judge the repo's locked dependencies only, the same way on every machine and in every run.

**Delivered elsewhere:** PR #1252 (merged 2026-12-06, fixes #1244) makes the Python recipe behind both `devbox run audit` and `devbox run deps-findings` (which `cplat deps findings` reads) audit an export of the lock file covering every workspace member's dependencies (members themselves excluded), with the pinned scanner in its own isolated environment, never the ambient, devbox, cplat or `VIRTUAL_ENV` Python, and proves it with tests. The Python environment-leak criteria (former AC-229.1 to AC-229.3) are therefore removed. What remains here: the Java and .NET recipes scanning untracked directories, an unreadable or out-of-date lock file (all three shapes), a defensive check in cplat for findings outside the lock, and the update path for existing repos.

## Stories

As a maintainer shipping a spec unattended, I want the security gate to report only vulnerabilities in what my lock file pins, so that a run never stops for a finding no change to my repo can fix.

As a maintainer, I want `devbox run audit` in my shell, the gate inside a cplat run and CI to reach the same verdict on the same commit, so that a red gate is a real finding wherever I see it.

## Acceptance criteria

- ~~**AC-229.1**~~ withdrawn 2026-12-06: Python audit ignores foreign environments, delivered by PR #1252.
- ~~**AC-229.2**~~ withdrawn 2026-12-06: Python audit reports what the lock pins, delivered and tested by PR #1252.
- ~~**AC-229.3**~~ withdrawn 2026-12-06: Python verdict independent of `VIRTUAL_ENV`, delivered by PR #1252.
- **AC-229.4** Given a Java or .NET service or library repo whose locked or resolved dependencies hold no vulnerable package, and an untracked directory in the working tree holding a Python virtualenv or `node_modules` with a vulnerable package, when `devbox run audit` runs (for Java: the scanner used without an NVD key), then it exits 0 and names no finding, and `cplat deps findings` reports none.
- **AC-229.5** Given a Python, Java or .NET repo whose lock file cannot be read or exported (missing, or out of date with its manifest), when `devbox run audit` or `devbox run deps-findings` runs, then it exits non-zero with one line naming the lock file and the failed step, and audits no other source instead.
- **AC-229.6** Given a dependency report in which a finding names a package that the repo's lock file does not hold, when `cplat deps findings` or the run's patch step reads it, then it fails with `deps-findings failed: <package> is not in the lock file; the audit read more than the lock` and a hint to run `/platform:update`, bumps nothing and asks for no pin decision.
- **AC-229.7** Given an existing Python, Java or .NET repo generated before this change, when `/platform:update` runs, then its `audit` and `deps-findings` recipes behave as in AC-229.4 (Java, .NET) and AC-229.5 without any hand edit.

## Non-goals

- TypeScript, Next.js and Go repos: `pnpm audit --prod` and `govulncheck` already read the lock or module graph only; their recipes stay as they are.
- The container image scan and base-image OS package findings (specs 059, 189).
- Which advisories turn the gate red (thresholds per shape stay as spec 095 describes) and how fixable findings are patched (spec 095).
- Java's OWASP Dependency-Check path with an NVD key, which already scans the resolved Maven dependencies only.
- gitops-app repos, which have no dependency audit.
- Python's audited set and its isolation from the Python that runs the audit, including `devbox run audit` and `cplat deps findings` agreeing across `VIRTUAL_ENV` settings: delivered by PR #1252 with its own tests.

## Assumptions

- ~~**A1** The audited set of a Python repo stays every package the lock file pins, extras and the dev group included, as the export does today (other option: runtime dependencies only; affects AC-229.1, AC-229.2).~~ Revised 2026-12-06: the Python audited set is decided by PR #1252 (every workspace member's dependencies, extras included, members excluded); AC-229.1 and AC-229.2 removed.
- **A2** For Java and .NET the audit reads only the shape's dependency manifests and lock files tracked by git; untracked and ignored directories are never scanned (other option: keep scanning the whole tree and only add skip patterns for known directories; affects AC-229.4).
- **A3** A finding for a package outside the lock file is a platform fault: cplat fails loudly rather than silently dropping the finding, so a leaking recipe is noticed and fixed instead of hidden (other option: drop such findings with a warning and keep the gate green; affects AC-229.6).
- **A4** A lock file that cannot be read fails the audit; there is no fallback to auditing the installed environment (other option: fall back with a warning; affects AC-229.5).
- **A5** "Published advisory" in the tests means a fixed, known-vulnerable package version whose advisory is in the scanner's database at test time, used as a fixture (other option: a mocked scanner database; affects AC-229.4).

## Open questions

None.

<!-- Priority levels (spec 196) for the product-manager's PRIORITY line: P0 an outage, data loss, a security problem, or something that blocks all other work; P1 a normal bug or feature; the fallback when nothing signals urgency; P2 cosmetic, a convenience, or something with an easy workaround. A reason is "P<n>: <phrase>", one of: P0: outage, data loss, security problem, blocks all other work; P1: normal bug or feature; P2: cosmetic, convenience, easy workaround. -->

## Changelog

- 2026-12-03 created
- 2026-12-03 priority P1 proposed: P1: normal bug or feature
- 2026-12-06 amended: Python export/isolation delivered by #1252
- 2026-12-06 approved
- 2026-12-06 building
- 2026-12-06 done
