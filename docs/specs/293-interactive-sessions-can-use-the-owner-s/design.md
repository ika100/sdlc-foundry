# Design — 293 Interactive sessions can use the owner's GitHub App

## Decisions

- **A `SessionStart` hook limits the session through `CLAUDE_ENV_FILE`.** The shared plugin's hook runs
  `cplat system github-access session-start`, which appends `export` lines to the file Claude Code sources before every Bash
  command: the `gh` shim of spec 242 first on `PATH`, the git credential helper, the SSH-to-HTTPS rewrite and the `CPLAT_APP_*`
  variables. Nothing the person or Claude types changes (AC-293.4). Runs a session starts (`cplat headless`, the repo sessions of
  `cplat system ship`) get `os.environ` and so inherit the limit; their own `SessionStart` keeps inherited values instead of
  reading the setting again, so a run keeps what its session started with (A5). ADR: [ADR-184](../../adr/184-limited-sessions-route-github-through-the-app.md).
- **One shim and one credential helper for units and sessions, told apart by `CPLAT_APP_PURPOSE`** (`unit` | `session`). The shim
  moves from `dispatch_app.py` to `ghaccess.py`; `dispatch_app.unit_env` first strips a session's limit (`ghaccess.strip_env`),
  then sets the unit's own, so a unit started from a limited session keeps its AC-242.6 reach.
- **SSH remotes are rewritten to HTTPS** inside a limited session (`url.https://github.com/.insteadOf` for `git@github.com:` and
  `ssh://git@github.com/`), so the person's SSH key never passes the limit (A8). `GIT_TERMINAL_PROMPT=0` makes a failed mint fail
  the git call instead of prompting, and the empty `credential.https://github.com.helper` entry drops every inherited helper
  (osxkeychain, `gh auth git-credential`): nothing falls back (AC-293.6, ADR-156).
- **Units and CI ask only for permissions the installation grants** (AC-293.2). `mint` reads the installation's `permissions` from
  the `GET /repos/{o}/{r}/installation` answer it already fetches. The `unit` purpose asks `checks: read` and `actions: read` as
  *optional*, so an old App keeps minting and a new one also lets units read checks in private repos. CI purposes do not change.
  The `session` purpose requires all of AC-293.1; a missing one is `permission missing`.
- **The full login is one helper, `ghaccess.full_login(step)`.** It returns `{"CPLAT_GH_LOGIN": "1"}` (the switch spec 242 gave
  the shim) and, in a limited session only, prints `using your full GitHub login: <step>` to stderr once per step and process.
  The credential helper now honours `CPLAT_GH_LOGIN=1` by handing the request to the real `gh auth git-credential`, so a
  full-login push works. Each of the seven steps of AC-293.7 calls it at exactly one place per call site (table below); every
  other call keeps the App token.
- **"Open a pull request in the cluster repo that lists the system" covers every call `clusterops`/`clusterrepo` make to that
  cluster repo** (find it by topic, read `cluster.yaml`, clone, push the branch, list/open/edit the PR). Finding and reading the
  cluster repo are part of opening the PR there; the cluster repo is outside the system (A6), so with the App token the step
  could not even start. `full_login_for(slug, step)` is a no-op for a slug inside the session's repos.
- **The update push is detected from the diff**, not from a flag: a push by `cplat pr open` or `cplat fleet update` whose branch,
  compared with `origin/<base>`, changes `.platform-version` and a file under `.github/workflows/`, is the `/platform:update`
  push of AC-293.7. Any other push keeps the App token, so a hand-written workflow change is refused by GitHub (AC-293.8).
- **The setting is a JSON file next to the App keys**, `${XDG_CONFIG_HOME:-~/.config}/sdlc-foundry/github-access.json`, keyed by
  the system repo slug, holding the repos checked at `limited` time (A4). A component repo finds its system through the first
  slug of `.platform-app.yml`; its own slug joins the repos, so a component added after `limited` works once it is selected.
  A system repo session also adds the components of its working tree's `system.yaml`.
