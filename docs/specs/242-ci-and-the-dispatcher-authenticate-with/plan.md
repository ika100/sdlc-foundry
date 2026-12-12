---
spec_id: 242-ci-and-the-dispatcher-authenticate-with
shape: platform
spec_hash: c2c08dcfb6b6
summary: "One GitHub App per owner (cplat platform app setup) mints short-lived tokens for the CI steps, the daily token check and dispatched units in place of GITOPS_TOKEN, SERVICE_REPOS_READ_TOKEN, ALERTS_TOKEN, SYSTEMS_TOKEN and wheel reads; doctor shows one github app check"
tasks:
  - id: t1
    title: "ghapp.py: JWT, mint with reasons, purposes, host key store, token cache, cplat platform app token|git-credential"
    files: [scripts/cplat/ghapp.py, scripts/cplat/cplat.py, tests/cplat/test_ghapp.py]
    covers: [AC-242.3, AC-242.4]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t2
    title: "cplat platform app setup: manifest flow, install, selection, repo credentials"
    files: [scripts/cplat/ghapp_setup.py, tests/cplat/test_ghapp_setup.py]
    covers: [AC-242.1, AC-242.2]
    parallel_safe: true
    depends_on: [t1]
    done: true
  - id: t3
    title: "Dispatcher units authenticate through the App (gh shim, git credential helper)"
    files: [scripts/cplat/dispatch_app.py, scripts/cplat/dispatch_units.py, scripts/cplat/runs_store.py, scripts/cplat/feedback.py, scripts/cplat/core.py, tests/cplat/test_dispatch_app.py]
    covers: [AC-242.6]
    parallel_safe: true
    depends_on: [t1]
    done: true
  - id: t4
    title: "Daily token check in App mode, App issues, APP_NEEDS for spec 243 delivery"
    files: [scripts/cplat/tokens.py, scripts/cplat/secret_needs.py, scripts/cplat/delivery.py, scripts/cplat/doctor_delivery.py, tests/cplat/test_tokens_app.py]
    covers: [AC-242.8]
    parallel_safe: true
    depends_on: [t1]
    done: true
  - id: t5
    title: "Doctor github app row, replaced secrets, ship start and system preflight"
    files: [scripts/cplat/doctor_app.py, scripts/cplat/doctor.py, scripts/cplat/doctor_packages.py, scripts/cplat/ship.py, scripts/cplat/appship_preflight.py, tests/cplat/test_doctor_app.py]
    covers: [AC-242.7]
    parallel_safe: true
    depends_on: [t1, t4]
    done: true
  - id: t6
    title: "Component templates A (service-python, service-go, service-dotnet): pin-dev mint, app-token.sh, tokens.yml App env"
    files: [templates/service-python/.github/workflows/ci.yml, templates/service-python/.github/workflows/tokens.yml, templates/service-python/scripts/app-token.sh, templates/service-go/.github/workflows/ci.yml, templates/service-go/.github/workflows/tokens.yml, templates/service-go/scripts/app-token.sh, templates/service-dotnet/.github/workflows/ci.yml, templates/service-dotnet/.github/workflows/tokens.yml, templates/service-dotnet/scripts/app-token.sh]
    covers: [AC-242.3, AC-242.4, AC-242.5, AC-242.8]
    parallel_safe: true
    depends_on: [t1]
    done: true
  - id: t7
    title: "Component templates B (service-java, service-typescript, web-nextjs): pin-dev mint, app-token.sh, tokens.yml App env"
    files: [templates/service-java/.github/workflows/ci.yml, templates/service-java/.github/workflows/tokens.yml, templates/service-java/scripts/app-token.sh, templates/service-typescript/.github/workflows/ci.yml, templates/service-typescript/.github/workflows/tokens.yml, templates/service-typescript/scripts/app-token.sh, templates/web-nextjs/.github/workflows/ci.yml, templates/web-nextjs/.github/workflows/tokens.yml, templates/web-nextjs/scripts/app-token.sh]
    covers: [AC-242.3, AC-242.4, AC-242.5, AC-242.8]
    parallel_safe: true
    depends_on: [t1]
    done: true
  - id: t8
    title: "Private release-asset wheels through the App (service-python, library-python)"
    files: [templates/service-python/.github/workflows/ci.yml, templates/service-python/Dockerfile, templates/library-python/.github/workflows/ci.yml, templates/library-python/scripts/app-token.sh]
    covers: [AC-242.3, AC-242.4, AC-242.5]
    parallel_safe: false
    depends_on: [t6]
    done: true
  - id: t9
    title: "gitops-app template: Service-ref check, contract pins, alert poll and token check through the App"
    files: [templates/gitops-app/.github/workflows/ci.yml, templates/gitops-app/.github/workflows/alerts.yml, templates/gitops-app/.github/workflows/tokens.yml, templates/gitops-app/scripts/app-token.sh]
    covers: [AC-242.3, AC-242.4, AC-242.5, AC-242.8]
    parallel_safe: true
    depends_on: [t1]
    done: true
  - id: t10
    title: "cluster-gitops template: systems check and token check through the App"
    files: [templates/cluster-gitops/.github/workflows/ci.yml, templates/cluster-gitops/.github/workflows/tokens.yml, templates/cluster-gitops/scripts/app-token.sh]
    covers: [AC-242.3, AC-242.4, AC-242.5, AC-242.8]
    parallel_safe: true
    depends_on: [t1]
    done: true
  - id: t11
    title: "Guides, template docs and changelog fragment"
    files: [docs/unattended-delivery.md, docs/CLUSTERS.md, docs/dispatch.md, templates/gitops-app/CLAUDE.md.jinja, templates/gitops-app/README.md.jinja, templates/cluster-gitops/CLAUDE.md.jinja, templates/cluster-gitops/README.md.jinja, docs/changelog.d/242-github-app-replaces-platform-tokens.added.md]
    covers: []
    parallel_safe: true
    depends_on: []
    done: true
