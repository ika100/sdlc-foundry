---
spec_id: 253-one-session-per-task-chain
shape: platform
spec_hash: ede129f37970
summary: "A plan of at most 2 tasks, or a chain without parallel_safe tasks, is one task: unit that one session builds in order"
tasks:
  - id: t1
    title: "Units, briefing, dispatcher mode and the unit-mode row"
    files: [scripts/cplat/units.py, scripts/cplat/briefing.py, scripts/cplat/dispatch_agent.py, plugins/component/references/unit-mode.md, tests/cplat/units131_support.py, tests/cplat/dispatch_world.py, tests/cplat/support_211.py, tests/cplat/test_211_briefing.py, tests/cplat/test_869_round_trips.py, docs/unattended-delivery.md, docs/AGENTS.md, docs/changelog.d/253-one-session-per-task-chain.changed.md, plugins/component/.claude-plugin/plugin.json, .claude-plugin/marketplace.json, tests/cplat/test_253_task_chain.py, docs/backlog.md]
    covers: [AC-253.1, AC-253.2, AC-253.3, AC-253.4, AC-253.5]
    parallel_safe: false
    depends_on: []
    done: true
---

# Plan — 253 One session per task chain

The contract is [design.md](design.md). One task. The unit-mode reference changes, so the component plugin gets a patch bump; the prompt does not grow.

## t1 — Units, briefing, dispatcher mode and the unit-mode row

**Files:** as listed above.
**Covers:** AC-253.1 to AC-253.5
**Goal:** the units of a one-session plan are one `task:<id>,<id>…` unit; resume keeps its id; the briefing and the dispatcher's mode follow.

**Implementation notes:**
- `units.one_session`, `_whole_plan_one_session`, `_ids_from`, `tasks_of`, `next_step` as in design.md.
- `briefing.kind` accepts several ids for `task:`; `KNOWN_UNITS` and `_PROBLEM_UNITS` name the form.
- `dispatch_agent._batches` is false for a one-session plan.
- The fake `claude` of the spec 131 world runs a `task:` unit like a `batch:` unit (all its open tasks, or the first with `first-only`); the dispatcher world's `team` plan has 3 independent tasks.

**Done when:** `tests/cplat/test_253_task_chain.py` passes, plus the unit, briefing, headless and dispatcher tests of specs 131, 159, 163, 203 and 211.
