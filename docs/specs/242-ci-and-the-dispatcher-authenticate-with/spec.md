---
spec_id: 242-ci-and-the-dispatcher-authenticate-with
title: CI and the dispatcher authenticate with a GitHub App instead of personal tokens
status: done
priority: P1
shape: platform
tracks: [1366]
---

# 242 — CI and the dispatcher authenticate with a GitHub App instead of personal tokens

## Problem

CI and unattended runs reach other repos with fine-grained personal tokens that a person creates and stores repo by repo:
`GITOPS_TOKEN` in component repos (pin-dev), `SERVICE_REPOS_READ_TOKEN` and `ALERTS_TOKEN` in the gitops-app,
`SYSTEMS_TOKEN` in the cluster repo and `PACKAGES_READ_TOKEN` in repos with private dependencies. Each has its own
`gh secret set` fix in `cplat platform doctor` or the cluster guide, and each expires on its own date; spec 235 warns
14 days ahead, but a person still renews five kinds of token per system, and a missed one stops a journey or a dispatched
run (journey 36 waited 141 minutes for a new `GITOPS_TOKEN`). A GitHub App, installed once per owner, hands out
short-lived installation tokens limited to the repos a step needs, so nothing expires that a person must renew. ADR-150
records what the free plan allows: the App needs one browser confirmation to create and one to install, and org secrets
never reach private repos, so the App's credentials must be repo secrets.

## Stories

- As the person who owns a system, I want to create and install one GitHub App for my user account or organization in
  one command, so that I stop creating, storing and renewing a token per repo.
- As that person, I want CI steps that reach other repos to get a short-lived token limited to those repos, so that a
  leaked token is worth little and nothing expires on me.
- As that person, I want my existing tokens to keep working until I switch a repo over, so that `/platform:update`
  breaks no running system.
- As the person who runs the dispatcher, I want dispatched runs to authenticate through the App, so that a run is not
  stopped by an expired personal token.
- As the person reading `doctor`, I want one check that says whether the App is installed and selects this repo, so that
  I see the one fix instead of a list of token secrets.

## Acceptance criteria

- ~~**AC-242.1**~~ superseded by AC-293.1 on 2026-12-30: Given an owner (user account or organization) without the platform's GitHub App, when the person runs
  `cplat platform app setup` in that owner's gitops-app or cluster repo, then after one browser confirmation to create
  the App and one to install it, the owner has one private App named `<owner>-cplat` with exactly the permissions
  Contents read and write, Pull requests read and write, Issues read and write and Metadata read, installed on selected
  repos only, and the command prints the App's name and the selected repos; a second run for the same owner creates no
  second App and asks for no browser confirmation unless the selection must grow.
- **AC-242.2** Given the App installed, when `cplat platform app setup` runs in a gitops-app repo (or a cluster repo),
  then the installation selects that repo and every repo named in its `system.yaml` files (or `cluster.yaml`), adding
  missing ones and removing none, and each selected repo whose CI mints a token holds the repo variable
  `PLATFORM_APP_ID` and the repo secret `PLATFORM_APP_PRIVATE_KEY`, set at repo level, never as an organization secret;
  the command lists per repo `selected`, `credentials set` or the failure with its fix, and the private key is never
  printed.
- **AC-242.3** Given a repo holding `PLATFORM_APP_ID` and `PLATFORM_APP_PRIVATE_KEY`, when a workflow step runs that used
  a replaced token (pin-dev: the gitops-app, Contents and Pull requests write; the Service-ref check: the component repos
  of `system.yaml`, Contents read; the alert poll: the same repos, Issues write; the systems check: the system repos of
  `cluster.yaml`, Contents read; the install and image build that read private wheels from release assets: the owner's
  wheel repos, Contents read), then the step uses an installation token minted in that run for only those repos and
  permissions, it expires within 60 minutes, the step's outcome equals the outcome with a valid personal token, the old
  token secret is not used even when still set, and no token or key value appears in the log; a read from a GitHub
  Packages registry (npm, Maven, NuGet) in an install or image build keeps using `PACKAGES_READ_TOKEN` exactly as
  before, because those registries accept no installation token (replaces AC-098.10).
