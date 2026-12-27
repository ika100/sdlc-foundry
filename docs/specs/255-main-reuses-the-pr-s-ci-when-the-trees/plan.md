---
spec_id: 255-main-reuses-the-pr-s-ci-when-the-trees
shape: platform
spec_hash: "1abaf79f783d"
summary: Same-repo PRs push both architectures by digest with a record; main's ci re-tags them when the trees match, else runs in full
tasks:
  - id: t1
    title: Structure checks accept the reuse form of the gate jobs; AC-186.6 superseded
    files: [scripts/shapes.py, tests/cplat/test_shapes_pr_job_name.py, tests/cplat/test_newsvc.py, tests/cplat/test_214_service_typescript.py, tests/cplat/test_218_service_dotnet.py, tests/cplat/test_ci_extra.py, tests/cplat/test_1375_ci_docs_and_tags.py, tests/cplat/test_186_templates.py, tests/cplat/test_242_templates.py, tests/cplat/test_ci_templates.py, docs/specs/186-the-journey-waits-less/spec.md]
    covers: [AC-255.10, AC-255.11]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t2
    title: scripts/image-reuse.sh (record, decide) in the six image templates
    files: [templates/service-python/scripts/image-reuse.sh, templates/service-go/scripts/image-reuse.sh, templates/service-java/scripts/image-reuse.sh, templates/service-typescript/scripts/image-reuse.sh, templates/service-dotnet/scripts/image-reuse.sh, templates/web-nextjs/scripts/image-reuse.sh, scripts/sync-template-copies.py, tests/cplat/test_image_reuse_script.py]
    covers: [AC-255.1, AC-255.3, AC-255.5, AC-255.6, AC-255.9]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t3
    title: service-python ci.yml reuses the PR image on main
    files: [templates/service-python/.github/workflows/ci.yml, templates/service-python/CLAUDE.md]
    covers: [AC-255.1, AC-255.2, AC-255.3, AC-255.4, AC-255.5, AC-255.6, AC-255.7, AC-255.9, AC-255.10]
    parallel_safe: true
    depends_on: [t1, t2]
    done: true
  - id: t4
    title: service-go ci.yml reuses the PR image on main (VERSION=main)
    files: [templates/service-go/.github/workflows/ci.yml]
    covers: [AC-255.1, AC-255.2, AC-255.3, AC-255.4, AC-255.5, AC-255.6, AC-255.8, AC-255.9, AC-255.10]
    parallel_safe: true
    depends_on: [t1, t2]
    done: true
  - id: t5
    title: service-java ci.yml reuses the PR image on main
    files: [templates/service-java/.github/workflows/ci.yml]
    covers: [AC-255.1, AC-255.2, AC-255.3, AC-255.4, AC-255.5, AC-255.6, AC-255.9, AC-255.10]
    parallel_safe: true
    depends_on: [t1, t2]
    done: true
  - id: t6
    title: service-typescript ci.yml reuses the PR image on main
    files: [templates/service-typescript/.github/workflows/ci.yml]
    covers: [AC-255.1, AC-255.2, AC-255.3, AC-255.4, AC-255.5, AC-255.6, AC-255.9, AC-255.10]
    parallel_safe: true
    depends_on: [t1, t2]
    done: true
  - id: t7
    title: service-dotnet ci.yml reuses the PR image on main
    files: [templates/service-dotnet/.github/workflows/ci.yml]
    covers: [AC-255.1, AC-255.2, AC-255.3, AC-255.4, AC-255.5, AC-255.6, AC-255.9, AC-255.10]
    parallel_safe: true
    depends_on: [t1, t2]
    done: true
  - id: t8
    title: web-nextjs ci.yml reuses the PR image on main
    files: [templates/web-nextjs/.github/workflows/ci.yml]
    covers: [AC-255.1, AC-255.2, AC-255.3, AC-255.4, AC-255.5, AC-255.6, AC-255.9, AC-255.10]
    parallel_safe: true
    depends_on: [t1, t2]
    done: true
  - id: t9
    title: Template guide and changelog fragment
    files: [docs/templates.md, docs/changelog.d/255-main-reuses-the-pr-image.changed.md]
    covers: []
    parallel_safe: true
    depends_on: []
    done: true
  - id: t10
    title: Fixes from the real run - image-record runs on PRs, unattested reuse, skipped job names
    files: [templates/service-python/.github/workflows/ci.yml, templates/service-go/.github/workflows/ci.yml, templates/service-java/.github/workflows/ci.yml, templates/service-typescript/.github/workflows/ci.yml, templates/service-dotnet/.github/workflows/ci.yml, templates/web-nextjs/.github/workflows/ci.yml, templates/service-python/scripts/image-reuse.sh, templates/service-go/scripts/image-reuse.sh, templates/service-java/scripts/image-reuse.sh, templates/service-typescript/scripts/image-reuse.sh, templates/service-dotnet/scripts/image-reuse.sh, templates/web-nextjs/scripts/image-reuse.sh, tests/cplat/test_image_reuse_script.py, tests/cplat/fixtures/gates/main-run-view.json, tests/cplat/fixtures/gates/manifest.yml, tests/cplat/fixtures/gates/tag-run-view.json]
    covers: [AC-255.1, AC-255.3, AC-255.5, AC-255.12]
    parallel_safe: false
    depends_on: [t3, t4, t5, t6, t7, t8]
    done: true
  - id: t11
    title: One job publishes the reused image and dispatches the dev pin (#1690)
    files: [templates/service-python/.github/workflows/ci.yml, templates/service-go/.github/workflows/ci.yml, templates/service-java/.github/workflows/ci.yml, templates/service-typescript/.github/workflows/ci.yml, templates/service-dotnet/.github/workflows/ci.yml, templates/web-nextjs/.github/workflows/ci.yml, scripts/cplat/comprelease.py, tests/cplat/test_255_reuse_workflows.py, tests/cplat/test_186_templates.py, tests/cplat/test_1375_ci_docs_and_tags.py, docs/templates.md, docs/adr/168-main-reuses-the-pr-image.md]
    covers: [AC-255.4, AC-255.6, AC-255.7, AC-255.13]
    parallel_safe: false
    depends_on: [t10]
    done: true
---

# Plan — 255 Main reuses the PR's CI when the trees match

The contract (job names, guards, the script's inputs, outputs, reasons and record schema) is in [design.md](design.md). Level 1 (t1, t2, t9) prepares the checks, the script and the docs. Level 2 (t3–t8) changes one template workflow each.

## t1 — Structure checks accept the reuse form of the gate jobs; AC-186.6 superseded

**Files:** scripts/shapes.py, tests/cplat/test_shapes_pr_job_name.py, tests/cplat/test_newsvc.py, tests/cplat/test_214_service_typescript.py, tests/cplat/test_218_service_dotnet.py, tests/cplat/test_ci_extra.py, tests/cplat/test_1375_ci_docs_and_tags.py, tests/cplat/test_186_templates.py, tests/cplat/test_242_templates.py, tests/cplat/test_ci_templates.py, docs/specs/186-the-journey-waits-less/spec.md
**Covers:** AC-255.10, AC-255.11
**Goal:** Make every guard that pins today's exact workflow shape accept both today's form and the reuse form from design.md, so that the six template tasks can land one at a time and in parallel. Strike AC-186.6, whose "no image on a pull request" AC-255.1 reverses.

**Implementation notes:**
- `scripts/shapes.py`: add `pr_job_name(name)` (design.md, `scripts/shapes.py`). The `ci_checks` check (`name: {name}\n` in the text) and `_check_ci_extra` (the regex `^    name: ci-extra`) compare the names of `workflow(ci)` through it. Library and gitops-app results stay the same (AC-255.11).
- `test_shapes_pr_job_name.py`: the literal passes through, the reuse expression gives its fallback, a malformed expression comes back unchanged, and the service-python escape form is handled after `workflow()`.
- `test_newsvc.py:209`, `test_214:191`, `test_218:~237`: compare `ci_checks` against `{shapes.pr_job_name(j["name"]) …}` of the parsed workflow.
- `test_ci_extra.py` (AC-086.3): `pr_job_name(job["name"]) == "ci-extra"`; `needs` is `None`, `"changes"` or `["changes", "reuse"]`. The guarded behaviour is unchanged: ci-extra waits for no gate.
- `test_1375`: code jobs, `docker` and `security` need `changes` and nothing but `changes`/`reuse`. A step `if` equals X after removing a leading `env.REUSED != 'true' && ` (and the parentheses around X).
- `test_242_templates.py`: the mint step and setup-uv `if` equal `MINT_IF` after the same prefix strip.
- `test_186_templates.py`:
  - The docker `needs` holds `changes` and nothing but `changes`/`reuse`.
  - The docker name is `docker (${{ matrix.arch }})` or the reuse `format(…)` of design.md.
  - Delete `test_a_pull_request_pushes_no_image_ac_186_6`: AC-255.1 replaces it, and the testers write that test.
  - The AC-186.7 tests stay as they are.
- `test_ci_templates.py::test_trivy_resolves_the_digest_for_the_matrix_architecture`: 2 Trivy steps (today) or 4 (`docker` plus `image-scan`), each with `TRIVY_PLATFORM: linux/<matrix.arch>`.
- `docs/specs/186-the-journey-waits-less/spec.md`: `- ~~**AC-186.6**~~ superseded by AC-255.1 on <today>: <the old text unchanged>`, plus the Changelog line `- <today> AC-186.6 superseded by AC-255.1 (spec 255: same-repository PRs push the image by digest for main's reuse)`. Check that `cplat spec hash 186` is unchanged.

**Done when:** `devbox run test-fast` and `uv run scripts/shapes.py check` pass on today's templates, `cplat spec check` passes for 186, and `pr_job_name` has its unit tests.

## t2 — scripts/image-reuse.sh (record, decide) in the six image templates

**Files:** templates/service-python/scripts/image-reuse.sh, templates/service-go/scripts/image-reuse.sh, templates/service-java/scripts/image-reuse.sh, templates/service-typescript/scripts/image-reuse.sh, templates/service-dotnet/scripts/image-reuse.sh, templates/web-nextjs/scripts/image-reuse.sh, scripts/sync-template-copies.py, tests/cplat/test_image_reuse_script.py
**Covers:** AC-255.1, AC-255.3, AC-255.5, AC-255.6, AC-255.9
**Goal:** The script that writes the PR's `image-record` and decides on main whether to reuse it, exactly as the design.md contract states (inputs, check order, reason texts, outputs, summary).

**Implementation notes:**
- `record`: build the JSON with `jq -n`; `tree` comes from `git rev-parse HEAD^{tree}`; the `arch` is the directory name after `digests-`; exit 1 with one stderr line on a bad input.
- `decide`: `set -uo pipefail` without `-e`. Every command goes through a helper that turns a failure into `full run: lookup failed: <what> (<first error line>)`, and the script exits 0 on every path (a `trap … ERR` as a backstop). It writes `reuse=true` and the other outputs only after the last check passed.
- Validate every value before writing it to `$GITHUB_OUTPUT`: numbers for `pr`/`run`, 40-hex `tree`, `^sha256:[0-9a-f]{64}$` digests, and arch names from `^[a-z0-9_]+$`. The workflow puts the outputs into job names and env, never inline into `run:`.
- Jobs: exclude `docker (publish …`, which a PR run lists as skipped. Changed files: use `--paginate` and also read `previous_filename`. Compare the count with `changed_files` (the API stops at 3000).
- The summary: the first line, the attestation note when `ATTEST` is not `true`, and the gate table with job links.
- No `{{`, `{%` or `{#` anywhere, since service-python renders it through Jinja: no `${#…}`.
- `sync-template-copies.py`: five pairs from service-python to service-go, service-java, service-typescript, service-dotnet and web-nextjs (`# spec 255`).
- `test_image_reuse_script.py` (unit, fake `gh`/`docker` on PATH as in `test_1375`): the Jinja-token guard, rejection of a malformed digest or run id, the `record` exit-1 paths, and `--check` of the copy sync passing.

**Done when:** `python3 -I scripts/sync-template-copies.py --check` passes, the unit tests pass, and the AC-255.3, AC-255.5 and AC-255.9 acceptance tests that drive the script pass.

## t3 — service-python ci.yml reuses the PR image on main

**Files:** templates/service-python/.github/workflows/ci.yml, templates/service-python/CLAUDE.md
**Covers:** AC-255.1, AC-255.2, AC-255.3, AC-255.4, AC-255.5, AC-255.6, AC-255.7, AC-255.9, AC-255.10
**Goal:** Apply the design.md workflow contract to service-python.

**Implementation notes:**
- Add `PUSH_DIGEST` and the matrix expression.
- Add the jobs `reuse`, `image-record` and `image-scan` (`image-scan` directly after `docker`).
- Gate jobs: computed names, `needs: [changes, reuse]`, `env: REUSED`, the evidence step, and guards on every existing step.
- `docker`: computed name, `needs: [changes, reuse]`, the added permissions, the `reused` step, `PUSH_DIGEST` in place of `PUBLISH`, and the attest and notice steps.
- Leave `docker-publish`, `pin-dev`, `main-ci` and `release-image` untouched.
- Every `${{ … }}` uses the Copier escape `${{ '{{' }} … {{ '}}' }}`. `format('… #{0} …')` is safe, but check that no `{#` appears.
- Keep `bash scripts/accepted-cves.sh` and its checkout without an `if` (AC-232.2), and keep the `devbox run <gate>` run strings byte-identical (AC-255.10).
- `CLAUDE.md`, "Docker image pipeline": the PR row says that a same-repository PR pushes both architectures by digest without a tag and uploads `image-record`, and that fork and Dependabot PRs build only. Add one sentence: main re-tags the PR's image when the trees match, and otherwise builds.
- Render with copier and run `actionlint` on the result.

**Done when:** the AC-255.1–.6, .9 and .10 acceptance tests for service-python pass, the t1 guards and `shapes.py check` pass, and `test_rendered_workflows_keep_the_expressions` passes. AC-255.7 is measured in the next recorded journey.

## t4 — service-go ci.yml reuses the PR image on main (VERSION=main)

**Files:** templates/service-go/.github/workflows/ci.yml
**Covers:** AC-255.1, AC-255.2, AC-255.3, AC-255.4, AC-255.5, AC-255.6, AC-255.8, AC-255.9, AC-255.10
**Goal:** The t3 changes for service-go, plus the build argument of AC-255.8.

**Implementation notes:**
- The workflow uses raw `${{ }}`, with no Copier escape.
- Both build steps: `build-args: VERSION=main`, with the design.md comment, in place of `${{ github.ref_name }}`.

**Done when:** the service-go acceptance tests for the covered criteria (AC-255.8 included) pass, along with the t1 guards and `shapes.py check`.

## t5 — service-java ci.yml reuses the PR image on main

**Files:** templates/service-java/.github/workflows/ci.yml
**Covers:** AC-255.1, AC-255.2, AC-255.3, AC-255.4, AC-255.5, AC-255.6, AC-255.9, AC-255.10
**Goal:** The t3 changes for service-java, with raw `${{ }}`.

**Implementation notes:**
- Keep the `PACKAGES_READ_TOKEN` `env`/`secret-envs` on `build-try`/`build-retry` (AC-104.11, #1370).

**Done when:** the service-java acceptance tests for the covered criteria pass, along with the t1 guards and `shapes.py check`.

## t6 — service-typescript ci.yml reuses the PR image on main

**Files:** templates/service-typescript/.github/workflows/ci.yml
**Covers:** AC-255.1, AC-255.2, AC-255.3, AC-255.4, AC-255.5, AC-255.6, AC-255.9, AC-255.10
**Goal:** The t3 changes for service-typescript, with raw `${{ }}`.

**Implementation notes:**
- Guard the `devbox run install` steps (`NODE_AUTH_TOKEN`) like every other step. Their existing `if` stays after the `env.REUSED != 'true' && ` prefix.

**Done when:** the service-typescript acceptance tests for the covered criteria pass, along with the t1 guards and `shapes.py check`.

## t7 — service-dotnet ci.yml reuses the PR image on main

**Files:** templates/service-dotnet/.github/workflows/ci.yml
**Covers:** AC-255.1, AC-255.2, AC-255.3, AC-255.4, AC-255.5, AC-255.6, AC-255.9, AC-255.10
**Goal:** The t3 changes for service-dotnet, with raw `${{ }}`.

**Implementation notes:**
- Same contract as t3. The gate names come from the shape's `ci_checks` (`quality (dotnet format + analyzers)` and so on).

**Done when:** the service-dotnet acceptance tests for the covered criteria pass, along with the t1 guards and `shapes.py check`.

## t8 — web-nextjs ci.yml reuses the PR image on main

**Files:** templates/web-nextjs/.github/workflows/ci.yml
**Covers:** AC-255.1, AC-255.2, AC-255.3, AC-255.4, AC-255.5, AC-255.6, AC-255.9, AC-255.10
**Goal:** The t3 changes for web-nextjs, with raw `${{ }}`.

**Implementation notes:**
- Guard the `devbox run install` steps as in t6.

**Done when:** the web-nextjs acceptance tests for the covered criteria pass, along with the t1 guards and `shapes.py check`.

## t9 — Template guide and changelog fragment

**Files:** docs/templates.md, docs/changelog.d/255-main-reuses-the-pr-image.changed.md
**Covers:** (none: documentation)
**Goal:** Users and template authors can see the new behaviour.

**Implementation notes:**
- `docs/templates.md`, `ci.yml` row: a same-repository PR pushes both architectures by digest, attests them and uploads `image-record`. `reuse` on main re-tags those digests when the trees match and the PR changed no workflow, Dockerfile or `.trivyignore.yaml`, and otherwise runs every job. Name the reused job form `<gate> (reused from PR #<n> run <id>)`.
- New row for `scripts/image-reuse.sh`: platform-owned, one byte-identical copy per image template, synced by `scripts/sync-template-copies.py`, and free of Jinja tokens.
- Fragment (`changed`): **Main reuses the image and gates of the merged PR's CI run when the trees match (spec 255).** Write what changed, the dev pin about two minutes sooner, and that it takes effect through `/platform:update`. Use relative links from `docs/changelog.d/`.

**Done when:** `scripts/check-docs.py` (or `devbox run validate`), the Markdown link check and `scripts/release-check.py rows` pass.

## t10 — Fixes from the real run (decided by the user 2026-12-19)

**Files:** the six `ci.yml` and `scripts/image-reuse.sh` copies, tests/cplat/test_image_reuse_script.py, tests/cplat/fixtures/gates/main-run-view.json, tests/cplat/fixtures/gates/manifest.yml, tests/cplat/fixtures/gates/tag-run-view.json
**Covers:** AC-255.1, AC-255.3, AC-255.5
**Goal:** Fix three defects a real run of the templates found.

**Implementation notes:**
- `image-record`: its `if:` has no status function, and `reuse` is skipped on PRs, so the implicit `success()` skips the job. Add `!cancelled() &&` so the record is written (keep `needs.docker.result == 'success'`).
- Attestation unavailable (private org repo on the GitHub Free plan: the step fails): `decide` check 11 accepts reuse without attestation when the recorded digest equals the digest the PR run pushed and the trees match, and prints one line that the reuse is unattested (the summary line `no attestation: reuse rests on the run record` stays; add a `::notice::` line). Where attestation works (`ATTEST=true` and verify succeeds) it stays required: a failed verify there is still a full run.
- Skipped jobs show their unevaluated name expression: `main-ci` and the gate readers (`cplat` code and `image-reuse.sh` jobs lookup) match by name prefix; check they still find the jobs and fix any that does not.
- Keep the six `image-reuse.sh` copies byte-identical (`scripts/sync-template-copies.py`).
- Gate samples for the reuse path need a real run: if they cannot be captured here, escalate with what is needed.

**Done when:** `devbox run test-fast` and `python3 -I scripts/sync-template-copies.py --check` pass.
