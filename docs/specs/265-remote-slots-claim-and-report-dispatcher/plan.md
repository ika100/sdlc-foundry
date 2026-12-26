---
spec_id: 265-remote-slots-claim-and-report-dispatcher
shape: platform
spec_hash: e882d4555696
summary: cplat dispatch claim / build-claim / report-claim let a slot on another machine take, build and report a dispatcher unit through two schema'd JSON documents; progress and the ship checkpoint travel on the unit branch, budget, holds, needs and landing stay with the dispatcher
tasks:
  - id: t1
    title: The claim and outcome documents (build, validate, issue sha256)
    files: [scripts/cplat/claim_docs.py, tests/cplat/test_claim_docs.py]
    covers: [AC-265.1, AC-265.3, AC-265.8, AC-265.13]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t2
    title: Usage-limit end mode of headless runs
    files: [scripts/cplat/usagelimit.py, scripts/cplat/headless.py, tests/cplat/test_usagelimit_end.py]
    covers: [AC-265.6]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t3
    title: Run record import and environment-only credentials
    files: [scripts/cplat/runs.py, scripts/cplat/unattended.py, tests/cplat/test_runs_import.py, tests/cplat/test_unattended_env.py]
    covers: [AC-265.3, AC-265.7]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t4
    title: The ship checkpoint file on the unit branch
    files: [scripts/cplat/dispatch_checkpoint.py, tests/cplat/test_dispatch_checkpoint.py]
    covers: [AC-265.4, AC-265.5]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t5
    title: json_outputs knows the two public documents
    files: [scripts/cplat/json_outputs.py, tests/cplat/test_json_outputs_unit.py]
    covers: [AC-265.11]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t6
    title: The admission step
    files: [scripts/cplat/dispatch_admission.py, tests/cplat/test_dispatch_admission.py]
    covers: [AC-265.12]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t7
    title: The claim store of the dispatcher
    files: [scripts/cplat/dispatch_claims.py, tests/cplat/test_dispatch_claims.py]
    covers: [AC-265.1, AC-265.4, AC-265.8]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t8
    title: Unit ends without a worktree, stuck reason, land_pr, start re-check
    files: [scripts/cplat/dispatch_units.py, scripts/cplat/dispatch_notify.py, tests/cplat/test_dispatch_units_remote.py]
    covers: [AC-265.7, AC-265.8, AC-265.9]
    parallel_safe: true
    depends_on: [t7]
    done: true
  - id: t9
    title: Claims in the budget booking and the machine's slot pool
    files: [scripts/cplat/dispatch_budget.py, scripts/cplat/run_slot.py, tests/cplat/test_dispatch_budget_remote.py]
    covers: [AC-265.1, AC-265.7, AC-265.8, AC-265.9]
    parallel_safe: true
    depends_on: [t7]
    done: true
  - id: t10
    title: Remote slots in status, plan, report and wait
    files: [scripts/cplat/dispatch_view.py, tests/cplat/test_dispatch_view_remote.py]
    covers: [AC-265.1, AC-265.8, AC-265.9]
    parallel_safe: true
    depends_on: [t7]
    done: true
  - id: t11
    title: Answers to the stop of a remote unit
    files: [scripts/cplat/dispatch_answer.py, tests/cplat/test_dispatch_answer_remote.py]
    covers: [AC-265.5]
    parallel_safe: true
    depends_on: [t4, t7]
    done: true
  - id: t12
    title: The build command on the slot
    files: [scripts/cplat/dispatch_build_claim.py, tests/cplat/test_dispatch_build_claim.py]
    covers: [AC-265.3, AC-265.4, AC-265.6, AC-265.13]
    parallel_safe: true
    depends_on: [t1, t2, t3, t4]
    done: true
  - id: t13
    title: Ends of remote units on the dispatcher (expiry, outcome actions, landing, needs)
    files: [scripts/cplat/dispatch_remote.py, tests/cplat/test_dispatch_remote.py]
    covers: [AC-265.7, AC-265.8]
    parallel_safe: true
    depends_on: [t7, t8, t9]
    done: true
  - id: t18
    title: The public page, its fixtures and the remote slot guide
    files: [docs/JSON-OUTPUTS.md, tests/cplat/support_json_outputs.py, tests/cplat/test_json_outputs_contract.py, docs/dispatch.md, docs/changelog.d/265-remote-slots.added.md]
    covers: [AC-265.9, AC-265.11]
    parallel_safe: true
    depends_on: [t1, t5, t8, t10]
    done: true
  - id: t14
    title: The cycle pass with a starter, claims in the slot count and the holds
    files: [scripts/cplat/dispatch_cycle.py, scripts/cplat/dispatch_ready.py, tests/cplat/test_dispatch_cycle_remote.py]
    covers: [AC-265.1, AC-265.2, AC-265.9]
    parallel_safe: true
    depends_on: [t7, t8, t13]
    done: true
  - id: t15
    title: The report command
    files: [scripts/cplat/dispatch_report_claim.py, tests/cplat/test_dispatch_report_claim.py]
    covers: [AC-265.7, AC-265.8, AC-265.12]
    parallel_safe: true
    depends_on: [t1, t3, t13]
    done: true
  - id: t16
    title: The claim command
    files: [scripts/cplat/dispatch_claim.py, tests/cplat/test_dispatch_claim.py]
    covers: [AC-265.1, AC-265.2, AC-265.4, AC-265.12, AC-265.13]
    parallel_safe: true
    depends_on: [t1, t6, t7, t14]
    done: true
  - id: t17
    title: The verbs claim, build-claim, report-claim and land-claim
    files: [scripts/cplat/dispatch.py, tests/cplat/test_dispatch_cli_remote.py]
    covers: [AC-265.1, AC-265.2, AC-265.3, AC-265.7, AC-265.8, AC-265.10]
    parallel_safe: true
    depends_on: [t10, t12, t13, t15, t16, t18]
    done: true
