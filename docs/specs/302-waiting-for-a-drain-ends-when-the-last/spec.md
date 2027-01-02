---
spec_id: 302-waiting-for-a-drain-ends-when-the-last
title: Waiting for a drain ends when the last unit has ended
status: done
priority: P1
shape: platform
tracks: [1762]
docs: needed
---

# 302 — Waiting for a drain ends when the last unit has ended

## Problem

Releases and journeys start with `cplat dispatch pause --drain`: running units finish and nothing new starts. The command returns at once, and no command waits for the end of the drain. The dispatcher process stays alive, so waiting for it to exit never ends, and `cplat dispatch wait` runs into its time limit because the queue stays full on purpose. On 2026-12-27 a release went on 1 h 40 min after the last unit had merged, and only because a person asked (#1762).

Spec 282 has since added one `drained` event per drain. A session that starts to follow the events after the drain has ended still misses it, no person is told, and `cplat dispatch status` shows only `[drain]`.

## Stories

- As a session that prepares a release, I want one command that drains and returns when the last unit has ended, so that I go on at once and know how each unit ended.
- As the person who drained the dispatcher, I want a notice and a status line that say the drain is over, so that I do not have to look again and again.

## Acceptance criteria

Words used below. A **drain** begins with `cplat dispatch pause --drain` and is **lifted** by `resume`, `build` or a plain `pause`. It is **over** from the moment spec 282 records for its `drained` event (AC-282.8): no local unit and no remote slot of the repo builds or lands any more. The **ended units** are the local and remote units that ended since the drain began, one line each: `  <unit> <item> <how>`, where `<how>` is `shipped` (outcome `done`), `escalated: <reason>` or `failed: <reason>` (every other outcome). Times are local, `HH:MM`, with the date in front when it is not today.

- **AC-302.1** Given running units, when `cplat dispatch pause --drain --wait` runs, then it drains as without `--wait`, returns within 30 seconds after the drain is over, prints `DRAINED: since <time>` and the ended units, and exits 0, also when a unit escalated or failed. An escalation or a red check does not end this wait earlier and stays unseen for `cplat dispatch wait`. Given a drain that is already over, or no running unit, then it returns at once with the same output and exit code, whether or not a dispatcher process runs. Under `cplat headless` the command is a wait of AC-202.3.
- **AC-302.2** Given a drain that is not over after `--timeout <s>` seconds (default 540, 1 to 7200), when the time is up, then the command prints `TIMEOUT: <n> unit(s) running after <s>s`, the running units and the ended units, and exits 2. The drain goes on, and the same command waits again for the same drain; its ended units still count from the drain's beginning.
- **AC-302.3** Given a wait of AC-302.1, when no dispatcher process has run for 60 seconds and the drain is not over, then it prints `GONE: no dispatcher process runs (cplat dispatch start)`, the units still open and the ended units, and exits 3. When the drain is lifted before it is over, then it prints `LIFTED: the drain was lifted before it was over` and the ended units, and exits 1. Given `--wait` without `--drain`, `--timeout` without `--wait`, or a timeout out of range, then it exits 1, names the allowed use and changes nothing, so no drain begins.
- **AC-302.4** Given a drain and a queue that is not empty, when `cplat dispatch wait` runs and the drain is or becomes over, then it exits 0 within 30 seconds with a first line that starts with `IDLE:` and contains `drained since <time>`, followed by the ended units. During a drain it also exits 3 as in AC-302.3 when the dispatcher process is gone. An escalation or a red check it has not shown yet still ends it first with exit 1, and when the drain is lifted it goes on as a normal wait. This extends AC-202.7: queued items do not keep the wait running once a drain is over. Without a drain nothing about `cplat dispatch wait` changes.
- **AC-302.5** Given a drain that is over, when `cplat dispatch status` runs, then its first line ends with `  [drain]  drained since <time>`; while units still run, and after a plain `pause`, the line is as before. `status --json` adds `drained_since` (UTC time, or null when no drain is over), and the page of public JSON outputs lists it. This extends AC-272.1 and AC-272.9.
- **AC-302.6** Given a drain that is over and a running dispatcher, when its next cycle runs, then one notice `drained: <owner/name>: no unit runs since <time> (<a> shipped, <b> escalated, <c> failed)` is sent, and never a second one for the same drain, also after a restart of the dispatcher. By default it goes to the desktop only; `notify.yaml` can set `drained` for every channel like the other events. In quiet hours it is delayed to the end of the window, and it is dropped when the drain is lifted before it was sent.

## Non-goals

- A second rule for when a drain is over, or a change of the `drained` event of spec 282.
- Changing what a drain does: it still stops no unit and starts none.
- Draining or resuming by itself as part of a release.
- A notice for each unit that ends well (AC-271.9 stays), and a notice when the queue runs empty without a drain.
- Noticing units that end while no dispatcher process runs; the wait ends with exit 3 instead.

## Assumptions

- **A1** Exit codes: 0 over, 1 lifted or wrong use, 2 time limit, 3 dispatcher gone; 2 stays the time limit as in the other waits (other option: new numbers from 4 upwards; affects AC-302.1 to AC-302.4).
- **A2** The time limit is 540 seconds by default and 7200 at most, like `cplat events --follow`; a longer drain is waited for by running the command again (other option: no limit; affects AC-302.2).
- **A3** `pause --drain --wait` does not stop for an escalation, because the caller waits for the end of all units; `cplat dispatch wait` still does, because its caller wants to act on it (other option: both stop at the first escalation; affects AC-302.1, AC-302.4).
- **A4** Exit 0 says only that no unit runs; whether an escalated or failed unit matters is read from the printed lines (other option: an own exit code when a unit did not ship; affects AC-302.1).
- **A5** A drain that was already over returns at once with its units, as long as it is not lifted (other option: refuse with a hint; affects AC-302.1).
- **A6** The dispatcher counts as gone after 60 seconds, so that its own restart does not end the wait (other option: at once; affects AC-302.3, AC-302.4).
- **A7** `cplat dispatch wait` keeps `IDLE:` as the start of its first line at the end of a drain, so scripts that read it go on working (other option: `DRAINED:` there too; affects AC-302.4).
- **A8** The notice goes to the desktop only by default, because a GitHub issue for it would be noise; it is also sent when nothing ran as the drain began, so there is one per drain (other option: GitHub too, or none for an empty drain; affects AC-302.6).

## Notes for the architect

- The drain record of spec 282 already holds the beginning and the end of a drain; the wait, the status line and the notice read it. The wait also settles a drain as `status` and `plan` do, so it needs no running loop when nothing is open.
- The notice comes from the drain record, not from the event: events notify no person (spec 282, A1).
- ADR-115: `dispatch pause` is a wait command only together with `--wait`.
- The dispatch guide tells readers to wait for a drain with `cplat events --follow --kind drained --once`; it should name the new command instead and say why the follow can miss a drain that is over.
- Tests of spec 282 expect `IDLE:` from `cplat dispatch wait` after a drain with an empty queue; A7 keeps them valid.
- Spec 283 adds events for pause and resume and changes other status fields; neither needs the other first.

## Open questions

None.

<!-- Priority levels (spec 196) for the product-manager's PRIORITY line: P0 an outage, data loss, a security problem, or something that blocks all other work; P1 a normal bug or feature; the fallback when nothing signals urgency; P2 cosmetic, a convenience, or something with an easy workaround. A reason is "P<n>: <phrase>", one of: P0: outage, data loss, security problem, blocks all other work; P1: normal bug or feature; P2: cosmetic, convenience, easy workaround. -->

## Changelog

- 2027-01-01 created
- 2027-01-01 priority P1 given by you
- 2027-01-01 approved
- 2027-01-02 building
- 2027-01-02 done
- 2027-01-02 correction C1 approved by the user: tests/cplat/test_302_drain_wait.py (sha256 c89fff8f89cef97a18c9996eab2002b082068f5e4e4d64b4646e88bd7cfb59f7)
