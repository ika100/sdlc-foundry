---
spec_id: 274-the-4-x-commands-and-migration-are
title: The 4.x commands and migration are removed
status: done
priority: P1
shape: platform
---

# 274 — The 4.x commands and migration are removed

## Problem

5.0 renamed every command and kept the 4.x names for one major version as tombstones: 27 command files that run nothing and name the new command, in the plugins `app` (5), `gitops` (4), `shared` (9) and `svc` (9). The marketplace entries, the plugin READMEs and ADR-054 promise that the tombstones and the two empty plugins go in 6.0. ADR-054 promises the same for the 4.x migration and the frozen 4.x renderer it needs (`migrate5.py`, `assets/render_v4.py`: about 1,100 lines). Nothing in the backlog covered these promises. If 6.0 ships without the removal, it needs another major version later, or the dead code stays.

## Stories

As someone who installs the platform's plugins, I want the command list to hold only commands that do something, so that I do not pick a stub.

As the owner of a repo that is still on 4.x, I want to be told exactly how to get to 6.0, so that I am not stuck when the 4.x migration is gone.

As a maintainer of the platform, I want the frozen renderer and the 4.x conversion gone, so that no change has to keep them working.

**Repos:** sdlc-foundry.

## Acceptance criteria

The old commands.

- ~~**AC-274.1**~~ superseded by AC-299.2 on 2026-12-31: Given the marketplace after this spec, when it is read, then it has no `app` and no `gitops` plugin, their folders do not exist, and no plugin contains a tombstone command. `shared` and `svc` stay installable with their agents, hooks, launcher and skills, and have no commands.
- **AC-274.2** Given a caller that uses a 4.x name of the `cplat` command line (such as `cplat ship` or `cplat doctor`), when it runs, then it gets the normal unknown-command error with exit 2, and nothing runs.
- **AC-274.3** Given a repo whose `.claude/settings.json` still enables `app@sdlc-foundry` or `gitops@sdlc-foundry`, when `cplat platform doctor` runs, then it warns that the plugin no longer exists and names the fix; when `cplat platform update` runs on a repo stamped 5.0 or later, then it removes these two entries and keeps every other entry.

Repos still on 4.x.

- **AC-274.4** Given a repo stamped below 5.0, or a system repo that still has `app.yaml` or `services.yaml`, when `cplat platform update` runs with or without `--migrate`, then it changes nothing, exits 1 and says that 6.0 cannot update a 4.x repo: move it to the last 5.x release first, with the link to the guide.
- **AC-274.5** Given such a repo, when its owner follows `docs/migrating-from-4x.md`, then the page gives the exact commands to run the migration with the platform at the last 5.x release tag, followed by the update to 6.0. The commands are tried once on a 4.x fixture repo, and the result is recorded in `verification.md`.
- **AC-274.6** Given `/platform:fleet update` with a repo that is still on 4.x, when it runs, then that repo is listed as failed with the line of AC-274.4, gets no pull request, and the other repos are updated as before.
- **AC-274.7** Given the platform repo after this spec, when its tracked files are listed, then `scripts/cplat/migrate5.py`, `scripts/cplat/assets/render_v4.py` and `scripts/tombstones.py` do not exist, and no code, check or CI step uses them.

What stays.

- **AC-274.8** Given a repo on 5.x, when `cplat platform update --migrate` runs, then the migration to 6.0 of spec 247 works as that spec says; `/component:add --from-k8s` works as before. (guard)

Records.

- **AC-274.9** Given the change, when it is merged, then ADR-054 says that the promised removal is done, `shared` and `svc` have a new major version in `plugin.json` and `marketplace.json`, `scripts/check-docs.py`, `scripts/check-plugin-deps.py` and `cplat platform rules check` pass, and a `breaking` changelog fragment names the removed commands and plugins and the way from 4.x to 6.0.

## Non-goals

- The migration from 5.x to 6.0 (spec 247).
- `budget.tokens_per_day`: it is deprecated, but the dispatcher's setup still writes it and it appears in a public JSON output, so its removal needs its own decision.
- `OTLP_ENDPOINT` in the Python template: removing it could stop a service's tracing without a sign.
- Making the criteria check strict by default in CI.
- The aliases that spec 248 keeps for repos stamped before 6.0.

## Assumptions

