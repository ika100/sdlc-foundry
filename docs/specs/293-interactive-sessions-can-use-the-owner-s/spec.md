---
spec_id: 293-interactive-sessions-can-use-the-owner-s
title: Interactive sessions can use the owner's GitHub App
status: done
priority: P2
shape: platform
tracks: [1889]
explored: true
docs: needed
---

# 293 — Interactive sessions can use the owner's GitHub App

## Problem

An interactive Claude Code session uses the person's own `gh` login, so every `gh` and `git` call in it can read and change every repo that person can reach, also those that have nothing to do with the system they work on. A wrong repo name or a misled agent can then open, merge or push something in an unrelated repo. Units of the dispatcher no longer have this reach: since spec 242 they use the owner's GitHub App, with a short-lived token limited to the repos they need. This spec offers the same to interactive sessions, for one system at a time and without changing the commands the person or Claude types. It is a guardrail against mistakes, not a security boundary, because the full login stays on the machine.

## Stories

- As the person who works on a system, I want to limit my sessions in it to that system's repos, so that a mistake cannot change my other repos.
- As that person, I want `gh`, `git` and the platform's commands to work as before in a limited session, so that I have nothing new to learn.
- As that person, I want to see when `cplat` uses my full login, so that I know which steps go beyond the limit.

## Acceptance criteria

- **AC-293.1** Given an owner (user account or organization), when the person runs `cplat platform app setup` in that owner's system repo or cluster repo, then without the platform's GitHub App, after one browser confirmation to create it and one to install it, the owner has one private App named `<owner>-cplat`, installed on selected repos only, with exactly these permissions: Contents, Pull requests and Issues read and write; Metadata, Checks and Actions read. The command prints the App's name and the selected repos. A second run creates no second App and asks for a browser confirmation only when the selection must grow or the App lacks one of these permissions; then it names the missing permissions and opens the GitHub page where the owner grants them. (replaces AC-242.1)
- **AC-293.2** Given an App from before this change whose owner has not granted Checks and Actions read, when a dispatched unit or a CI step uses the App, then it gets its token and works as before this change. `cplat platform doctor` shows a warning, not a failure, that names the missing permissions and `cplat platform app setup`, and `cplat component ship start` does not refuse because of them.
- **AC-293.3** Given a system repo, when the person runs `cplat system github-access limited` in it, then sessions started afterwards on this machine in that system's repos are limited, and the command prints the system and the repos they can reach; `cplat system github-access full` ends this for sessions started afterwards, and `cplat system github-access show` prints the current setting. A system for which it was never set is `full`: its sessions use the person's `gh` login as before.
- **AC-293.4** Given a system set to `limited`, when a session starts in its system repo or a component repo, then one line at the start says `GitHub access: limited to system <system>`. In that session and in every run it starts (a component ship, the repo sessions of a system ship), the usual `gh` commands, `git fetch` and `git push` to github.com (HTTPS or SSH remote) and `cplat pr wait` work with unchanged commands on the system repo and every component repo in `system.yaml`. They use an App token limited to those repos, also after more than 60 minutes, and commits keep the person's git identity and sign-off.
- **AC-293.5** Given a limited session, when a `gh` or `git` command reads a private repo outside the system, or changes any repo outside it, then the command fails with GitHub's error, nothing in that repo changes, and the command is not repeated with the person's login.
- **AC-293.6** Given an owner whose App cannot serve the system (no key on this machine, App uninstalled, a repo of the system not selected, key rejected, a permission of AC-293.1 missing), when the person runs `cplat system github-access limited`, then it changes nothing and exits 1 with one line that names the reason and `cplat platform app setup`. When the same happens later in a limited session, each `gh` or `git` call to GitHub fails with the error line of AC-242.4 and never uses the person's login instead.
- **AC-293.7** Given a limited session, when a `cplat` command reaches one of these steps, then it runs that step alone with the person's full login and prints `using your full GitHub login: <step>` before it: create a repo and set its branch protection; set up the App, its repo selection and its repo credentials; push a `/platform:update` branch that changes workflow files; open a pull request in the cluster repo that lists the system; read the person's login name; file an issue in the platform repo; read or write the private run store. Every other GitHub call of `cplat` uses the App token.
- **AC-293.8** Given the published docs, when a person reads the guide section on the GitHub App, then it shows how to turn limited access on and off, says that it is a guardrail and not a security boundary because the full login stays on the machine, says that it is made for one person and not for teams, tells the owner of an existing App how to grant the two new permissions, and lists what does not work in a limited session: pushing workflow files by hand, reading GitHub Packages with `gh auth token` (also in `devbox run cluster-up`) and `gh api user`; for these the person uses a terminal outside the session.

## Non-goals

- A security boundary: a session that calls the real `gh` by its path, or reads the stored login, still has full access.
- Fine-grained personal tokens: by GitHub's docs they cannot call the Checks API that the CI wait needs.
- Working without the local `cplat` CLI.
- Teams: no setting shared between people, and no enforcement for others who work on the system.
- Limiting anything besides GitHub (cluster, cloud, registries), or sessions started outside the system's repos.
- A Workflows or Packages permission for the App.
- Changing which repos a dispatched unit reaches (AC-242.6).

## Assumptions