- **The session start never touches the network.** It only reads the setting; a broken App shows on the first `gh` or `git`
  call with the AC-242.4 line (AC-293.6). `cplat system github-access limited` is where the App is checked.
- **Doctor skips the credential-list check when GitHub refuses the list** (`doctor_delivery.listed` returns `None`), which is
  what a limited session's token gets (no `secrets`/`variables` permission); the live mint still decides the row. Without this,
  `cplat component ship start` would refuse every limited session (AC-293.4).
- **`setup` checks permissions after the installation.** It compares `GET /app` and the installation's `permissions` with
  `APP_PERMISSIONS`; a gap opens the App's permissions page once, names the missing ones and the installation page to accept
  them, and polls the installation up to 10 minutes (AC-293.1). A gap that stays is one failed line; the selection still runs.
- **A rerun or cancel GitHub refuses in a limited session is said, not hidden.** `Actions: read` cannot rerun or cancel runs, so
  `cplat pr wait` prints the refusal with the command to run outside the session and judges the check as it stands. This is the
  open decision of the report: granting `Actions: write` would remove it, and AC-293.1 fixes `read`.
- Departs from note "Test it early in a private repo with the permissions of AC-293.1": the build cannot create a private repo and
  an App unattended, so the probe is a `human_steps` entry and t1's first bullet when the coder's host holds an App key; a
  failing probe (for example, commit statuses missing from `gh pr checks`) stops the build with a BLOCKER, as the note asks.

## Modules

| Module | Responsibility | New / changed |
|---|---|---|
| `scripts/cplat/ghapp.py` | `APP_PERMISSIONS` + checks/actions read; purpose `session`; `mint(..., optional=)`; `Token.granted`; `AppError.missing`; purpose from `CPLAT_APP_PURPOSE`; credential helper honours `CPLAT_GH_LOGIN` | changed (t1) |
| `scripts/cplat/ghaccess.py` | setting store, `cplat system github-access limited\|full\|show\|session-start`, shim, `session_env`, `strip_env`, `full_login*`, `update_push_step`, `KEEP_ENV` | new (t3) |
| `scripts/cplat/cplat.py` | `"github-access": ("ghaccess", [])` under `system` | changed (t3) |
| `scripts/cplat/core.py` | `repo_env` keeps `ghaccess.KEEP_ENV` (t3); `gh_login` uses `full_login` (t6) | changed |
| `plugins/shared/hooks/hooks.json` (+ versions, README) | `SessionStart` entry | changed (t3) |
| `scripts/cplat/dispatch_app.py` | shim from `ghaccess`, `strip_env` first, `CPLAT_APP_PURPOSE=unit`, `CPLAT_REAL_GH` | changed (t4) |
| `scripts/cplat/ghapp_setup.py` | permissions step; `gh` seam with the full login | changed (t2) |
| `scripts/cplat/doctor_app.py` | warn row for missing checks/actions; unreadable credential lists | changed (t5) |
| `runs_store.py`, `feedback.py`, `autoissue.py`, `newsvc.py`, `core.py` | full-login steps: run store, platform issue, repo create/protection, login name | changed (t6) |
| `clusterops.py`, `clusterrepo.py` | full-login step: cluster PR, cluster repo creation | changed (t7) |
| `pr_open.py`, `fleet_pr.py` | full-login step: update push | changed (t8) |
| `ship.py` | refused rerun/cancel line | changed (t10) |
| `docs/unattended-delivery.md`, changelog fragment | guide section | changed (t9) |

## Contract

### Permissions (`ghapp`)

