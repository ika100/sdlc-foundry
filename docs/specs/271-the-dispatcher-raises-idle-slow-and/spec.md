---
spec_id: 271-the-dispatcher-raises-idle-slow-and
title: The dispatcher raises idle, slow and unanswered needs
status: done
priority: P1
shape: platform
docs: needed
---

# 271 — The dispatcher raises idle, slow and unanswered needs

## Problem

The dispatcher notifies single events once (`escalation`, `stuck`, `budget`, …; spec 167, `dispatch_notify.py`), but nothing watches whether it delivers. For a `platform` repo an escalation goes to the desktop only (`PLATFORM_ESCALATION`), so a stop at night reaches nobody, and it is never notified again. On 2026-12-21/22 the platform repo showed all three gaps:

- **Unanswered:** spec 265 stopped at 04:05 and spec 266 at 08:37. Each got one desktop notice; both waited until about 10:15.
- **Idle:** with approved specs queued, the only running slot stood empty for about 4 hours in total (09:31–11:49, 16:53–17:38, 22:57–23:57), and 1 of 4 slots was used all day. No need was raised.
- **Slow:** a clean ship takes about 2.5 hours. Specs 265 and 266 ran 4 to 4.5 hours before they stopped, and nothing said so.

Since the first version shipped, each reminder is its own GitHub issue, and the next reminder of the same need closes it and opens another. In the night of 2026-12-30 this opened more than ten issues for five or six items, so the list of issues hid what was still waiting. A GitHub issue is the wrong place for a reminder: open items are to be shown and asked in the Claude session, which a separate spec covers, and the GitHub reminders end here (amended 2026-12-31).

## Stories

As the person responsible for the backlog, I want to be told when the dispatcher stops delivering — a stop nobody answered, slots standing empty while work is ready, a unit far slower than usual — so that I can step in within the hour instead of finding out the next day.

As someone who receives the notifications, I want each of these raised once per situation and repeated at a bounded rate, so that the watchdog never floods me.

As someone who works with the repo's issues, I want no reminders among them, so that the list shows only real work.

**Repos:** sdlc-foundry (the platform; the behaviour reaches every repo that runs the dispatcher through `cplat` and the plugins).

## Acceptance criteria

Unanswered stops.

- ~~**AC-271.1**~~ withdrawn 2026-12-31: replaced by AC-271.10 (text and limits unchanged, no GitHub) and AC-271.11 (GitHub reminders end).
- **AC-271.10** Given an `escalation` or `stuck` need that is still open `remind_after` (default 2 h) after it was first notified, when a cycle runs outside quiet hours, then the desktop, and Slack or e-mail where `notify.yaml` sets them to `instant` for `reminder`, show `reminder <k>: <item> waits for you since <time> (<hours> h)`, at most once per `remind_after` and at most 3 times per need; a need answered, resumed or skipped is never reminded; a reminder that falls due in quiet hours goes out in the first cycle after them. (guard)
- **AC-271.11** Given a reminder that is due, when a cycle runs, then nothing is sent to GitHub for it: no issue, comment or assignment, whatever preset or `reminder` value `notify.yaml` has. The first cycle closes the reminder issues the dispatcher opened before this change, also when their need is still open, and touches no other issue; if GitHub refuses, the next cycle tries again. The reminder counts carry on.
- **AC-271.12** Given a `notify.yaml` that sets `events.reminder.github` to `instant`, when it is read, then it stays valid and its other settings apply; `/platform:doctor` shows the warning `events.reminder.github has no effect: reminders no longer go to GitHub`.

Idle slots.

- **AC-271.2** Given at least one item that `dispatch status` lists as ready or `ship-busy`, and fewer units running than the slots allowed for it (`slots`, or `ship_slots` of spec 270 for ship units), when this has lasted `idle_after` (default 30 min) of cycles without a unit starting, then the dispatcher raises an `idle` need with `idle: <k> of <n> slots used for <minutes> min while <m> items wait (<first reasons>)` and notifies it.
- **AC-271.3** Given an open `idle` need, when a unit starts, the queue empties, or the dispatcher is paused by the person, then the need is closed; a hold for a budget stop (`budget` need or the plan usage stop level) is not idle and raises no `idle` need.

Slow units.

- **AC-271.4** Given a running unit whose time in its current run exceeds `slow_factor` (default 2) times the median of the last 10 finished units of the same kind and mode in this repo (or 5 h when fewer than 3 such units exist), when a cycle runs, then the dispatcher raises a `slow` need with `slow: <unit> running <h> h in phase <phase> (usual <median> h); log: <path>` and notifies it once per unit run.
- **AC-271.5** Given a `slow` need, when its unit ends, then the need is closed. The watchdog never stops, restarts or kills a unit.

Channels and limits.

