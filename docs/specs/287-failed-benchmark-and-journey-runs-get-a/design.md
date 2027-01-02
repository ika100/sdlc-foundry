# Design: 287 Failed benchmark and journey runs get a transcript review

## Decisions

- **Selection is one pure function** (`runs_review_select.select`), used in two places. `runs.finish` calls it to queue a selected run on this machine. The retro calls it on stored records to count the selected runs that were never reviewed. This way "selected" means the same thing on the machine and in the report. ADR: [docs/adr/190-failed-runs-get-a-transcript-review.md](../../adr/190-failed-runs-get-a-transcript-review.md).
- **Journey platform defects are the journey record's extra rounds with cause `platform`** (`journey.stages[].extra_rounds[].cause == "platform"`). Only these are in the record: filed platform issues are not linked to the journey record (note 1). Cost is `usage.totals.cost_usd`, which is a number or `"unknown"`, and `"unknown"` never counts as a breach. Wall-clock time is `journey.total.wall_minutes`.
- **A review is a run-store follow-up of kind `review`** (signature `review`). It sits in the same day folder as the run record, because `runs_store.record_path` takes the day from `run_ended_at` when the line has one. It goes through `runs.followup`, so the buffering, the private-store check and the flush of spec 087 (AC-087.7, .9, .19) apply unchanged. The same signature gives the same path, so a new review overwrites the old one (`--again`, AC-287.4). Follow-ups are not scrubbed by `runs`, so `runs_review` redacts the text itself with `feedback.redact` before it buffers the line.
- **Reviews run at the end of the three commands that own such runs:** `cplat headless`, `cplat platform runs benchmark` (all three variants) and `cplat platform runs journey end`. Each reviews the queued runs of its own run tree: its own run, plus every queued run whose `chain` holds its run id. The review starts after the run record is written, and the command adds one closing line. A `cplat headless` inside a benchmark (`CPLAT_BENCHMARK` set) reviews nothing, because the benchmark reviews the whole tree once the tree ends. Any other selected run (for example an escalated headless `dispatch` record) stays pending until `cplat platform runs review --pending`. Reviewing inside `runs.finish` would have stopped the dispatcher loop, or a ship's caller, for up to 10 minutes.
- **The weekly limit counts reviewer sessions per machine.** It is the number of distinct run ids for which a reviewer session started in the current ISO week (UTC), taken from the local ledger. A run found `unreviewable` starts no session and does not count. The run store cannot give the count: it may be unreachable while the count is needed.
- **Only the weekly limit leaves a stored marker** (status `pending`, reason `weekly limit`), so that the retro can show `not reviewed (weekly limit)` (AC-287.1). A reviewer that times out, fails or answers badly stores nothing (AC-287.5). The retro counts such runs as `not reviewed`, because they are selected and have no review.
- **The reviewer sees only a temporary copy of the run's transcripts.** The working folder is a new temporary directory with a copy of each readable session transcript and its `subagents/` folder. The flags are `--tools Read,Grep,Glob`, `--permission-mode dontAsk`, `--setting-sources project` (the folder has no project settings, so no user allow rule applies) and `headless.NO_MCP`. GitHub tokens and every `CPLAT_*` and `CLAUDE_CODE_SESSION_ID` variable are removed from the environment, so the reviewer is not counted in any run. The copy is deleted afterwards. A symlink would have left the real projects folder one `..` away.
- **Finding length:** the finding is redacted first and then cut to 300 characters. A longer answer is not rejected, because AC-287.3 lists only class, session and pointer as reasons to reject.
- **`CPLAT_REVIEW=off`** turns the automatic review off. The selected runs are still queued, and no closing line is printed. The test suite sets it in an autouse fixture (the pattern of `CPLAT_PLUGIN_CHECK=off`), so the exact-output tests of headless, benchmark and journey keep passing. The tests of spec 287 remove it.
- **`/platform:runs` is not changed.** The new form is listed in `docs/run-records.md` and in `cplat platform runs --help`. Changing the command prompt would need a plugin release and a new prompt-size baseline for one line.

