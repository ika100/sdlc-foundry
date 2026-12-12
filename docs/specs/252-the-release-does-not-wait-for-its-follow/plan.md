---
spec_id: 252-the-release-does-not-wait-for-its-follow
shape: platform
spec_hash: 6bd11d1880f1
summary: The system release starts a detached cplat pr wait --merge per follow-up PR and ends without it; the table, the DONE line, cplat next and the next release read the waiter's state from GitHub
tasks:
  - id: t1
    title: sysrelease_waiter module (start, record, status, guard, next items)
    files: [scripts/cplat/sysrelease_waiter.py]
    covers: [AC-252.1, AC-252.3, AC-252.4, AC-252.5]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t2
    title: The driver starts the waiter and goes on to issues
    files: [scripts/cplat/sysrelease_driver.py, scripts/cplat/sysrelease_followup.py, tests/cplat/test_237_driver.py, tests/cplat/support237.py]
    covers: [AC-252.1, AC-252.2, AC-252.6]
    parallel_safe: true
    depends_on: [t1]
    done: true
  - id: t3
    title: release wait cell and DONE line from the waiter; the start skips an open follow-up
    files: [scripts/cplat/sysrelease_wait.py, scripts/cplat/sysrelease.py, tests/cplat/test_237_wait.py]
    covers: [AC-252.2, AC-252.3, AC-252.5, AC-252.6]
    parallel_safe: true
    depends_on: [t1]
    done: true
  - id: t4
    title: cplat next shows a follow-up that did not merge
    files: [scripts/cplat/nextstate.py, scripts/cplat/nextquestions.py, scripts/cplat/nextscreen.py]
    covers: [AC-252.4]
    parallel_safe: true
    depends_on: [t1]
    done: true
  - id: t5
    title: /system:release rule, docs, changelog fragment and plugin version
    files: [plugins/system/commands/release.md, docs/rules/plugins/system/commands/release.yml, docs/autonomy-levels.md, docs/changelog.d/252-release-does-not-wait-for-follow-up-prs.changed.md, plugins/system/.claude-plugin/plugin.json, .claude-plugin/marketplace.json]
    covers: [AC-252.7]
    parallel_safe: true
    depends_on: []
    done: true
---

# Plan — 252 The release does not wait for its follow-up PRs

Levels: t1, t5 → t2, t3, t4. t2, t3 and t4 import `sysrelease_waiter`, which t1 creates; they share no file. The contract is `design.md`, section Contract: the `sysrelease_waiter` signatures and seams, the record file, the driver's result keys, the table cells, the `DONE:` suffix, the skip reason and the `cplat next` item. Each task follows the parts it touches word for word.

## t1 — sysrelease_waiter module (start, record, status, guard, next items)

**Files:** scripts/cplat/sysrelease_waiter.py
**Covers:** AC-252.1, AC-252.3, AC-252.4, AC-252.5
**Goal:** one module owns a follow-up PR's waiter: it starts the detached `cplat pr wait <url> --merge -R <repo>` with its own log, writes the per-component record, and derives the state (merged, merging, not merged, unknown) from GitHub, the pid and the log. The table, the guard and `cplat next` read it only through this module.

**Implementation notes:**
- Write the functions exactly as in the design's contract: `record_path`, `spawn`, `pr_state`, `alive`, `start`, `load`, `last_result`, `status`, `open_follow_up`, `next_items`, and the constants `DIR` and `NO_RESULT`.
- `spawn`, `pr_state` and `alive` are the seams. Every other function calls them as module attributes at call time, so a test's `monkeypatch.setattr(sysrelease_waiter, "spawn", ...)` reaches them.
- `spawn` follows `sysrelease.spawn`: `detached.refuse_ephemeral`, `start_new_session=True`, stdin from /dev/null, the env without `appship_driver.SCRUBBED`. The scrub drops `CPLAT_HEADLESS`, so the child does not detach a second time through `waitdetach`.
- Write the record through `dispatch_state.write_json` (atomic). Read it with `dispatch_state.read_json`.
- `pr_state` is today's `sysrelease_wait._pr_state`, with `"open"`/`"closed"` lowercased. t3 removes the old one.
- `next_items` builds the item dict of the design, using `needs._obj`. It never raises: an unreadable record is skipped.
- Module docstring: what the record is, who writes it (only `start`), and that no merged state comes from a record.

**Done when:** the acceptance tests of AC-252.3 that call `status` or the cell, and the parts of AC-252.4 and AC-252.5 that read `next_items`/`open_follow_up` directly, pass. `cplat quiet test-fast` is green.

