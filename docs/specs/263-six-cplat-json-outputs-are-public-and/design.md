# Design — 263 Six cplat JSON outputs are public and stable

## Decisions

- **The page is the schema.** `docs/JSON-OUTPUTS.md` holds one strict Markdown table per output, and the check parses it (`scripts/cplat/json_outputs.py`). No JSON Schema file and no snapshot file: one source of truth that a reader and the test read alike (spec non-goal: format is the architect's choice). ADR: the orchestrator creates it with `cplat adr add public-json-outputs --decision "Six cplat --json outputs are public; docs/JSON-OUTPUTS.md is their schema, checked against the outputs and against the latest release's page"` (this agent ran without a shell).
- **The baseline is the page at the latest release tag** (A4): `git describe --tags --abbrev=0 --match 'v*' HEAD`, then `git show <tag>:docs/JSON-OUTPUTS.md`. A tag without the page (every release before this spec) is an empty baseline, so nothing fails. No tag reachable (a shallow clone) skips the comparison with a visible pytest skip; CI's `platform-tests` job checks out with `fetch-depth: 0`, so there it always runs.
- **The check is a pytest file the coders own** (`tests/cplat/test_json_outputs_contract.py`). It builds the six outputs from fixtures (`tests/cplat/support_json_outputs.py`), checks each against the page (AC-263.3), and compares the page with the baseline (AC-263.4). The logic sits in `json_outputs.py`, so acceptance tests can feed it changed pages and documents.
- **A field may be opaque.** A row of type `object` or `array` with no child rows promises the key and its type, not its inside. The page uses this for parts that are instructions for an agent session or maps keyed by data (list below). This keeps the promise small (story 3) and is still "every field a consumer may rely on" (AC-263.1).
- **The Null column has three values: `no`, `yes`, `absent`.** `absent` means "the key may be missing; when it is there it is not null". This covers conditional keys of today's outputs (`paused_at`, `roadmap`, `shape`) without changing any output (AC-263.6).
- **Coverage guard:** the check also fails when a listed field is never reached with a non-null value in any fixture document of its output. Without it, a null parent or an empty list would make its child rows pass without being checked. This goes beyond AC-263.3; the reason is that a check that never looks at a field cannot fail on it.
- **A change in the Null column counts like a type change** in the comparison (AC-263.4), except a change to `no`. A field that may now be null breaks a consumer as surely as a new type does. Narrowing to `no` breaks nobody.
- **The house rule accepts any changelog fragment that is not released yet,** meaning any fragment in `docs/changelog.d` at HEAD, not only the ones this pull request adds. In the pull request that raises the number this is the same thing. A later pull request of the same release cycle is then not blocked by an earlier raise. This departs from the literal "a changelog fragment of that pull request" in AC-263.5 only for those later pull requests.
- **The house rule `json-schema` runs only when `docs/JSON-OUTPUTS.md` exists,** the way `rules` runs only with the register. It is in `RULES` and in `PR_OPEN_RULES`, so `cplat pr open` (the build's path) enforces it too. The `OK:` line names it only when it ran, so the spec 168 test of the exact line keeps passing.
- **No output changes.** The six outputs already carry `"schema": 1`, and spec 262's `plan.origin` already exists in `dispatch_pace.doc`. This spec writes no producer code; the check is the guard of AC-263.6.
- **The page is a reference page:** site slug `reference/json-outputs`, in the sidebar after "The cplat CLI", linked from `docs/dispatch.md` (A8).

## Modules

| Module | Responsibility | New / changed |
|---|---|---|
| `scripts/cplat/json_outputs.py` | parse the page; check a document against it; compare two pages; find the baseline; the house rule's problems | new |
| `docs/JSON-OUTPUTS.md` | the page: rules, then one section per output | new |
| `tests/cplat/support_json_outputs.py` | the fixture documents of the six outputs | new |
| `tests/cplat/test_json_outputs_contract.py` | the check | new |
| `scripts/cplat/house_rules.py` | rule `json-schema` | changed |
| `site/scripts/sync-docs.mjs`, `site/astro.config.mjs`, `docs/dispatch.md` | publish and link the page | changed |

## Contract

### The page (`docs/JSON-OUTPUTS.md`)

The page is a reader page. It follows `scripts/check-docs.py`: no spec numbers outside a closing `## Background` section.

1. An intro, then `## Rules` with these rules, each as one bullet (AC-263.2):
   - Every other `--json` output of `cplat` is internal and may change in any release.
   - A field may be added to a public output in any release; consumers ignore fields they do not know.
   - Removing or renaming a field, changing its type, or changing its meaning raises that output's `schema` number. The change gets a changelog entry that names the output and its new number.
   - A release serves one schema per output. No flag selects an older one, so consumers pin a release.
   - How to read the tables: the path syntax, the types, the Null column, and opaque fields.
2. One section per output, in this order, with exactly these headings (the parser keys on them):

   ```
   ## `cplat next --json`
   ## `cplat needs --json`
   ## `cplat dispatch status --json`
   ## `cplat dispatch plan --json`
   ## `cplat dispatch report --json`
   ## `cplat runs --json`
   ```

   Each section has, in order:
   - a line `Schema: <n>` (today `Schema: 1` for all six; A7);
   - one sentence on what the output is for;
   - the table:

   ```
   | Field | Type | Null | Meaning |
   |---|---|---|---|
   | `schema` | integer | no | The schema number of this output. |
   | `slots.units[].phase` | string | no | The unit's phase: running, paused, landing, or a ship phase. |
   ```

   Another heading (`## Background`, for instance) ends the sections. The parser reads only the table rows below a `Schema:` line.

**Row grammar** (regex, one row per line):
`^\| `(?P<path>[^`]+)` \| (?P<type>string|integer|number|boolean|object|array) \| (?P<null>no|yes|absent) \| (?P<meaning>.+?) \|$`.
A row in an output's table that does not match is a `PageError`. So is a section without a `Schema:` line, a duplicate path, or a child row whose parent row is missing.

**Path syntax:** keys joined by `.`. `name[]` steps into the items of the array `name`. `tokens.unknown[]` with type `string` types the items of a list of scalars. Every path's parent has its own row: `slots.units` (array) before `slots.units[].phase`.

**Types:** `string` str; `integer` int, not bool; `number` int or float, not bool; `boolean` bool; `object` dict; `array` list.

**Null:** `no`: present and not null. `yes`: present, may be null. `absent`: may be missing; when present, not null. A field under a parent that is null or missing is not checked, and neither is an item field of an empty array.

**Required rows:** each section lists `schema` (integer, no) and every top-level key its output prints today. The coder lists nested fields from the producing code, with these fields opaque (type only, no child rows):

| Output | Opaque fields |
|---|---|
| `cplat next --json` | `questions`, `build`, `judge_items`, `waiting.roadmap` |
| `cplat dispatch plan --json` | `policy.values` |
| `cplat dispatch status --json` | `platform`, `release_hold` (inner keys of each) |

Every other nested field is listed, to the depth a consumer reads (A3). The producers are `nextcmd._print`, `needs.collect`/`collect_repo`, `dispatch_view.status_doc`/`plan_doc`/`report_doc` (with `dispatch_pace.doc` for `plan`, and `dispatch_gate.cost_doc` for `cost`), and `runlist.collect`/`row`. `plan.origin` is listed in both `dispatch status` and `dispatch plan` (AC-263.6).

### `scripts/cplat/json_outputs.py`

```python
PAGE = "docs/JSON-OUTPUTS.md"
OUTPUTS = ("cplat next --json", "cplat needs --json", "cplat dispatch status --json",
           "cplat dispatch plan --json", "cplat dispatch report --json", "cplat runs --json")
TYPES = ("string", "integer", "number", "boolean", "object", "array")

class PageError(ValueError): ...            # message names the line number and why

@dataclass(frozen=True)
class Field:  path: str; type: str; null: str; meaning: str     # null in ("no", "yes", "absent")

@dataclass(frozen=True)
class Output: name: str; schema: int; fields: dict[str, Field]   # name as in OUTPUTS; fields in page order

def parse_page(text: str) -> dict[str, Output]                  # raises PageError
def check_output(output: Output, doc: dict) -> list[str]        # AC-263.3; [] when it conforms
def reached(output: Output, docs: list[dict]) -> set[str]       # paths with a non-null value in at least one doc
def compare(old: dict[str, Output], new: dict[str, Output], since: str = "the latest release") -> list[str]   # AC-263.4
def raised(old: dict[str, Output], new: dict[str, Output]) -> dict[str, tuple[int, int]]   # name -> (old, new) where new > old
def latest_release(repo: Path) -> str | None                    # newest v* tag reachable from HEAD, None without one
def page_at(repo: Path, ref: str) -> str | None                 # the page's text at ref, None when it has none
def names_raise(text: str, name: str, schema: int) -> bool      # a fragment text names the output and "schema <n>"
def schema_problems(repo: Path) -> list[str]                    # the house rule (AC-263.5)
```

Nothing here prints; git runs through `subprocess.run(["git", "-C", repo, ...], capture_output=True, text=True)` and a failure is a None result.

**`check_output` problems** (one string each, in page order, at most one per path; a missing parent hides its children):
- `<name>: <path>: missing`
- `<name>: <path>: null, the page lists <type> without null`
- `<name>: <path>: <actual type> where the page lists <type>` (actual type in the TYPES vocabulary, or `null`)
- `<name>: schema: the page names <n>, the output carries <m>` (a top-level `schema` that is not an int counts as a different number)

Keys the page does not list never produce a problem.

**`compare` problems**: for each old output and each old field, when `new[name].schema <= old[name].schema` (an output missing from `new` counts as not raised):
- `<name>: <path>: removed from the page since <since> without a higher schema (still <n>)`
- `<name>: <path>: type changed from <old> to <new> since <since> without a higher schema (still <n>)`
- `<name>: <path>: null changed from <old> to <new> since <since> without a higher schema (still <n>)`. Not reported when the new value is `no`.

A field that is still on the page but gone from the output is caught by `check_output`, whatever the schema number.

**`names_raise(text, name, n)`**: true when `text` contains `name` (for example `cplat dispatch status --json`) and, ignoring case, `schema <n>`.

**`schema_problems(repo)`**: `[]` when `repo/PAGE` is missing, no tag is reachable, or the tag has no page. Otherwise, for each `(name, (old, new))` of `raised(parse_page(page_at(tag)), parse_page(current))`, it needs a fragment in `platrelease_changelog.read_fragments(repo)` whose text passes `names_raise(text, name, new)`. Without one, the problem is:
`json-schema: <name> raised to schema <new> (<tag>: <old>); add a fragment docs/changelog.d/<id>-<slug>.<breaking|changed>.md that names "<name>" and "schema <new>"`.
A current page that does not parse gives `json-schema: docs/JSON-OUTPUTS.md: <PageError text>`. An unparsable page at the tag is treated as an empty baseline.

### The house rule (`house_rules.py`)

`RULES` and `PR_OPEN_RULES` gain `"json-schema"`. `check()` runs `json_outputs.schema_problems(repo)` when `"json-schema" in rules` and `repo / json_outputs.PAGE` is a file. The `OK:` line appends `, json-schema` inside its parentheses only when the page exists. The exit codes are unchanged (0 pass, 1 a problem).

### The check (`tests/cplat/test_json_outputs_contract.py`)

- `parse_page(PAGE)` names exactly `OUTPUTS`, and every row has a non-empty meaning (AC-263.1).
- For each output: every fixture document gives `check_output(...) == []`, and `reached(output, docs) == set(output.fields)` (coverage guard).
- `latest_release(ROOT)`: None means `pytest.skip("no release tag reachable")`. Otherwise `compare(parse_page(page_at(tag) or ""), parse_page(current), since=tag) == []`. An empty or missing baseline text parses to `{}`.

### Fixtures (`tests/cplat/support_json_outputs.py`)

```python
def documents(tmp_path: Path, monkeypatch) -> dict[str, list[dict]]   # keyed by OUTPUTS, each list non-empty
```

The documents are built through the producers named above, with the state isolated (`XDG_STATE_HOME`, `HOME` under `tmp_path`), `gh` and the run store replaced, and the time fixed. Nothing is hand-written as a JSON literal; only the inputs (state, records, `gh` answers) are fixtures. Together, the documents of one output reach every listed path with a non-null value. That means at least: a running unit and a paused unit in status; `plan` in mode plan with a reading (so `plan.origin` is set) and in mode cost in plan; a candidate and an unavailable source; a report day with a delivered, an escalated and a held entry; a needs item, issue, release and unavailable source; an active run row with escalation, budget, activity and pr, and a done one; a `next` document with drafts, running and unavailable entries. Reuse `support_192.World` for `next`, and the existing fixtures of `test_dispatch_view.py`, `test_124_needs.py` and `test_runlist.py` as models.