---

Every contract detail (fields, output lines, exit codes, file formats) is in design.md, Contract and Data; the notes below say
which part each task builds and what to watch.

## t1 — The claim and outcome documents (build, validate, issue sha256)

**Files:** scripts/cplat/claim_docs.py, tests/cplat/test_claim_docs.py
**Covers:** AC-265.1, AC-265.3, AC-265.8, AC-265.13
**Goal:** one pure module both machines share: the two documents of design.md ("The claim document", "The outcome document"),
built from inputs and checked field by field, and the issue hash.

**Implementation notes:**
- `issue_sha256(title, body)`: `hashlib.sha256((title + "\n" + body).encode("utf-8")).hexdigest()`.
- `claim_doc(record, repo=)`: exactly the claim fields of the table, in that order, from a claim record (design.md Data).
- `validate_claim` / `validate_outcome`: every field of its table with its type and null rule (bool is not an integer;
  `claim_id` matches `^(issue-\d+|spec-\d{3,})\.\d+-[0-9a-f]{8}$`; `kind`, `mode`, `outcome` in their sets; 40-hex
  `resume_commit` when `resume`; `admission_value` ≤ 4096; `issue` non-null for `fix`, null for `ship`). Problems read
  `<field>: <why>`. `schema` is checked by the callers through `schema_of`, so the "schema <n> is not supported" line is theirs.
- `outcome_doc(claim, **fields)` copies `claim_id`, `unit` and `admission_value` from the claim (A25).
- No I/O, no imports of dispatcher modules.

**Done when:** the unit tests pass and the acceptance tests of AC-265.13 on the hash pass.

## t2 — Usage-limit end mode of headless runs

**Files:** scripts/cplat/usagelimit.py, scripts/cplat/headless.py, tests/cplat/test_usagelimit_end.py
**Covers:** AC-265.6
**Goal:** with `CPLAT_USAGE_LIMIT_END=1` the first usage-limit hit ends the run instead of pausing; without it nothing changes.

**Implementation notes:**
- `Pauser.__init__` reads `END_ENV`; `pause(hit, now)` then returns `Pause(0, "", END_PREFIX + <hit.reset.astimezone().isoformat(timespec="seconds")> or "unknown")`.
- `headless.stop_of`: a result starting `usage limit:` is `("usage-limit", "abandoned")`, checked before the other prefixes; the
  `escalation` of the run record stays None for it.
- Both drivers (`headless._drive`, `supervisor.drive`) already return on `pause.stop`: no change there. The hit is still
  recorded locally (`usagelimit.record`).