## t2 — The driver starts the waiter and goes on to issues

**Files:** scripts/cplat/sysrelease_driver.py, scripts/cplat/sysrelease_followup.py, tests/cplat/test_237_driver.py, tests/cplat/support237.py
**Covers:** AC-252.1, AC-252.2, AC-252.6
**Goal:** the follow-up step ends once the PR is opened and its waiter started. The component's result records `follow_up`, `follow_up_pid` and `follow_up_log`, and the `issues` step runs at once. A PR that could not be opened stops the component at `follow-up` as today.

**Implementation notes:**
- `sysrelease_followup.write`: remove the `cplat pr wait` call. Return `(url, None)` once `gh pr create` printed a URL. Remove the worktree in `finally` only when it returns an error. Before `git worktree add`, remove every leftover directory under `<git dir>/cplat-system-release/` and run `git worktree prune`, all through `run` (design, Driver, steps 1-4). Add `worktree(entry) -> Path`. Update the module docstring: the PR is merged by the driver's waiter, not here.
- `Release.follow_up`: follow the design's pseudocode. A failing `sysrelease_waiter.start` (OSError) removes the worktree through `self.run` and stops with `follow-up PR <url>: cannot start its merge waiter: <e>`. Append the waiter's logical argv to the step's `cmds` (in the `drv.update` that records the result). Drop `follow_up_state` from the initial result dict and from the update.
- Module docstring of the driver: the follow-up step opens the PR and starts its waiter, without waiting for its checks.
- `support237.Fake`: also replace `sysrelease_waiter.spawn` with a recorder: it records `(argv, cwd, log)` in `self.spawned` and returns a fixed pid. It also replaces `sysrelease_waiter.alive`/`pr_state` with answers a test can set, so that no 237 test starts a process or calls `gh`. `kind()` keeps mapping `("cplat", "pr")` to `followup-merge`.
- `test_237_driver.py`: adjust the tests that assumed the awaited merge. In `test_the_follow_up_pr_carries_the_changelog_entry_and_is_merged_after_green_ci_ac_237_5`, the waiter is in `f.spawned` (not in `f.calls`), and no `git worktree remove` follows a started waiter. In `test_the_tag_is_made_on_the_target_commit_and_pushed_before_the_follow_up_merges_ac_237_5`, compare the tag push with the waiter's start. In `test_two_components_are_released_each_in_its_own_clone_ac_237_7`, check the pid and log keys instead of `follow_up_state == "merged"`. Replace `test_a_follow_up_pr_whose_merge_fails_is_recorded_open_with_the_reason_issue_1384` with one where the waiter cannot start (spawn raises OSError): stopped at `follow-up`. Keep what every other test asserts.

**Done when:** the acceptance tests of AC-252.1 and AC-252.6, and the driver part of AC-252.2 (the driver ends with no follow-up wait; `issues` runs right after the PR is opened), pass. `cplat quiet test-fast -- tests/cplat/test_237_driver.py tests/cplat/test_237_wait.py tests/cplat/test_237_start.py` passes.

## t3 — release wait cell and DONE line from the waiter; the start skips an open follow-up

**Files:** scripts/cplat/sysrelease_wait.py, scripts/cplat/sysrelease.py, tests/cplat/test_237_wait.py
**Covers:** AC-252.2, AC-252.3, AC-252.5, AC-252.6
**Goal:** the Follow-up PR cell reads `#6 merged` only when GitHub says so, `#6 merging (log <path>)` while the waiter runs, and `#6 not merged: <reason> <url>` after it ended without a merge. `DONE:` counts the PRs still merging. A new `cplat system release` skips a component whose previous follow-up PR is open.

**Implementation notes:**
- `sysrelease_wait._follow_up(res)`: the table of the design (Contract, `cplat system release wait`), from `sysrelease_waiter.status(res["follow_up"], res.get("follow_up_pid"), res.get("follow_up_log"))`. Ignore `follow_up_state`. Remove `_pr_state` (now `sysrelease_waiter.pr_state`).
- `_table` also returns, or makes available, the count of `merging` rows, so that `status` runs once per component per report. `_report` appends `; <m> follow-up PR(s) merge in the background` to the `DONE:` head when `m` ≥ 1. `STOPPED:` stays as it is (AC-252.6 needs no change beyond keeping it).
- `sysrelease._plan`: the guard of the design (Contract, start), placed after the slug check and before `target(clone)`. Look up `sysrelease_waiter` at call time (import inside the function or a module attribute), so tests can replace it.
- Update the docstrings of `sysrelease_wait` (the `DONE:` suffix) and `sysrelease` (the skip).
- `test_237_wait.py`: the progress fixtures drop `follow_up_state`. The tests that read the cell, `test_an_unrecorded_follow_up_state_is_read_with_one_gh_call_issue_1384` among them, replace `sysrelease_waiter.pr_state`/`alive` instead of `core.run`, and expect the new cells (`#9 open ...` becomes `#9 not merged: ... <url>` when the waiter is dead). Keep what every other test asserts.

