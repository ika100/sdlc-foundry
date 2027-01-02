---
spec_id: 287-failed-benchmark-and-journey-runs-get-a
title: Failed benchmark and journey runs get a transcript review
status: done
priority: P1
shape: platform
docs: needed
---

# 287 — Failed benchmark and journey runs get a transcript review

## Problem

When a benchmark run, a journey or an unattended run fails, nobody reads why. The run store (spec 087) records the outcome, phases and escalation reason. The transcript reader (spec 099) keeps only token counts, model, role, timestamp and cwd, never message content. The weekly retro (spec 090) works only from those records. So the same failure can come back week after week and nobody names it, and a prompt change that breaks agent behaviour shows up only as a lower done rate. Anthropic's eval guidance says to read transcripts and to cluster failures by cause. Spec 286 now grades benchmark runs with hidden tests, which turns every wrong result into a failed run that needs an explanation. Reading only the failed runs keeps the cost bounded.

## Stories

- As the platform maintainer, I want every failed benchmark, journey or escalated unattended run to get one named failure cause with a pointer to where in the transcript it shows, so that I do not have to read a two-hour transcript to learn why a run failed.
- As the platform maintainer, I want the weekly retro to count failure causes per week next to the week before, so that a cause that keeps coming back becomes a proposed spec instead of a memory.
- As the platform maintainer, I want transcript content and the reviewer's findings to stay in the private run store and be redacted, so that the public retro issue never leaks secrets or private code.

## Acceptance criteria

The cause classes. A review names exactly one of: `platform-defect` (a platform command, template or script misbehaved), `agent-behaviour` (an agent ignored or misread its instructions, looped, or stopped early), `wrong-result` (the run finished but its result is wrong: a hidden test, gate or check failed), `spec-gap` (the task, spec or plan was ambiguous or wrong), `environment` (machine, cluster, credentials or a missing tool), `external` (GitHub, CI runner or model API errors and limits), `slow` (no fault found, but over the time or cost budget), `unknown`.

- **AC-287.1** Given run records written on this machine, when a run ends, then it is selected for review exactly when it is (a) a benchmark run whose `outcome` is not `done` or whose grade (spec 286) is failed, (b) a `journey` run whose `outcome` is not `done`, or whose wall-clock minutes exceed 90, estimated cost exceeds USD 14 or recorded platform defects exceed 0, or (c) a run with `mode` `headless` and `outcome` `escalated`. A `headless` record whose driven ship run is selected is not selected again. Every other run, including every done run within the journey guard, is never read. At most 20 runs are reviewed per ISO week; a selected run beyond that stays pending and is counted as `not reviewed (weekly limit)`.
- **AC-287.2** Given a selected run, when it ends, then right afterwards a headless reviewer session runs on that run's session transcripts, with the model `haiku` unless `--model` names another one, only read tools on those transcripts, and a limit of 10 minutes. The run's outcome, exit code and output stay as before, except for one closing line naming the cause class, or that the review is pending and why.
- **AC-287.3** Given the reviewer's answer, when it is accepted, then the review holds the `run_id`, the review time, the model, exactly one cause class from the list above, an evidence pointer `<session_id> <step>`, where the session is one of the run's sessions and the step is one of its phase or stage names or `unphased`, and a finding of at most 300 characters. An answer with a class outside the list, a session that is not one of the run's, or no evidence pointer is rejected. The run then stays pending, and the message names what was wrong.
- **AC-287.4** Given an accepted review whose finding or evidence contains a secret (for example `GH_TOKEN=ghp_abc123…` or `Authorization: Bearer …`), when it is stored, then the secret appears as `<redacted>`, exactly as `cplat feedback` redacts it. The review is written only to the private run store (spec 087), next to the run record and linked by `run_id`. The run record itself gains no text. A store that is not configured, public or unreachable buffers the review as AC-087.7, AC-087.9 and AC-087.19 buffer records. A run has at most one counted review; `--again` replaces the earlier one.
- **AC-287.5** Given a selected run whose transcripts are not on this machine or cannot be read, when the review runs, then a review with status `unreviewable` and the reason (for example `transcript not found`) is stored and no reviewer session is started. Given a reviewer session that times out, finds no Claude credential or fails, then no review is stored, the run stays pending, and `cplat platform runs review --pending` later reviews every pending run of this machine, oldest first, within the weekly limit. `cplat platform runs review <run_id>` reviews one run, and refuses a run that was not selected by AC-287.1, naming the rule.
- **AC-287.6** Given reviews in the run store, when the weekly retro (spec 090) builds its report, then it has a section `Failure causes` with the number of reviewed runs per cause class for the covered week and the week before, and the difference, plus the counts of `unreviewable` and `not reviewed` runs. A week without reviews says "no data for this week". The private report in the run store also lists, per class, each run id with its evidence pointer and finding.
- **AC-287.7** Given the posted retro issue in the public platform repo, when it shows the `Failure causes` section, then it holds only the counts per cause class and the run ids per class. It holds no finding, evidence pointer, session id or text from a transcript or review, and it still passes the checks of AC-090.11.
- **AC-287.8** Given a cause class other than `unknown` counted in at least 3 reviewed runs of the covered week, when the retro agent writes its proposals, then it may propose a spec for that class, citing `<class>: <n> runs` from the report as its evidence. That proposal counts toward the limit of 5 in AC-090.7 and follows AC-090.8. Its posted text quotes no finding.

