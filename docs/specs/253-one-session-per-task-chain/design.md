# Design — 253 One session per task chain

## 1. The rule

`units.one_session(tasks, levels)` is true when the plan has at most 2 tasks, or every topological level holds one task and none is `parallel_safe`. `units._whole_plan_one_session(tasks)` applies it to the **whole committed plan** (done tasks included, a dependency cycle → false), so marking tasks done never changes the split.

`units._ids_from` derives the task units of the tasks not kept from an earlier derivation. When the rule holds, they are one unit `task:<id>,<id>,…`: the levels in order, plan order inside a level. Otherwise the units are cut by `_task_units` per level, as before (specs 131, 159). `--parallel` (`$CPLAT_PARALLEL_TASKS`) is not read for the rule (assumption A1).

## 2. The unit `task:<id>,<id>…`

- `tasks_of` returns the ids of a `task:` unit in order, like those of a `batch:` unit; every rule built on it (`_evaluate`, `done_without_session`, `_derive`, the kept units of `prepare`) holds for several ids unchanged. The unit is done when every task is `done: true` in a commit; `missing` names the open ones.
- A partly done unit keeps its id: `prepare` keeps only done units, and the next derivation yields the same id, because the decision reads the whole plan. The stall rule is the one of every unit (a session that moved the head is progress).
- `next_step` of a unit with several ids names them in order and says to mark each done and commit.
- `briefing.kind` maps a `task:` unit with any number of ids to `task` (the sections of a sequential task: Phase 0, Phase 2, 2.1, 2.3, 2.4, 2.4a). `KNOWN_UNITS` and the rules-check units name the form.
- `plugins/component/references/unit-mode.md`: the row key becomes `task:<id>,<id>…`; the row says to build each task in turn, sequential, a done one skipped, with `cplat spec task-done` and Phase 2's commit per task. The file does not grow: wording elsewhere in it is trimmed.

## 3. The dispatcher

`dispatch_agent._batches` returns false when `_whole_plan_one_session` holds, so a plan of 1 or 2 tasks is `single` mode (`--parallel 1`), which matches its units.

## Contract

No new command, flag, file or state key. The units file keeps its shape; only the ids of task units of such plans change.