```python
APP_PERMISSIONS = {"contents": "write", "pull_requests": "write", "issues": "write", "metadata": "read",
                   "checks": "read", "actions": "read"}            # the manifest's default_permissions (AC-293.1)
NEW_PERMISSIONS = {"checks": "read", "actions": "read"}            # what an App from before spec 293 may lack
PURPOSES["session"] = Purpose("(interactive session)", {"contents": "write", "pull_requests": "write", "issues": "write",
                                                         "checks": "read", "actions": "read"})
UNIT_OPTIONAL = NEW_PERMISSIONS                                    # asked by `unit` only when granted

@dataclass(frozen=True)
class Token: value; expires_at; repos; permissions; granted: dict[str, str] = {}   # granted = the installation's permissions

class AppError(Exception): reason; repo; missing: dict[str, str] = {}              # filled for "permission missing"

def mint(app_id, pem, repos, permissions, *, holder, optional: dict[str, str] | None = None) -> Token
def missing_permissions(granted: dict[str, str], wanted: dict[str, str]) -> dict[str, str]   # "write" satisfies "read"
def installation_permissions(app: StoredApp, repo: str) -> dict[str, str]                   # AppError on failure
```

`mint` order stays as in spec 242, with one step added before the POST: the first repo's installation answer gives `granted`;
`missing_permissions(granted, permissions)` not empty raises `AppError("permission missing", holder, missing=...)` without a
POST; `optional` keys with a level `granted` satisfies are added to the request, the others dropped silently. A 422 on the POST
stays `permission missing`. `error_line` is unchanged (AC-242.4).

`cplat platform app token --purpose session --print` and `git-credential get` read `CPLAT_APP_OWNER`, `CPLAT_APP_REPOS`,
`CPLAT_APP_CACHE` like `unit`; which of the two is used comes from `--purpose` for `token` and from `CPLAT_APP_PURPOSE` (default
`unit`) for `git-credential`. `git-credential get` with `CPLAT_GH_LOGIN` set runs `$CPLAT_REAL_GH auth git-credential get` with
the same stdin and relays its stdout and exit code; without `CPLAT_REAL_GH` it exits 1 with
`git credential: CPLAT_GH_LOGIN is set but the real gh is unknown`.

### Shim (`ghaccess.write_shim(env) -> Path`, shared by units and sessions)

`${XDG_CACHE_HOME:-~/.cache}/sdlc-foundry/gh-app-shim/gh`, 0755, written atomically when its text differs:

```sh
#!/bin/sh
if [ -z "$CPLAT_GH_LOGIN" ]; then GH_TOKEN="$(<cplat cmd> platform app token --purpose "${CPLAT_APP_PURPOSE:-unit}" --print)" || exit 1; export GH_TOKEN; fi
exec <absolute path of the real gh> "$@"
```

### Session environment (`ghaccess.session_env(system, owner, repos, env) -> dict[str, str]`)

