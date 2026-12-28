---
spec_id: 243-doctor-reports-secrets-that-are-set-but
shape: platform
spec_hash: 1373b700c811
summary: "The daily tokens run reports per needed secret and variable whether CI receives it; doctor and the console banner turn that into delivered / not delivered / unchecked rows"
tasks:
  - id: t1
    title: "Needs registry: secret_needs.py"
    files: [scripts/cplat/secret_needs.py, tests/cplat/test_secret_needs.py]
    covers: [AC-243.1, AC-243.7]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t2
    title: "CI side: delivery lines in cplat tokens check"
    files: [scripts/cplat/delivery.py, scripts/cplat/tokens.py, tests/cplat/test_delivery_report.py]
    covers: [AC-243.1]
    parallel_safe: true
    depends_on: [t1]
    done: true
  - id: t3
    title: "Workflows pass DELIVERED_* booleans (8 templates, run store asset)"
    files: [templates/service-python/.github/workflows/tokens.yml, templates/service-go/.github/workflows/tokens.yml, templates/service-java/.github/workflows/tokens.yml, templates/service-dotnet/.github/workflows/tokens.yml, templates/service-typescript/.github/workflows/tokens.yml, templates/web-nextjs/.github/workflows/tokens.yml, templates/gitops-app/.github/workflows/tokens.yml, templates/cluster-gitops/.github/workflows/tokens.yml, scripts/cplat/assets/workflows/cplat-tokens.yml]
    covers: [AC-243.1]
    parallel_safe: true
    depends_on: [t2]
    done: true
  - id: t4
    title: "Doctor delivery rows: doctor_delivery.py and run_checks"
    files: [scripts/cplat/doctor_delivery.py, scripts/cplat/doctor.py, tests/cplat/test_doctor_delivery.py, docs/HOW-IT-WORKS.md, docs/changelog.d/243-secret-delivery.added.md]
    covers: [AC-243.2, AC-243.3, AC-243.4, AC-243.5, AC-243.7]
    parallel_safe: true
    depends_on: [t1, t2]
    done: true
  - id: t5
    title: "Console banner shows delivery rows"
    files: [scripts/cplat/console/sources.py, scripts/cplat/console/layout.py, scripts/cplat/console/static/console.js]
    covers: [AC-243.6]
    parallel_safe: true
    depends_on: [t4]
    done: true
human_steps:
  - "Consumer repos get the extended tokens.yml with /platform:update; until then doctor shows the WARN row with that fix"
  - "Replace .github/workflows/cplat-tokens.yml in the run store with the new asset (cplat runs init leaves an existing file alone), then run `gh workflow run tokens -R <run-store>` once"
---

# Plan — 243 Doctor reports secrets that are set but never reach CI

The contract is [design.md](design.md). Levels: t1 → t2 → t3 and t4 in parallel → t5. No plugin, agent or command prompt changes, so no plugin version bump and no rules register entry.

## t1 — Needs registry: secret_needs.py

**Files:** scripts/cplat/secret_needs.py, tests/cplat/test_secret_needs.py
**Covers:** AC-243.1, AC-243.7
**Goal:** one place that says which secret and variable names the platform needs for a repo (and for the run store), shared by the CI side, the doctor and later spec 242.

**Implementation notes:**
- `Need`, `REPO_NEEDS`, `RUN_STORE_NEEDS` (from `retro_setup.GH_SECRET` and `retro_setup.CLAUDE_SECRETS`), `kind()`, `is_needed()`, `needed()`, `run_store_needs()`, exactly as in design.md.
- `shape(repo)`: `settings.declared_shape(repo)` when declared, else `bash scripts/detect-shape.sh <repo>` through `core.run` (the call the doctor uses today), else `""`.
- Conditions per the design's table: GITOPS via `ship.gitops_apps`, PACKAGES via `doctor_packages.private_package_sources(repo, owner)`, ALERTS by moving today's `check_alerts_token` condition (polled environment, a component with a repo) into a predicate here. Imports stay inside the functions (no import cycle with `doctor`).
- `tokens_workflow_shipped(shape)`: `PLATFORM_ROOT/templates/<shape>/.github/workflows/tokens.yml` exists.
- Unit tests: each condition true and false on tmp repos (copier answers / `.platform-app.yml` / system.yaml fixtures as in `test_alerts_doctor.py`), CI_RUNNER only off github.com.

**Done when:** `tests/cplat/test_secret_needs.py` passes, plus the parts of the AC-243.1/AC-243.7 acceptance tests that ask only which names are needed.

## t2 — CI side: delivery lines in cplat tokens check

**Files:** scripts/cplat/delivery.py, scripts/cplat/tokens.py, tests/cplat/test_delivery_report.py
**Covers:** AC-243.1
**Goal:** `cplat tokens check` prints one `<NAME>: delivered` / `<NAME>: not delivered` line per needed name from the `DELIVERED_*` booleans, and `parse_log` reads those lines back from a run log.

**Implementation notes:**
- `delivery.report(scope, repo_dir, host, slug, env)` and `delivery.parse_log(text)` exactly as in design.md (no `DELIVERED_*` at all → no lines; missing one → the `::warning::` line).
- `tokens.main`: `check` gets `--delivery {repo,run-store}` (default `repo`). After the existing argument and holder validation, print `report(...)` lines, then the token lines as today. Host is from `GITHUB_SERVER_URL`, else `doctor.origin_of(repo_dir)`, else `github.com`.
- The delivery code reads only `DELIVERED_*` keys, never a secret's environment variable, so no value can reach a line.
- Unit tests: true/false/missing per name, the scope lists, no lines without `DELIVERED_*`, a secret value set in the env appears in no line, `parse_log` on a realistic `gh run view --log` excerpt (job/step/timestamp prefix, CRLF, unrelated `NAME: accepted by GitHub` lines).

