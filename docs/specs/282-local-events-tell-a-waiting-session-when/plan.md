---
spec_id: 282-local-events-tell-a-waiting-session-when
shape: platform
spec_hash: 03987521f99d
summary: One append-only event list per machine under the state directory; cplat events prints its JSON lines from a reader-kept position (start/gap control lines, follow, filters, timeout); runs, remote claims, drains, merges, releases and benchmarks write their end events without ever failing the work; the lines join the public JSON page
tasks:
  - id: t1
    title: The event list - header, emit, read, prune, positions and gaps
    files: [scripts/cplat/events.py, tests/cplat/test_events_unit.py]
    covers: [AC-282.2, AC-282.3, AC-282.4, AC-282.10]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t2
    title: cplat events command, the follow as a wait command
    files: [scripts/cplat/eventscmd.py, scripts/cplat/cplat.py, scripts/cplat/waitdetach.py]
    covers: [AC-282.1, AC-282.2, AC-282.3, AC-282.4, AC-282.5]
    parallel_safe: true
    depends_on: [t1]
    done: true
  - id: t3
    title: Runs write run-ended and benchmark-finished at their end
    files: [scripts/cplat/runs.py]
    covers: [AC-282.6, AC-282.9, AC-282.10]
    parallel_safe: true
    depends_on: [t1]
    done: true
  - id: t4
    title: Remote claims write run-ended on report, landing end and lost lease
    files: [scripts/cplat/dispatch_report_claim.py, scripts/cplat/dispatch_remote.py]
    covers: [AC-282.7]
    parallel_safe: true
    depends_on: [t1]
    done: true
  - id: t5
    title: A drain writes one drained event
    files: [scripts/cplat/dispatch_drain.py, scripts/cplat/dispatch_state.py, scripts/cplat/dispatch.py, scripts/cplat/dispatch_cycle.py]
    covers: [AC-282.8, AC-282.10, AC-282.11]
    parallel_safe: true
    depends_on: [t1]
    done: true
  - id: t6
    title: Merges cplat made write pr-merged
    files: [scripts/cplat/land_merge.py, scripts/cplat/appship_merge.py, scripts/cplat/ship.py]
    covers: [AC-282.9, AC-282.10]
    parallel_safe: true
    depends_on: [t1]
    done: true
  - id: t7
    title: Platform, component and system releases write release-finished
    files: [scripts/cplat/platrelease_publish.py, scripts/cplat/comprelease.py, scripts/cplat/sysrelease_wait.py]
    covers: [AC-282.9, AC-282.10]
    parallel_safe: true
    depends_on: [t1]
    done: true
  - id: t8
    title: The event lines on the public JSON page, dispatch guide and changelog
    files: [scripts/cplat/json_outputs.py, docs/JSON-OUTPUTS.md, tests/cplat/support_json_outputs.py, tests/cplat/test_json_outputs_unit.py, docs/dispatch.md, docs/changelog.d/282-local-events.added.md]
    covers: [AC-282.2]
    parallel_safe: true
    depends_on: [t2]
    done: true
---

# Plan — 282 Local events tell a waiting session when something finishes

Levels: t1 → t2, t3, t4, t5, t6, t7 (parallel; disjoint files) → t8. The contract is `design.md`, section Contract; each
task copies the parts it touches. `events.py` imports only the standard library, `core` and `dispatch_state` (for
`state_root`), because `runs.py` imports it: it must never import `runs`. Every writer call site uses `events.emit(...)`
(or `events.merged(...)`), which never raises and prints only `note: event not written: <cause>` on stderr.

## t1 — The event list - header, emit, read, prune, positions and gaps

**Files:** scripts/cplat/events.py, tests/cplat/test_events_unit.py
**Covers:** AC-282.2, AC-282.3, AC-282.4, AC-282.10
**Goal:** the storage and Python API of design.md ("Storage", "Python API"): concurrent writers get consecutive numbers,
readers read from any position without a lock, and a write that fails is one stderr note.

