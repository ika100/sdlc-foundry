---
spec_id: 293-interactive-sessions-can-use-the-owner-s
shape: platform
spec_hash: a4191ac07566
summary: "cplat system github-access limited|full|show limits interactive sessions of one system to its repos through the owner's GitHub App (SessionStart hook, gh shim, credential helper, SSH rewrite); the App gains checks/actions read; seven named cplat steps use the full login"
tasks:
  - id: t1
    title: "ghapp: checks/actions read, session purpose, optional and granted permissions, helper honours CPLAT_GH_LOGIN"
    files: [scripts/cplat/ghapp.py, tests/cplat/test_ghapp.py]
    covers: [AC-293.1, AC-293.2, AC-293.4, AC-293.5, AC-293.6]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t9
    title: "Guide section on limited GitHub access and changelog fragment"
    files: [docs/unattended-delivery.md, docs/changelog.d/293-limited-github-access.added.md]
    covers: [AC-293.8]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t3
    title: "ghaccess: setting, cplat system github-access, session env, shim, full-login helpers, SessionStart hook"
    files: [scripts/cplat/ghaccess.py, scripts/cplat/cplat.py, scripts/cplat/core.py, plugins/shared/hooks/hooks.json, plugins/shared/.claude-plugin/plugin.json, .claude-plugin/marketplace.json, plugins/shared/README.md, tests/cplat/test_ghaccess.py, tests/cplat/test_repo_env_941.py]
    covers: [AC-293.3, AC-293.4, AC-293.5, AC-293.6, AC-293.7]
    parallel_safe: true
    depends_on: [t1]
    done: true
  - id: t5
    title: "Doctor: warning for missing checks/actions read, unreadable credential lists"
    files: [scripts/cplat/doctor_app.py, tests/cplat/test_doctor_app.py]
    covers: [AC-293.2, AC-293.4]
    parallel_safe: true
    depends_on: [t1]
    done: true
  - id: t2
    title: "cplat platform app setup: permissions step, full login for the whole run"
    files: [scripts/cplat/ghapp_setup.py, tests/cplat/test_ghapp_setup.py]
    covers: [AC-293.1, AC-293.7]
    parallel_safe: true
    depends_on: [t1, t3]
    done: true
  - id: t4
    title: "Dispatcher units: shared shim, strip a session's limit, purpose unit"
    files: [scripts/cplat/dispatch_app.py, tests/cplat/test_dispatch_app.py]
    covers: [AC-293.4]
    parallel_safe: true
    depends_on: [t3]
    done: true
  - id: t6
    title: "Full-login steps: login name, run store, platform issue, repo creation and branch protection"
    files: [scripts/cplat/core.py, scripts/cplat/runs_store.py, scripts/cplat/feedback.py, scripts/cplat/autoissue.py, scripts/cplat/newsvc.py]
    covers: [AC-293.7]
    parallel_safe: true
    depends_on: [t3]
    done: true
  - id: t7
    title: "Full-login step: the cluster repo pull request and cluster repo creation"
    files: [scripts/cplat/clusterops.py, scripts/cplat/clusterrepo.py]
    covers: [AC-293.7]
    parallel_safe: true
    depends_on: [t3]
    done: true
  - id: t8
    title: "Full-login step: pushing a /platform:update branch that changes workflow files"
    files: [scripts/cplat/pr_open.py, scripts/cplat/fleet_pr.py]
    covers: [AC-293.7]
    parallel_safe: true
    depends_on: [t3]
    done: true
  - id: t10
    title: "pr wait: say when GitHub refuses a rerun or cancel in a limited session"
    files: [scripts/cplat/ship.py]
    covers: [AC-293.4]
    parallel_safe: true
    depends_on: [t3]
    done: true
human_steps:
  - "Early probe (spec note): with an App that has the permissions of AC-293.1, mint a session token for a private repo with an open PR and run `gh pr checks <pr>` and `gh api repos/<o>/<r>/commits/<sha>/status`; if commit statuses or checks are missing, stop and decide whether the App gets more access"
  - "Owner of an existing App: run `cplat platform app setup` in the system or cluster repo once and grant Checks: read and Actions: read in the page it opens, then accept them on the installation"