- Update the module docstrings (spec 184 paragraph of headless.py names the end mode in one line).

**Done when:** the unit tests pass, the existing `test_headless*.py` tests stay green.

## t3 — Run record import and environment-only credentials

**Files:** scripts/cplat/runs.py, scripts/cplat/unattended.py, tests/cplat/test_runs_import.py, tests/cplat/test_unattended_env.py
**Covers:** AC-265.3, AC-265.7
**Goal:** `runs.import_records(records)` puts the slot's records into this machine's buffer and flushes; `unattended.env_missing()`
reports missing Claude/GitHub variables ignoring stored logins.

**Implementation notes:**
- `import_records`: skip items that are not dicts with string `run_id` and `kind`; `_scrub` each; `_buffer_add` under `_locked()`
  (replace by key, so a second import of the same record does not duplicate it); then `flush()`; return the warning line like
  `finish`, never raise.
- `env_missing()`: the same tuples and wording as `start_missing()` without the `stored_*` fallbacks.

**Done when:** the unit tests pass; `test_runs*.py` and `test_unattended.py` stay green.

## t4 — The ship checkpoint file on the unit branch

**Files:** scripts/cplat/dispatch_checkpoint.py, tests/cplat/test_dispatch_checkpoint.py
**Covers:** AC-265.4, AC-265.5
**Goal:** design.md "Checkpoint": save the clone's `cplat-ship.json` and `cplat-units.json` into `.platform/dispatch-checkpoint.json`
as a signed-off commit, restore them on the next build and remove the file, read it from a checkout.

**Implementation notes:**
- Paths through `ship.state_path` and the units file name (`units.FILE` in `core.git_dir`); commits with `core.git_identity`
  and `-s`.
- `restore` writes both files only when the file is in HEAD and parses; a malformed file is removed by the same commit and
  restores nothing.
- `read` uses `git show HEAD:<FILE>`; never raises.

**Done when:** the unit tests (a tmp git repo: save → new clone → restore gives equal state files, file gone from HEAD) pass.

## t5 — json_outputs knows the two public documents

**Files:** scripts/cplat/json_outputs.py, tests/cplat/test_json_outputs_unit.py
**Covers:** AC-265.11
**Goal:** `DOCUMENTS`, `PUBLIC`, `parse_page(text, names=OUTPUTS)`; `compare`/`raised` work on whatever was parsed and
`schema_problems` parses with `PUBLIC`, so the release comparison and the house rule cover the documents (AC-263.3/4 extended).

**Implementation notes:**
- `parse_page` keeps its default (`OUTPUTS`): spec 263's "exactly the six" test parses the real page with the default and must
  stay green after t18 adds two sections.
- Docstring: name the two documents and `PUBLIC`.

**Done when:** the unit tests pass and `test_263_json_outputs_acceptance.py` stays green.

## t6 — The admission step

**Files:** scripts/cplat/dispatch_admission.py, tests/cplat/test_dispatch_admission.py
**Covers:** AC-265.12
**Goal:** design.md "Admission step": find the command, run it with the request on stdin, turn its answer into a `Verdict` or
raise `Failed`.

**Implementation notes:**
- `run` is the seam (`subprocess.run(cmd, input=..., capture_output=True, text=True, timeout=..., cwd=...)`); a timeout or
  `OSError` is a failure.
- `Failed` messages: `exit <n>: <first stderr line>`, `timed out after 120 s`, `answer is not a JSON object`,
  `admit is not true or false`, `value is longer than 4096 characters`, `issue needs a title and a body`.

**Done when:** the unit tests pass (approve with and without value and issue, decline, every failure).

## t7 — The claim store of the dispatcher

**Files:** scripts/cplat/dispatch_claims.py, tests/cplat/test_dispatch_claims.py
**Covers:** AC-265.1, AC-265.4, AC-265.8
**Goal:** the record files and every read the other modules need (design.md Data, `dispatch_claims.py` block).

**Implementation notes:**
- Records under `ds.base(slug) / "claims"`, written with `ds.write_json` under a per-record `ds._flock`; `start_lock` is
  `claims/start.lock`.
