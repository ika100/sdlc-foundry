# Build: the user approves an acceptance-test change

**Hard rule:** Only the user approves with `--approve`; never decide yourself that a change is fine, because a changed test is a changed spec. Record the approval, then go on where the build stopped:

```bash
cplat spec test-diff --approve <file>... --task <task> --reason '<the user's words>'
```

It records each file's current content for the red commit and adds an `approved_test_diffs` entry to the run record, which the PR's "How this was built" block lists. Later `cplat spec test-diff` runs report the file as `approved by the user` and pass; any further change to it needs a new approval.

**Unattended** (headless or unit session; `--approve` is refused): `cplat spec test-diff --defer <file>... --task <task> --reason '<the defect>'` (spec 239). Code judges the change, not you: every test, id and assertion kept (or an answer that names the file), so the PR lists it for the user to confirm or revert.
- Exit 0 → go on; the PR lists it.
- Exit 1 → the file is back (no git); `cplat component ship escalate '<its escalate: line>' --cause decision` with its `--question`, since a person decides.
- A run resumed with an answer that names the file → apply the answer's change, then `--defer` that file again (rule `answer`).
