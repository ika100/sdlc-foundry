# Verification — 253 One session per task chain

**Result:** pass
**Base:** c10ff178 · **Trace:** 5/5 criteria named by tests

| Criterion | Verdict | Tests | Implementation | Notes |
|---|---|---|---|---|
| AC-253.1 | met | `tests/cplat/test_253_task_chain.py::test_a_chain_of_three_tasks_is_one_unit_in_dependency_order_ac_253_1` (at `--parallel` 3 and 1), `::test_a_chain_with_a_parallel_safe_task_keeps_one_unit_per_task_ac_253_1`, `::test_a_ship_of_two_tasks_starts_one_session_for_both_ac_253_1_ac_253_2` | `scripts/cplat/units.py:135` (`one_session`), `:150` (`_ids_from`), `:173` (`_whole_plan_one_session`) | Dependency order, not id order (`tA` after `t2` alphabetically, first in the unit). One supervisor session for the unit, asserted on the fake `claude`'s session log. |
| AC-253.2 | met | `::test_two_independent_parallel_safe_tasks_are_one_unit_ac_253_2`, `::test_two_tasks_run_in_dependency_order_ac_253_2`, `::test_one_task_is_one_unit_ac_253_2` | `scripts/cplat/units.py:135` | Two `parallel_safe` tasks with disjoint files are one `task:` unit, not a batch. |
| AC-253.3 | met | `::test_independent_tasks_keep_their_batch_and_task_units_ac_253_3`, `::test_three_independent_tasks_keep_their_batch_ac_253_3`, plus the unchanged spec 131 and 159 unit tests (`test_units_131.py`, `test_159_batch_units.py`) | `scripts/cplat/units.py:150` | Guard: the 3-task fixtures keep `batch:t1,t2` + `task:t3`, `batch:t1,t2,t3`, and one unit per task at `--parallel 1`. |
| AC-253.4 | met | `::test_a_chain_unit_is_done_only_when_every_task_is_and_names_the_open_ones_ac_253_4`, `::test_a_partly_done_chain_runs_again_for_the_rest_and_is_no_stall_ac_253_4` | `scripts/cplat/units.py:129` (`tasks_of`), `_evaluate`, `prepare` | After t1 is committed done, `missing` names `t2, t3` only; a fresh `prepare` (a new run after an escalation) keeps the id `task:t1,t2,t3` open; the checkpoint comes with the last task. A session that built only the first task is no stall. |
| AC-253.5 | met | `::test_a_chain_unit_gets_the_sections_of_a_sequential_task_ac_253_5`, `::test_the_next_step_of_a_chain_names_its_tasks_in_order_ac_253_5`, `::test_the_dispatcher_builds_a_plan_of_two_tasks_as_single_and_three_independent_as_team_ac_253_5` | `scripts/cplat/briefing.py:83`, `scripts/cplat/units.py:346`, `scripts/cplat/dispatch_agent.py:240`, `plugins/component/references/unit-mode.md` (row `task:<id>,<id>…`) | Same headings as `task:<id>` (no worktree probe). The row's wording is left to the eval gate (ADR-103); the test checks the row is in the briefing and names `cplat spec task-done`. |

## Non-goals

Plans with independent tasks keep their units (AC-253.3). Phase 2 inside a session is unchanged: `build.md` is not touched. Budgets and the stall rule are unchanged. ✔

## Deviations from the plan

None. One task, `done: true`. The unit-mode reference changed within its byte count (2210 → 2209), `cplat platform rules check` is green, and the component plugin has a patch bump.

## Contract

Matches `design.md`. ✔

## Mutation check (report only)

Skipped: no mutation check for shape platform yet.