**Done when:** `tests/cplat/test_delivery_report.py` and the existing spec 235 `tokens check` tests pass, plus the output and no-value parts of AC-243.1.

## t3 — Workflows pass DELIVERED_* booleans (8 templates, run store asset)

**Files:** templates/service-python/.github/workflows/tokens.yml, templates/service-go/.github/workflows/tokens.yml, templates/service-java/.github/workflows/tokens.yml, templates/service-dotnet/.github/workflows/tokens.yml, templates/service-typescript/.github/workflows/tokens.yml, templates/web-nextjs/.github/workflows/tokens.yml, templates/gitops-app/.github/workflows/tokens.yml, templates/cluster-gitops/.github/workflows/tokens.yml, scripts/cplat/assets/workflows/cplat-tokens.yml
**Covers:** AC-243.1
**Goal:** every tokens workflow hands the delivery booleans to `tokens check`, as the design's CI-side contract says.

**Implementation notes:**
- Job-level `env:` with the six `DELIVERED_*` entries from design.md in every template `tokens.yml`. In service-python, write each expression with the Jinja escape `${{ '{{' }} … {{ '}}' }}`.
- The step that runs `token-check.sh` keeps its env and run line byte for byte (spec 235's template test pins them).
- `cplat-tokens.yml`: job env with `DELIVERED_RETRO_GH_TOKEN`, `DELIVERED_CLAUDE_CODE_OAUTH_TOKEN` and `DELIVERED_ANTHROPIC_API_KEY`; run line gains `--delivery run-store`.
- Check with `copier copy ./templates/service-python /tmp/t243 --defaults …` that the rendered file is valid YAML with `${{ secrets.GITOPS_TOKEN != '' }}`.

**Done when:** the template parts of the AC-243.1 acceptance tests and `tests/cplat/test_235_templates.py` pass.

## t4 — Doctor delivery rows: doctor_delivery.py and run_checks

**Files:** scripts/cplat/doctor_delivery.py, scripts/cplat/doctor.py, tests/cplat/test_doctor_delivery.py, docs/HOW-IT-WORKS.md, docs/changelog.d/243-secret-delivery.added.md
**Covers:** AC-243.2, AC-243.3, AC-243.4, AC-243.5, AC-243.7
**Goal:** `cplat platform doctor` shows for every needed, listed name whether the last `tokens` run (≤ 7 days) saw it, with the exact rows and fixes of design.md, and starts no run.

**Implementation notes:**
- Seams `now`, `last_run`, `run_log`, `listed`, `is_private`, `org_plan` and `store_workflow`, as in design.md. `gh api --hostname <host>` for API calls. `GH_HOST=<host>` in the env of `gh run list` / `gh run view --log` (they have no `--hostname`). 10 s timeout each, never raise.
- `listed()`: `repos/<slug>/actions/{secrets|variables}` (failure → `None`), `…/organization-{secrets|variables}`, `repos/<slug>/environments`, then each environment's list (failures → empty). `per_page=100`.
- `result(host, slug, workflow)`: one `last_run` and one `run_log` per holder, `parse_log` from `delivery.py`, freshness `<= 7 days`.
- `rows(repo)` / `apply(rows, repo)`: the holders (the repo only with a local or shipped `tokens.yml`; the run store when configured), the four cases, DELIVERY_FIX / RUN_FIX wording, the `delivery` key, in-place replacement by name, new names appended.
- `doctor.run_checks`: `_with_token_issues(doctor_delivery.apply(_all_checks(...), repo), repo)`. `_with_token_issues` skips the detail rewrite for rows with a `delivery` key.
- `check_service_repos_token`, `check_alerts_token`, `check_ci_runner` call `secret_needs` predicates for their "is it needed" part. Texts and statuses stay unchanged; their existing tests guard it.
- `docs/HOW-IT-WORKS.md`: one sentence after the "Platform tokens" bullet, covering the delivery lines, the doctor rows and the 7 days. Changelog fragment (`added`).
- Unit tests: each case of the design's table with the seams replaced, `since <date>` vs `never`, the four RUN_FIX variants, no rows without an origin or with an unreadable list, library shape without `tokens.yml` keeps its row, and no `gh workflow run` is ever called.

**Done when:** the acceptance tests for AC-243.2 to AC-243.5 and AC-243.7 pass, plus `tests/cplat/test_doctor_delivery.py`, `test_235_read_side.py`, `test_alerts_doctor.py`, `test_service_ref.py` and `test_doctor_ci_runner_1350.py`.

## t5 — Console banner shows delivery rows

**Files:** scripts/cplat/console/sources.py, scripts/cplat/console/layout.py, scripts/cplat/console/static/console.js
**Covers:** AC-243.6
**Goal:** the console's setup banner names each FAIL or WARN delivery row with the doctor's own text and fix.

**Implementation notes:**
- `sources.banner`: append `{"piece", "detail", "fix"}` for rows with a `delivery` key and status not `ok`, after the prerequisite entries.
- `layout._banner` and `console.js applyState`: an entry with `detail` renders `<strong>piece</strong>: detail. fix: <fix>` (fix through `_fix()` / text nodes, never innerHTML). The heading switches only when every entry has `detail`. Update the `layout.py` docstring of the state document.
- `inbox._missing_pieces` and `system_page._banner_names` stay as they are (they look up `claude`, `gh` and `kube:<env>` only).

**Done when:** the AC-243.6 acceptance tests pass, plus the existing console banner tests (spec 122).