---

# Plan — 293 Interactive sessions can use the owner's GitHub App

Design and contract: [design.md](design.md). Levels: t1, t9 → t3, t5 → t2, t4, t6, t7, t8, t10.

## t1 — ghapp: checks/actions read, session purpose, optional and granted permissions, helper honours CPLAT_GH_LOGIN

**Files:** scripts/cplat/ghapp.py, tests/cplat/test_ghapp.py
**Covers:** AC-293.1, AC-293.2, AC-293.4, AC-293.5, AC-293.6
**Goal:** the App's permission set gains `checks: read` and `actions: read`; a `session` purpose mints for the session's repos with
all of them required; `unit` asks the two new ones only when the installation grants them, so old Apps keep working.

**Implementation notes:**
- First, when this host holds an App key (`ghapp.stored(<owner>)`): run the probe of `human_steps` against a private repo; if
  checks or commit statuses are missing, stop with a BLOCKER (spec note) and do nothing else.
- `APP_PERMISSIONS`, `NEW_PERMISSIONS`, `PURPOSES["session"]`, `UNIT_OPTIONAL` exactly as in design.md.
- `Token.granted` (default empty) and `AppError.missing` (default empty); `missing_permissions(granted, wanted)` where `write`
  satisfies `read`.
- `_installation` returns the id and the first repo's `permissions`; `mint(..., optional=)` checks required permissions before
  the POST and adds granted optional ones; 422 stays `permission missing`.
- `installation_permissions(app, repo)` for doctor and setup (JWT, `GET /repos/{o}/{r}/installation`).
- `_unit_token` becomes `_app_env_token(purpose)` for `unit` and `session` (same env variables); `unit` passes `UNIT_OPTIONAL`.
- `git-credential get`: purpose from `CPLAT_APP_PURPOSE` (default `unit`); with `CPLAT_GH_LOGIN` set, hand stdin to
  `$CPLAT_REAL_GH auth git-credential get` and relay its output and exit code.
- Update the four-permission assertion in `test_ghapp.py` (AC-293.1 replaces AC-242.1); add unit tests for optional, granted,
  missing and the delegation.

**Done when:** `test_ghapp.py` and the acceptance tests of AC-293.2 (unit and CI mints of an old App) and of the session token
part of AC-293.4/293.6 pass.

## t9 — Guide section on limited GitHub access and changelog fragment

**Files:** docs/unattended-delivery.md, docs/changelog.d/293-limited-github-access.added.md
**Covers:** AC-293.8
**Goal:** the section "One GitHub App instead of personal tokens" says what limited access is and how to use it.

**Implementation notes:**
- Update the permission sentence (Contents, Pull requests, Issues write; Metadata, Checks, Actions read; no Workflows).
- A subsection "Limit a session to one system": `cplat system github-access limited|full|show` in the system repo, effect on
  sessions started afterwards, the start line, which commands keep working (gh, git over HTTPS and SSH, `cplat pr wait`).
- Say plainly: a guardrail, not a security boundary, because the full login stays on the machine; made for one person, not teams.
- Owners of an existing App: run `cplat platform app setup`, grant Checks and Actions read on the page it opens, accept them on
  the installation; until then units and CI keep working and doctor warns.
- What does not work in a limited session, use a terminal outside it: pushing workflow files by hand, GitHub Packages reads with
  `gh auth token` (also in `devbox run cluster-up`), `gh api user`; reruns and cancels of CI runs (Actions read only).
- The seven steps that print `using your full GitHub login: <step>`.
- Fragment format per `docs/changelog.d/README.md`.

**Done when:** the AC-293.8 acceptance test passes and `devbox run ci` docs checks (links, site structure) are green.

## t3 — ghaccess: setting, cplat system github-access, session env, shim, full-login helpers, SessionStart hook

