# ADR-151: Docs-only PRs and release tags run no code gates

**Status:** Accepted (2026-12-10, #1375)
**Builds on:** [ADR-125](125-library-releases-publish-to-github-on-the-tag.md) (library publish on the tag), [ADR-106](106-a-release-reuses-the-green-ci-run-of-its-commit.md) (a release reuses main's green run)

## Context

A generated component repo ran its full code CI on every pull request, including spec, amendment and plan PRs and the
release's CHANGELOG follow-up, which change only `docs/**` or `CHANGELOG.md`: quality, test and security cost about three
minutes per PR (a library-java spec PR: 1m4s, 1m7s, 1m6s) and could not fail on the change. A release tag ran quality, test
and security again on a commit whose ci run on `main` had already passed them and that `cplat component release wait --commit`
had checked before the tag. A workflow-level `paths-ignore` on pull requests does not help: a workflow it skips reports no
checks, so a required check stays pending and `cplat pr wait`, `spec land` and `ship land` wait for it.

## Decision

1. **A `changes` job decides per run.** On a pull request it diffs against the base branch; the run is docs-only when every
   changed file is under `docs/` or is `CHANGELOG.md` (an empty diff counts as code). On `main` and `workflow_dispatch` it
   always answers code; on a tag it answers no code.
2. **The code jobs skip, the cheap checks stay.** `quality`, `test`, `ci-extra` and `docker` have
   `needs: changes` and `if: needs.changes.outputs.code != 'false' && !cancelled()`, so a docs-only PR reports them as
   skipped, which satisfies a required check and cplat's check readers. When `changes` fails, its output is empty and every
   code job runs. `security` always runs on pull requests and `main`: the full recipe on code, `devbox run secrets-scan`
   alone on docs. `pr-title`, `branch-name` and `spec-check` (the `specs` workflow) are unchanged.
3. **A tag publishes only after main's green run.** On a `v*` tag only `main-ci` and the release job (`release-image`
   or `publish`, `needs: main-ci`) run. `main-ci` reads the newest ci run of the tagged commit with event `push` on branch
   `main` through the REST API of the repo's own host (`GITHUB_API_URL`, `GITHUB_TOKEN` with `actions: read`). It waits up to 45
   minutes while that run is going, then fails unless the run concluded success and its `quality`, `test` and `security`
   jobs all succeeded; a commit with no such run (tagged off a branch, or a Markdown-only commit that `main` never built)
   fails after about three minutes. `release-image` still checks that the `sha-<40>` image exists and scans it.
4. **The CHANGELOG follow-up keeps its PR.** A library or Go follow-up changes only `CHANGELOG.md` and gets the docs-only
   run. A follow-up that also sets the next development version (`pom.xml`, `pyproject.toml`, `package.json`) changes a
   build file and runs every gate.

## Consequences

- A docs-only PR costs the `changes` job, `pr-title`, `spec-check` and a secrets scan; a release tag costs `main-ci` and the
  release job. No code change skips a gate: a file outside `docs/` and `CHANGELOG.md` runs every job, and `main` always does.
- `cplat component release wait --tag` is unchanged: it reads the tag run's conclusion and its `release-image` or `publish`
  job; a red `main-ci` makes the run red with its log.
- `scripts/shapes.py check` requires a library's `publish` job to need `main-ci`, and `main-ci` to read main's run of the
  tagged commit (replacing ADR-125's `needs: [quality, test, security, ci-extra]`).
- The gitops-app template is unchanged (its `docs/plan/` is input to the contract-pins check), and so is cluster-gitops,
  which has no specs.
