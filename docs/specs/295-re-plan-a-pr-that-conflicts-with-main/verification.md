# Verification — 295 Re-plan a PR that conflicts with main automatically

**Commit:** 3e310749 · **Base:** d4679380 · **Trace:** 7/7 criteria named by tests

This is review cycle 2. Cycle 1 (at 88a33a53) found AC-295.5 TEST LOOSER and two deviations that were not acceptable. Commits c666ea64 (test) and 3e310749 (fix) address them.

| Criterion | Verdict | Tests | Implementation | Notes |
|---|---|---|---|---|
| AC-295.1 | met | `tests/cplat/test_dispatch_land_ship_unit.py::test_a_conflict_of_a_ship_units_land_goes_back_to_the_build`, `::test_the_dispatcher_starts_a_back_to_build_unit_again_without_escalating_it` | `scripts/cplat/dispatch_units.py:810` (`land_pr(..., ship_unit=)`), `:823-826` (catches `Unresolvable` and routes it to `_back_to_build`), `:798` (`_back_to_build` → `land_replan.back_to_build`, `land_replan.py:66-81`), `:795` (exit 3) | The tests assert exit 3, `landed: back-to-build`, the exact summary line, ship state `phase: build` with `paths == ["f.txt"]` and count 0, no `escalated`, no merge, `restart(count=False)` and the `u1 back to build: …` line. |
| AC-295.2 | met | `tests/cplat/test_land_merge_ship_mode.py` (7 AC-295.2 tests), `tests/cplat/test_171_land.py::test_after_three_regeneration_rounds_in_one_land_it_stops`, `tests/cplat/test_184_land_adr.py`, `tests/cplat/test_184_land_rules.py` | `scripts/cplat/land_merge.py:617-672` (`regenerate` in ship mode: `:649` carries ahead commits, `:656`/`:671` pushes a branch that already contains main, `:658` trial merge, `:662` push without force), `:427` (`_human` ship wording), `:555-557` (now passes `ship_mode`); `scripts/cplat/ship.py:2037-2046` | The tests cover a refused update followed by a clean trial: main is merged, the local commit is carried, the PR head is fast-forwarded (no force) and merged, and the output never says "rebase is a human decision". They also cover the dispatcher's land both ways (back to build with paths, or merged), and a precondition stop that names the condition without the phrase. **The `Unresolvable` at `land_merge.py:574` (and `:585`, `:591`, `:601`) is no breach.** Each one carries `paths`. In a ship's land, `ship.py:2037-2046` and `dispatch_units.py:823-826` catch it and replace its message with the `back to build:` line, so that wording never reaches the output. It survives only in the guarded cases of AC-295.7 (one-session build, second conflict) and outside a ship (`pr.py:161`). |
| AC-295.3 | met | `tests/cplat/test_land_replan_start_295.py::test_a_clean_checkout_on_another_branch_is_switched_to_the_ships_branch`, `::test_a_diverged_branch_is_joined_by_a_merge_without_force_or_rebase`, `::test_a_diverged_branch_whose_merge_conflicts_stops_naming_the_paths` | `scripts/cplat/land_replan.py:328` (checkout), `:336-339` → `_join_diverged` (`merge --no-ff`, `commit -s`, or else `merge --abort` and `CannotStart`, `:255-258`), `:261-274` (`begin` → `_stop`) | The tests assert that both commits are ancestors of HEAD (no rebase or reset) and that nothing is pushed. On a conflict they assert rc 4 and one `STOPPED: the land re-plan could not start:` line that names `shared.txt` and `<branch> and origin/<branch> have diverged`. They also assert a clean tree and cause `decision`. |
| AC-295.4 | met | `tests/cplat/test_land_replan_start_295.py::test_uncommitted_changes_are_saved_on_a_local_ref_and_the_re_plan_starts` | `scripts/cplat/land_replan.py:225-245` (`_set_aside`: temporary index, `commit-tree -p HEAD`, `update-ref refs/cplat/set-aside/…`, `reset --hard` only after the save, the `SET ASIDE` line) | The test asserts the `SET ASIDE 2 changed files to refs/cplat/set-aside/…` line, that the ref's parent is HEAD, the saved content and a clean tree. It also asserts that `git stash list` is empty, that the remote has no `refs/cplat` and that the PR head is unchanged. |
| AC-295.5 | met | `tests/cplat/test_land_replan_start_295.py::test_a_layout_it_cannot_edit_stops_once_with_the_condition_named`, `::test_a_re_plan_without_ship_state_stops_with_the_same_prefix`, `::test_the_answer_to_the_could_not_start_stop_goes_on_from_build` (new, c666ea64) | `scripts/cplat/land_replan.py:261-274` (`begin`: prefix plus condition, exit 4), `:84-93` (`_stop`: phase `land`, state `stopped`, escalate `decision`); answer: `scripts/cplat/dispatch_answer.py:194-196`, `land_replan.py:108-117` (`is_land_stop`), `:120-124` (`reopen_stop`: phase `build`, count 0, pending) | The new test removes plan.md and calls `land_replan.begin`. It asserts rc 4 and exactly one `STOPPED: the land re-plan could not start:` line, and that the ship state is phase `land` / `stopped`. It then runs `cplat dispatch answer spec-7` and asserts the exact line `answered: spec 007; it goes on from build (re-plan after a land conflict)`, with phase `build`, count 0 and state `pending`. The count is 0 before the answer too, but that is the real precondition: `start` raises the count only after it has started (`land_replan.py:387`), so a could-not-start stop always holds the count that was set at the land. The reset for a higher count is `reopen_stop`'s constant 0 (`:123`). The earlier tests assert the prefix, the named condition and cause `decision`. |
| AC-295.6 | met | `tests/cplat/test_units_replan_unit.py` (all 9 tests) | `scripts/cplat/units.py:417` (`replan` unit while pending with `pre`), `:171`, `:323` (checkpoint `land_replan.commit`), `:378` (instruction); `scripts/cplat/supervisor.py:240`; `scripts/cplat/land_replan.py:453` (`assigned`); `scripts/cplat/runs_built.py:287` | The supervisor runs `replan` and then `task:t1`, with no person involved. `replan-commit` puts the unassigned `extra.txt` in the `files` of exactly one task. The PR block prints `land re-plan: extra.txt joined t2 (no task listed it)`. The architect is simulated, as any agent step is in unit tests. |
| AC-295.7 | met | `tests/cplat/test_dispatch_land_ship_unit.py::test_a_second_conflict_of_the_same_run_still_stops_for_a_decision`, `::test_the_land_of_a_remote_claim_and_of_a_fix_unit_keeps_its_stop`, `::test_a_one_session_ship_unit_is_not_re_planned`; `tests/cplat/test_land_merge_ship_mode.py::test_pr_wait_merge_outside_a_ship_*` (2) | `scripts/cplat/dispatch_units.py:802` (one-session, pathless and `count >= 1` keep `merge-failed`); `land_replan.py:71-77`; `land_merge.py:430`, `:633` (non-ship wording unchanged); `pr.py:161` | The tests cover a second conflict (escalated `decision`, no second re-plan), a remote claim and a fix unit (`merge-failed`, no `land_replan`), a one-session build (no re-plan) and `pr wait --merge` (which keeps "rebase is a human decision" and records no `land_replan`). |

