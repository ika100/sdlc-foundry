# Security policy

## Supported versions

Security fixes are released for the **latest minor version** of sdlc-foundry (for example 2.1.x) and, where relevant, the plugins published from it. Older minors receive fixes only when a maintainer decides the issue is severe.

## Reporting a vulnerability

Please **do not open a public issue** for a vulnerability. Report it privately through GitHub:

**<https://github.com/ika100/sdlc-foundry/security/advisories/new>** (Security tab → "Report a vulnerability")

Include what you found, how to reproduce it, which version or commit, and the impact you expect. You can expect an acknowledgement within **5 working days** and an assessment (accepted, needs more information, or declined with a reason) within **14 days**. We will agree on a disclosure date with you, credit you in the advisory unless you prefer otherwise, and publish a fixed release before disclosure.

## What is in scope

- The `cplat` CLI and the scripts under `scripts/` and `templates/*/scripts/` (command injection, path traversal, unsafe temp files, credential handling).
- The **secure defaults of the generated output**: Kubernetes manifests rendered by the GitOps template (security contexts, policies), generated GitHub Actions workflows (permissions, pinned actions, token scope), Dockerfiles, and how secrets are handled (they must never be written to git).
- Plugin agents and commands that could be made to leak data or run unintended destructive commands.

Out of scope: vulnerabilities in third-party software the templates install (report those upstream), findings that need an already-compromised machine or repository, and the example applications' own business logic.

## Hardening already in place

Actions are pinned by commit SHA and updated through Dependabot; workflows run with read-only tokens by default; images are scanned with Trivy and ship an SBOM; service and web images published from `main` also carry build provenance and SBOM attestations (ADR-185); secrets are created in the cluster by External Secrets Operator and never stored in git; Kyverno guard rails are available for the GitOps repo. See ADR-018, ADR-019, ADR-022 and ADR-185.

## Verifying a service image

A repository from a service or web template attests the image that a push to `main` publishes: a build provenance attestation for the manifest, and one CycloneDX SBOM attestation for each architecture. Both are attached to the manifest digest, so the tag is all you need. A release tag (`vX.Y.Z`) attests nothing new: the release image is the same manifest, so the same commands work on `ghcr.io/<owner>/<repo>:X.Y.Z`.

Verify the provenance. The output names the repository, the `ci.yml` workflow and the commit that main built:

```bash
gh attestation verify oci://ghcr.io/<owner>/<repo>:sha-<commit> --repo <owner>/<repo> \
  --signer-workflow <owner>/<repo>/.github/workflows/ci.yml --format json
```

Read the SBOMs. You get one per architecture, and each names the per-architecture digest it describes:

```bash
gh attestation verify oci://ghcr.io/<owner>/<repo>:sha-<commit> --repo <owner>/<repo> \
  --signer-workflow <owner>/<repo>/.github/workflows/ci.yml \
  --predicate-type https://cyclonedx.org/bom --format json
```

Which repositories have attestations:

- Public repositories, and private repositories owned by an organization on GitHub Enterprise Cloud, have them.
- User-owned private repositories and lower plans get none. Their main runs print one notice saying so, stay green, and releases go through as before.
- In a public repository the SBOM and the provenance are public, and the signing record goes to a public log that cannot be deleted.

On a reused image (main reuses the pull request's image), the manifest's attestation names main's run and commit, while the per-architecture attestation names the pull request's run that built it. An image published before the repository took this template version has no attestation. A warning on main means attesting failed or took too long: rerun the job `attest` of that run. Nothing is blocked either way, and signing with cosign is not part of this ([ADR-019](docs/adr/019-supply-chain-hardening.md), [ADR-185](docs/adr/185-service-images-carry-provenance-and-sbom-attestations.md)).