**Files:** scripts/cplat/ghaccess.py, scripts/cplat/cplat.py, scripts/cplat/core.py, plugins/shared/hooks/hooks.json,
plugins/shared/.claude-plugin/plugin.json, .claude-plugin/marketplace.json, plugins/shared/README.md, tests/cplat/test_ghaccess.py,
tests/cplat/test_repo_env_941.py
**Covers:** AC-293.3, AC-293.4, AC-293.5, AC-293.6, AC-293.7
**Goal:** the new module of the design's contract, the command, the hook that applies the limit to sessions, and the helpers
the full-login tasks call.

**Implementation notes:**
- Setting store at `settings.user_file().parent / "github-access.json"` (0700/0600, lower-case slug keys, atomic write).
- `limited`: repos, one `ghapp.mint` with `PURPOSES["session"]`, reason mapping and the exact lines of the contract; nothing
  written on failure. `full`, `show` as specified.
- `write_shim(env)` (moved from `dispatch_app._write_shim`, text with `CPLAT_APP_PURPOSE`), `session_env`, `SESSION_GIT`,
  `strip_env`, `KEEP_ENV`.
- `session-start`: no network; inherited `CPLAT_GH_ACCESS` wins; component repos find the system via the first
  `.platform-app.yml` slug and add their own slug; system repos add the components of their `system.yaml`; `export` lines
  appended to `$CLAUDE_ENV_FILE`; the JSON output of the contract.
- `limited()`, `full_login`, `full_login_scope`, `full_login_for`, `update_push_step` (diff against `origin/<base>` touches
  `.platform-version` and `.github/workflows/`).
- `cplat.py`: `"github-access": ("ghaccess", [])` in `NOUNS["system"]`.
- `core.repo_env` keeps `ghaccess.KEEP_ENV` (import inside the function, `core` must not import `ghaccess` at load);
  adjust `test_repo_env_941.py` for the kept names.
- `hooks.json`: the `SessionStart` entry of the contract after the devbox entry; `shared` 2.2.3 → 2.3.0 in `plugin.json` and
  `marketplace.json`; README "Hooks" gets one bullet. Run `devbox run validate`.

**Done when:** `test_ghaccess.py`, the AC-293.3 acceptance tests, and the session parts of AC-293.4/293.5/293.6 that need no
other task (env of a started session, SSH rewrite, failed mint without fallback) pass.

## t5 — Doctor: warning for missing checks/actions read, unreadable credential lists

**Files:** scripts/cplat/doctor_app.py, tests/cplat/test_doctor_app.py
**Covers:** AC-293.2, AC-293.4
**Goal:** doctor warns, never fails, when the App lacks the two new permissions, and a limited session's unreadable secret list
does not fail the `github app` row (so `ship start` works there).

**Implementation notes:**
- `_listed` keeps `None` apart from empty; when both lists are `None`, skip the credentials check.
- With the host key: after the passing mint, `missing_permissions(token.granted, NEW_PERMISSIONS)` gives the warn row of the
  contract; without the key, read `gh api apps/<app>` `.permissions`; an unreadable answer adds nothing.
- `ship.py`'s refusal reads only `fail` rows already: check, do not change it.

**Done when:** `test_doctor_app.py` and the doctor/ship-start acceptance tests of AC-293.2 pass.

## t2 — cplat platform app setup: permissions step, full login for the whole run

**Files:** scripts/cplat/ghapp_setup.py, tests/cplat/test_ghapp_setup.py
**Covers:** AC-293.1, AC-293.7
**Goal:** a new App gets the six permissions; an existing App missing some is named, its permissions page opened once, and the
run waits for the installation to accept them; every `gh` call of setup uses the person's login with the announced step.

**Implementation notes:**
- The manifest's `default_permissions` is the new `APP_PERMISSIONS` (from t1); update the manifest assertion in the test.
- Permissions step after `_install`: `GET /app` and the installation's `permissions`; lines, browser page and polling exactly as
  in the contract; a remaining gap is a failed line, the selection still runs, exit 1.
- No browser on a later run unless the selection must grow or a permission is missing.
- The `gh` seam passes `ghaccess.full_login(f"set up the GitHub App {ghapp.app_name(owner)}")` into its env.

**Done when:** `test_ghapp_setup.py` and the AC-293.1 acceptance tests pass, plus the setup row of AC-293.7.

