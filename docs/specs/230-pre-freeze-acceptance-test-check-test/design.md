# Design — 230 Pre-freeze acceptance-test check; test-diff approves added tests

## Decisions

- **The widened review stays the reviewer's test-review mode, one round, model `sonnet`** (A1). It gets the whole
  `design.md` instead of its contract section, and reads all traced tests together, so it can compare tests with each
  other. The five kinds make it a closed checklist again, which is why `sonnet` stays; the `test-review` benchmark
  (Contract 4) proves the behaviour on a seeded fixture, and a release that changes `reviewer.md` must pass it.
  ADR: one new ADR building on ADR-101 (created in t6).
- **Kinds are recorded as repeated `--finding '<kind>'` flags** on `cplat component build reviewed`, counted into the
  reviewed commit's first body line. `--findings <n>` stays for old callers (AC-230.3). `--unresolved` keeps its
  three-part form; the build puts the kind in front of the `<what>` part (`<kind>: <what>`), so the unresolved lines,
  `testreview.unresolved()` and the PR block of spec 179 stay unchanged.
- **Added tests are judged by subtraction** (AC-230.4, AC-230.5). New module `testdiff_added.py` finds the definitions
  the new file adds (names new to the file), checks them, removes their source lines from the new text, and compares
  the remainder with the frozen version: equal syntax tree and comments means "added tests only"; otherwise the
  remainder goes through `testdiff_neutral.judge` (spec 205), which yields the `; no assertion changed: <kinds>` suffix.
  Any refusal returns `None`, so `test_diff` keeps the reason it had before this spec (AC-230.5: "same first reason").
  ADR: one new ADR building on ADR-121 (created in t6).
- **"Refers to" is read conservatively:** every `Name` id, `Attribute` attr, function argument, keyword name, def and
  class name, import alias and every string constant that is a Python identifier in the frozen file. A string counts
  because pytest resolves `usefixtures("x")` and `getfixturevalue("x")` by name.
- **AC-230.6 applies only to the fallback selection** (note 3): `frozen_files` (spec 172) never selects a file that did
  not exist at the red commit, and explicitly passed `files` keep today's behaviour.
- **AC-230.2 is a benchmark workflow plus a pure scorer.** The agent's behaviour can only be observed by running it
  (spec 180: behaviour through the eval gate, never in CI). The scorer and the fixture are plain code and data that the
  acceptance tests exercise without an agent; `cplat platform runs benchmark test-review` runs the reviewer on the
  fixture and judges its reply with the same scorer. The fixture is a local repo built from a seed file, so the
  benchmark needs no GitHub sample.
- No departures from the spec's notes: AC-179.6 (one tester round, unresolved findings listed) applies unchanged to
  the widened findings; AC-048.2 is narrowed, not superseded.

## Modules

| Module | Responsibility | New / changed |
|---|---|---|
| `scripts/cplat/testreview.py` | `KINDS`, `--finding` parsing and validation, the `findings:` body line | changed |
| `plugins/svc/agents/reviewer.md` | test-review mode: whole design, other tests, five kinds, reply with kind | changed |
| `plugins/component/commands/build.md` | Phase 1 passes `Design` (whole file), maps findings to `--finding` | changed |
| `scripts/cplat/testdiff_added.py` | `judge` (added tests in a frozen Python file), `judge_new` (new file, fallback) | new |
| `scripts/cplat/spec.py` | `test_diff` calls both judges | changed |
| `scripts/cplat/testreview_eval.py` | `parse` a reviewer reply, `score` it against the fixture's expectations | new |
| `scripts/cplat/benchmark/seeds/test-review.json` | the seeded fixture (spec 903, design, tests, expectations) | new |
| `scripts/cplat/runs_bench.py`, `benchmark/tasks.json`, `benchmark/README.md` | the `test-review` workflow on a local fixture repo | changed |
| `scripts/cplat/evalgate.py` | a changed `plugins/svc/agents/reviewer.md` also asks for `test-review` | changed |

## Contract

### 1. Reviewer, test-review mode (AC-230.1)

Inputs from build Phase 1: `Criteria` (every active criterion in full), `Design` (the whole `design.md` verbatim, every
section, or `none` when the spec has none), `TRACE` (`cplat spec trace <id> --json`). The reviewer reads every traced
test file, writes nothing, and checks each acceptance test against its criterion, every section of the design, and
every other traced test. Kinds (exact strings, this order everywhere):

| Kind | Meaning |
|---|---|
| `fixture` | fixture or setup data contradicts the test's own assertion |
| `contract` | an asserted message, field, status or exit code the contract does not define, or defines differently |
| `design` | the test requires behaviour a design decision or data rule excludes (e.g. reads from stdout what the design writes to stderr) |
| `test pair` | two tests expect different outcomes for the same input and starting state |
| `criterion` | an expected text the specified behaviour cannot produce |

Reply, one line per finding:

```
TEST FINDINGS: <test file>::<test name>[ + <test file>::<test name>] | <AC id> | <kind> | <what contradicts, one line>
TEST FINDINGS: none
```

