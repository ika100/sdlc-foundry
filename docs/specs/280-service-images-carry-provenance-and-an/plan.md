---
spec_id: 280-service-images-carry-provenance-and-an
shape: platform
spec_hash: "1db65ac4e81c"
summary: Main's ci run attests the published manifest (provenance and one CycloneDX SBOM per architecture) in a job after the publish that never fails the run
tasks:
  - id: t1
    title: scripts/image-attest.sh (prepare, report) in the six image templates
    files: [templates/service-python/scripts/image-attest.sh, templates/service-go/scripts/image-attest.sh, templates/service-java/scripts/image-attest.sh, templates/service-typescript/scripts/image-attest.sh, templates/service-dotnet/scripts/image-attest.sh, templates/web-nextjs/scripts/image-attest.sh, scripts/sync-template-copies.py, tests/cplat/test_image_attest_script.py]
    covers: [AC-280.2, AC-280.5, AC-280.6]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t2
    title: service-python ci.yml attests the published image
    files: [templates/service-python/.github/workflows/ci.yml, templates/service-python/CLAUDE.md]
    covers: [AC-280.1, AC-280.2, AC-280.3, AC-280.4, AC-280.5, AC-280.6, AC-280.8]
    parallel_safe: true
    depends_on: [t1]
    done: true
  - id: t3
    title: service-go ci.yml attests the published image
    files: [templates/service-go/.github/workflows/ci.yml, templates/service-go/CLAUDE.md.jinja]
    covers: [AC-280.1, AC-280.2, AC-280.3, AC-280.4, AC-280.5, AC-280.6, AC-280.8]
    parallel_safe: true
    depends_on: [t1]
    done: true
  - id: t4
    title: service-java ci.yml attests the published image
    files: [templates/service-java/.github/workflows/ci.yml, templates/service-java/CLAUDE.md.jinja]
    covers: [AC-280.1, AC-280.2, AC-280.3, AC-280.4, AC-280.5, AC-280.6, AC-280.8]
    parallel_safe: true
    depends_on: [t1]
    done: true
  - id: t5
    title: service-typescript ci.yml attests the published image
    files: [templates/service-typescript/.github/workflows/ci.yml, templates/service-typescript/CLAUDE.md.jinja]
    covers: [AC-280.1, AC-280.2, AC-280.3, AC-280.4, AC-280.5, AC-280.6, AC-280.8]
    parallel_safe: true
    depends_on: [t1]
    done: true
  - id: t6
    title: service-dotnet ci.yml attests the published image
    files: [templates/service-dotnet/.github/workflows/ci.yml, templates/service-dotnet/CLAUDE.md.jinja]
    covers: [AC-280.1, AC-280.2, AC-280.3, AC-280.4, AC-280.5, AC-280.6, AC-280.8]
    parallel_safe: true
    depends_on: [t1]
    done: true
  - id: t7
    title: web-nextjs ci.yml attests the published image
    files: [templates/web-nextjs/.github/workflows/ci.yml, templates/web-nextjs/CLAUDE.md.jinja]
    covers: [AC-280.1, AC-280.2, AC-280.3, AC-280.4, AC-280.5, AC-280.6, AC-280.8]
    parallel_safe: true
    depends_on: [t1]
    done: true
  - id: t8
    title: Verifying a service image (SECURITY.md), ADR-019, auto-merge and template guide, changelog
    files: [SECURITY.md, docs/adr/019-supply-chain-hardening.md, docs/auto-merge.md, docs/templates.md, docs/changelog.d/280-service-images-carry-provenance.added.md]
    covers: [AC-280.7]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t9
    title: Prove it on a real public run and recapture the gate samples
    files: [tests/cplat/fixtures/gates/manifest.yml, tests/cplat/fixtures/gates/main-run-list.json, tests/cplat/fixtures/gates/main-run-view.json, tests/cplat/fixtures/gates/main-run-view-in-progress.json, tests/cplat/fixtures/gates/main-run-artifacts.json, tests/cplat/fixtures/gates/image-scan-amd64.json, tests/cplat/fixtures/gates/tag-run-list.json, tests/cplat/fixtures/gates/tag-run-view.json, tests/cplat/fixtures/gates/image-scan-release.json, tests/cplat/fixtures/gates/commit.json, tests/cplat/fixtures/gates/pin-pr-list.json, tests/cplat/fixtures/gates/runstore-ship-record.json, tests/cplat/fixtures/gates/runstore-verify-record.json]
    covers: [AC-280.1, AC-280.2, AC-280.3, AC-280.6, AC-280.8]
    parallel_safe: false
    depends_on: [t2]
    done: true
