---
spec_id: 298-unattended-runs-refresh-stale-gate
title: Unattended runs refresh stale gate samples
status: done
priority: P1
shape: platform
tracks: [1603]
docs: needed
---

# 298 — Unattended runs refresh stale gate samples

## Problem

The gate tests of spec 236 compare against samples captured from a real GitHub run. The samples go stale whenever the CI workflow of the service-python template changes. A recorded restamp is enough when the change touches no scan, upload or artifact line. Any other change needs a real capture: a temporary repository rendered from the branch, a run on `main`, a release tag, and then the removal of the repository.

An unattended run cannot do this today, so it stops and waits for a person. Spec 255 stopped twice for it (3 runs in 42 minutes, 3 runs in 59 minutes). Spec 280 stopped on 2026-12-30, because its session was refused the `gh` calls and had no run store setting. Both times a person's session did the same steps by hand.

## Stories

As the person who runs the dispatcher, I want an unattended run to refresh the gate samples itself, so that a change to a template's CI workflow does not wait for me.

As that person, I want to know at the start of a run when the capture will need me, so that I am asked once and not twice.

As the owner of the GitHub account, I want every temporary repository removed, also after a crash, so that no leftovers collect in my account.

## Acceptance criteria

"The workflow" is the CI workflow of the service-python template. "The refresh" is `cplat platform gate-samples refresh`, run in the platform repo.

Capturing.

- **AC-298.1** Given samples that need a real capture, when the refresh runs, then it renders the service-python template from the checkout's current commit into a new private repository in the account set for captures, whose CI jobs all run on the self-hosted runner set for captures and use no paid GitHub Actions minutes, captures the samples from a `main` run that reused a pull request's image and from the run of the tag `v0.1.0`, commits only the sample files and their manifest with sign-off, prints one line that names the number of samples and says that the repository is removed, and exits 0. After it the freshness check of AC-236.7 passes, and no sample names the account, the repository or a person.
- **AC-298.2** Given samples that match the workflow, when the refresh runs, then it changes nothing and exits 0. Given a workflow change that a restamp accepts, then it restamps the samples with a recorded reason, commits the manifest and exits 0. In both cases it creates no repository.
- **AC-298.3** Given a refresh that created a repository, when it ends by success, by an error, by an interrupt or terminate signal, or by its time limit of 90 minutes, then the repository and the container images published from it are removed before the command exits. When a removal fails, one `WARNING:` line names what is left and the command that removes it.
- **AC-298.4** Given a refresh that was killed before it could remove its repository, when `cplat platform gate-samples leftovers` runs, then it lists each leftover with its age. The next refresh removes every leftover older than 3 hours, with its images and without asking, before it creates a new repository. Only a repository that has both the refresh's name pattern and the marker the refresh wrote when it created it counts as a leftover; no other repository is ever listed or removed.
- **AC-298.5** Given a template whose CI fails in the temporary repository, when the refresh runs, then the committed samples stay unchanged, the failed job's log is kept on the machine, and the command exits 1 with one line that names the failed job and the log. An unattended run treats this as a defect of its branch and fixes it, and does not report it as a missing right.

Rights.

- **AC-298.6** Given a machine where a capture is not possible (no account or no self-hosted runner set for captures, a login that may not create or remove repositories or remove their images, GitHub not reachable), when the refresh or `cplat platform gate-samples refresh --check` runs, then it creates nothing and exits 3 with one line `cannot capture here: <reason>; a person runs: cplat platform gate-samples refresh`. A capture whose first job gets no runner within 15 minutes ends the same way, after the removal of AC-298.3. `--check` exits 0 when a capture is possible, and never creates a repository.
- **AC-298.7** Given a dispatched unit whose GitHub calls use the App token of AC-242.6, when the refresh runs in it, then only the refresh's own calls that create, push to, read and remove its temporary repository, that repository's images and its leftovers use the person's login, and it prints `using your full GitHub login: capture gate samples in <owner/name>` before the first one. Every other GitHub call of the unit keeps its App token, and no token appears in the output.