**Done when:** the acceptance tests of AC-252.3, AC-252.5 and AC-252.6, and the report part of AC-252.2 (the head line), pass. `cplat quiet test-fast -- tests/cplat/test_237_wait.py tests/cplat/test_237_start.py` passes.

## t4 — cplat next shows a follow-up that did not merge

**Files:** scripts/cplat/nextstate.py, scripts/cplat/nextquestions.py, scripts/cplat/nextscreen.py
**Covers:** AC-252.4
**Goal:** in the gitops-app repo and in the component's repo, `cplat next` shows one stopped item `release follow-up <url> not merged: <reason>`. Its first option runs `cplat pr wait <url> --merge -R <repo>`. A merged or still-merging follow-up shows nothing.

**Implementation notes:**
- `nextstate._collect`: one more `_Task` running `sysrelease_waiter.next_items(slug)`. Wait for it as source `github` with kinds `["follow-up"]` and default `[]`, and add its items to `items` with the release and token items. Import `sysrelease_waiter` inside the task function, as `tokens` is used.
- `nextstate`: `GROUP_OF`, `KINDS` and `deferred_stops` as in the design (Contract, `cplat next`). Mention the kind in the module docstring.
- `nextquestions._stopped` and `actions`: the `follow-up` branch of the design. The question text is `f"{item['what']} {item['reason']}. Try again?"`.
- `nextscreen`: `_ALSO` and `_KIND_STAGE` entries of the design. The stopped block needs no new code, because the item has no `stop` and is not a token.
- Run the existing `cplat next` tests (`tests/cplat/test_192_*`, `test_193_*`, `test_1350*` where present). The new kind must not change what they assert; if a test lists every kind, tell the orchestrator rather than changing the test.

**Done when:** the acceptance tests of AC-252.4 pass. `cplat quiet test-fast` is green.

## t5 — /system:release rule, docs, changelog fragment and plugin version

**Files:** plugins/system/commands/release.md, docs/rules/plugins/system/commands/release.yml, docs/autonomy-levels.md, docs/changelog.d/252-release-does-not-wait-for-follow-up-prs.changed.md, plugins/system/.claude-plugin/plugin.json, .claude-plugin/marketplace.json
**Covers:** AC-252.7
**Goal:** the coordinator prints a `DONE:` that names follow-up PRs merging in the background, then hands over with `cplat next --json`, and never waits for or reruns those PRs itself.

**Implementation notes:**
- `release.md`: widen rule R3 so that it names `cplat pr wait` for a follow-up PR as well as `cplat component release …`, and keep its reason (the driver and its waiters do those steps; a second actor would race them). Change nothing else in meaning. The file may not grow in bytes (rule 6 of `docs/rules/README.md`): shorten wording elsewhere in the same file to pay for it, without dropping a step or a result word (`DONE:`, `STOPPED:`, `WAIT:`, `TIMEOUT:`, `RED:`, `NO RUN:`, `ESCALATED:`, `cplat next --json`, `shared:diagnose`).
- `docs/rules/plugins/system/commands/release.yml`: R3's `text` quotes the new sentence. Class and source stay. Add the spec as a second reference only if the register's schema allows it; otherwise leave the source.
- `docs/autonomy-levels.md` line on `/component:release`, `/system:release`: `/system:release` tags and closes linked issues, and its follow-up PRs merge in the background (`cplat next` names one that does not).
- Changelog fragment per `docs/changelog.d/README.md`. Bold summary: `cplat system release wait` ends once tags, images and issues are done, and each follow-up PR merges in the background (journey 41: 2.3 of 3.9 min were the follow-up PRs). Body: the table shows `merging (log …)` / `not merged: …`, `cplat next` shows a red follow-up with a retry, and a new release skips a component whose follow-up is still open. End with the PR reference the README asks for.
- Bump the `system` plugin by a patch (1.27.3 → 1.27.4) in `plugins/system/.claude-plugin/plugin.json` and its entry in `.claude-plugin/marketplace.json`.

**Done when:** the acceptance tests of AC-252.7 pass; `cplat platform rules check` passes; `cplat platform pr-check` reports no fragment, version or rules-baseline error; `devbox run validate` passes.
