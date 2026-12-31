# Design — 280 Service images carry provenance and an SBOM

## Decisions

- **One new job `attest` in each of the six `ci.yml`, after the publish, on main only.** It needs `docker`, `image-scan`, `docker-publish` and `publish-reused`. It runs when either publish job succeeded, so one job serves the full and the reused path. `pin-dev` keeps `needs: docker-publish`, and `publish-reused` keeps its inline dispatch, so nothing that pins dev waits for it (AC-280.4). On the reused path `attest` starts after `publish-reused` finishes, which is after the dispatch. That follows the note "attest beside or after it". ADR: [docs/adr/185-service-images-carry-provenance-and-sbom-attestations.md](../../adr/185-service-images-carry-provenance-and-sbom-attestations.md).
- **The subject is the manifest digest** of `ghcr.io/<repo>:sha-<40>`, as A4 and A5 say. `release-image` re-tags that digest unchanged (spec 106), so `X.Y.Z` inherits every attestation, and the release run gets no attestation permission and no step (AC-280.3). The release job stays unchanged.
- **The SBOMs come from this run's `sbom-<arch>` artifacts.** `docker` uploads them on a full run and `image-scan` on a reused one. The per-arch digests come from this run's `digests-<arch>` artifacts, which `docker` uploads on both paths: on a reused run its `Image digest` step takes the recorded digest. So `attest` reads the same two artifact sets on both paths. The uploaded artifacts are not changed (AC-280.8). The job attests stamped copies.
- **Each SBOM names its architecture and digest.** Before attesting, the script adds two properties to the copy's `metadata.component.properties`: `sdlc-foundry:image:arch` and `sdlc-foundry:image:digest`. This holds no matter what Trivy writes there (AC-280.2).
- **The attestations run one after the other in one job:** provenance, then the SBOM for `amd64`, then the one for `arm64`. All three use `push-to-registry: true` (A7), as the note on overwritten index entries asks. Provenance uses `actions/attest-build-provenance` at the pin spec 255 already uses. Each SBOM uses `actions/attest` with `predicate-type: https://cyclonedx.org/bom` and `predicate-path`, so the predicate type is exactly the one the documented command asks for. The coder pins the latest release of `actions/attest` by SHA with `scripts/pin-actions.py`.
- **There are two fixed SBOM steps, one for `amd64` and one for `arm64`.** Those are the architectures the templates build. A workflow cannot loop over an action, and a matrix would make more than one job report, which breaks the "one line" of AC-280.5 and AC-280.6. Any other architecture in `digests-*` (a hand-set `CI_DOCKER_MATRIX`) becomes a reported failure that names it.
- **No attest step can fail the job.** Every step except the report has `continue-on-error: true`. Each attest step has `timeout-minutes: 5`, and a step that times out ends with outcome `failure` (AC-280.6, A3). A final `report` step with `if: always()` prints the run's only notice or warning.
- **Availability follows A1 and A2.** A user-owned private repository is never tried. That uses the same test as spec 255's `ATTEST` env, negated. In a private organization repository, a failed provenance step skips both SBOM steps, because they would fail for the same reason, and gives the notice. In a public repository the job tries every step and gives the warning.
- **A rerun of `attest` adds only what is missing.** `prepare` asks `gh attestation verify` which attestations already exist for this run (`runInvocationURI` contains `/actions/runs/<GITHUB_RUN_ID>/`) and sets those steps to skip. A successful rerun therefore leaves exactly one provenance and one SBOM per architecture (AC-280.2, AC-280.6). The run's artifacts stay downloadable in a later attempt of the same run.
- **The logic lives in a script, `scripts/image-attest.sh`, with the subcommands `prepare` and `report`.** There is one byte-identical copy per image template, kept in step by `scripts/sync-template-copies.py`, and it has no Jinja tokens. This is the same pattern as `image-reuse.sh`, and it lets tests run it with a fake `gh` and `docker`.
- **The docs section goes in `SECURITY.md`,** as `## Verifying a service image`, right after "Hardening already in place". The site publishes that page as `community/security`, so the reader finds it next to the existing hardening list without a new reader page (AC-280.7). The section also fixes ADR-019 (amendment line) and `docs/auto-merge.md`'s supply-chain row, which says no SBOM is written on pull requests.
- **The gate samples need a recapture.** The `ci.yml` change touches artifact lines, so `gate-samples.py restamp` refuses. The person allowed one temporary public repository with a neutral name (spec, open question). The same run proves AC-280.1 to AC-280.3 on GitHub.

## Modules

| Module | Responsibility | New / changed |
|---|---|---|
| `templates/service-python/scripts/image-attest.sh` (+5 copies) | `prepare`: decide the mode, resolve the manifest digest, stamp and size-check the SBOMs, find what this run already attested. `report`: print the one notice or warning and the summary | new |
| `scripts/sync-template-copies.py` | the five copies of `image-attest.sh` | changed |
| `templates/<six>/.github/workflows/ci.yml` | job `attest` | changed |
| `templates/<six>/CLAUDE.md[.jinja]` | one sentence in "Docker image pipeline" | changed |
| `SECURITY.md` | section `## Verifying a service image` | changed |
| `docs/adr/019-…`, `docs/auto-merge.md`, `docs/templates.md` | point to ADR-185; fix the SBOM row; add a row for `image-attest.sh` | changed |
| `tests/cplat/fixtures/gates/*` | recaptured from a real run | changed |

