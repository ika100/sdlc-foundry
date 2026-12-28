# Design — 235 Platform tokens warn before they expire and name themselves on a 401

## Decisions

- **One command, run by the repo that holds the secret.** `cplat tokens check` (new plumbing module `scripts/cplat/tokens.py`)
  does the probe and the issue lifecycle. Template repos run it through `scripts/token-check.sh`, which fetches the platform
  at the repo's `.platform-version` ref exactly as `alert-poll.sh` does; the run store runs it from a platform `main`
  checkout, as its retro does. Reason: a secret's value is only visible inside its repo, and one tested implementation
  beats five copies in shell. ADR: "Platform tokens are checked by the repo that holds them" (to be created with
  `cplat adr add platform-tokens-checked-by-their-holder`).
- **Own issue lifecycle, 088's signature.** AC-235.4/.5 need edit-in-place, a comment only on a state change and an
  automatic close; `autoissue.file()` only comments `+1` and adds `triage`. `tokens.py` reuses `autoissue.raw_signature`
  (new kind `token`), `autoissue.GhTracker` (plus a new `edit`) and nothing else from it: no cap ledger, no run store, no
  `triage` label (A5).
- **The probe uses `urllib`, not `gh`.** It needs the response headers, must not follow redirects (the token stays on
  `GITHUB_API_URL`) and must not put the platform token into `GH_TOKEN`, which is the workflow's built-in token for the
  issue writes (note 2). Same pattern as `check-service-crds.py`.
- **Anything that is neither "accepted", "expiring" nor "rejected" changes nothing.** HTTP 404, 429, 5xx, a rate-limited
  403 or a network error log a `::warning::` and leave the issue as it is (an unknown state must not close or file one).
- **The 401 line in template scripts is a literal** (they cannot import cplat); the platform side (alert poll, retro, token
  check) uses `tokens.rejected_line()`. Python prints it only when `GITHUB_ACTIONS=true`, because the secret name means
  nothing on a laptop. The contract-pins check gets the line too: it uses the same `SERVICE_REPOS_READ_TOKEN` as the
  Service-ref check.
- **Doctor puts token problems first** (story 2): a token row replaces the existing `secret <SECRET>` row and moves to the
  top of the list. The OK rows of the five secrets read `set; no expiry warning open` only when the issue list was read;
  if it could not be read they stay as today.
- **`cplat next`: kind `token`, group `stopped`** (A8), read from the current repo only (A9; the run store for the platform
  repo). It is a separate source task in `nextstate`, not part of `needs`, so the console, the dispatcher and system-wide
  needs documents do not change (non-goal: other notifications).
- **Run store:** `cplat runs init` adds `.github/workflows/cplat-tokens.yml` when it is missing and leaves an existing one
  alone, as it does for the retro workflow. The retro's 401 line lives in `retro.py` (platform `main`), so existing stores
  get it without replacing their retro workflow.
- AC-235.7 replaces AC-192.3: spec 192 already marks AC-192.3 `superseded by AC-235.7` with a Changelog line, so no task
  touches spec 192.

## Modules

| Module | Responsibility | New / changed |
|---|---|---|
| `scripts/cplat/tokens.py` | secret registry, target resolution, probe, classification, issue render/reconcile, `cplat tokens check`, reading open token issues for doctor and next, `rejected_line` | new |
| `scripts/cplat/autoissue.py` | kind `token` in `KINDS`/`SIGNATURE_LINE`; label `platform-token` in `EXTRA_LABELS`; `GhTracker.edit` | changed |
| `scripts/cplat/cplat.py` | plumbing `tokens` → `tokens` | changed |
| `templates/gitops-app/scripts/token-check.sh` | fetch the platform at the pinned ref, run `cplat tokens check`; copied to the other holders by `scripts/sync-template-copies.py` | new |
| `templates/<holder>/.github/workflows/tokens.yml` | daily 05:00 UTC + manual start, passes the secrets it holds | new |
| `scripts/cplat/assets/workflows/cplat-tokens.yml`, `retro_setup.py` | the run store's token check, installed by `runs init` | new / changed |
| `doctor.py` | token issue rows, OK text | changed |
| `nextstate.py`, `nextscreen.py`, `nextquestions.py` | `token` items in the first group | changed |
| pin-dev in 6 `ci.yml`, `check-service-crds.py`, `check-contract-pins.py`, cluster `check.py`, `alerts.py`, `retro.py` | the 401 line | changed |