**Implementation notes:**
- `path()` = `dispatch_state.state_root() / "events" / "events.jsonl"`; lock `events.lock` beside it (`fcntl.flock`, blocking).
- `_open_list()` under the lock: missing file → write a new header (`uuid.uuid4().hex`); header that does not parse → `os.replace` to `events.jsonl.broken-<UTC stamp>`, then a new header.
- `emit`: validate kind/outcome against `KINDS`/`OUTCOMES`; under the lock find the last seq (read the tail backwards up to the last complete line; fall back to `pruned_through`), build the event (keys in the order of the page table, `position` excluded), one `os.write` of `json.dumps(...) + "\n"` on an `O_APPEND` fd; then `_maybe_prune` (once an hour by `pruned_at`, `KEEP_DAYS` by `at`, rewrite through a temp file + `os.replace`, keep the id).
- `emit` wraps everything in `try/except Exception`: print `note: event not written: {type(e).__name__}: {e}` (first line) on stderr, return None.
- Reader side: `snapshot() -> (list_id, newest, pruned_through, inode)` and `iter_after(seq) -> list[dict]` reading whole lines only (ignore a trailing partial line), adding `position`.
- `start(after: str | None, follow: bool) -> (control_line, from_seq)` implementing steps 2-3 of the flow (`replaced`, `expired`), so `eventscmd` stays thin.
- `merged(repo_dir, pr)`: slug via a lazy `import merge_lock; merge_lock.slug_of(repo_dir, url)` when `pr` is a URL, else `dispatch_state.slug_of(repo_dir)`; number from `/pull/(\d+)` or the digits; never raises.
- `utcnow()` and `POLL` are seams.
- Unit tests: 20 processes x 50 `emit` (multiprocessing) give 1000 consecutive numbers; a read-only events directory gives the note and None; prune keeps the id and sets `pruned_through`; a partial last line is not read.

**Done when:** the AC-282.10 acceptance tests and the AC-282.3/AC-282.4 tests that call `events` directly pass, and `cplat quiet test-fast -- tests/cplat/test_events_unit.py` passes.

## t2 — cplat events command, the follow as a wait command

**Files:** scripts/cplat/eventscmd.py, scripts/cplat/cplat.py, scripts/cplat/waitdetach.py
**Covers:** AC-282.1, AC-282.2, AC-282.3, AC-282.4, AC-282.5
**Goal:** `cplat events` exactly as design.md "`cplat events`" and "Lines on stdout": start/gap line, retained events,
follow with filters, `--once`, `--timeout`, exit codes 0/1/2/3.

**Implementation notes:**
- argparse errors handled like `dispatch.main` (a parse error is exit 1); validate kind, position (`events.parse_position`) and timeout before anything prints on stdout.
- Print each line with `print(json.dumps(line), flush=True)`; filters on events only.
- Follow loop: `waits.now()`/`waits.sleep` seams; poll `events.snapshot()` every `events.POLL`; an id change → `gap` `replaced` + the new list's events + exit 3; `TIMEOUT: no matching event within <t>s` on stderr, exit 2.
- The follow runs inside `waits.running("cplat events --follow", Path.cwd())` (the literal string keeps `test_wait_commands_listed.py` able to find it).
- `cplat.py`: `"events": "eventscmd"` in `PLUMBING`, one usage line in the docstring's plumbing block.
- `waitdetach.py`: `_EVENTS = ("events",)` matched in `_matches` only when `"--follow"` is in argv (like `_NEXT`); `cplat events` alone is not a wait (ADR-115 note).

**Done when:** the AC-282.1 to AC-282.5 acceptance tests pass, and `cplat quiet test-fast -- tests/cplat/test_202_wait_detach.py tests/cplat/test_wait_commands_listed.py` passes.

## t3 — Runs write run-ended and benchmark-finished at their end

