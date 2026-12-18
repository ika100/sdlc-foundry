---
spec_id: 254-approve-and-ship-overlaps-the-spec
shape: platform
spec_hash: bef771060a99
summary: 'Approve and ship approves, publishes the spec PR and lands it in a detached process (mode REMOTE, no local steps) while the ship plans; the ship joins the land before its first push, merges origin/main, and stops with one cplat next item when the land fails or the spec changes'
tasks:
  - id: t1
    title: land_merge REMOTE mode, merge_base_into, before_merge through pr.wait
    files: [scripts/cplat/land_merge.py, scripts/cplat/pr.py, tests/cplat/test_land_merge_remote_mode.py]
    covers: [AC-254.4, AC-254.6]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t2
    title: spec_land_bg module (record, spawn, status, stop, next items)
    files: [scripts/cplat/spec_land_bg.py, tests/cplat/test_spec_land_bg_unit.py]
    covers: [AC-254.2, AC-254.7, AC-254.8, AC-254.12]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t3
    title: /component:spec and /component:ship prompts, register, changelog, plugin version
    files: [plugins/component/commands/spec.md, plugins/component/commands/ship.md, docs/rules/plugins/component/commands/spec.yml, docs/rules/plugins/component/commands/ship.yml, docs/rules/register.yml, tests/cplat/test_149_decide_by_default.py, docs/changelog.d/254-approve-and-ship-overlaps-the-spec-landing.changed.md, plugins/component/.claude-plugin/plugin.json, .claude-plugin/marketplace.json]
    covers: [AC-254.1, AC-254.3, AC-254.9, AC-254.10, AC-254.11, AC-254.12, AC-254.13]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t4
    title: cplat spec land --detach/--background, overlap-safe foreground land, set-status stop, approve clear
    files: [scripts/cplat/spec_pr.py, scripts/cplat/spec.py, tests/cplat/test_spec_pr.py]
    covers: [AC-254.2, AC-254.4, AC-254.7, AC-254.8, AC-254.12]
    parallel_safe: true
    depends_on: [t1, t2]
    done: true
  - id: t5
    title: The ship's join (spec_land_join) in ship pr, the land push and set_phase
    files: [scripts/cplat/spec_land_join.py, scripts/cplat/ship.py, tests/cplat/test_spec_land_join_unit.py]
    covers: [AC-254.5, AC-254.6, AC-254.7, AC-254.8, AC-254.14]
    parallel_safe: true
    depends_on: [t1, t2]
    done: true
  - id: t6
    title: cplat next shows one spec-land item for a spec PR that did not land
    files: [scripts/cplat/nextstate.py, scripts/cplat/nextquestions.py, scripts/cplat/nextscreen.py]
    covers: [AC-254.7]
    parallel_safe: true
    depends_on: [t2]
    done: true
---

# Plan — 254 Approve and ship overlaps the spec landing

Levels: t1, t2, t3 → t4, t5, t6. t4 and t5 use `land_merge.REMOTE`/`merge_base_into` (t1) and `spec_land_bg` (t2), and t6 uses `spec_land_bg`. No two tasks share a file. The contract is `design.md`, section Contract. Each task follows the parts it touches word for word: names, signatures, record keys, output lines and item keys.

## t1 — land_merge REMOTE mode, merge_base_into, before_merge through pr.wait

**Files:** scripts/cplat/land_merge.py, scripts/cplat/pr.py, tests/cplat/test_land_merge_remote_mode.py
**Covers:** AC-254.4, AC-254.6
**Goal:** a land mode that merges on GitHub and deletes the remote branch but never touches the checkout, and a reusable "merge the base into this branch" step that the ship's join (t5) and today's regeneration share.