human_steps:
  - If the build's GitHub token lacks the delete_repo scope, delete the temporary public sample repository that t9 created (its name is in the t9 commit message)
---

# Plan — 280 Service images carry provenance and an SBOM

The contract is in [design.md](design.md): the `attest` job, the inputs, outputs and messages of the script, and the documented commands. Level 1 (t1, t8) adds the script and the docs. Level 2 (t2–t7) adds the job to one template workflow each. Level 3 (t9) proves the change on GitHub and recaptures the gate samples, which hash service-python's workflow.

## t1 — scripts/image-attest.sh (prepare, report) in the six image templates

**Files:** templates/service-python/scripts/image-attest.sh, templates/service-go/scripts/image-attest.sh, templates/service-java/scripts/image-attest.sh, templates/service-typescript/scripts/image-attest.sh, templates/service-dotnet/scripts/image-attest.sh, templates/web-nextjs/scripts/image-attest.sh, scripts/sync-template-copies.py, tests/cplat/test_image_attest_script.py
**Covers:** AC-280.2, AC-280.5, AC-280.6
**Goal:** The script that decides what `attest` does and prints its one line, exactly as design.md's `prepare` and `report` contract states.

**Implementation notes:**
- Write the service-python copy, add `image-attest.sh` to the `image-reuse.sh` entry's pattern in `sync-template-copies.py` (the five other image templates), and run it to write the copies. No Jinja tokens (`{{`, `{%`) in the file.
- `set -euo pipefail`; build the stamped SBOM with `jq`, and wrap each `gh attestation verify` lookup in `timeout 60`.
- `prepare` prints no annotation at all, and `report` prints at most one (`::notice::` or `::warning::`) and always exits 0.
- The 16 MB limit is 16777216 bytes of the stamped file, and the `missing` entry gives the size in MB with one decimal.
- The lookup of what this run already attested matches `runInvocationURI` on `/actions/runs/$RUN_ID/` and, for an SBOM, its `sdlc-foundry:image:arch` property.
- Unit tests (fake `docker` and `gh` on `PATH`, as `test_255_image_reuse_script.py` does): user-owned private gives `mode=never`; stamping replaces old `sdlc-foundry:image:*` properties; an over-size, missing or unknown-architecture SBOM fills `missing`; an existing attestation of this run sets the flag to `false`; and `report` prints one line for each table row.

**Done when:** the acceptance tests for AC-280.5 and AC-280.6 that run the script pass, `uv run scripts/sync-template-copies.py --check` passes, and the unit tests pass.

## t2 — service-python ci.yml attests the published image

**Files:** templates/service-python/.github/workflows/ci.yml, templates/service-python/CLAUDE.md
**Covers:** AC-280.1, AC-280.2, AC-280.3, AC-280.4, AC-280.5, AC-280.6, AC-280.8
**Goal:** Add the job `attest` from design.md after `pin-dev`, and change nothing else.