**Files:** scripts/cplat/runs.py
**Covers:** AC-282.6, AC-282.9, AC-282.10
**Goal:** every run record that `finish` closes writes one event per the Writers table; a failed write changes nothing else.

**Implementation notes:**
- In `finish`, after the record is buffered and the active file removed (after the lock is released, before `flush`), call a new `_end_event(rec)`.
- `_end_event`: `benchmark_of` set → nothing; kind `wait`/`pr-wait` → nothing; kind `benchmark` → `benchmark-finished` (`done` if outcome `done` else `failed`, ref run id); else `run-ended` (repo, run id, kind, outcome).
- `events.emit` never raises; `finish`'s return value and stderr warning line are unchanged.

**Done when:** the AC-282.6 acceptance tests, the benchmark part of AC-282.9 and the run part of AC-282.10 pass, and `cplat quiet test-fast -- tests/cplat/test_runs.py` passes.

## t4 — Remote claims write run-ended on report, landing end and lost lease

**Files:** scripts/cplat/dispatch_report_claim.py, scripts/cplat/dispatch_remote.py
**Covers:** AC-282.7
**Goal:** the claim rows of the Writers table: one event per accepted outcome, one more when a `ready-to-land` landing ends, one `lost` per expired lease; none for refused, repeated or stale reports.