**Implementation notes:**
- `Mode` gets `local: bool = True`; add `REMOTE = Mode("remote", True, False)`. `CATCH_UP` and `RELEASE` keep their meaning.
- `cleanup(repo, url, run, local=True)`: with `local=False`, delete only the remote branch and skip `_local`. `settle` passes `local=mode.local`.
- With `not mode.local`, the three places that call `regenerate` (`wait_green`, `settle` after `merge_lock.Conflict`, `settle` after a `conflicting` merge) raise `Unresolvable` with the design's message.
- Extract the merge part of `regenerate` (merge `--no-commit`, GENERATED regeneration, `land_resolve`, the rules check, the signed-off commit, abort on any exception) into `merge_base_into(repo, base_ref, run, *, label, keep_ours=())` as in the contract. `regenerate` keeps its preconditions, fetch, push and `await_head`, and calls it. Its output lines stay the same.
- `keep_ours`: after the merge, `git checkout HEAD -- <prefix>` and `git add <prefix>` for each prefix, whether or not it conflicted. Then the remaining unmerged paths are judged as today.
- When `base_ref` is already an ancestor of HEAD, there is no merge, and the function returns the "already contains" line instead of raising.
- `pr.wait`/`_wait`/`_watch`: a `before_merge=None` keyword passed down to `land_merge.settle`. The already-merged shortcut calls `cleanup(..., local=mode.local)`.
- Update the `land_merge` module docstring (the third mode) and keep ADR-100's wording valid.
- Unit tests in the new file: a REMOTE settle runs no `git` command in the checkout, and a conflict raises `Unresolvable`. `merge_base_into` keeps ours under a prefix, handles the "already contains" case, and aborts on a foreign conflict. Use the fakes of the existing land tests.

**Done when:** the AC-254.4 acceptance tests that drive `land_merge`/`pr.wait` with `REMOTE` pass. `cplat quiet test-fast` passes, and with it the existing land and regeneration tests, unchanged.

## t2 — spec_land_bg module (record, spawn, status, stop, next items)

**Files:** scripts/cplat/spec_land_bg.py, tests/cplat/test_spec_land_bg_unit.py
**Covers:** AC-254.2, AC-254.7, AC-254.8, AC-254.12
**Goal:** one module owns the background land of a spec PR. It starts the detached process with its own log, writes the record in the checkout's git dir, derives the state from GitHub, the pid and the log, stops the process when the spec changes, and builds the `cplat next` item. `spec_pr`, `spec`, the join and `nextstate` read the land only through it.

**Implementation notes:**
- Every name of the contract: `DIR`, `SWITCH`, `NO_RESULT`, `CHANGED`, `overlap_on`, `record_path`, `spawn`, `alive`, `pr_state`, `kill`, `start`, `load`, `clear`, `stop`, `unchanged`, `last_result`, `status`, `next_items`.
- `spawn`, `alive`, `pr_state` and `kill` are seams that the other functions look up on the module at call time, so `monkeypatch.setattr(spec_land_bg, "spawn", ...)` reaches them. `spawn` follows `sysrelease_waiter.spawn`.
- Write the record with `dispatch_state.write_json` and read it with `dispatch_state.read_json`. `start` records `head` (`git rev-parse HEAD` of the checkout) and `ac_hash` (`spec.ac_hash()`).
- `stop` kills only a live pid (`alive`), because a dead pid may have been reused. It writes `stopped` even when the process is gone.
- `unchanged` re-reads the spec with `specmod.find(root, spec_id)`. It is the `before_merge` callback, so it returns `(ok, lines)`.
- `next_items` builds the design's item with `needs._obj`, one per `not-merged` record, and never raises.
- Module docstring: what the record holds, who writes it, and that no merged state comes from the record.

**Done when:** the acceptance tests that call `spec_land_bg` directly (record keys and pid/log of AC-254.2, `status`/`next_items` of AC-254.7, `stop`/`unchanged` of AC-254.8, `overlap_on` of AC-254.12) pass. `cplat quiet test-fast` passes.

## t3 — /component:spec and /component:ship prompts, register, changelog, plugin version

**Files:** plugins/component/commands/spec.md, plugins/component/commands/ship.md, docs/rules/plugins/component/commands/spec.yml, docs/rules/plugins/component/commands/ship.yml, docs/rules/register.yml, tests/cplat/test_149_decide_by_default.py, docs/changelog.d/254-approve-and-ship-overlaps-the-spec-landing.changed.md, plugins/component/.claude-plugin/plugin.json, .claude-plugin/marketplace.json
**Covers:** AC-254.1, AC-254.3, AC-254.9, AC-254.10, AC-254.11, AC-254.12
**Goal:** the person approves and ships with one answer. The coordinator lands the spec PR in the background and starts the ship at once. A spec approved at once is pushed once.