**Implementation notes:**
- Keep the `${{ '{{' }} … {{ '}}' }}` escape for every expression.
- Use the action pins the file already has (checkout, download-artifact, login-action, attest-build-provenance). Add `actions/attest` with a SHA pin and a version comment through `scripts/pin-actions.py`.
- The two `download-artifact` steps do not use `merge-multiple`: `prepare` reads `digests-<arch>/` as one directory per architecture.
- Leave `pin-dev`, `publish-reused`, `docker-publish`, `release-image`, `main-ci`, every scan `exit-code` and every `sbom-<arch>` upload (`retention-days: 90`) unchanged.
- CLAUDE.md, "Docker image pipeline": add one sentence: main attests the published manifest's provenance and one SBOM per architecture where GitHub allows it, and the platform's SECURITY.md shows how to verify it.
- Render it: `copier copy --trust ./templates/service-python /tmp/t280 --defaults --data project_name=test-svc --data module_name=test_svc`, then check the result with `actionlint` when it is available.

**Done when:** the workflow acceptance tests for the covered criteria pass for service-python, and `devbox run test-fast` passes, except for `gate-samples.py check`, which t9 fixes.

## t3 — service-go ci.yml attests the published image

**Files:** templates/service-go/.github/workflows/ci.yml, templates/service-go/CLAUDE.md.jinja
**Covers:** AC-280.1, AC-280.2, AC-280.3, AC-280.4, AC-280.5, AC-280.6, AC-280.8
**Goal:** The same job as t2, written for a template that renders only `*.jinja`. `ci.yml` is copied as is, so write `${{ … }}` without the escape.

**Implementation notes:**
- Follow t2's notes, but write expressions unescaped.
- Add the same CLAUDE.md sentence.
- Render it with the `smoke-*` script in `devbox.json` that matches the shape.

**Done when:** the workflow acceptance tests pass for service-go.

## t4 — service-java ci.yml attests the published image

**Files:** templates/service-java/.github/workflows/ci.yml, templates/service-java/CLAUDE.md.jinja
**Covers:** AC-280.1, AC-280.2, AC-280.3, AC-280.4, AC-280.5, AC-280.6, AC-280.8
**Goal:** As t3, for service-java.

**Implementation notes:**
- As t3.

**Done when:** the workflow acceptance tests pass for service-java.

## t5 — service-typescript ci.yml attests the published image

**Files:** templates/service-typescript/.github/workflows/ci.yml, templates/service-typescript/CLAUDE.md.jinja
**Covers:** AC-280.1, AC-280.2, AC-280.3, AC-280.4, AC-280.5, AC-280.6, AC-280.8
**Goal:** As t3, for service-typescript.

**Implementation notes:**
- As t3.

**Done when:** the workflow acceptance tests pass for service-typescript.

## t6 — service-dotnet ci.yml attests the published image

**Files:** templates/service-dotnet/.github/workflows/ci.yml, templates/service-dotnet/CLAUDE.md.jinja
**Covers:** AC-280.1, AC-280.2, AC-280.3, AC-280.4, AC-280.5, AC-280.6, AC-280.8
**Goal:** As t3, for service-dotnet.

**Implementation notes:**
- As t3.

**Done when:** the workflow acceptance tests pass for service-dotnet.

## t7 — web-nextjs ci.yml attests the published image

**Files:** templates/web-nextjs/.github/workflows/ci.yml, templates/web-nextjs/CLAUDE.md.jinja
**Covers:** AC-280.1, AC-280.2, AC-280.3, AC-280.4, AC-280.5, AC-280.6, AC-280.8
**Goal:** As t3, for web-nextjs.

**Implementation notes:**
- As t3.

**Done when:** the workflow acceptance tests pass for web-nextjs.

## t8 — Verifying a service image (SECURITY.md), ADR-019, auto-merge and template guide, changelog

**Files:** SECURITY.md, docs/adr/019-supply-chain-hardening.md, docs/auto-merge.md, docs/templates.md, docs/changelog.d/280-service-images-carry-provenance.added.md
**Covers:** AC-280.7
**Goal:** One published section shows how to verify an image, and the older docs stop saying that images carry no attestation and that pull requests write no SBOM.

