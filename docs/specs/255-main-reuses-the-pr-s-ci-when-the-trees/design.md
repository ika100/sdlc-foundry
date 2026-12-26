# Design — 255 Main reuses the PR's CI when the trees match

## Decisions

- **The reuse logic is one platform-owned script per template, `scripts/image-reuse.sh`** (subcommands `record` and `decide`), byte-identical in the six image templates and kept so by `scripts/sync-template-copies.py`, as `scripts/accepted-cves.sh` already is (spec 232). Six inline copies of a 100-line shell block in six workflows would drift; a script runs under pytest with a fake `gh` and `docker` like `accepted-cves.sh` and `main-ci` do. service-python renders every file through Jinja, so the script contains no `{{`, `{%` or `{#` (no `${#var}`; use `wc`/`jq length`).
- **`reuse` runs in parallel with `changes`; every gate job and `docker` need both** (`needs: [changes, reuse]`). Passing the decision through `changes` would keep `needs: changes` but adds one job hop (5–7 s) to the 60 s budget of AC-255.7. On a pull request `reuse` is skipped and the gate jobs run as today: their `if:` already holds `!cancelled()`.
- **Reused gate jobs are the same jobs with a computed name and guarded steps** (A1). A job cannot be skipped and still conclude `success`, and a skipped job named `quality …` would fail `main-ci`'s `all(.conclusion == "success")`. So each gate job gets `env: REUSED`, every existing step gets `env.REUSED != 'true'` in front of its `if`, and one new first step writes the evidence line. Pull requests always see today's literal names, so the required checks (`ci_checks`, spec 054) are unchanged.
- **Reused docker jobs are named `docker (<arch>, reused from PR #<n> run <id>)`**, not `docker (reused from PR #<n> run <id>)`. "Likewise for the others" (AC-255.4) must keep the architecture in the name: `scanresult.expected_artifact` derives the scan artifact `image-scan-<arch>` from the text after `docker (` up to the first comma, and the matrix needs two distinct names. The name still matches `docker` followed by a space for every gate reader.
- **The re-scan of a reused image runs in its own job `image-scan`, off the critical path** (A2). In a full run the scan is a step of `docker`, before `docker-publish`. On `main` it reports only (exit code 0), so it gates nothing. Keeping it in front of `docker-publish` would put a Trivy DB download (10–30 s) between merge and dev pin. The job uploads `image-scan-<arch>` and `sbom-<arch>` exactly as `docker` does, and `comprelease.ci_wait` waits for every job of the run before it reads them.
- **`docker-publish`, `pin-dev`, `main-ci` and `release-image` are unchanged.** In reuse mode, each `docker` leg exports its recorded digest as the same `digests-<arch>` artifact a build would. `docker-publish` then tags the recorded digests with `sha-<40>`, `sha-<7>` of main's commit and `latest` as today.
- **The tree is read from the API** (`GET /repos/{repo}/git/commits/{sha}` → `.tree.sha`), so `reuse` needs no checkout of main's commit. Its sparse checkout fetches only the script.
- **Attestation:** the PR's `docker` job attests each pushed digest with `actions/attest-build-provenance` (`push-to-registry: true`). That step has `continue-on-error: true`, because GitHub refuses attestations for private repositories outside Enterprise Cloud, and a refused attestation must not fail a pull request that passes today. `decide` verifies when the repository is public or owned by an organization (`ATTEST=true`, the libraries' condition, #1365). A digest that does not verify makes it decide on a full run, so an organization-owned private repository without attestations never reuses. Only a user-owned private repository skips verification, with the note of AC-255.9.
- **Fork and Dependabot detection:** `PUSH_DIGEST` is true on a pull request only when `github.event.pull_request.head.repo.full_name == github.repository && github.actor != 'dependabot[bot]'`. `github.actor` decides the token's permissions, so a person who pushes to a Dependabot branch gets a pushed image (AC-255.2).
- **Go's `VERSION` build argument is the literal `main`** (AC-255.8). The `docker` job never runs on a tag (spec 106), so `main` is what every main build passes today. No other template value depends on the ref or the event: the other Dockerfile ARGs are defaults (`OTEL_AGENT_VERSION`, `TARGETOS`, `TARGETARCH`), and the build secrets do not enter the image.
- **AC-186.6 is superseded by AC-255.1.** Its last sentence, "On a pull request no image is pushed", contradicts AC-255.1. Task t1 strikes it in `docs/specs/186-the-journey-waits-less/spec.md` as `~~**AC-186.6**~~ superseded by AC-255.1 on <date>: <old text>`, with one Changelog line. Keeping the old text keeps spec 186's `spec_hash` (`spec_replace.hash_text`). The test `test_a_pull_request_pushes_no_image_ac_186_6` goes, and the AC-255.1 acceptance tests replace it.
- **Existing structure tests are relaxed once, before any template changes** (t1). Several guards pin today's exact shape: `needs == ["changes"]`, a step's exact `if`, `name: <check>\n` in the text, and two Trivy steps per workflow. These are `test_1375`, `test_186`, `test_ci_extra` (AC-086.3), `test_242` (AC-242.3), `test_newsvc`, `test_214`, `test_218`, `test_ci_templates` and `scripts/shapes.py`. t1 makes them accept today's form and the reuse form below. The behaviour each guards does not change: no gate waits for another gate, and the required check names on a pull request stay the same. The six template tasks can then run in parallel, one file set each.
- An ADR records the trust decision that outlives this feature: main publishes an image a PR run built, when the trees are equal and the PR touched no workflow, Dockerfile or `.trivyignore.yaml`. It is created with `cplat adr add main-reuses-the-pr-image`.

