# Design — 298 Unattended runs refresh stale gate samples

## Decisions

- **One `cplat` command does the whole refresh** (A1): `cplat platform gate-samples refresh` decides between nothing,
  restamp and capture, and for a capture renders, creates, pushes, waits, captures, commits and removes. It calls
  `scripts/gate-samples.py` (unchanged CLI) for the capture and the restamp, so the scrub and the manifest stay in one place.
  ADR: [docs/adr/188-gate-samples-captured-in-a-throwaway-repo.md](../../adr/188-gate-samples-captured-in-a-throwaway-repo.md).
- **The resumable wait is the existing detached wait of spec 202** (note "a wait that a unit can resume"): the refresh,
  `component build resolved` and `component build replan-land` join `waitdetach.WAIT_COMMANDS`. Under `cplat headless` they
  run in their own process group, the caller leaves after 540 s with `TIMEOUT:`, and the same argv follows the child. The
  command itself blocks up to its 90-minute limit; no new exit code for "still running".
- **The account and the runner are a personal setting**, `gate_capture` in `${XDG_CONFIG_HOME:-~/.config}/sdlc-foundry/settings.yml`
  (never the project file, because they name an account). The person enters the account and runner of spec 255's private
  capture there once (A11).
- Departs from note "Find out which account and runner spec 255 used before the design": the repo records neither name
  (spec 255 says only "a temporary private repo" of an organization on GitHub Free), and a committed name would put the
  account into the repo; the setting holds them, and the 15-minute runner wait reports a runner that does not serve the
  private repo (the problem spec 236 met).
- **Every job runs on the capture runner** through the template's own switches: the repo variables `CI_RUNNER=<runner>` and
  `CI_DOCKER_MATRIX=<docker_matrix>` are set before the first push. All three workflows (`ci.yml`, `specs.yml`,
  `tokens.yml`) take `vars.CI_RUNNER`; `docker` takes the matrix.
- **The main run reuses the pull request's image** (A3): bootstrap commit to `main` (its run is cancelled at once), a
  branch with one code comment, a PR, its green run, a local `git merge --no-ff` pushed to `main` as `sample
  <dev@example.invalid>` (no person's name in `commit.json`; the trees match, so `reuse` takes the PR's image), the main run's
  view saved while it is `queued` or `in_progress`, then tag `v0.1.0` on main's commit and its run.
- **Images are removed before their repository.** GHCR packages outlive the repository that published them. When an image
  cannot be removed the repository is kept, because its marker is what lets the next refresh find both (A6, AC-298.4).
- **A capture that passes 90 minutes, or a GitHub call that fails mid-capture, exits 3** (`cannot capture here`), not 1:
  neither proves a defect of the branch. Exit 1 is kept for a failed CI job and for a sample that still names the account.
- **The person's login goes through `ghaccess.full_login(step)`** (ADR-184), passed as `env=` to each of the refresh's own
  subprocesses, never put into `os.environ`; every other call of the unit keeps the App token (AC-298.7).
- **The build hooks live in code** (note "prompts are 20 bytes below their size limit"): `build schedule` runs the check,
  `build resolved` runs the refresh or the stop. Their output lines say what to do next; no prompt changes.
- **Samples the capture does not produce keep their content** and get the current workflow hash with a recorded reason: the
  two run-store records (A2) and, when the main run finished before a view in progress could be read, that view.
- **The stale message names both commands** (note): `cplat platform gate-samples refresh` first, then today's
  `uv run scripts/gate-samples.py capture …`, so AC-236.7's tests that look for the latter keep passing.

## Modules