**Implementation notes:**
- `spec.md` F: the four options of the contract, in that order. "Approve only" is today's A. "Approve and ship" runs A.1–A.2, then `cplat spec land <spec_id> --detach`, then reads `${CLAUDE_PLUGIN_ROOT}/commands/ship.md` and follows it for `<n>`, with no `cplat next` and no other question. Change/Review publish a draft that was never published first.
- `spec.md` B.5: commit, publish only when Q asked questions, then F. Q.3 stays as it is (it publishes answered drafts, AC-254.10).
- `ship.md`: name `STOPPED:` next to the outputs that do not go to `shared:diagnose`. Print it and `cplat component ship status`, then end as Escalate ends. Never call `ship escalate` for it, because `cplat` already escalated.
- Keep R6 (approval is the user's word) and R7 (the only push is publish/land) unchanged in meaning. "Approve and ship" is one answer of the user's own (A3).
- Rule 6 of `docs/rules/README.md`: the two prompts may not grow. Pay for the new words by shortening others in the same files without dropping a step or a result word. If that is impossible, follow "Raise the baseline" (`docs/rules/register.yml`).
- Register entries: quote every new or changed rule sentence in `spec.yml`/`ship.yml` with class and `source: "spec 254"`. Run `cplat platform rules check --only plugins/component/commands`.
- `test_149_decide_by_default.py`: the component case expects F's new options (keep the system case as it is, since `/system:spec` is a non-goal). Keep the `# interface:` rule for a pinned literal.
- Changelog fragment per `docs/changelog.d/README.md` (`changed`). Bold summary: "Approve and ship" lands the spec PR in the background while the plan runs (journey 46: 2–3 min per spec step). Body: one answer, one push, the join before the build's push, the `cplat next` item when the land fails, `CPLAT_SPEC_LAND_OVERLAP=0` as the fallback. Then "Update the plugins".
- Bump the `component` plugin by a minor version (1.33.4 → 1.34.0) in `plugin.json` and its entry in `marketplace.json`.

**Done when:** the acceptance tests of AC-254.1, AC-254.3, AC-254.9, AC-254.10 and the prompt part of AC-254.12 pass. `cplat platform rules check` passes. `cplat platform pr-check` reports no fragment, version or rules-baseline error. `devbox run validate` passes. AC-254.11 is checked in the next recorded journey (approval answer → first plan-unit call ≤ 20 s, no ship question).

## t4 — cplat spec land --detach/--background, overlap-safe foreground land, set-status stop, approve clear

**Files:** scripts/cplat/spec_pr.py, scripts/cplat/spec.py, tests/cplat/test_spec_pr.py
**Covers:** AC-254.2, AC-254.4, AC-254.7, AC-254.8, AC-254.12
**Goal:** `cplat spec land <id> --detach` publishes in the foreground and returns with the PR, pid and log line, while a detached `--background` process waits for CI and merges with `REMOTE`. A foreground land on a branch the ship works on neither deletes nor publishes the plan. A spec moved to draft or superseded stops its land.

**Implementation notes:**
- `spec.py` parser: `land` gets `--detach` and a hidden `--background` (`help=argparse.SUPPRESS`), mutually exclusive.
- `spec_pr.land(root, spec, *, detach=False, background=False)`, following the contract:
  - `detach`: `spec_land_bg.overlap_on()` false → the overlap-off line, then the foreground land. Otherwise run publish, review/comment and ready as today, then `spec_land_bg.start`, then print the line, exit 0.
  - `background`: run `pr.wait(..., mode=land_merge.REMOTE, before_merge=...)` on the recorded PR without publishing again, then `milestones.spec_approved` on success.
  - The overlap case of the foreground land: mode `REMOTE` and the push guard.
- Factor the push out of `publish` into one helper that applies the push guard of the contract. `publish` without the overlap case pushes `-u origin <branch>` as today.
- `spec.main` `set-status`: after `set_status`, for `draft`/`superseded`, `spec_land_bg.stop(...)` and print the line of the contract when it killed a process. `approve`: `spec_land_bg.clear(...)` after `approve`.
- Keep `cplat spec land <id>` without flags byte-for-byte as today when there is no record and no unfinished ship state of the spec.
- `test_spec_pr.py`: adjust the fakes for the new `pr.wait` keyword. Add unit cases for the push guard (record head already on origin → no push; plan commits in range → refused) and for `--detach` (spawn recorder, record written, no `pr.wait` in the foreground).

**Done when:** the acceptance tests of AC-254.2, AC-254.12 (the command part), the land part of AC-254.4 and AC-254.8 (set-status stops the land, `before_merge` refuses a changed spec), and the foreground recovery of AC-254.7 (no plan commit pushed, no local cleanup) pass. `cplat quiet test-fast -- tests/cplat/test_spec_pr.py` passes.

## t5 — The ship's join (spec_land_join) in ship pr, the land push and set_phase

**Files:** scripts/cplat/spec_land_join.py, scripts/cplat/ship.py, tests/cplat/test_spec_land_join_unit.py
**Covers:** AC-254.5, AC-254.6, AC-254.7, AC-254.8
**Goal:** the ship pushes nothing to `feature/<id>` before the spec PR landed. When it landed, `main` is merged into the branch without a step by hand. When it did not land or the spec changed, the run stops with the contract's `STOPPED:` line and keeps the local commits.

**Implementation notes:**
- `spec_land_join.py`: `Stopped` and its four subclasses, `guard` and `join`, exactly as the contract's steps 1–8. Git goes through `ship.run`. `sleep` and the clock are parameters, so tests do not wait.
- `ship.open_pr`: call `join` after the branch check and before `_fill_closes`/`run_ci`/push, and print its lines with `say`.
- `ship.push_ahead`: call `join` before its `git push`.
- `ship.set_phase`: call `guard` before saving the phase.
- `ship.main` for `pr`, `phase` and `land`: catch `spec_land_join.Stopped`, run `escalate(repo, e.reason, "decision")`, print `STOPPED: <reason>`, return 1.
- `join` never pushes. The first push stays `open_pr`'s `git push -u origin <branch>`, which then creates the branch again on origin (A2).
- Unit tests: join waits while landing (fake `spec_land_bg.status` sequence); not-merged → `NotLanded` and no merge; the remote branch kept 60 s → `BranchKept`; spec blob differs → `SpecDiffers`; the success path calls `merge_base_into` with `keep_ours` of the spec folder and deletes the record; `guard` raises on `changed`.

**Done when:** the acceptance tests of AC-254.5, AC-254.6, the ship side of AC-254.7 (the `STOPPED:` line, the local commits kept, nothing pushed) and of AC-254.8 (the reason at the next step) pass. `cplat quiet test-fast` passes, including the existing ship branch and PR tests (`tests/cplat/test_ship_branch_after_squash_410.py` among them).

## t6 — cplat next shows one spec-land item for a spec PR that did not land

**Files:** scripts/cplat/nextstate.py, scripts/cplat/nextquestions.py, scripts/cplat/nextscreen.py
**Covers:** AC-254.7
**Goal:** after a failed background land, `cplat next` shows one stopped item `spec PR <url>` whose first option runs `cplat spec land <id>` and then `/component:ship <n>`, and no second item for the ship that stopped on it.

**Implementation notes:**
- `nextstate._collect`: one more `_Task` running `spec_land_bg.next_items(repo_dir, slug)` (import inside the task function), waited for as source `github`, kinds `["spec-land"]`, default `[]`. Add its items next to the follow-up items.
- `nextstate`: `GROUP_OF`, `KINDS` and the escalation drop of the contract (after the items are joined, before `_ship_items`). Name the kind in the module docstring.
- `nextquestions`: the `spec-land` branch in `_stopped` and `actions`, as in the contract.
- `nextscreen`: the `_ALSO` and `_KIND_STAGE` entries. The stopped block counts the item as a stopped run (no special case).
- Run the existing `cplat next` tests (`tests/cplat/test_192_*`, `test_193_*`, `test_252_next.py`, `test_next_after_spec_land_891.py`). If one lists every kind and fails, tell the orchestrator rather than changing the test.

**Done when:** the `cplat next` acceptance tests of AC-254.7 pass. `cplat quiet test-fast` passes.