## Modules

| Module | Responsibility | New / changed |
|---|---|---|
| `templates/service-python/scripts/image-reuse.sh` | `record` (PR) and `decide` (main); source of the copies | new |
| `templates/{service-go,service-java,service-typescript,service-dotnet,web-nextjs}/scripts/image-reuse.sh` | byte-identical copies | new |
| `scripts/sync-template-copies.py` | the five copy pairs | changed |
| `templates/<six image templates>/.github/workflows/ci.yml` | `reuse`, `image-record`, `image-scan` jobs; computed names and guards; PR pushes by digest and attests | changed |
| `scripts/shapes.py` | `pr_job_name()`; the `ci_checks` and ci-extra checks read job names through it | changed |
| `templates/service-python/CLAUDE.md` | the "Docker image pipeline" table: a same-repository PR pushes both architectures by digest, without a tag | changed |
| `docs/templates.md` | `ci.yml` row and a row for `scripts/image-reuse.sh` | changed |

## Contract

### Workflow-level env (all six `ci.yml`)

- `PUBLISH`: unchanged (main push or `v*` tag).
- `PUSH_DIGEST`: `${{ github.event_name == 'push' && (github.ref == 'refs/heads/main' || startsWith(github.ref, 'refs/tags/v')) || github.event_name == 'pull_request' && github.event.pull_request.head.repo.full_name == github.repository && github.actor != 'dependabot[bot]' }}`.

### Docker matrix (AC-255.1)

```
include: ${{ fromJSON(vars.CI_DOCKER_MATRIX || (github.event_name == 'push' && (github.ref == 'refs/heads/main' || startsWith(github.ref, 'refs/tags/v')) || github.event_name == 'pull_request' && github.event.pull_request.head.repo.full_name == github.repository && github.actor != 'dependabot[bot]') && '[{"arch":"amd64","runner":"ubuntu-latest"},{"arch":"arm64","runner":"ubuntu-24.04-arm"}]' || '[{"arch":"amd64","runner":"ubuntu-latest"}]') }}
```

The prefix `fromJSON(vars.CI_DOCKER_MATRIX || (github.event_name == 'push'` and the arm64 entry stay (AC-064.3 guard).

### Job `reuse` (AC-255.3, AC-255.5, AC-255.9)

```yaml
reuse:
  name: reuse (the PR's tested image when the trees match)
  if: github.event_name == 'push' && github.ref == 'refs/heads/main'
  runs-on: ${{ vars.CI_RUNNER || 'ubuntu-latest' }}
  permissions: {contents: read, actions: read, pull-requests: read, packages: read, attestations: read}
  outputs: {reuse, pr, run, run_url, tree, digests, archs}   # each ${{ steps.decide.outputs.<name> }}
  steps:
    - actions/checkout (sparse-checkout: scripts/image-reuse.sh, cone mode off)
    - docker/login-action ghcr.io (github.actor / GITHUB_TOKEN), continue-on-error: true
    - id: decide, continue-on-error: true, timeout-minutes: 1
      env: GH_TOKEN=github.token, IMAGE=ghcr.io/<github.repository>,
           MATRIX=${{ vars.CI_DOCKER_MATRIX || '<the default two-arch JSON>' }},
           ATTEST=${{ github.event.repository.private == false || github.event.repository.owner.type == 'Organization' }}
      run: bash scripts/image-reuse.sh decide
    - if: steps.decide.outcome != 'success'
      run: echo "full run: lookup did not finish (<outcome>)" >> "$GITHUB_STEP_SUMMARY"
```