**Implementation notes:**
- `dispatch_remote.claim_event(slug, claim_id, outcome)`: `events.emit("run-ended", repo=slug, ref=claim_id, run_kind="dispatch", outcome=outcome)`.
- `report`: call it right after `print(f"reported {cid}: ...")`, before `dispatch_remote.end` (so `ready-to-land` comes before the landing's event).
- `_landed`: `done` on merged, `escalated` otherwise; `advance_landings` stuck branch: `escalated`; `_lost`: `lost` in both branches (after the claim record is marked).
- Nothing is added to the claim or outcome documents.

**Done when:** the AC-282.7 acceptance tests pass, and `cplat quiet test-fast -- tests/cplat/test_265_report.py tests/cplat/test_265_remote_flow.py` passes.

## t5 — A drain writes one drained event

**Files:** scripts/cplat/dispatch_drain.py, scripts/cplat/dispatch_state.py, scripts/cplat/dispatch.py, scripts/cplat/dispatch_cycle.py
**Covers:** AC-282.8, AC-282.10, AC-282.11
**Goal:** design.md "The drain record": exactly one `drained` per `pause --drain` once nothing builds or lands, none after `resume`; `cplat dispatch wait` and the dispatcher's own events unchanged.

**Implementation notes:**
- `dispatch_state.pause` / `resume`: maintain `st["drain"]` in the same `update` call; `empty()` gets `"drain": None`. Do not touch `events_add`, `events_unseen`, `mark_seen` (AC-282.11).
- `dispatch_drain.settle(repo, slug) -> bool`: the busy test uses `dispatch_units.ENDED`, `dispatch_units.dead_escalating` and `dispatch_claims.live`; the flip of `written` happens inside `ds.update`, the emit only in the process that flipped it.
- `dispatch._pause`: after its line, `dispatch_drain.settle(repo, slug)`; `_plan` and `_status`: after `_expire_and_publish`.
- `dispatch_cycle.run_cycle`: `dispatch_drain.settle(repo, slug)` just before `return out`, inside a `try` that never stops the cycle.

**Done when:** the AC-282.8 and AC-282.11 acceptance tests pass, and `cplat quiet test-fast -- tests/cplat/test_167_steering.py tests/cplat/test_167_units.py` passes.

## t6 — Merges cplat made write pr-merged

**Files:** scripts/cplat/land_merge.py, scripts/cplat/appship_merge.py, scripts/cplat/ship.py
**Covers:** AC-282.9, AC-282.10
**Goal:** one `pr-merged` per merge `cplat` made and GitHub confirmed; none for a pull request found merged already.

**Implementation notes:**
- `land_merge.merge`: `events.merged(repo, url)` before each of the three `return "merged", …` (exit 0, `state == MERGED` after a failed call, the squash commit found on the base).
- `appship_merge.merge`: after `ship.gh(["pr", "merge", …])` returns (inside the `state != MERGED` branch only), `events.merged(cwd, pr)`.
- `ship.py` gitops merge loop: when `res is not None and res.returncode == 0`, `events.merged(repo, pr)` (the product path goes through `appship_merge.merge`, so it is not counted twice).

**Done when:** the pr-merged part of the AC-282.9 and AC-282.10 acceptance tests pass, and `cplat quiet test-fast -- tests/cplat/test_171_land.py` passes.

## t7 — Platform, component and system releases write release-finished

**Files:** scripts/cplat/platrelease_publish.py, scripts/cplat/comprelease.py, scripts/cplat/sysrelease_wait.py
**Covers:** AC-282.9, AC-282.10
**Goal:** the three `release-finished` rows of the Writers table; none at the tag stop, at a timeout or for `--commit`.

**Implementation notes:**
- `platrelease_publish`: `class StillRunning(core.PlatformError)`, raised (same text) at the upgrade e2e and guard `timeout` cases; `continue_from` body wrapped: `failed` on any other `PlatformError` (then re-raise), `done` before printing `RELEASED:`; the `_tag_stop` return writes nothing.
- `comprelease.wait`: after `tag_wait` returns, `green` → `done`, `red`/`no_run` → `failed`, else nothing.
- `sysrelease_wait.main_wait`: at the two `_report` returns, unless `st.get("events_written")`: one event per component of `st["components"]` (stopped names from `_table` → `failed`, else `done`; ref `v<entry version>`, repo `entry["repo"]`), then `st["events_written"] = True` and `sysrelease.save_state`. `WAIT`/`TIMEOUT` write nothing.

**Done when:** the release part of the AC-282.9 and AC-282.10 acceptance tests pass, and `cplat quiet test-fast -- tests/cplat/test_platrelease_129_publish.py` passes.

## t8 — The event lines on the public JSON page, dispatch guide and changelog

**Files:** scripts/cplat/json_outputs.py, docs/JSON-OUTPUTS.md, tests/cplat/support_json_outputs.py, tests/cplat/test_json_outputs_unit.py, docs/dispatch.md, docs/changelog.d/282-local-events.added.md
**Covers:** AC-282.2
**Goal:** the two sections of design.md "Lines on stdout" on the page, held by the spec 263 check like the other public outputs.

**Implementation notes:**
- `json_outputs.STREAMS = ("cplat events", "cplat events (control line)")`; `PUBLIC = OUTPUTS + DOCUMENTS + STREAMS`; module docstring updated. `OUTPUTS` stays the six (AC-263.1 tests read it).
- `test_json_outputs_unit.py`: the `PUBLIC == OUTPUTS + DOCUMENTS` assertion becomes `OUTPUTS + DOCUMENTS + STREAMS`.
- `support_json_outputs.documents`: produce the lines with the real `eventscmd.main` on a temp state home: a `run-ended` with repo, ref and run_kind set, a `drained`, a `start` and an `expired` `gap` line, so every row is reached.
- Page: intro sentence, the two sections with `Schema: 1`, the kinds and outcomes table, positions are opaque, and "a release may add event kinds without a new `schema` number; readers ignore kinds they do not know".
- `docs/dispatch.md`: one paragraph on `drained` and `cplat events --follow --kind drained --once`.
- Changelog fragment (`added`): `cplat events` and the five kinds.

**Done when:** the AC-282.2 acceptance tests pass, `cplat quiet test-fast -- tests/cplat/test_json_outputs_contract.py tests/cplat/test_json_outputs_unit.py tests/cplat/test_263_json_outputs_acceptance.py` passes, and `scripts/check-docs.py` and `scripts/check-links.py` pass.
