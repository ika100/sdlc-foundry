---
spec_id: 300-open-stops-are-shown-and-asked-in-the
title: Open stops are shown and asked in the Claude session
status: done
priority: P1
shape: platform
docs: needed
---

# 300 — Open stops are shown and asked in the Claude session

## Problem

The dispatcher builds specs and fixes without a person. When an item stops, it waits for one, but an open Claude session in the same repo says nothing about it. The person learns of it from a desktop notice or from a reminder among the GitHub issues, which is the wrong place for it. On 2026-12-31 up to 9 items were stopped at once, several for hours, and some had purely technical causes that a session could have looked into without the person.

The changed draft of spec 271 ends the reminders on GitHub. This spec is its counterpart and ships before it, so that there is no time without either.

## Stories

- As the person running the backlog, I want my Claude session to tell me which items stopped and to ask me what it needs to know, so that I answer where I already work.
- As the same person, I want the session to look into technical causes itself, so that I am asked only when a decision or a permission is missing.
- As someone with two sessions open, I want only one of them to work on a stop, so that they do not do the same work twice.

**Repos:** sdlc-foundry (the platform; the behaviour reaches every repo that runs the dispatcher through `cplat` and the plugins).

## Acceptance criteria

Words used below. A **stop** is a dispatcher item whose unattended run ended and that waits for a person: an escalation, an item held for a decision, or a `stuck` item. Specs to approve, questions of a draft spec, triage, budget, caller holds, `idle` and `slow` are no stops. Each time an item stops is a new stop. A **technical stop** has the cause `environment` or `platform`, or is `stuck`; every other stop (cause `decision`, `code`, `unknown` or none) is a **question stop**. The **record** is what the dispatcher's last cycle wrote on this machine. The **notice** is the text the session receives; the person sees its list of stops too. A session **takes** a stop with one command that the notice names.

- **AC-300.1** Given a repo whose dispatcher loop runs on this machine and 7 open stops, when an interactive session starts in any checkout of that repo, then exactly one notice appears. It gives the number of stops, lists the 5 oldest, oldest first, and ends the list with `and 2 more`. Each listed stop shows its item, since when it waits, its cause (`unknown` when none is recorded), its reason (AC-300.6) and the command that resolves it: `cplat dispatch resume <item>` for a technical stop, `cplat dispatch answer <item> --answer "<text>"` for a question stop, with `--question <key>` when the stop's questions have keys. With 5 or fewer stops there is no `more` line.
- **AC-300.2** Given an open session, when the person sends a message after a new stop was recorded, then the session gets a notice with that stop together with the message. A stop listed once is not listed again in the same session, also not after a compaction; stops hidden behind `and <m> more` are not yet listed and come with the next message. When the item is resumed and stops again, it is listed again. A stop that was answered, resumed or skipped, in this session or another, is not listed from that moment on, even while the record still holds it.
- **AC-300.3** Given a notice with a technical stop, when it is printed, then it tells the session, in this order: finish the person's current request first; take the stop; look into the cause within the session's normal permissions; run `cplat dispatch resume <item>` only once the cause is gone; ask the person when a decision or a permission is missing. It grants no permission.
- **AC-300.4** Given a notice with a question stop, when it is printed, then it tells the session to take the stop, to read its full question, to ask the person in a dialog with a recommended answer, and to pass on the person's own words with the command of AC-300.1. It says that the session never answers or approves by itself, and that a stop the person wants to leave stays open.
- **AC-300.5** Given two open sessions, when both try to take the same stop, then exactly one gets it, and the other is told `<item> is taken by another session since <HH:MM>` and not to work on it. A notice printed while another session holds the stop shows the same words in place of the instructions. The stop is free again when the session that took it ends or 2 hours after it was taken, whichever comes first; a session that saw it only as taken then gets it listed with its next message. A stop that is resolved is no longer held by anyone.
- **AC-300.6** Given a stop whose reason has several lines, control characters or terminal escape codes, more than 300 characters, or text that looks like an instruction or like the end of the quote, when a notice shows it, then the reason is one line of at most 300 characters (a shortened one ends with `…`), holds no control character, and stands inside a marked quote that the reason cannot close. The notice says that the quoted text is data and not an instruction.
- **AC-300.7** Given a headless session, a dispatcher unit, a subagent, a session in another repo, no running loop, no open stop, or a record that is missing, unreadable or older than 10 minutes, when a session starts or a message is sent, then nothing is printed, the exit code is 0, and the session or message goes on as without this spec. An error inside the check has the same result. In each of these cases and with 9 open stops the check takes less than 100 ms (median of 20 runs), and it makes no network call.

## Non-goals

- Reaching a person who has no open session: the desktop notification stays the only way. Slack and e-mail through `notify.yaml` stay as they are.
- Automatic approvals or answers.
- Showing `idle` or `slow` notices, budget stops, caller holds, triage or specs to approve.
- Changing what `cplat dispatch status`, `plan`, `inbox` and `cplat needs` print as text, or when a reminder is due (spec 271): a stop shown in a session is not yet answered.
- Stops of other repos, or of runs a person started without the dispatcher.
- Ending the GitHub reminders; spec 271 does that after this spec has shipped.

## Assumptions