## Contract

### Secret registry (`tokens.SECRETS`)

| Secret | Held by | Target of the one request | `needs` text (= doctor's fix before `, then: gh secret set …`) |
|---|---|---|---|
| `GITOPS_TOKEN` | component repo with `.platform-app.yml` | first entry of `.platform-app.yml` (`ship.gitops_apps`) | `create a fine-grained token with Contents read and write on the gitops-app repo` |
| `SERVICE_REPOS_READ_TOKEN` | gitops-app | first component `repo` of `applications/*/system.yaml` (app dirs sorted, components in file order) | `create a fine-grained token with Contents: read on every component repo in system.yaml` |
| `ALERTS_TOKEN` | gitops-app | same as above | `create a fine-grained token with Issues: read and write on every component repo in system.yaml` |
| `SYSTEMS_TOKEN` | cluster-gitops | first `systems.<name>.repo` of `cluster.yaml` (names sorted) | `create a fine-grained token with Contents: read on every system repo in cluster.yaml` |
| `RETRO_GH_TOKEN` | run store | the holding repo itself | `create a fine-grained token with Issues: read and write on {platform} and Contents: read and write on {holder}` (`{platform}` = `autoissue.default_repo()`) |

A target given as a URL is reduced to `owner/name`. `tokens.needs(secret, holder) -> str`,
`tokens.fix(secret, holder) -> f"{needs}, then: gh secret set {secret} -R {holder}"`.

### `cplat tokens check`

```
cplat tokens check --secret NAME [--secret NAME ...] [--repo-dir DIR] [--repo OWNER/NAME]
```

- The value of `NAME` is read from the environment variable `NAME`; `GH_TOKEN` (the workflow's own token) writes issues.
- `--repo` (the holder) defaults to `$GITHUB_REPOSITORY`, then the `origin` remote of `--repo-dir` (default `.`).
- Exit `0`: every secret accepted, expiring, unset, without target or unknown. Exit `1`: at least one secret rejected, or an
  issue could not be filed, edited, commented or closed. Exit `2`: unknown secret name or no holder repo.
- Per secret, in the order given (stdout; nothing else is printed, never a value or part of one):
  - unset: `::notice::<SECRET> is not set in <holder>; skipped (cplat platform doctor reports missing secrets)`
  - no target: `::notice::<SECRET>: no repo to check it against (<why>); skipped`
  - accepted, no expiry: `<SECRET>: accepted by GitHub, no expiry`
  - accepted, > 14 days: `<SECRET>: accepted by GitHub, valid until <YYYY-MM-DD> (<n> days left)`
  - expiring: `::warning::<SECRET> expires on <YYYY-MM-DD> (<n> days left)` then `issue: <url> new|updated|unchanged`
  - rejected: `::error::<SECRET> was rejected by GitHub (expired or invalid): renew it with gh secret set <SECRET> -R <holder>`
    then `issue: <url> new|updated|unchanged`
  - unknown: `::warning::<SECRET>: GitHub answered <HTTP n|rate limit|network error> for <target>; no issue changed`
  - renewed: `<SECRET>: renewed; closed <url>`
  - write failure: `::error::<SECRET>: the token issue could not be written: <reason>`

### Probe and classification

`tokens.probe(token, target, timeout=10.0) -> Probe(status: int | None, expires: date | None, rate_limited: bool, error: str)`
(seam; tests replace it): `GET {GITHUB_API_URL or https://api.github.com}/repos/{target}` with `Authorization: Bearer`,
`Accept: application/vnd.github+json`, `X-GitHub-Api-Version: 2022-11-28`, no redirects. `expires` is the UTC date of the
`GitHub-Authentication-Token-Expiration` header (`YYYY-MM-DD HH:MM:SS UTC` or `… ±HHMM`); missing header → None.
`rate_limited`: status 403 or 429 with `x-ratelimit-remaining: 0`, a `retry-after` header, or "rate limit" in the body.

`days_left = (expires - today_utc).days`. In this order:

1. status 401, or 403 and not `rate_limited` → **rejected** (`rejected:<status>`)
2. `expires` and `days_left <= 14` (any other status) → **expiring** (`expiring:<date>`)
3. status 2xx → **accepted**
4. anything else → **unknown**

### Token issue

- One open issue per (holder, secret), found among the holder's open issues with label `platform-token` by the line
  `Signature: token:<16 hex>` = `autoissue.raw_signature("token", holder, secret)`. Several open ones: the oldest is kept,
  the others are closed with the comment `Duplicate of #<n>.`
- Labels: `platform-token` only (color `fbca04`, description `A platform token expires soon or was rejected (spec 235)`),
  created when missing.
- Titles: `[auto] <SECRET> expires on <YYYY-MM-DD>` / `[auto] <SECRET> was rejected by GitHub (HTTP <code>)`.
- Problem, no open issue → create. Problem, open issue → edit title and body to the current state; one comment
  `State changed: <title without "[auto] ">` only when the state key (`expiring:<date>` / `rejected:<status>`) differs from
  the one in the old body. Accepted (2xx, no expiry or > 14 days) and open issue → comment
  `Renewed: <SECRET> is valid until <YYYY-MM-DD>` or `Renewed: <SECRET> has no expiry`, then close. Unset, no target or
  unknown → the issue is not touched.
- Body (built only from names, dates and statuses; never passed through `scrub`, which would quote the signature):

```
GitHub will stop accepting a platform token of this repo soon.        <- rejected: "GitHub rejected a platform token of this repo."

- secret: GITOPS_TOKEN
- repo: acme/shop-api
- state: expiring                                                      <- or: rejected
- expires: 2026-12-20 (14 days left)                                   <- or: - rejected: HTTP 401, seen 2026-12-06T05:00:12Z
- checked against: acme/shop-gitops
- needs: create a fine-grained token with Contents read and write on the gitops-app repo

## Renew it

1. Create the new token (https://github.com/settings/personal-access-tokens/new) with the permissions above.
2. Store it: `gh secret set GITOPS_TOKEN -R acme/shop-api`
3. Check it now: `gh workflow run tokens.yml -R acme/shop-api` (the check closes this issue once the new token is accepted).

_Filed by the daily token check (spec 235). It names the secret, never its value._

Signature: token:0123456789abcdef
```

  The workflow file is `tokens.yml` in template repos and `cplat-tokens.yml` in the run store.

### Reading token issues (doctor, next)

- `tokens.holder(repo_dir) -> (slug | None, workflow)`: shape `platform` → (`runs.configured_repo()`, `cplat-tokens.yml`);
  otherwise (`origin` slug, `tokens.yml`).
- `tokens.open_issues(slug) -> list[TokenIssue]` (raises `autoissue.TrackerError` when the list cannot be read):
  `gh issue list -R slug --label platform-token --state open --json number,title,url,body,createdAt`, parsed by
  `tokens.parse_issue(...)` → `TokenIssue(number, url, secret, holder, state, expires, status, seen, created_at)`; an issue
  without a `- secret:` and `- state:` line is ignored.

### Doctor (AC-235.7)

`check_token_issues(repo)` (in `doctor.py`): for each open token issue a row `secret <SECRET>`:

- rejected → FAIL, detail `rejected by GitHub (HTTP <code>, seen <ts>); issue <url>`, fix `tokens.fix(secret, holder)`
- expiring → WARN, detail `expires on <date> (<n> days left); issue <url>`, fix `tokens.fix(secret, holder)`

`run_checks` puts these rows first and drops the existing row of the same name. When the list was read, every remaining OK
row named `secret <S>` for `S` in `tokens.SECRETS` gets the detail `set; no expiry warning open`. When it could not be read,
no row is added or changed. The SERVICE_REPOS/ALERTS/RETRO fix texts come from `tokens.fix` (same wording as today for the
first two; the retro one becomes the registry text).

### `cplat next` (AC-235.7)

Item per open token issue (source `github`, kinds `["token"]`; a failure is listed under `unavailable` as usual):

```
{"id": "token:<holder>:<SECRET>", "kind": "token", "stage": "Issue", "group": "stopped",
 "object": {"type": "issue", "repo": <holder>, "issue": <n>, "url": <url>, "secret": <SECRET>, "state": "expiring"|"rejected",
            "expires": "YYYY-MM-DD"|null, "status": <int>|null, "workflow": "tokens.yml"|"cplat-tokens.yml"},
 "since": <createdAt>, "reason": "<SECRET> expires on <date>" | "<SECRET> was rejected by GitHub (HTTP <code>)",
 "command": "gh secret set <SECRET> -R <holder>", "cwd_repo": <holder>, "consequence": null, "way_back": null}
```

- `nextstate`: `GROUP_OF["token"] = "stopped"`; `KINDS` gets `token` right after `budget`; `what()` → the secret name.
- Screen, group `stopped`: a head line `<n> run(s) stopped and wait for you.` only when non-token items are shown, and
  `<n> platform token(s) must be renewed.` when token items are shown; items oldest first; a token item reads
  `  ! <reason> (<n> days left | waiting <age>)`, then `    Fix: <needs>, then: gh secret set <SECRET> -R <holder>` and
  `    Issue: <url>`. `Also waiting:` names the kind `platform token to renew` / `platform tokens to renew`. When every shown
  item is a token: `Your part: renew the token (a new fine-grained token, then gh secret set), or put it off.`
- Questions: a token item gets header `Token`, text `<reason> in <holder>. Create a new token (<needs>) and store it with gh
  secret set <SECRET> -R <holder>. Check it again?`, options `Check again` (steps `gh workflow run <workflow> -R <holder>`)
  and `Later`; `actions()` returns `[]` for it.

### The 401 line (AC-235.8)

Text: `<SECRET> was rejected by GitHub (expired or invalid): renew it with gh secret set <SECRET> -R <holder>`, printed
once per step as `::error::<text>`; `<holder>` = `$GITHUB_REPOSITORY`. A 401 is recognised by `HTTP 401` or
`Bad credentials` in the error text (`tokens.is_rejection(text)`), or `e.status == 401` where the status is known. The
step's exit status is unchanged.

| Step | Where | Secret |
|---|---|---|
| pin-dev | 6 component `ci.yml`: `gh api …/dispatches` output captured; on failure print it, the line when it holds `HTTP 401`, `exit` with gh's status | `GITOPS_TOKEN` |
| Service-ref check, contract pins | `check-service-crds.py`, `check-contract-pins.py` on `ApiError.status == 401` (in Actions) | `SERVICE_REPOS_READ_TOKEN` |
| alert poll | `alerts.py`: once per poll, when `ALERTS_TOKEN` is set and an error or reroute for a repo other than the gitops repo is a rejection | `ALERTS_TOKEN` |
| systems check | cluster `check.py`: once per run, when a `clone` failure is a rejection (in Actions) | `SYSTEMS_TOKEN` |
| retro | `retro.main`: a `PlatformError` whose text is a rejection (in Actions) prints the line, then re-raises | `RETRO_GH_TOKEN` |

### Workflows

Template `tokens.yml` (gitops-app, cluster-gitops, service-python/-go/-java/-dotnet/-typescript, web-nextjs; service-python
with the `${{ '{{' }}` escape):

```yaml
name: tokens
on: {schedule: [{cron: "0 5 * * *"}], workflow_dispatch: {}}
permissions: {contents: read, issues: write}
concurrency: {group: token-check, cancel-in-progress: false}
jobs:
  check:
    name: token check
    runs-on: ${{ vars.CI_RUNNER || 'ubuntu-latest' }}
    steps:
      - uses: actions/checkout@<pinned, as specs.yml>
      - uses: astral-sh/setup-uv@<pinned, as specs.yml>
      - name: Check the platform tokens
        env: {GH_TOKEN: "${{ github.token }}", <SECRET>: "${{ secrets.<SECRET> }}", ...}
        run: bash scripts/token-check.sh <SECRET> [<SECRET>]
```

`token-check.sh <SECRET>...`: platform fetch as `alert-poll.sh` (`TOKENS_PLATFORM=<dir>` uses a local checkout); a
platform without `scripts/cplat/tokens.py` prints `token check: platform <ref> has no token check (spec 235); run
/platform:update` and exits 0; otherwise `exec uv run --quiet "$dir/scripts/cplat/cplat.py" tokens check --repo-dir .
--secret A [--secret B]`.

Run store `cplat-tokens.yml`: same triggers and permissions, `runs-on: ${{ vars.CI_RUNNER || 'self-hosted' }}`, checks out
`__PLATFORM_REPO__@main` into `platform/` and runs `devbox run -c platform -- uv run
"$GITHUB_WORKSPACE/platform/scripts/cplat/cplat.py" tokens check --secret RETRO_GH_TOKEN` with `GH_TOKEN: github.token`,
`RETRO_GH_TOKEN: secrets.RETRO_GH_TOKEN`, `CPLAT_FEEDBACK_REPO: __PLATFORM_REPO__`. `runs init` prints
`token check: added .github/workflows/cplat-tokens.yml (daily 05:00 UTC)` or `token check: present (...)`.