- ~~**AC-271.6**~~ withdrawn 2026-12-31: replaced by AC-271.13 (reminders go to the desktop only by default).
- **AC-271.13** Given no `notify.yaml`, when the watchdog notifies, then `idle` and `slow` go to the desktop and GitHub at once, as before, and reminders to the desktop only, in a `platform` repo too. `idle` and `slow` can be set in `notify.yaml` for every channel like the other events, `reminder` for every channel except GitHub (AC-271.12).
- **AC-271.7** Given a day with watchdog needs, when the daily digest is built, then it has a section Watchdog: per need its kind, item, start, end and duration, and the hours the slots stood idle while work waited.
- **AC-271.8** Given `remind_after`, `idle_after` and `slow_factor` in `.platform/dispatch.yml`, when the policy is read, then out-of-range values (`remind_after` under 30 min, `idle_after` under 10 min, `slow_factor` under 1.5) fail with the key named, as other policy errors do; `cplat dispatch status` shows open watchdog needs in a line `watchdog: <kinds and items>`.

What stays.

- **AC-271.9** Given a unit that starts, lands or ends well, when a cycle runs, then no notification is sent for it, as before; every notice of spec 167 keeps its text and channels (guard).

## Non-goals

- Restarting, killing or rescheduling units automatically; the watchdog only reports.
- A watchdog outside the dispatcher process (a dead loop is out of scope here; `cplat platform doctor` and the system's alerts cover the host).
- New notification channels.
- Changing how many slots run (spec 270).
- Changing first notices: `escalation`, `stuck`, `idle` and `slow` keep their text and channels.
- Showing and asking open items in a Claude session: proposed as its own spec.
- Reaching a person away from the machine: a reminder reaches them on the desktop only. Slack and e-mail stay possible through `notify.yaml` and are not changed.

## Assumptions

- **A1** Default thresholds: `remind_after` 2 h, `idle_after` 30 min, `slow_factor` 2, fallback 5 h, at most 3 reminders per need (affects AC-271.10, AC-271.2, AC-271.4) (decided by the person 2026-12-22).
- **A2** The slow baseline is the median of the last 10 finished units of the same kind (`ship`/`fix`) and mode in this repo, read from the dispatcher's own state, so it needs no run store (other option: from `cplat platform runs`; affects AC-271.4).
- ~~**A3** Reminders go to GitHub as well for a `platform` repo, because desktop alone reached nobody overnight (other option: same channels as the first notice; affects AC-271.6) (decided by the person 2026-12-22).~~ Revised 2026-12-31: no reminder goes to GitHub, AC-271.11 and AC-271.13.
- **A4** Quiet hours delay reminders and `idle`/`slow` notices to the end of the quiet window, never drop them (affects AC-271.10, AC-271.2, AC-271.4).
- **A5** The watchdog runs as part of each dispatcher cycle; no new process (affects all).
- **A6** Old reminder issues are closed at once, because nothing updates them any more (other option: leave each until its need is answered; affects AC-271.11).
- **A7** `reminder.github: instant` stays valid and does nothing, because refusing it would stop every other notification of that file (other option: refuse the file with the key named; affects AC-271.12).
- **A8** Several reminders due in one cycle stay one desktop message each, as before (other option: one collected message; affects AC-271.10).
- Decided by the user (2026-12-26, stop of spec-271.1): red-tests unit: the tester subagent had Bash denied (even ls), so no acceptance tests could be written or verified red; needs Bash allowed for the tester agent in this worktree Answer: "Start the red-tests unit again. The tester agent may use the Bash commands of the run's allowlist; if one is denied, use the exact allowed form (cplat quiet test-fast -- <files>, git status, ls) and write the tests with the Write tool. Stop again only when an allowed command is refused, and quote that command and the refusal."

## Notes for the architect

- `dispatch_notify.notify_pass` sends a need once (`No event is notified twice`); reminders need a per-need count and last-notified time in the dispatcher state.
- New need kinds `idle` and `slow` join `KINDS` in `dispatch_notify.py` and `EVENTS` in `notify_config.py` (with `reminder`); `SYSTEM_KINDS` gets `idle` and `slow`, because a system's console cannot see the dispatcher's slots.
- The idle check reads the same schedule snapshot as `dispatch status` (spec 193), so its reasons match what the person sees.
- Amendment 2026-12-31: today an issue closes only when its reminder id leaves the needs, so the last reminder issue of a need that is still open needs its own closing step (AC-271.11). The per-need counts in the dispatcher state can stay as they are.
- The tests that cite AC-271.1 move to AC-271.10 and those that cite AC-271.6 to AC-271.13; the ones that expect a reminder on GitHub change.
- Issue #1922 (stopped specs are missing from the list, answered ones stay in it) comes first, because reminders and the proposed session spec both read that list.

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
- 2026-12-31 draft: amend: one collected reminder issue instead of one per item
- 2026-12-31 the person rejected the collected issue before approval; amended instead: reminders no longer go to GitHub (AC-271.1 and AC-271.6 withdrawn, AC-271.10 to AC-271.13 and A6 to A8 added, A3 revised)
- 2027-01-01 approved; the old plan is plan.v1.md
- 2027-01-02 building
- 2027-01-02 done