- "Now" and lease comparison through `ds.now()` (tests replace it); `lease_expires_at` parsed with `fromisoformat`.
- `live` excludes `out` records whose lease passed (expiry itself is t13's); `live_count` counts building claims only;
  `slot_rows` gives landing ones `status: "landing"` so `dispatch_units.occupied` treats them as landing units.
- `booking_units`: a record with `booked` → `{"unit", "result": {"ended_at": reported_at, "tokens", "cost_usd"}}` (None values stay
  None: unknown, as a local unit); any other record → `{"unit", "result": None}` (0, never unknown).
- `resume_commit(slug, key, origin_head)` as design.md; ancestry with `git merge-base --is-ancestor` needs the repo, so it
  takes `repo` too (`resume_commit(repo, slug, key, origin_head)`).
- `checkout`: `git clone -q --shared <repo> <base>/claims/checkouts/<name>`, `git remote set-url origin <origin URL of repo>`,
  `git fetch -q origin <branch>`, `git checkout -q -B <branch> <commit>`; the directory is removed in `finally`.
- No imports of `dispatch_units`, `dispatch_cycle`, `dispatch_budget` (they import this module).

**Done when:** the unit tests pass.

## t8 — Unit ends without a worktree, stuck reason, land_pr, start re-check

**Files:** scripts/cplat/dispatch_units.py, scripts/cplat/dispatch_notify.py, tests/cplat/test_dispatch_units_remote.py
**Covers:** AC-265.7, AC-265.8, AC-265.9
**Goal:** the local end path serves a remote unit (a unit dict without `worktree`), so labels, comments, run records, history,
events and needs are the local ones; local units behave exactly as before.

**Implementation notes:**
- `_end`: without `worktree`, tokens from `unit["tokens"]`, no `update_unit`, returns `{**unit, status, ended_at, reason, cause,
  tokens, pr}`. `finish_done`/`escalate` need nothing else; `_draft_ended` already skips non-drafts.
- `escalate(..., stuck_reason=None)` → `dispatch_notify.stuck_need(slug, ended, cause, reason=stuck_reason)`; `stuck_need`'s
  `reason` replaces its default sentence when given.
- `_note`: `Log: remote slot <claim_id>` for a unit with `claim_id`.
- `land_pr(cwd, slug, pr)`: the body of `land` from `prmod.wait` to the verdict, returning `(landed, summary, cause, evidence)`;
  `land` calls it and writes the unit file as today (its output and exit code unchanged).
- `Start.declined: bool = False`. `start`: right before `_claim`, under `dispatch_claims.start_lock(slug)`, a live claim of the key
  returns `Start(held="claimed", detail="remote: <claim_id>")`; the lock is held through `_claim` only.

**Done when:** the unit tests pass and every existing `test_dispatch_units*.py`/`test_dispatch_world*.py` test stays green (AC-265.9).

## t9 — Claims in the budget booking and the machine's slot pool

**Files:** scripts/cplat/dispatch_budget.py, scripts/cplat/run_slot.py, tests/cplat/test_dispatch_budget_remote.py
**Covers:** AC-265.1, AC-265.7, AC-265.8, AC-265.9
**Goal:** a reported claim's usage goes into the day's ledger through `book`, exactly like a unit's growth (spec note 2); a lost
claim books 0 and is never `unknown`; a manual headless run on the dispatcher's machine cannot take a claim's slot (spec note 4).

**Implementation notes:**
- `book(slug, units)`: `units = [*units, *dispatch_claims.booking_units(slug)]`; the result of a unit without `worktree` is
  `unit.get("result")`. Every caller keeps calling `book` with all units, so `_mark` still sees every name.
- `run_slot.held`: `count = max(0, total(repo) - dispatch_claims.live_count(slug))`; holders and the slot files are unchanged.
- Module docstrings: one line each.

**Done when:** the unit tests pass; `test_dispatch_budget.py` and the run-slot tests stay green.

## t10 — Remote slots in status, plan, report and wait

**Files:** scripts/cplat/dispatch_view.py, tests/cplat/test_dispatch_view_remote.py
**Covers:** AC-265.1, AC-265.8, AC-265.9
**Goal:** design.md "`status`, `plan`, `report`": the new rows and lines, additions only.

**Implementation notes:**
- `slots_doc`/`status_doc`: `slots.remote` from `dispatch_claims.live`, `slots.expired` (status only) from today's `lost` records;
  `running`/`free` count building claims as units and landing ones as landing units (`dispatch_units.occupied`).
- `tokens_doc`: `unknown` = `sorted(set(_unknown(st)) | set(dispatch_claims.unknown_today(slug)))`; `_gate` keeps `_unknown(st)` only,
  so a lost claim never holds starts (A17).
- `report_doc`: `days[].usage_unknown` from `lost` records of the day without `stale_reported` (an empty list on other days).
- Text: `remote: <claim_id> <item> (lease until HH:MM)` (local time of `lease_expires_at`), `remote: <claim_id> <item> landing <pr>`,
  `lease expired: <claim_id>`, report day suffix; `_slots_line` counts claims. `check`: building claims count as running.
- With no claim records every document and text is byte-for-byte as before (AC-265.9).

**Done when:** the unit tests pass and `test_dispatch_view.py` stays green.

## t11 — Answers to the stop of a remote unit

**Files:** scripts/cplat/dispatch_answer.py, tests/cplat/test_dispatch_answer_remote.py
**Covers:** AC-265.5
**Goal:** design.md "`cplat dispatch answer` (remote)": same commit, place and wording as a local answer, pushed to the unit branch.

**Implementation notes:**
- `_answer_spec(..., save_answers: Callable[[dict], None] | None = None)`: the local call keeps `du.update_unit`; the remote one
  collects the answers and stores them in the record after the push.
- `answer`: picks the newer stop (local unit or claim record, by `ended_at`); a fix record → `_answer_issue` with the record as unit.
- Spec record: `dispatch_claims.checkout(repo, slug, claim_id, branch, answer_commit or head_commit)`; questions from
  `dispatch_checkpoint.read(clone)` (`["ship"]`), `_answer_spec`, push `HEAD:refs/heads/<branch>` unless `spec_pr.publish` pushed
  already, `answer_commit` = the pushed sha. The `Undo:` line as design.md.

**Done when:** the unit tests and the acceptance tests of AC-265.5 pass.

## t12 — The build command on the slot

**Files:** scripts/cplat/dispatch_build_claim.py, tests/cplat/test_dispatch_build_claim.py
**Covers:** AC-265.3, AC-265.4, AC-265.6, AC-265.13
**Goal:** design.md "`cplat dispatch build-claim`" steps 1 to 10, as `build(claim_file, out, workdir, keep) -> int`.

**Implementation notes:**
- Seams: `clone_url(repo)`, `git(...)` through `core.run`, the headless command via `$CPLAT_DISPATCH_HEADLESS`, `PUSH_EVERY`.
- The push thread stops before the final push and is joined; a failed periodic push is logged to the workdir log, never fatal.
- Classification reuses `dispatch_units._classify` on a unit dict pointing at the clone; the result file path is
  `ds.result_path(clone)`. Ship ready-to-land: `ship.load_state(clone)` has `pr` and no `merge_sha`.
- `usage`, `readings`, `run_record` as design.md; read the slot's readings with `usage_readings.readings()` (points with
  `origin == "headless"` and `at >= start`, `last` included when not in `history`), the records with `runs._read_buffer()` while
  `CPLAT_RUNS_DIR` points at `<workdir>/runs`.