- **A1** The owner's GitHub App also gets read access to checks and CI runs (affects AC-293.1, AC-293.2) (decided in explore).
- **A2** The first version is for one person, not for teams (affects AC-293.3, AC-293.8) (decided in explore).
- **A3** The docs call it a guardrail, not a security boundary (affects AC-293.8) (decided in explore).
- **A4** The setting is one command, `cplat system github-access limited|full|show`, run in the system repo and kept on the person's machine outside every repo, because the App's key is there too (other option: a key in `system.yaml`, which needs a pull request and applies to everyone; affects AC-293.3).
- **A5** The setting takes effect for sessions started afterwards; a running session keeps what it started with (other option: switch running sessions too; affects AC-293.3).
- **A6** "The repos of one system" are the system repo and the component repos in its `system.yaml`; the cluster repo is not one of them (other option: include the cluster repo; affects AC-293.4, AC-293.5, AC-293.7).
- **A7** What a limited session does on GitHub (pull requests, comments, merges) shows the App as its author, as for dispatched units; commits still show the person (other option: none with an App installation token; affects AC-293.4).
- **A8** A push to a github.com SSH remote uses the App token too, because the person's SSH key would pass the limit unnoticed (other option: leave SSH remotes unlimited and say so in the docs; affects AC-293.4).
- **A9** Outside the system the person sees GitHub's own error, and the line at the session start explains it (other option: an own message that names the system; affects AC-293.4, AC-293.5).
- **A10** Public repos outside the system stay readable, because GitHub lets any token read them (other option: block them locally; affects AC-293.5).
- **A11** An existing App without the two new permissions keeps working for units and CI, and only limited access needs them (other option: fail until the owner grants them, which would stop running dispatchers; affects AC-293.2, AC-293.6).
- Decided by the user (2026-12-30, stop of spec-293.1): AC-293.1 grants the App Actions read only, but GitHub needs Actions write to rerun or cancel a CI run. Accept that a limited session cannot rerun runs (t10 prints the refusal plus the gh run rerun command to run outside the session), or give the App Actions write? Answer: "accept: AC-293.1 and assumption A1 of the approved spec fix Actions as read only, and the plan follows them. Build t10 as planned."
- Decided by the user (2026-12-31, stop of spec-293.3): cplat quiet test-fast hangs (pid 27102 over 27 min, earlier run 21s; prior session hung 36 min); I cannot inspect or kill the process (ps needs approval). Kill it, rerun with --red on failing tests: test_178_fake_prelude, test_dispatch_app (GIT_TERMINAL_PROMPT), test_172_quiet Answer: "The test runs were not hung: the full suite takes 28-34 min on this machine. I ran it to the end on b10510e0: 21637 passed, 3 timeouts under load, all 3 pass alone; the earlier failures (test_178_fake_prelude, test_172_quiet, test_dispatch_app) are fixed. The new dependency map is recorded, and devbox run test-fast now passes in 31 s (102 tests). Go on with verification and landing."

## Notes for the architect

- Not tested: whether `gh pr checks` works with today's App token in a private repo. It probably needs Checks read, so dispatched units may have this gap already; nobody saw it, because the platform repo is public. Test it early in a private repo with the permissions of AC-293.1. If Checks and Actions read are not enough (for example, commit statuses need their own permission), stop and ask the user, because more access is their decision.
- GitHub refuses a token request that names a permission the owner has not granted, so units and CI must not simply ask for the two new ones (AC-293.2).
- AC-293.1 replaces AC-242.1; the tests of spec 242 that check for exactly four permissions change with it.
- The mechanism of spec 242 (a `gh` in front of the real one, a git credential helper, a token cache) may be reused. How the session gets it is open. The credential helper covers HTTPS remotes only.
- A component ship runs in its own headless session (ADR-113), as do the repos of a system ship (ADR-086); both must inherit the limit. Units of a dispatcher started from a limited session keep their own limit (AC-242.6).
- ADR-156 speaks of CI and dispatcher tokens only; its rule that nothing falls back when minting fails holds here too.

## Open questions

- ~~For which steps may `cplat` use the full login in a limited session? You decided "named steps, such as creating a repo"; the full list is new. (suggested: exactly the list in AC-293.7; without a step on it, the commands that need it fail in a limited session; affects AC-293.7)~~ Answered by the maintainer on 2026-12-30: all seven steps of AC-293.7.

<!-- Priority levels (spec 196) for the product-manager's PRIORITY line: P0 an outage, data loss, a security problem, or something that blocks all other work; P1 a normal bug or feature; the fallback when nothing signals urgency; P2 cosmetic, a convenience, or something with an easy workaround. A reason is "P<n>: <phrase>", one of: P0: outage, data loss, security problem, blocks all other work; P1: normal bug or feature; P2: cosmetic, convenience, easy workaround. -->

## Changelog

- 2026-12-30 created
- 2026-12-30 priority P2 proposed: P2: convenience
- 2026-12-30 open question answered by the maintainer: the full login may be used for exactly the seven steps of AC-293.7
- 2026-12-30 approved
- 2026-12-30 answer to the stop of spec-293.1 approved by the user: "accept: AC-293.1 and assumption A1 of the approved spec fix Actions as read only, and the plan follows them. Build t10 as planned."
- 2026-12-30 building
- 2026-12-31 answer to the stop of spec-293.3 approved by the user: "The test runs were not hung: the full suite takes 28-34 min on this machine. I ran it to the end on b10510e0: 21637 passed, 3 timeouts under load, all 3 pass alone; the earlier failures (test_178_fake_prelude, test_172_quiet, test_dispatch_app) are fixed. The new dependency map is recorded, and devbox run test-fast now passes in 31 s (102 tests). Go on with verification and landing."
- 2026-12-31 done
