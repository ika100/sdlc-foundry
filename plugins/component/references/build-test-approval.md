# Build: the user approves an acceptance-test change

**Hard rule:** Only the user approves with `--approve`; never decide yourself that a change is fine, because a changed test is a changed spec. Record the approval, then go on where the build stopped:

```bash
cplat spec test-diff --approve <file>... --task <task> --reason '<the user's words>'
```

It records each file's content and adds an `approved_test_diffs` run-record entry (in the PR). Later `cplat spec test-diff` runs pass the file as `approved by the user`; any further change needs a new approval.

**Unattended** (`--approve` is refused): `cplat spec test-diff --defer <file>... --task <task> --reason '<the defect>'`. Code judges the change (every test, id and assertion kept, or an answer naming the file).
- Exit 0 → on.
- Exit 1 → `cplat component ship escalate '<its escalate: line>' --cause decision` with its `--question`.
- Resumed with an answer naming the file → apply it, `--defer` it again.