## Contract

### Job `attest` (in each of the six `ci.yml`; service-python keeps the `${{ '{{' }} … {{ '}}' }}` escape, the `.jinja`-only templates write `${{ … }}` as is)

```yaml
attest:
  name: attest (provenance and SBOM of the published image)
  # Spec 280 / ADR-185: attests the manifest main published. Nothing that pins dev waits for it, and it never fails the run.
  needs: [docker, image-scan, docker-publish, publish-reused]
  if: ${{ !cancelled() && github.event_name == 'push' && github.ref == 'refs/heads/main' && (needs.docker-publish.result == 'success' || needs.publish-reused.result == 'success') }}
  runs-on: ${{ vars.CI_RUNNER || 'ubuntu-latest' }}
  permissions:
    contents: read
    packages: write        # push-to-registry
    id-token: write
    attestations: write
  steps:
    - uses: actions/checkout@<pin> # sparse: scripts/image-attest.sh
      continue-on-error: true
    - uses: actions/download-artifact@<pin>      # path: /tmp/sbom, pattern: sbom-*
      continue-on-error: true
    - uses: actions/download-artifact@<pin>      # path: /tmp/digests, pattern: digests-*   (one dir per arch)
      continue-on-error: true
    - uses: docker/login-action@<pin>            # ghcr.io, github.actor, GITHUB_TOKEN
      continue-on-error: true
    - name: What to attest
      id: prepare
      continue-on-error: true
      timeout-minutes: 3
      env: {GH_TOKEN, REPO: github.repository, SHA: github.sha, RUN_ID: github.run_id,
            PRIVATE: github.event.repository.private, OWNER_TYPE: github.event.repository.owner.type,
            SBOM_DIR: /tmp/sbom, DIGESTS_DIR: /tmp/digests, OUT_DIR: runner.temp/attest}
      run: bash scripts/image-attest.sh prepare
    - name: Attest the provenance
      id: provenance
      if: steps.prepare.outputs.provenance == 'true'
      continue-on-error: true
      timeout-minutes: 5
      uses: actions/attest-build-provenance@4d101475d8b20a2381f78447822ac1eab6504dd8 # v4.2.2
      with: {subject-name: steps.prepare.outputs.image, subject-digest: steps.prepare.outputs.digest, push-to-registry: true}
    - name: Attest the SBOM (amd64)
      id: sbom-amd64
      if: steps.prepare.outputs.sbom_amd64 == 'true' && !(github.event.repository.private && steps.provenance.outcome == 'failure')
      continue-on-error: true
      timeout-minutes: 5
      uses: actions/attest@<pin>
      with: {subject-name: steps.prepare.outputs.image, subject-digest: steps.prepare.outputs.digest,
             predicate-type: https://cyclonedx.org/bom, predicate-path: steps.prepare.outputs.sbom_amd64_path, push-to-registry: true}
    - name: Attest the SBOM (arm64)
      id: sbom-arm64
      # the same as amd64 with arm64
    - name: Report
      if: always()
      env: {MODE: steps.prepare.outputs.mode, IMAGE: steps.prepare.outputs.image, DIGEST: steps.prepare.outputs.digest,
            SHA: github.sha, PRIVATE: github.event.repository.private, MISSING: steps.prepare.outputs.missing,
            PREPARE: steps.prepare.outcome, PROVENANCE: steps.provenance.outcome,
            SBOM_AMD64: steps.sbom-amd64.outcome, SBOM_ARM64: steps.sbom-arm64.outcome,
            RUN_URL: <server_url>/<repository>/actions/runs/<run_id>}
      run: bash scripts/image-attest.sh report
```

Nothing else changes. `pin-dev`'s `needs` stays `docker-publish`. `publish-reused`, `docker-publish`, `release-image`, `main-ci`, every scan step, every `sbom-<arch>` upload (90 days) and every `exit-code` stay as they are (AC-280.4, AC-280.8). `release-image` holds no `id-token`, no `attestations` permission and no attest step (AC-280.3).

### `scripts/image-attest.sh prepare`

Inputs (env): `REPO` (`owner/repo`), `SHA` (40 hex), `RUN_ID`, `PRIVATE` (`true`|`false`), `OWNER_TYPE` (`User`|`Organization`), `SBOM_DIR`, `DIGESTS_DIR`, `OUT_DIR`, `GH_TOKEN`. Tools: `docker`, `gh`, `jq`, `sha256sum`.