## Modules

| Module | Responsibility | New / changed |
|---|---|---|
| `scripts/cplat/runs_review_select.py` | `select`, `rule_text`, `CLASSES`, the local queue (`note`, `entries`, `update`), the weekly ledger | new |
| `scripts/cplat/runs_review_session.py` | transcript copy, reviewer prompt, the `claude -p` call, answer check, redaction | new |
| `scripts/cplat/runs_review.py` | `review_one`, `after`, the stored follow-up, the CLI `cplat platform runs review` | new |
| `scripts/cplat/runs.py` | `finish` calls `runs_review_select.note(rec)`; `main` sends `review` to `runs_review.main` | changed |
| `scripts/cplat/runs_store.py` | `record_path`: the day of a follow-up is `run_ended_at` when present | changed |
| `scripts/cplat/runs_report.py` | `aggregate` skips `review` follow-ups in its per-run filing count | changed |
| `scripts/cplat/headless.py`, `runs_bench.py`, `runs_bench_system.py`, `runs_bench_injection.py`, `runs_journey.py` | call `runs_review.after(rid)` and print its line | changed |
| `scripts/cplat/retro_causes.py` | the `failure_causes` section: build, render, evidence refs, private texts | new |
| `scripts/cplat/retro.py`, `retro_report.py` | wire the section in; `leaks` also finds review texts | changed |
| `scripts/cplat/retro_proposals.py`, `assets/retro-prompt.md` | failure-cause evidence, the quote check | changed |

## Contract

### Cause classes (AC-287.3)

`CLASSES = ("platform-defect", "agent-behaviour", "wrong-result", "spec-gap", "environment", "external", "slow", "unknown")`. The retro lists them in this order.

### Selection (AC-287.1)

```python
def select(rec: dict, child_selected: Callable[[str], bool]) -> str | None
    # -> "benchmark" | "journey" | "headless-escalated" | None; checks the rules in this order
```

- `"benchmark"`: `kind == "benchmark"` and (`outcome != "done"`, or `benchmark.grade` is a dict with a non-empty `failing` or a non-empty `error`).
- `"journey"`: `kind == "journey"` and (`outcome != "done"`, or `journey.total.wall_minutes > 90`, or `usage.totals.cost_usd` is a number `> 14`, or the count of `journey.stages[].extra_rounds[]` with `cause == "platform"` is `> 0`).
- `"headless-escalated"`: `mode == "headless"` and `outcome == "escalated"`, except for a record with `kind == "headless"` where some id in `ships` has `child_selected(id)` true.
- Every other record gives `None`.

`rule_text(rec, child_selected) -> str` gives the refusal of AC-287.5. Its text is `run <id> was not selected for review (AC-287.1): it is a <outcome> <kind> run in <mode> mode; only failed or wrongly graded benchmark runs, journeys that are not done or broke the guard (over 90 wall-clock minutes, over USD 14, more than 0 platform defects) and escalated runs in headless mode are reviewed`. For the headless exception the text is `... its driven ship run <ship id> is reviewed instead`.

### Local state (this machine only, under `runs._locked()`)