| variable | value |
|---|---|
| `CPLAT_GH_ACCESS` | `limited:<system>` (`full` when the system's setting is full) |
| `CPLAT_APP_OWNER` | owner of the system repo |
| `CPLAT_APP_PURPOSE` | `session` |
| `CPLAT_APP_REPOS` | comma list: system repo, components, the session's own repo; deduplicated, in that order |
| `CPLAT_APP_CACHE` | `${XDG_CACHE_HOME:-~/.cache}/sdlc-foundry/github-access/<owner>--<system repo name>.json` |
| `CPLAT_REAL_GH` | absolute path of the real `gh` (PATH without the shim dir) |
| `PATH` | shim dir first, once |
| `GIT_TERMINAL_PROMPT` | `0` |
| `GIT_CONFIG_COUNT` + `GIT_CONFIG_KEY_<n>`/`VALUE_<n>` | base + 4: `credential.https://github.com.helper` = `` ; same key = `!<cplat cmd> platform app git-credential`; `url.https://github.com/.insteadOf` = `git@github.com:`; same key = `ssh://git@github.com/` |

`ghaccess.SESSION_GIT = ((key, value), ...)` lists these four pairs. `strip_env(env)` removes `CPLAT_GH_ACCESS`,
`CPLAT_APP_*`, `CPLAT_REAL_GH`, `GIT_TERMINAL_PROMPT` when it is `0`, the shim dir from `PATH`, and every
`GIT_CONFIG_KEY_n/VALUE_n` pair equal to one of `SESSION_GIT`, renumbering the rest and `GIT_CONFIG_COUNT`.
`KEEP_ENV = ("CPLAT_GH_ACCESS", "CPLAT_APP_OWNER", "CPLAT_APP_PURPOSE", "CPLAT_APP_REPOS", "CPLAT_APP_CACHE", "CPLAT_REAL_GH")`
survive `core.repo_env`, so a repo's own commands stay limited instead of failing with `key missing`.

### Setting (`github-access.json`, dir 0700, file 0600)

```json
{"systems": {"<owner>/<system repo>": {"system": "<name>", "access": "limited" | "full", "owner": "<owner>",
                                        "repos": ["<owner>/<repo>", ...], "set_at": "<ISO-8601 UTC>"}}}
```

Keys are lower-case slugs. A slug without an entry is `full` (AC-293.3). `<name>` is `clusterops.systems_of(repo)` joined by
`, ` (one name in practice).

### `cplat system github-access`

```
cplat system github-access limited|full|show [--repo-dir .]
cplat system github-access session-start                       (the hook; not for people)
```

- Outside a system repo (no `applications/*/system.yaml`): stderr `cplat system github-access runs in a system repo`, exit 2.
- `limited`: repos = `[holder, *ghapp.repos_for("service-repos", repo)]`. It mints once with `PURPOSES["session"]` for them, then
  writes the entry and prints, exit 0:
  ```
  GitHub access: limited to system <system> for sessions started from now on
  repos: <owner/name>, <owner/name>, ...
  ```
  On failure nothing is written, stdout has exactly one line, exit 1:
  `GitHub access of system <system> stays <full|limited>: <reason>; fix: cplat platform app setup in <system slug>`, where
  `<reason>` is one of `no key of <owner>-cplat on this machine` | `<owner>-cplat is not installed on <owner>` |
  `<repo> is not selected by <owner>-cplat` | `<owner>-cplat rejected the key` | `<owner>-cplat lacks <perm>=<level>, ...` |
  `network error` | `GitHub answered HTTP <n>`. A component of another owner gives
  `GitHub access of system <system> stays <...>: <repo> belongs to another owner than <owner>; one GitHub App serves one owner`.
- `full`: writes `access: full`, prints `GitHub access: full for system <system> for sessions started from now on`, exit 0.
- `show`: prints `GitHub access of system <system>: limited` (+ `repos: ...`) or `... : full` (`full (never set)` without an
  entry), then `this session: limited to system <s>` or `this session: full`, exit 0.
- `session-start`: exit 0 always, never a network call. Finds the system slug (the repo itself when it is a system repo, else the
  first slug of `.platform-app.yml`); none, or no entry: prints nothing. When `CPLAT_GH_ACCESS` is already in the environment the
  inherited `CPLAT_*`, `PATH` and `GIT_CONFIG_*` values are written again unchanged. Otherwise `session_env` of the entry. It
  appends `export` lines (shell-quoted; `PATH` with a `case` guard so it is added once) to `$CLAUDE_ENV_FILE`. For a limited
  session stdout is one JSON object:
  ```json
  {"systemMessage": "GitHub access: limited to system <system>",
   "hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": "GitHub access: limited to system <system>. gh and git reach only <repos>; a call to another repo fails with GitHub's own error and must not be repeated another way."}}
  ```
  Without `CLAUDE_ENV_FILE`: `{"systemMessage": "GitHub access: NOT limited: this Claude Code gives hooks no CLAUDE_ENV_FILE; update Claude Code"}`.

Hook (`plugins/shared/hooks/hooks.json`, `SessionStart`, after the devbox entry, timeout 30):
`[ -n "$CPLAT_GH_ACCESS" ] || [ -f "${XDG_CONFIG_HOME:-$HOME/.config}/sdlc-foundry/github-access.json" ] || exit 0; exec "${CLAUDE_PLUGIN_ROOT}/bin/cplat" system github-access session-start`.

### Full login (`ghaccess`)

```python
def limited() -> str | None                                     # the system of CPLAT_GH_ACCESS=limited:<s>, else None
def full_login(step: str) -> dict[str, str]                     # {"CPLAT_GH_LOGIN": "1"}; prints the line when limited()
@contextmanager
def full_login_scope(step: str) -> Iterator[None]               # os.environ["CPLAT_GH_LOGIN"]="1" for the block, then restored
@contextmanager
def full_login_for(slug: str, step: str) -> Iterator[None]      # no-op when slug is in CPLAT_APP_REPOS or not limited()
def update_push_step(repo: Path, base: str, branch: str, slug: str) -> str | None   # the step text, or None
```

stderr line, once per step text and process: `using your full GitHub login: <step>`.

| AC-293.7 step | step text | call site |
|---|---|---|
| create a repo, set its branch protection | `create repo <slug>`, `set branch protection of <slug>` | `newsvc.py` (create, topic, protection), `clusterrepo.create` |
| set up the App, selection, credentials | `set up the GitHub App <owner>-cplat` | `ghapp_setup.gh` seam (whole run) |
| push a `/platform:update` branch with workflow files | `push the platform update branch <branch> of <slug>` | `pr_open` push, `fleet_pr` push, when `update_push_step` answers |
| open a PR in the cluster repo listing the system | `open a pull request in the cluster repo <slug>` | `clusterops` (`cluster_repos`, `cluster_yaml`, `clone`, `Target` GitHub methods), `clusterrepo._pr` |
| read the person's login name | `read your login name` | `core.gh_login` |
| file an issue in the platform repo | `file an issue in <platform slug>` | `feedback.create_issue`, `autoissue.gh` when the platform host is set |
| read or write the private run store | `use the run store <slug>` | `runs_store.gh` |

### Setup permissions step (`ghapp_setup`)

After `installation:` and before the repo lines it prints one line:
`permissions: contents=write, pull_requests=write, issues=write, metadata=read, checks=read, actions=read` when the installation
grants them all. Otherwise it prints
`permissions: <owner>-cplat lacks <perm>=<level>, ...; grant them at <settings url>/permissions, then accept them at <installation url>`,
opens `<settings url>/permissions` once (only when `GET /app` lacks them; else the installation url), polls the installation
every 5 s for 10 minutes, and on success prints the granted line. When the gap stays, the line is
`permissions: failed: <owner>-cplat lacks <perm>=<level>, ...; fix: grant them at <settings url>/permissions, accept them at <installation url> and run cplat platform app setup again`,
the selection still runs, and the exit is 1. Every `gh` call of the run carries `full_login("set up the GitHub App <owner>-cplat")`.

### Doctor (`doctor_app.check_app`)

- `listed` answering `None` for both lists: the credential check is skipped; the live mint decides.
- With the host key and a passing mint, `missing_permissions(token.granted, NEW_PERMISSIONS)` not empty gives
  `{"status": "warn", "name": "github app", "detail": "<app> lacks checks=read, actions=read, which limited GitHub access needs", "fix": "cplat platform app setup in <setup slug>"}`.
- Without the key, `gh api apps/<app>` (`.permissions`) decides the same warning; an unreadable answer adds nothing.
- `ship start` keeps refusing only on `fail` (AC-293.2).

### Refused reruns (`ship.py`)

Each `gh run rerun` / `gh run cancel` whose exit is non-zero with `HTTP 403` in its output prints, while `ghaccess.limited()`:
`  rerun    refused: the GitHub App of a limited session may only read CI runs; run it outside the session: gh run rerun <id> -R <slug>`
(`cancel` likewise). The wait goes on as when a rerun did not start.