The job never fails the run: the script exits 0 on every path, and the step's `continue-on-error` and `timeout-minutes` catch a hang. Missing outputs mean a full run.

### Gate jobs `quality`, `test`, `security`, `ci-extra` (AC-255.4)

```yaml
name: ${{ needs.reuse.outputs.reuse == 'true' && format('<gate> (reused from PR #{0} run {1})', needs.reuse.outputs.pr, needs.reuse.outputs.run) || '<today''s literal name>' }}
needs: [changes, reuse]
if: <unchanged>
env:
  REUSED: ${{ needs.reuse.outputs.reuse == 'true' }}
steps:
  - name: Reused from the PR run
    if: env.REUSED == 'true'
    env: {RUN_URL: '${{ needs.reuse.outputs.run_url }}'}
    run: echo "<gate>: reused from $RUN_URL (main's tree equals the tree it tested)" >> "$GITHUB_STEP_SUMMARY"
  - <every existing step>, with `if: env.REUSED != 'true'` (no `if` before) or `if: env.REUSED != 'true' && <existing>` (wrap <existing> in parentheses when it contains `||`)
```

Run strings stay byte-identical (`devbox run quality` and so on), so `gates.workflow_gates` and `cplat platform doctor` find every gate in the same order (AC-255.10). In service-python every `${{ … }}` keeps the Copier escape `${{ '{{' }} … {{ '}}' }}`.

### Job `docker` (AC-255.1, AC-255.4, AC-255.8, AC-255.9)

- `name: ${{ needs.reuse.outputs.reuse == 'true' && format('docker ({0}, reused from PR #{1} run {2})', matrix.arch, needs.reuse.outputs.pr, needs.reuse.outputs.run) || format('docker ({0})', matrix.arch) }}`
- `needs: [changes, reuse]`. `if` is unchanged. `env: REUSED` as above.
- `permissions: {contents: read, packages: write, id-token: write, attestations: write}`.
- Unguarded as today: checkout and `bash scripts/accepted-cves.sh` (AC-232.2: the check has no `if`). Guarded with `env.REUSED != 'true'`: setup-uv, app token, buildx, build-try, pause, build-retry, scan, show, `image-scan-<arch>` upload, SBOM, `sbom-<arch>` upload.
- Login, the build's `push=` and its `continue-on-error` read `env.PUSH_DIGEST` instead of `env.PUBLISH`. Scan, show, SBOM and their uploads run on `env.PUSH_DIGEST == 'true' && env.REUSED != 'true'`, with `exit-code` unchanged (`0` off a tag).
- New step `id: reused`, `if: env.REUSED == 'true'`, env `DIGESTS=${{ needs.reuse.outputs.digests }}` and `ARCH=${{ matrix.arch }}`. It writes `digest=<sha256:…>` for the arch and fails when the value does not match `^sha256:[0-9a-f]{64}$`.
- `Image digest`: `steps.reused.outputs.digest || steps.build-retry.outputs.digest || steps.build-try.outputs.digest`.
- New steps on a pull request with `PUSH_DIGEST`. When `github.event.repository.private && github.event.repository.owner.type != 'Organization'`: a notice `no provenance attestation (user-owned private repository, #1365)`. Otherwise: `actions/attest-build-provenance@4d101475d8b20a2381f78447822ac1eab6504dd8 # v4.2.2` with `subject-name: ghcr.io/<repo>`, `subject-digest: <digest>`, `push-to-registry: true` and `continue-on-error: true`.
- `Export digest` and the `digests-<arch>` upload: `if: env.PUSH_DIGEST == 'true'` (a PR run needs them for the record; on main they serve both modes).
- Go only: `build-args: VERSION=main` on both build steps, with the comment `# a PR builds what main would (spec 255): the image is reused on main`.