- Never prints a credential value; the claim's `issue.body` is not printed either.

**Done when:** the unit tests (a local bare repo as GitHub, a fake headless) and the acceptance tests of AC-265.3, AC-265.4,
AC-265.6 and AC-265.13 that run the build alone pass.

## t13 — Ends of remote units on the dispatcher (expiry, outcome actions, landing, needs)

**Files:** scripts/cplat/dispatch_remote.py, tests/cplat/test_dispatch_remote.py
**Covers:** AC-265.7, AC-265.8
**Goal:** `expire(repo, slug) -> Step`, `end(repo, slug, record, outcome_doc) -> Step`, `land(repo, slug, claim_id) -> int`,
`advance_landings(repo, slug) -> Step`, `land_alive(pid)`, `publish(repo, slug, policy, needs)` as design.md "report-claim",
"Lease expiry".

**Implementation notes:**
- The unit view: `{"unit", "item", "key", "kind", "mode", "branch", "spec", "tracks", "run_id", "started_at": claimed_at,
  "tokens": booked.tokens, "pr", "claim_id", "log": None, "draft_pr": None}`.
- "Previous remote end" = `dispatch_claims.last_end` of the item before this record; only `unfinished` and `lost` count, and
  only those two (a `usage-limit` end resets nothing and counts nothing).