1. `image=ghcr.io/<REPO lowercased>`.
2. `mode`: `never` when `PRIVATE=true` and `OWNER_TYPE != Organization`, otherwise `try`.
3. `digest`: `sha256:` + the sha256 of `docker buildx imagetools inspect "$image:sha-$SHA" --raw`, the same way `release-image` resolves it. If that fails: exit 1, which the report then names.
4. Architectures: the subdirectory names of `DIGESTS_DIR` with the prefix `digests-` removed (`digests-amd64/<64 hex>`). Each one has its per-arch digest `sha256:<file name>`.
5. With `mode=never`, write `mode`, `image` and `digest`, set every flag below to `false`, and exit 0. Nothing is tried.
6. For each architecture: `SBOM_DIR/sbom-<arch>/sbom-<arch>.cdx.json`, or the same name directly in `SBOM_DIR`, must exist. The script writes `OUT_DIR/sbom-<arch>.cdx.json`, which is the input with `metadata.component.properties` replaced by its old entries that do not start with `sdlc-foundry:image:`, plus `{"name":"sdlc-foundry:image:arch","value":"<arch>"}` and `{"name":"sdlc-foundry:image:digest","value":"sha256:<per-arch>"}`. A missing input file, invalid JSON, a stamped file over 16777216 bytes, or an architecture other than `amd64`/`arm64` adds one entry to `missing` and sets that architecture's flag to `false`.
7. Already attested by this run: `gh attestation verify "oci://$image@$digest" --repo "$REPO" --signer-workflow "$REPO/.github/workflows/ci.yml" --format json` (provenance) and the same call with `--predicate-type https://cyclonedx.org/bom` (SBOMs), each with a 60 s limit. An attestation counts when `.verificationResult.signature.certificate.runInvocationURI` contains `/actions/runs/$RUN_ID/`. For an SBOM, its predicate's `sdlc-foundry:image:arch` must also equal the architecture. A failed lookup (a non-zero exit, "no attestations found", a timeout) means not attested yet, never an error.
8. Outputs (`GITHUB_OUTPUT`): `mode`, `image`, `digest`, `provenance`, `sbom_amd64` and `sbom_arm64` (`true` = attest now), `sbom_amd64_path` and `sbom_arm64_path`, and `missing` (entries joined by `; `, for example `sbom arm64: no file sbom-arm64.cdx.json`, `sbom amd64: 17.2 MB is over the 16 MB limit`, `sbom riscv64: no attest step for this architecture`). It prints one plain log line per decision and never a `::notice::`, `::warning::` or `::error::`.

### `scripts/image-attest.sh report`

Inputs (env): `MODE`, `IMAGE`, `DIGEST`, `SHA`, `PRIVATE`, `MISSING`, `PREPARE`, `PROVENANCE`, `SBOM_AMD64`, `SBOM_ARM64` (step outcomes: `success`, `failure`, `cancelled`, `skipped` or empty), `RUN_URL`. `subject` is `$IMAGE@$DIGEST`, or `ghcr.io/<repo>:sha-$SHA` when `DIGEST` is empty. It always exits 0 and prints at most one annotation line:

| Case | Output (one line) |
|---|---|
| `MODE=never` | `::notice::no attestation for <subject>: GitHub offers attestations to a private repository only on Enterprise Cloud, so a user-owned private repository is not tried (spec 280)` |
| `PREPARE` empty or not `success`, any of `PROVENANCE`/`SBOM_*` is `failure` or `cancelled`, or `MISSING` is non-empty; and `PRIVATE=true` | `::notice::no attestation for <subject>: GitHub refused or did not finish it (<problems>); a private repository has attestations only on GitHub Enterprise Cloud (spec 280)` |
| the same failure, `PRIVATE=false` | `::warning::attesting <subject> failed or took over 5 minutes (<problems>): rerun the job "attest" of <RUN_URL> (Re-run job); the run stays green (spec 280)` |
| otherwise | plain `attested <subject>: provenance, SBOM <archs>` (or `already attested by this run`), no annotation |

`<problems>` lists each failed item as `<item> <outcome>` (`provenance failure`, `sbom arm64 cancelled`, `prepare failure`), followed by the `MISSING` entries, joined by `; `. A skipped step is not a problem. The same text also goes to `GITHUB_STEP_SUMMARY`.

### Verifying (the documented commands, AC-280.1 to AC-280.3, AC-280.7)

```bash
gh attestation verify oci://ghcr.io/<owner>/<repo>:<sha-<40>|X.Y.Z> --repo <owner>/<repo> \
  --signer-workflow <owner>/<repo>/.github/workflows/ci.yml --format json
gh attestation verify oci://ghcr.io/<owner>/<repo>:<tag> --repo <owner>/<repo> \
  --signer-workflow <owner>/<repo>/.github/workflows/ci.yml --predicate-type https://cyclonedx.org/bom --format json
```

The first command's certificate names the repository, `.github/workflows/ci.yml` and main's commit (`sourceRepositoryDigest`). The second returns one CycloneDX predicate per architecture, and each names `sdlc-foundry:image:arch` and `sdlc-foundry:image:digest`.

### `SECURITY.md` section `## Verifying a service image`

It holds the two commands above. Attestations exist for public repositories and for organization-owned private repositories on GitHub Enterprise Cloud. User-owned private repositories and lower plans get none, and their main runs print a notice. On a reused image the manifest's attestation names main's run and commit, while the per-architecture attestation names the pull request's run that built it. An image published before the repository took this template version has no attestation. A warning on main means rerunning the job `attest`.