- `<runs.state_dir()>/review/queue.json`: `{run_id: entry}`. `note(rec)` writes an entry when `select` is not `None`; `child_selected` means "in the queue". An entry holds `run_id, kind, mode, outcome, started_at, ended_at, rule, chain` (the ancestor run ids, taken by walking `parent` through the active records when the run finishes), `sessions` (`usage.sessions`), `steps` (`[{name, started_at, ended_at}]` from `phases`, plus `journey.stages` that ran), `facts` (the redacted escalation reason and cause, `benchmark.result_check`, the grade line, the journey's wall minutes, cost and platform rounds), `status` (`pending|reviewed|unreviewable`), `reason` and `class`.
- `<runs.state_dir()>/review/sessions.jsonl`: one line `{"run_id", "at"}` for each reviewer session that started. The weekly count is the number of distinct `run_id` whose `at` falls in the current ISO week. `WEEKLY_LIMIT = 20`.

### Reviewer session (AC-287.2, AC-287.3, AC-287.5)

```python
def review_session(entry: dict, model: str, *, timeout_s: int = 600) -> Accepted | Rejected | Failed | Unreviewable
```

- **Unreviewable**, with no session: no sessions recorded (`no session recorded`), or none of the sessions has a readable transcript under `runs_usage.projects_root()` (`transcript not found` or `transcript unreadable`). When only some transcripts are readable, the reviewer gets those.
- The command is `[claude, "-p", prompt, "--model", model, "--tools", "Read,Grep,Glob", "--permission-mode", "dontAsk", "--setting-sources", "project", *headless.NO_MCP, "--output-format", "json", "--max-turns", "40"]`, with `cwd` set to the copy folder and `claude` taken from `$CPLAT_CLAUDE` or `claude`.
- **Failed(why)** leaves the run pending and stores nothing. The reasons are `reviewer timed out after 10 min`, `claude is not installed`, `no Claude credential: <last line>` (exit not 0 and the output matches `/login|api key|credential|unauthori[sz]ed|not logged in/i`) and `reviewer failed: <last line>`.
- The reviewer's answer is the last JSON object in the `result` text: `{"class": str, "session": str, "step": str, "finding": str}`.
- **Rejected(why)**: every string is redacted first. Then the checks run in this order, each with its message:
  1. no object: `the answer holds no review object`
  2. class not in `CLASSES`: `class "<x>" is not a cause class`
  3. `session` or `step` missing or empty: `no evidence pointer`
  4. session not in the entry's `sessions`: `session <x> is not one of the run's sessions`
  5. step not among the entry's step names and not `unphased`: `step "<x>" is not a phase or stage of the run`
  6. empty finding: `no finding`
- **Accepted** holds `class`, `evidence = f"{session} {step}"` and `finding = redact(finding)[:300]`, plus `tokens` and `cost_usd` from the result (or `None`).

### Stored review (AC-287.4): one follow-up line

```json
{"schema": 1, "followup": "review", "signature": "review", "run_id": "<id>", "at": "<review time, UTC Z>",
 "run_ended_at": "<the run's ended_at>", "run_kind": "benchmark", "rule": "benchmark|journey|headless-escalated",
 "status": "reviewed|unreviewable|pending", "model": "haiku|<model>|null", "class": "<class>|null",
 "evidence": "<session_id> <step>|null", "finding": "<≤300 chars, redacted>|null", "reason": "<text>|null",
 "usage": {"tokens": 0, "cost_usd": 0.0} | null}
```

- `reviewed` has class, evidence, finding and model set, and `reason` null.
- `unreviewable` has `reason` set, and class, evidence, finding and model null.
- `pending` is written only with `reason: "weekly limit"`.
- The path is `runs/<run_ended_at Y/M/D>/<run_id>.review.<sha1("review")[:12]>.json`.

### Closing line (AC-287.2)

`after(root_run_id: str | None) -> str | None` never raises and is printed as the last line of the command. It returns `None` when `CPLAT_REVIEW=off`, when the tree has no queued pending run, or (in `headless`) when `CPLAT_BENCHMARK` is set. Otherwise it returns:

```
review: <run_id> <class>[; <run_id> unreviewable (<reason>)][; <run_id> pending (<why>)]
```

`<why>` is `weekly limit`, a Failed reason, or `answer rejected: <Rejected message>`. The line holds no finding and no evidence pointer. It does not change the exit code. A store warning, if any, goes to stderr as spec 087 writes it.

### CLI (AC-287.5)

```
cplat platform runs review <run_id> [--again] [--model M]
cplat platform runs review --pending [--model M]
```

- `--model` is checked with `settings._check(model, "--model")` and defaults to `haiku`.
- `review <run_id>` looks for the record in the queue, then in the local buffer, then in the run store (the days from the run id's date to today, at most 14). Its outcomes:
  - not found: `ERROR: run <id> not found on this machine or in the run store`, exit 1.
  - not selected: `ERROR: ` plus `rule_text`, exit 1.
  - already `reviewed` or `unreviewable` without `--again`: `ERROR: run <id> already has a review (<class or unreviewable>)`, with `fix: cplat platform runs review <id> --again`, exit 1.
  - otherwise it prints `review <run_id>: <state>` (the closing-line state) and exits 0 when the run is reviewed or unreviewable, 1 when it is pending.
- `--pending` reviews every `pending` queue entry, oldest `ended_at` first. After the weekly limit it starts no further session: each remaining run prints `pending (weekly limit)` and gets its marker stored. It prints one `review <run_id>: <state>` line per run, then `reviewed <n>, unreviewable <n>, pending <n>`, and exits 0. With nothing pending it prints `no pending reviews`.
- `--again` also works on a `reviewed` run and replaces its stored review. A new session counts toward the weekly limit only if the run has no session yet this week.

### Retro section (AC-287.6, AC-287.7)

`retro_causes.section(records, followups, week) -> dict` is stored as `report["failure_causes"]`. It groups runs by the week of `run_ended_at` (reviews) and of `ended_at` (records), and keeps the newest review per run id (by `at`).

```json
{"classes": {"<class>": {"current": 0, "previous": 0, "diff": 0}},
 "reviewed": {"current": 0, "previous": 0}, "unreviewable": {"current": 0, "previous": 0},
 "not_reviewed": {"current": 0, "previous": 0}, "not_reviewed_weekly_limit": {"current": 0, "previous": 0},
 "run_ids": {"<class>": ["<run_id>"]},
 "runs": {"<class>": [{"run_id": "", "evidence": "", "finding": ""}]},
 "no_data": true}
```

- All 8 classes appear in `classes`.
- `not_reviewed` counts records that `select` picks and that have no `reviewed` or `unreviewable` review. It includes the weekly-limit ones; `not_reviewed_weekly_limit` is that subset.
- `run_ids` and `runs` are for the covered week only.
- `no_data` is true when the covered week has no `reviewed` review.

`retro_causes.render(sec, public: bool) -> str` gives `## Failure causes`, then either `no data for this week` (when `no_data`) or the table `| cause | runs | prev | diff |` with one row per class and the diff signed (`+1`, `0`, `-2`). Then the line `unreviewable <n> (prev <n>) · not reviewed <n> (prev <n>), weekly limit <n> (prev <n>)`, then `runs per cause: <class>: <id>, <id>; …` (or `runs per cause: none`).

- Private only: one `- <class> <run_id> <evidence> — <finding>` line per run.
- The public body holds nothing else. `retro_report.leaks` also returns `finding of run <id>`, `evidence of run <id>` or `session <id>` for any finding, evidence pointer or session id of the section found in the public text, and `retro post` refuses to post as it does for a private name (AC-090.11).

### Proposals (AC-287.8)

- The evidence index gets `failure_causes.<class> = <current count>` only for classes other than `unknown` whose count is at least 3. Any other `failure_causes.*` ref does not match and is dropped, as all unmatched evidence is. The previous index has `failure_causes.<class>` for every class.
- Public evidence text for such a ref is `<class>: <n> runs`.
- `validate` refuses a spec proposal whose title, problem or spec_line shares 30 or more consecutive characters with a finding of `report["failure_causes"]["runs"]`, after lowercasing and collapsing whitespace. The refusal is `refused spec proposal <i> "<title>": quotes a review finding`, and it is checked before the limit of 5, so such a proposal does not use a slot. Every other rule of AC-090.7 and AC-090.8 is unchanged.

## Data

No schema change to the run record. The store gains the `review` follow-up files described above. Older readers ignore unknown follow-up kinds, except `runs_report.aggregate`, which is fixed in the plan.
