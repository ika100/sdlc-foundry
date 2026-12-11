---
spec_id: 241-unattended-runs-settle-a-code-scanning
title: Unattended runs settle a code-scanning false positive by restructuring once or dismissing with a recorded reason
status: done
priority: P1
shape: platform
tracks: [1303]
---

# 241 — Unattended runs settle a code-scanning false positive by restructuring once or dismissing with a recorded reason

## Problem

In the weekly retro of 2026-W49 (#1303), three unattended runs stalled on CodeQL alerts that the maintainers judged to be false positives. A `py/clear-text-storage-sensitive-data` alert stayed red after a fix and the run stopped with "needs a decision: dismiss the alert as false positive or restructure" (2 h 52 min). A second run stopped on "no progress: ci: 2 equivalent failures in a row … last: CodeQL" (2 h 50 min). A third run hit a high URL-substring alert in a frozen acceptance test, whose only fix `test-diff` refuses (45 min). The code-scanning check has no Actions log, so the run's failure summary gives the model nothing to read: it guesses, makes equivalent fix attempts and burns rounds, and in the end the maintainers dismissed alerts 40, 46 and 47 by hand. Today no template turns on code scanning. In the platform repo it runs as GitHub's CodeQL default setup, with no workflow file, and a component repo has it only when its owner turns it on.

## Stories

As someone shipping unattended, I want a red code-scanning check to arrive as a list of alerts with rule, severity and location, so that the fix round restructures the flagged code instead of guessing from an empty log.

As someone shipping unattended, I want a known false-positive class to be dismissed by the platform under fixed conditions, with the reason recorded in the PR and the run record and an undo, so that a run does not stop for a decision the rules already made.

As the platform maintainer, I want every other alert to stop the run at once with the alert details and a clear cause, so that I decide with the facts in front of me and no rounds are wasted first.

**Repos:** sdlc-foundry (the platform; the behaviour reaches every repo whose pull requests get a code-scanning check, through `cplat` and the ship land).

## Acceptance criteria

Reading the alerts.

- **AC-241.1** Given an unattended land (`cplat component ship land`, or the land of a dispatcher fix unit) whose red checks include a code-scanning check (a check that GitHub code scanning reports for the PR, such as `CodeQL`), when the land ends red, then the failure summary of that check lists each open code-scanning alert of the PR from that tool, read by cplat through GitHub's code-scanning API, as one line `alert #<number> <rule id> <security severity, else severity> <path>:<line>: <first line of the message>`. Lines are ordered by severity (critical first), then path and line, with at most 20 lines followed by `… and <k> more`. The summary no longer says `log: none` for that check. When the check is red but the PR has no open alert from that tool, the summary says `code scanning: check red, but no open alert on the PR`, and the check is handled like any other red check.
- **AC-241.2** Given a code-scanning check that is red, when GitHub refuses cplat's request to read or to dismiss alerts (HTTP 403 or 404), then the run makes no fix round for that check and escalates with cause `environment`. The reason reads `code scanning: the gh login cannot <read|dismiss> alerts of <owner>/<repo>: it needs the security_events scope (classic token) or Code scanning alerts: read and write (fine-grained token)`.

The first response: one restructure.

- **AC-241.3** Given a red ship land with an open alert whose key (rule id and path) has had no restructure round in this run, and whose file holds none of the spec's frozen acceptance tests (the tests `cplat spec test-diff` guards), when the land reports red, then its output names each such alert under `restructure: <alert line>`. The fix round's brief asks the coder for one change that makes the flagged pattern no longer apply, without a suppression comment and without any change to code-scanning configuration. The round counts toward the 3 fix rounds as today.
- **AC-241.4** Given an alert key that has had its restructure round, when the next land is red and an open alert with the same key is still there (line numbers are ignored, because a restructure moves code), then that alert is equivalent: it gets no second restructure round, and the same land goes on to dismissal (AC-241.5) or escalation (AC-241.7) before any further fix round starts. An alert key that is no longer open counts as progress.

Dismissal by cplat only.

- **AC-241.5** Given a red ship land in which every open code-scanning alert of the PR either has a restructure round still due (AC-241.3) or is eligible for dismissal, and at least one is eligible, when the land handles the red check, then cplat dismisses each eligible alert through GitHub's code-scanning API. An alert is eligible in two cases. (a) It is located in a test file (the platform's test-file pattern, or GitHub's classification `test`), and it is either in a frozen acceptance test file or past its restructure round. Its reason is `used in tests`. (b) It is located in production code, past its restructure round, its rule is on the platform's fixed false-positive list (A3), and its security severity is not `critical`. Its reason is `false positive`. Each dismissal has the comment `dismissed by cplat in run <run id> for <PR>: <condition (a) or (b)>`, at most 280 characters. When only dismissed alerts held the check red, the land waits for the code-scanning check again in the same land, and that red is not recorded as a failed attempt. No alert is ever dismissed with `won't fix`, and no alert is dismissed when any open alert of the PR must be escalated (AC-241.7).
- **AC-241.6** Given an alert that cplat dismissed, then the PR body has a section `Code-scanning alerts dismissed by the run`, with one line per alert: number with link, rule id, severity, `path:line`, reason, condition and the one cplat command that reopens it. The run record holds the same entries under `code_scanning.dismissed`. Running the reopen command, also after the merge, sets the alert back to `open` on GitHub and adds a `reopened` entry with the time to the run record. A failed reopen prints the GitHub error and exits 1.

Escalation and limits.

- **AC-241.7** Given a red ship land with an open alert that is past its restructure round and not eligible (critical severity in production code, a production-code rule not on the list, or a 6th dismissal in the run), or a red dispatcher fix-unit land with any open alert, when the land handles it, then nothing is dismissed and no further fix round starts. The run escalates with cause `decision`, and the reason reads `no progress: ci: code scanning: <n> alert(s) need a decision: #<number> <rule id> <severity> <path>:<line>[, …]` (every alert of AC-241.1, each with its link in the evidence). A ship that already had its restructure round adds `; restructured once`.
- **AC-241.8** Given an open alert in a file holding the spec's frozen acceptance tests, when the run handles it, then it gets no restructure round, no fix round changes that file because of it (`cplat spec test-diff` stays green), and the alert is either dismissed `used in tests` (AC-241.5 a) or escalated (AC-241.7).
- **AC-241.9** Given an unattended session started with the run allowlist (ADR-076), when it runs any `gh api` command whose path names `code-scanning` (reading, dismissing or reopening an alert), then the refused rules refuse it, and the run allowlist check prints the refused pattern. Only cplat reads, dismisses and reopens code-scanning alerts in a run.

## Non-goals

- Changing CodeQL configuration, queries, query suites, severity thresholds or which repos run code scanning, including adding code scanning to a template.
- Dismissing or changing dependency alerts (Dependabot) or secret-scanning alerts; they keep their handling (ADR-034 for dependency findings).
- Dismissing alerts outside an unattended land: on `main`, alerts older than the PR, or alerts a person runs into in an attended session.
- A restructure round inside a dispatcher fix unit, which has no fix rounds; it escalates (AC-241.7).
- Changing the 3-fix-round limit, the equivalent-failure stop of AC-102.9 or the escalation causes themselves.
- A `cplat doctor` check of the code-scanning permission; AC-241.2 reports it when it matters.

## Assumptions

- **A1** The code-scanning handling covers every code-scanning tool that reports a check on the PR, not only CodeQL. Rule-list eligibility (AC-241.5 b) matches only the listed CodeQL rule ids (other option: CodeQL only; affects AC-241.1, AC-241.5).
- **A2** An alert is identified across rounds by its rule id and path, with the line ignored. A second restructure of the same key is never made, so "equivalent" can be checked from the alert list alone (other option: the GitHub alert number, which stays the same only while GitHub tracks the code as the same; affects AC-241.3, AC-241.4).
- **A3** The fixed false-positive list for production code is `py/clear-text-logging-sensitive-data`, `py/clear-text-storage-sensitive-data`, `js/clear-text-logging` and `js/clear-text-storage-of-sensitive-data`: the classes the maintainers dismissed by hand (alerts 46 and 47 print secret names, not values). URL-substring sanitisation is not on the list, because in production code it can be a real bypass; in a test file it is covered by AC-241.5 a. The list is owned by the platform, and a repo cannot extend it (other option: a per-repo list in `.platform/`; affects AC-241.5, AC-241.7).
- **A4** In a test file, any severity may be dismissed `used in tests`, because test code is not shipped (other option: never critical, also in tests; affects AC-241.5).
- **A5** Dismissal is all or nothing per land. If any open alert must be escalated, none is dismissed, so the person sees the whole set (other option: dismiss the eligible ones and escalate the rest; affects AC-241.5, AC-241.7).
- **A6** At most 5 dismissals per run; a 6th alert escalates (other option: no limit; affects AC-241.5, AC-241.7).
- **A7** A dispatcher fix unit never dismisses and escalates on any open alert, because it has no restructure round to try first (other option: dismiss test-file alerts in a fix unit too; affects AC-241.7).
- **A8** The escalation cause is `decision`, and the reason starts with `no progress: ci:` so that it also satisfies AC-102.9 at the same red (other option: cause `code`; affects AC-241.7).
- **A9** The run uses the operator's `gh` login, as for every other GitHub call of a run. Listing and dismissing alerts needs the `security_events` scope on a classic or OAuth token, which the `repo` scope that `cplat doctor` already requires includes, or `Code scanning alerts: read and write` on a fine-grained token, and write access to the repo. The fine-grained platform secrets (`GITOPS_TOKEN`, `ALERTS_TOKEN`, `SYSTEMS_TOKEN`, …) lack that permission and are not used for this (other option: a dedicated token; affects AC-241.2).
- **A10** A test file is recognised by the platform's existing test-file pattern (the one the recovery snapshot uses) or GitHub's `test` classification of the alert location (other option: the pattern only; affects AC-241.5).

## Notes for the architect

- CodeQL runs in the platform repo as GitHub's default setup: there is no workflow file in `.github/workflows` and none in `templates/*/.github/workflows`. The check therefore has no Actions log, which is why the summary today says `log: none`. The alerts of a PR come from `GET repos/{owner}/{repo}/code-scanning/alerts?pr=<n>&state=open` (fields `rule.id`, `rule.security_severity_level`, `rule.severity`, `most_recent_instance.location`, `most_recent_instance.classifications`). Dismiss and reopen are `PATCH …/alerts/<number>` with `state=dismissed`, `dismissed_reason` (`false positive`, `used in tests`; never `won't fix`) and `dismissed_comment` (at most 280 characters), or with `state=open`. Whether a dismissal turns the PR check green without a new analysis needs a check against a test repo. The maintainers' answer in spec 235 merged main to let CodeQL run again.
- AC-241.5 narrows AC-102.9 without superseding it: a red that only dismissed alerts held is resolved inside the land, so the stage did not fail. The same pattern as `cplat deps patch` (ADR-034) applies: a narrow automatic action, recorded in the PR body and the run record.
- ADR-144 says a `false alarm` verdict never passes a refused gate. Here the verdict is not the model's: cplat applies conditions the user approved with this spec. An ADR like ADR-034 should record that, and a hard-rule register entry "code-scanning alerts are dismissed only by cplat" should be enforced by the run allowlist's refused rules (AC-241.9).
- `ship-land-red.md` needs a branch for the code-scanning check next to the security check, and the coder brief needs the `restructure:` lines.

## Open questions

- ~~May cplat dismiss code-scanning alerts on its own in an unattended run, under the conditions of AC-241.5 (security: it lifts a security gate without a person, unlike ADR-144's "only the person overrules")? (suggested: yes, with exactly those conditions, recorded in the PR and the run record and reopenable, with an ADR like ADR-034; affects AC-241.5, AC-241.6)~~ Answered 2026-12-07 by the maintainer: yes, under exactly the conditions of AC-241.5, recorded and reopenable (AC-241.6), with an ADR like ADR-034.
- ~~Is the production-code false-positive list of A3 right: the two clear-text rule families for Python and JavaScript, without URL-substring sanitisation, and owned by the platform only? (suggested: yes; affects AC-241.5, AC-241.7)~~ Answered 2026-12-07 by the maintainer: yes, the list of A3 as written.


<!-- Priority levels (spec 196) for the product-manager's PRIORITY line: P0 an outage, data loss, a security problem, or something that blocks all other work; P1 a normal bug or feature; the fallback when nothing signals urgency; P2 cosmetic, a convenience, or something with an easy workaround. A reason is "P<n>: <phrase>", one of: P0: outage, data loss, security problem, blocks all other work; P1: normal bug or feature; P2: cosmetic, convenience, easy workaround. -->

## Changelog

- 2026-12-07 created
- 2026-12-07 priority P1 given by you
- 2026-12-07 open questions answered by the maintainer: cplat may dismiss under AC-241.5; the A3 list stands
- 2026-12-07 approved
- 2026-12-11 building
- 2026-12-11 done
