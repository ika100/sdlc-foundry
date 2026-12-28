# Design — 241 Unattended runs settle a code-scanning false positive by restructuring once or dismissing with a recorded reason

## Decisions

- **cplat, not the session, owns every code-scanning call.** Reading, dismissing and reopening alerts lives in `cplat`
  (`codescan.py`); the coordinator only hands the `restructure:` lines to a coder. The run allowlist refuses
  `gh api *code-scanning*` (AC-241.9), so the model cannot dismiss. This is the ADR-034 pattern (a narrow automatic action,
  recorded in the PR body and the run record) applied to a security gate, and it narrows ADR-144 ("only the person
  overrules a refused gate"): the verdict is the user's, fixed in this spec, applied by code. ADR: created with
  `cplat adr add code-scanning-false-positives-are-dismissed-only-by-cplat --decision "An unattended land may dismiss a
  code-scanning alert only through cplat, under the fixed conditions of spec 241, recorded in the PR body and the run record
  and reopenable"` (Context: the W49 stalls and ADR-144; Decision: the conditions of AC-241.5, the list of A3, the cap of
  A6, all-or-nothing of A5; Consequences: a security gate lifted without a person, bounded and undoable; the list is the
  platform's and changes only by spec).
- **A code-scanning check is recognised by GitHub, not by name.** A red check is a code-scanning check when it is not a
  GitHub Actions run and either its link points into `/security/code-scanning`, or its link names a check run
  (`/runs/<id>`) whose `app.slug` is `github-advanced-security`. The tool is the check's name (a leading
  `Code scanning results / ` is dropped). Reading the check run needs only the `repo` scope, so recognising never fails on
  the `security_events` permission; only reading the alerts can (AC-241.2). This covers every tool that uploads SARIF (A1).
- **The alert lines are a verbatim failsum check.** `failsum` learns one generic thing: a CI check may come with fixed
  lines (`CiCheck.verbatim`) that render whole, never trimmed by the 80-line schedule, and with a normalized signature of
  its own (`CiCheck.keys`). The code-scanning check uses it with format `code-scanning` and keys `<rule id>|<path>`, so the
  no-progress check of AC-102.9 sees the same failure when only line numbers move (A2). failsum stays tool-free and
  network-free (ADR-071).
- **One pure decision function.** `codescan_decide.decide()` takes the open alerts, the run's restructured keys, the
  number of dismissals so far, the frozen acceptance-test files and the land kind, and returns restructure / dismiss /
  escalate. Ship land and dispatcher land call the same function, so the rules of AC-241.3 to AC-241.8 live in one place
  and are unit-testable without GitHub.
- **The run state is the ship state.** `<git common dir>/cplat-ship.json` gains `code_scanning` (restructured keys,
  dismissed entries, re-waits of the current land); the run record's `code_scanning` section mirrors `restructured` and
  `dismissed` after every change, and `reopened` is only ever appended (by the reopen command), never rewritten.
- **The frozen acceptance tests come from test-diff's own selection.** The resolution `escalate_testdiff` already does
  (red-tests commits, else the fallback of test files naming a judged criterion) moves into
  `testdiff_select.frozen_set(root)`, and both callers use it; an error gives the empty set (never blocks a land, but then
  no alert counts as frozen).
- **A dismissal that does not turn the check green gets a new analysis in the same land.** Whether GitHub re-evaluates
  the PR check after a dismissal is unverified (spec note). The land polls the code-scanning check for `SETTLE = 300` s
  after dismissing; still red → it commits an empty signed commit `ci: run code scanning again after dismissing alerts
  #<n>[, #<m>]`, pushes it through the existing `push_ahead` path (local `devbox run ci`, then push) and waits for the
  checks of the new head. Both paths stay inside the land, are not a fix round and record no attempt (AC-241.5). At most 2
  re-waits per land; a third red that only dismissed alerts hold is a red like any other.
- **The coder brief is printed by cplat.** The land prints the `restructure:` lines and one `restructure brief:` line, so
  `ship-land-red.md` only says to hand them over: the prompt does not grow (rule register, rule 6) and the brief's wording
  is code-owned and testable.
- **The reopen command needs no ship state:** `cplat component ship reopen-alert <owner>/<repo> <number> --run <run-id>`,
  so it works after the merge and after `ship finish`. An active run record gets the `reopened` entry directly; a finished
  one gets a run-store follow-up line (`followup: code-scanning-reopened`), the pattern of `runs.deferred_followup`.
- The hard-rule register gets `code-scanning-dismissed-only-by-cplat`, `enforced_by: cplat headless` (the session's
  refused rules come from `preflight.refused_rules`, which `cplat headless` applies and its `--dry-run` prints).

## Modules

| Module | Responsibility | New / changed |
|---|---|---|
| `scripts/cplat/codescan.py` | recognise a code-scanning check; list open alerts of a PR per tool; dismiss; reopen; `Alert`, `Denied`; alert line, order, cap; `denied_reason()` | new |
| `scripts/cplat/codescan_decide.py` | pure rules: key, test file, frozen, eligibility (a)/(b), A3 list, cap of 5, all-or-nothing; reason and comment texts | new |
| `scripts/cplat/codescan_land.py` | ship-land orchestration: state, restructure lines, dismissals, settle/re-wait signal, escalation, run record; the reopen command | new |
| `scripts/cplat/codescan_pr.py` | the PR body block `Code-scanning alerts dismissed by the run` (`section`, `apply`) | new |
| `scripts/cplat/failsum/core.py` | `CiCheck.verbatim/fmt/keys`, `Check.keep/keys`; render keeps a `keep` check whole; `normalized` uses `keys` | changed |
| `scripts/cplat/ship.py` | `_ci_checks` builds the code-scanning check; `_land`/`_merge_locked` call `codescan_land`; `open_pr` re-applies the block; `reopen-alert` subcommand | changed |
| `scripts/cplat/dispatch_units.py` | a red fix-unit land with a code-scanning check escalates `decision` (or `environment` on 403/404) | changed |
| `scripts/cplat/runs.py` | `code_scanning_followup(run_id, slug, number, at)` | changed |
| `scripts/cplat/testdiff_select.py`, `escalate_testdiff.py` | `frozen_set(root)` extracted and reused | changed |
| `scripts/cplat/denyrules.py` | refused rule `Bash(gh api *code-scanning*)` and its must-refuse samples | changed |
| `plugins/component/references/ship-land-red.md` | the code-scanning branch and its hard rule, byte-neutral | changed |

## Contract

### GitHub calls (the seam tests replace)

Every call is `ship.gh(args, cwd=repo, check=False)`; a failure's stderr is `ship.GH_ERRORS[" ".join(args[:2])]`.
`HTTP 403` or `HTTP 404` in that stderr is a denial (AC-241.2); any other failure is a `PlatformError` ("a GitHub API
error … run the land again"), never a denial and never a dismissal.

| Purpose | `args` |
|---|---|
| check run (recognition) | `["api", "repos/<slug>/check-runs/<id>"]` → JSON with `name`, `app.slug` |
| open alerts of the PR | `["api", "repos/<slug>/code-scanning/alerts?pr=<n>&state=open&tool_name=<url-quoted tool>&per_page=100", "--paginate", "--jq", ".[]"]` → one JSON object per line |
| dismiss | `["api", "repos/<slug>/code-scanning/alerts/<number>", "-X", "PATCH", "-f", "state=dismissed", "-f", "dismissed_reason=<false positive\|used in tests>", "-f", "dismissed_comment=<comment>"]` |
| reopen | `["api", "repos/<slug>/code-scanning/alerts/<number>", "-X", "PATCH", "-f", "state=open"]` |

Alert fields read: `number`, `html_url`, `rule.id`, `rule.security_severity_level`, `rule.severity`, `tool.name`,
`most_recent_instance.location.path`, `most_recent_instance.location.start_line`, `most_recent_instance.message.text`,
`most_recent_instance.classifications`.

```python
@dataclass(frozen=True)
class Alert:
    number: int; url: str; rule: str; severity: str   # security_severity_level, else rule.severity
    path: str; line: int; message: str; tool: str; classes: tuple[str, ...]
    def key(self) -> str: ...      # f"{rule}|{path}"  (A2: the line is ignored)
    def line_text(self) -> str: ... # see "Alert line"

class Denied(PlatformError):       # verb: "read" | "dismiss"; slug: "owner/repo"
    verb: str; slug: str

def tool_of(repo: Path, check: dict) -> str | None        # the tool of a code-scanning check, else None
def open_alerts(repo: Path, slug: str, pr: int, tool: str) -> list[Alert]   # raises Denied("read", slug)
def dismiss(repo: Path, slug: str, a: Alert, reason: str, comment: str) -> None   # raises Denied("dismiss", slug)
def reopen(repo: Path, slug: str, number: int) -> str | None   # None on success, else gh's first error line
def ordered(alerts: list[Alert]) -> list[Alert]
def lines(alerts: list[Alert]) -> list[str]                # ordered, at most 20, then "… and <k> more"
def denied_reason(e: Denied) -> str
```

### Alert line and summary (AC-241.1)

`alert #<number> <rule id> <severity> <path>:<line>: <first line of the message>`. Order: severity rank
(`critical`, `high`, `medium`, `low`, `error`, `warning`, `note`, anything else last), then path, then line. At most 20
lines, then `… and <k> more`.

The check in the failure summary:

```
== check: CodeQL | format: code-scanning | command: CodeQL | exit: ? | log: <quiet log path>
alert #47 py/clear-text-logging-sensitive-data high src/app/settings.py:31: This expression logs sensitive data (secret) as clear text.
alert #46 ...
```

The lines are also written to the quiet log (`ci-<check name>`), so `log:` is a path, never `none`. With no open alert:
the only line is `code scanning: check red, but no open alert on the PR` (format `code-scanning`, no keys: normalized as
`unknown` today) and the check takes the ordinary red path. On a denial the only line is the AC-241.2 reason. With
`failure_summary` off, the same lines follow the check's title in the plain output.

`normalized()` of the check: one line `<check>|code-scanning|<rule id>|<path>` per alert (all alerts, not only the first 20).

### failsum

```python
@dataclass(frozen=True)
class CiCheck:            # existing fields unchanged
    ...
    verbatim: tuple[str, ...] | None = None   # fixed lines: no parser runs, rendered whole
    fmt: str | None = None                    # the format shown for a verbatim check
    keys: tuple[str, ...] = ()                # its normalized signature lines

@dataclass(frozen=True)
class Check:              # existing fields unchanged
    ...
    keep: bool = False      # render the whole tail at every schedule step
    keys: tuple[str, ...] = ()
```

### Decision (AC-241.3 to AC-241.8)

```python
FALSE_POSITIVE_RULES = ("py/clear-text-logging-sensitive-data", "py/clear-text-storage-sensitive-data",
                        "js/clear-text-logging", "js/clear-text-storage-of-sensitive-data")   # A3, platform-owned
MAX_DISMISSALS = 5                                                                               # A6

@dataclass(frozen=True)
class Dismissal: alert: Alert; reason: str; condition: str   # condition "a" | "b"
@dataclass(frozen=True)
class Decision:
    restructure: list[Alert]; dismiss: list[Dismissal]; escalate: list[Alert]   # escalate non-empty → dismiss empty

def is_test(a: Alert) -> bool          # budget._TESTFILE matches a.path, or "test" in a.classes  (A10)
def decide(alerts: list[Alert], restructured: set[str], dismissed: int, frozen: set[str], kind: str) -> Decision
```

Per alert, in order (kind `ship`):

1. `a.path in frozen` → dismiss `used in tests`, condition `a` (AC-241.8; a frozen acceptance test is a test file).
2. key not in `restructured` → restructure (AC-241.3).
3. past its round and `is_test` → dismiss `used in tests`, condition `a`.
4. past its round, production code, rule in `FALSE_POSITIVE_RULES`, severity ≠ `critical` → dismiss `false positive`,
   condition `b`.
5. otherwise → escalate (AC-241.7).

Then: dismissals beyond `MAX_DISMISSALS - dismissed` move to escalate; any escalate → every dismissal is dropped and the
decision escalates (A5). Kind `fix-unit` → every alert escalates (A7).

Condition texts (used in the comment, the PR block and the run record):

- `a`: `a: test file, frozen acceptance test` or `a: test file, restructured once`
- `b`: `b: production code, restructured once, rule on the platform's false-positive list, severity <severity>`

Comment: `dismissed by cplat in run <run id> for <PR url>: <condition text>`, cut to 280 characters.

### Ship land output (`cplat component ship land`, exit 1 on red)

After the failure summary:

```
restructure: alert #12 py/... high src/app/x.py:40: <message>
restructure brief: make one change per alert above so the flagged pattern no longer applies; no suppression comment, no change to code-scanning configuration
dismissed: alert #47 py/clear-text-logging-sensitive-data high src/app/settings.py:31 (false positive, b: …): reopen with cplat component ship reopen-alert acme/shop-api 47 --run <run id>
```

Flow of a red land (pseudocode in `codescan_land.handle`):

```
for each red code-scanning check c (alerts already read by _ci_checks, kept in c["_code_scanning"]):
    Denied             → escalate(reason=denied_reason, cause="environment", stage="ci"); return STOP   (no fix round)
    no open alert      → ordinary red path
d = decide(all open alerts, st.restructured, len(st.dismissed), frozen_set(repo), "ship")
d.escalate             → escalate("no progress: ci: code scanning: <n> alert(s) need a decision: #<n> <rule> <sev> <path>:<line>[, …][; restructured once]",
                                  cause="decision", evidence=<one line per alert with its html_url>); return STOP
d.dismiss              → dismiss each (Denied → environment escalation as above, after recording the ones done);
                          record in st + run record; update the PR body (gh pr edit --body-file core.PR_BODY after codescan_pr.apply)
d.restructure          → st.restructured += keys; print restructure lines + brief; return RED (a fix round as today)
only dismissed alerts held every red check, and re-waits < 2
                       → return REWAIT (fix_rounds and budget.attempt untouched)
otherwise              → RED; the dismissed check's keys are left out of `normalized`
```

`REWAIT` in `ship._land`: poll the code-scanning check(s) for `SETTLE` s; green → wait for the checks again with a fresh
`CheckWatch`; still red → empty commit (`git commit -s --allow-empty -m "ci: run code scanning again after dismissing
alerts #…"`), `push_ahead`, wait again. `fix_rounds` is incremented only after `handle` returned RED.

Escalation reason (AC-241.7): `<n>` is the number of open alerts; the list follows the AC-241.1 order and cap (`, … and
<k> more` after 20). `; restructured once` is added when `st.code_scanning.restructured` is non-empty.

AC-241.2 reason: `code scanning: the gh login cannot <read|dismiss> alerts of <owner>/<repo>: it needs the
security_events scope (classic token) or Code scanning alerts: read and write (fine-grained token)`.

### Dispatcher fix-unit land

`dispatch_units.land`: after a red `prmod.wait`, `codescan_verdict(wt, pr)` reads `ship.checks`, keeps the red
code-scanning checks, reads their open alerts and returns `(cause, reason, evidence)`: Denied → `environment` with the
AC-241.2 reason; any open alert → `decision` with the AC-241.7 reason (never `; restructured once`); none → `None` (the
ordinary red). The unit file gets `landed: "red"`, `landed_cause`, `landed_summary: <reason>` (not cut to the excerpt
length) and `_observe_land` escalates with `landed_cause` (default `code`, as today). Nothing is dismissed.

### Ship state and run record

```jsonc
// cplat-ship.json
"code_scanning": {
  "restructured": ["py/clear-text-logging-sensitive-data|src/app/settings.py"],
  "dismissed": [ <entry> ],
  "rewaits": 0                      // reset at the start of each land
}
// <entry>, also the run record's code_scanning.dismissed[]
{"number": 47, "repo": "acme/shop-api", "url": "https://github.com/acme/shop-api/security/code-scanning/47",
 "tool": "CodeQL", "rule": "py/clear-text-logging-sensitive-data", "severity": "high", "path": "src/app/settings.py",
 "line": 31, "reason": "false positive", "condition": "b", "condition_text": "b: production code, …", "at": "<UTC ISO>",
 "reopen": "cplat component ship reopen-alert acme/shop-api 47 --run <run id>"}
// run record (active): code_scanning = {"restructured": [...], "dismissed": [...], "reopened": [{"repo", "number", "at"}]}
// run store follow-up (finished run): {"followup": "code-scanning-reopened", "signature": "code-scanning-reopened:acme/shop-api#47",
//                                      "run_id", "at", "repo", "number"}
```

The land writes `restructured` and `dismissed` into the record with `runs.mutate` key by key, so `reopened` is kept.

### PR body block (AC-241.6)

```
<!-- cplat:code-scanning -->
## Code-scanning alerts dismissed by the run

- [#47](<html_url>) `py/clear-text-logging-sensitive-data` high `src/app/settings.py:31` — false positive (b: production code, restructured once, rule on the platform's false-positive list, severity high) — reopen: `cplat component ship reopen-alert acme/shop-api 47 --run <run id>`
<!-- /cplat:code-scanning -->
```

`codescan_pr.section(entries) -> str | None` and `apply(body, block) -> str` (replace an earlier block, else append).
`ship.open_pr` re-applies it from the ship state on every `cplat component ship pr`, so a later push never drops it.

### Reopen command

`cplat component ship reopen-alert <owner>/<repo> <number> --run <run-id>`

- success: prints `reopened alert #<number> of <owner>/<repo> (run <run-id>)`, adds the `reopened` entry (active record)
  or the follow-up line (finished run), exit 0;
- GitHub refuses: prints `ERROR: GitHub refused to reopen alert #<number> of <owner>/<repo>: <gh's first error line>` to
  stderr, records nothing, exit 1.

### Refused rule (AC-241.9)

`denyrules.refused_rules()` gains `Bash(gh api *code-scanning*)`; `must_refuse` gains
`gh api repos/acme/x/code-scanning/alerts?pr=7&state=open` and
`gh api -X PATCH repos/acme/x/code-scanning/alerts/3 -f state=dismissed`. `cplat headless --dry-run` prints it in its
`refused:` line.

## Data

No database. New keys: `code_scanning` in `cplat-ship.json` and in the run record; follow-up kind
`code-scanning-reopened` in the run store.