- **AC-242.4** Given a repo holding the App credentials, when minting the token fails (App uninstalled, repo not
  selected, key rejected, permission missing), then the step fails with one error line `GitHub App cannot mint a token
  for <owner/name>: <reason>; run cplat platform doctor in <owner/name>` and makes no request with another credential.
- **AC-242.5** Given a repo that holds a replaced token secret and no App credentials, when its workflows run after `/platform:update` brings this change, then each step uses that token exactly as before, with the same outcome, notices and 401 line (guard)
- **AC-242.6** Given an owner whose App was set up and a dispatcher host where `cplat platform app setup` stored the
  owner's key, when the dispatcher starts a unit, then the unit's GitHub calls and pushes authenticate with an
  installation token limited to the unit's repo and the gitops-app linked in its `.platform-app.yml`, renewed at least 10
  minutes before expiry so a unit longer than 60 minutes is not stopped by it, while commits keep the person's git
  identity and sign-off; without a stored key the dispatcher uses the person's `gh` login as today.
- **AC-242.7** Given a repo of an owner with the App set up, when `cplat platform doctor` (or `cplat component ship
  start`) runs, then doctor shows one check `github app` that is OK naming the App and that the repo is selected, or fails
  naming the first of: credentials missing in this repo, repo not selected, key rejected, permission missing, each with
  the `cplat platform app setup` fix, and ship start refuses only on that failure; a missing replaced token secret is
  then not reported, and a replaced token secret still set is a warning `<SECRET> is replaced by the GitHub App: gh
  secret delete <SECRET> -R <owner/name>`; in a repo without App credentials, missing replaced secrets are reported as
  before under the same conditions (fail for `GITOPS_TOKEN`, with ship start refusing, and for `PACKAGES_READ_TOKEN`;
  warn for `SERVICE_REPOS_READ_TOKEN` and `ALERTS_TOKEN`), each with its `gh secret set` fix and a second line naming
  `cplat platform app setup`; `PACKAGES_READ_TOKEN` counts as a replaced secret only in a repo whose private
  dependencies are release-asset wheels alone: in a repo that reads a GitHub Packages registry (npm, Maven, NuGet),
  with or without App credentials, doctor reports `PACKAGES_READ_TOKEN` as before (missing: the failure with its `gh
  secret set` fix alone; set: OK, without the warning) (replaces AC-077.4, AC-092.25, AC-098.16, AC-104.12).
- **AC-242.8** Given a holder repo with the App credentials, when its daily token check runs, then it mints a token and
  makes one request against a repo each replaced secret had to reach; a failure keeps exactly one open issue `[auto]
  GitHub App cannot reach <owner/name> (<reason>)` with label `platform-token` and a `Signature: token:<hash>` line,
  updated in place, closed with a comment once minting works again, and the check run is red while it fails.

## Non-goals

- The Claude sign-in (`CLAUDE_CODE_OAUTH_TOKEN`) and every non-GitHub credential (registry, cloud, cluster).
- `RETRO_GH_TOKEN` in the run store: it writes issues to the platform repo, which another owner's App cannot reach.
- Deleting old token secrets: `doctor` names the command, the person runs it.
- Creating the App without a browser: GitHub offers no API for it (ADR-150).
- Organization secrets or variables, rulesets and domains (ADR-150).
- Reporting secrets that are set but never delivered to CI in general: that is spec 243.

## Assumptions

- **A1** `GITOPS_TOKEN` is replaced too, beside the four tokens the issue names, because it is the same kind of
  expiring per-repo token and caused the longest stop (other option: only the four named; affects AC-242.3, AC-242.5,
  AC-242.7, AC-242.8).
- **A2** The App is named `<owner>-cplat` and the command is `cplat platform app setup`, run in a gitops-app or cluster
  repo (other option: a name the person types, a command per repo; affects AC-242.1, AC-242.2).
- **A3** The App id is the repo variable `PLATFORM_APP_ID` and the key the repo secret `PLATFORM_APP_PRIVATE_KEY` (other
  option: both as secrets, or environment secrets; affects AC-242.2, AC-242.3).
- **A4** Setup adds repos to the installation's selection and never removes one, so a repo selected by hand keeps working
  (other option: the selection is set to exactly the named repos; affects AC-242.2).
