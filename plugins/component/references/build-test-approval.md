# Build: a test change, a spec correction

**Hard rule:** Only the user approves a test change, with `--approve`, by answering a correction or by answering a frozen-test question; never decide yourself, because a changed test is a changed spec. Record it, then go on:

```bash
cplat spec test-diff --approve <file>... --task <task> --reason '<the user's words>'
```

It records each file's content in an `approved_test_diffs` run-record entry. Later runs pass the file as `approved by the user`; a further change needs a new approval.

**Unattended** (`--approve` is refused): `cplat spec test-diff --defer <file>... --task <task> --reason '<the defect>'`. Code judges the change (every test, id and assertion kept, a retag a spec records, or an answer naming the file).
- Exit 0 → on.
- Exit 1 → the file is back (no git); run its `escalate:` line (`cplat component ship escalate`, cause `decision`), since a person decides.
- Resumed with 'approve' for the file → `--defer` it again (it applies the person's approve).
- 'reject: <reason>' or a `--defer` line 'rejected by the person' → the task's coder gets the reason (A rebuilt task).
- Resumed with another answer naming the file → apply it, `--defer` it again.

## A frozen test a task cannot pass

A coder naming a frozen test wrong goes to the reviewer (`agents.reviewer`, `model: "sonnet"`; never the coder or the tester, because they would judge their own work). It gets the criterion, `design.md`'s contract, the test and the failure, and replies `VERDICT: wrong <design|existing|main-moved> — <finding naming the criterion id>` or `VERDICT: right — <why>`. Record it, since `--correct` refuses without it:

```bash
cplat spec corrections review <id> <file> --verdict <wrong|right> --kind <kind> --finding '<finding>' --by reviewer --task <task>
```

- `right` → the coder again, since the code is at fault.
- `wrong` → the tester: "**Acceptance mode.** Correct only `<file>` as this finding says; keep every test, criterion id and assertion: <finding>". Then `cplat spec test-diff --correct <file> --task <task> --kind <kind> --reason '<finding>'`: exit 0 → on, the person approves it before the merge; exit 1 → its `escalate:` line, cause `decision`, since code refused the change.

A coder's `frozen test:` lines go to the reviewer; an escalation of that task quotes each line (file, ranges, reason) in its question.

## Task-done refuses

`cplat spec task-done` exit 1 (a criterion of another approved spec changed): `cplat spec corrections add <NNN> --follows <spec|PR> --reason '<why>' --task <task>`, then task-done again, since the person approves it before the merge. Exit 4 (a criterion of this spec changed): stop (escalated, or `cplat platform runs end --outcome escalated` with its lines), because the person decides what the spec delivers.

## A rebuilt task

A `rebuilds[]` task's coder prompt adds "The person rejected the change of `<file>`: <reason>. Build to the test as it is now.", since the file is back to its frozen content.