## t4 — Dispatcher units: shared shim, strip a session's limit, purpose unit

**Files:** scripts/cplat/dispatch_app.py, tests/cplat/test_dispatch_app.py
**Covers:** AC-293.4
**Goal:** units keep their own reach (AC-242.6) when the dispatcher runs inside a limited session, and use the shared shim.

**Implementation notes:**
- `unit_env` starts from `ghaccess.strip_env(env)` (also when it returns early without a stored key).
- Use `ghaccess.write_shim`; set `CPLAT_APP_PURPOSE=unit` and `CPLAT_REAL_GH`.
- Update the shim-text assertions in `test_dispatch_app.py`.

**Done when:** `test_dispatch_app.py` passes and a unit env built from a limited session's env holds only the unit's repos.

## t6 — Full-login steps: login name, run store, platform issue, repo creation and branch protection

**Files:** scripts/cplat/core.py, scripts/cplat/runs_store.py, scripts/cplat/feedback.py, scripts/cplat/autoissue.py,
scripts/cplat/newsvc.py
**Covers:** AC-293.7
**Goal:** four steps of AC-293.7 use the full login and say so in a limited session.

**Implementation notes:**
- `core.gh_login`: env from `ghaccess.full_login("read your login name")` instead of the literal `CPLAT_GH_LOGIN`.
- `runs_store.gh`: `full_login(f"use the run store {slug}")`; `feedback.create_issue` and `autoissue.gh` (only when the
  platform host is set) `full_login(f"file an issue in {repo}")`.
- `newsvc.py`: the `gh repo create` (with its `--push`), topic and protection calls in `full_login_scope` of `create repo
  <slug>` and `set branch protection of <slug>`; the repo's later pushes stay on the App token.

**Done when:** the AC-293.7 acceptance tests for these steps pass.

## t7 — Full-login step: the cluster repo pull request and cluster repo creation

**Files:** scripts/cplat/clusterops.py, scripts/cplat/clusterrepo.py
**Covers:** AC-293.7
**Goal:** every call to the cluster repo that lists the system runs with the full login, announced once.

**Implementation notes:**
- `clusterops.cluster_repos`, `cluster_yaml`, `clone` and the GitHub methods of `Target` (`open_url`, `merged`, `work`,
  `propose`, `extend`) run in `full_login_for(<cluster slug>, f"open a pull request in the cluster repo {slug}")`; a `Target` of
  a repo inside the session (the system repo in `migrate6`) stays on the App token.
- `clusterrepo._pr` the same; `clusterrepo.create` under `create repo <slug>`.
- Local targets (`--no-github`) never print the line.

**Done when:** the cluster-PR acceptance test of AC-293.7 passes and the existing clusterops/clusterrepo tests stay green.

## t8 — Full-login step: pushing a /platform:update branch that changes workflow files

**Files:** scripts/cplat/pr_open.py, scripts/cplat/fleet_pr.py
**Covers:** AC-293.7
**Goal:** the push of an update branch that changes workflow files uses the full login; every other push stays on the App token.

**Implementation notes:**
- Before `git push`, `ghaccess.update_push_step(repo, base, branch, slug)`; when it answers, run that push alone with
  `full_login(step)` in its env; `gh pr create` afterwards keeps the App token.
- `fleet_pr` both push forms (`--force-with-lease` and `-u`) the same way.

**Done when:** the update-push acceptance test of AC-293.7 passes; a branch with workflow changes but no `.platform-version`
change pushes on the App token.

## t10 — pr wait: say when GitHub refuses a rerun or cancel in a limited session

**Files:** scripts/cplat/ship.py
**Covers:** AC-293.4
**Goal:** `cplat pr wait` stays usable in a limited session; a rerun or cancel GitHub refuses (Actions read only) is said with
the command to run outside the session.

**Implementation notes:**
- The seven `gh run rerun|cancel` calls keep `check=False`; read the result and, when it failed with `HTTP 403` while
  `ghaccess.limited()`, print the line of the contract. The wait logic does not change.

**Done when:** the `cplat pr wait` part of the AC-293.4 acceptance tests passes and the existing ship/pr-wait tests stay green.