- **A5** A token is minted per step that needs it, with GitHub's maximum lifetime of 60 minutes; the dispatcher renews 10
  minutes before expiry (other option: one token per job; affects AC-242.3, AC-242.6).
- **A6** App credentials win over an old token secret, and nothing falls back to the old token when minting fails, so a
  broken App is seen at once instead of hidden (other option: fall back to the old secret; affects AC-242.3, AC-242.4).
- **A7** A replaced token secret still set is a doctor warning, and the daily token check keeps checking it until it is
  deleted, which leaves AC-235.1 unchanged (other option: skip it in the token check; affects AC-242.7, AC-242.8).
- ~~**A8** Private package reads (GitHub Packages and release-asset wheels) move to the App (other option: keep `PACKAGES_READ_TOKEN`; affects AC-242.3, AC-242.7).~~
  Revised 2026-12-11: wheels from private release assets move to the App (Contents read); npm, Maven and NuGet registry
  reads keep `PACKAGES_READ_TOKEN` (a classic token with `read:packages`), because GitHub Packages registries do not
  accept a GitHub App installation token; AC-242.1, AC-242.3, AC-242.7.

## Notes for the architect

- The GitHub Packages registries (npm, Maven, NuGet) do not accept an App installation token, only a classic token with
  `read:packages`; planning stopped on this and the spec was amended on 2026-12-11 (A8, AC-242.3). Do not work around
  it: registry reads stay on `PACKAGES_READ_TOKEN`, and only release-asset wheels are read with the App (Contents
  read).
- On the free plan org secrets are accepted but not delivered to private repos (ADR-150); repo and environment secrets
  are.
- AC-242.3 and AC-242.7 replace AC-098.10, AC-077.4, AC-092.25, AC-098.16 and AC-104.12: in the same change mark each
  `superseded by` with a Changelog line in specs 077, 092, 098 and 104, or `cplat spec check` refuses. AC-077.2 (deploy
  names the pin-dev step) stays true with the App.
- Spec 243 (secrets that never reach CI) is written in parallel: the `github app` check should use its delivery test
  rather than a second one.

## Open questions

- ~~The App's private key becomes a repo secret in every repo whose CI mints a token, so anyone with write access to one of those repos could mint tokens for every selected repo of the owner. Accept that? (suggested: yes, for repos of one owner; each step's token is still limited to its repos and permissions; affects AC-242.2, AC-242.3)~~ Answered by the maintainer on 2026-12-09: yes, as suggested.
- ~~Which access does the App get? (suggested: a private App installable only on its owner, on selected repos, with Contents, Pull requests and Issues read and write, Packages and Metadata read; affects AC-242.1, AC-242.3)~~ Answered by the maintainer on 2026-12-09: yes, as suggested. Revised 2026-12-11: without Packages read, because GitHub Packages registries do not accept a GitHub App token (AC-242.1).
- ~~May dispatched runs act on GitHub as the App (pull requests, comments and merges show the App, not the person), with the key stored on the dispatcher host in a file readable only by the person, outside every repo? (suggested: yes; commits keep the person's git identity and sign-off; affects AC-242.6)~~ Answered by the maintainer on 2026-12-09: yes, as suggested.

<!-- Priority levels (spec 196) for the product-manager's PRIORITY line: P0 an outage, data loss, a security problem, or something that blocks all other work; P1 a normal bug or feature; the fallback when nothing signals urgency; P2 cosmetic, a convenience, or something with an easy workaround. A reason is "P<n>: <phrase>", one of: P0: outage, data loss, security problem, blocks all other work; P1: normal bug or feature; P2: cosmetic, convenience, easy workaround. -->

## Changelog

- 2026-12-09 created
- 2026-12-09 priority P1 given by you
- 2026-12-09 open questions answered by the maintainer: all as suggested
- 2026-12-09 approved
- 2026-12-11 draft: amend: GitHub Packages registries do not accept a GitHub App token; registry reads keep PACKAGES_READ_TOKEN
- 2026-12-11 amended after the plan stop: GitHub Packages registries do not accept a GitHub App token; A8, AC-242.1, AC-242.3 and AC-242.7 changed; approved by the user
- 2026-12-11 approved
- 2026-12-12 building
- 2026-12-12 done
- 2026-12-30 AC-242.1 superseded by AC-293.1 (spec 293: the App also reads checks and CI runs)