### Job `image-record` (AC-255.1, AC-255.2)

```yaml
image-record:
  name: image-record (digests, commit and tree for main's reuse)
  needs: docker
  if: github.event_name == 'pull_request' && github.event.pull_request.head.repo.full_name == github.repository && github.actor != 'dependabot[bot]' && needs.docker.result == 'success'
  runs-on: ${{ vars.CI_RUNNER || 'ubuntu-latest' }}
  permissions: {contents: read}
  steps:
    - actions/checkout                       # github.sha: refs/pull/<n>/merge, the tree the PR run tested
    - actions/download-artifact pattern digests-*, path /tmp/digests (one subdirectory per artifact, no merge)
    - env: DIGESTS_DIR=/tmp/digests, PR_NUMBER=${{ github.event.pull_request.number }}
      run: bash scripts/image-reuse.sh record
    - actions/upload-artifact name image-record, path image-record.json, if-no-files-found: error, retention-days: 30
```

### Job `image-scan` (AC-255.4, main and reuse only)

`name: image-scan (${{ matrix.arch }}, reused image)` (never starts with `docker`). `needs: reuse`, `if: needs.reuse.outputs.reuse == 'true'`, `runs-on: ${{ vars.CI_RUNNER || 'ubuntu-latest' }}`, `permissions: {contents: read, packages: read}`, `strategy: {fail-fast: false, matrix: {arch: ${{ fromJSON(needs.reuse.outputs.archs || '["amd64"]') }}}}`. Steps:

1. A sparse checkout of `.trivyignore.yaml` and `scripts/accepted-cves.sh`.
2. `bash scripts/accepted-cves.sh`.
3. The digest for `matrix.arch` from `needs.reuse.outputs.digests`, validated as in `docker`.
4. The same two Trivy steps as `docker`: `TRIVY_PLATFORM: linux/<arch>`, `trivyignores: .trivyignore.yaml`, exit code `0`.
5. The same show step, and the same `image-scan-<arch>` and `sbom-<arch>` (90 days) uploads.

It sits directly after `docker` in the file.

### `docker-publish`, `pin-dev`, `main-ci`, `release-image`

Unchanged.

### `scripts/image-reuse.sh record`

Inputs (env): `GITHUB_REPOSITORY`, `GITHUB_SHA`, `GITHUB_RUN_ID`, `GITHUB_RUN_ATTEMPT`, `PR_NUMBER`, `DIGESTS_DIR`. It runs `git rev-parse HEAD^{tree}` in the working directory. Every subdirectory `digests-<arch>` of `DIGESTS_DIR` must hold exactly one file named by a 64-hex digest. Output: `./image-record.json`, exit 0. It exits 1 with one line on stderr when there is no subdirectory, a subdirectory does not hold exactly one 64-hex file name, or an input is missing:

```json
{"schema": 1, "repository": "acme/shop-api", "pr": 12, "run_id": 123456789, "run_attempt": 1,
 "commit": "<40 hex: github.sha>", "tree": "<40 hex>", "images": {"amd64": "sha256:<64 hex>", "arm64": "sha256:<64 hex>"}}
```

### `scripts/image-reuse.sh decide`

Inputs (env): `GH_TOKEN`, `GITHUB_REPOSITORY` (R), `GITHUB_SHA` (S), `GITHUB_SERVER_URL`, `IMAGE`, `MATRIX` (JSON list of `{arch, runner}`), `ATTEST` (`true`/`false`), `GITHUB_OUTPUT`, `GITHUB_STEP_SUMMARY`. Tools: `gh`, `jq`, `docker`. It always exits 0.

It checks in this order and stops at the first failing check, whose reason is the text after `full run: `:

| # | Check (calls) | Reason when it fails |
|---|---|---|
| 1 | `gh api repos/R/commits/S/pulls` → the PR with `merged_at` set, `merge_commit_sha == S`, `base.ref == "main"` | `no pull request was merged as <S7>` |
| 2 | `head.repo.full_name == R` | `PR #<n> comes from a fork` |
| 3 | `gh api --paginate repos/R/pulls/<n>/files` (`filename` and `previous_filename`); the count equals the PR's `changed_files` | `PR #<n> lists <k> of <changed_files> changed files` |
| 4 | no path matches `^\.github/workflows/`, `(^\|/)Dockerfile[^/]*$` or `^\.trivyignore\.yaml$` (A3) | `PR #<n> changes <path>` |
| 5 | `gh api "repos/R/actions/workflows/ci.yml/runs?event=pull_request&head_sha=<head.sha>&per_page=50"` → the highest `id` with `conclusion == "success"` whose `pull_requests` holds `<n>` | `PR #<n> has no successful ci run on its head <head7>` |
| 6 | `gh api "repos/R/actions/runs/<id>/jobs?per_page=100"`: for each of `quality`, `test`, `security`, `ci-extra`, at least one job named `<gate>` or `<gate> …`, and all of them `success`; the same for `docker`, matched as names starting `docker (` but not `docker (publish` | `PR run <id>: no <gate> job` or `PR run <id>: <job name> concluded <conclusion>` |
| 7 | `gh run download <id> -R R -n image-record`, valid JSON with `schema == 1`, `pr == n`, `run_id == id`, `repository == R` | `PR run <id> has no image-record` (or `PR run <id>: image-record <field> is <value>`) |
| 8 | `gh api repos/R/git/commits/S --jq .tree.sha` equals the record's `tree` (A4) | `PR run <id> built tree <tree12>, main's commit has tree <tree12>` |
| 9 | every `arch` of `MATRIX` has a record image matching `^sha256:[0-9a-f]{64}$` | `PR run <id> built no <arch> image` |
| 10 | `docker buildx imagetools inspect "$IMAGE@<digest>"` succeeds for each | `<IMAGE>@<digest> does not resolve in GHCR` |
| 11 | when `ATTEST=true`: `gh attestation verify "oci://$IMAGE@<digest>" --repo R --signer-workflow R/.github/workflows/ci.yml` succeeds for each | `attestation of <IMAGE>@<digest> not verified` |
| — | any command fails or answers unparsable data before a decision | `lookup failed: <what> (<first error line>)` |

Outputs, appended to `$GITHUB_OUTPUT`:

- On a full run: `reuse=false` and `reason=<reason>`.
- On reuse, written only after check 11 passed: `reuse=true`, `pr=<n>`, `run=<id>`, `run_url=<GITHUB_SERVER_URL>/R/actions/runs/<id>`, `tree=<40 hex>`, `digests=<compact JSON {arch: digest}>` and `archs=<compact JSON list in MATRIX order>`.

Summary, appended to `$GITHUB_STEP_SUMMARY`:

- First line: `reuse: PR #<n> run <id> on tree <first 12 hex>…` or `full run: <reason>`.
- On reuse: when `ATTEST` is not `true`, the line `no attestation: reuse rests on the run record`. Then a Markdown table `| gate | PR run job | conclusion |` with one row per matched job from check 6, the job name linked to its `html_url` (AC-255.6).

### `scripts/shapes.py`

`pr_job_name(name: str) -> str` returns the literal fallback of a reuse-form name. For `${{ needs.reuse.outputs.reuse == 'true' && format('…', …) || '<literal>' }}` it returns `<literal>`; any other value comes back unchanged. The `ci_checks` check (spec 054) and `_check_ci_extra` (spec 086) compare the names of the parsed workflow (`workflow()`) through it, instead of searching the text for `name: <check>\n`.

## Timing (AC-255.7)

Measured in journeys 52 and 53, the first design (reuse, gate jobs and `docker`, `docker-publish`, `pin-dev`: 4 job hops) took 76 to 128 s. Each hop costs 5 to 8 s of runner start, and setting up buildx another 5 to 12 s. Amended 2026-12-26 (#1690, AC-255.13): the critical path is 2 job hops.

1. `reuse`: ends 24 to 39 s after the push, once 48 s.
2. `publish-reused`: runner start, checkout, accepted-CVE check, login, `imagetools create` with the runner's own buildx (as `reuse` already uses it), then the dispatch. `docker-publish` and `pin-dev` are skipped.

The gate jobs, `docker` and `image-scan` still run beside it, because the release reads them. `publish-reused` does not wait for them: they only repeat what `reuse` has checked. A release that reads the run accepts the skipped `docker-publish` only when `publish-reused` succeeded (`comprelease.gates`). The measurement is a recorded journey after the release.