## Non-goals

- No automatic resolution of conflict markers: paths that stay unsettled still go back to the build (`land_merge.py:573-575`). ✔
- At most one land re-plan per run: `count >= 1` still stops (`dispatch_units.py:802`, `land_replan.py:71`). ✔
- No re-plan for remote claims, gitops PRs or one-session builds. ✔
- No rebase or force-push: `_join_diverged` merges, and `regenerate` pushes without `--force` (`land_merge.py:662`). ✔
- Uncommitted changes are never discarded: `reset --hard` runs only after the ref is written (`land_replan.py:225-245`). ✔
- No template-owned layout changes. ✔

## Deviations from the plan

- `scripts/cplat/briefing.py` and `tests/cplat/support_211.py` are outside every task's `files`. They register the `replan` unit in the briefing mapping. Acceptable: this follows from t4.
- `tests/cplat/test_171_land.py`, `test_184_land_adr.py`, `test_184_land_rules.py` and `test_land_merge_own_spec.py` are outside every task's `files`. They update assertions that AC-295.2 supersedes for `entry == "ship"` only; the non-ship branch still asserts the old wording. Acceptable.
- `tests/cplat/test_172_quiet.py` is outside every task's `files` and unrelated to spec 295: it drops `PYTEST_ADDOPTS` from a nested runner. Acceptable as a test-environment fix; it would be better as its own change.
- `docs/run-gates.md:147`, which cycle 1 flagged, is fixed in 3e310749. It now says that a ship's land sends the conflict back to the build or stops as "could not be brought up to main", and that the land stops with "rebase is a human decision" only elsewhere. Acceptable.
- The ship-mode wording of a failed `git merge`, which cycle 1 flagged as a contract difference, is fixed in 3e310749: `_merge_base` takes `ship_mode` (`land_merge.py:542`, `:555`, `:557`), and `regenerate` passes it (`:658-659`). No test covers this path (`git grep "git merge failed" tests/cplat` is empty). Acceptable: neither trial outcome that the criterion names takes this path, and the change is a one-flag pass-through to `_human`, whose ship wording the AC-295.2 tests already cover.
- The duplicate `import core` in `land_replan.py` is removed (3e310749). ✔
- `docs/rules/README.md` is listed in t4 but unchanged (the plan called for it only if `rules check` asked). Acceptable.
- All tasks are `done: true`. No `ux.md` applies (platform spec).

## Contract

Matches `design.md`, including the ship-mode `<url> could not be brought up to <base>: …` wording for a failed `git merge`, which is now fixed. ✔ `land_pr(..., ship_unit=)`, exit 3, `Mode.ship`, `regenerate(..., mode)`, `CONFLICT_HINT`, `CannotStart`/`begin`, the set-aside ref format, the `replan` unit and the `assigned` record all match.

## Tightened acceptance tests

| File | Reason | Asserts the criterion as written |
|---|---|---|
| `tests/cplat/test_land_replan_start_295.py` | AC-295.5: no test answered the could-not-start stop; the new test checks the answer line, count 0 and phase `build` | yes: a real `begin` stop, then `cplat dispatch answer` and the exact output line, phase `build`, count 0 |

**Result:** pass

## Mutation check (report only)

0 of 20 mutants tested in 90 s (time budget of 90 s, `--budget`); the score covers the tested ones.

No mutant was tested: the acceptance tests alone used the time budget (spec 152, report only).
