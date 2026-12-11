# Design — 240 The pre-freeze check runs the repo rules check over new acceptance tests

## Decisions

- **The pre-freeze rules check rides the red check's own entry point.** `cplat component build tests <id> --red`
  already runs after every tester round (build Phase 1, AC-205.6) and already prints problem lines before its command
  (`red_imports`, #1383). It now prints one `rules:` line per finding in front of the command, so the findings reach
  the tester in the same message and the same 2 rounds as the red-check lines (AC-240.3, A6), with no new step in
  build Phase 1. The orchestrator's prompt only learns that `rules:` lines go back like the other lines.
- **The freeze gate enforces it, not the prompt.** `cplat component build reviewed` (spec 179/205 `_red_gate`) refuses
  the `reviewed acceptance tests for` commit while any finding remains, as it already does for an unresolvable import.
  So no reviewed commit can be made with a finding (AC-240.3, AC-240.4), whatever the orchestrator does.
- **No new flag on `cplat platform rules check`.** The full check stays as it is (non-goal). The two scanners it uses
  (`promptpins.scan`, `changelogpins.scan`) gain an optional file list; the full check passes none and so behaves
  exactly as before. The note "`--only` skips the test-pin and changelog-glob scans" is followed: `--only` keeps its
  meaning, and the scoped mode lives in the new module `red_rules.py`.
- **The judged set is git's, not the trace's** (A3): Python files under `tests/` that `git diff --no-renames
  --diff-filter=AM --name-only <base> HEAD` lists, with `<base>` = `git merge-base main HEAD` (else `origin/main`).
  Helpers and conftest files the tester added are judged too, because the full check scans every `tests/**/*.py`.
  No base found → nothing is judged and nothing is printed (a fixture repo without `main`; a real build always has one).
- **Only shape `platform`** (A2, AC-240.8): `red_rules.findings` returns `[]` for any other `spec.repo_shape`, so no
  line, no refusal and no event can occur elsewhere; the prompt needs no shape branch.
- **A remaining finding escalates through the existing `on escalation:` path** with cause `code` (A7): `build tests
  --red` prints its own `on escalation:` line naming each finding as `<rule> <file>:<line>`, and build Phase 1 already
  escalates "lines left after 2 rounds (the `on escalation:` text)" with `--cause code`.
- **Events are tester events with reason `rules finding`** (A9), recorded by a new repeatable `--rules-finding` flag on
  `cplat platform runs agent tester`. `runs_report.TESTER_REASONS` and the `by_reason` map stay unchanged, because the
  frozen AC-089.11 test pins that map; the events count in the tester's `avg` (all `tester` events) and appear among the
  top causes as `rules finding <rule>` (AC-240.6).
- ADR: one new ADR building on ADR-121 and ADR-103 (created in t4): mechanical repo checks on acceptance tests run before
  the freeze, scoped to the files the build changed, and the reviewed commit refuses while one fails.
- No departures from the spec's notes.

## Modules

| Module | Responsibility | New / changed |
|---|---|---|
| `scripts/cplat/promptpins.py` | `scan(root, files=None)`: only the named test files when given | changed |
| `scripts/cplat/changelogpins.py` | `scan(root, files=None)`: only the named test files when given | changed |
| `scripts/cplat/red_rules.py` | judged set, the four rules over it, fix texts, `rules:` and `on escalation:` lines | new |
| `scripts/cplat/buildtests.py` | `--red` prints the `rules:` lines and their `on escalation:` line; JSON `rules`, `rules_escalation` | changed |
| `scripts/cplat/testreview.py` | `_red_gate` refuses while a rules finding remains | changed |
| `scripts/cplat/runs_agents.py` | `tester(..., rules_findings=…)`, `--rules-finding`; `TESTER_REASONS` gains `rules finding` | changed |
| `scripts/cplat/runs_report.py` | `_labels` of a `rules finding` event is `rules finding <rule>` | changed |
| `plugins/component/commands/build.md` (+ register) | Phase 1: `rules:` lines go back with the red lines; the tester call records them | changed |

## Contract

### 1. `red_rules` (AC-240.1, AC-240.2, AC-240.5, AC-240.7, AC-240.8)

```python
RULES = ("sentence-pin", "short-interface", "stray-interface", "changelog-glob")
FIXES = {
    "sentence-pin": promptpins.PIN_MESSAGE,          # the rule's own message
    "short-interface": "give the `# interface:` reason 3 or more words",
    "stray-interface": "remove the mark, because no literal on that line or the line below occurs in a prompt",
    "changelog-glob": changelogpins.MESSAGE,         # the rule's own message, names changelog_entry
}

