# Design — 243 Doctor reports secrets that are set but never reach CI

## Decisions

- **The tokens run reports delivery as booleans, never values.** Each `tokens.yml` (and the run store's `cplat-tokens.yml`) gets a job-level `env:` with one `DELIVERED_<NAME>: ${{ secrets.<NAME> != '' }}` (or `vars.<NAME> != ''`) per name. GitHub evaluates the comparison, so the step sees only `true` or `false`, and no secret or variable value reaches the delivery code, the log or the record (AC-243.1). The env sits on the job, not the step, so the step that runs `token-check.sh` keeps exactly the env spec 235 fixed.
- **`cplat tokens check` prints the delivery lines first**, from the same step (note 1), before it probes any token. It prints them only when the environment holds at least one `DELIVERED_*` variable, so a laptop run or an old workflow prints nothing new and `token-check.sh` stays unchanged.
- **One needs registry, `secret_needs.py`** (note 3, shared with spec 242). It holds each name the platform needs, its kind (secret or variable) and its condition. The CI side (`tokens check`) and the doctor side read it. The existing doctor checks for `SERVICE_REPOS_READ_TOKEN`, `ALERTS_TOKEN` and `CI_RUNNER` call its predicates instead of their own copies. `GITOPS_TOKEN` and `PACKAGES_READ_TOKEN` keep their checks, and the predicates call the same helpers (`ship.gitops_apps`, `doctor_packages.private_package_sources`).
- **The doctor reads the newest completed `tokens` run's log** (`gh run list` with `--status completed --limit 1`, then `gh run view --log`). A run at most 7 days old (A3) gives the verdicts. It never starts a run (A4).
- **"Set" for delivery means listed by the API at repo, environment or organization level.** `doctor_delivery.listed` reads all three. A name that none of them lists keeps its old row, or no row (AC-243.7). A name that is listed gets a delivery row in place of its old row. A name with an open `platform-token` issue keeps the issue row: the token check only probes a non-empty value, so that token was delivered.
- Departs from note "Variables need `vars.<NAME>` passed the same way": names are passed as the boolean `vars.<NAME> != ''`, not as values (same for secrets), so no value enters the delivery code (AC-243.1).
- Library shapes ship no `tokens` workflow, and A1 forbids a new one. The doctor adds delivery rows only when the repo has `.github/workflows/tokens.yml` or its shape's template ships one. A library's `PACKAGES_READ_TOKEN` keeps its old row. Showing a WARN there would point to a fix (`/platform:update`) that never brings the workflow.
- A repo whose `tokens.yml` exists but has no `DELIVERED_` line (made before this spec, A7) gets the fix `/platform:update`, the same as a repo with no `tokens.yml` (AC-243.5). `gh workflow run` would only produce another run without verdicts.
- The run store's workflow is not a template file, and `cplat runs init` leaves an existing one alone. When the store's `cplat-tokens.yml` has no `DELIVERED_` line, the fix is to replace it from the platform's asset, the same wording as the retro schedule row. That replaces `/platform:update`, which does not reach the run store.
- `SYSTEMS_TOKEN` has had no doctor row so far. A set one now gets a delivery row in a cluster-gitops repo. An unset one still gets no row (AC-243.7).
- No ADR: ADR-150 already requires delivery checks ("must test that a secret is delivered"). Reading the result from the run log is a feature-local mechanism.

## Modules

| Module | Responsibility | New / changed |
|---|---|---|
| `scripts/cplat/secret_needs.py` | the needs registry: names, kinds, conditions; `needed()`, `run_store_needs()`, `shape()`, `tokens_workflow_shipped()` | new |
| `scripts/cplat/delivery.py` | the CI side: `report()` builds the delivery lines from `DELIVERED_*`; `parse_log()` reads them back (one format, one module) | new |
| `scripts/cplat/tokens.py` | `tokens check --delivery repo\|run-store` prints `delivery.report()` lines before the token lines | changed |
| `scripts/cplat/doctor_delivery.py` | the doctor side: seams that read GitHub, `result()`, `rows()`, `apply()` | new |
| `scripts/cplat/doctor.py` | `run_checks` = token issues over `doctor_delivery.apply(...)`; `_with_token_issues` leaves delivery rows' detail alone; three checks use `secret_needs` predicates | changed |
| `scripts/cplat/console/sources.py`, `layout.py`, `static/console.js` | banner entries for delivery rows, with detail | changed |
| `templates/*/.github/workflows/tokens.yml` (8), `scripts/cplat/assets/workflows/cplat-tokens.yml` | job-level `DELIVERED_*` env; the asset passes `--delivery run-store` | changed |

## Contract

### Needs registry (`secret_needs.py`)

```python
@dataclass(frozen=True)
class Need:
    name: str
    kind: str            # "secret" | "variable"

REPO_NEEDS = ("GITOPS_TOKEN", "PACKAGES_READ_TOKEN", "SERVICE_REPOS_READ_TOKEN", "ALERTS_TOKEN", "SYSTEMS_TOKEN", "CI_RUNNER")
RUN_STORE_NEEDS = ("RETRO_GH_TOKEN", "CLAUDE_CODE_OAUTH_TOKEN", "ANTHROPIC_API_KEY")   # the Claude two are alternatives

def kind(name: str) -> str                                   # "variable" for CI_RUNNER, else "secret"
def shape(repo: Path) -> str                                 # declared shape, else detect-shape.sh output, else ""
def is_needed(name: str, repo: Path, host: str, slug: str | None = None) -> bool
def needed(repo: Path, host: str, slug: str | None = None) -> list[Need]   # REPO_NEEDS order, only the needed ones
def run_store_needs() -> list[Need]                          # all three, in that order
def tokens_workflow_shipped(shape: str) -> bool              # templates/<shape>/.github/workflows/tokens.yml exists
```

Conditions (A2, exactly the doctor's existing ones):

| Name | Needed when |
|---|---|
| `GITOPS_TOKEN` | `.platform-app.yml` exists and `ship.gitops_apps(repo)` is not empty |
| `PACKAGES_READ_TOKEN` | `doctor_packages.private_package_sources(repo, owner of slug)` is not empty |
| `SERVICE_REPOS_READ_TOKEN` | `shape(repo) == "gitops-app"` |
| `ALERTS_TOKEN` | gitops-app, an environment polls alerts, and a component names a repo (today's `check_alerts_token` condition) |
| `SYSTEMS_TOKEN` | `shape(repo) == "cluster-gitops"` |
| `CI_RUNNER` | `host` is not `github.com`/`www.github.com` and `.github/workflows/` exists |

### CI side (AC-243.1)

Job env in every template `tokens.yml` (all six repo names, so one template list fits every shape; service-python with the Jinja escape):

```yaml
jobs:
  check:
    env:
      DELIVERED_GITOPS_TOKEN: ${{ secrets.GITOPS_TOKEN != '' }}
      DELIVERED_PACKAGES_READ_TOKEN: ${{ secrets.PACKAGES_READ_TOKEN != '' }}
      DELIVERED_SERVICE_REPOS_READ_TOKEN: ${{ secrets.SERVICE_REPOS_READ_TOKEN != '' }}
      DELIVERED_ALERTS_TOKEN: ${{ secrets.ALERTS_TOKEN != '' }}
      DELIVERED_SYSTEMS_TOKEN: ${{ secrets.SYSTEMS_TOKEN != '' }}
      DELIVERED_CI_RUNNER: ${{ vars.CI_RUNNER != '' }}
```

The run store asset has `DELIVERED_RETRO_GH_TOKEN`, `DELIVERED_CLAUDE_CODE_OAUTH_TOKEN` and `DELIVERED_ANTHROPIC_API_KEY` on its job, and its run line gains `--delivery run-store`. The step env and the run line of the `token-check.sh` step stay as they are.

`cplat tokens check [--delivery repo|run-store]` (default `repo`) prints, before its token lines:

```python
def report(scope: str, repo_dir: Path, host: str, slug: str, env: Mapping[str, str]) -> list[str]
```

- No `DELIVERED_*` key in `env`: `[]`.
- Otherwise one line per need (`needed(repo_dir, host, slug)` for `repo`, `run_store_needs()` for `run-store`), in registry order:
  - `DELIVERED_<NAME>` is `true` (case-insensitive): `<NAME>: delivered`
  - present, any other value: `<NAME>: not delivered`
  - absent: `::warning::<NAME>: this workflow does not report whether it receives <NAME>; run /platform:update`, with no verdict line.
- `host` is the host of `$GITHUB_SERVER_URL`, else of `origin`. `slug` is the holder `tokens check` already resolves.
- The exit code of `tokens check` is unchanged by delivery lines.

```python
def parse_log(text: str) -> dict[str, str]    # NAME -> "delivered" | "not delivered"
```

It matches each log line against `(?:^|\s)([A-Z][A-Z0-9_]*): (not delivered|delivered)\r?$`, so the timestamp and job/step prefixes of `gh run view --log` are allowed. The last match per name wins. Only names in `REPO_NEEDS + RUN_STORE_NEEDS` are kept.

### Doctor side (AC-243.2 to AC-243.5, AC-243.7)

Seams that tests replace (each never raises; `None` = unknown):

```python
def now() -> datetime.datetime                                      # UTC
def last_run(host: str | None, slug: str, workflow: str) -> dict | None   # {"id": int, "created_at": RFC3339} of the newest completed run
def run_log(host: str | None, slug: str, run_id: int) -> str | None
def listed(host: str | None, slug: str, kind: str) -> dict[str, set[str]] | None
    # NAME -> subset of {"repo", "environment", "organization"}; None when the repo-level list cannot be read
    # (organization and environment lists that fail count as empty)
def is_private(host: str | None, slug: str) -> bool | None
def org_plan(host: str | None, owner: str) -> str | None             # `gh api orgs/<owner> --jq .plan.name`; None without admin (A6)
def store_workflow(slug: str) -> str | None                          # the run store's .github/workflows/cplat-tokens.yml text
```

Holders: the repo (`doctor.origin_of(repo)` gives host and slug; workflow `tokens.yml`). It counts only when the repo has `.github/workflows/tokens.yml` or `tokens_workflow_shipped(shape(repo))`. The run store (`runs.configured_repo()`, default host; workflow `cplat-tokens.yml`) counts when one is configured. A holder whose `listed()` is `None` adds no rows.

Per needed and listed name (`<kind>` is `secret` or `variable`, `<date>` the run's `created_at` as UTC `YYYY-MM-DD`, `<slug>` the holder):

| Case | Status | `name` | `detail` | `fix` |
|---|---|---|---|---|
| fresh run (≤ 7 days) says `not delivered` (AC-243.2) | fail | `<kind> <NAME>` | `set but not delivered to workflows (checked <date>)` | DELIVERY_FIX |
| fresh run says `delivered` (AC-243.3) | ok | `<kind> <NAME>` | `delivered to workflows (checked <date>)` | `None` |
| no fresh verdict, a secret listed only at `organization`, `is_private` is `True`, `org_plan` is `"free"` (AC-243.4) | fail | `secret <NAME>` | `organization secret on a private repo; GitHub Free does not deliver it` | DELIVERY_FIX |
| no fresh verdict otherwise (AC-243.5) | warn | `<kind> <NAME>` | `set; delivery not checked since <date \| never>` | RUN_FIX |

- DELIVERY_FIX, secret: `set it as a repo secret (gh secret set <NAME> -R <slug>) or an environment secret, or move the organization to a paid plan when it is an organization secret on a private repo`. Variable: `set it as a repo variable (gh variable set <NAME> -R <slug> --body <value>) or an environment variable, or move the organization to a paid plan when it is an organization variable on a private repo`.
- RUN_FIX: `gh workflow run tokens -R <slug>` when the holder's tokens workflow has a `DELIVERED_` line (the repo: the local `.github/workflows/tokens.yml`; the store: `store_workflow()`). For the repo without such a line, or without the file: `/platform:update`. For the store with a file but no such line: `replace .github/workflows/cplat-tokens.yml in <slug> with the platform's scripts/cplat/assets/workflows/cplat-tokens.yml (cplat runs init leaves an existing file alone)`. For the store without the file: `cplat runs init <slug>`.
- "Fresh verdict": `last_run` is not `None`, `now() - created_at <= 7 days`, `run_log` is not `None`, and `parse_log` names the name.
- `<date>` in the WARN row: the run's date when the newest run's log was read and names the name but the run is older than 7 days. Otherwise `never`. Only one log is read per holder.
- `last_run` and `run_log` run at most once per holder per doctor run. `is_private` and `org_plan` run only when the AC-243.4 case is possible.
- Each delivery row carries the key `delivery` (additive to the `--json` row):
  `{"kind": "secret"|"variable", "name": str, "repo": "<slug>", "state": "delivered"|"not_delivered"|"org_dropped"|"unchecked", "checked": "YYYY-MM-DD"|null, "set_in": ["repo"|"environment"|"organization", ...]}`.
- Placement: a delivery row replaces the row of the same `name`. A name with no row so far (`SYSTEMS_TOKEN`, the run store's secrets) is appended after the other rows.
- `run_checks(repo) = _with_token_issues(doctor_delivery.apply(_all_checks(repo), repo), repo)`. `_with_token_issues` still replaces a row by name with the issue row. It no longer rewrites the detail of a row that has a `delivery` key.
- A name not listed anywhere, or not needed: its row is the one from before this spec (AC-243.7).

### Console (AC-243.6)

- `sources.banner(doctor)` also returns, for each doctor row that has a `delivery` key and a status other than `ok`, `{"piece": row["name"], "detail": row["detail"], "fix": row["fix"]}`. The prerequisite entries stay `{"piece", "fix"}`, in front of the delivery entries.
- `layout._banner` and `console.js applyState` render an entry with `detail` as `<strong>{piece}</strong>: {detail}. fix: {fix}`, the fix through `_fix()`. An entry without `detail` keeps `… is missing. {fix}`. When every entry has `detail`, the heading reads `CI does not receive every secret it needs (/platform:doctor checks it):`. Otherwise it keeps today's heading.
- `GET /api/state` `banner` items gain the optional `detail` field (`layout.py`'s docstring is updated).