Unattended runs.

- **AC-298.8** Given a spec whose plan has a task that changes the workflow, when its unattended build starts, then it runs the check of AC-298.6 before the first task. When a capture is possible, the build runs the refresh by itself after the last task that changes the workflow and before the verification, without asking a person. When it is not possible, the run names the capture as a person's step at once, with its reason and command, still builds every task, and stops for it once, before the verification. After the person's capture it goes on, and asks again only when a later change to the workflow needs another real capture.
- **AC-298.9** Given a land conflict in the gate samples manifest, when the re-plan runs, then main's version is taken, no task is reopened for it, and the refresh runs after the reopened tasks are built: it restamps the samples with a recorded reason, or captures them when the restamp is refused. The run stops and says so only when the refresh exits 3. (replaces AC-266.9)

## Non-goals

- Proving a spec's own criteria on a real GitHub run, such as the attestation checks of spec 280 on a public repository. Such a step stays a task or a person's step of that spec.
- New permissions for the GitHub App, or a wider token for a unit's session.
- Samples from other templates than service-python, or a change to which samples exist.
- Changing which workflow changes a restamp accepts.
- Refreshing the samples in CI or on a schedule.
- The refresh in generated repos: only the platform repo has gate samples.

## Assumptions

- **A1** The capture is one `cplat` command, because unattended sessions in this repo may already run `cplat`, while their own `gh` calls to create or delete a repository are refused (other option: allow those `gh` calls in the settings; affects AC-298.1, AC-298.8).
- **A2** The refresh does not read the run store. The two samples that come from run records keep their content and get the new workflow hash with a recorded reason, because the workflow does not produce them. So a missing run store setting no longer stops a capture (other option: read them again when a run store is set; affects AC-298.1, AC-298.6).
- **A3** The samples come from the path where main reuses the pull request's image, as the current ones do, and the view of a run still in progress is captured too (other option: a full main run only, which is faster but loses the reuse names; affects AC-298.1).
- **A4** The time limit is 90 minutes, the wait for a runner 15 minutes, and a leftover is removed after 3 hours, so that a capture running in parallel is never removed (other option: shorter limits; affects AC-298.3, AC-298.4, AC-298.6).
- **A5** The refresh commits the samples itself, as the restamp of a land re-plan does today (other option: leave them uncommitted; affects AC-298.1, AC-298.2).
- **A6** A failed removal is a warning and does not make a good capture fail, because the next refresh removes the leftover (other option: exit 1; affects AC-298.3, AC-298.4).
- **A7** When a capture is not possible, the run still builds all tasks and then stops once, because the capture needs the finished workflow (other option: stop before the first task; affects AC-298.8).
- **A8** AC-266.9 is replaced, because otherwise a land conflict would still stop for a capture the run can now make (other option: keep the stop there; affects AC-298.9).
- **A9** (decided by the user, 2026-12-31) The refresh may use the person's full GitHub login inside an unattended unit, in this command only, to create, push to, read and remove its own temporary repository. No other step gets the login, and the App gets no new permissions. This is an exception to AC-242.6 (AC-298.7).
- **A10** (decided by the user, 2026-12-31) The refresh may delete its temporary repositories and their images without asking, including leftovers, but only those with both its name pattern and its marker (AC-298.3, AC-298.4).
- **A11** (decided by the user, 2026-12-31) Captures use the account and the self-hosted runner of spec 255's private capture, and no paid GitHub Actions minutes (AC-298.1, AC-298.6).
- Decided by the user (2027-01-01, stop of spec-298.1): test_298_capture_gh.py::test_the_repository_is_created_private_with_the_marker_in_the_creating_call: its FakeGh has no rule for `gh repo create`, so create() correctly raises; approve adding rule("repo","create") to the test? Answer: "The user approved: the fake gh in this test has a rule for repo create. Committed and recorded with test-diff --approve."
- Decided by the user (2027-01-01, stop of spec-298.1): test_298_refresh.py::test_without_the_setting_the_refresh_creates_nothing_and_exits_3_with_one_line: the seams fixture writes the settings file, so the setting is never missing; approve the test deleting/overriding it? Answer: "The user approved: the test removes the settings file that the fixture wrote and uses the real preflight, which finds no account. Committed and recorded with test-diff --approve; it passes."
- Decided by the user (2027-01-01, stop of spec-298.1): test_298_refresh.py::test_leftovers_are_listed_before_any_repository_is_created: counts listing calls by text without "create", but leftovers() lists with `--json name,description,createdAt`; change t2 gate_capture_gh.leftovers() to list via `gh api` (no test change)? Answer: "The user approved: change gate_capture_gh.leftovers() to list through gh api as a fix round; the test stays as it is."
- Decided by the user (2027-01-01, stop of spec-298.1): docs/auto-merge.md:46 paragraph over 100 words fails quality: let the fix round shorten it in t6 text? Answer: "The user approved: shorten the paragraph in docs/auto-merge.md to at most 100 words without dropping a fact."
- Decided by the user (2027-01-01, stop of spec-298.3): Re-plan the tasks that touch docs/auto-merge.md against current main, or will you resolve the conflict? Answer: "Yes: re-plan the documentation task once against the current main (docs/auto-merge.md, and docs/backlog.md, which conflicts too)."