human_steps:
  - "Per owner, after the release: run `cplat platform app setup` in the system's gitops-app (or cluster repo); confirm the App creation and the installation in the browser (choose 'Only select repositories')"
  - "Consumer repos get the mint steps with /platform:update; until then they keep using their token secrets unchanged"
  - "Once doctor shows `github app` OK in a repo, delete the replaced secrets it warns about (`gh secret delete <SECRET> -R <owner/name>`)"
  - "Dispatcher hosts: run `cplat platform app setup` once on the host (or `--key <pem>`) so the owner's key is stored outside every repo"
  - "Before t8 merges: confirm on one private release asset that github.com accepts the installation token from ~/.netrc on a releases/download URL"
---

# Plan — 242 CI and the dispatcher authenticate with a GitHub App instead of personal tokens

The contract is in [design.md](design.md). Levels: t1, t11 → t2, t3, t4, t6, t7, t9, t10 → t5, t8. No plugin, agent or command prompt
changes, so there's no plugin version bump and no rules register entry. The ADR is created with `cplat adr add` outside this plan
(see design.md, Decisions). The supersession of AC-077.4, AC-092.25, AC-098.10, AC-098.16 and AC-104.12 is already in specs 077,
092, 098 and 104.

## t1 — ghapp.py: JWT, mint with reasons, purposes, host key store, token cache, cplat platform app token|git-credential

**Files:** scripts/cplat/ghapp.py, scripts/cplat/cplat.py, tests/cplat/test_ghapp.py
**Covers:** AC-242.3, AC-242.4
**Goal:** the one module every other task uses. It mints an installation token for given repos and permissions, or fails with
one of the fixed reasons and the exact AC-242.4 line. It holds the purpose registry, stores the owner's key on the host, and
serves the CLI that CI steps, the shim and git call.