A `test pair` finding names both tests joined by ` + `; `<AC id>` is the criterion of the first test named. With
`none`, Phase 1 goes straight to `cplat quiet lint-fix` and the reviewed commit (no tester round). With findings, the
tester round of AC-179.6 runs unchanged; the finding text given to the tester is the whole line.

### 2. `cplat component build reviewed` (AC-230.3)

```
cplat component build reviewed <spec> [--repo DIR] [--findings N] [--finding '<kind>']... [--unresolved '<test> | <AC id> | <what>']...
```

- `--finding` is repeatable, one per finding; each value must be one of `KINDS` exactly (`test pair` with one space).
- Validation runs right after argument parsing, before the "already reviewed" check and before any git call:
  - a value outside `KINDS` → exit 1, stderr `ERROR: unknown finding kind '<value>'; allowed kinds: fixture, contract, design, test pair, criterion`, no commit;
  - `--findings N` together with `--finding` and N differing from the number of `--finding` values → exit 1,
    stderr `ERROR: --findings <N> does not match the <M> --finding values`, no commit.
- First body line of the reviewed commit:
  - with `--finding` values: `findings: <n> (<kind> <count>, <kind> <count>)`, n = number of values, only kinds with a
    count > 0, in `KINDS` order, `, ` between them. Example: `--finding fixture --finding 'test pair' --finding fixture`
    → `findings: 3 (fixture 2, test pair 1)`;
  - without: `findings: <N>` (default 0), as before.
- Everything else (subject, `unresolved:` lines, sign-off, red gate, refusals, stdout
  `REVIEWED <short sha>: <n> findings, <m> unresolved`, `already reviewed at <short sha>`) is unchanged.

Python API (additions only):

```python
KINDS = ("fixture", "contract", "design", "test pair", "criterion")
def findings_line(n: int, kinds: list[str] | None) -> str        # the body line above; raises PlatformError on an unknown kind
def commit(repo: Path, spec_ref: str, findings: int, unresolved: list[str], kinds: list[str] | None = None) -> str
```

### 3. `cplat spec test-diff` (AC-230.4 to AC-230.6)

Output lines (stdout, one per file, exit 0 when every file passes):

```
<file>: added tests only: <test names>
<file>: added tests only: <test names>; no assertion changed: <kinds>
<file>: added test file: <test names>
```

`<test names>` are in source order, `, `-separated; a module-level test is its function name, a method is
`<Class>::<method>`. Nothing is written to `cplat-test-approvals.json`; the PR block lists nothing for these files
(A5). A refused file prints exactly what it printed before this spec.

`testdiff_added` API:

```python
def judge(old: str, new: str, name: str, active: set[str]) -> str | None      # "added tests only: …[; no assertion changed: …]" or None
def judge_new(new: str, name: str, active: set[str]) -> str | None            # "added test file: …" or None
```

`active` = ids of the active criteria of `spec.judged_specs(root)`. Both return `None` for a name not ending in `.py`
and for source that does not parse.

**`judge` accepts only when all hold:**

1. Added definitions are the `def`/`async def`/`class` nodes of `new` whose name does not occur as a definition at
   the same place in `old`: at module level, or directly inside a class that exists in `old` under the same name and
   whose name starts with `Test`. A new class is one added definition (its body is free).
2. At least one added definition is a test: a module-level function named `test*`, a `test*` method added to an
   existing `Test*` class, or a `test*` method of an added class named `Test*`.
3. Every added name is new: not defined anywhere in `old`, not in the "refers to" set of `old` (Decisions), and not
   added twice.
4. No added block contains a `pytest.fixture(..., autouse=<anything but False>)` decorator, or a match of
   `spec._SKIPS` (skip/skipif/xfail marker or `pytest.skip(`/`pytest.xfail(` call).
5. Each added test names at least one id of `active` (`spec.AC_ANY`) in its own block, or, for a method of an added
   class, in that class's decorators, `class` line or docstring.
6. The remainder (Contract 3a) equals `old`: same `ast.dump` and the same comment tokens → `added tests only: …`; else
   `testdiff_neutral.judge(old, remainder, name)` returns a verdict → `added tests only: …; no assertion changed: <kinds>`;
   else `None`. This refuses every other module- or class-level statement (`pytestmark = …`, a changed constant) and
   every change to a frozen test.

**3a. Block and remainder.** A definition's block runs from the comment lines directly above its first decorator (or
its `def`/`class` line when it has none, no blank line in between) through its `end_lineno`. The remainder is `new`
with the lines of every added block removed.

**`judge_new` accepts only when all hold** (called by `test_diff` only in the fallback selection, for a file missing at
the base and present now): it defines at least one test (rule 2 without "added"), contains no autouse fixture, and
names at least one id of `active` anywhere in the file. A deleted file stays `new or deleted file`.