**Implementation notes:**
- In `SECURITY.md`, add `## Verifying a service image` after "Hardening already in place", with the content of design.md's section of that name. Write `<owner>/<repo>` placeholders and no real names. Also update the hardening paragraph to name ADR-185.
- ADR-019: add `**Amended 2026-12-30 (spec 280):** service and web images carry build provenance and SBOM attestations on main ([ADR-185](185-service-images-carry-provenance-and-sbom-attestations.md)); cosign signing stays out.` Also mark the "Not included" item as superseded for attestations.
- `docs/auto-merge.md`, the supply-chain row: pull requests also scan and write an SBOM (spec 255), main attests the published manifest, and image signing with cosign stays out (ADR-019, ADR-185).
- `docs/templates.md`: in the `ci.yml` row, add that main's `attest` job attests the published manifest. Add a row `scripts/image-attest.sh` worded like the `image-reuse.sh` row.
- Changelog fragment, in the format of `docs/changelog.d/README.md`: service and web images on main carry provenance and SBOM attestations. Existing repositories get this through `/platform:update`, and nothing gets blocked.
- Keep the reader-page prose checks green (`devbox run ci`'s docs checks).

**Done when:** the AC-280.7 acceptance tests pass and `devbox run ci`'s docs and changelog checks pass.

## t9 — Prove it on a real public run and recapture the gate samples

**Files:** tests/cplat/fixtures/gates/manifest.yml, tests/cplat/fixtures/gates/main-run-list.json, tests/cplat/fixtures/gates/main-run-view.json, tests/cplat/fixtures/gates/main-run-view-in-progress.json, tests/cplat/fixtures/gates/main-run-artifacts.json, tests/cplat/fixtures/gates/image-scan-amd64.json, tests/cplat/fixtures/gates/tag-run-list.json, tests/cplat/fixtures/gates/tag-run-view.json, tests/cplat/fixtures/gates/image-scan-release.json, tests/cplat/fixtures/gates/commit.json, tests/cplat/fixtures/gates/pin-pr-list.json, tests/cplat/fixtures/gates/runstore-ship-record.json, tests/cplat/fixtures/gates/runstore-verify-record.json
**Covers:** AC-280.1, AC-280.2, AC-280.3, AC-280.6, AC-280.8
**Goal:** Show AC-280.1 to AC-280.3 on GitHub with one temporary public repository, as the person allowed on 2026-12-26, and make `gate-samples.py check` pass again.

**Implementation notes:**
- Render service-python from this branch into a public repository with a neutral name (for example `<owner>/attest-sample-<random>`) and no real code. Commit with a neutral git identity.
- Run 1, full path: push to main. Then run AC-280.1's and AC-280.2's commands on `sha-<40>`, and save a `gh run view --json` of main's run while it is still going.
- Run 2, reused path: open a same-repository PR, merge it, and run the same commands. Also check that `attest` started after `publish-reused` and that `pin-dev`/the dispatch did not wait for it.
- Release: tag `v0.1.0` on run 2's commit, then run both commands on `:0.1.0` and check that the release run has no attest step.
- Capture the samples: `uv run scripts/gate-samples.py capture --repo <repo> --commit <run 2 sha> --tag v0.1.0 --in-progress-view <file>`. `capture` refuses to run without a run store, so set `CPLAT_RUNS_REPO` or pass `--runs-repo`. If neither one is available, stop and ask, and do not restamp. Then run `check`.
- Record the commands, run URLs and exit codes in the commit message, then delete the repository (`gh repo delete --yes`). If the token lacks `delete_repo`, leave it to the human step.

**Done when:** `uv run scripts/gate-samples.py check` passes, `test_236_*` and `test_255_*` pass, and the commit message shows exit 0 for the verify commands on `sha-<40>` (both paths) and on `X.Y.Z`.
