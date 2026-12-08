---
spec_id: 235-platform-tokens-warn-before-they-expire
title: Platform tokens warn before they expire and name themselves on a 401
status: done
priority: P1
shape: platform
tracks: [1262]
---

# 235 — Platform tokens warn before they expire and name themselves on a 401

## Problem

The platform asks people to create fine-grained GitHub tokens and store them as repo secrets: `GITOPS_TOKEN` in component
repos linked to a gitops-app (spec 077), `SERVICE_REPOS_READ_TOKEN` (spec 098) and `ALERTS_TOKEN` (spec 092) in the
gitops-app repo, `SYSTEMS_TOKEN` in the cluster repo (spec 125) and `RETRO_GH_TOKEN` in the run store (spec 090). These
tokens expire (30 days by default), and `cplat platform doctor` checks only that they exist; for `GITOPS_TOKEN` it even
reports "set (or not readable with this token)". When one expires, work stops without warning: in journey 36 an expired
`GITOPS_TOKEN` made pin-dev fail with a 401 and the run waited 141 minutes for a new token; the weekly retro failed on
2026-11-30 and 2026-12-06 with `Bad credentials (HTTP 401)`, so there was no W48 retro (#1262). A secret's value cannot be
read from outside its repo, so the warning has to come from the repo that holds it.

## Stories

- As the person who owns a system, I want an issue two weeks before a platform token expires, naming the secret and the
  exact command that renews it, so that I renew it before a ship, promotion or retro trips over it.
- As that person, I want `doctor` and `/platform:next` to show an expired or expiring token first, so that I see it without
  reading every repo's issues.
- As the person reading a failed CI run, I want a 401 on a platform token to say which secret was rejected, so that I do
  not have to decode `Bad credentials`.

## Acceptance criteria

- **AC-235.1** Given a repo that holds a platform token (a component repo linked to a gitops-app: `GITOPS_TOKEN`; a
  gitops-app repo: `SERVICE_REPOS_READ_TOKEN` and `ALERTS_TOKEN`; a cluster repo: `SYSTEMS_TOKEN`; the run store:
  `RETRO_GH_TOKEN`), when the repo is created from its template, updated with `/platform:update`, or (run store) set up
  again with `cplat runs init`, then it has a token check that runs every day at 05:00 UTC and on manual start, and makes
  one authenticated GitHub request per secret it holds against a repo that token must reach; a secret that is not set is
  skipped with a notice in the run log, and files nothing.
- **AC-235.2** Given a token whose GitHub response carries an expiry date 14 days or fewer ahead, when the token check
  runs, then the holding repo has exactly one open issue for that secret titled `[auto] <SECRET> expires on <YYYY-MM-DD>`,
  and the check run succeeds.
- **AC-235.3** Given a token that GitHub rejects (HTTP 401, or HTTP 403 that is not a rate limit), when the token check
  runs, then the holding repo has exactly one open issue for that secret titled `[auto] <SECRET> was rejected by GitHub
  (HTTP <code>)` at once, whatever its expiry date, and the check run is red.
- **AC-235.4** Given an open token issue for a secret, when the check runs again and finds the same or another problem
  with that secret, then no second issue is created: the existing issue's title and body are updated to the current state
  and it gets one comment only when the state changed (expiring to rejected, or a new expiry date); each token issue
  carries the line `Signature: token:<16 lowercase hex characters>` derived from the repo and the secret name, and the
  label `platform-token`.
- **AC-235.5** Given an open token issue, when the check finds the token accepted and either without expiry or expiring
  more than 14 days ahead, then the issue gets one comment `Renewed: <SECRET> is valid until <YYYY-MM-DD>` (or `has no
  expiry`) and is closed.
- **AC-235.6** Given any token issue, filed in a private or a public repo alike, when it is read, then its body names the secret, the holding repo as `owner/name`,
  the state (expiry date and days left, or the HTTP status and when it was seen), the permissions the token needs (the same
  text as doctor's fix for that secret) and the exact command `gh secret set <SECRET> -R <owner/name>`; no token value and
  no part of one appears in the issue, its comments or the check's log.
- **AC-235.7** Given an open `platform-token` issue in the repo (in the platform repo with a configured run store: in the
  run store), when `cplat platform doctor` runs, then it shows a check `secret <SECRET>` that fails for a rejected token
  and warns for an expiring one, each with the issue URL and the `gh secret set` fix; when the secret is set and no such
  issue is open, the check reads `set; no expiry warning open` instead of "set (or not readable with this token)"; and
  when `cplat next` runs, an open token issue is shown in the first group, together with a stopped run, a stuck run or a
  reached daily budget, so that the screen order is: a stopped run, a stuck run, a reached daily budget or an expired or
  expiring platform token; specs to answer or approve; new issues to triage; a release or promotion that is ready; within
  a group the oldest first; every other waiting item is one line `Also waiting:` with a count per kind; an item that was
  notified shows its age (`waiting 42 min`) (replaces AC-192.3).
- **AC-235.8** Given a platform workflow step that uses a platform token (pin-dev in a component repo, the Service-ref
  check and the alert poll in a gitops-app repo, the systems check in a cluster repo, the retro in the run store), when
  GitHub answers it with HTTP 401, then the step's log has one error line `<SECRET> was rejected by GitHub (expired or
  invalid): renew it with gh secret set <SECRET> -R <owner/name>`, and the step's exit status is the same as without this
  line.

## Non-goals

- Replacing the tokens by a GitHub App with installation tokens (proposed as a follow-up spec).
- Renewing or rotating tokens automatically; the person creates the new token.
- Checking every permission a token needs; the check makes one request against one repo the token must reach.
- Expiry of non-GitHub credentials (the Claude credential in the run store, registry or cloud credentials).
- Checking the local `gh` login of the person's machine.
- Notifications other than the issue, `doctor` and `/platform:next`.

## Assumptions

- **A1** Warn 14 days before expiry, as the issue proposes (other option: 7 days; affects AC-235.2, AC-235.5).
- **A2** The check runs daily at 05:00 UTC, an hour before the Monday retro, and can be started by hand (other option:
  weekly; affects AC-235.1).
- **A3** An expiring token keeps the check run green and a rejected token turns it red, so that red means "broken now"
  (other option: red for both; affects AC-235.2, AC-235.3).
- **A4** A secret that is not set is skipped by the check, because doctor's presence checks already report it (other
  option: an issue for a missing secret; affects AC-235.1).
- **A5** Token issues reuse spec 088's signature line with the new kind `token`, carry the label `platform-token` and not
  `triage`, because they are an operations chore that needs no routing (other option: label `triage` so they pass through
  `/shared:triage`; affects AC-235.4, AC-235.7).
- **A6** The issue is closed automatically once the check sees a renewed token (other option: the person closes it;
  affects AC-235.5).
- **A7** Doctor fails for a rejected token and only warns for an expiring one (other option: fail for both; affects
  AC-235.7).
- **A8** `/platform:next` ranks a token problem with stopped runs and a reached budget, because it blocks ships,
  promotions and the retro (other option: a group of its own after approvals; affects AC-235.7).
- **A9** Doctor and `/platform:next` look for token issues in the current repo only (the run store for the platform repo);
  a component's view does not read the gitops-app's or cluster's issues (other option: also read the linked gitops-app
  repo; affects AC-235.7).
- **A10** The CI 401 message is added to the existing steps without changing whether they fail or warn (other option:
  every 401 on a platform token fails the step; affects AC-235.8).
- Decided by the user (2026-12-07, stop of spec-235.1): Change test_235_templates.py:162 to compare against autoissue.default_repo() (as test_retro_setup does) instead of the literal acme/platform? Answer: "Approved: fix the acceptance test, not the code. In tests/cplat/test_235_templates.py::test_runs_init_adds_the_token_workflow_to_a_new_store add monkeypatch.setenv('CPLAT_FEEDBACK_REPO', 'acme/platform') before runs.main; keep the assertion. The code (autoissue.default_repo(), as the retro workflow does) stays."
- Decided by the user (2026-12-07, stop of spec-235.2): May the token Fix: and Your part: lines in cplat next exceed 80 columns (exempt from wrapping, AC-235.7 pins them contiguous), or should the tests/design wording change to fit 80? Answer: "AC-192.9 stays (no screen line wider than 80). Approved test change: the AC-235.7 tests in tests/cplat/test_235_read_side.py join wrapped lines (collapse newline + indentation to one space) before matching the 'Fix: ... then: gh secret set ...' and 'Your part: renew the token ...' strings; the screen wraps those lines at 80 columns with the same words. No other assertion changes."
- Decided by the user (2026-12-07, stop of spec-235.4): Dismiss alerts 46 and 47 as false positives in code scanning (names, not values), then land? Answer: "CodeQL alerts 46 and 47 are dismissed as false positives (they print secret names, never values), on the user's decision. Land again: merge main (ADR index and backlog conflicts are resolved by land), let CI and CodeQL rerun, merge."
- Decided by the user (2026-12-07, stop of spec-235.4): Or allow a third round that prints from a constant table / moves the prints into check()? Answer: "No third round: the alerts are dismissed, keep the code as it is."

## Notes for the architect

- GitHub reports a token's expiry in the `GitHub-Authentication-Token-Expiration` response header, only for tokens that
  expire; a missing header means no expiry.
- The check needs issue write access in its own repo only, which the workflow's built-in token gives; the platform token is
  used only for the one test request.
- AC-235.7 replaces AC-192.3: in the same change AC-192.3 in spec 192 must be marked `superseded by AC-235.7` with a
  Changelog line there, or `cplat spec check` refuses.

## Open questions

- ~~May a token issue be filed in a public repo, where anyone can see that a named secret expires on a date or was
  rejected?~~ Answered 2026-12-06: yes, also in a public repo; the issue holds the secret's name, the date and the fix,
  never a value; see AC-235.6.

<!-- Priority levels (spec 196) for the product-manager's PRIORITY line: P0 an outage, data loss, a security problem, or something that blocks all other work; P1 a normal bug or feature; the fallback when nothing signals urgency; P2 cosmetic, a convenience, or something with an easy workaround. A reason is "P<n>: <phrase>", one of: P0: outage, data loss, security problem, blocks all other work; P1: normal bug or feature; P2: cosmetic, convenience, easy workaround. -->

## Changelog

- 2026-12-06 created
- 2026-12-06 priority P1 given by you
- 2026-12-06 amended: open question answered (token issues are filed in public repos too, holding name, date and fix, never a value; AC-235.6)
- 2026-12-06 approved
- 2026-12-06 building
- 2026-12-07 answer to the stop of spec-235.1 approved by the user: "Approved: fix the acceptance test, not the code. In tests/cplat/test_235_templates.py::test_runs_init_adds_the_token_workflow_to_a_new_store add monkeypatch.setenv('CPLAT_FEEDBACK_REPO', 'acme/platform') before runs.main; keep the assertion. The code (autoissue.default_repo(), as the retro workflow does) stays."
- 2026-12-07 answer to the stop of spec-235.2 approved by the user: "AC-192.9 stays (no screen line wider than 80). Approved test change: the AC-235.7 tests in tests/cplat/test_235_read_side.py join wrapped lines (collapse newline + indentation to one space) before matching the 'Fix: ... then: gh secret set ...' and 'Your part: renew the token ...' strings; the screen wraps those lines at 80 columns with the same words. No other assertion changes."
- 2026-12-07 done
- 2026-12-07 answer to the stop of spec-235.4 approved by the user: "CodeQL alerts 46 and 47 are dismissed as false positives (they print secret names, never values), on the user's decision. Land again: merge main (ADR index and backlog conflicts are resolved by land), let CI and CodeQL rerun, merge."
- 2026-12-07 answer to the stop of spec-235.4 approved by the user: "No third round: the alerts are dismissed, keep the code as it is."
