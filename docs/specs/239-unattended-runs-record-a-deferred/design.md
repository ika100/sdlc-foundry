# Design — 239 Unattended runs record a deferred approval when they fix a defective frozen acceptance test

## Decisions

- A deferred approval is a recorded, checkable exception to "only the user approves": code judges the change by one of two fixed rules, the record names the rule, the reviewer judges looseness, and the user settles every entry later. It narrows the hard rule `acceptance-tests-fixed` (register entry and the build-test-approval prompt change with it) and the #983 refusal text. This outlives the feature, so it gets an ADR: `cplat adr add deferred-test-approval-is-a-recorded-exception --decision "An unattended run may record a frozen acceptance-test change as a deferred approval when code finds every test, criterion id and assertion kept (or an answer named the file); the user confirms or reverts it later"` (created by the orchestrator, see the report).
- The judgement, the ledger and the record live in a new module `scripts/cplat/testdiff_defer.py`; `spec.py` only routes the flag and the `deferred` subcommand (`scripts/cplat/spec_deferred.py`). `spec.py` is long, and spec 230 (approved, not built) adds its added-tests path to `test_diff` there: keeping this spec's logic out of `test_diff` avoids a conflict (note 4).
- The comparison base is the last accepted content (A4), found exactly as `--tighten` finds it since #987: `_approved_text` of the file's record in `cplat-test-approvals.json` for the red commit, else the file at the frozen red-tests commit. A deferred approval is written to that same file with `kind: "deferred"` and its `rule`, so `test_diff` accepts that exact content and a second fix is judged against the first.
- The answer rule reads the ship state, not the escalation text a model wrote: `cplat component ship start` stores in `resumed_from` the escalation's `questions` (today dropped on resume) and the resume's `answer`. A file is "named by the refused escalation" when its path occurs in `resumed_from.reason` or one of its questions, `resumed_from.cause` is `decision`, and `resumed_from.answer` is non-empty. `escalate` already pops `resumed_from`, so an answer never outlives the escalation it answered.
- A refused `--defer` records no approval (no approvals-file record, no ledger entry, no `deferred_test_approvals` item); it appends a `deferred_test_refusals` metric item to the run record, because the report's share (AC-239.9) needs the refusals as its denominator and the refused escalation is the only other trace.
- The authoritative list of deferred approvals is a machine-local ledger in the runs state dir (`<runs state dir>/deferred-tests.json`), because confirm and revert run after the run record was finished and flushed (non-goal: no sync between machines). The run record gets one `deferred_test_approvals` item per file (AC-239.4); a status change after the run reaches the run store as a follow-up line, which the report folds in as it folds `filed` follow-ups.
- The content a revert restores is kept as a git blob (`git hash-object -w`) whose id the entry stores, with the approvals-file record it replaced, so that revert and the build's restore (AC-239.5) need neither the branch nor its history.
- A user's revert never touches the user's checkout: it works in a temporary worktree (`git worktree add`), commits with sign-off, pushes, and removes the worktree.
- The PR section is its own marked block right after the "How this was built" block, outside its `<details>`, so the user sees it without expanding anything (note 3).
- A `--defer` of a file whose content equals its last accepted content records nothing and is not a refusal (`<file>: unchanged — nothing recorded`, counts as success), because there is nothing to approve and AC-239.3's refusal list has no such reason.
- The harness-fix paragraph of `build-tighten.md` and the ship `pr` phase send every other `changed —` line to `build-test-approval.md`, which holds the unattended `--defer` steps, so the instructions live in one place (note 2).

## Modules

| Module | Responsibility | New / changed |
|---|---|---|
| `scripts/cplat/testdiff_defer.py` | `unattended()`, the two rules and the refusal order, the diff summary, the last accepted content, recording (approvals file, ledger, run record), the escalate hint, ledger read/write | new |
| `scripts/cplat/spec.py` | `test-diff --defer` flag and route; `test_diff` reports a `deferred` record; the #983 refusal text names `--defer`; `deferred` subparser route | changed |
| `scripts/cplat/spec_deferred.py` | `cplat spec deferred` list / `--reviewer` / `confirm` / `revert` / `restore` | new |
| `scripts/cplat/ship.py` | `resumed_from` keeps `questions` and `answer`; the PR's deferred block in `pr`; the land's pending line | changed |
| `scripts/cplat/deferred_pr.py` | render and apply the `Deferred test approvals` PR block | new |
| `scripts/cplat/pr_open.py` | `cplat pr open` writes the same block | changed |
| `scripts/cplat/runs_report.py` | the `deferred_test_approvals` counts and share | changed |
| prompts | `build-test-approval.md` (unattended `--defer`), `build-tighten.md`, `build.md` Phase 4, `ship.md` `pr`, `reviewer.md` (`DEFERRED`, `DEFERRED LOOSER`) | changed |

