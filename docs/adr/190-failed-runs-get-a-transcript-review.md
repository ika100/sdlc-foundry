# ADR-190: Failed runs get a transcript review

**Status:** Proposed (2027-01-01)

## Context

The run store (spec 087, ADR-032) records outcomes, phases and escalation reasons. The transcript reader (spec 099, ADR-035) keeps only token counts and never message content. The weekly retro (spec 090, ADR-039) works from those records alone, so nobody names why a benchmark, journey or unattended run failed. A cause that keeps coming back goes unseen. Spec 286 grades benchmark runs with hidden tests, so every wrong result is now a failed run. Anthropic's eval guidance says to read the transcripts of failed runs and to group the failures by cause. Three limits apply. The transcripts exist only on the machine of the run. The retro runs on the store's self-hosted runner. The retro issue is public.

## Decision

A failed benchmark, a journey outside its guard and an escalated headless run get one read-only reviewer session on the run's own machine. The review is a redacted follow-up in the private run store. The public retro shows only counts and run ids per cause class.

- **Selection** is a pure function of the finished record (`runs_review.select`). Both `runs.finish` (to queue the run on this machine) and the retro (to count runs that were not reviewed) use it.
- **The reviewer** is one `claude -p` process: `haiku` by default, `--tools Read,Grep,Glob`, `--permission-mode dontAsk`, 10 minutes. Its working folder is a temporary copy of the run's session transcripts, and nothing else. It answers one JSON object: a class from a fixed list of eight, `<session_id> <step>` and a finding. `cplat` checks the answer, redacts it with `feedback.redact` and cuts the finding to 300 characters.
- **Storage** is a run-store follow-up of kind `review` (signature `review`). It sits in the run record's day folder. The buffering, the private-store check and the flush of spec 087 apply unchanged. A new review of the same run overwrites the file, so each run has at most one counted review. The run record itself never changes.
- **Timing:** `cplat headless`, `cplat platform runs benchmark` and `cplat platform runs journey end` review the selected runs of their own run tree right after the run ends, and add one closing line to their output. Every other selected run stays pending until `cplat platform runs review --pending`. Each machine starts at most 20 reviewer sessions per ISO week.
- **The retro** reads only stored reviews. The private report lists each finding. The public issue shows counts and run ids per class, and `retro post` refuses a body that holds a finding, an evidence pointer or a session id.

## Consequences

- A failed run gets a named cause without anyone reading its transcript. The retro can propose a spec for a cause that keeps coming back (at least 3 runs in a week).
- Transcript text reaches a model a second time, and only on the machine that already holds it. It is never written to the store. Only the redacted finding and the pointer are stored.
- Runs on another machine, runs whose transcripts were pruned, and runs past the weekly limit stay unreviewed. The retro shows them as `unreviewable` or `not reviewed`, so the gap stays visible.
- A failed run ends up to 10 minutes later per review, which delays the dispatcher slot of a headless run by as much. `CPLAT_REVIEW=off` turns the automatic review off. The runs stay pending.
- The cause list is fixed. Adding a class means changing this module, the retro's class order and the reviewer prompt together. A report of an older week may lack a class, and the retro shows such a class as 0.
- Later readers of follow-ups must skip `review` lines wherever they fold follow-ups into per-run counts (as `runs_report.aggregate` does for filings).
