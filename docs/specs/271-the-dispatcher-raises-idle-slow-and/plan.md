---
spec_id: 271-the-dispatcher-raises-idle-slow-and
shape: platform
spec_hash: 41b42e7156a5
summary: Delta over the shipped watchdog (#1850) - reminders never go to GitHub (no GitHub cell, old reminder issues closed once from the notify state, doctor warning for events.reminder.github), idle reasons from waits_for and one source for the status rows, guides and changelog
tasks:
  - id: t1
    title: Reminders off GitHub - no GitHub cell, close old reminder issues, doctor warning
    files: [scripts/cplat/notify_config.py, scripts/cplat/notify.py, tests/cplat/test_271_notify_unit.py, tests/cplat/test_notify.py]
    covers: [AC-271.9, AC-271.10, AC-271.11, AC-271.12, AC-271.13]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t2
    title: Watchdog follow-ups - idle reasons from waits_for, status rows from open_rows
    files: [scripts/cplat/dispatch_watchdog.py, scripts/cplat/dispatch_view.py, tests/cplat/test_271_watchdog_unit.py, tests/cplat/test_271_status_unit.py]
    covers: [AC-271.2, AC-271.3, AC-271.4, AC-271.5, AC-271.7, AC-271.8]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t3
    title: Dispatcher and notification guides, changelog fragment
    files: [docs/notifications.md, docs/dispatch.md, docs/changelog.d/271-reminders-off-github.changed.md]
    covers: []
    parallel_safe: true
    depends_on: []
    done: true
---

The first build (plan.v1.md, verification.md) is on main. This plan builds only what the amendment of 2026-12-31 needs, plus the two follow-ups the verification named, so that every active criterion is checked against the current code. ADR-192 (`docs/adr/192-reminders-never-go-to-github.md`) was created by the architect and is in no task.

## t1 — Reminders off GitHub - no GitHub cell, close old reminder issues, doctor warning

**Files:** scripts/cplat/notify_config.py, scripts/cplat/notify.py, tests/cplat/test_271_notify_unit.py, tests/cplat/test_notify.py
**Covers:** AC-271.9, AC-271.10, AC-271.11, AC-271.12, AC-271.13
**Goal:** a reminder reaches the desktop (and Slack or e-mail where `notify.yaml` sets them), never GitHub; the reminder issues the dispatcher opened before are closed once, from the notify state's own records; a file with `events.reminder.github: instant` stays valid and the doctor warns (design.md, Contract, "Notifications").

**Implementation notes:**
- `notify_config`: drop `"reminder"` from `GITHUB_INSTANT` (keep `idle`, `slow`). In `cells_for`, after the platform rule, set `cells["github"] = "off"` for event `reminder`, also when `reminder.github` is in `cfg.explicit`. Update the module docstring.
- `notify_config.doctor_checks`: when `cfg.events["reminder"]["github"] == "instant"` and `"reminder.github" in cfg.explicit`, add `check(WARN, "notify.yaml", "events.reminder.github has no effect: reminders no longer go to GitHub", f"remove events.reminder.github from {default_path()}")` before the channel rows. `load` stays as it is.
- `notify._process`: right after the state is loaded, a helper `_close_reminder_issues(state, when)`: for every record with `event == "reminder"` whose `sent.github.ref` starts with `http` (resolved or not), `gh(["issue", "close", ref])`; on success delete `sent["github"]` and set `github_closed`; on an exception `_log` and leave the record, so the next pass retries. It runs under `scope` and in quiet hours too, and reads no record of another event.
- `events_of`, `_send_github`, `_resolve` and `defer` stay unchanged; with no GitHub cell a reminder never reaches `_send_github`.
- `tests/cplat/test_271_notify_unit.py`: the preset test expects `reminder` desktop only; the platform test expects `cells_for(cfg, "reminder", "platform")["github"] == "off"`; the quiet-hours test expects `["desktop"]` for the reminder.
- New unit tests there: an explicit `reminder.github: instant` still yields `off` and the doctor row; an open and a resolved reminder record with an issue URL are closed once and lose `sent.github`, a `stuck` record with a URL is not touched; a refused close is retried on the next pass; the open reminder's desktop entry stays `already`.
- `tests/cplat/test_notify.py`: adjust any preset expectation that assumed `reminder` on GitHub.

**Done when:** `devbox run test-fast -- tests/cplat/test_notify.py tests/cplat/test_271_notify_unit.py tests/cplat/test_179_platform_notify.py tests/cplat/test_264_notify_unit.py tests/cplat/test_262_doctor.py tests/cplat/test_dispatch_notify.py` passes, and the spec 271 acceptance tests of AC-271.9 to AC-271.13 pass.

## t2 — Watchdog follow-ups - idle reasons from waits_for, status rows from open_rows

**Files:** scripts/cplat/dispatch_watchdog.py, scripts/cplat/dispatch_view.py, tests/cplat/test_271_watchdog_unit.py, tests/cplat/test_271_status_unit.py
**Covers:** AC-271.2, AC-271.3, AC-271.4, AC-271.5, AC-271.7, AC-271.8
**Goal:** the two gaps verification.md named: the idle reason is the `waits_for.text` that `dispatch status` shows, and `status` takes its watchdog rows from `dispatch_watchdog.open_rows`. AC-271.3, AC-271.4, AC-271.5 and AC-271.7 are met on main; their code lives in `dispatch_watchdog.py`, so this task keeps their acceptance tests green (design.md, Contract, "check" and "open_rows").

**Implementation notes:**
- `dispatch_watchdog._waiting`: build `{row["item"]: row["waits_for"]}` from `cycle.get("waiting")`; a queue or `ship-busy` row without `waits_for` takes the one of its item. `_reason` already prefers `waits_for.text`.
- `dispatch_view._watchdog_rows(state)`: return `dispatch_watchdog.open_rows(state)` with `item` and `text` cast to `str`. Import `dispatch_watchdog` inside the function: `dispatch_watchdog` uses `dispatch_view._phase`, so a module-level import would be circular.
- `tests/cplat/test_271_watchdog_unit.py`: a cycle record whose `waiting` carries `waits_for.text` for a queued item gives that text in the idle reason; an item not in `waiting` keeps `not started`.
- `tests/cplat/test_271_status_unit.py`: a reminder record with `since` shows that `since` in `status --json`; one without it shows `first`.

**Done when:** `devbox run test-fast -- tests/cplat/test_271_watchdog_unit.py tests/cplat/test_271_status_unit.py tests/cplat/test_271_cycle_unit.py tests/cplat/test_dispatch_view.py tests/cplat/test_json_outputs_contract.py` passes, and the spec 271 acceptance tests of AC-271.2 to AC-271.5, AC-271.7 and AC-271.8 pass.

## t3 — Dispatcher and notification guides, changelog fragment

**Files:** docs/notifications.md, docs/dispatch.md, docs/changelog.d/271-reminders-off-github.changed.md
**Covers:** (none; docs for AC-271.10 to AC-271.13)
**Goal:** the guides say that reminders go to the desktop only by default and never to GitHub, and the changelog says so (spec `docs: needed`).

**Implementation notes:**
- `docs/notifications.md`: the event table row of `reminder` says "never sent to GitHub"; section "Platform repo escalations" drops "its reminders go to GitHub as well" and says reminders stay on the desktop (Slack or e-mail when set) in every repo; add one sentence that `events.reminder.github` has no effect and `cplat platform doctor` warns about it; link ADR-192.
- `docs/dispatch.md`, section Watchdog: the `reminder` row says desktop only by default, no GitHub issue; one sentence that the first cycle after the update closes the reminder issues opened before, and the counts carry on.
- Fragment `271-reminders-off-github.changed.md`, in the format of `docs/changelog.d/README.md` (bold one-sentence summary with the reference it asks for, relative link to `../specs/271-the-dispatcher-raises-idle-slow-and/spec.md`): no more reminder issues, the old ones are closed once, reminders stay on the desktop (Slack or e-mail when set), the doctor warns about `events.reminder.github`; end with "Update the plugins (`/plugin marketplace update`)".

**Done when:** the docs and link checks pass (`devbox run ci`), and `cplat platform pr-check` finds the fragment.
