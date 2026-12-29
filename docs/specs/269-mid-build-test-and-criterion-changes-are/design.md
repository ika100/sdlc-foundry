# Design — 269 Mid-build test and criterion changes are approved once

## Decisions

- A **correction** is a recorded change to an approved contract (a frozen acceptance test, or another approved spec's criterion) that the build makes and goes on with, held for one approval by the person before the merge. It narrows the hard rule `acceptance-tests-fixed` ("only the user approves … record it, then go on") and the clause of AC-239.3 that a refused `--defer` "reverts the change and escalates with cause `decision`": with an independent review verdict `wrong` the run records a correction instead. AC-239.3's refusal reasons and exit codes stay, so it is not struck; spec 239 gets a Changelog line naming AC-269.1 (plain words, as spec 266 did for AC-171.6). This outlives the feature, so it gets an ADR: `cplat adr add reviewed-test-corrections-wait-for-one-approval --decision "A frozen acceptance test an independent review finds wrong, and a criterion change that follows another spec, are recorded as corrections during the build and held for one approval by the person before the merge; a change to the spec's own criteria stops the build"` (created by the orchestrator, see the report; it references ADR-152, which covers deferred approvals only).
- **Who classifies is code** (A2): the end-of-task check compares every approved spec's criteria with the fork point (the #1512 check, `spec_approved.criteria_changes`) and splits by spec id: the spec being built → stop (AC-269.4), any other spec → a correction it may record (AC-269.3). The check runs inside `cplat spec task-done`, the one call every task makes after its commit (2.4 of the build), so no prompt has to remember it (note 4).
- **The review verdict is recorded by a command**, not read from agent text: `cplat spec corrections review` stores it per red commit in the git dir, refuses `--by coder|tester|quality`, and needs a criterion id in a `wrong` finding. `--correct` reads only that record, so a correction without an independent `wrong` verdict cannot be recorded (note 1). The reviewer is the existing `reviewer` agent; the build reference carries its one-line reply format, so `reviewer.md` does not change.
- **One record design for both kinds of item**, mirroring spec 239: a machine-local ledger `<runs state dir>/spec-corrections.json` (authoritative for list, land and settle on the build's machine), one `spec_corrections` item per correction in the run record (AC-269.6), status changes after the run as follow-up lines (`spec-correction`) the report folds in. The test's accepted content is a record in `cplat-test-approvals.json` with `kind: "corrected"`, so `test_diff` passes exactly that content (AC-269.1) the way it passes a deferred one.
- **A settlement is committed**, so it reaches a remote slot (spec 265) and survives a lost git dir: approving or rejecting writes a Changelog line into the built spec (`correction C<n> approved by the user: …` / `… rejected by the user: …`); a criterion approval also writes the AC-269.8 `approved:` line into the changed spec, which the #1512 check already counts as a new approval. The built spec's lines never start with `approved`, so they never count as an amendment of its own criteria. `corrections.sync` marks ledger entries from these committed lines before the land counts what is pending. Like spec 239's answer lines, a committed line could be written by an agent; the PR section and the `Spec changes awaiting approval` list show every item to the person, which is the guard.
- **The end approval is the existing `escalation` need** (A5): the land escalates cause `decision` with one keyed question per item (`key: C<n>`, suggested `approve`); `cplat dispatch answer --question` accepts `C<n>` (and still `K`), and a keyed question routes to the settle code instead of writing an assumption. No new need kind enters `cplat needs --json`.
- **The land checks after green, before the merge lock** and ignores `gates.approve_specs` (non-goal: no automatic approval). Unattended it escalates; attended it prints the list and exits 5 so `/component:ship` asks the person in one go (AC-269.7). Deferred approvals keep AC-239.8 and never join the list (A8).
- **A rejection returns to build like a land re-plan** (spec 266, note 5): the reject commit puts the frozen content (or the approved criterion text) back, reopens the item's task in `plan.md`, and sets the ship state to phase `build` with `corrections_rebuild`; `cplat component build state --json` lists it as `rebuilds[]` so the coder gets the person's reason. A second `--correct` of a rejected file is refused with an escalate line (AC-269.9). The rebuild uses the unit's existing budget (A9).
- **Path renames are judged by git, not by an agent**: `testdiff_rename` accepts a changed test only when substituting renames that `main`'s history records (since the merge base of the red commit and `main`, files and the directories they imply) turns the last accepted content into the new content exactly (AC-269.5). Accepted files are listed in the run record and the PR, never in the approval.
- Departs from note "The hard rule of the build's test-approval reference … and the PR-gate hint … change wording; both need register entries (spec 168)": the PR-gate hint is a `PlatformError` hint in `scripts/cplat/ship.py`, not a prompt sentence, so the register (prompts only) has no entry for it; the build-test-approval hard rule and every new prompt sentence get entries.
- The logic lives in new modules (`corrections`, `corrections_settle`, `corrections_gate`, `corrections_pr`, `testdiff_correct`, `testdiff_rename`, `spec_corrections`); `spec.py`, `ship.py` and `dispatch_answer.py` only route, so parallel specs touching those long files conflict less.

## Modules

| Module | Responsibility | New / changed |
|---|---|---|
| `scripts/cplat/corrections.py` | ledger (read, write, lock, ids `C<n>`), `person_present()`, `--follows` validation, `record_test`, `record_criterion`, `recorded_criteria`, `pending`, `sync` from committed lines, run-record item | new |
| `scripts/cplat/runs.py` | `correction_followup(run_id, cid, status, reason)` | changed |
| `scripts/cplat/testdiff_rename.py` | `judge(root, red, old, new) -> str \| None` (the `path renamed on main:` text) | new |
| `scripts/cplat/testdiff_correct.py` | review-verdict store, `--correct` checks, judgement (AC-239.3 order), recording | new |
| `scripts/cplat/spec_corrections.py` | `cplat spec corrections` list / `add` / `review` / `approve` / `reject` | new |
| `scripts/cplat/corrections_settle.py` | `approve`, `reject`: commits, approvals file, reopen task, ship state `corrections_rebuild`, push | new |
| `scripts/cplat/corrections_gate.py` | `end_of_task(root, spec, task) -> (code, lines)` for `task-done` | new |
| `scripts/cplat/spec_approved.py` | `criteria_changes` skips a spec whose change is a recorded item | changed |
| `scripts/cplat/spec.py` | `test-diff --correct/--kind/--follows`; `test_diff` reports `corrected`, committed correction approvals and path renames; `task-done` runs the gate; `corrections` subparser | changed |
| `scripts/cplat/corrections_pr.py` | the `Spec changes awaiting approval` and `Paths renamed on main` PR blocks | new |
| `scripts/cplat/ship.py` | PR gate hint, PR blocks, `escalate(..., keys=)`, the land's wait | changed |
| `scripts/cplat/pr_open.py` | `cplat pr open` writes the same blocks | changed |
| `scripts/cplat/dispatch.py`, `dispatch_answer.py` | `--question C<n>`, the keyed-question route | changed |
| `scripts/cplat/buildcmd.py` | `build state` shows `rebuilds` | changed |
| `scripts/cplat/runs_report.py`, `retro.py`, `retro_report.py` | the `spec corrections:` counts | changed |
| prompts | `build-test-approval.md`, `build.md`, `build-pr.md`, `ship.md` | changed |

## Contract

### Words

- **Built spec** `B`: the ship state's `spec` when a ship state exists, else the one `building` spec of `spec.judged_specs`; none or several → the command exits 1 `no single spec is being built here`.
- **Red commit** `RED`: as every `test-diff` call resolves it (spec 211, #869, spec 169).
- **Person present**: `corrections.person_present()` is false when `testdiff_defer.unattended()` is true or `CPLAT_SYSTEM_DIR` is set (A7: a system ship coordinator is refused too).
- **Kinds** (A3): `design`, `existing`, `main-moved` for tests; criterion items have kind `follows`.
- **Follows** `X`: a pull request is `#<n>` or a GitHub pull request URL; anything else is a spec reference resolved against `origin/main` (else `main`). Valid when the PR's `gh pr view --json state` is `MERGED`, or the spec's `spec.md` on main has status `approved`, `building` or `done`. Invalid → exit 1 with `<X>: not an approved spec on main` or `<X>: pull request is not merged`, nothing recorded.

### `cplat spec corrections review <spec> <file> --verdict wrong|right [--kind KIND] --finding TEXT --by AGENT [--task TASK]`

Records the independent review of a frozen test that a task's code fails.

- Exit 2: `--verdict` missing or not `wrong|right`; `--finding` or `--by` missing; `--by` is `coder`, `tester` or `quality` (or ends with `:coder`, `:tester`, `:quality`): `the review is by an agent that is neither the task's coder nor the test's tester`; `--verdict wrong` without a kind of the three, or with a finding that names no criterion id (`AC-<NNN>.<n>`).
- Stores `{verdict, kind, finding, by, task, at}` under `RED` and `file` in `<git dir>/cplat-test-reviews.json` (newest wins) and appends the same plus `file` to the run record's `test_reviews`. Prints `<file>: review recorded (<verdict>[ <kind>])`, exit 0.

### `cplat spec test-diff [BASE] --correct FILE [--task TASK] --kind KIND --reason TEXT [--follows X]`

Order of checks, the first that applies decides:

1. Exit 2: `--kind` not one of the three (argparse `choices`), `--reason` missing, `--kind main-moved` without `--follows`, no `--task` and no task in the review record.
2. `--follows` given and invalid → exit 1 (Words).
3. A ledger entry for `B` and `FILE` with status `rejected` → exit 1: `<FILE>: correction C<n> of this file was rejected (<reason>); no second correction is recorded`, then `  escalate: cplat component ship escalate '<FILE>: the rebuild after the rejected correction C<n> cannot pass' --cause decision --question 'How does the build go on with <FILE> as frozen? (suggested: build the code to the frozen test)'`. Nothing recorded (AC-269.9).
4. No review record for `RED`/`FILE`, or its newest verdict is `right` → exit 1: `<FILE>: no independent review confirms this test is wrong`. Nothing recorded (AC-269.2).
5. Judged against the last accepted content (`testdiff_defer.last_accepted`) with `testdiff_defer.judge(old, new, FILE, answer="correction")`; a refusal prints `<FILE>: refused — <reason>` with exactly the AC-239.3 reasons in their order (`new or deleted file`, `test removed or renamed: <names>`, `criterion ids changed: <ids>`, `adds a skip`, `fewer assertions (<a> before, <b> now)`), exit 1, nothing recorded, the file left as it is.
6. Unchanged content → `<FILE>: unchanged — nothing recorded`, exit 0.

Accepted: records (below) and prints `<FILE>: correction recorded (<kind>), pending the person's approval before the merge`, exit 0. Works attended and unattended (A10). A pending entry of the same file is updated in place and keeps its id.

Records of a test correction:

- approvals file, under `RED`: `{"sha256", "reason", "kind": "corrected", "correction_kind": KIND, "correction": "C<n>", "at", "blob"}`; the replaced record is kept in the ledger as `previous_approval`.
- ledger entry (below), `target: "test"`.
- run record `spec_corrections` item (below).

`test_diff` then reports the file as `pending correction (<kind>): <reason>` and passes while its sha256 is the recorded one.

### Ledger entry and run-record item

Ledger `<runs state dir>/spec-corrections.json`: `{"schema": 1, "entries": [...]}`, written atomically under `<runs state dir>/.corrections.lock`. Entry:

```json
{"id": "C1", "repo": "owner/name", "spec": "<B>", "target": "test|criterion", "target_spec": "<changed spec id or null>",
 "file": "tests/cplat/test_x.py | docs/specs/<id>/spec.md", "kind": "design|existing|main-moved|follows",
 "old": ["<assertion lines removed>"] | {"AC-113.16": "<approved text>"}, "new": ["<assertion lines added>"] | {"AC-113.16": "<new text or null when removed>"},
 "old_lines": {"AC-113.16": "<the whole approved bullet line>"}, "reason": "...", "follows": "<X or null>", "finding": "<review finding or null>",
 "task": "t2", "red": "<sha>", "sha256": "<test content sha or null>", "before_blob": "<blob of the last accepted content or null>",
 "previous_approval": {...} | null, "run_id": "...", "branch": "feature/<B>", "worktree": "<absolute checkout path>",
 "status": "pending|approved|rejected", "at": "<UTC ISO>", "settled_at": null, "settle_reason": null}
```

Ids are `C<n>`, `n` = number of entries of `(repo, spec)` + 1, never reused. Run-record item (`runs.mutate(runs.current_run(root), …)`, upsert by `id`): `id, file, kind, old, new, reason, follows, finding, task, status, at` (AC-269.6). A missing run is never an error.

### `cplat spec corrections <spec> [--json]`

`<spec>` is the built spec. Text: one line per entry `C<n>  <status>  <kind>  <file>  task <task>: <reason>`, or `no spec corrections for <spec id>`. `--json`: the entries as a JSON list. Exit 0; unknown spec exit 1.

### `cplat spec corrections add <spec> --follows X --reason TEXT [--task TASK]`

`<spec>` is the changed spec (AC-269.3). Exit 2: `--follows` or `--reason` missing. Exit 1: `<spec>` is `B` → `<spec id>: a change to the criteria of the spec being built is not a correction: it stops the build`; `<spec>` has no unrecorded criteria change since the fork point → `<spec id>: its approved criteria did not change on this branch`; invalid `X` (Words). Accepted: records an entry with `target: "criterion"`, `kind: "follows"`, `old`/`new`/`old_lines` from `red_scope.criteria` of the fork point and HEAD for the added, changed and removed ids; prints `C<n>: <spec id>: criteria change follows <X> recorded (<ids>)`, exit 0.

`recorded_criteria(root) -> {spec id: {ac id: new text or None}}` over entries of this repo with `target: "criterion"` and status `pending` or `approved`. `spec_approved.criteria_changes` skips a spec whose added, changed and removed ids and their current texts equal one recorded entry's `new`; any further edit is reported again.

### End of a task: `cplat spec task-done <spec> <task>`

Before marking the task done, `corrections_gate.end_of_task(root, spec, task)` runs `spec_approved.criteria_changes` against `red_scope.base_commit` (no base → nothing to check):

- `<spec>` itself changed (AC-269.4) → nothing marked, exit 4. Reason `the build changed the approved criteria of <spec id> itself (<ids>)`; one question `<id>: "<old>" -> "<new>"` per id joined by `; `, then ` (reason: <body of the newest commit since the base that changed this spec.md, else "none given">)? (suggested: put the approved text back and build as approved; amend the spec with /component:spec --amend if the change is wanted)`. In a ship (ship state exists) it calls `ship.escalate(root, reason, "decision", questions=[question])` and prints `ESCALATED (cause decision): <question>`; otherwise it prints `ESCALATE: <reason>` and `QUESTION: <question>`. It records no correction.
- another spec changed and not recorded (AC-269.3) → nothing marked, exit 1, the `criteria_changes` line unchanged (today's PR-gate line), then `  fix: cplat spec corrections add <NNN> --follows <spec|PR> --reason '<why>' --task <task>`.
- another spec changed and recorded → prints `<spec id>: criteria change follows <X>: pending the person's approval before the merge` per spec, marks the task done, exit 0 (`<spec>: <task> done` as today).

### `cplat spec corrections approve <spec> C<n>` and `reject <spec> C<n> --reason TEXT`

`<spec>` is the built spec. Order: exit 2 for a missing id or `--reason` (reject); not person present → exit 1 `only the person approves spec changes`, nothing changed; unknown spec or no pending `C<n>` → exit 1 naming it. Checkout: the entry's `worktree` when it exists and is on the entry's `branch`, else this checkout when it is on that branch, else exit 1 `check out <branch>, or answer with cplat dispatch answer`.

Approve (`corrections_settle.approve(root, spec_id, cid, item=None)`):

- test: approvals record `{"sha256": <entry sha256>, "reason": "correction C<n>", "kind": "approved", "at"}` under the entry's red; built spec Changelog `- <date> correction C<n> approved by the user: <file> (sha256 <64 hex>)`.
- criterion: changed spec Changelog `- <date> approved: <ids, ", "-joined> follow <X> (spec <B>)` (AC-269.8); built spec Changelog `- <date> correction C<n> approved by the user: docs/specs/<id>/spec.md`.
- one commit `docs(spec): approve correction C<n> of <B number>` (`-s`); ledger `approved`; follow-up; prints `C<n>: approved`.

Reject (`corrections_settle.reject(root, spec_id, cid, reason, item=None)`):

- test: the file gets its last accepted content (`before_blob`, else `last_accepted` from git), the approvals record becomes `previous_approval` (removed when null). Criterion: each id's bullet line in the changed spec goes back to `old_lines` (a removed one is re-inserted where it was, an added one removed).
- built spec Changelog `- <date> correction C<n> rejected by the user: <reason>`; the task's `done: true` is removed from `plan.md`; one commit `test(<B number>): reject correction C<n> of <file>` (`-s`); `git push origin <branch>` when the branch has an upstream (a failure is a `note:`; the land's `push_ahead` pushes it later).
- ship state (when one exists, revived from its archive if escalated): `phase: "build"`, `corrections_rebuild: {"tasks": [{"task", "cid", "file", "reason"}]}` (appended).
- ledger `rejected`, `settle_reason`; follow-up; prints `C<n>: rejected; <file> is back to its approved content in <sha7>; task <task> is built again`.

`item=` is the entry taken from the stop's ship state `corrections` snapshot when the ledger has no such entry (a remote unit's clone).

`corrections.sync(root, spec_id)` marks pending ledger entries `approved`/`rejected` from the built spec's committed Changelog lines at HEAD.

`test_diff` passes a refused file whose sha256 equals a committed `correction C<n> approved by the user: <file> (sha256 …)` line of a judged spec as `approved by the user: correction C<n>`, and an approvals record `kind: "approved"` with reason `correction C<n>` as `approved by the user: correction C<n>` (today's wording for approvals).

### Paths renamed on main

`testdiff_rename.judge(root, red, old, new)`: `M` = `origin/main`, else `main`. Candidate pairs: every `R` entry of `git log -M --diff-filter=R --name-status --format= <merge-base(red, M)>..M`, plus for each the directory pairs its common path suffix implies (`a/x/f.py → b/x/f.py` gives `a/x → b/x` and `a → b`). A pair counts when its old path is absent on `M` (`git cat-file -e M:<old>` fails and `git ls-tree M <old>` is empty) and its new path exists on `M`. Replace each counted old path that occurs in `old` as a whole path (not preceded by `[\w./-]`, followed by end, `/` or a non-path character), longest first; when the result equals `new` exactly, return `path renamed on main: <old> -> <new>` (several pairs joined by `, `); else `None`.

`test_diff` applies it last, to files still refused that have both contents; an accepted file reads `<file>: path renamed on main: <old> -> <new>`, exit 0 when all pass. The plain `test-diff` CLI route appends `{"file", "old", "new"}` per pair to the run record's `paths_renamed_on_main` (deduplicated). Any other change caused by `main` moving is a correction with `--kind main-moved --follows X`.

### PR blocks

`corrections_pr.section(repo, spec_id) -> str | None` (None without ledger entries and renames), `apply(body, block)` (replace an earlier block, else insert after the deferred block, else after `runs_built.END`, else append):

```markdown
<!-- cplat:spec-corrections -->
## Spec changes awaiting approval

The build changed these approved test or criterion texts. Nothing merges until you answer each one: `cplat dispatch answer <item> --question C<n> --answer 'approve'` (or `'reject: <reason>'`), or `cplat spec corrections approve|reject <NNN> C<n>`.

- **C1** `tests/cplat/test_x.py` (design, task t2, pending): <reason>
  - old: `<line>` …
  - new: `<line>` …
  - review: <finding>
- **C2** `docs/specs/113-…/spec.md` (follows #1234, task t3, pending): <reason>
  - old: AC-113.16 <text>
  - new: AC-113.16 <text>

## Paths renamed on main

- `tests/cplat/test_y.py`: `templates/a` -> `templates/b`
<!-- /cplat:spec-corrections -->
```

Each heading appears only when it has items. Values go through `feedback.redact`. `ship pr` and `pr open` apply it after the deferred block; a failure is a `note:` line.

### `cplat component ship pr`

`spec_approved.findings` skips recorded items (above), so the PR opens when every changed approved criterion is recorded (AC-269.6). An unrecorded change is refused as today: first line `the branch changed approved criteria without a new approval:` and the lines unchanged; the hint becomes `undo those edits as each line says; a criterion change that follows another spec is recorded with cplat spec corrections add <spec> --follows <spec|PR> --reason '<why>'; a change of this spec's own criteria needs /component:spec --amend and the user's approval`.

### `cplat component ship land`

After the checks are green (the `GREEN:` line) and before `--no-merge` and the merge lock: `corrections.sync`, then `n = len(corrections.pending(root, B))`. With `n > 0`, whatever `gates.approve_specs` is:

- prints `waiting for the person: <n> spec change(s) of <B> need approval before the merge`, then per item `  C<k> <file> (<kind>): <old> -> <new>: <reason>`;
- person present (attended): also `  answer each: cplat spec corrections approve <NNN> C<k> | reject <NNN> C<k> --reason '<why>'`; exit 5, nothing escalated;
- unattended: `ship.escalate(root, <the waiting line>, "decision", questions=[...], keys=["C1", ...])` with one question per item `C<k>: approve the change of <file> (<kind>): <old> -> <new>, because <reason>? (suggested: approve)`, writes `st["corrections"]` (the pending entries) before saving; exit 5.

The PR stays open, nothing merges. `escalate(..., keys=None)` stores `key` in each `st["questions"]` item when given; nothing else changes. With no pending item the land merges as today (AC-269.8); AC-239.8's line stays.

### `cplat dispatch answer <item> --question K|C<n> --answer TEXT`

`--question` accepts an integer `K` (1-based, as today) or `C<n>`. When the stop's question (by key `C<n>`, or the `K`-th) has a `key`, the answer goes to `corrections_settle` in the unit's worktree (local) or the transient clone (remote, then pushed as today), never to `## Assumptions`:

- not person present → exit 1 `only the person approves spec changes`, nothing changed;
- answer (stripped, case-insensitive) starting with `approve` → approve; `reject:` followed by a reason → reject with it; anything else → exit 1 `answer 'approve' or 'reject: <reason>'`, the item stays pending. These refusals are `PlatformError` (exit 1), not `ItemRefused` (exit 2).
- prints `answered C<n>: approved` or `answered C<n>: rejected; task <task> is built again`; the unit's `answers` gets `C<n>`; once every keyed question has an answer the item resumes (`ds.resume_item`), printing `answered: spec <n>; it goes on from land` or, after a rejection, `answered: spec <n>; it goes on from build (rebuild of <tasks>)`.

### `cplat component build state <spec> --json`

Adds `"rebuilds": [{"task", "cid", "file", "reason"}]` from the ship state's `corrections_rebuild` (empty list without one); the text form adds `rebuild: <task> (C<n> rejected: <reason>)` lines.

### Report and retro

`runs_report.aggregate_corrections(kept, followups) -> dict` over the window's run records: items of `spec_corrections` (status from the newest `spec-correction` follow-up for `(run_id, "correction:<id>")`, else the item's) and `paths_renamed_on_main`. JSON key `spec_corrections` (appended after `deferred_test_approvals`): `{"total", "design", "existing", "main_moved", "follows", "approved", "rejected", "pending", "paths_renamed_on_main"}`. Text: `spec corrections: <total> (design <a>, existing <b>, main moved <c>; approved <x>, rejected <y>, pending <z>; paths renamed on main <r>)` (`total` includes `follows` items). `runs.correction_followup` writes `{"followup": "spec-correction", "signature": "correction:<id>", "run_id", "at", "id", "status", "reason"}`. The retro report gets `spec_corrections` for its week's records and renders the same line (shared `runs_report.corrections_line`).

## Data

No schema migration: three new JSON stores (`spec-corrections.json` in the runs state dir, `cplat-test-reviews.json` in the git dir, the approvals file's new `kind: "corrected"`), three new run-record keys (`spec_corrections`, `test_reviews`, `paths_renamed_on_main`), one follow-up kind (`spec-correction`) and two ship-state keys (`corrections`, `corrections_rebuild`).
