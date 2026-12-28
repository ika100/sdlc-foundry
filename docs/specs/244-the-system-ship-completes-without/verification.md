# Verification — 244 The system ship completes without waiting on a docs-only PR

**Result:** pass
**Commit:** 91b8c047 · **Base:** d53f7336 · **Trace:** 7/7 criteria named by tests (`tests/cplat/test_244_completion_pr.py`)

| Criterion | Verdict | Tests | Implementation | Notes |
|---|---|---|---|---|
| AC-244.1 | met | `tests/cplat/test_244_completion_pr.py::test_land_opens_the_completion_pr_before_the_argo_wait_ac_244_1` | `scripts/cplat/appship_joint.py:480`, `scripts/cplat/appship_done.py:131` | spy on the first Argo CD look: one `docs/done-<spec>` PR is OPEN, its branch is on the origin, the diff against `main` is exactly the three files; the exact output line is asserted |
| AC-244.2 | met | `...::test_complete_merges_an_earlier_opened_completion_pr_without_a_check_wait_ac_244_2`, `...::test_complete_after_land_merges_the_pr_land_opened_ac_244_2` | `scripts/cplat/appship.py:320-328`, `scripts/cplat/appship_done.py:181` | asserts zero sleeps before the merge, one `pr create`, merge without `--admin` through `appship_merge.land`, spec `done`, phase `done`. The 20 s bound is measured from a journey's run record (A5), so no unit test can check it; it gets measured in the next journey after the release |
| AC-244.3 | met | `...::test_complete_waits_only_for_the_checks_still_running_ac_244_3` | `scripts/cplat/appship_done.py:186` (today's `appship_merge.land` → `ship.wait_checks`) | two pending polls, then green: it waits, polls checks at least 3 times on the same PR, then merges it |
| AC-244.4 | met | `...::test_a_red_dev_argo_closes_the_completion_pr_ac_244_4`, `...::test_a_red_dev_smoke_closes_the_completion_pr_ac_244_4`, `...::test_escalate_closes_an_open_completion_pr_ac_244_4`, `...::test_close_closes_the_pr_unmerged_with_a_comment_and_records_it_ac_244_4` | `scripts/cplat/appship_joint.py:427-434`, `scripts/cplat/appship_done.py:151`, `scripts/cplat/appship.py` (`escalate`/`finish` subcommands), `scripts/cplat/appship_wait.py:28` | PR CLOSED, exact comment, branch deleted, spec status on main unchanged, `ESCALATED:` block's second line names the closed PR |
| AC-244.5 | met | `...::test_a_land_timeout_leaves_the_pr_open_and_the_rerun_reuses_it_ac_244_5`, `...::test_ensure_reuses_an_open_completion_pr_ac_244_5`, `...::test_ensure_rebuilds_a_conflicting_completion_pr_on_the_same_pr_ac_244_5`, `...::test_ensure_opens_a_new_pr_when_the_old_one_was_closed_ac_244_5` | `scripts/cplat/appship_joint.py:500`, `scripts/cplat/appship_done.py:84-122` | exit 2 then a rerun prints the `reused` line and keeps one PR. The rebuild is cut from the current `main` on the same URL. Exit 3 takes the same resume branch (`appship_joint.py:497-502`) and has no test of its own |
| AC-244.6 | met | `...::test_a_red_completion_pr_escalates_and_stays_open_ac_244_6` | `scripts/cplat/appship_done.py:187-190` | the reason keeps today's `red_reason` wording (`completion PR <url> is red: <check>`), as design.md says. The test checks the url, `red` and the failed check, and that the PR stays open |
| AC-244.7 | met | `...::test_complete_without_a_dev_wait_opens_the_pr_itself_ac_244_7`, `...::test_until_repos_opens_no_completion_pr_ac_244_7` | `scripts/cplat/appship_joint.py:437-440`, `scripts/cplat/appship.py:315-318` | no-dev-PR: `land` opens nothing and `complete` opens and merges one PR. `--until repos`: no completion PR at all, as before |

## Non-goals

The completion PR's content (three files, title, body, commit message) is unchanged (moved verbatim into `appship_done._build`). No PR is merged without its checks. Component ship, the plan PR wait and gitops docs-only CI are untouched. No template-owned layout changed. ✔

## Deviations from the plan

- `tests/cplat/test_244_completion_pr.py` is in no task's `files`: it is the frozen acceptance-test file (commit ccdde861). Acceptable.
- `tests/cplat/support_212.py` and `tests/cplat/test_172_quiet.py` are in no task's `files`: they stop inheriting `TEST_FAST_WORKERS` from the caller (a hermeticity fix). They don't change what any test asserts. Acceptable.
- `tests/cplat/test_appship_097.py` (a t1 file) changed in the t2 commit: the fake `gh pr merge` now does a real merge instead of fast-forwarding `main`. A branch cut before another PR merged now keeps that PR's commits, as on GitHub. It is a shared fixture and does not loosen any assertion. Acceptable.
- `tests/cplat/test_144_joint_pr.py` (t2 `files`) did not need changes. Acceptable.
- The changelog fragment ends in `(#NNN)`: the ship PR's number is filled in when the PR opens. Acceptable, but it must be replaced before merge.
- `appship_done.merge` drops the `rebuilt …` line that `ensure` returns, so `complete` does not print it when it rebuilds a conflicting PR (`land` still prints it). Minor, acceptable: the design has the rebuilt line, but no criterion asks `complete` to print it.
- The dev-PR check re-query note: the commit body of d31d12de says no cplat code re-queries the merged dev PR's checks (`state._code_red` reads only an OPEN PR). The PR body needs to repeat that, as the plan asks.

## Contract

Matches `design.md`: state keys `completion_pr` and `completion_closed`, the `appship_done` signatures, the `ensure` order (MERGED, OPEN/UNKNOWN poll ×3, CONFLICTING rebuild, CLOSED drop, list by head, build), the output lines, the close comment, and where each call goes. The two departures recorded in design.md (open before `dev_merged`, the AC-244.6 wording) are implemented as described. ✔

## Test review

One test-review finding (criterion 1) was resolved before the freeze (commit 013ae837). No unresolved lines.

## Mutation check (report only)

Skipped: no mutation check for shape platform yet.
