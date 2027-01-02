# Design — 296 Apply a recorded approval for a frozen test change

## Decisions

- **One new module, `testdiff_person.py`, holds the person-only rule.** It decides which refusal is person-only, builds the line ranges and the question, encodes the kept proposal, reads the person's bound answers, finds a proposal's bytes and records an applied approval. `testdiff_defer`, `spec.test_diff`, `frozen_need` and `dispatch_answer` call it. `judge()` and `judge_recorded()` keep their behaviour, so spec 239, spec 269 (`--correct`, `split_revert`) and spec 275 do not change (AC-296.9).
- **An answer is bound to a file and a content (A1).** A person-only answer is written as the Changelog line spec 275 already trusts, with a suffix that binds it: `- <date> answer to the stop of <unit> approved by the user: "<text> (<file>, lines <ranges>, sha256 <64 hex>)"`. The file still follows the text, so `names_file` and `affirmative` read it as before. It counts only when it is trusted by spec 275's rule: the default branch holds the line, or a commit in the answer ledger (`CPLAT_ANSWER_COMMITS` on a remote runner) added it and is an ancestor of HEAD. A line a run writes is never in the ledger, so a run cannot approve on its own.
- **A bound answer counts only for its own content.** `answers_about` (spec 239's answer rule) skips a bound answer whose sha256 is not the sha256 of the file's current content. Without that skip, an `approve` for one content would let a different assertion-line change through as rule `answer`, which AC-296.4 forbids. An answer without a binding keeps today's behaviour.
- **The kept proposal (A5) is stored in three places, so every later run can reach it.** (1) A git blob in the clone's object store: dispatcher worktrees share it. (2) The refusal item of the run record, as `proposal` (zlib, then base64): remote run records come back to the dispatcher's store with it. (3) The person's `approve` answer commit itself: `cplat dispatch answer` writes the proposed content into the frozen file on the run's branch, in the same commit as the Changelog line. A resumed unit, a restarted unit and a remote runner all check out that branch, so the file already holds the approved content and `--defer` applies it (AC-296.3, first case). The write-back case (file at its last accepted content) reads the bytes from the blob, else from the file at the trusted answer commit, else from the file at the default ref. The sha256 is checked before any write.
- **An applied approval is "approved by the user" (A2).** It is written to the checkout's approvals file with `kind: "approved"` and `by: "answer"`, and as an `approved_test_diffs` item with `kind: "answer"` in the run record. That is the item `runs_built.pr_section` already lists as `test change approved`, so the PR lists it with no PR-code change. A later `cplat spec test-diff` in the same checkout passes the file through the approvals file. In any other checkout it passes through a new check in `spec.test_diff` that reads the same trusted bound answer.
- **`approve` or `reject: <reason>` only (A3).** This uses `dispatch_answer._parse_answer` and `REFUSED_ANSWER` of spec 269 unchanged. A person-only question checks `corrections.person_present()` before anything is written (AC-296.6). The check refuses a headless or unit session and a system ship coordinator (`CPLAT_SYSTEM_DIR`). A resume answer (`resumed_from.answer`) is never bound, so it never settles a person-only refusal. `appship_sched.PERSON_ONLY` still matches the escalation reason (`frozen acceptance test change refused (` not followed by `assertion lines changed`), so the coordinator never takes the question's `(suggested: approve)`.
- **A rejection is a bound `reject:` answer (A6).** When the branch holds the rejected content (#1566: it was committed), the answer commit writes the last accepted content back. A later `--defer` of the same sha256 puts the file back as a refusal does. It prints the rejection, exits 1 and writes no refusal item, so no question is added. The reason reaches the next coder of that task in two ways: through the resume answer (`<text> (<file>)`, as `stop_answer` writes it) and through the rejection line that `--defer` prints. `build-test-approval.md` tells the build to hand it to that coder.
- **Each answer is counted through a follow-up line.** The answered run has usually ended, so `cplat dispatch answer` buffers a `frozen-test-answer` follow-up, in the way spec 269 does for corrections. The report counts `asked` from refusal items with `person_only: true`, `applied` from `approved_test_diffs` items with `kind: "answer"`, and `rejected` from the follow-ups. Each is counted once per `(repo, spec, file, sha256)` (AC-296.8).
- **Spec 269 and this question never ask the same file twice.** `frozen_need._questions` already drops a file that the corrections ledger asks more recently. That rule is kept and covers the person-only question, which is the same question key.
- **The coder rule is a prompt rule (AC-296.7).** Each coder prompt replaces "report a needed test change once as an open question" with the `frozen test: <file>:<ranges>: <reason>` report line. `build-test-approval.md` makes an escalation of that task quote those lines. Each prompt's net size stays at or below its baseline.
- **ADR-152 gets an amendment, not a new ADR,** as the spec's note says: a person's content-bound answer through the dispatcher is one more kind of recorded exception. Specs 239 and 275 each get a Changelog line naming AC-296.3 (A7).
- Departs from note "The test-approval reference's hard rule and the #983 refusal text change wording; both need register entries (spec 168)": only the hard rule gets a register update (`build-test-approval.yml` R1 text and source, `register.yml` source). The #983 text is printed by `scripts/cplat/spec.py`, not by a prompt, and the register covers prompts only. Spec 275 decided the same.

## Modules

| Module | Responsibility | New / changed |
|---|---|---|
| `scripts/cplat/testdiff_person.py` | person-only rule, line ranges, question, proposal encoding, bound answers, proposal bytes, applied record, `passes` | new |
| `scripts/cplat/answer_records.py` | `record(..., lines, verdict, blob)`, `trusted_answer_lines` with date and commit | changed |
| `scripts/cplat/runs.py` | `frozen_answer_followup` | changed |
| `scripts/cplat/testdiff_defer.py` | `--defer` applies, rejects, asks the AC-296.1 question, enriches refusals; bound answers skipped in `answers_about` | changed |
| `scripts/cplat/spec.py` | `test_diff` passes a recorded bound approval; the #983 `fix:` line | changed |
| `scripts/cplat/frozen_need.py`, `scripts/cplat/needs.py` | questions carry the AC-296.1 text, `sha256`, `lines`, `person_only`; `find_proposal`; text render | changed |
| `scripts/cplat/dispatch_answer.py` | person check, approve or reject, the proposal written, bound line, ledger, follow-up | changed |
| `scripts/cplat/runs_report.py`, `scripts/cplat/retro_report.py` | `frozen_test_recorded_approvals` | changed |
| prompts, register, docs | 6 coder prompts, `build-test-approval.md`, ADR-152, specs 239/275, `docs/dispatch.md`, `docs/unattended-delivery.md` | changed |

## Contract

### Words

- **Person-only refusal** (spec): a `judge_recorded` refusal reason that starts with `new or deleted file`, `test removed or renamed`, `adds a skip` or `fewer assertions`, or that starts with `criterion ids changed:` and does not contain `(no spec or answer records `. Reasons that start with `assertion lines changed` are not person-only (AC-239.2), and neither is the retag question of AC-275.2.
- **Content sha256** of a file: `sha256(bytes)` as hex. A deleted file has `sha256(b"")` and the ranges `deleted`.
- **Ranges** `line_ranges(old, new)`: `old` is the last accepted content (`testdiff_defer.last_accepted`), `new` is the proposed content. `old is None` (new file) gives `1-<n>`, with `n` the line count of `new`. `new is None` (deleted file) gives `deleted`. Otherwise, for each non-`equal` opcode of `difflib.SequenceMatcher(None, old.splitlines(), new.splitlines(), autojunk=False)`: `replace` or `insert` gives `j1+1` when `j2 == j1+1`, else `j1+1-j2`; `delete` gives `after j1`. The parts are joined with `, ` in order, for example `12-14, 40, after 52`.
- **Spec for answers** `S`, **default ref** `D`, **trusted line**: as in spec 275's design.

### `testdiff_person.py`

```python
PERSON = ("new or deleted file", "test removed or renamed", "adds a skip", "fewer assertions", "criterion ids changed")
def person_only(why: str) -> bool
def content_sha(raw: bytes | None) -> str
def line_ranges(old: str | None, new: str | None) -> str
def question(f: str, why: str, reason: str, summary: str, sha256: str, ranges: str) -> str
def encode(raw: bytes | None) -> str | None          # base64(zlib(raw)); None when raw is None or the encoded text > 262144 chars
def decode(text: str) -> bytes
def suffix(f: str, ranges: str, sha256: str) -> str   # " (<f>, lines <ranges>, sha256 <64 hex>)"
BOUND = re.compile(r"^(?P<text>.*) \((?P<file>[^()]+?), lines (?P<lines>[^()]+), sha256 (?P<sha>[0-9a-f]{64})\)$", re.S)

@dataclass(frozen=True)
class Decision:
    verdict: str          # "approve" | "reject"
    text: str             # the answer text without the suffix
    reason: str           # reject: the text after "reject:", stripped; approve: ""
    date: str             # YYYY-MM-DD of the Changelog line
    file: str
    lines: str
    sha256: str
    commit: str | None    # the recorded commit that added the line; None for a line of D

def decisions(root: Path, red: str, f: str) -> list[Decision]
def proposal(root: Path, d: Decision, blob: str | None = None) -> bytes | None
def record_applied(root: Path, red: str, f: str, raw: bytes | None, d: Decision, task: str | None) -> None
def passes(root: Path, red: str, f: str) -> str | None
```

- `question` returns exactly `Approve this change of <f>, lines <ranges> (<why>; <reason>; <summary>; sha256 <sha256[:12]>)? (suggested: approve)` (AC-296.1).
- `decisions` returns, newest first, the trusted lines of `S` (`answer_records.trusted_answer_lines`) whose text matches `BOUND` with `file == f`, and whose text starts with `approve` (case-insensitive, after white space is folded) or matches `reject\s*:\s*(\S.*)`. With no `S` the list is empty.
- `proposal` tries these sources in order and returns the first whose `content_sha` is `d.sha256`. (1) `git cat-file blob <blob>`, where `blob` is given or is the ledger entry's `blob`. (2) `git show <d.commit>:<f>`. (3) `git show <D>:<f>`. For a `deleted` decision it returns `b""` and does no lookup. Otherwise None.
- `record_applied` sets the approvals file record of `red` for `f` to `{"sha256", "reason": "answer of <date>: <text>", "kind": "approved", "by": "answer", "lines", "at", "blob"}`. For a deleted file it is `{"sha256": null, "deleted": true, …}` and no blob. It adds to the run record `approved_test_diffs`: `{"file", "task", "reason": "answer of <date>: <text>", "kind": "answer", "sha256", "lines", "at"}`.
- `passes` finds the newest decision whose `sha256` is the current content sha256 (for `deleted`: the file is absent). If that decision is `approve`, it returns `approved by the user (recorded answer of <date>, lines <lines>)`. Otherwise it returns None.

### `answer_records.py` (changed)

```python
def record(repo, spec_id, commit, unit, text, file=None, sha256=None, lines=None, verdict=None, blob=None) -> dict
def trusted_answer_lines(root: Path, spec_id: str) -> list[dict]   # [{"date", "text", "commit": str | None}], newest first
```

`trusted_answer_lines` uses the same rule and the same order as `trusted_answers`. `trusted_answers` becomes `[e["text"] for e in trusted_answer_lines(...)]`. Ledger entries gain `lines`, `verdict` and `blob`, which are null for old entries.

### `runs.py` (changed)

```python
def frozen_answer_followup(run_id: str | None, repo: str | None, spec: str, file: str, sha256: str, verdict: str) -> str | None
```

Buffers `{"schema", "followup": "frozen-test-answer", "signature": "frozen-answer:<file>:<sha256>", "run_id", "at", "repo", "spec", "file", "sha256", "verdict"}`. Never raises. Without a `run_id` it buffers nothing.

### `cplat spec test-diff [BASE] --defer FILE... --task TASK --reason TEXT`

The exit codes and the unattended check are as in spec 239. For each file `f`, with `old = last_accepted`, `raw` = the file bytes (None when it is absent), `sha = content_sha(raw)`, and `ds = testdiff_person.decisions(root, red, f)`, the first case that applies decides:

```
1. d = first d in ds with d.sha256 == sha (deleted: f absent and d.lines == "deleted"):
     d.verdict == "approve" → record_applied; print "<f>: approved by the user (recorded answer of <d.date>, lines <d.lines>)"; ok
     d.verdict == "reject"  → put back (the refusal's put-back rules, #1566 and #1759 included);
                              print "<f>: rejected by the person on <d.date>: <d.reason>" (+ the put-back line); not ok; no refusal item
2. old is not None and raw is not None and raw.decode() == old, and the newest "approve" d in ds has proposal(root, d) = p:
     write_back(f, p) (git rm --cached + unlink for "deleted"); record_applied; print the line of 1.; ok
3. otherwise today's flow (unchanged, retag, judge_recorded, answer, record or refuse)
```

In case 3, a refused file whose reason is person-only:

- its refusal item gains `"person_only": true`, `"lines": <ranges>`, `"question": <question(...)>`, `"blob": <store_blob(raw)>` (null when deleted) and `"proposal": encode(raw)`. Its `sha256` is `content_sha(raw)`, so a deleted file now has `sha256(b"")` and not null. Other refusals gain `"person_only": false` and nothing else;
- its escalate line is `  escalate: cplat component ship escalate '<f>: frozen acceptance test change refused (<why>)' --cause decision --question '<question>'`, with `'` written as `’`, as today;
- `refusal_fix` becomes ` [command: cplat spec test-diff --defer <f>, a frozen acceptance test without approval; escalate now, the person answers it with cplat dispatch answer --question <f>, or with cplat spec test-diff --approve <f> --reason '<why>' in their own session]`.

`answers_about` leaves out every answer text that matches `BOUND` with a `sha` other than the sha256 of `f`'s current content (AC-296.4). A resume answer is never bound, so it is never a `Decision` (AC-296.6).

### `cplat spec test-diff` (verdicts)

In `spec.test_diff`, a refused file `f` that is not passed by the approvals file or by a committed correction gets `(True, testdiff_person.passes(root, red or base, f))` when that call returns text. This check runs before the `test helper` and `type-only` relabelling.

### `cplat spec test-diff --approve` unattended (AC-296.9)

Exit 1, nothing recorded, and the same first line. The `fix:` line becomes:
`  fix: an unattended run records a frozen-test fix with --defer (cplat spec test-diff --defer <file> --task <task> --reason '<the defect>'); --defer applies a retag an approved spec records, an answer the person recorded and the person's recorded approve of that exact content; a refused --defer escalates with cause decision and the question it prints`.

### `cplat needs [--json]` (AC-296.2)

The spec need is the one of spec 275. Each question built from a refusal with `person_only: true` has:

```json
{"key": "<file>", "text": "<the refusal item's question>", "reason": "<refusal reason>", "proposed": "<--reason>", "diff": "<summary>",
 "sha256": "<64 hex>", "lines": "<ranges>", "person_only": true, "since": "<at>", "runs": ["<run ids that refused this sha256>"],
 "answered": false, "blob": "<blob id>|null"}
```

Other questions keep spec 275's text and gain `"person_only": false` and `"lines": null`. A question is one per file, from its newest refusal. Runs and units that refuse the same file with the same sha256 add their run id to `runs` and add no question. In text form, a person-only question prints `  question <file>: <text>`, with ` (answered)` added when it is answered. Other questions print as today. `row["frozen_refusals"]` drops `proposal`, so run rows stay small.

```python
def find_proposal(repo: str, spec_id: str, file: str, sha256: str) -> bytes | None
```

`frozen_need.find_proposal` looks at the refusal items of the spec's stored and buffered run records (the sources `runlist._collect` reads) for this `file` and `sha256`. It returns the first `proposal` that decodes to this sha256, else None.

### `cplat dispatch answer <item> --question <file> --answer TEXT` (AC-296.3, AC-296.5, AC-296.6)

The question is looked up as spec 275 does. If its `person_only` is false, spec 275's path is unchanged. If it is true, the steps run in this order, and the first failure writes nothing:

1. `corrections.person_present()` is false → exit 1 `only the person approves a frozen-test change`.
2. `_parse_answer(TEXT)` fails → exit 1 `answer 'approve' or 'reject: <reason>'`. The question stays open.
3. approve: `p = frozen_need.find_proposal(...)`, else `testdiff_person.proposal` with the question's `blob` in the checkout. None → exit 1 `the proposed content of <file> (sha256 <12 hex>) is no longer kept: approve it with cplat spec test-diff --approve <file> in the run's checkout`. Otherwise write `p` into `<file>` of the checkout (the unit worktree, or the transient clone of a remote unit). For `deleted`, `git rm` the file.
   reject: if the checkout's `<file>` has the question's sha256, write `testdiff_defer.last_accepted(checkout, red, file)` back, where `red` is `git log -1 --format=%H --grep 'acceptance tests for'`.
4. Add the Changelog line `answer to the stop of <unit> approved by the user: "<TEXT><suffix(file, lines, sha256)>"` and commit `docs/specs/<spec id>` plus `<file>` (when it changed) with `git commit -s -m "docs(spec): answer to the stop of <spec id> about <file>"`. A remote answer is pushed as today.
5. `answer_records.record(slug, spec_id, <sha>, <unit>, TEXT, file=, sha256=, lines=, verdict=, blob=)`. Then `runs.frozen_answer_followup(<newest run of the question>, slug, spec_id, file, sha256, verdict)`. Then `answers[file] = TEXT`.
6. The resume decision and the output lines are spec 275's (`answered <file>: …`, `Undo: …`).

### `cplat platform runs report [--json]` (AC-296.8)

`aggregate` appends `frozen_test_recorded_approvals` right after `frozen_test_decisions`:

```json
"frozen_test_recorded_approvals": {"applied": 1, "asked": 2, "rejected": 0}
```

- `asked`: distinct `(repo, spec or item spec, file, sha256)` over the kept records' `deferred_test_refusals` items with `person_only: true`.
- `applied`: distinct `(repo, spec, file, sha256)` over the `approved_test_diffs` items with `kind: "answer"`.
- `rejected`: distinct `(repo, spec, file, sha256)` over the `frozen-test-answer` follow-ups with `verdict: "reject"` whose `at` is in the window.

The text line comes right after the `frozen-test decisions:` line and is always printed: `frozen-test approvals applied from recorded answers: <applied> (asked <asked>, rejected <rejected>)`. `runs_report.recorded_approvals_line(d) -> str` builds it. The `aggregate` filter of generic follow-ups also leaves out `frozen-test-answer`.

### Weekly retro

`retro_report` sets `rep["frozen_test_recorded_approvals"] = runs_report.aggregate_recorded_approvals(cur, followups)` next to `spec_corrections`. The issue body prints `runs_report.recorded_approvals_line(...)` right after the corrections line. An older `report.json` without the key prints nothing.

## Data

- Run record `deferred_test_refusals` items gain `person_only`, `lines`, `question`, `blob` and `proposal`. A deleted file's `sha256` is `sha256(b"")`.
- Run record `approved_test_diffs` items gain `kind: "answer"`, `sha256`, `lines` and `at`.
- The approvals file record gains `by: "answer"` and `lines`, and for a deleted file `deleted: true`.
- `answer-commits.json` entries gain `lines`, `verdict` and `blob`.
- New follow-up `frozen-test-answer`.
- Spec Changelog: the bound answer suffix.
- No migration. Old items without the new keys are not person-only questions, and they are not counted.
