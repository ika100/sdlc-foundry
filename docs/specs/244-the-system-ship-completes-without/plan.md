---
spec_id: 244-the-system-ship-completes-without
shape: platform
spec_hash: d01db0971187
summary: The system ship opens its completion PR during land's dev wait and complete merges it on green without a second check wait; a red land closes it, a resume reuses or rebuilds it
tasks:
  - id: t1
    title: appship_done module; complete, escalate and finish use it
    files: [scripts/cplat/appship_done.py, scripts/cplat/appship.py, tests/cplat/test_appship_097.py]
    covers: [AC-244.2, AC-244.3, AC-244.5, AC-244.6, AC-244.7]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t2
    title: land opens the completion PR during the dev wait and closes it on a red end
    files: [scripts/cplat/appship_joint.py, scripts/cplat/appship_wait.py, tests/cplat/test_144_joint_pr.py, docs/changelog.d/244-completion-pr-during-dev-wait.changed.md]
    covers: [AC-244.1, AC-244.4, AC-244.5, AC-244.7]
    parallel_safe: true
    depends_on: [t1]
    done: true
---

# Plan — 244 The system ship completes without waiting on a docs-only PR

Levels: t1 → t2. t2 imports `appship_done`, which t1 creates. The contract is in `design.md`, section Contract: the state keys, the `appship_done` signatures, the order `ensure` decides in, the output lines, the close comment and where each call goes. Each task follows the parts it touches word for word.

## t1 — appship_done module; complete, escalate and finish use it

**Files:** scripts/cplat/appship_done.py, scripts/cplat/appship.py, tests/cplat/test_appship_097.py
**Covers:** AC-244.2, AC-244.3, AC-244.5, AC-244.6, AC-244.7
**Goal:** a new module owns the completion PR: it builds the change in its own worktree, and opens, reuses, rebuilds, closes and merges the PR. `cplat system ship complete` merges through it: it reuses a PR opened earlier, waits only for the checks still running, and opens the PR itself when none exists (a run without a dev PR). `escalate` and `finish` close an open completion PR.

**Implementation notes:**
- `appship_done.py` (new): `BRANCH`, `worktree`, `ensure`, `open_early`, `close` and `merge`, exactly as in the design's contract. Import `appship`, `appship_merge` and `ship` lazily inside the functions (`appship` imports this module), as `appship_joint` does.
- The build moves the body of today's `complete` (status `approved` → `building` → `done` with the same `set_status` arguments, `plan.py done` per repo through devbox, `write_index`, the commit) from the main checkout into the worktree. Read `plan_repos` and the spec from the worktree.
- The `mergeable` poll in `ensure`: 3 tries, 2 s apart (use `appship_merge.sleep` so tests do not wait). A rebuild pushes `--force-with-lease`, and the PR URL stays the same.
- `close`: `gh pr close <url> --delete-branch --comment …` with `check=False`, the worktree and local branch removed, and the state keys updated. Never raises.
- `merge`: `ensure`, then `appship_merge.land(gitops, url, "complete", timeout, appship.INTERVAL)`. On red: `state.escalate(gitops, appship.red_reason("completion PR", url, lines), "code")`, and the PR stays open (AC-244.6).
- `appship.complete`: keep the repos-open, `--until repos` and `needs_land` checks and their order. Compute `plan_stale` before the merge. Replace the branch, commit, PR and land steps with `appship_done.merge`, and drop `_guard_clean` and `_switch` from it (`publish` still uses both).
- `appship.main`: the `escalate` subcommand prints `appship_done.close(repo, reason)` lines after its first line. The `finish` subcommand closes an open completion PR of a run whose phase is not `done`, before `state.finish`. Update the module docstring's `land` and `complete` lines ("opens the completion PR during the dev wait"; "merges the completion PR on green").
- The note on the re-query: trace whether `complete`, `finish` or the run record (`state._record`, `runs.finish`, `milestones.pr_merged`) queries the merged dev PR's checks again. Remove that query if nothing reads its result, and name what you found in the PR body.
- `tests/cplat/test_appship_097.py`: the fake `gh` gains `pr close` and `pr comment` as the design describes. Adjust the existing `complete` tests only where they relied on the main checkout switching to `docs/done-<spec>`.

**Done when:** the acceptance tests of AC-244.2, AC-244.3, AC-244.6 and AC-244.7, and the `complete` part of AC-244.5, pass; the existing system ship tests pass (`cplat quiet test-fast -- tests/cplat/test_appship_097.py tests/cplat/test_144_joint_pr.py tests/cplat/test_156_system_benchmark.py tests/cplat/test_216_simulation.py`).

## t2 — land opens the completion PR during the dev wait and closes it on a red end

**Files:** scripts/cplat/appship_joint.py, scripts/cplat/appship_wait.py, tests/cplat/test_144_joint_pr.py, docs/changelog.d/244-completion-pr-during-dev-wait.changed.md
**Covers:** AC-244.1, AC-244.4, AC-244.5, AC-244.7
**Goal:** `cplat system ship land` opens (or reuses) the completion PR right after the dev PR merged, before `install_operators` and the Argo CD wait, and prints `completion PR <url> opened; its checks run during the dev wait`. A rerun after exit 2 or 3 reuses the PR, or rebuilds it when it conflicts. Every red end of `land` closes the PR with the comment and the line from the design, and the `ESCALATED:` block names the closed PR.

**Implementation notes:**
- Rename today's `land` to `_land`. The new `land(...)` has the same signature and calls `_land`. On `waits.RED` it appends `appship_done.close(gitops, state.require_state(gitops).get("escalated") or "the run escalated")`.
- In `_land`'s merge branch, after `_land_pr` returned True and before `appship.install_operators`, add `lines += appship_done.open_early(gitops)`. In the `else` branch (dev already merged), after `appship._land_main`, add the same call when `not st.get("dev_landed")`. Reload `st` after either call, because the call writes `completion_pr`.
- Do not touch `refresh`, `pin` or `_reset_after_merge`. No completion PR exists before the dev PR merges, and a pin after an escalation finds the PR already closed.
- `appship_wait.escalated_lines`: the line `completion PR <pr> closed unmerged: <reason>` right after the `ESCALATED:` line, when `completion_closed` is set.
- `tests/cplat/test_144_joint_pr.py`: adjust the existing assertions that count created PRs or read `land`'s output, where the extra `docs/done-<spec>` PR during `land` changes them (for example `test_a_system_spec_across_the_gitops_repo_and_two_components_gives_one_dev_pr_ac_144_8`). Keep what each test asserts about dev, staging and compose PRs.
- Changelog fragment, per `docs/changelog.d/README.md` (file name with the spec number, since there is no issue): the bold summary says that the system ship opens its `docs(spec): <id> done` PR while dev syncs and smokes, so the run ends within seconds of dev running the change (about 1.5 min less per run in journey 40). The text adds that a red dev land closes the PR unmerged and the spec stays as it was. The summary ends in `(#<the ship PR's number>).`, as the README asks. There are no plugin changes, so no version bump.

**Done when:** the acceptance tests of AC-244.1 and AC-244.4, the `land` part of AC-244.5 and the `--until repos` and no-dev-PR part of AC-244.7 pass; the existing tests pass (`cplat quiet test-fast -- tests/cplat/test_144_joint_pr.py tests/cplat/test_appship_097.py tests/cplat/test_216_simulation.py`); `cplat platform pr-check` reports no fragment error.