**Implementation notes:**
- Pure-Python RS256: parse the PEM (`RSA PRIVATE KEY` PKCS#1 and `PRIVATE KEY` PKCS#8) with a minimal DER reader for `n` and
  `d`, then EMSA-PKCS1-v1_5 with the SHA-256 DigestInfo prefix and `pow(m, d, n)`. A unit test checks the signature against a
  fixed key/vector pair (generate the vector once, offline, and commit only the test key, which is marked as a test fixture for
  detect-secrets).
- `api()` is the only network seam (urllib, `_NoRedirect` as in `tokens.py`, `GITHUB_API_URL`, timeout 10 s). `mint` follows
  the classification order in design.md exactly.
- `PURPOSES` as in the design table. The repo readers reuse `ship.gitops_apps`, `model.load_dir` (like
  `tokens._first_component_repo`, but every repo) and the `cluster.yaml` reader of `tokens._first_system`. `wheels` uses
  `doctor_packages._WHEEL_URL`, filtered to the holder's owner, with no network.
- Host store under `settings.user_file().parent / "github-apps"`: create it 0700, write files 0600 through `os.open` with the
  mode, so the bits are never wider for a moment.
- The `cached()` file lock is `fcntl.flock` on `<cache>.lock`. Renew when `expires_at - now() < 600 s` or the repos differ.
- CLI `main(argv)`: `token`, `git-credential` and `setup`. `setup` is imported lazily from `ghapp_setup`, which t2 creates; until
  then it prints `cplat platform app setup is not available yet` and exits 2. Register `"app": ("ghapp", [])` in `cplat.py`
  `platform`.
- Output rules: mask line first, no value outside `--print`, exactly one `::error::` line on failure.

**Done when:** the AC-242.4 acceptance tests and the `ghapp` parts of AC-242.3 (the purpose repos and permissions, the 60-minute
expiry, no value in the output) pass with `api` replaced; `test_ghapp.py` covers the JWT vector, each reason, the cache renewal at
the 10-minute margin, and the file modes.

## t2 — cplat platform app setup: manifest flow, install, selection, repo credentials

**Files:** scripts/cplat/ghapp_setup.py, tests/cplat/test_ghapp_setup.py
**Covers:** AC-242.1, AC-242.2
**Goal:** one command, run in a gitops-app or cluster repo, that creates (once) and installs `<owner>-cplat` with exactly the four
permissions, adds the repos the system needs to the selection without removing any, and sets `PLATFORM_APP_ID` and
`PLATFORM_APP_PRIVATE_KEY` at repo level on every repo that mints.

**Implementation notes:**
- Shape check through `secret_needs.shape(repo)`: only `gitops-app` and `cluster-gitops` are accepted.
- Manifest flow: an `http.server` on `127.0.0.1:0` in a thread serves the auto-posting form and the `/callback`. The seams
  `open_browser`, `wait_code` and `gh` let tests run without a browser or network.
- `POST /app-manifests/{code}/conversions` needs no auth; call it through `ghapp.api` with an empty bearer.
- Installation polling: up to 10 minutes, every 5 s, through the JWT endpoints. A `repository_selection` of `all` is the
  failure line in design.md.
- Selection: list the current repos with the person's login (`gh api user/installations/<id>/repositories --paginate`) and add
  each missing one with `PUT`. The browser opens only when a `PUT` is refused.
- The wheel repos of component repos come from the contents API (base64 `pyproject.toml`). A repo without the file adds nothing.
- Credentials: `gh secret set` gets the PEM on `input=`, never in argv. A failed `gh` call becomes that repo's `failed: ...; fix: ...` line.
- The output lines and the exit code are exactly as in design.md; the PEM never reaches stdout or stderr.

**Done when:** the AC-242.1 and AC-242.2 acceptance tests pass with `open_browser`, `wait_code`, `ghapp.api` and `gh` replaced
(first run: two browser opens; second run: none, and none when the selection doesn't grow; one open when a `PUT` is refused).

## t3 — Dispatcher units authenticate through the App (gh shim, git credential helper)

**Files:** scripts/cplat/dispatch_app.py, scripts/cplat/dispatch_units.py, scripts/cplat/runs_store.py, scripts/cplat/feedback.py, scripts/cplat/core.py, tests/cplat/test_dispatch_app.py
**Covers:** AC-242.6
**Goal:** with the owner's key stored on the dispatcher host, a unit's `gh` calls and git pushes use an installation token
limited to its repo and linked gitops-app, renewed before expiry. Without the key, nothing changes.

**Implementation notes:**
- `dispatch_app.unit_env(repo, slug, unit, env)` as in design.md. It writes the shim with the real `gh` resolved by
  `shutil.which` on a PATH that excludes the shim dir.
- `GIT_CONFIG_COUNT` handling appends to any existing entries. Never touch `user.name`, `user.email` or the sign-off.
- `dispatch_units.spawn` and `spawn_land` build `env` through `unit_env`. The repos are read from the unit worktree's
  `.platform-app.yml`.
- `CPLAT_GH_LOGIN=1` goes in the env of the gh subprocess in `runs_store.py` (run store), `feedback.py` (platform repo) and
  `core.gh_login` (`/user` refuses installation tokens).

**Done when:** the AC-242.6 acceptance tests pass. A fake `gh` on PATH records `GH_TOKEN`, and the helper answers git's
`get`. A unit with a cache 9 minutes from expiry gets a new token, and one 11 minutes from expiry keeps its token. The commit
identity is unchanged. Without a stored key, the env is identical to today's.

## t4 — Daily token check in App mode, App issues, APP_NEEDS for spec 243 delivery

**Files:** scripts/cplat/tokens.py, scripts/cplat/secret_needs.py, scripts/cplat/delivery.py, scripts/cplat/doctor_delivery.py, tests/cplat/test_tokens_app.py
**Covers:** AC-242.8
**Goal:** a holder with the App credentials checks once a day that the App reaches a repo of each purpose, and keeps exactly one
`[auto] GitHub App cannot reach <owner/name> (<reason>)` issue per failing target until it works again. The App's two names are
reported as delivered or not delivered (spec 243) without changing `REPO_NEEDS`.

**Implementation notes:**
- `check()` keeps the per-secret loop unchanged (A7), then runs App probes when both env values are present, as in design.md.
  It reuses `probe()` and the `tracker()` seam, and `reconcile_app()` mirrors `reconcile()` (duplicates, in-place edit,
  `State changed:` comment, close with comment).
- `open_app_issues(slug)` parses the `- state: app` bodies. `parse_issue` and `waiting_items` don't change.
- `secret_needs.APP_NEEDS`, `kind()` and `needed(..., app=False)`. `delivery.report` sets `app` from the two `DELIVERED_` values,
  and `parse_log` knows `APP_NEEDS`. `doctor_delivery._holders` passes `app=True`.
- No token or key value in any line, issue or comment.

**Done when:** the AC-242.8 acceptance tests pass with `ghapp.api`, `probe` and `tracker` replaced: a failure opens one issue,
a second failing run edits it, success closes it with the comment, and the exit code is 1 while it fails. The AC-243.1 tests
still pass unchanged.

## t5 — Doctor github app row, replaced secrets, ship start and system preflight

**Files:** scripts/cplat/doctor_app.py, scripts/cplat/doctor.py, scripts/cplat/doctor_packages.py, scripts/cplat/ship.py, scripts/cplat/appship_preflight.py, tests/cplat/test_doctor_app.py
**Covers:** AC-242.7
**Goal:** doctor shows one `github app` check in App mode. Replaced secrets that are missing aren't reported, and ones still set
become the delete warning. `cplat component ship start` refuses only on that check. Outside App mode, the rows are as before,
plus the `or:` line.

**Implementation notes:**
- `doctor_app.app_mode(repo)` is cached per repo path. It uses `doctor_delivery.listed()` for the variable and the secret, plus
  `ghapp.stored(owner)`.
- `doctor_app.check_app(repo)` gives the row of design.md: live with the host key (`ghapp.mint` for `[slug, *targets]`), else
  from `tokens.open_app_issues`.
- `doctor_app.apply(rows, repo)` runs last in `run_checks`. In App mode it removes the replaced `secret <R>` rows and adds the
  warning for each replaced secret that is set; outside App mode it adds `alt` to the four missing rows named in design.md.
  `main()` prints `      or: <alt>` after `fix:`.
- `doctor_packages.wheels_only(repo, owner)` (registry hosts from `appship_preflight.BUILD_FILES` / `REGISTRY_HOSTS`, plus the
  npm scope). `check_packages_token` doesn't change.
- `ship.py`: the start check uses `doctor_app` in App mode and keeps `missing_gitops_token` otherwise.
  `appship_preflight.problems` skips `GITOPS_TOKEN`, and a wheels-only `PACKAGES_READ_TOKEN`, for a repo whose secrets list
  `PLATFORM_APP_PRIVATE_KEY`.
- A unit test outside the acceptance tests that pins today's doctor text and breaks only because of the new `alt` line is
  updated in this task. If it's in a file not listed here, stop and report it rather than edit an unlisted file.

**Done when:** the AC-242.7 acceptance tests pass: each failure in order, the OK row, the delete warning, the registry repo
unchanged in both modes, the ship-start refusal only on a failing `github app`, and the unchanged rows plus `or:` outside App mode.

## t6 — Component templates A (service-python, service-go, service-dotnet): pin-dev mint, app-token.sh, tokens.yml App env

**Files:** templates/service-python/.github/workflows/ci.yml, templates/service-python/.github/workflows/tokens.yml, templates/service-python/scripts/app-token.sh, templates/service-go/.github/workflows/ci.yml, templates/service-go/.github/workflows/tokens.yml, templates/service-go/scripts/app-token.sh, templates/service-dotnet/.github/workflows/ci.yml, templates/service-dotnet/.github/workflows/tokens.yml, templates/service-dotnet/scripts/app-token.sh
**Covers:** AC-242.3, AC-242.4, AC-242.5, AC-242.8
**Goal:** in a repo with `PLATFORM_APP_ID`, pin-dev dispatches with a token minted for the gitops-app. A repo without it runs
exactly as today. The daily token check gets the App credentials.

**Implementation notes:**
- In `pin-dev`, add `setup-uv` and the mint step (`if: vars.PLATFORM_APP_ID != '' && hashFiles('.platform-app.yml') != ''`).
  Change only the `GH_TOKEN` expression of the dispatch step; its script, notices and 401 line stay byte for byte (AC-242.5).
- `scripts/app-token.sh` follows design.md and is byte-identical in every template (modelled on `token-check.sh`).
- `tokens.yml`: the two `DELIVERED_PLATFORM_APP_*` booleans and the two env values on the check step.
- `service-python` is Jinja-rendered: use the `${{ '{{' }} ... {{ '}}' }}` escape. Go and .NET are copied verbatim.

**Done when:** the template parts of AC-242.3, AC-242.4, AC-242.5 and AC-242.8 pass for these three templates (step order,
conditions, token expressions, unchanged old path, a rendered `service-python` that is valid YAML).

## t7 — Component templates B (service-java, service-typescript, web-nextjs): pin-dev mint, app-token.sh, tokens.yml App env

**Files:** templates/service-java/.github/workflows/ci.yml, templates/service-java/.github/workflows/tokens.yml, templates/service-java/scripts/app-token.sh, templates/service-typescript/.github/workflows/ci.yml, templates/service-typescript/.github/workflows/tokens.yml, templates/service-typescript/scripts/app-token.sh, templates/web-nextjs/.github/workflows/ci.yml, templates/web-nextjs/.github/workflows/tokens.yml, templates/web-nextjs/scripts/app-token.sh
**Covers:** AC-242.3, AC-242.4, AC-242.5, AC-242.8
**Goal:** the same change as t6 for the three templates that also read GitHub Packages registries.

**Implementation notes:**
- Same steps as t6. Every `PACKAGES_READ_TOKEN`, `NODE_AUTH_TOKEN` and `secret-envs` line stays unchanged (registry reads
  keep the classic token, A8).
- `app-token.sh` is byte-identical to t6's.

**Done when:** the template parts of AC-242.3, AC-242.4, AC-242.5 and AC-242.8 pass for these three templates, and the registry
lines are unchanged.

## t8 — Private release-asset wheels through the App (service-python, library-python)

**Files:** templates/service-python/.github/workflows/ci.yml, templates/service-python/Dockerfile, templates/library-python/.github/workflows/ci.yml, templates/library-python/scripts/app-token.sh
**Covers:** AC-242.3, AC-242.4, AC-242.5
**Goal:** the install (`quality`, `test`) and the image build read the owner's private release-asset wheels with an App token
(Contents read) handed to uv through `~/.netrc`.

**Implementation notes:**
- First, verify by hand on one private release asset that uv installs a `releases/download` URL with the installation token in
  `~/.netrc`. If github.com refuses, stop and report a BLOCKER (design.md, Decisions); change nothing.
- In each install job: `setup-uv` and `bash scripts/app-token.sh wheels --netrc` under `if: vars.PLATFORM_APP_ID != ''`. No
  wheel repo: the notice, and no netrc.
- `docker` job: `secret-files: netrc=...` only when `steps.app.outputs.netrc` is set. Dockerfile: the secret mount
  `id=netrc,target=/root/.netrc,required=false` on both `uv sync` lines; nothing else changes.
- `library-python` is Jinja-rendered (escape as in t6). Its `app-token.sh` is byte-identical to t6's.

**Done when:** the wheels part of AC-242.3, AC-242.4 and AC-242.5 passes (the steps present and conditional; the Dockerfile
builds unchanged without the secret).

## t9 — gitops-app template: Service-ref check, contract pins, alert poll and token check through the App

**Files:** templates/gitops-app/.github/workflows/ci.yml, templates/gitops-app/.github/workflows/alerts.yml, templates/gitops-app/.github/workflows/tokens.yml, templates/gitops-app/scripts/app-token.sh
**Covers:** AC-242.3, AC-242.4, AC-242.5, AC-242.8
**Goal:** the Service-ref check and contract pins read the component repos with a `service-repos` token, and the alert poll
writes issues with an `alerts` token. The token check gets the App credentials.

**Implementation notes:**
- `quality` (service CRDs step) and `contract-pins`: the mint step, then
  `SERVICE_REPOS_READ_TOKEN: ${{ vars.PLATFORM_APP_ID != '' && steps.app.outputs.token || secrets.SERVICE_REPOS_READ_TOKEN || github.token }}`.
  The mint step of `quality` runs only on `pull_request`, like the step that uses it.
- `alerts.yml`: the mint step on the self-hosted runner, then
  `ALERTS_TOKEN: ${{ vars.PLATFORM_APP_ID != '' && steps.app.outputs.token || secrets.ALERTS_TOKEN }}`. A dry run mints too.
- `tokens.yml`: as in t6. `check-service-crds.py`, `check-contract-pins.py` and `alert-poll.sh` don't change.

**Done when:** the gitops-app parts of AC-242.3, AC-242.4, AC-242.5 and AC-242.8 pass.

## t10 — cluster-gitops template: systems check and token check through the App

**Files:** templates/cluster-gitops/.github/workflows/ci.yml, templates/cluster-gitops/.github/workflows/tokens.yml, templates/cluster-gitops/scripts/app-token.sh
**Covers:** AC-242.3, AC-242.4, AC-242.5, AC-242.8
**Goal:** the `check` job reads the registered system repos with a `systems` token.

**Implementation notes:**
- `check` job: `setup-uv`, the mint step, then `GH_TOKEN: ${{ vars.PLATFORM_APP_ID != '' && steps.app.outputs.token || secrets.SYSTEMS_TOKEN }}`.
  `scripts/check.py` doesn't change.
- `tokens.yml` as in t6, and `app-token.sh` is byte-identical.

**Done when:** the cluster parts of AC-242.3, AC-242.4, AC-242.5 and AC-242.8 pass.

## t11 — Guides, template docs and changelog fragment

**Files:** docs/unattended-delivery.md, docs/CLUSTERS.md, docs/dispatch.md, templates/gitops-app/CLAUDE.md.jinja, templates/gitops-app/README.md.jinja, templates/cluster-gitops/CLAUDE.md.jinja, templates/cluster-gitops/README.md.jinja, docs/changelog.d/242-github-app-replaces-platform-tokens.added.md
**Covers:** []
**Goal:** a reader learns the one command, which tokens it replaces (and that GitHub Packages registries keep
`PACKAGES_READ_TOKEN`), how to switch a repo over and delete the old secrets, and how dispatched runs use the App.

**Implementation notes:**
- Guides follow the house style (no spec numbers in guides); `scripts/check-docs.py` passes.
- The template docs replace the per-token setup with `cplat platform app setup`, keeping the token path as the alternative.
- The fragment follows `docs/changelog.d/README.md`.

**Done when:** `devbox run quality` (docs checks) passes and `cplat platform pr-check` accepts the fragment.
