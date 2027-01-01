---
spec_id: 298-unattended-runs-refresh-stale-gate
shape: platform
spec_hash: 7e64a1932060
summary: cplat platform gate-samples refresh captures stale gate samples in a marked throwaway private repo on the capture runner, removes it and its leftovers; the build and the land re-plan run it in code
tasks:
  - id: t1
    title: gate-samples.py keeps the samples it does not capture and names the refresh
    files: [scripts/gate-samples.py, tests/cplat/gate_samples.py, tests/cplat/test_gate_samples_kept.py]
    covers: [AC-298.1]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t2
    title: gate_capture setting and the GitHub steps of a capture (preflight, repo, runs, removal, leftovers)
    files: [scripts/cplat/settings.py, scripts/cplat/gate_capture_gh.py, tests/cplat/test_gate_capture_gh.py]
    covers: [AC-298.1, AC-298.3, AC-298.4, AC-298.5, AC-298.6, AC-298.7]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t3
    title: cplat platform gate-samples refresh and leftovers
    files: [scripts/cplat/gate_refresh.py, scripts/cplat/gate_restamp.py, scripts/cplat/cplat.py, scripts/cplat/waitdetach.py, tests/cplat/test_gate_refresh.py]
    covers: [AC-298.1, AC-298.2, AC-298.3, AC-298.4, AC-298.5, AC-298.6, AC-298.7]
    parallel_safe: false
    depends_on: [t1, t2]
    done: true
  - id: t4
    title: the build checks at the schedule and refreshes or stops once after the workflow tasks
    files: [scripts/cplat/build_gate.py, scripts/cplat/buildcmd.py, tests/cplat/test_build_gate.py]
    covers: [AC-298.5, AC-298.8]
    parallel_safe: true
    depends_on: [t3]
    done: true
  - id: t5
    title: a land re-plan refreshes the gate samples and stops only when no capture is possible
    files: [scripts/cplat/land_replan.py, tests/cplat/test_266_unlisted_files.py, tests/cplat/test_land_replan_unassigned.py]
    covers: [AC-298.9]
    parallel_safe: true
    depends_on: [t3]
    done: true
  - id: t6
    title: contributor docs and changelog fragment for the gate samples refresh
    files: [CONTRIBUTING.md, docs/auto-merge.md, docs/changelog.d/298-unattended-runs-refresh-stale-gate.added.md]
    covers: []
    parallel_safe: true
    depends_on: []
    done: true