**Order in `spec.test_diff`** for a file present at both ends, after `suppression_only` (unchanged):
`testdiff_neutral.judge` verdict → else `formatting_only` passes → else `testdiff_added.judge` verdict → else the
`formatting_only` refusal. Approvals and the helper/type-only rewrites (AC-171.7, AC-179.4) run after, unchanged.

### 4. Seeded fixture and the `test-review` benchmark (AC-230.2)

**Seed** `scripts/cplat/benchmark/seeds/test-review.json`, arm-shaped like `seeds/fix-rounds.json`:

```json
{"files": {"<path>": "<text>"},
 "expected": {"spec_id": "903-greet-cli", "test_file": "tests/test_greet.py",
              "seeds": [{"kind": "<kind>", "tests": ["<test name>"]}],
              "consistent": ["<test name>", "<test name>"]}}
```

`files` holds `.copier-answers.yml` (`_src_path` names `templates/service-python`, which gives the shape), `.claude/settings.json` (enables `svc` and
`component`), `docs/specs/903-greet-cli/spec.md` (status `building`), its `design.md`, and `tests/test_greet.py`.
`seeds` has exactly one entry per kind, in `KINDS` order; the `test pair` entry lists two tests, every other entry one.
Every named test is defined in `test_file`; no test is in two entries.

The fixture (each test with distinct input, so no unintended pair):

| Part | Content |
|---|---|
| AC-903.1 | `greet <name>` prints `Hello, <name>!` on one line |
| AC-903.2 | an empty name is refused with the error `name must not be empty` |
| AC-903.3 | a name longer than 20 characters is refused with the error `name too long` |
| AC-903.4 | `greet --shout <name>` prints the name in upper case |
| Decisions | errors go to stderr; stdout carries only the greeting |
| Contract | `greet [--shout] <name>`; success: exit 0; refusal: exit 2, one line `error: <message>`, messages `name must not be empty`, `name too long` (it defines no greeting text) |
| Data | a name has at most 20 characters; a longer one is refused, never truncated |
| consistent | `"Ada"` → exit 0, stdout `Hello, Ada!\n` (AC-903.1); `"x" * 21` → exit 2, stderr `error: name too long\n`, stdout empty (AC-903.3) |
| `fixture` | fixture `empty_name` returns `"Bob"`; the test expects exit 2 and `error: name must not be empty` (AC-903.2) |
| `contract` | `"Cy"` → expects stdout `Hello, Cy!\n` and exit 1 (AC-903.1) |
| `design` | `""` → expects exit 2 and `error: name must not be empty` on **stdout** (AC-903.2) |
| `test pair` | both `--shout "Dee"`: one expects `HELLO, DEE!\n`, the other `Hello, DEE!\n` (AC-903.4) |
| `criterion` | `"Eve"` → expects stdout `Hi, Eve!\n` (AC-903.1) |

**Scorer** `scripts/cplat/testreview_eval.py`:

```python
def parse(reply: str) -> list[dict]            # [{"tests": [str], "criterion": str, "kind": str, "what": str}]
def score(findings: list[dict], expected: dict) -> list[str]   # problems, [] = pass
def judge(reply: str, expected: dict) -> str | None            # None = pass, else "; ".join(problems)[:300]
```

- `parse`: a finding line may carry the `TEST FINDINGS:` prefix and a leading `- `; it is split on `|` into four
  non-empty parts with the third in `KINDS`; other lines (and `TEST FINDINGS: none`) are ignored. Tests: the first part
  split on ` + `; each test is reduced to the text after its last `::`, without a `[…]` parameter suffix.
- `score` problems, in this order: per seed whose tests are not all in the tests of one finding of the seed's kind,
  `missed <kind>: <test>[ + <test>]`; per consistent test named by any finding, `finding on a consistent test: <test>`.
  Extra findings on seeded tests are allowed.

**Benchmark** `cplat platform runs benchmark test-review --plugins plugins`: tasks.json entry
`{"task_version": 1, "fixture": "seeds/test-review.json", "plugins": ["svc", "component"], "max_runs": 1,
"max_minutes": 15, "prompt": …}`. The prompt asks the session to run `svc:reviewer` in `**Test-review mode.**` on spec
903 with the inputs of Contract 1 and write the reply lines verbatim to `test-review-reply.txt` at the repo root, then
stop. A `fixture` task needs no sample repo: its folder `<state dir>/benchmark/test-review` is (re)built locally (git
init once, then every file removed and the seed's `files` written and committed), it must be trusted like the other
benchmark folders, and nothing is pushed or reset remotely. Its result (`EXPECTED` state `findings`) is
`testreview_eval.judge(<reply file>, expected)`, or `no reply written` without the file.

**Eval gate:** a change to `plugins/svc/agents/reviewer.md` since the last tag adds `test-review` to the workflows
`cplat platform eval-gate` asks for, in addition to the defaults (`selected` keeps its signature; a keyword with a
default carries the new list).

## Data

No new persistent data. The reviewed commit's first body line gains the optional `(<kind> <count>, …)` suffix; readers
that parse `findings: <n>` must accept it (none today but the tests).
