# Design — 275 Unattended runs apply a recorded frozen-test approval

## Decisions

- **The retag check comes before the AC-239 rules, only in `--defer`.** A new function `testdiff_defer.judge_recorded` finds a one-to-one retag, checks who recorded it (a spec on the default branch, else the person's answer), applies the pairs to the last accepted content and then calls the unchanged `judge()` (A3). `judge()` keeps its behaviour, because `--correct` (spec 269) and `split_revert` call it and must not change (AC-275.8, non-goal "spec 269 unchanged").
- **A retag is "recorded" only by a spec on the default branch** (A1): the remote-tracking ref `origin/HEAD`, else `origin/main`, else local `main`, read without a fetch. The spec that records it must have status `approved`, `building` or `done`. Both spellings count (A2): the struck `~~**AC-a**~~ superseded by AC-b` line (`spec_replace.SUPERSEDED`) and an active `AC-b` bullet ending `(replaces AC-a)` (`spec_replace.MARKER`). Both regexes are reused, not copied.
- **A Changelog answer counts only when the line is on the default branch or a `cplat dispatch answer` commit added it** (the user's decision of 2026-12-28). `cplat dispatch answer` records the sha of every commit that writes an `answer to the stop of … approved by the user:` line in a machine-local ledger `<runs state dir>/answer-commits.json`. `--defer` accepts a branch line only when a recorded commit that is an ancestor of HEAD added exactly that line. A remote runner (spec 265) cannot read the dispatcher's ledger, because it sets its own `CPLAT_RUNS_DIR`. So the claim document carries the item's recorded commits and `dispatch build-claim` passes them as `CPLAT_ANSWER_COMMITS`. A run's own commit is never in the ledger, so a line the run adds does not count. The resume's answer (`resumed_from.answer`) still counts as before (AC-239.2).
- **The answer logic moves into a new module `answer_records.py`**: the ledger, the spec the answers are read from (AC-275.3) and the trusted Changelog answers. `testdiff_defer`, `dispatch_answer`, `dispatch_claim`, `dispatch_build_claim` and `frozen_need` share it.
- **A spec found nowhere turns off the answers, not the recorded retag.** AC-275.3's "judges by AC-239.1 alone" means no answer is read (neither the resume's nor the Changelog's). A retag that a spec on the default branch records needs no built spec, so it still applies (AC-275.1).
- **The spec need is derived from the run records, not stored.** Refusal items gain `sha256`, `proposed`, `diff` and `spec`. `frozen_need.group` folds every escalated run of one repo and spec that stopped on a refused frozen-test change into one `escalation` need, with one question per file: the newest refusal, keyed by path (A4). A repeat of the same file and sha256 adds nothing, because the question is keyed by that file (A5). There is no second store for a new run to fall out of step with. The fold applies to one such run as well, so a spec has one need for its frozen-test stops whatever their number.
- **A "frozen-test stop" is recognised by facts:** the escalation's effective cause is `decision`, its reason contains `frozen acceptance test change refused` (the reason the `escalate:` line writes), and the run, or a run whose parent chain reaches it, has an open refusal item. An open refusal item has a `sha256`, and the same record has no later `deferred_test_approvals` item for its file. Any other escalation of the spec stays its own need (AC-275.5).
- **Answering a file question writes only the Changelog line, in the form AC-275.2 reads**: `- <date> answer to the stop of <unit> approved by the user: "<text> (<file>)"`. The file follows the text, so `names_file` finds it, and a leading `no …` still reads as a rejection (`affirmative`). The answer adds no assumption, because it settles a test change, not a criterion.
- **"Every waiting run or unit is resumed" means the spec's dispatcher item.** `cplat dispatch answer` resumes dispatcher items only. A spec has one dispatcher key (`spec-<NNN>`), local or remote. Other waiting runs (a person's `/component:ship`, a `cplat headless` session) are named in the need. Their next start reads the recorded answer through AC-275.2 and does not escalate again.
- **The two flows never ask about the same file twice (spec 269, note 4).** The need drops a question when the spec-corrections ledger has an entry for the same repo, spec and file that is newer than the refusal. That file then waits for its `C<n>` answer before the merge.
- **`escalations.decision` is the weekly retro's figure** (`retro_report._escalations`, the public `escalations.decision` key): a stop that only repeats keys already seen is not counted there. `cplat platform runs report` prints the new `frozen-test decisions` line and JSON key. Its `causes` counts stay unchanged, because they count records, not decisions.
- **The system ship coordinator still never answers a retag.** `appship_sched.PERSON_ONLY` keeps matching `frozen acceptance test change refused (criterion ids changed`, so a suggested answer is shown to the person and never taken by an agent (non-goal: no unattended self-approval).
- The narrowing of AC-239.3 is written in plain words: spec 239 gets one Changelog line naming AC-275.1 and AC-275.2, as spec 269 did (A7). ADR-152 gets an amendment section rather than a new ADR, as the spec's notes say: the recorded retag and the trusted-answer rule are cases of its "recorded exception".
- Departs from note "The test-approval reference's hard rule and the #983 refusal text change wording; both need register entries (spec 168)": the hard rule R1 keeps its words. A retag applied by `--defer` is a deferred approval, which R1 never named; the unattended paragraph of `build-test-approval.md` names the retag. R1 and the hard rule `acceptance-tests-fixed` only add `spec 275` to their sources. The #983 refusal text is printed by `scripts/cplat/spec.py`, not a prompt sentence, so the register (prompts only) has no entry for it, as spec 269 found for its PR-gate hint.

## Modules

| Module | Responsibility | New / changed |
|---|---|---|
| `scripts/cplat/answer_records.py` | answer-commit ledger, `CPLAT_ANSWER_COMMITS`, spec for answers (AC-275.3), trusted Changelog answers | new |
| `scripts/cplat/testdiff_retag.py` | one-to-one retag pairs, default-branch ref, who records a pair, applying pairs | new |
| `scripts/cplat/testdiff_defer.py` | `judge_recorded`, answers through `answer_records`, the retag in output and records, enriched refusal items, the retag escalate hint | changed |
| `scripts/cplat/spec.py` | the #983 refusal's `fix:` line | changed |
| `scripts/cplat/frozen_need.py` | open refusals of a record, frozen-test stop test, the spec need's fold for `needs`, the decision fold for the reports, the questions of a spec | new |
| `scripts/cplat/runlist.py` | run rows carry `frozen_refusals` | changed |
| `scripts/cplat/needs.py` | folds frozen-test escalations into the spec need; text shows its questions | changed |
| `scripts/cplat/dispatch_answer.py`, `dispatch.py` | `--question <file>`; every answer commit goes into the ledger | changed |
| `scripts/cplat/dispatch_units.py` | `stop_answer` names a file answer's file | changed |
| `scripts/cplat/dispatch_claim.py`, `dispatch_build_claim.py` | claim doc `answer_commits` → `CPLAT_ANSWER_COMMITS` | changed |
| `scripts/cplat/runs_report.py`, `retro_report.py` | `frozen_test_decisions`; the retro's decision count folds repeats | changed |
| prompts, register, docs | `build-test-approval.md`, register sources, spec 239 note, ADR-152 amendment, `docs/dispatch.md`, `docs/unattended-delivery.md` | changed |

## Contract

### Words

- **Unattended**: `testdiff_defer.unattended()` (spec 239).
- **Default ref** `D`: `git symbolic-ref -q refs/remotes/origin/HEAD`, else `refs/remotes/origin/main` when it resolves, else `main` when it resolves, else none. Nothing is fetched.
- **Spec for answers** `S` (AC-275.3), the first that applies: the ship state's `spec` (`<git dir>/cplat-ship.json`); the subject of the red commit `RED` (`git log -1 --format=%s RED`) matching `acceptance tests for (<NNN>-[\w-]+|<NNN>)`; the current branch `feature/<spec id>`. A bare number becomes the one `docs/specs/<NNN>-*` directory at HEAD. A spec id counts only when `docs/specs/<id>/spec.md` exists at HEAD or at `D`. None → no spec.
- **Answer line**: a Changelog line matching `testdiff_defer._CHANGELOG_ANSWER` (`- <YYYY-MM-DD> answer to the stop of <unit> approved by the user: "<text>"`).
- **Trusted answer lines of `S`**: answer lines of `D:docs/specs/<S>/spec.md`, plus answer lines that a recorded commit `c` adds (`+` lines of `git show --format= -U0 c -- docs/specs/<S>/spec.md`), where `c` is an ancestor of HEAD (`git merge-base --is-ancestor c HEAD`). Recorded commits = `answer_records.commits(repo slug, S)`. Newest first: the trusted lines in their HEAD order, last first, then trusted lines missing from HEAD, by date, newest first.

### `answer_records.py`

```python
LEDGER = "answer-commits.json"            # in runs.state_dir(); lock ".answer-commits.lock"; atomic write
def record(repo: str | None, spec_id: str, commit: str, unit: str, text: str,
           file: str | None = None, sha256: str | None = None) -> dict
def entries(repo: str | None, spec_id: str) -> list[dict]          # ledger order
def commits(repo: str | None, spec_id: str) -> list[str]          # ledger commits + CPLAT_ANSWER_COMMITS, deduplicated
def answered(repo: str | None, spec_id: str) -> dict[str, list[dict]]   # file -> its entries with a file, newest last
def spec_for_answers(root: Path, red: str) -> str | None          # Words: S
def default_ref(root: Path) -> str | None                         # Words: D
def trusted_answers(root: Path, spec_id: str) -> list[str]        # the <text> of the trusted answer lines, newest first
```

Ledger: `{"schema": 1, "entries": [{"repo", "spec", "commit", "unit", "file": <path>|null, "sha256": <hex>|null, "text", "at"}]}`. `CPLAT_ANSWER_COMMITS`: shas separated by commas or white space; anything that is not 7–40 hex digits is ignored.

### `testdiff_retag.py`

```python
def pairs(old: str, new: str) -> list[tuple[str, str]] | None
def recorded_in(root: Path, pair: tuple[str, str], ref: str | None) -> str | None   # spec id at ref, else None
def apply(old: str, pairs: list[tuple[str, str]]) -> str
def describe(pairs: list[tuple[str, str]]) -> str                                   # "AC-a -> AC-b, AC-c -> AC-d"
```

`pairs`: `[]` when `set(AC_ANY(old)) == set(AC_ANY(new))`. Otherwise let `so = AC_ANY.findall(old)` and `sn = AC_ANY.findall(new)`. It is a one-to-one retag when `len(so) == len(sn)` and, over `zip(so, sn)`, every position with `o != n` has `o` absent from `new`'s ids and `n` absent from `old`'s ids, each such `o` always meets the same `n`, and each such `n` the same `o`. Then it returns the pairs, sorted by `o`. Anything else returns `None` (merged ids, a dropped id, an added id, a retag at other places: AC-275.4).

`recorded_in((a, b), D)` (A1, A2): the spec directory of an id `AC-<NNN>.<n>` is the one entry of `git ls-tree --name-only D docs/specs/` named `<NNN>` or starting with `<NNN>-`. Spec of `a` at `D`: a line matching `spec_replace.SUPERSEDED` with groups `(a, b)` → that spec's id. Else spec of `b` at `D`: in its acceptance-criteria section (`spec.sections`), an active `spec.AC_LINE` bullet for `b` whose `spec_replace.MARKER` group is `a` → that spec's id. Either spec must have front-matter `status` in `approved`, `building`, `done`. `D` is none → `None`.

`apply`: replaces each `AC_ANY` match in `old` whose text is an `o` of a pair with its `n`, by match span (so `AC-275.1` never touches `AC-275.10`).

### `cplat spec test-diff [BASE] --defer FILE... --task TASK --reason TEXT`

Exit codes, the order of checks and the unchanged/`new or deleted file` cases are as in spec 239. Per file `f`, with `old` = `last_accepted`, `new` = the file, `S` = spec for answers:

```
if S is None: print "<f>: no spec found for recorded answers" (directly before f's verdict line); answer = None
else:         answer = answer_for(root, f)       # resume's answer, then trusted_answers(S) naming f (#1408 rules unchanged)
judge_recorded(root, old, new, f, answer):
  if old is None or new is None:      refuse "new or deleted file"
  gone = test_names(old) - test_names(new)
  if gone:                            refuse "test removed or renamed: <names>"
  ps = testdiff_retag.pairs(old, new)
  if ps is None:                      refuse "criterion ids changed: <sorted symmetric difference>"           # AC-275.4
  by_spec = {p: recorded_in(root, p, D) for p in ps}
  open_ = [p for p in ps if by_spec[p] is None]
  if open_ and answer is None:        refuse "criterion ids changed: <ids> (no spec or answer records <describe(open_)>)"
  ok, rule = judge(apply(old, ps), new, f, answer)          # the unchanged AC-239.1/239.2 rules and refusals
  if ok and open_: rule = "answer"                           # AC-275.2: a retag by the answer is accepted under rule answer
  return ok, rule, retag = [{"from": a, "to": b, "by": "spec"|"answer", "spec": by_spec[p]}]
```

`<ids>` is formatted as today: `sorted(ids_old ^ ids_new)` as a Python list repr. When an answer names `f` but does not approve it, the open retag is refused with the same `(no spec or answer records …)` text. The `REJECTED` wording stays for assertion lines only.

Output lines (replacing spec 239's for accepted files with a retag; others unchanged):

- `<f>: deferred approval recorded (rule: <rule>; retag <a> -> <b> recorded in <spec id>)` for a pair a spec records;
- `… ; retag <a> -> <b> by the answer)` for a pair the answer settles. Several pairs are joined by `; ` in pair order, for example `(rule: assertions kept; retag AC-001.4 -> AC-002.7 recorded in 002-x; retag AC-001.6 -> AC-002.8 recorded in 002-x)`.

Records of an accepted file: as spec 239, plus `"retag": [{"from", "to", "by", "spec"}]` (`[]` without a retag) on the run record's `deferred_test_approvals` item and on the ledger entry (`_upsert` also replaces `retag`). The approvals-file record is unchanged.

Records of a refused file: the run record's `deferred_test_refusals` item is `{"file", "task", "reason", "at", "sha256", "proposed", "diff", "spec"}`. `sha256` is the hex sha256 of the refused content as read before it is put back (null for a deleted file). `proposed` is `--reason`. `diff` is `diff_summary(old, new)` or `no comparable content`. `spec` is `S`, else `_spec_id`'s choice.

Escalate hint (`escalate_hint`): a reason starting `criterion ids changed:` and containing `(no spec or answer records ` gives
`  escalate: cplat component ship escalate '<f>: frozen acceptance test change refused (<why>)' --cause decision --question 'Apply the retag <pairs> to <f> as a deferred approval (<reason>; <summary>)? (suggested: yes, apply the retag as a deferred approval)'`.
Any other `criterion ids changed` reason keeps today's person-only question with no suggestion (#1513). `refusal_fix` is unchanged.

### `cplat spec test-diff --approve` unattended (AC-275.8)

Exit 1 and nothing recorded. The first stderr line stays `ERROR: an unattended session cannot approve a test change: only the user approves it`. The `fix:` line becomes:
`  fix: an unattended run records a frozen-test fix with --defer (cplat spec test-diff --defer <file> --task <task> --reason '<the defect>'); --defer applies a retag an approved spec records and an answer the person recorded; a refused --defer escalates with cause decision and the question it prints`.

### Run rows (`runlist.row`)

Each row gains `"frozen_refusals": frozen_need.open_refusals(rec)`: a list of `{"file", "sha256", "reason", "proposed", "diff", "spec", "task", "at"}`. It holds the newest item per file of `deferred_test_refusals` that has a `sha256` and no later `deferred_test_approvals` item for the same file. Items without `sha256` (written before this spec) are left out.

### `frozen_need.py`

```python
STOP = "frozen acceptance test change refused"
def open_refusals(rec: dict) -> list[dict]
def is_frozen_stop(row_or_record: dict) -> bool   # effective cause decision, STOP in the escalation reason
def group(items: list[dict], rows: list[dict]) -> list[dict]     # needs: replaces frozen-test escalation items by spec needs
def spec_questions(rows: list[dict], repo: str, spec_id: str) -> list[dict]   # the questions of the spec need
def fold(groups: list[list[dict]]) -> dict          # {"decisions", "specs", "repeats_folded", "folded": set(group index)}
```

Refusals of a row: its own `frozen_refusals` and those of every row whose `parent` chain reaches it.

`fold`: every group is one escalation (a record in the runs report, a stop in the retro), in time order. A group is counted when its effective cause is `decision` and its records' open refusals give a non-empty key set `{(repo, spec, file, sha256)}`, where `spec` is the record's `spec`, else the item's. `decisions` = distinct keys, `specs` = distinct `(repo, spec)`, `repeats_folded` = counted groups all of whose keys an earlier counted group had, `folded` = their indices.

### `cplat needs [--json]` (AC-275.5)

`_escalations` builds its items as today. Then `frozen_need.group` replaces every item whose run is a frozen-test stop (above) with one item per `(repo, spec)`:

```json
{"id": "escalation:<repo>:<spec id>:frozen-tests", "kind": "escalation", "stage": "<stage of the newest run>",
 "object": {"type": "run", "repo": "<repo>", "spec": "<spec id>", "run_id": "<newest run>", "runs": ["<every waiting run id>"],
            "dispatch_item": "spec-<NNN>" | null, "pr": <n>|null, "url": "<pr url>"|null},
 "since": "<oldest since of the folded items>", "cause": "decision",
 "reason": "<k> frozen acceptance test change(s) of <spec id> need your decision (<m> run(s) wait)",
 "questions": [{"key": "<file>", "text": "Apply the proposed change to <file>: <proposed>; <diff>?", "reason": "<newest refusal reason>",
                "proposed": "<proposed>", "diff": "<diff>", "sha256": "<hex>", "since": "<refusal at>", "runs": ["<run ids that refused it>"],
                "answered": false}],
 "command": "cplat dispatch answer spec-<NNN> --question <first unanswered file> --answer '<text>'"   // a dispatcher item waits
            | "/<level>:ship <NNN>",                                                                  // otherwise
 "cwd_repo": "<repo>", "consequence": {"branch": "feature/<spec id>", "pr": <n>|null, "deployed": false},
 "way_back": {"text": "Stopping keeps the branch and <pr>; nothing was deployed."}}
```

- One question per file, sorted by path. Its fields come from the file's newest open refusal over the folded runs; a repeat of the same file and sha256 adds no question (AC-275.7).
- `answered` is true when `answer_records.answered(repo, spec)` has an entry for the file with the question's `sha256`. `<k>` counts the unanswered questions.
- A question is dropped when `corrections.entries(repo, spec)` has an entry with the same `file` whose `at` is not older than the refusal's `at` (spec 269 asks it). An item left with no question is dropped.
- `dispatch_item` is `spec-<NNN>` when a folded run has `kind: "dispatch"`.
- Text form: the item line as today, then one line per question: `  question <file>: <reason>` (`(answered)` appended when answered).

### `cplat dispatch answer <item> --question <file> --answer TEXT` (AC-275.6)

- `--question` accepts `K`, `C<n>` (spec 269) or a path: a value with a `/` or a `.` that is no `C<n>` and no integer. Other values are refused as today (exit 2).
- The item must be a spec item with a stop to answer (local unit or remote claim), as today.
- The file must be a question of the spec need: `frozen_need.spec_questions(runlist.collect(30, repo=slug, spec=spec_id)["runs"], slug, spec_id)`. Otherwise exit 1: `spec <NNN> has no open question <file> (it asks <files, ", "-joined>)`.
- The unit's worktree (local) or the transient clone (remote) gets the Changelog line `- <date> answer to the stop of <unit> approved by the user: "<text> (<file>)"` in `docs/specs/<spec id>/spec.md`, committed with `git commit -s -m "docs(spec): answer to the stop of <spec id> about <file>" -- docs/specs/<spec id>`. A remote answer is pushed as today. No assumption is added and the status is unchanged.
- `answer_records.record(slug, spec_id, <sha>, <unit>, text, file=<file>, sha256=<question sha256>)`; the unit's or claim's `answers` gets `{<file>: text}`.
- The item resumes (`ds.resume_item`, labels and holds as `_answer_spec` does) when every question of the need is answered. Only the questions whose `runs` include the unit's run (its `run_id`, or a run whose parent is it) are counted; when none match, all are. Output: `answered <file>: spec <NNN>; it goes on from <phase>`. Otherwise: `answered <file>: <a> of <q> questions of spec <NNN> answered; it waits for the others`. Then `Undo: git -C <worktree> revert --no-edit <sha>` (remote: `Undo: git revert --no-edit <sha> on <branch>`).
- Every other answer path that writes an `answer to the stop of … approved by the user:` line (`_answer_spec`, unchanged criteria) also calls `answer_records.record(slug, spec_id, <sha>, <unit>, text)`.
- `dispatch_units.stop_answer` writes a file-keyed answer as `<text> (<file>)`, numbered keys first, then file keys sorted by path.
- `dispatch_claim` adds `"answer_commits": answer_records.commits(slug, <spec id>)` to the claim document of a spec item. `dispatch_build_claim._env` sets `CPLAT_ANSWER_COMMITS` to them, comma-joined, when the list is non-empty, and never passes an inherited `CPLAT_ANSWER_COMMITS` on.

### `cplat platform runs report [--json]` (AC-275.7)

`aggregate` appends, after `spec_corrections`:

```json
"frozen_test_decisions": {"decisions": 2, "specs": 1, "repeats_folded": 3}
```

computed as `frozen_need.fold([[r] for r in kept])` (one group per kept record, ordered by `ended_at`). Text, right after the spec corrections line: `frozen-test decisions: <n> over <s> specs (repeats folded: <r>)`, printed also when all are 0. `causes` and the other keys are unchanged.

### Weekly retro (`retro_report._escalations`)

For each week, `folded = frozen_need.fold(<that week's stops>)["folded"]`. The `decision` cause leaves out the folded stops in its `count` (current and previous) and in its `reasons`, so the public figure `escalations.decision` counts each frozen-test decision once.

## Data

- `<runs state dir>/answer-commits.json`: new ledger (above).
- Run record: `deferred_test_refusals` items gain `sha256`, `proposed`, `diff`, `spec`. `deferred_test_approvals` items and `deferred-tests.json` entries gain `retag`.
- Run rows (`runlist`): `frozen_refusals`.
- Claim document: `answer_commits`. Unit runner env: `CPLAT_ANSWER_COMMITS`.
- No migration: old items without `sha256` take no part in the spec need or the fold.