## Notes for the architect

- Prompts are 20 bytes below their size limit, so AC-298.5, AC-298.8 and AC-298.9 belong in code, not in prompt text.
- A capture takes longer than one foreground shell call of a session may last, so the refresh needs a wait that a unit can resume.
- An App installation token probably cannot create a repository in a user account, and in an organization it would need the Administration permission. This was not confirmed in GitHub's docs. The user's decision on the login avoids it.
- Deleting a repository needs the `delete_repo` scope with a classic or OAuth token. Check separately what removing its container images needs, and whether they outlive the repository.
- In spec 236 a private repository had no runner, while spec 255 captured from a private one. Find out which account and runner spec 255 used before the design.
- The stale-sample messages should name the refresh as well as today's capture command, which AC-236.7's tests check.

## Open questions

None.

<!-- Priority levels (spec 196) for the product-manager's PRIORITY line: P0 an outage, data loss, a security problem, or something that blocks all other work; P1 a normal bug or feature; the fallback when nothing signals urgency; P2 cosmetic, a convenience, or something with an easy workaround. A reason is "P<n>: <phrase>", one of: P0: outage, data loss, security problem, blocks all other work; P1: normal bug or feature; P2: cosmetic, convenience, easy workaround. -->

## Changelog

- 2026-12-31 created
- 2026-12-31 priority P1 given by you
- 2026-12-31 the three open questions answered by the user, all as suggested; AC-298.1, AC-298.4, AC-298.6 and AC-298.7 made more exact
- 2026-12-31 approved
- 2027-01-01 answer to the stop of spec-298.1 approved by the user: "The user approved: the fake gh in this test has a rule for repo create. Committed and recorded with test-diff --approve."
- 2027-01-01 answer to the stop of spec-298.1 approved by the user: "The user approved: the test removes the settings file that the fixture wrote and uses the real preflight, which finds no account. Committed and recorded with test-diff --approve; it passes."
- 2027-01-01 answer to the stop of spec-298.1 approved by the user: "The user approved: change gate_capture_gh.leftovers() to list through gh api as a fix round; the test stays as it is."
- 2027-01-01 answer to the stop of spec-298.1 approved by the user: "The user approved: shorten the paragraph in docs/auto-merge.md to at most 100 words without dropping a fact."
- 2027-01-01 building
- 2027-01-01 done
- 2027-01-01 correction C1 approved by the user: tests/cplat/test_298_capture_gh.py (sha256 76c75182534ff8f097818eb41c882dac9b2b9b65342ef9091854e4ff3afda012)
- 2027-01-01 answer to the stop of spec-298.3 approved by the user: "Yes: re-plan the documentation task once against the current main (docs/auto-merge.md, and docs/backlog.md, which conflicts too)."