- `land` runs `dispatch_units.land_pr` inside `dispatch_claims.checkout(..., branch, <origin head of branch>)` and writes
  `landed`, `landed_summary`, `landed_cause` into the record; `land_pid` is this process while it runs.
- Run records of `unfinished`, `lost`, `usage-limit`: `runs.finish(run_id, "abandoned", fields={"tokens": …, "remote": {"claim_id",
  "outcome"}})`.
- `publish`: `dispatch_gate.gate(slug, policy, ds.load(slug), dispatch_budget.usage_today(slug)).needs + needs` →
  `dispatch_notify.write_needs`, then `notify_pass` (a failure printed on stderr, never raised), as the cycle's tail.
- Every function prints nothing; they return the lines.

**Done when:** the unit tests pass (fake `gh`, fake `prmod.wait`, `ds.now` moved past a lease).

## t18 — The public page, its fixtures and the remote slot guide

**Files:** docs/JSON-OUTPUTS.md, tests/cplat/support_json_outputs.py, tests/cplat/test_json_outputs_contract.py, docs/dispatch.md, docs/changelog.d/265-remote-slots.added.md
**Covers:** AC-265.9, AC-265.11
**Goal:** the page lists the claim (`## \`cplat dispatch claim\``) and the outcome (`## \`cplat dispatch build-claim\``), each
`Schema: 1`, a sentence and a row per field of design.md's tables with a one-line meaning; the new fields of `status`, `plan`
and `report` are rows of their tables; the contract test covers all eight.

**Implementation notes:**
- Opaque rows (type only): claim `budget`, outcome `usage.by_model`, `run_record`. `readings.five_hour[]`/`seven_day[]` items are
  listed (`at`, `used`, `resets_at`).
- The intro says six outputs and two documents are public; one sentence says the claim command prints
  `{"schema": 1, "claim": null, "reason": …}` when it hands nothing out (no table: it is not the claim).
- `support_json_outputs.documents` adds both names: claims from `claim_docs.claim_doc` (a fix and a ship record, resume true and
  false), outcomes from `claim_docs.outcome_doc` (each outcome with readings, escalation, reset_at reached); status/plan
  documents gain a building and a landing claim and a lost lease; a report day gains `usage_unknown`.
- `test_json_outputs_contract.py`: `PUBLIC` instead of `OUTPUTS`; the comparison parses both pages with `names=PUBLIC`.
- `docs/dispatch.md`: section "Remote slots" (the three verbs, the plain-script loop, the admission step, leases, what stays on
  the dispatcher); no spec numbers outside `## Background` (`scripts/check-docs.py`). Fragment: one `added` line.

**Done when:** `test_json_outputs_contract.py`, `test_263_json_outputs_acceptance.py` and `scripts/check-docs.py` pass and the
acceptance tests of AC-265.11 pass.

## t14 — The cycle pass with a starter, claims in the slot count and the holds

**Files:** scripts/cplat/dispatch_cycle.py, scripts/cplat/dispatch_ready.py, tests/cplat/test_dispatch_cycle_remote.py
**Covers:** AC-265.1, AC-265.2, AC-265.9
**Goal:** `_schedule(..., starter=None, limit=None)` and the remote claims in every count, so the claim command reuses the pass.

**Implementation notes:**
- `starter` default is `dispatch_units.start`; a `Start.declined` keeps the entry ready and the slot free and goes on;
  `limit` ends the loop after that many starts. The filler branch runs only when `starter` is the default.
- `running = _running(units) + _manual(slug) + dispatch_claims.slot_rows(slug)` in `_schedule` and `_record`.
- `_judge` passes `remote=dispatch_claims.held_keys(slug)` to `dispatch_ready.judge`, which holds those items as
  `claimed` with detail `remote: <claim_id>` before its other checks (after `skipped`).
- `run_cycle`: `dispatch_remote.expire` and `dispatch_remote.advance_landings` right after `_settle_units`; their lines and
  needs join the cycle's.
- `Schedule` keeps the declined items (`declined: list[str]`) for the claim command's reason.