@dataclass(frozen=True)
class Finding:
    rule: str        # one of RULES
    file: str        # repo-relative POSIX path
    line: int
    def text(self) -> str    # "rules: <rule> <file>:<line>: <FIXES[rule]>"
    def name(self) -> str    # "<rule> <file>:<line>"

def base(root: Path) -> str | None                        # merge-base of main (else origin/main) and HEAD
def changed_tests(root: Path) -> list[str]                # sorted; the judged set (Decisions)
def findings(root: Path, files: list[str] | None = None) -> list[Finding]
def escalation_line(found: list[Finding]) -> str | None
```

- `findings`: `[]` when `spec.repo_shape(root) != "platform"`. Otherwise `files` (default `changed_tests(root)`),
  keeping only existing `tests/**/*.py` paths; `[]` when none. Runs `promptpins.scan(root, files)` and
  `changelogpins.scan(root, files)` and nothing else of `rulescheck` (no register, prompt, byte or link check). Sorted by
  `(file, line, rule)`.
- Prompts are read as they stand in the working tree (A5).
- Starts no process but `git` (two calls at most: `merge-base`, `diff`); no pytest, no meta-test. Up to 20 files in this
  repo: under 10 seconds (AC-240.5).
- `escalation_line`: `None` for no finding, else
  `on escalation: rules findings after 2 tester rounds: <name>; <name>` (`; `-joined, in `findings` order).

Line examples:

```
rules: short-interface tests/cplat/test_240_b.py:7: give the `# interface:` reason 3 or more words
rules: stray-interface tests/cplat/test_240_c.py:4: remove the mark, because no literal on that line or the line below occurs in a prompt
on escalation: rules findings after 2 tester rounds: short-interface tests/cplat/test_240_b.py:7; stray-interface tests/cplat/test_240_c.py:4
```

### 2. Scanners (unchanged rules)

```python
def promptpins.scan(root: Path, files: list[str] | None = None) -> PinScan
def changelogpins.scan(root: Path, files: list[str] | None = None) -> list[tuple[str, int, str]]
```

`files=None` scans every `tests/**/*.py` exactly as today. With `files`, only those repo-relative paths (missing or
unparsable ones are skipped, as today). Kinds, line numbers, messages and the corpus are unchanged; the full
`cplat platform rules check` output is byte-identical.

### 3. `cplat component build tests <spec> --red` (AC-240.1, AC-240.3, AC-240.4, AC-240.8)

Text output, in this order: the `red_imports` lines (unchanged), then one `rules: …` line per finding, then the
`on escalation: rules findings …` line when there is a finding, then as the last line the command or `none: <reason>`
(unchanged). With no finding, and in every shape other than `platform`, the output is exactly what it was.

JSON adds `"rules": [<the rules: lines>]` and `"rules_escalation": <line or null>` to the `--red` document only.

### 4. The freeze gate (AC-240.3, AC-240.4)

`cplat component build reviewed <spec>`: after the import check and before the red-check record check, when
`doc["rules"]` is non-empty → exit 1, no commit, stderr

```
ERROR: the acceptance tests have rules findings, so they cannot freeze:
  rules: <rule> <file>:<line>: <fix>
  …
```

with the hint `send these rules: lines back to the tester (Acceptance mode), then record the review again`. `already
reviewed at <sha>` keeps precedence (a frozen build is not re-judged).

### 5. Run record (AC-240.6)

```
cplat platform runs agent tester [--untraced <AC>]... [--wrong-failure <test>]... [--rules-finding '<rule> <file>:<line>']...
```

Each `--rules-finding` adds one event to the tester's entry:
`{"kind": "tester", "reason": "rules finding", "rule": <rule>, "file": <file>, "line": <int>, "criterion": null, "test": null}`.
A value whose first word is not in `red_rules.RULES` or that lacks `<file>:<line>` is a malformed signal (recorded as a
problem the way other malformed values are; the call stays silent and exits 0). `cplat platform runs report --agents`:
the event counts in `tester_events.avg`; its top-cause label is `rules finding <rule>`; `by_reason` keeps its two keys.

### 6. Build Phase 1 (prompt)

After each tester round (test-review too), the `rules:` lines of `build tests --red` go back to the tester in the same
message as the red-check lines, fix included, and use the same 2 rounds; lines left after 2 rounds escalate with the
`on escalation:` text, `--cause code`. The one tester metrics call adds `--rules-finding '<rule> <file>:<line>'` per
`rules:` line sent to the tester.

## Data

Run records: tester events may carry `reason: "rules finding"` with `rule`, `file`, `line`. Readers that switch on
`reason` (only `runs_report._labels`) handle it; nothing else is persisted.
