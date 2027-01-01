---
spec_id: 296-apply-a-recorded-approval-for-a-frozen
title: Apply a recorded approval for a frozen test change
status: done
priority: P1
shape: platform
tracks: [1811]
docs: needed
---

# 296 — Apply a recorded approval for a frozen test change

## Problem

In the weekly retro 2026-W52 (#1811, proposal 2) refused changes to frozen acceptance tests halted unattended runs even when the rest of the task was finished: 11 stops over 5 findings. In several the test itself or its support code (a helper or fixture file of the frozen tests) really needed the change, and only a person could approve it. Spec 275 lets a person's answer settle two kinds of refusal only (changed assertion lines and an unrecorded one-to-one retag). Every other kind (a new or deleted file, a removed or renamed test, an added skip, fewer assertions, an id change that is not a one-to-one retag) still tells the person to run `cplat spec test-diff --approve` in their own session, inside the run's own checkout, because that approval is kept per checkout and per red commit. An `approve` given through `cplat dispatch answer` is recorded but never applied: the run resumes, makes the same change, is refused again and stops again. The question also does not say which lines change, so the person cannot answer it without opening the run's checkout.

## Stories

As the person who owns a spec, I want a frozen-test change that only I can approve asked once, with the file, the changed lines and the reason named, so that I can decide from the question alone.

As someone shipping unattended, I want my recorded `approve` of exactly that change applied by the run that meets it, in any unit or later run of the spec, so that a run does not stop again on a question I have answered.

As the person who owns a spec, I want a coder that thinks a frozen test is wrong to leave it unchanged and name the file, the lines and the reason, so that no frozen test changes without my decision.

As the platform maintainer reading the retro, I want approvals applied from a recorded answer counted, so that the retro shows whether the repeated stops are gone.

**Repos:** sdlc-foundry (the platform; the behaviour reaches every component repo through `cplat`, the build and ship commands, the run store and the dispatcher).

## Acceptance criteria

In all criteria, a *person-only refusal* is a refusal of `cplat spec test-diff --defer` that neither AC-239.2 nor AC-275.2 lets an answer settle: `new or deleted file`, `test removed or renamed`, `adds a skip`, `fewer assertions`, or `criterion ids changed` for an id change that is not a one-to-one retag. A *frozen file* is a frozen acceptance test file or a support file of the frozen tests (a file of the red-tests commit, or one added next to it, that defines no test).

Asking once, with the file and lines named.

- **AC-296.1** Given an unattended session and a frozen file whose change `--defer` refuses with a person-only refusal, when the command prints the refusal, then its escalate line asks exactly one question for the file, in the form `Approve this change of <file>, lines <ranges> (<refusal reason>; <reason>; <diff summary>; sha256 <first 12 hex of the proposed content>)? (suggested: approve)`, where `<ranges>` are the 1-based changed line ranges of the proposed content against the last accepted content (`12-14, 40`; a pure deletion as `after <n>`; a new file as `1-<last>`; a deleted file as `deleted`), and the proposed content is kept with the run's refusal record even when the file is put back.
- **AC-296.2** Given two or more runs or units of the same spec that are refused on the same frozen file with the same proposed content sha256, when `cplat needs` runs (also `--json`), then the spec's frozen-test need (AC-275.5) holds one question for that file with the text of AC-296.1, its `sha256` and its line ranges (`--json`: keys `sha256` and `lines`), and no second question is added.

Applying the recorded approval.

- **AC-296.3** Given that question answered by the person from their own session with `cplat dispatch answer <item> --question <file> --answer 'approve…'`, and the answer recorded with the file, the line ranges and the content sha256 shown in the question, when any run or unit of the spec later runs `--defer <file>` and the file holds the proposed content with that sha256, or the file holds its last accepted content and the kept proposal of AC-296.1 is written back by the command, then the content is recorded as approved by the user with the reason `answer of <date>: <answer text>`, the command prints `<file>: approved by the user (recorded answer of <date>, lines <ranges>)` and exits 0, no escalation follows, a later `cplat spec test-diff` passes the file while it keeps that content, and the run's PR lists it with the user's approved test changes.
- **AC-296.4** Given a recorded `approve` for a file and sha256, when a run meets that file with any other content, then the approval is not applied: the change is judged by the rules of spec 239 and spec 275 as today, and a person-only refusal asks a new question for the new sha256 by AC-296.1.
- **AC-296.5** Given that question, when the person answers `reject: <reason>`, then the file stays at its last accepted content, the reason is handed to the run's next coder for that task, the question is closed, and a later `--defer` of the same content exits 1 with `<file>: rejected by the person on <date>: <reason>` without adding a question; an answer that starts with neither `approve` nor `reject:` leaves the question open and exits 1 with `answer 'approve' or 'reject: <reason>'`.
- **AC-296.6** Given a question of AC-296.1, when an answer comes from an unattended session (`cplat dispatch answer` with an unattended session's environment, a resume answer of the shipping session, or a system ship coordinator's answer), then it is not applied to a person-only refusal: `cplat dispatch answer` exits 1 with `only the person approves a frozen-test change` and records nothing, and a resume answer leaves the refusal as it is.

The coder and the count.

- **AC-296.7** Given a coder whose task fails a frozen acceptance test that it judges wrong, when it ends the task, then the frozen file is unchanged in its commits and its report holds one line per file `frozen test: <file>:<ranges>: <reason>`, and an escalation of that task names the same file, ranges and reason in its question.
- **AC-296.8** Given runs over a report window, when `cplat platform runs report` runs, then it prints `frozen-test approvals applied from recorded answers: <n> (asked <q>, rejected <r>)` (`--json`: key `frozen_test_recorded_approvals` with `applied`, `asked`, `rejected`), and the weekly retro issue shows the same line for its week.

What stays.

- **AC-296.9** Given an unattended session, when `cplat spec test-diff --approve <file>` runs, then it is still refused with exit 1 and nothing is recorded; refusals that an answer settles by AC-239.2 and AC-275.2 keep their free-text answers; and the deferred approvals of spec 239 and the corrections of spec 269 keep their behaviour. (guard)

## Non-goals

- A run approving on its own: every approval here is the person's own `approve`, bound to one file and one content.
- Changing the rules of spec 239 (`assertions kept`, `answer`), spec 275 (recorded retags, the one need per spec) or spec 269 (reviewed corrections, the one approval before the merge).
- Applying an approval to a content the person did not see, even a small change of it.
- Letting the coder correct a frozen test; spec 269's review and tester stay the way to a correction.
- Synchronising the person's approvals between machines beyond what spec 275 already carries (the answer ledger and its environment variable for remote runners).

## Assumptions

- **A1** An approval is bound to the file and the sha256 of the proposed content shown in the question, not to the file alone, because person-only refusals can make a test check less (other option: bound to the file, any later content; affects AC-296.3, AC-296.4).
- **A2** The applied approval is recorded as approved by the user (as `--approve` records it), not as a pending deferred approval, because the person saw the exact change before it was made (other option: a deferred approval with `rule: person` to confirm later; affects AC-296.3).
- **A3** For person-only refusals the answer must start with `approve` or `reject:`, as spec 269's corrections do, instead of spec 275's free-text judgement (other option: the affirmative judgement of #1408; affects AC-296.5).
- **A4** Line ranges are those of the proposed content, a pure deletion named by the line it follows (other option: ranges of the last accepted content; affects AC-296.1, AC-296.7).
- **A5** The proposed content is kept with the refusal record, so the run that applies the approval writes it back instead of having the coder repeat the change (other option: the run must make the same content again; affects AC-296.1, AC-296.3).
- **A6** A rejected content is not asked again; the rejection reason goes to the coder once, and a later different content is a new question (other option: ask again on every refusal; affects AC-296.5).
- **A7** AC-296.3 adds a person's rule next to `--approve`; it narrows neither AC-239.3's refusal reasons nor AC-275.8, which restrict the unattended rules, so neither is struck; a Changelog line in specs 239 and 275 names AC-296.3 (other option: supersede AC-275.8 with a restated guard; affects AC-296.3, AC-296.9).
- **A8** The person's `approve` through `cplat dispatch answer` may approve every person-only refusal, which today only `--approve` in the person's own session can; it counts only when it comes from the person's own session and names the file, lines and content sha256 shown in the question, and an unattended session's answer never counts (other option: only `--approve` in the person's own session; affects AC-296.3, AC-296.6) (decided by the user 2026-12-31).
- Decided by the user (2027-01-01, stop of spec-296.1): Which frozen test changes: line 72 counts '--question' only in the escalate line, or the fix tail drops '--question' from the dispatch answer hint? Answer: "The user approved the test fix: test_296_defer.py counts the question asked (--question with quoted text), not the option named in the hint; it is committed and recorded with test-diff --approve, and the 32 tests of the file pass. Finish t2, shorten the paragraph in docs/unattended-delivery.md that fails quality without dropping a fact, and go on with the plan."
- Decided by the user (2027-01-01, stop of spec-296.1): May t7's docs/unattended-delivery.md be shortened (remove 'spec 296', split the 39-word sentence, cut to 2500 words)? Answer: "Yes: shorten docs/unattended-delivery.md to its limit of 2,500 words as part of the build, without losing facts."

## Notes for the architect

- `cplat dispatch answer --question <file>` already records the question's sha256 in the answer ledger, but `--defer` matches answers by file name only and `judge` accepts an answer only for changed assertion lines; that is why a recorded `approve` never reached a person-only refusal.
- The escalate hint of a person-only refusal today sends the person to `--approve` in their own session (#1513); AC-296.1 replaces that question text. The test-approval reference's hard rule and the #983 refusal text change wording; both need register entries (spec 168). ADR-152 covers deferred approvals; a person's content-bound approval through the dispatcher is worth an amendment there.
- `--approve` approvals live in the checkout's git directory per red commit, so a dispatcher worktree never sees one recorded in another checkout; the kept proposal needs a store that a resumed or restarted unit and a remote runner reach.
- Keep spec 269's correction approval and this question from asking the same file twice.

## Open questions

None.

<!-- Priority levels (spec 196) for the product-manager's PRIORITY line: P0 an outage, data loss, a security problem, or something that blocks all other work; P1 a normal bug or feature; the fallback when nothing signals urgency; P2 cosmetic, a convenience, or something with an easy workaround. A reason is "P<n>: <phrase>", one of: P0: outage, data loss, security problem, blocks all other work; P1: normal bug or feature; P2: cosmetic, convenience, easy workaround. -->

## Changelog

- 2026-12-31 created
- 2026-12-31 priority P1 proposed: P1: normal bug or feature
- 2026-12-31 open question answered by the user ("Yes, from my session"): AC-296.3 clarified, A8 added
- 2026-12-31 approved
- 2026-12-31 building
- 2027-01-01 answer to the stop of spec-296.1 approved by the user: "The user approved the test fix: test_296_defer.py counts the question asked (--question with quoted text), not the option named in the hint; it is committed and recorded with test-diff --approve, and the 32 tests of the file pass. Finish t2, shorten the paragraph in docs/unattended-delivery.md that fails quality without dropping a fact, and go on with the plan."
- 2027-01-01 answer to the stop of spec-296.1 approved by the user: "Yes: shorten docs/unattended-delivery.md to its limit of 2,500 words as part of the build, without losing facts."
- 2027-01-01 done
- 2027-01-01 back to building: re-plan after a land conflict (spec 266)
- 2027-01-01 done
