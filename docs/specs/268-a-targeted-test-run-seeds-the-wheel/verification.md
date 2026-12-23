# Verification — 268 A targeted test run seeds the wheel cache only when needed

**Result:** pass
**Commit:** 9d4a5e30 · **Base:** 35a7bf7c^ (feature commits 35a7bf7c..9d4a5e30) · **Trace:** 7/7 criteria named by tests (`tests/cplat/test_268_runtemp_seeding.py`)

| Criterion | Verdict | Tests | Implementation | Notes |
|---|---|---|---|---|
| AC-268.1 | met | `tests/cplat/test_268_runtemp_seeding.py::test_a_run_without_uv_links_nothing_from_the_wheel_cache_ac_268_1[serial,xdist,basetemp]` | `tests/cplat/runtemp.py:420` (no `_seed` at start, shims only), `tests/cplat/runtemp.py:614-623` (`--basetemp`: shims instead of `_seed`), `tests/cplat/runtemp.py:244-252` (shim seeds only for the run's `UV_CACHE_DIR` and missing marker) | Asserts no bucket file in the run cache, no `seeded` marker, every W file `st_nlink == 1`, W inodes, link counts and snapshot unchanged. |
| AC-268.2 | met | `...::test_a_nested_uv_run_offline_finds_the_warm_cache_ac_268_2[alone,file,after-non-uv-tests,full-suite-of-three-files × serial,auto]`, `...::test_two_workers_starting_uv_at_the_same_time_both_succeed_ac_268_2` | `tests/cplat/runtemp.py:255-273` (`_write_shims`, real tool resolved past shim dirs), `tests/cplat/runtemp.py:276-289` (`_seed_once`, blocking `flock`, marker in `finally`), `tests/cplat/runtemp.py:293-299` (`--seed` branch), `tests/cplat/runtemp.py:31` (`PATH` in `ENV_NAMES`), `tests/cplat/runtemp.py:604` (`PATH` to workers) | `UV_OFFLINE=1`; the W archive is patched to print `warm`, so the output proves W's copy was used, not a fresh unpack. Earlier non-uv tests on the same worker seeded nothing. Barrier forces two workers at once; both rc 0, both see W's entries. |
| AC-268.3 | met | `...::test_a_wheel_a_nested_uv_downloaded_flows_back_to_the_wheel_cache_ac_268_3[no-uv,uv]`, `...::test_a_missing_wheel_cache_with_a_nested_uv_passes_ac_268_3`, `...::test_an_unreadable_wheel_cache_with_a_nested_uv_passes_ac_268_3` | `tests/cplat/runtemp.py:282-287` (marker written even when `_seed` fails), `tests/cplat/runtemp.py:293-298` (never raises); `_flow_back` unchanged, `_is_bucket` (`runtemp.py:78`) skips `.cplat-runtemp` | Flow-back asserted after `wait_removed`; missing and `chmod 000` W: run passes, uv rc 0. |
| AC-268.4 | met | `...::test_the_developers_cache_and_the_temp_root_end_as_208_holds_them_ac_268_4[passing,failing × no-uv,uv × serial,xdist]`; adapted `tests/cplat/test_208_runtemp.py` (no assertion changed) | `tests/cplat/runtemp.py:461-466` (`finish` restores `PATH` with the other two); shim dir inside `uv-cache/` (`runtemp.py:241`), so 208's removal and retention paths cover it | Dev cache snapshot unchanged; passing run leaves R empty; failing run keeps exactly `.lock`, `run.json`, `failed/<slug>` with the test's file and no `uv-cache`/`.cplat-runtemp`. |
| AC-268.5 | met | `...::test_a_run_without_uv_reads_and_links_none_of_a_large_wheel_cache_ac_268_5` (cause) | `tests/cplat/runtemp.py:420` | Hand measurement (A1), 2026-12-22: `devbox run test-fast -- tests/cplat/test_267_mutation_platform.py` wall clock 1.75 s, 1.68 s, 1.69 s (median 1.69 s ≤ 5 s); wheel cache 66,415 files (≥ 60,000). |
| AC-268.6 | met | `...::test_a_run_without_uv_reads_and_links_none_of_a_large_wheel_cache_ac_268_5` (cause) | `tests/cplat/runtemp.py:420` | `cplat spec mutate 267-a-build-acts-on-mutation-survivors --base 9524cb8` (the default base reports "no changed source line", as 267 is already in the branch base): "1 of 20 mutants of the changed code were caught" — all 20 mutants tested (1 killed, 19 survived), none untested for time, at the default limit 20 and budget 90 s. |
| AC-268.7 | met (local); CI half in the PR | `...::test_seeding_happens_once_per_run_not_once_per_uv_start_ac_268_7` (cause) | `tests/cplat/runtemp.py:280-287` | Full local `test-fast -- --full`: before (35a7bf7c^, no change) 3461.73 s (18191 passed), after (9d4a5e30) 1132.66 s (18217 passed); the before run ran on a loaded machine, so the gap overstates the gain, but the change is not longer. The CI shard sum vs. main's latest green run can only be measured once the PR's CI has run; it is recorded in the PR. |

Departure (practice): AC-268.5 to .7 are not marked `TEST LOOSER` although their in-suite tests assert only the cause, because assumption A1 of the approved spec moves the wall-clock outcome out of the unit suite into a recorded hand measurement; the measurements are recorded in the rows above instead (reviewer's `fail` was only for the missing numbers; added by the orchestrator, no second review pass).

## Non-goals

No change to the wheel cache's bound, pruning or contents (`_seed`, `_flow_back`, `WHEEL_BOUND` unchanged); no change to the e2e throwaway caches, generated-repo test setups or the mutation check's limit, budget or selection. No template-owned layout touched. ✔

## Deviations from the plan

- `tests/cplat/test_178_fake_prelude.py` changed but is in no task's `files`: one allowlist entry for `runtemp.py::_write_shims` (a real shim, not a fake program). Acceptable: the 178 lint would otherwise flag the shim, and the entry is scoped and reasoned.
- Task t1 is marked `done: true`; its **Done when** measurements are now recorded above and within bounds.
- Observation (no verdict impact): with an explicit `--basetemp` and xdist, the shim `PATH` reaches workers only if xdist's `pytest_configure_node` runs after the controller's `pytest_sessionstart` (`runtemp.py:614-623`); no test covers that combination. Worst case is an unseeded cache, which AC-268.3 accepts as only slower.

## Contract

Matches `design.md`: shim paths `C/.cplat-runtemp/bin/{uv,uvx}` mode 0755 via temp name and `os.rename`, shim text with `shlex.quote`d paths, `seed.lock`/`seeded`, `PATH` set only when a shim is written, real tool looked up with shim dirs removed, `--seed <C> <tag>` never raising. Spec 208 design pointer, CONTRIBUTING.md sentence and changelog fragment present. ✔

## Mutation check (report only)

Skipped: no changed source line to mutate.