| Module | Responsibility | New / changed |
|---|---|---|
| `scripts/cplat/gate_refresh.py` | CLI `platform gate-samples refresh|leftovers`; decide (fresh, restamp, capture); render; run the capture through `gate_capture_gh`; call `scripts/gate-samples.py capture`; commit; signals and the 90-minute limit; library `refresh()` and `check()` | new |
| `scripts/cplat/gate_capture_gh.py` | every GitHub step: preflight, repo with marker, variables, push, PR, run waits (15-minute runner wait), failed-job log, tag, image and repo removal, leftovers | new |
| `scripts/cplat/build_gate.py` | the build's hooks: `at_schedule` (check, person's step) and `after_task` (refresh or stop once) | new |
| `scripts/cplat/settings.py` | `gate_capture()` reads and validates the personal `gate_capture` key | changed |
| `scripts/gate-samples.py` | capture: no run store needed (A2), kept samples restamped, scrub of the lower-case owner, `check` message names the refresh | changed |
| `tests/cplat/gate_samples.py` | `RECAPTURE` names the refresh and the capture command | changed |
| `scripts/cplat/gate_restamp.py` | `restamp(..., message=COMMIT_MESSAGE)` takes the commit subject | changed |
| `scripts/cplat/land_replan.py` | AC-298.9: `_settle` and `after_task` call `gate_refresh.refresh`; stop only on exit 3 | changed |
| `scripts/cplat/buildcmd.py` | `schedule` prints `build_gate.at_schedule`; `resolved` runs `build_gate.after_task` after `land_replan.after_task` | changed |
| `scripts/cplat/cplat.py` | `platform gate-samples` → `gate_refresh` | changed |
| `scripts/cplat/waitdetach.py` | three `WAIT_COMMANDS` entries | changed |

## Contract

### Setting

```yaml
# ${XDG_CONFIG_HOME:-~/.config}/sdlc-foundry/settings.yml (personal file only; the project file may not have the key)
gate_capture:
  owner: <account>            # organization or user that owns the temporary repos (required)
  runner: <runner label>      # self-hosted runner label every job runs on (required)
  docker_matrix:              # optional; default [{arch: amd64, runner: <runner>}]
    - {arch: amd64, runner: <label>}
    - {arch: arm64, runner: <label>}
```

`settings.gate_capture() -> dict | None`: `None` when the key is missing; `PlatformError` naming the file when `owner` or
`runner` is not a non-empty string or `docker_matrix` is not a list of `{arch, runner}` string maps; a `gate_capture` key in
`.platform-settings.yml` is an error ("names an account: move it to the personal settings file").

### `cplat platform gate-samples refresh [--check] [--since REF] [--reason TEXT]`

Runs in the platform repo (`gate_restamp.applies(repo)`, else exit 2 `ERROR: … runs in the platform repo`). Steps:

