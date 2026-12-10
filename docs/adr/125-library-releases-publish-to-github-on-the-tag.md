# ADR-125: Library releases publish to GitHub on the tag

**Status:** Accepted (2026-11-21, spec 213)

## Context

A release of a library repo tagged `main` and wrote the changelog, but published nothing: consumers copied code or installed
from a branch, and nothing tied the installed code to a gated version. The TypeScript, Java and .NET library shapes
(#717, #718, #720) each need a release that publishes a package. Without one convention each would choose its own
registry, version check and tokens. The platform already publishes container images to GHCR with `GITHUB_TOKEN`, and
GitHub Free gives every owner the GitHub Packages registries for npm, Maven and NuGet, but none for Python.

## Decision

1. **Every library shape declares where it publishes.** `shapes.yml` gives a library shape (not `planned`) a block
   `publish: {registry: <r>}`; no other shape has one. `scripts/shapes.py check` enforces it.

   | `registry` | Where the package goes | Write permission of the `publish` job |
   |---|---|---|
   | `github-release` | the GitHub release of the tag, as assets (Python: wheel and source archive) | `contents: write` |
   | `github-npm` | `npm.pkg.github.com`, package `@<owner>/<repo>` | `packages: write` |
   | `github-maven` | `maven.pkg.github.com/<owner>/<repo>` | `packages: write` |
   | `github-nuget` | `nuget.pkg.github.com/<owner>` | `packages: write` |

2. **Only the release tag publishes, after every gate.** The template's `ci.yml` has a job `publish` with
   `if: github.event_name == 'push' && startsWith(github.ref, 'refs/tags/v')`, `needs: [quality, test, security, ci-extra]`,
   and one step `devbox run publish "$GITHUB_REF_NAME"` with `GITHUB_TOKEN` (as `GH_TOKEN`, and `NODE_AUTH_TOKEN` for npm).
   The workflow's default permission stays `contents: read`; `publish` is the only job with a write permission (table
   above). `main` builds publish nothing. `/component:release` is unchanged: it tags, the tag's run publishes.
   *Amended by [ADR-151](151-docs-only-prs-and-tags-run-no-code-gates.md) (#1375): `publish` needs `main-ci`, which checks
   that main's ci run on the tagged commit passed every gate, instead of running the gates again on the tag.*
3. **One recipe, three callers.** `devbox run publish vX.Y.Z [--dry-run]` (a template script, `scripts/publish.sh`) builds
   the package, checks the version, and uploads; `--dry-run` stops after the check and prints what it would upload. CI, a
   person and the platform's template smoke test run the same code.
4. **The tag is the version.** Before any upload the recipe compares the built package's (or the manifest's) version with
   the tag without `v` and exits 1 naming both and the fix. For Python the version already comes from the tag
   (hatch-vcs, spec 138), so the check catches a checkout without tags (CI checks out with `fetch-depth: 0`), a tag on
   another commit, or local changes. A rerun replaces the assets of the same name (Python: `gh release upload --clobber`);
   a registry that refuses a republished version fails the rerun, which is then a no-op to fix by a new version.
5. **Consumers read with a token.** A public Python library installs from the release asset URL
   (`<name> @ https://github.com/<owner>/<repo>/releases/download/vX.Y.Z/<file>.whl`), a private one from its git tag
   (`<name> @ git+https://github.com/<owner>/<repo>@vX.Y.Z`) with a token that can read the repo. The npm, Maven and NuGet
   registries need a token with `read:packages` even for public packages; a consuming repo's CI gets it as the secret
   `PACKAGES_READ_TOKEN` (or `GITHUB_TOKEN` when the package grants the consuming repo access: npm and NuGet only, never
   Maven, see the note on Maven consumers). The library repo's
   `CLAUDE.md` says how. The `web-nextjs` and `service-typescript` templates pass `PACKAGES_READ_TOKEN` to CI's
   install steps and as a BuildKit secret to the image build, and `/platform:doctor` reports it missing (spec 104).

## Consequences

- A new library shape is incomplete until its `publish` block, recipe and job pass `shapes.py check`; the contract is the
  same for every ecosystem, only the build, the version source and the upload differ.
- PyPI, npmjs.org, Maven Central and nuget.org are not used; a public registry would be a new `registry` value.
- Packages carry a build provenance attestation (`actions/attest-build-provenance` in the `publish` job, which also gets `id-token: write` and `attestations: write`; #966). They are not otherwise signed. A private repo needs GitHub Enterprise for attestations (ADR-019).

## Note (GitHub Enterprise hosts, #1360)

The GitHub Packages publish needs github.com, or GitHub Enterprise Server with the Maven registry: the `publish` job's
`GITHUB_TOKEN` is valid only on the repo's own host (github.com's registry answers 401), and GitHub Enterprise Cloud with
data residency (`*.ghe.com`) offers no Maven registry at all (its `maven.<sub>.ghe.com` answers 400 to everything). The
`library-java` template asks `github_host` (`cplat component new` fills it from `GH_HOST`, `/platform:update` from origin's
host) and derives `maven_registry`: `maven.pkg.github.com` on github.com, `<host>/_registry/maven` on GitHub Enterprise
Server (`maven.<host>` with subdomain isolation, set by `--data maven_registry=…`), none on `*.ghe.com`. `pom.xml`'s
`<url>` and `<scm>` name the host. On `*.ghe.com` `scripts/publish.sh` builds the same jars and attaches them and the POM
to the tag's GitHub release, so the `publish` job also holds `contents: write`. Elsewhere it accepts only the host's
registry, refuses in CI one of another host before building, and on a failed deploy prints the HTTP status, a probe of
the registry with its response, and a hint. The npm and NuGet templates still publish to github.com's registries only;
their `publish.sh` stops before building on another host.

## Note (Maven consumers, #1370)

Decision 5's `GITHUB_TOKEN` alternative holds for the npm and NuGet registries only, which support a package's
"Manage Actions access". GitHub's Maven registry has only repository-scoped permissions: another repo's `GITHUB_TOKEN`
can never read a private Maven package, so a Maven consumer always uses `PACKAGES_READ_TOKEN` (a classic token with
`read:packages`). The `service-java` and `library-java` templates carry `.mvn/settings.xml` (server `github`, password
`${env.PACKAGES_READ_TOKEN}`) and `.mvn/maven.config` (`--global-settings` and the path on separate lines: Maven reads
one argument per line, and global settings keep a person's `~/.m2/settings.xml` and `publish.sh`'s `-s` in force); CI
sets the variable from the secret in every Maven job, and `service-java` passes it to the image build as an optional
BuildKit secret. Without the secret the builds resolve public dependencies as before.