## Contract

### Unattended session

`unattended()` is true when `CPLAT_HEADLESS == "1"` or `CPLAT_UNIT` is set and non-empty (the test of #983, moved into `testdiff_defer` and reused by `--approve`).

### `cplat spec test-diff [BASE] --defer FILE... --task TASK --reason TEXT`

Base resolution as for every `test-diff` call (spec 211, #869, spec 169): `BASE` is the red commit `RED`.

Order of checks:

1. No files or no `--reason` → stderr `ERROR: --defer needs the files and --reason (the defect)`, exit 2.
2. Not `unattended()` → stderr `ERROR: the user is present: approve with --approve`, exit 1, nothing recorded.
3. Each file is judged on its own (below); accepted files are recorded, refused files are not.
4. Exit 0 when no file was refused, else 1.

Judgement of one file `f`:

```
old = _approved_text(root, RED, f, approvals[f]) or git show RED:f      # A4; None when f is not at RED
new = (root / f).read_text() if it exists else None
if old is None or new is None:            refuse "new or deleted file"
if old == new:                            print "<f>: unchanged — nothing recorded"; ok, nothing recorded
gone = test_names(old) - test_names(new)
if gone:                                  refuse f"test removed or renamed: {', '.join(sorted(gone))}"
if set(AC ids old) != set(AC ids new):    refuse f"criterion ids changed: {sorted(symmetric difference)}"
if count(SKIPS, new) > count(SKIPS, old): refuse "adds a skip"            # skip and xfail markers and calls (spec.py _SKIPS)
if Counter(assert_lines(old)) == Counter(assert_lines(new)):
    accept rule "assertions kept"                                         # AC-239.1
elif answer_for(f) is not None:                                           # AC-239.2
    a, b = count(ASSERTS, old), count(ASSERTS, new)
    if b < a:                             refuse f"fewer assertions ({a} before, {b} now)"
    accept rule "answer", answer = answer_for(f)
else:
    a, b = count(ASSERTS, old), count(ASSERTS, new)
    if b < a:                             refuse f"fewer assertions ({a} before, {b} now)"
    refuse "assertion lines changed (no answer names this file)"
```

`test_names`, `AC_ANY`, `_SKIPS`, `_ASSERTS` and `_assert_lines` are spec.py's existing helpers (spec 165, 179), imported, not copied.

`answer_for(f)` reads `<git dir>/cplat-ship.json`: returns `resumed_from.answer` when `resumed_from.cause == "decision"`, `resumed_from.answer` is non-empty, and `f` occurs as a substring of `resumed_from.reason` or of any `resumed_from.questions[].text`; else `None` (also on a missing or broken state file).

Output, one line per file in argument order:

- `<f>: deferred approval recorded (rule: assertions kept)`
- `<f>: deferred approval recorded (rule: answer)`
- `<f>: unchanged — nothing recorded`
- `<f>: refused — <reason>`, followed for each refused file by one line
  `  escalate: cplat component ship escalate '<f>: frozen acceptance test change refused (<reason>)' --cause decision --question 'Apply the proposed change to <f>: <reason given with --reason>; <diff summary>? (suggested: yes, apply it as a deferred approval)'`
  (single quotes inside values replaced by `’`), so the build reverts and escalates with a suggested answer that states the change (A6).

Recording an accepted file (all three, or none when a write fails with an `ERROR:` line and exit 1):

1. Approvals file `<git dir>/cplat-test-approvals.json`, under the red commit's sha, key `f`:
   `{"sha256": <sha256 of new>, "reason": TEXT, "kind": "deferred", "rule": "assertions kept"|"answer", "at": <UTC ISO seconds>}`.
2. Ledger entry (below), upserted by `(repo, spec, f)` while that entry is `pending`: a second deferral of the same file replaces `rule`, `reason`, `answer`, `diff`, `sha256`, `task`, `at` and keeps `before_blob`, `previous_approval`.
3. Run record of `runs.current_run(root)`: list `deferred_test_approvals`, upserted by `file`:
   `{"file", "task", "rule", "reason", "answer", "diff", "red", "sha256", "status": "pending", "at"}`; `answer` is `""` for `assertions kept`. A missing run changes nothing else (never an error).

Recording a refused file: run record list `deferred_test_refusals` gets `{"file", "task", "reason", "at"}` (metric only). Nothing else.

`spec` of an entry: the spec of the ship state (`cplat-ship.json` `spec`), else the single spec of `spec.judged_specs(root)` whose criterion ids `f` names, else the first judged spec.

Diff summary (`diff`): `+<added>/-<removed> lines; tests changed: <names>; assertion lines changed: <n>` where added/removed are the `+`/`-` lines of `difflib.unified_diff(old, new, n=0)` without headers; `<names>` the comma-separated sorted test names whose text segment (from its definition line to the next test definition or the end of file) differs between old and new, or `none`; `<n>` = `max(|A_old − A_new|, |A_new − A_old|)` over the assertion-line multisets.

### `cplat spec test-diff` after a deferral

`test_diff` accepts a file whose approvals-file record has `kind: "deferred"` and the file's current sha256, reporting `deferred approval (rule: <rule>): <reason>`; the CLI prints `<f>: deferred approval (rule: <rule>): <reason>`. A different content is judged again as today.

### `cplat spec test-diff --approve` in an unattended session (AC-239.10)

Unchanged: exit 1, nothing recorded, the first stderr line stays `ERROR: an unattended session cannot approve a test change: only the user approves it`; the `fix:` line becomes `  fix: an unattended run records a frozen-test fix with --defer (cplat spec test-diff --defer <file> --task <task> --reason '<the defect>'); a refused --defer escalates with cause decision and the suggested answer it prints`. `--tighten`, the type-only and the helper paths are unchanged.

### Ledger `<runs state dir>/deferred-tests.json`

`runs.state_dir()` (honours `CPLAT_RUNS_DIR`). Written atomically under a file lock.

```json
{"schema": 1, "entries": [{
  "repo": "owner/name", "spec": "239-unattended-runs-record-a-deferred", "branch": "feature/239-…",
  "run_id": "…", "file": "tests/cplat/test_x.py", "task": "t2",
  "rule": "assertions kept", "reason": "…", "answer": "", "diff": "+3/-2 lines; tests changed: test_a; assertion lines changed: 0",
  "red": "<sha>", "sha256": "<hex>", "before_blob": "<git blob id of the last accepted content>",
  "previous_approval": null,
  "status": "pending", "at": "2026-12-09T10:00:00+00:00",
  "settled_at": null, "settle_reason": null, "settle_ref": null}]}
```

`status` ∈ `pending`, `confirmed`, `reverted`. `previous_approval` is the approvals-file record for `f` the deferral replaced, or `null`. `repo` is `runs.repo_slug(root)`; `branch` the current branch at deferral.

Python API (used by `spec_deferred`, `deferred_pr`, `ship`):

```python
def unattended() -> bool
def entries(repo_slug: str | None, spec_id: str) -> list[dict]          # every entry of the spec, ledger order
def pending_count(repo_slug: str | None, spec_id: str) -> int
def update(repo_slug: str | None, spec_id: str, file: str, **fields) -> dict   # the entry of `file` that is pending; PlatformError when none
```

### Run-store follow-up of a status change

`confirm`, `revert` and `restore` write one follow-up line through `runs` (new helper `runs.deferred_followup(run_id, file, status, reason, ref)`, same buffering and warning contract as `runs.followup`):
`{"schema", "followup": "deferred-test-approval", "signature": "deferred:<file>", "run_id": <entry run_id>, "at", "file", "status", "reason", "ref"}`. `restore` additionally sets the run record item's `status` to `reverted` when the run is still active.

### `cplat spec deferred <spec> [--json] [--reviewer]`

Any session. Unknown spec → `ERROR: no spec <spec>` (spec.find's error), exit 1.

- Default: per entry `<file>  <status>  rule: <rule>  task: <task>  <reason>`; none → `no deferred test approvals for <spec id>`. Exit 0.
- `--json`: `[<ledger entry>, …]`.
- `--reviewer`: per pending entry `DEFERRED: <file> — <rule> — <reason>`; none → `DEFERRED: none`.

### `cplat spec deferred confirm <spec> <file> --reason TEXT`

1. No `--reason` → exit 2. `unattended()` → stderr `ERROR: only the user confirms a deferred approval`, exit 1, nothing changes. Unknown spec → exit 1 naming it. No pending entry → stderr `ERROR: <file>: no pending deferred approval for <spec id>`, exit 1.
2. Entry → `status: confirmed`, `settled_at`, `settle_reason: TEXT`.
3. A7: this checkout's approvals file gets, under the entry's `red`, key `file`: `{"sha256": <entry sha256>, "reason": TEXT, "kind": "approved", "at"}` (the entry's hash, not the working-tree file's).
4. PR of the entry's branch (`gh pr list --head <branch> --state all --json url,state --limit 1`): comment `deferred test approval confirmed: <file> — <TEXT>`. No PR → `note: no pull request for <branch>; no comment posted`.
5. Follow-up line; stdout `<file>: deferred approval confirmed`, exit 0.

### `cplat spec deferred revert <spec> <file>`

1. Refusals as confirm (`ERROR: only the user confirms a deferred approval` in an unattended session; no `--reason` needed).
2. The run's PR as in confirm. In a temporary worktree:
   - PR `OPEN`: `git fetch origin <branch>`, worktree on `origin/<branch>` with a local branch, write `git cat-file blob <before_blob>` to `file`, `git commit -s -m "test(<NNN>): revert deferred change to <file>"`, `git push origin HEAD:<branch>`. `settle_ref` = the commit sha. Stdout `<file>: reverted in <sha7> on <branch>`.
   - PR `MERGED`: new branch `revert/<NNN>-deferred-<file with / and . as ->` from `origin/<default branch>` (`git symbolic-ref refs/remotes/origin/HEAD`, else `main`), same commit, push it, `gh pr create --base <default> --head <new branch> --title "test(<NNN>): revert deferred change to <file>" --body <the entry's reason, diff and the run's PR>`. A title over the house limit is shortened with `pr_rules.fit`. `settle_ref` = the new PR's URL. Stdout `<file>: revert opened as <url>`.
   - No PR or `CLOSED` → stderr `ERROR: <file>: the run's pull request is <closed|missing>: nothing to revert`, exit 1, nothing changes.
   `<NNN>` is the spec number.
3. Entry → `status: reverted`, `settled_at`, `settle_ref`; this checkout's approvals-file record for `file` under `red` becomes `previous_approval` (deleted when `null`).
4. Comment on the run's PR: `deferred test approval reverted: <file> — <commit sha | new PR url>`. Follow-up line. Exit 0.

### `cplat spec deferred restore <spec> <file> --finding TEXT` (the build, AC-239.5)

Any session (the build runs it unattended). No `--finding` → exit 2; no pending entry → exit 1 as above. Writes the `before_blob` content to `file` in the working tree, restores `previous_approval` in the approvals file, entry → `status: reverted`, `settle_reason: TEXT`; run record item status `reverted`; follow-up line. Stdout `<file>: restored to its last accepted content (DEFERRED LOOSER: <TEXT>)`. The build commits it and escalates with cause `decision` naming the file and the finding.

### PR block `Deferred test approvals` (AC-239.4)

Written by `cplat component ship pr` and `cplat pr open` when the ledger has entries for the spec of this repo; replaced on every write; placed after the "How this was built" block (appended when that block is absent). Values pass `feedback.redact`.

```markdown
<!-- cplat:deferred-tests -->
## Deferred test approvals

This unattended run changed frozen acceptance tests without your approval. They do not block the merge; settle each one:

- `<file>` — task <task>, rule: <rule>, status: <status>: <reason> (<diff>)
  - confirm: `cplat spec deferred confirm <NNN> <file> --reason '<why>'`
  - revert: `cplat spec deferred revert <NNN> <file>`
<!-- /cplat:deferred-tests -->
```

```python
# deferred_pr.py
START, END = "<!-- cplat:deferred-tests -->", "<!-- /cplat:deferred-tests -->"
def section(repo: Path, spec_id: str) -> str | None      # None without entries
def apply(body: str, section: str) -> str                # replace an earlier block, else insert after the how-built END marker, else append
```

`ship._built_block`'s condition (`approved_test_diffs` present) stays for the how-built block; the deferred block is applied independently.

### Land (AC-239.8)

`ship._merged` appends, when `testdiff_defer.pending_count(repo slug, spec) > 0`, the line
`merged with <n> pending deferred test approval(s): confirm or revert with cplat spec deferred <spec number>`.
Pending entries never block; `--no-merge` behaves as before.

### Runs report (AC-239.9)

From the records in the window: each `deferred_test_approvals` item counts once; its status is the newest follow-up with `followup: "deferred-test-approval"`, the record's `run_id` and `signature: "deferred:<file>"`, else the item's `status`. Refused-diff escalations: records with an `escalation` whose effective cause is `decision` and a non-empty `deferred_test_refusals` list.

JSON (appended after `pr_wait_outcome`, before the conditional `validation`):

```json
"deferred_test_approvals": {"total": 3, "assertions_kept": 2, "answer": 1, "confirmed": 1, "reverted": 0, "pending": 2,
                            "refused_escalations": 1, "deferred_share": 0.75}
```

`deferred_share` = total / (total + refused_escalations), rounded to 3 places; `null` when both are 0.

Text, after the unattended-ships block:

```
deferred test approvals: 3 (assertions kept 2, answer 1; confirmed 1, reverted 0, pending 2)
deferred share of frozen-test changes: 75.0 %
```

The share line reads `deferred share of frozen-test changes: none` when `deferred_share` is `null`.

## Data

- `<git dir>/cplat-test-approvals.json`: records gain `kind: "deferred"` and `rule`.
- `<git dir>/cplat-ship.json`: `resumed_from` gains `questions` (`[{"text", "suggested", "options"}]`, the escalation's) and `answer` (text of the resume's answer, set when the answering start finds `resumed_from`).
- `<runs state dir>/deferred-tests.json`: the ledger (above).
- Run record: `deferred_test_approvals`, `deferred_test_refusals`; run store: `deferred-test-approval` follow-ups.
