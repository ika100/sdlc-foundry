# Design — 242 CI and the dispatcher authenticate with a GitHub App instead of personal tokens

## Decisions

- **cplat mints every installation token itself; no `actions/create-github-app-token`.** One module (`ghapp.py`) serves CI steps,
  the daily token check, doctor and the dispatcher, so the four failure reasons are told apart in one place and the error line of
  AC-242.4 is exact. The action prints its own errors and can't classify them. CI reaches the module the way the token check and
  the alert poll already do: a template script fetches the platform at the repo's `ref:` and runs `cplat` (`scripts/app-token.sh`).
- **RS256 is signed in pure Python** (PEM/DER parse, EMSA-PKCS1-v1_5 with SHA-256, `pow(m, d, n)`). There's no new Python package
  (cplat's inline deps stay `pyyaml`, `ruamel.yaml`), no `openssl` binary on self-hosted runners, and the key is never written
  to a temp file. Timing side channels don't matter on a one-shot CI runner.
- **One registry of purposes** (`ghapp.PURPOSES`) maps each replaced secret to its repos and permissions. The token step, setup's
  selection, the token check's probes and doctor's permission check all read it, so the five cases of AC-242.3 are listed in one
  place.
- **The App switch in a workflow is `vars.PLATFORM_APP_ID != ''`.** A mint step runs only then, and the step that used the token
  takes `steps.app.outputs.token` in that case and the old secret otherwise. A failed mint fails the job, so nothing falls back
  (A6). A repo without the variable runs exactly as before (AC-242.5).
- **The dispatcher hands a unit a `gh` shim and a git credential helper, never a fixed `GH_TOKEN`.** An environment variable
  can't be renewed inside a running process. The shim and the helper ask `cplat platform app token --purpose unit --print`,
  which answers from a per-unit cache and mints again when less than 10 minutes are left (AC-242.6). Commits keep the person's
  `user.name`/`user.email` and `-s`, because only credentials change.
- **gh calls to the run store, the platform repo and `gh api user` keep the person's login** (`CPLAT_GH_LOGIN=1` skips the
  shim). The owner's App can't reach those repos (the spec's non-goal for `RETRO_GH_TOKEN`), and `/user` refuses installation
  tokens. Everything the unit does in its own repo and gitops-app goes through the App.
- **Setup also selects the private release-asset wheel repos** that the component repos' `pyproject.toml` name. AC-242.3 mints
  for them, so they must be selected; AC-242.2 adds and never removes, which this keeps.
- **Wheels reach uv through `~/.netrc`** (`machine github.com login x-access-token password <token>`), and the image build gets
  the same file as the BuildKit secret `netrc`. Risk: the build must check first, against one private release asset, that
  github.com accepts the installation token on a `releases/download` URL. If it doesn't, the wheels task (t8) stops with a
  BLOCKER and every other task stands.
- **Doctor's credential check reuses spec 243.** Presence comes from `doctor_delivery.listed()`, and delivery comes from the
  `DELIVERED_PLATFORM_APP_*` lines of the tokens run, so there's no second delivery test (note in spec 243). `PLATFORM_APP_*`
  are separate needs (`secret_needs.APP_NEEDS`), counted only in App mode. That leaves `REPO_NEEDS` and AC-243.1 unchanged.
- **Doctor without the key on this host** reads the open App issues of the daily token check for "not selected", "key rejected"
  and "permission missing". With the key stored, it checks live.
- ADR: one decision that outlives this feature: *a GitHub App per owner mints short-lived CI and dispatcher tokens through cplat,
  and personal tokens remain only for GitHub Packages registries*. It is created with `cplat adr add github-app-mints-platform-tokens`
  (see the architect's report).
- Consequence, accepted: the App has no `workflows` permission (AC-242.1 fixes the set). A dispatched unit whose push changes the
  repo's own `.github/workflows/` is refused by GitHub, and the unit escalates as for any failed push.

## Modules

| Module | Responsibility | New / changed |
|---|---|---|
| `scripts/cplat/ghapp.py` | JWT, installation lookup, mint, reasons, `PURPOSES`, host key store, token cache, CLI `cplat platform app token\|git-credential`, dispatch to setup | new (t1) |
| `scripts/cplat/ghapp_setup.py` | `cplat platform app setup`: manifest flow, install, selection, repo credentials, report | new (t2) |
| `scripts/cplat/cplat.py` | `"app": ("ghapp", [])` under `platform` | changed (t1) |
| `scripts/cplat/dispatch_app.py` | unit env: shim, credential helper, cache path | new (t3) |
| `scripts/cplat/dispatch_units.py` | `spawn`, `spawn_land` pass `dispatch_app.unit_env(...)` | changed (t3) |
| `scripts/cplat/runs_store.py`, `feedback.py`, `core.py` (`gh_login`) | set `CPLAT_GH_LOGIN=1` on their gh subprocesses | changed (t3) |
| `scripts/cplat/tokens.py` | App probes in `check`, App issues, `open_app_issues` | changed (t4) |
| `scripts/cplat/secret_needs.py`, `delivery.py`, `doctor_delivery.py` | `APP_NEEDS`, `needed(..., app=)`, App-mode delivery lines | changed (t4) |
| `scripts/cplat/doctor_app.py` | the `github app` row, replaced-secret handling, the `or:` line | new (t5) |
| `scripts/cplat/doctor.py`, `doctor_packages.py`, `ship.py`, `appship_preflight.py` | wiring, `wheels_only`, ship-start refusal, system preflight | changed (t5) |
| `templates/*/scripts/app-token.sh` | fetch the platform at `ref:`, run `cplat platform app token` | new (t6–t10) |
| `templates/*/.github/workflows/{ci,tokens,alerts}.yml` | mint steps, token selection, App env in the token check | changed (t6–t10) |

## Contract

### Names and reasons

- Repo variable `PLATFORM_APP_ID` (the App's numeric id), repo secret `PLATFORM_APP_PRIVATE_KEY` (the PEM). Always repo level.
- App name `<owner>-cplat`; slug as GitHub returns it.
- App permissions (manifest `default_permissions`): `{"contents": "write", "pull_requests": "write", "issues": "write", "metadata": "read"}`.
- Reasons, exact strings, the same in CI, the token check and doctor: `App uninstalled`, `repo not selected`, `key rejected`,
  `permission missing`, `key missing` (variable set, secret empty), `network error`, `GitHub answered HTTP <n>`.

### Purposes (`ghapp.PURPOSES`)

| purpose | replaces | repos (from the repo dir) | permissions |
|---|---|---|---|
| `pin-dev` | `GITOPS_TOKEN` | slugs of `.platform-app.yml` (`ship.gitops_apps`) | `contents: write`, `pull_requests: write` |
| `service-repos` | `SERVICE_REPOS_READ_TOKEN` | every component `repo` of `applications/*/system.yaml`, deduplicated, file order | `contents: read` |
| `alerts` | `ALERTS_TOKEN` | the same repos | `issues: write` |
| `systems` | `SYSTEMS_TOKEN` | every `systems.<name>.repo` of `cluster.yaml` | `contents: read` |
| `wheels` | `PACKAGES_READ_TOKEN` (wheels only) | repos of `https://github.com/<owner>/<r>/releases/download/` URLs in `pyproject.toml` whose owner is the repo's owner | `contents: read` |
| `unit` | (dispatcher) | `CPLAT_APP_REPOS` | `contents: write`, `pull_requests: write`, `issues: write` |

`ghapp.purposes_for(repo_dir) -> list[str]` lists the purposes with at least one repo, in the table's order (not `unit`).

### Python API (`ghapp.py`)

```python
APP_PERMISSIONS: dict[str, str]
REPLACED = ("GITOPS_TOKEN", "SERVICE_REPOS_READ_TOKEN", "ALERTS_TOKEN", "SYSTEMS_TOKEN", "PACKAGES_READ_TOKEN")

@dataclass(frozen=True)
class Token: value: str; expires_at: datetime; repos: tuple[str, ...]; permissions: dict[str, str]

class AppError(Exception):          # .reason (one of the reasons above), .repo (owner/name the line names)
    ...

def app_name(owner: str) -> str                     # "<owner>-cplat"
def jwt(app_id: str, pem: str, now: datetime) -> str     # iat = now-60 s, exp = now+540 s, iss = app_id; AppError("key rejected") on an unreadable PEM
def mint(app_id: str, pem: str, repos: list[str], permissions: dict[str, str], *, holder: str) -> Token
def error_line(e: AppError) -> str
def repos_for(purpose: str, repo_dir: Path) -> list[str]
def purposes_for(repo_dir: Path) -> list[str]
def stored(owner: str) -> StoredApp | None          # StoredApp(owner, app_id, slug, installation_id, pem)
def store(app: StoredApp) -> None
def cached(cache: Path, app: StoredApp, repos: list[str], permissions: dict[str, str], margin_s: int = 600) -> Token
def api(method: str, path: str, *, bearer: str, body: dict | None = None) -> tuple[int, dict]   # seam; urllib, no redirects, GITHUB_API_URL
def now() -> datetime                                # seam
```

`mint` classifies in this order (every request uses `api`):

1. Empty PEM: `key missing`. Unparsable PEM, or `GET /app` with the JWT answers 401: `key rejected`.
2. For each repo in order, `GET /repos/{o}/{r}/installation`. On 404, `GET /orgs/{o}/installation` and then
   `GET /users/{o}/installation`; both 404 means `App uninstalled` (repo = `holder`), otherwise `repo not selected`
   (repo = that repo).
3. `POST /app/installations/{id}/access_tokens` with `{"repositories": [<names>], "permissions": {...}}`: 201 gives a `Token`
   (`expires_at` from the answer, at most 60 minutes, which is GitHub's maximum); 422 gives `permission missing`
   (repo = `holder`).
4. Any other status gives `GitHub answered HTTP <n>`; a connection error gives `network error`.

`error_line(e)` is `GitHub App cannot mint a token for <e.repo>: <e.reason>; run cplat platform doctor in <e.repo>`.

Host key store: `${XDG_CONFIG_HOME:-~/.config}/sdlc-foundry/github-apps/<owner>.json`
(`{"app_id", "slug", "installation_id"}`) and `<owner>.pem`, directory mode 0700, files 0600. Neither ever lives inside a repo.

### `cplat platform app token`

```
cplat platform app token --purpose {pin-dev,service-repos,alerts,systems,wheels,unit}
                         [--repo-dir .] [--github-output NAME] [--netrc] [--print]
```

- Credentials: `PLATFORM_APP_ID` + `PLATFORM_APP_PRIVATE_KEY` from the environment, or for `unit` the host store of `CPLAT_APP_OWNER`.
  Holder: `$GITHUB_REPOSITORY`, else the origin slug.
- No repo for the purpose: prints `::notice::no repo needs a GitHub App token for <purpose>`, writes `NAME=` (empty), exit 0.
- Success with `--github-output NAME`: prints `::add-mask::<token>` first, appends `NAME=<token>` to `$GITHUB_OUTPUT`, and prints
  `GitHub App token for <repo>, <repo>: <perm>=<level>, ... (expires <ISO-8601 UTC>)`. With `--netrc`, it also writes
  `$HOME/.netrc` (0600, `machine github.com login x-access-token password <token>`) and appends `netrc=$HOME/.netrc` to
  `$GITHUB_OUTPUT`. `--print` prints only the token: for the shim and the credential helper, never used in CI. `unit` reads the
  cache `CPLAT_APP_CACHE` (JSON `{"token", "expires_at", "repos"}`, 0600, under a file lock) and mints again when less than
  600 s are left or the repos differ.
- Failure: exactly one stdout line `::error::<error_line>` (with `--print`, the same line without `::error::` on stderr), exit 1.
  No other credential is tried.
- No token or key value ever goes to stdout or stderr except `--print` and the mask line.

### `cplat platform app git-credential get`

This is the git credential-helper protocol. On `get` for `host=github.com`, it prints `username=x-access-token` and
`password=<token>` from the `unit` path. `store` and `erase` are ignored. Exit 1 with the error line on stderr when minting fails.

### `scripts/app-token.sh <purpose> [--netrc]` (each template that mints, identical bytes)

It resolves the platform like `token-check.sh` (`ref:` of `.platform-version`, cache dir, `APP_TOKEN_PLATFORM=<dir>` override).
When the platform has no `scripts/cplat/ghapp.py`, it prints
`::error::GitHub App cannot mint a token for $GITHUB_REPOSITORY: platform <ref> has no GitHub App support; run /platform:update`
and exits 1, so nothing falls back. Otherwise it runs
`uv run --quiet <dir>/scripts/cplat/cplat.py platform app token --purpose <purpose> --repo-dir . --github-output token [--netrc]`.

### Workflow steps (shape of each change; Jinja escaping in `service-python` and `library-python`)

```yaml
      - uses: astral-sh/setup-uv@2a39bcff78b189a5800d31cfcf0205c7a3e8381e # v10.4.1
        if: vars.PLATFORM_APP_ID != ''
      - name: GitHub App token (<purpose>, spec 242)
        id: app
        if: vars.PLATFORM_APP_ID != ''
        env:
          PLATFORM_APP_ID: ${{ vars.PLATFORM_APP_ID }}
          PLATFORM_APP_PRIVATE_KEY: ${{ secrets.PLATFORM_APP_PRIVATE_KEY }}
        run: bash scripts/app-token.sh <purpose>
      - name: <the existing step>
        env:
          <VAR>: ${{ vars.PLATFORM_APP_ID != '' && steps.app.outputs.token || <the existing expression> }}
```

| Template | Job / step | purpose | variable the step reads |
|---|---|---|---|
| six service/web templates | `pin-dev` / Dispatch pin-dev (mint only when `hashFiles('.platform-app.yml') != ''`) | `pin-dev` | `GH_TOKEN` |
| gitops-app | `quality` / service CRDs; `contract-pins` | `service-repos` | `SERVICE_REPOS_READ_TOKEN` (old: `secrets.SERVICE_REPOS_READ_TOKEN \|\| github.token`) |
| gitops-app | `alerts.yml` / Poll | `alerts` | `ALERTS_TOKEN` |
| cluster-gitops | `check` / devbox run check | `systems` | `GH_TOKEN` |
| service-python, library-python | `quality`, `test` (and `docker` in service-python) | `wheels` with `--netrc` | `~/.netrc`; docker: `secret-files: netrc=<steps.app.outputs.netrc>` when set; Dockerfile `RUN --mount=type=secret,id=netrc,target=/root/.netrc,required=false uv sync ...` on both `uv sync` lines |

GitHub Packages reads (`PACKAGES_READ_TOKEN`, `NODE_AUTH_TOKEN`, Maven, NuGet) don't change.

Every `tokens.yml` (eight templates) adds to the job's `env`:
`DELIVERED_PLATFORM_APP_ID: ${{ vars.PLATFORM_APP_ID != '' }}` and
`DELIVERED_PLATFORM_APP_PRIVATE_KEY: ${{ secrets.PLATFORM_APP_PRIVATE_KEY != '' }}`. To the check step it adds
`PLATFORM_APP_ID: ${{ vars.PLATFORM_APP_ID }}` and `PLATFORM_APP_PRIVATE_KEY: ${{ secrets.PLATFORM_APP_PRIVATE_KEY }}`.
`token-check.sh` doesn't change.

### `cplat platform app setup`

```
cplat platform app setup [--repo-dir .] [--key <pem file>]
```

- Runs only in a `gitops-app` or `cluster-gitops` repo. Elsewhere: stderr
  `cplat platform app setup runs in a gitops-app or cluster repo`, exit 2.
- Owner = the origin's owner. Kind = `gh api users/<owner> --jq .type` (`Organization` | `User`).
- **App.** With the host store present, the App is used and no browser opens. Otherwise, if `gh api apps/<owner>-cplat` answers
  200, the App exists without a key here: the run prints `app: <owner>-cplat exists, but this host holds no key for it; fix:
  generate a private key at <settings url> and run cplat platform app setup --key <file>` and exits 1, unless `--key` was
  given, in which case the key is stored after `GET /app` accepts it. Otherwise the App is created: a server on
  `127.0.0.1:<free port>` serves a page that auto-posts the manifest to `https://github.com/settings/apps/new` (user) or
  `https://github.com/organizations/<owner>/settings/apps/new` (org). The `redirect_url` is
  `http://127.0.0.1:<port>/callback`. The run waits up to 10 minutes for `code` (browser confirmation 1), then calls
  `POST /app-manifests/{code}/conversions` and stores `id`, `slug` and `pem`.
  Manifest: `{"name": "<owner>-cplat", "url": "https://github.com/ika100/sdlc-foundry", "public": false,
  "hook_attributes": {"url": "https://github.com/ika100/sdlc-foundry", "active": false}, "redirect_url": ..., "default_permissions": APP_PERMISSIONS}`.
- **Installation.** `GET /orgs|users/<owner>/installation` with the JWT. With none, the run opens
  `https://github.com/apps/<slug>/installations/new` (browser confirmation 2) and polls every 5 s for up to 10 minutes.
  `repository_selection == "all"` is a failure: `installation: <owner>-cplat may read every repo of <owner>; fix: choose
  "Only select repositories" at <installation settings url>`.
- **Selection.** The wanted repos are the holder; every repo of `ghapp.repos_for("service-repos")` (gitops-app) or
  `repos_for("systems")` (cluster); and the `wheels` repos of each component repo's `pyproject.toml`, read through
  `gh api repos/<r>/contents/pyproject.toml`. Each missing one is added with the person's login:
  `gh api -X PUT user/installations/<id>/repositories/<repo id>`. Nothing is ever removed. When the API refuses an add, the run
  opens the installation settings page once (the only case for a browser on a later run) and polls again.
- **Credentials.** They are set on the holder and on every selected repo that mints (has `.platform-app.yml`, is a gitops-app,
  or names wheels; read through the contents API): `gh variable set PLATFORM_APP_ID -R <r> --body <id>` and
  `gh secret set PLATFORM_APP_PRIVATE_KEY -R <r>` with the PEM on stdin. Never `--org`.
- **Output** (stdout; never the key):

```
app: <owner>-cplat (id <id>) created | exists
installation: <owner> (selected repositories)
  <owner/name>: selected, credentials set
  <owner/name>: selected                       (a wheel repo: it mints nothing)
  <owner/name>: failed: <what>; fix: <command>
selected: <owner/name>, <owner/name>, ...
```

Exit 0 when no line failed, else 1. Seams: `open_browser(url)`, `wait_code(timeout)`, `ghapp.api`, `gh(args, input=None)`.

### Dispatcher (`dispatch_app.unit_env(repo, slug, unit, env) -> dict`)

- Without `ghapp.stored(owner of slug)`: returns `env` unchanged, so the unit uses the person's `gh` login as today.
- With the store:
  - `CPLAT_APP_OWNER=<owner>`
  - `CPLAT_APP_REPOS=<slug>[,<gitops-app slugs of the worktree's .platform-app.yml>]`
  - `CPLAT_APP_CACHE=<unit git dir>/cplat-app-token.json`
  - `PATH=<shim dir>:<PATH>`, where the shim dir is `${XDG_CACHE_HOME:-~/.cache}/sdlc-foundry/gh-app-shim`, written at start
    (`gh`, 0755):
    ```sh
    #!/bin/sh
    if [ -z "$CPLAT_GH_LOGIN" ]; then GH_TOKEN="$(<cplat cmd> platform app token --purpose unit --print)" || exit 1; export GH_TOKEN; fi
    exec <absolute path of the real gh> "$@"
    ```
  - git: `GIT_CONFIG_COUNT` is raised by two, adding `credential.https://github.com.helper=` (which clears the inherited
    helpers) and `credential.https://github.com.helper=!<cplat cmd> platform app git-credential`. `user.*` is left alone.
- `spawn` and `spawn_land` both build their env through it.

### Daily token check (`cplat tokens check`, App mode)

App mode starts when `PLATFORM_APP_ID` and `PLATFORM_APP_PRIVATE_KEY` are both in the environment. After the per-secret probes,
which stay unchanged (A7, AC-235.1), each purpose of `purposes_for(repo_dir)` gets one mint for its repos and permissions, then
one `probe(token, <first repo>)`:

- `GitHub App: reaches <target> (<purpose>)` on 2xx.
- `::error::GitHub App cannot reach <target> (<reason>)` on a mint failure, or `HTTP 401`/`403` on the probe (reason
  `permission missing`). The run exits 1.
- `::warning::GitHub App: <network error | GitHub answered HTTP <n>> for <target>; no issue changed`. Nothing changes; this
  alone doesn't fail the run.

The issue (label `platform-token`, signature `autoissue.raw_signature("token", holder, "github-app:" + target)`):

```
title: [auto] GitHub App cannot reach <target> (<reason>)
body:
The GitHub App of this repo cannot mint a token for a repo it needs.

- app: <owner>-cplat
- repo: <holder>
- state: app
- target: <target>
- purpose: <purpose> (replaces <SECRET>)
- reason: <reason>

## Fix it

1. See the cause: `cplat platform doctor` in <holder>
2. Fix it: `cplat platform app setup` in <the gitops-app or cluster repo>
3. Check it now: `gh workflow run tokens.yml -R <holder>` (the check closes this issue once the App reaches <target>).

_Filed by the daily token check (spec 242). It names no token or key value._

Signature: token:<hash>
```

The issue has one open copy per target: duplicates are closed, it's edited in place when the reason changes (with a
`State changed:` comment, as in spec 235), and closed with the comment `Reached: the GitHub App mints a token for <target> again.`
`tokens.open_app_issues(slug) -> list[AppIssue(number, url, holder, target, purpose, reason)]` reads them.
`tokens.parse_issue` keeps returning None for them, so spec 235's rows don't change.

### Doctor

`App mode` for a repo means the API lists `PLATFORM_APP_ID` (repo variable) or `PLATFORM_APP_PRIVATE_KEY` (repo secret), or the
host store holds the origin owner's App. Outside App mode, `github app` doesn't appear.

The `github app` row. The first failure wins. Every fix is `cplat platform app setup in <setup slug>`, where `<setup slug>` is
the first slug of `.platform-app.yml` for a component repo and the repo itself for a gitops-app or cluster repo.

| status | detail |
|---|---|
| fail | `credentials missing in this repo: <PLATFORM_APP_ID and/or PLATFORM_APP_PRIVATE_KEY>` |
| fail | `<slug> is not selected by <owner>-cplat` (with `App uninstalled`: `<owner>-cplat is not installed on <owner>`) |
| fail | `<owner>-cplat rejected the key` |
| fail | `<owner>-cplat lacks a permission: <perm>=<level>, ...` |
| ok | `<owner>-cplat is installed and selects <slug>` |

Live with the host key: `mint` for `[slug, *targets]` with the union of the permissions of `purposes_for(repo)`, in the order
above. Without the key: an open App issue of this repo gives its reason (`repo not selected`, `key rejected`,
`permission missing`); otherwise the row is ok with the suffix ` (daily token check)`.

Replaced secrets in App mode are `GITOPS_TOKEN`, `SERVICE_REPOS_READ_TOKEN`, `ALERTS_TOKEN`, `SYSTEMS_TOKEN`, and
`PACKAGES_READ_TOKEN` when `doctor_packages.wheels_only(repo, owner)` is true: wheel sources exist, and no npm scope and no
`maven.pkg.github.com`, `npm.pkg.github.com` or `nuget.pkg.github.com` in the build files of `appship_preflight.BUILD_FILES`.
Every row named `secret <R>` is removed, including delivery and token-issue rows. For each such secret the API lists as set, a
row is added:

```
{"status": "warn", "name": "secret <R>", "detail": "<R> is replaced by the GitHub App: gh secret delete <R> -R <slug>",
 "fix": "gh secret delete <R> -R <slug>"}
```

Outside App mode, the rows stay as today. The missing rows of `GITOPS_TOKEN`, `SERVICE_REPOS_READ_TOKEN`, `ALERTS_TOKEN`, and of
`PACKAGES_READ_TOKEN` in a wheels-only repo, get the key `"alt": "cplat platform app setup in <setup slug>: a GitHub App
replaces this token"`. The text output prints it under `fix:` as `      or: <alt>`. A registry repo's `PACKAGES_READ_TOKEN` row
never gets `alt`.

`run_checks` = `doctor_app.apply(_with_token_issues(doctor_delivery.apply(_all_checks(...))))`. The `github app` row sits where
`check_gitops_token` sits today.

`cplat component ship start`: in App mode it refuses only when the `github app` row fails
(`PlatformError("GitHub App: <detail>", hint=<fix>)`); outside App mode, the `GITOPS_TOKEN` refusal stays.
`cplat system ship start`'s preflight skips `GITOPS_TOKEN`, and a wheels-only `PACKAGES_READ_TOKEN`, for a repo whose secrets
list `PLATFORM_APP_PRIVATE_KEY`.

### Spec 243 needs

`secret_needs.APP_NEEDS = ("PLATFORM_APP_ID", "PLATFORM_APP_PRIVATE_KEY")`, where `kind("PLATFORM_APP_ID") == "variable"`.
`needed(repo, host, slug, app=False)` appends them when `app` is true and `ghapp.purposes_for(repo)` isn't empty.
`delivery.report` passes `app=True` when `DELIVERED_PLATFORM_APP_ID` or `DELIVERED_PLATFORM_APP_PRIVATE_KEY` is `true`.
`doctor_delivery` passes `app=True`, and its rows still come only for listed names. `parse_log` also knows `APP_NEEDS`.