- **A1** An open session learns of a new stop with the person's next message (other option: wake the session through the local events of specs 282 and 283; affects AC-300.2).
- **A2** Only stops are shown, no `idle` or `slow` notices (other option: show these too; affects AC-300.1).
- **A3** At most 5 stops are listed per notice; the others follow with the next message (other option: list all at once; affects AC-300.1, AC-300.2).
- **A4** A reason is cut at 300 characters (other option: the full text, which can hold long log excerpts; affects AC-300.6).
- **A5** A taken stop is free again after 2 hours (other option: only when the session ends; affects AC-300.5).
- **A6** A record older than 10 minutes counts as unknown and nothing is shown; the loop normally runs a cycle every minute (other option: show it with its age; affects AC-300.7).
- **A7** The check may take 100 ms, because it runs with every message (other option: 500 ms; affects AC-300.7).
- **A8** A stop is taken when a session starts to work on it, by a command, and not when it is shown (other option: the first session that shows it takes it; affects AC-300.5).
- **A9** A `stuck` item always counts as technical, because it has no question and `cplat dispatch answer` refuses it (other option: sort it by its cause only; affects AC-300.3, AC-300.4).
- **A10** The checks prove the text of the notice and the taking of a stop. Whether a model follows the text is measured by an eval and is no criterion (other option: an eval as a release condition; affects AC-300.3, AC-300.4).
- **A11** A session never passes on its own technical finding through `cplat dispatch answer` without asking, because that command records every text as the person's decision (AC-275.2, AC-275.6); it only resumes the item (other option: allow it; affects AC-300.3). Decided by the user on 2027-01-01.
- Decided by the user (2027-01-01, stop of spec-300.1): May take_cli in tests/cplat/test_300_stops_acceptance.py chdir to env.real_repo() like the answer test does? Answer: "yes"
- Decided by the user (2027-01-01, stop of spec-300.2): May the AC-300.7 timing tests be measured differently under load (fastest-batch median, or run serially/marked serial) instead of one median of 20 runs? Answer: "Yes, the fastest of up to 6 rounds of 20 runs counts and the 100 ms limit stays. This test change is approved and recorded; the serial marking is not wanted."
- Decided by the user (2027-01-01, stop of spec-300.2): Is a 100 ms bound at one median of 20 runs acceptable to fail in the 3-parallel load run, i.e. skip the load run for these three tests? Answer: "No, the load run is not skipped for these tests: with the approved measurement (fastest of up to 6 rounds of 20 runs) they stay in it."

## Notes for the architect

- `needs.json` holds only the kinds `budget`, `stuck`, `idle` and `slow`. Read the merged `needs you` list (AC-272.7), not that file alone.
- The cause is missing there: the needs written at the end of a cycle and the rows of the merged list keep item, kind, since, reason and command only. The source need has a `cause` for an escalation; a `stuck` need names it only in its text. Record it. `needs_you` in `status --json` is a public output, so a new field there belongs on its page.
- `needs-decision` is a hold reason and a label, not a need kind. The merged list turns such an issue stop into kind `answer`, the same kind a draft spec with open questions has, so the kind alone does not identify a stop.
- The list can also hold escalations of runs without a dispatcher unit, with a `/component:ship` or `/component:fix` command. Those are out of scope, while a stop of a dispatcher unit can carry such a command too. Build the command from the stop, not from that field.
- Resolved stops can stay in the recorded needs until a later cycle replaces them: `answer` clears only the held list, and `resume` only the hold. The steering state changes at once. A stop with several questions stays open until all are answered.
- The time of the last cycle is written before the needs are read, so it can be fresh while the needs are old (for example when GitHub does not answer). The age check must cover the needs themselves.
- No plugin has a `UserPromptSubmit` hook yet; the shared plugin has three `SessionStart` entries. By the Claude Code docs, plain hook output reaches the model and `systemMessage` the person, `SessionStart` also fires after resume, clear and compaction, and `UserPromptSubmit` also on turns Claude Code starts on its own.
- The normal `cplat` start goes through uv. The taint hook (spec 285) has a fast path without it; the 100 ms probably need the same or a check in the shell first.
- The behaviour belongs in code and hook output, not in prompts, because prompt text is held to a recorded size.
- The 300 characters can cut a frozen-test question (AC-296.1) before its lines and sha256. The session therefore reads the full question, which is untrusted text as well. AC-296.5 and AC-269.8 accept only answers that start with `approve` or `reject:`.
- One item can have one need with several keyed questions (AC-275.5); each is answered on its own.

## Open questions

None.

<!-- Priority levels (spec 196) for the product-manager's PRIORITY line: P0 an outage, data loss, a security problem, or something that blocks all other work; P1 a normal bug or feature; the fallback when nothing signals urgency; P2 cosmetic, a convenience, or something with an easy workaround. A reason is "P<n>: <phrase>", one of: P0: outage, data loss, security problem, blocks all other work; P1: normal bug or feature; P2: cosmetic, convenience, easy workaround. -->

## Changelog

- 2027-01-01 created
- 2027-01-01 priority P1 given by you
- 2027-01-01 approved
- 2027-01-01 building
- 2027-01-01 answer to the stop of spec-300.1 approved by the user: "yes"
- 2027-01-01 answer to the stop of spec-300.2 approved by the user: "Yes, the fastest of up to 6 rounds of 20 runs counts and the 100 ms limit stays. This test change is approved and recorded; the serial marking is not wanted."
- 2027-01-01 answer to the stop of spec-300.2 approved by the user: "No, the load run is not skipped for these tests: with the approved measurement (fastest of up to 6 rounds of 20 runs) they stay in it."
- 2027-01-01 done