## Non-goals

- Reading the transcripts of successful runs, or of interactive runs that are not benchmarks or journeys.
- Storing transcripts, prompts, tool outputs or code in the run store. Only the review is stored.
- Changing the rule, reference and skill usage counts of #1767, or the pipeline friction figures of #1771. The new section sits next to them.
- Retiring or editing agent prompts, or filing issues, from a review. The retro only proposes.
- Grading benchmark results. That is spec 286, and this spec only reads its failed runs.
- Reviewing runs on a machine other than the one where the transcripts are.

## Assumptions

- **A1** The fixed cause list has the eight classes above (other option: reuse the five escalation causes of spec 087; affects AC-287.3, AC-287.6).
- **A2** The review starts on its own right after a selected run ends, and a `review --pending` command catches up (other option: reviews only on demand; affects AC-287.2, AC-287.5).
- **A3** The default reviewer model is `haiku`, with a 10-minute limit per review (other option: `sonnet`; affects AC-287.2).
- **A4** The reviewer has only read tools on the run's transcripts: no shell, no network, no writes (other option: also read the repo at the run's revision; affects AC-287.2).
- **A5** The evidence pointer is session id plus phase or stage name, and the finding has at most 300 characters (other option: a transcript line number as well; affects AC-287.3).
- **A6** A journey breaches the guard on wall-clock minutes above 90, estimated cost above USD 14 or more than 0 recorded platform defects, as in docs/PERFORMANCE.md (other option: working minutes instead of wall clock; affects AC-287.1).
- **A7** A cause class needs at least 3 runs in the week before a proposal may be based on it (other option: 2 runs in each of two weeks; affects AC-287.8).
- **A8** The public issue lists run ids per class, as AC-090.11 already allows run ids (other option: counts only; affects AC-287.7).
- **A9** At most 20 reviews per ISO week, each at most 10 minutes on `haiku`; selected runs beyond the cap stay pending (decided by you 2026-12-27; affects AC-287.1, AC-287.2).
- Decided by the user (2027-01-01, stop of spec-287.1): Should the 300-char cut test use readable text (test change via build-test-approval) instead of "x"*500? Answer: "Yes, use normal words as the sample text. The change is approved, committed and recorded."
- Decided by the user (2027-01-01, stop of spec-287.1): Or should findings be exempt from the long-string redaction rule? Answer: "No, the secret filter stays as it is: redaction first, then the cut to 300 characters."

## Notes for the architect

- A journey's platform defects may come from its extra rounds with cause `platform` or its filed platform issues. Pick the one the journey record already carries.
- The retro runs on the store's self-hosted runner, where the transcripts are not. This is why the review runs on the machine of the run and the retro reads only stored reviews.

## Open questions


## Changelog

- 2026-12-27 created
- 2026-12-27 priority P1 proposed: P1: normal bug or feature
- 2026-12-27 open question answered: weekly cap of 20 reviews (10 min each on haiku), now A9
- 2026-12-28 approved
- 2027-01-01 building
- 2027-01-01 answer to the stop of spec-287.1 approved by the user: "Yes, use normal words as the sample text. The change is approved, committed and recorded."
- 2027-01-01 answer to the stop of spec-287.1 approved by the user: "No, the secret filter stays as it is: redaction first, then the cut to 300 characters."
- 2027-01-01 done
