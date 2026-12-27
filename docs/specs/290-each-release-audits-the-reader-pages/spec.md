---
spec_id: 290-each-release-audits-the-reader-pages
title: Each release audits the reader pages against its changes
status: approved
priority: P1
shape: platform
docs: needed
---

# 290 — Each release audits the reader pages against its changes

## Problem

A page can pass every docs check and still say something the code contradicts, because the checks read form, links and samples, not meaning. A trial on 2026-12-27 showed the gap: one read-only agent run compared the pages with the changes from v6.1.0 to e997d260 and reported 16 findings. Checked against the code, 15 were right, and 8 came from changes since v6.1.0; `scripts/check-docs.py` passed on the same pages. The run took about 351,000 tokens and 3 minutes 17 seconds. Spec 289 makes a feature PR state its docs decision, but nobody checks whether the pages are then true.

## Stories

As a reader of the guides, I want statements that a release made wrong to be found with that release, so that I do not follow outdated instructions.

As the maintainer, I want the audit to report and never hold up a release, so that a docs error costs a follow-up fix and not a release restart.

As the maintainer, I want the audit measured and dropped if it stops finding real errors, so that it does not become a fixed cost.

## Acceptance criteria

Terms. The *audited pages* are the README, CONTRIBUTING, the guides the docs site publishes, the hand-written site pages and the plugin READMEs. The *range* is the last release tag up to the commit being released. A *finding* is one statement on an audited page that the code contradicts (`WRONG`), or a behaviour change in the range that a page describing that behaviour leaves out (`MISSING`).

- **AC-290.1** Given a release whose changelog content since the last tag has at least one `breaking`, `added` or `changed` entry, when `/platform:release` has opened the release PR, then exactly one audit starts while the PR's CI runs. Given only `fixed` entries, no audit starts and the audit line of AC-290.4 reads `Docs audit: skipped (only fixes)`.
- **AC-290.2** Given an audit, when it ends, then its report names the range and holds for each finding: page and line, the quoted sentence (for `MISSING`, the sentence or heading it belongs under), the contradicting code path and line, `WRONG` or `MISSING`, the PR that caused it or `older`, `proven` or `likely`, and the smallest fix. It also lists the changes checked and found correct, and the audited pages and changes it did not cover. The working tree, branches and GitHub are the same after the audit as before it.
- **AC-290.3** Given a release with an audit in any state (running, done with findings, failed), when the release reaches the merge, the tag or its end, then it does not wait for the audit, and its stops, exit codes and required checks are the same as without one.
- **AC-290.4** Given a release, when it stops at `CONFIRM: merge` or `CONFIRM: tag` or prints `RELEASED:`, then the output has exactly one line starting `Docs audit:` with one of: `running`; `<n> findings, <c> confirmed, <r> rejected, <u> unchecked` and where the report is; `skipped (only fixes)`; `failed (<reason>)`; `not run`. A failed or missing audit is never shown as zero findings, and `not run` also covers a release made without the slash command.
- **AC-290.5** Given a finished audit with findings, when the release session handles the report, then the session, not the audit agent, opens the cited page and code for each finding and records `confirmed` or `rejected` with a one-line reason. A finding whose quote is not on the cited page, or whose code location does not exist, is `rejected`. No page is edited and no issue is proposed for a finding that is not `confirmed`.
- **AC-290.6** Given confirmed findings, when the release has printed `RELEASED:`, then the session shows them, those caused by the range before the `older` ones, and asks once whether to file them. On yes it files one issue with all of them, leaving out those an open audit issue already lists; on no it files nothing. The release session itself changes no page.
- **AC-290.7** Given a release that is resumed or started again, when a finished audit for the same version and commit exists, then its report is used and no second audit runs. When the commit differs, the new audit covers only the changes since the last audited commit, and the earlier findings stay in the report.
- **AC-290.8** Given an audit still running after 10 minutes, then it is stopped and reported as `failed (time limit)`. Every audit that ran records its tokens, duration, findings, confirmed findings and confirmed findings caused by the range. When the last 3 releases with an audit together have fewer than 3 confirmed findings caused by their ranges, or a median above 500,000 tokens per release, then the end of the release recommends removing the audit, with these numbers, and asks whether to file that issue. A failed audit counts with zero findings.

## Non-goals

- Blocking, delaying or restarting a release because of a finding.
- Editing pages, or opening a docs PR, from the release session; a confirmed finding is fixed through the normal fix flow.
- A full audit of every statement on every page. Older errors are reported when met, not searched for.
- Auditing specs, ADRs, the changelog, generated reference pages or other maintainer pages.
- Judging style, readability, links or samples; `scripts/check-docs.py` and the sample runs do that.
- The docs decision on feature PRs (spec 289), and audits in generated repos (spec 261 has their docs step).
- An audit outside a release, such as nightly or per PR.

## Assumptions

- **A1** The audit runs beside the release PR's CI, because that wait is longer than the audit, so findings are normally known before the merge without costing release time (other option: after the tag, when readers may already have the release; affects AC-290.1, AC-290.3).
- **A2** The recommended path is to release and fix the pages afterwards, because a fix merged during the release restarts it. The person can still decline at a stop when a finding is serious (other option: fix before the merge; affects AC-290.3, AC-290.6).
- **A3** The report stays on the releasing machine, outside the working tree, and nothing is posted unasked, because the repository is public and unchecked findings can be wrong (other option: a comment on the release PR; affects AC-290.2, AC-290.4).
- **A4** The release session checks the findings, because it did not write them and is already running (other option: a second agent, at extra cost; affects AC-290.5).
- **A5** Confirmed findings become one issue after the person's yes, because one docs fix covers them and issues are never filed without consent (other option: one issue per finding; affects AC-290.6).
- **A6** A release with only `fixed` entries skips the audit, because a fix normally restores the behaviour the pages describe. A fix that made a page wrong is then met only as an `older` error, if at all (other option: audit every release; affects AC-290.1).
- **A7** The limits are 10 minutes and 500,000 tokens, about three times and 1.4 times the trial. Time stops a run; tokens are judged afterwards and count towards removal (other option: 5 minutes and 400,000 tokens; affects AC-290.8).
- **A8** The removal rule looks at 3 audited releases and asks for at least 3 confirmed findings caused by their ranges, one per release on average; the trial had 8. The person decides on the removal (other option: judge after one release; affects AC-290.8).

## Notes for the architect

- The trial's instructions and report are the starting point; use the same model as the trial, because the limits are derived from it.
- The release command keeps no state file and requires a clean tree. The audit report is evidence and not release state: losing it must only lead to `not run`.
- The release command already tells a fixes-only release apart when it proposes a patch version; use the same rule for the skip.
- The counts for AC-290.8 must outlive one session; the existing run records are the likely home.
- "Read-only" is best enforced by the tools the audit agent gets. It still needs the list of changes and their PRs, which can be prepared for it.
- The list of audited pages is wider than spec 225's reader pages: it adds CONTRIBUTING and the plugin READMEs. Do not widen the list the docs checks and spec 289 use.
- New prompt text needs register entries with reasons, stays within the recorded prompt size and passes the eval gate.

## Open questions

None.

## Changelog

- 2026-12-27 created
- 2026-12-27 priority P1 proposed: P1: normal bug or feature
- 2026-12-27 approved