**Done when:** the unit tests pass and every existing cycle, ready and world test stays green (AC-265.9).

## t15 — The report command

**Files:** scripts/cplat/dispatch_report_claim.py, tests/cplat/test_dispatch_report_claim.py
**Covers:** AC-265.7, AC-265.8, AC-265.12
**Goal:** `report(repo, outcome_file) -> int` with the table of design.md "`cplat dispatch report-claim`", printing the lines.

**Implementation notes:**
- Check order exactly as the table (JSON, schema, fields, claim known, admission value, status), each failure before any write.
- Booking: set `booked` and `reported_at` on the record, then `dispatch_budget.book(slug, ds.all_units(slug))` (one booking path);
  pricing through `usage_cost.load_prices`/`model_cost`.
- Stale (`lost`): book, readings, `runs.import_records`, `stale_reported: true`; no `end`, no `publish` of item changes (the budget
  need of the gate is still published, since the booked usage may reach a limit).
- Valid: release the GitHub claim (`claim.release(repo, record["issues"], "reported by the remote slot (cplat dispatch)")`)
  before `dispatch_remote.end`; `publish` last.

**Done when:** the unit tests and the acceptance tests of AC-265.7, AC-265.8 and the admission value part of AC-265.12 pass.

## t16 — The claim command

**Files:** scripts/cplat/dispatch_claim.py, tests/cplat/test_dispatch_claim.py
**Covers:** AC-265.1, AC-265.2, AC-265.4, AC-265.12, AC-265.13
**Goal:** `claim(repo, lease, admit) -> dict` (the document to print) as design.md "`cplat dispatch claim`": the pass, the starter,
the reasons.

**Implementation notes:**
- The pass mirrors `run_cycle`'s first half (expire, advance landings, book, snapshot `max_age=0, fetch=True`, gate, judge) and
  calls `_schedule(act=True, starter=..., limit=1, filler=None)`; then the gate's needs are published as the cycle does.
- Admission request: the issue's live title and body (`gh issue view N --json title,body`) for a fix. Frozen text: the answer's
  `issue`, else that live text.
- Fix task: `triage_task.task_for` on the issue (with comments from `gh issue view --json number,title,body,comments`) with the
  frozen title and body put in, `dispatch_units._can_write`, `dispatch_units._reopened`; else the template of design.md.
- Ship: `approve` is `"self"` when the verdict's `approve` is; `base` is the draft pull request's head branch when the local start
  would use it (`cand.pr.head` differs from the unit branch), else the default branch.
- `budget`/`loop_guard` from `policy.values["budget"]["per_unit"]` and `policy.values["guard"]`.
- `lease_expires_at = (ds.now() + lease).astimezone().isoformat(timespec="seconds")`.

**Done when:** the unit tests and the acceptance tests of AC-265.1, AC-265.2, AC-265.12 and the claim side of AC-265.4 and
AC-265.13 pass.

## t17 — The verbs claim, build-claim, report-claim and land-claim

**Files:** scripts/cplat/dispatch.py, tests/cplat/test_dispatch_cli_remote.py
**Covers:** AC-265.1, AC-265.2, AC-265.3, AC-265.7, AC-265.8, AC-265.10
**Goal:** the command line of design.md: `claim [--lease MINUTES] [--admit CMD]`, `build-claim <file> [--out FILE] [--workdir DIR]
[--keep]`, `report-claim <file>`, hidden `land-claim <claim_id>`, all with `--repo DIR` (build-claim ignores it); `plan` and
`status` call `dispatch_remote.expire` first.

**Implementation notes:**
- `claim` checks credentials like `start` (`unattended.start_missing()`), then the policy, then `--lease` (ItemRefused, exit 2);
  prints the document with `_json`.
- `report-claim` returns the module's code (0, 1, 3); `ERROR:` lines on stderr like the other verbs.
- `build-claim` needs no policy and no repo.
- Module docstring: the four verbs (land-claim among the hidden ones).
- The test runs the plain-script round trip of AC-265.10 once in two state directories (claim → copy → build → copy → report)
  with the fakes the dispatcher world tests use.

**Done when:** the unit tests and every acceptance test of spec 265 pass, including AC-265.10; `devbox run test-fast` is green.
