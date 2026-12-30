---
spec_id: 271-the-dispatcher-raises-idle-slow-and
title: The dispatcher raises idle, slow and unanswered needs
status: done
priority: P1
shape: platform
---

# 271 — The dispatcher raises idle, slow and unanswered needs

## Problem

The dispatcher notifies single events once (`escalation`, `stuck`, `budget`, …; spec 167, `dispatch_notify.py`), but nothing watches whether it delivers. For a `platform` repo an escalation goes to the desktop only (`PLATFORM_ESCALATION`), so a stop at night reaches nobody, and it is never notified again. On 2026-12-21/22 the platform repo showed all three gaps:

- **Unanswered:** spec 265 stopped at 04:05 and spec 266 at 08:37. Each got one desktop notice; both waited until about 10:15.
- **Idle:** with approved specs queued, the only running slot stood empty for about 4 hours in total (09:31–11:49, 16:53–17:38, 22:57–23:57), and 1 of 4 slots was used all day. No need was raised.
- **Slow:** a clean ship takes about 2.5 hours. Specs 265 and 266 ran 4 to 4.5 hours before they stopped, and nothing said so.

## Stories

As the person responsible for the backlog, I want to be told when the dispatcher stops delivering — a stop nobody answered, slots standing empty while work is ready, a unit far slower than usual — so that I can step in within the hour instead of finding out the next day.

As someone who receives the notifications, I want each of these raised once per situation and repeated at a bounded rate, so that the watchdog never floods me.

**Repos:** sdlc-foundry (the platform; the behaviour reaches every repo that runs the dispatcher through `cplat` and the plugins).

## Acceptance criteria

Unanswered stops.

- **AC-271.1** Given an `escalation` or `stuck` need that is still open `remind_after` (default 2 h) after it was first notified, when a cycle runs outside quiet hours, then the dispatcher notifies it again on the same channels with `reminder <k>: <item> waits for you since <time> (<hours> h)`, at most once per `remind_after`, and at most 3 reminders per need; a need answered, resumed or skipped is never reminded.

Idle slots.

- **AC-271.2** Given at least one item that `dispatch status` lists as ready or `ship-busy`, and fewer units running than the slots allowed for it (`slots`, or `ship_slots` of spec 270 for ship units), when this has lasted `idle_after` (default 30 min) of cycles without a unit starting, then the dispatcher raises an `idle` need with `idle: <k> of <n> slots used for <minutes> min while <m> items wait (<first reasons>)` and notifies it.
- **AC-271.3** Given an open `idle` need, when a unit starts, the queue empties, or the dispatcher is paused by the person, then the need is closed; a hold for a budget stop (`budget` need or the plan usage stop level) is not idle and raises no `idle` need.

Slow units.

- **AC-271.4** Given a running unit whose time in its current run exceeds `slow_factor` (default 2) times the median of the last 10 finished units of the same kind and mode in this repo (or 5 h when fewer than 3 such units exist), when a cycle runs, then the dispatcher raises a `slow` need with `slow: <unit> running <h> h in phase <phase> (usual <median> h); log: <path>` and notifies it once per unit run.
- **AC-271.5** Given a `slow` need, when its unit ends, then the need is closed. The watchdog never stops, restarts or kills a unit.

Channels and limits.

- **AC-271.6** Given no `notify.yaml`, when the watchdog notifies, then `idle`, `slow` and reminders use the Recommended preset: desktop and GitHub instant. A `platform` repo's reminders go to GitHub as well, even though its first `escalation` notice stays desktop only (`PLATFORM_ESCALATION`). Each event can be set in `notify.yaml` like the others (`idle`, `slow`, `reminder`).
- **AC-271.7** Given a day with watchdog needs, when the daily digest is built, then it has a section Watchdog: per need its kind, item, start, end and duration, and the hours the slots stood idle while work waited.
- **AC-271.8** Given `remind_after`, `idle_after` and `slow_factor` in `.platform/dispatch.yml`, when the policy is read, then out-of-range values (`remind_after` under 30 min, `idle_after` under 10 min, `slow_factor` under 1.5) fail with the key named, as other policy errors do; `cplat dispatch status` shows open watchdog needs in a line `watchdog: <kinds and items>`.

What stays.

- **AC-271.9** Given a unit that starts, lands or ends well, when a cycle runs, then no notification is sent for it, as before; every notice of spec 167 keeps its text and channels (guard).

## Non-goals

- Restarting, killing or rescheduling units automatically; the watchdog only reports.
- A watchdog outside the dispatcher process (a dead loop is out of scope here; `cplat platform doctor` and the system's alerts cover the host).
- New notification channels.
- Changing how many slots run (spec 270).

## Assumptions

- **A1** Default thresholds: `remind_after` 2 h, `idle_after` 30 min, `slow_factor` 2, fallback 5 h, at most 3 reminders per need (affects AC-271.1, AC-271.2, AC-271.4) (decided by the person 2026-12-22).
- **A2** The slow baseline is the median of the last 10 finished units of the same kind (`ship`/`fix`) and mode in this repo, read from the dispatcher's own state, so it needs no run store (other option: from `cplat platform runs`; affects AC-271.4).
- **A3** Reminders go to GitHub as well for a `platform` repo, because desktop alone reached nobody overnight (other option: same channels as the first notice; affects AC-271.6) (decided by the person 2026-12-22).
- **A4** Quiet hours delay reminders and `idle`/`slow` notices to the end of the quiet window, never drop them (affects AC-271.1, AC-271.2, AC-271.4).
- **A5** The watchdog runs as part of each dispatcher cycle; no new process (affects all).
- Decided by the user (2026-12-26, stop of spec-271.1): red-tests unit: the tester subagent had Bash denied (even ls), so no acceptance tests could be written or verified red; needs Bash allowed for the tester agent in this worktree Answer: "Start the red-tests unit again. The tester agent may use the Bash commands of the run's allowlist; if one is denied, use the exact allowed form (cplat quiet test-fast -- <files>, git status, ls) and write the tests with the Write tool. Stop again only when an allowed command is refused, and quote that command and the refusal."

## Notes for the architect

- `dispatch_notify.notify_pass` sends a need once (`No event is notified twice`); reminders need a per-need count and last-notified time in the dispatcher state.
- New need kinds `idle` and `slow` join `KINDS` in `dispatch_notify.py` and `EVENTS` in `notify_config.py` (with `reminder`); `SYSTEM_KINDS` gets `idle` and `slow`, because a system's console cannot see the dispatcher's slots.
- The idle check reads the same schedule snapshot as `dispatch status` (spec 193), so its reasons match what the person sees.

## Open questions

None.

## Changelog

- 2026-12-22 created
- 2026-12-22 priority P1 proposed: P1: normal bug or feature
- 2026-12-22 approved
- 2026-12-24 building
- 2026-12-26 answer to the stop of spec-271.1 approved by the user: "Start the red-tests unit again. The tester agent may use the Bash commands of the run's allowlist; if one is denied, use the exact allowed form (cplat quiet test-fast -- <files>, git status, ls) and write the tests with the Write tool. Stop again only when an allowed command is refused, and quote that command and the refusal."
- 2026-12-29 done
- 2026-12-29 back to building: re-plan after a land conflict (spec 266)
- 2026-12-29 done