- **A1** The 4.x names of the `cplat` command line go as well; they were kept for the same reason as the tombstones (other option: keep their one-line pointers; affects AC-274.2).
- **A2** "The last 5.x release" is the newest 5.x tag when 6.0.0 is released, today v5.42.2; the page and the error name it (affects AC-274.4, AC-274.5).
- **A3** Approving this spec approves deleting the frozen tests that test only the removed parts (tombstones, the 4.x conversion, the frozen renderer), such as `test_migrate_114.py`. Tests that also cover something else keep those checks, and fixtures that import `migrate5` get their documents another way; the pull request lists every changed frozen test (affects AC-274.1, AC-274.7).
- **A4** Criteria of finished specs that promise the tombstones or the 4.x migration (mainly spec 114) are superseded by AC-274.1, AC-274.2 and AC-274.7; the architect lists them.
- **A5** It is built after spec 247, because both change `update.py`, `doctor.py` and `marketplace.json`, and ships in 6.0.0.
- Decided by the user (2026-12-23, stop of spec-274.1): Apply the proposed change to tests/cplat/test_274_4x_removed.py line 261: assert dry or ("clone", "acme/fine") in world.log, because a fleet dry run never clones any repo Answer: "The person approved a stronger change (2026-12-23): in a dry run the healthy repo must have the outcome 'would update'; the real run still checks the clone. Done, recorded with spec test-diff --approve and committed. Mark t3 done and go on with the last task."
- Decided by the user (2026-12-23, stop of spec-274.2): Run the AC-274.5 trial by hand (or in a session allowed a scratch dir) and add its result to verification.md? Answer: "yes, done: the trial passed on a 4.x system repo and a 4.x component; the result is in verification.md (section 'Trial of the 4.x guide', uncommitted). Re-verify AC-274.5 with it, commit, run ship pr and land."
- Decided by the user (2026-12-23, stop of spec-274.2): Fix the flaky test_193 start_detach timing (DETACH_WAIT) as its own change? Answer: "not in this PR; name it as a follow-up in the PR body"
- Decided by the user (2026-12-23, stop of spec-274.3): May I add `(replaces AC-114.n)` suffixes to AC-274.1/2/3/6/7 in spec 274 (AC-274.7 replaces 11 ids, so it needs a split or several markers) and commit, so that the criteria gate accepts the 114 removals? Answer: "No markers needed: spec 114 has an approved changelog bullet (the person approved spec 274 with A4 on 2026-12-23); committed, the approval check has no findings. Go on with ship pr and land."
- Decided by the user (2026-12-23, stop of spec-274.3): Should the `ship pr` hint mention the `(replaces)` marker (platform gap, minor)? Answer: "not in this PR; name it as a follow-up in the PR body"

## Notes for the architect

- Users of the code to remove: `update.py`, `doctor.py`, `newsvc.py`, `model.py`, `settingsmerge.py`, `splitsteps.py`, `cplat.py` (`MOVED`), `check-docs.py`, `check-plugin-deps.py`, `plugin_set.py`, `promptrules.py`, `rulescheck.py`, `ci-local.sh`, and `tests/cplat/system_fixtures.py`.
- `alerts.py` and `alertsources.py` recognise a 4.x system repo; they can say the same line as AC-274.4 or drop the case.
- `plugin_set.is_tombstone_only` also serves the starter bundle and the doctor.
- The prompt size falls with the tombstones; the rule register's entries for them go too.

## Open questions

None.

## Changelog

- 2026-12-23 created
- 2026-12-23 priority P1 given by you
- 2026-12-23 approved
- 2026-12-23 building
- 2026-12-23 answer to the stop of spec-274.1 approved by the user: "The person approved a stronger change (2026-12-23): in a dry run the healthy repo must have the outcome 'would update'; the real run still checks the clone. Done, recorded with spec test-diff --approve and committed. Mark t3 done and go on with the last task."
- 2026-12-23 answer to the stop of spec-274.2 approved by the user: "yes, done: the trial passed on a 4.x system repo and a 4.x component; the result is in verification.md (section 'Trial of the 4.x guide', uncommitted). Re-verify AC-274.5 with it, commit, run ship pr and land."
- 2026-12-23 answer to the stop of spec-274.2 approved by the user: "not in this PR; name it as a follow-up in the PR body"
- 2026-12-23 done
- 2026-12-23 answer to the stop of spec-274.3 approved by the user: "No markers needed: spec 114 has an approved changelog bullet (the person approved spec 274 with A4 on 2026-12-23); committed, the approval check has no findings. Go on with ship pr and land."
- 2026-12-23 answer to the stop of spec-274.3 approved by the user: "not in this PR; name it as a follow-up in the PR body"
- 2026-12-31 AC-274.1 superseded by AC-299.2 (spec 299): the retired explore commands stay as the only two tombstones; the rest is kept
- 2026-12-31 approved: the criteria above are superseded by spec 299; the person approved this with spec 299 (assumption A8)