1. `scripts/gate-samples.py check` exit 0 → print `gate samples match <workflow>: nothing to refresh`, exit 0 (AC-298.2).
2. `since` = `--since`, else the newest commit (`git log --format=%H -- <workflow>`) whose workflow blob's sha256 equals the
   manifest's `template_sha256`. `reason` = `--reason`, else `refresh on <branch>: the change since <short> touches no scan,
   upload or artifact line`. With a `since`, `gate_restamp.restamp(repo, since, reason, message="chore(gates): restamp the
   gate samples (spec 298)")`: accepted → print its `RESTAMPED …` line, exit 0 (AC-298.2). No `since` or refused → 3.
3. Preflight (below); failure → exit 3. `--check` stops here: exit 0 with `a capture is possible here: <owner>, runner
   <runner>` (`--check` skips steps 1–2 and never creates anything).
4. Remove leftovers older than 3 hours (AC-298.4), each printed `removed leftover <owner/name> (<age>)`.
5. Capture (below). Success → copy the samples and `manifest.yml` into `tests/cplat/fixtures/gates/`, `git add` them,
   `git commit -s -m "chore(gates): capture the gate samples (spec 298)" -- <those paths>` with `core.git_identity(repo)`,
   print `captured <n> gate samples; the repository <owner/name> is removed`, exit 0.

Exit codes and their one line (stdout, the last line of the run):

| Exit | Line | When |
|---|---|---|
| 0 | as above | fresh, restamped, captured (`--check`: possible) |
| 1 | `capture failed: job "<job name>" failed in <owner/name>; log: <path>` | a CI job of the PR, main or tag run concluded other than `success`/`skipped` (AC-298.5); the log of `gh run view <id> --log-failed` is kept at `<git common dir>/cplat-gate-capture/<name>/<run kind>-<run id>.log` |
| 1 | `capture failed: samples still name the account or a person: <sample names>` | the scrub left a word (gate-samples.py exit 1) |
| 2 | `ERROR: …` | usage, not the platform repo, uncommitted changes under `tests/cplat/fixtures/gates/` |
| 3 | `cannot capture here: <reason>; a person runs: cplat platform gate-samples refresh` | preflight failed, no runner took the first job within 15 minutes, the 90-minute limit passed, a GitHub call failed mid-capture (AC-298.6) |

On exit 1 and 3 the committed samples are unchanged: the capture writes into a temporary copy of the gates folder.

Reasons (exact phrases, `<…>` filled in): `no account set for captures (gate_capture.owner in <settings file>)`;
`no self-hosted runner set for captures (gate_capture.runner in <settings file>)`; `gh is not installed`;
`copier is not installed`; `devbox is not installed`; `GitHub is not reachable: <error>`; `your GitHub login lacks the
scopes <scopes> (gh auth refresh -h github.com -s <scopes>)`; `your login may not create private repositories in <owner>`;
`your login may not remove repositories in <owner>`; `no runner "<runner>" took a job of <owner/name> within 15 minutes`;
`the capture passed its time limit of 90 minutes at <step>`; `a GitHub call failed at <step>: <error>`.

Removal (AC-298.3): on every exit after the repository was created (success, exit 1, exit 3, `SIGINT`, `SIGTERM`, the
limit) `gate_capture_gh.remove(owner, name)` runs before the process exits: images first, then the repository. A failure
prints `WARNING: left in GitHub: <owner/name>[ and its image ghcr.io/<owner>/<name>]; remove it: cplat platform gate-samples
leftovers --remove <owner/name>` and does not change the exit code (A6). `SIGINT`/`SIGTERM` exit 130/143 after the removal.

Full login (AC-298.7): before the first GitHub call the refresh prints `using your full GitHub login: capture gate samples in
<owner>/<name>` (stdout; in a limited session `ghaccess.full_login` prints the same text to stderr instead, so it appears
once). `--check` prints `using your full GitHub login: check gate sample captures in <owner>`, `leftovers` prints
`using your full GitHub login: list gate sample captures in <owner>`. Every `gh`, `git push` and `gate-samples.py capture`
subprocess of the refresh gets `env={**os.environ, **ghaccess.full_login(step)}`; `os.environ` is never changed. Error text
taken from `gh` is masked (`gh[opsu]_\w+`, `github_pat_\w+` → `***`).

### Preflight (`gate_capture_gh.preflight(cfg) -> str | None`, the reason or None)

In this order, the first failure wins: setting present (owner, runner); `gh`, `copier`, `devbox` on PATH;
`gh api -i user` succeeds (else "not reachable"); its `X-OAuth-Scopes` header contains `repo`, `workflow`, `delete_repo`,
`delete:packages` and `read:packages` or `write:packages` (no header, a fine-grained token, counts as lacking them all);
owner equals the login, or `gh api user/memberships/orgs/<owner>` is `state: active` and either `role: admin` or the
org's `members_can_create_private_repositories` (resp. `members_can_delete_repositories`) is true. The runner's presence is
not read (listing org runners needs `admin:org`); the 15-minute wait covers it.

### Repository

- Name `gate-capture-<YYYYMMDD>t<HHMMSS>z-<id>`, `<id>` 6 lower-case hex; pattern
  `^gate-capture-\d{8}t\d{6}z-([0-9a-f]{6})$`.
- Created with `gh repo create <owner>/<name> --private --description "cplat-gate-capture:<id>"`: the marker is written in
  the creating call. A leftover is a repo whose name matches the pattern **and** whose description is exactly
  `cplat-gate-capture:<id>` with the same `<id>`; anything else is never listed or removed (AC-298.4).
- Render: `git archive HEAD templates/service-python` extracted to a temp dir, then `copier copy --trust --defaults
  --data project_name=svc --data github_org=<owner> <tmp>/templates/service-python <work>` (the template's tasks commit the
  bootstrap). `project_name=svc` keeps the module name out of the samples.
- Variables: `gh variable set CI_RUNNER` and `CI_DOCKER_MATRIX` (JSON of `docker_matrix`) before the first push.
- Waits poll every 15 s. The first job of the PR run not started within 15 minutes → exit 3 (after the removal).
- Images: package `<name>` (container) of the owner, `DELETE /orgs/<owner>/packages/container/<name>` or, for the login's
  own account, `DELETE /user/packages/container/<name>`; a 404 counts as removed.

### `cplat platform gate-samples leftovers [--json] [--remove <owner/name>]`

Lists every leftover of `gate_capture.owner`: one line `<owner/name>  <age>  images: <n>` (age like `3h12m`, from
`created_at`), or `no leftover gate capture repositories in <owner>`; exit 0. `--json`: `[{"repo": str, "created_at":
RFC3339, "age_minutes": int, "images": [str]}]`. `--remove <owner/name>`: removes that one leftover at any age (exit 1 with
`not a gate capture leftover: <owner/name>` when the pattern or the marker does not match). The refresh calls
`gate_capture_gh.remove_leftovers(owner, older_than=timedelta(hours=3))` without asking (A10). Without a setting: exit 3
with the `cannot capture here` line.

### Library

```python
# gate_refresh.py
@dataclass
class Outcome:
    code: int          # 0, 1 or 3, as the CLI
    lines: list[str]   # the lines the CLI prints, the outcome line last
    reason: str = ""   # exit 3: the <reason>

def refresh(repo: Path, *, since: str | None = None, reason: str | None = None) -> Outcome
def check(repo: Path) -> Outcome          # preflight only; never creates anything
def capture(repo: Path, cfg: dict) -> Outcome   # seam: steps 4-5; tests replace it
WORKFLOW = "templates/service-python/.github/workflows/ci.yml"
LIMIT = timedelta(minutes=90); RUNNER_WAIT = timedelta(minutes=15); LEFTOVER_AGE = timedelta(hours=3)
```

### Build (AC-298.8)

"A task that changes the workflow" is a plan task (no `repo:`) whose `files` lists `WORKFLOW`. Everything below applies
only in the platform repo and only when the spec has such a task. State: `<git common dir>/cplat-gate-capture.json`,
`{"<spec id>": {"run": <run id>, "possible": bool, "reason": str, "stopped_for": <workflow sha256> | null}}`.

- `cplat component build schedule <id>`: once per spec and run, `gate_refresh.check(repo)`; then one line after the table:
  - possible: `gate samples: a capture is possible here; the build refreshes them after <task ids> without asking`
  - not: `PERSON STEP: cannot capture here: <reason>; a person runs: cplat platform gate-samples refresh (the build goes on
    and stops for it once after the last task)`, also `runs.add_to(run_id, "person_steps", {"step": "gate samples capture",
    "reason": <reason>, "at": <iso>})`.
- `cplat component build resolved <id> <task>`, after `land_replan.after_task` returned 0: when no task that changes the
  workflow is undone, and either `<task>` changes it or every task is done, and `gate-samples.py check` fails:
  `gate_refresh.refresh(repo)`. Then
  - 0 → its lines, exit 0;
  - 1 → its lines and `DEFECT: the template CI fails on this branch; fix it in the task that changed <workflow>
    (<task ids>), then run cplat component build resolved <n> <task> again`, exit 1 (AC-298.5: a branch defect, cause
    `code` if it is escalated);
  - 3 with an undone task → its lines and the `PERSON STEP:` line, exit 0;
  - 3 with every task done → stop once: in a ship of this spec `ship.escalate(repo, "<the cannot capture line> in <worktree>",
    "environment")`; print `STOPPED: <the same reason>`, record `stopped_for`, exit 4. A resumed run whose samples match
    goes on (the check passes); a later workflow change that the restamp refuses stops again.

### Land re-plan (AC-298.9, replaces AC-266.9)

`land_replan._settle` and `land_replan.after_task` call `gate_refresh.refresh(repo, since=base, reason=_restamp_reason(...))`
in place of `gate_restamp.restamp`. Exit 0 → as today (`SETTLED:` / its lines, `restamp` key cleared). Exit 3 → reset to
`pre` (settle only) and `_stop(repo, "<pr> conflicts with main in <manifest>: cannot capture here: <reason>")`, exit 4.
Exit 1 → `_settle`: reset to `pre`, land re-plan stays `pending`, print the capture line and `DEFECT: … then run cplat
component build replan-land <n> again`, exit 1; `after_task`: `restamp` key kept, `DEFECT: … then run cplat component build
resolved <n> <task> again`, exit 1. No task is reopened for the manifest, as before.