human_steps:
  - Add gate_capture (owner and runner of spec 255's private capture, optional docker_matrix) to ~/.config/sdlc-foundry/settings.yml on each machine that runs the dispatcher
  - Give the gh login the capture scopes once - gh auth refresh -h github.com -s delete_repo,delete:packages,read:packages,workflow
---

# Plan — 298 Unattended runs refresh stale gate samples

The contract is in [design.md](design.md). Level 1: t1, t2, t6 in parallel; level 2: t3; level 3: t4 and t5 in parallel.

## t1 — gate-samples.py keeps the samples it does not capture and names the refresh

**Files:** scripts/gate-samples.py, tests/cplat/gate_samples.py, tests/cplat/test_gate_samples_kept.py
**Covers:** AC-298.1
**Goal:** `capture` works without a run store and leaves a manifest that passes the freshness check of AC-236.7, and every stale message names `cplat platform gate-samples refresh`.

**Implementation notes:**
- `capture`: drop the "no run store" error. Without `--runs-repo`/`CPLAT_RUNS_REPO`, the run-store samples are not read (A2); with one, as today (a person's manual capture keeps the option).
- Every manifest entry that this capture did not write (the two run-store samples, the in-progress view without `--in-progress-view`) keeps its file and gets `template_sha256` = the current hash and `restamped_reason: "<date> kept from <captured_at>: <why>"` (`the workflow does not produce run-store records (spec 298)`, `the main run finished before a view in progress was read`).
- `Scrub`: also map the owner in lower case (GHCR image names) to `acme`; `leaks` checks it too.
- `check` and `tests/cplat/gate_samples.py` (`RECAPTURE`): `refresh: cplat platform gate-samples refresh (or: uv run scripts/gate-samples.py capture --repo <owner/repo> --commit <sha> --tag <vX.Y.Z>)`; the old text stays a substring, because AC-236.7's tests look for `scripts/gate-samples.py capture`.
- Unit tests in `test_gate_samples_kept.py` with a fake `gh` on PATH: kept entries are fresh and carry their reason; a mixed-case owner leaves no trace.

**Done when:** `cplat quiet test-fast -- tests/cplat/test_gate_samples_kept.py tests/cplat/test_236_gate_samples.py` passes and the AC-298.1 tests about the manifest pass.

## t2 — gate_capture setting and the GitHub steps of a capture

**Files:** scripts/cplat/settings.py, scripts/cplat/gate_capture_gh.py, tests/cplat/test_gate_capture_gh.py
**Covers:** AC-298.1, AC-298.3, AC-298.4, AC-298.5, AC-298.6, AC-298.7
**Goal:** every GitHub step of a capture as small functions behind one `_gh(args, step)` seam, using the person's login only through `ghaccess.full_login(step)`.

**Implementation notes:**
- `settings.gate_capture()` per the design's Setting contract: personal file only; the key in `.platform-settings.yml` is an error; docstring entry like the other keys.
- `preflight(cfg) -> str | None` with the exact reasons and order of the design (scopes from `X-OAuth-Scopes` of `gh api -i user`; org membership and `members_can_*`).
- `new_name(now) -> (name, id)`, `create(owner, name, id)` with the description marker, `set_variables`, `push(workdir, url, refs)` (git with the full-login env, so the unit's credential helper asks the real `gh`).
- `wait_run(owner, name, *, event, branch|commit, deadline, runner_wait=None, on_view=None)`: poll every 15 s; `RunnerMissing` when the first job did not start within `runner_wait`; `JobFailed(job, run_id, kind)`; `TimeLimit(step)`; `on_view` gets each view while not completed (for the in-progress sample).
- `failed_log(owner, name, run_id, path)` writes `gh run view --log-failed` to the kept log.
- `remove(owner, name) -> list[str]` images first (org or user endpoint, 404 = gone), then the repo only when the images are gone; returns the `WARNING:` lines.
- `leftovers(owner, now) -> list[dict]`: pattern **and** exact marker with the same id; `remove_leftovers(owner, older_than)`.
- `announce(text)`: prints `using your full GitHub login: …` once per process unless `ghaccess.limited()` (then `full_login` prints it); never sets `os.environ`; masks tokens in every error text.
- Unit tests with a recorded fake `gh`: marker matching (a repo with the pattern but another description is never touched), removal order, warnings, scopes, the announce line before the first call, no token in output.

**Done when:** `cplat quiet test-fast -- tests/cplat/test_gate_capture_gh.py` passes; the acceptance tests of AC-298.4 and AC-298.6 that need only these functions pass.

## t3 — cplat platform gate-samples refresh and leftovers

**Files:** scripts/cplat/gate_refresh.py, scripts/cplat/gate_restamp.py, scripts/cplat/cplat.py, scripts/cplat/waitdetach.py, tests/cplat/test_gate_refresh.py
**Covers:** AC-298.1, AC-298.2, AC-298.3, AC-298.4, AC-298.5, AC-298.6, AC-298.7
**Goal:** the command of the design's contract, with `refresh()`, `check()` and the `capture()` seam as its library.

**Implementation notes:**
- `cplat.py`: `"gate-samples": ("gate_refresh", [])` under `platform`, and its usage line. `waitdetach.WAIT_COMMANDS`: `("platform", "gate-samples", "refresh")`, `("component", "build", "resolved")`, `("component", "build", "replan-land")`.
- `gate_restamp.restamp(repo, since, reason, message=COMMIT_MESSAGE)`: the commit subject as a parameter, default unchanged.
- Steps 1–5 of the contract; `since` found by walking the workflow's history for the manifest's hash.
- Render: `git archive HEAD templates/service-python` into a temp dir, then `copier copy --trust --defaults --data project_name=svc --data github_org=<owner>`.
- Capture order (A3): bootstrap push to `main` and cancel its run; branch `capture` with one comment in `src/svc/__init__.py`; PR; PR run green (15-minute runner wait on it); `git merge --no-ff` as `sample <dev@example.invalid>`, push `main`; save the main view while not completed; main run green; tag `v0.1.0` on it, tag run green; `scripts/gate-samples.py capture --repo --commit --tag --in-progress-view --out <temp copy of the gates folder>` with the full-login env; copy back and commit.
- One `try/finally` plus `SIGINT`/`SIGTERM` handlers and the 90-minute deadline around everything after `create`; removal before exit, its warnings printed, exit code kept (130/143 on a signal).
- Exit 1 lines (failed job and kept log; leaked sample) and exit 3 lines exactly as in the design; `leftovers [--json] [--remove]`.
- Unit tests: decide (fresh, restamp, capture), commit of only the gates paths with sign-off, the samples unchanged on exit 1 and 3, the removal on a signal, `--check` creating nothing.

**Done when:** `cplat quiet test-fast -- tests/cplat/test_gate_refresh.py tests/cplat/test_wait_commands_listed.py tests/cplat/test_gate_restamp.py` passes and the acceptance tests of AC-298.1 to AC-298.7 pass.

## t4 — the build checks at the schedule and refreshes or stops once after the workflow tasks

**Files:** scripts/cplat/build_gate.py, scripts/cplat/buildcmd.py, tests/cplat/test_build_gate.py
**Covers:** AC-298.5, AC-298.8
**Goal:** the design's Build section in code, so that no prompt changes.

**Implementation notes:**
- `build_gate.at_schedule(repo, sp) -> list[str]` and `after_task(repo, sp, task) -> tuple[int, list[str]]`; state file `<git common dir>/cplat-gate-capture.json`.
- `buildcmd schedule`: append `at_schedule` lines after the table (text and `--json` as a `gate_capture` key); the check runs once per spec and run.
- `buildcmd resolved`: run `after_task` only when `land_replan.after_task` returned 0; print its lines; its code is the exit code.
- Stop once: in a ship of this spec, `ship.escalate(..., "environment")`; otherwise only the `STOPPED:` line and exit 4.
- `DEFECT:` line for exit 1 (AC-298.5) names the workflow tasks and the command to run again.
- Unit tests with `gate_refresh.check`/`refresh` monkeypatched: possible → refresh after the last workflow task; not possible → `PERSON STEP` at the schedule, no stop before the last task, one stop after it; a resumed run with fresh samples goes on.

**Done when:** `cplat quiet test-fast -- tests/cplat/test_build_gate.py` passes and the acceptance tests of AC-298.8 pass.

## t5 — a land re-plan refreshes the gate samples and stops only when no capture is possible

**Files:** scripts/cplat/land_replan.py, tests/cplat/test_266_unlisted_files.py, tests/cplat/test_land_replan_unassigned.py
**Covers:** AC-298.9
**Goal:** AC-298.9 replaces AC-266.9: a refused restamp captures instead of stopping.

**Implementation notes:**
- `_settle` and `after_task` call `gate_refresh.refresh(repo, since=base, reason=_restamp_reason(...))`; outcomes as in the design's Land re-plan section (0 as today, 3 → `_stop` naming `cannot capture here`, 1 → `DEFECT:` and the command to run again).
- The `TAKEN FROM MAIN` line says "the gate samples are refreshed after the reopened tasks".
- The two existing test files assert the AC-266.9 stop on a refused restamp: change them to AC-298.9 (refused restamp → capture through a monkeypatched `gate_refresh.capture`; the stop only when it returns 3) and tag them with AC-298.9.

**Done when:** `cplat quiet test-fast -- tests/cplat/test_266_unlisted_files.py tests/cplat/test_land_replan_unassigned.py tests/cplat/test_266_land_back_to_build.py` passes and the acceptance tests of AC-298.9 pass.

## t6 — contributor docs and changelog fragment

**Files:** CONTRIBUTING.md, docs/auto-merge.md, docs/changelog.d/298-unattended-runs-refresh-stale-gate.added.md
**Covers:** none (docs: needed)
**Goal:** a contributor knows how gate samples are refreshed and what the machine needs.

**Implementation notes:**
- CONTRIBUTING.md: a short "Gate samples" section under the checks: when they go stale, `cplat platform gate-samples refresh` (nothing, restamp or capture), the `gate_capture` setting, the scopes, `leftovers`, that it runs only on the self-hosted runner and removes its repos, ADR-188.
- docs/auto-merge.md: the land re-plan sentence says the samples are refreshed, and a stop happens only when no capture is possible here.
- Fragment (`added`): bold summary ending in `(#1603).`, what changed, the **Action:** with the setting and `gh auth refresh` scopes.

**Done when:** `devbox run ci` link and fragment checks pass.
