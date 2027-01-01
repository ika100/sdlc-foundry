---
spec_id: 275-unattended-runs-apply-a-recorded-frozen
title: Unattended runs apply a recorded frozen-test approval
status: done
priority: P1
shape: platform
tracks: [1582]
---

# 275 — Unattended runs apply a recorded frozen-test approval

## Problem

In the weekly retro 2026-W51 (#1582, proposal 3; #1567) unattended runs stopped on frozen acceptance-test changes that the person had already approved in writing. A test whose only change was a criterion-id tag (a retag after a criterion was superseded, zero assertions changed) was refused by `cplat spec test-diff --defer` with `criterion ids changed`, because spec 239 accepts no changed id under any rule, and `--approve` is refused in unattended runs (#983). That one retag produced about 10 escalations, each repeated in 2 runs; the user's answer already written into the spec did not settle the next run. Other tasks of the same spec stopped one by one on tests that contradict the design, so the person answered the same kind of question per unit and per run: decision escalations rose to 134 from 88 in one week.

## Stories

As someone shipping unattended, I want a frozen test whose only change is a retag that an approved spec records, or whose change I already approved in the spec, to be applied by the run as a deferred approval, so that a run does not stop on a question I have answered.

As the person who owns a spec, I want every frozen-test change that only I can approve gathered into one decision for the spec, each file asked once, so that I answer once instead of once per unit and per run.

As the platform maintainer reading the retro, I want repeated stops on the same change counted once, so that the decision count shows real decisions.

**Repos:** sdlc-foundry (the platform; the behaviour reaches every component repo through `cplat`, the build and ship commands, the run store and the dispatcher).

## Acceptance criteria

Applying an approval the spec records.

- **AC-275.1** Given an unattended session and a frozen acceptance test file whose criterion ids differ from its last accepted content, where each removed id maps to exactly one added id at the same places (`AC-a` -> `AC-b`) and a spec on the default branch records each pair (`AC-a` struck as `superseded by AC-b`, or an active `AC-b` ending `(replaces AC-a)`), when `cplat spec test-diff --defer <file> --task <task> --reason '<reason>'` runs, then the pairs are applied to the last accepted content first and the result is judged by the rules of AC-239.1 and AC-239.2; when they accept it, the command prints `<file>: deferred approval recorded (rule: <rule>; retag AC-a -> AC-b recorded in <spec>)`, exits 0, and the run record's `deferred_test_approvals` entry holds `retag` with each pair and the spec that records it.
- **AC-275.2** Given an unattended session and a frozen test change whose only criterion-id differences are a one-to-one retag (as in AC-275.1) that no spec records, when `--defer` runs and the newest recorded answer of the person that names the file agrees (the resume's answer, or a line `answer to the stop of <unit> approved by the user: "<text>"` in the Changelog of the spec being built, where the line is on the default branch or was written by `cplat dispatch answer`; a line that a commit of the run itself added does not count), then the retag is accepted under rule `answer` with the answer text stored, exactly as AC-239.2 accepts changed assertion lines; without such an answer the file is refused with `criterion ids changed: <ids> (no spec or answer records AC-a -> AC-b)`, nothing is recorded and the command exits 1.
- **AC-275.3** Given an unattended session (headless, dispatcher unit, resumed or restarted run) without ship state naming the spec, when `--defer` looks for recorded answers, then it takes the spec from the red-tests commit (`acceptance tests for <spec>`) or else from the branch `feature/<spec>`, so that an answer recorded in that spec's Changelog is found as in AC-275.2 and AC-239.2; with neither, it prints `<file>: no spec found for recorded answers` next to the verdict and judges by AC-239.1 alone.
- **AC-275.4** Given an id change that is not a one-to-one retag (two ids merged into one, an id dropped without a replacement, or an id added without one removed), when `--defer` runs, then it is refused with `criterion ids changed: <ids>` whatever spec or answer exists, nothing is recorded and the command exits 1. (guard)

One decision per spec.

- **AC-275.5** Given two or more escalated runs or units of the same spec in one repo, each stopped on a refused frozen-test change, when `cplat needs` runs (also `--json`), then it shows one `escalation` need for that spec, not one per run, with one question per refused file keyed by the file path (each file once, its newest refusal reason and proposed change), and naming every waiting run or unit; escalations of the spec with any other reason stay separate needs.
- **AC-275.6** Given that spec need with open file questions, when the person answers one with `cplat dispatch answer <item> --question <file> --answer '<text>'`, then the answer is recorded once in the spec's Changelog in the form AC-275.2 reads, every waiting run or unit of the spec whose refused files are all answered is resumed with it, and a run or unit of the spec that later meets the same file applies that answer by AC-275.2 or AC-239.2 without escalating again.
- **AC-275.7** Given a refused frozen-test change whose file and content sha256 equal a question of the spec's open need, when another run or unit escalates on it, then no new question is added and `cplat platform runs report` counts it once: it prints `frozen-test decisions: <n> over <s> specs (repeats folded: <r>)` (`--json`: key `frozen_test_decisions` with `decisions`, `specs`, `repeats_folded`), and these repeats are not counted again in `escalations.decision`.

What stays.

- **AC-275.8** Given an unattended session, when `cplat spec test-diff --approve <file>` runs, then it is still refused with exit 1 and nothing is recorded; a removed or renamed test, an added skip or fewer assertions are refused under every rule including AC-275.1 and AC-275.2; and the corrections of spec 269 (`--correct`, the one approval before the merge) are unchanged. (guard)

## Non-goals

- An unattended run approving on its own: every acceptance here rests on a record the person made (an approved spec on the default branch or the person's own answer).
- Weakening a frozen test: no rule here lets a test check less, drop a criterion id without its recorded replacement, or add a skip.
- Changing spec 269's corrections or its one approval before the merge; this spec groups the escalations that remain.
- Changing the deferred approval's confirm, revert and merge behaviour (AC-239.6 to AC-239.8).
- A new `cplat spec test-diff --follows` flag (#1567): the recorded supersession in the spec is the record.

## Assumptions

- **A1** A retag counts as recorded only when a spec on the default branch records the pair, not the branch being built, so that a run cannot record its own approval by editing a spec (other option: also the spec on the branch; affects AC-275.1).
- **A2** Both spellings of a supersession count: the struck `superseded by AC-b` line and an active `(replaces AC-a)` marker (other option: only the struck line; affects AC-275.1).
- **A3** A recorded retag is applied before the existing rules judge the rest, so a retag plus a helper fix is accepted when the helper fix alone would be (other option: accept tag-only files only; affects AC-275.1).
- **A4** The spec need groups by repo and spec and keys each question by file path, the newest refusal of a file replacing older ones (other option: key by file and content sha256; affects AC-275.5, AC-275.7).
- **A5** A repeat is the same file with the same content sha256; a changed content is a new question (other option: same file only; affects AC-275.7).
- **A6** A run with no spec found for recorded answers still judges by AC-239.1 and says so rather than failing (other option: exit 1; affects AC-275.3).
- **A7** AC-275.1 and AC-275.2 narrow AC-239.3's `criterion ids changed` refusal for a recorded one-to-one retag only; AC-239.3's reasons, order and exit codes stay, so it is narrowed in plain words and not struck, as spec 269 did (other option: supersede AC-239.3 with a restated criterion; affects AC-275.1, AC-275.2, AC-275.4).

## Notes for the architect

- `--defer` today reads recorded answers only from the ship state's spec; the spec 239 judgement checks criterion ids before it looks at an answer, which is why a written approval never reached a retag.
- The refusal hint for `criterion ids changed` tells the run to escalate without a suggested answer (#1513); with AC-275.2 a one-to-one retag becomes answerable and can suggest `yes, apply the retag as a deferred approval`.
- The test-approval reference's hard rule and the #983 refusal text change wording; both need register entries (spec 168). ADR-152 covers deferred approvals; the recorded retag fits there as an amendment.
- Spec 269 (built, #1761) sends reviewed corrections to one approval before the merge; AC-275.5 groups what still escalates (no review verdict, verdict `right`, or before 269 lands). Keep the two from asking the same file twice.

## Open questions

- ~~May a recorded answer in the spec's Changelog count when the run's own commits added that line, as `--defer` accepts today from the branch's HEAD? (suggested: no, count only Changelog lines present on the default branch or written by `cplat dispatch answer`, so that a run cannot forge the person's approval; affects AC-275.2, AC-275.3, AC-275.6)~~ Decided by the user (2026-12-28): no, only lines on the default branch or written by `cplat dispatch answer` count.

<!-- Priority levels (spec 196) for the product-manager's PRIORITY line: P0 an outage, data loss, a security problem, or something that blocks all other work; P1 a normal bug or feature; the fallback when nothing signals urgency; P2 cosmetic, a convenience, or something with an easy workaround. A reason is "P<n>: <phrase>", one of: P0: outage, data loss, security problem, blocks all other work; P1: normal bug or feature; P2: cosmetic, convenience, easy workaround. -->

## Changelog

- 2026-12-24 created
- 2026-12-24 priority P1 proposed: P1: normal bug or feature
- 2026-12-28 open question answered by the user: a line the run itself added does not count as an approval (AC-275.2)
- 2026-12-28 approved
- 2026-12-29 building
- 2026-12-29 done
- 2026-12-31 AC-296.3 adds the person's content-bound approve of a person-only refusal; AC-275.8 and the one need per spec stay
