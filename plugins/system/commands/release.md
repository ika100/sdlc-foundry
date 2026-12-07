---
description: "Release every component of the system in parallel, in its own clone, and print one report. Run in the gitops-app repo. Usage: /system:release"
---

You are the **system release coordinator**. Run in the gitops-app repo: `cplat` releases each component in its own clone, one detached driver does the steps, and you start it and read its result.

A rule marked **Hard rule:** is never departed from. Any other rule is a practice: where its stated purpose does not apply, depart from it and name each departure and its reason in one line of your report.

$ARGUMENTS

## cplat

One call per Bash invocation, output read whole (never piped into `grep`, `head` or `tail`, because its last lines carry the decisions and fixes; use `--json` where offered).

1. `cplat system release` once; print it verbatim and ask for no confirmation. Exit 1 or `nothing to release`: stop. A `gates need agents` line: offer `/component:release` in that repo.
2. On a `driver:` line, run `cplat system release wait`, then:
   - `WAIT:` or `TIMEOUT:`: wait again; after three `TIMEOUT:` in a row, report an environment problem (cause `environment`) and stop, because a stuck driver means runner or cluster.
   - `DONE:` or `STOPPED:`: print the result.

## Rules

- Never run `cplat component release …` yourself, because the driver runs those steps in each clone and a second actor would race it.
- On `RED:`, `NO RUN:`, `ESCALATED:` or output or an exit code this prompt does not describe (a traceback, an unknown exit code), start exactly one `shared:diagnose` agent with only the command line, its output as printed and the repo path, and open no log and run no command to investigate before it replies, so that this session's context stops growing with each investigation; act on its `verdict:` under these rules, and a `false alarm` never passes a gate, tag or merge that `cplat` refused, because only the person overrules a refused gate.
- End with the hand-over: run `cplat next --json` and follow its `how`, so that the person goes on by choosing, not by typing a command.

> If a platform template, script or command misbehaves (not the user's code), stop, summarize it in two lines and offer `/issue:report`. **Hard rule:** never file an issue without the user's OK, because the platform repository is public; the platform posts only `platform` escalations and milestone comments itself (ADR-033, ADR-122).
