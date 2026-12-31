# ADR-185: Service images carry provenance and sbom attestations

**Status:** Proposed (2026-12-30)

## Context

ADR-019 left attestations out, because private repositories need GitHub Enterprise Cloud for them and public attestations go to a public transparency log. Spec 255 then added a provenance attestation to each per-architecture digest a pull request pushes. The image people deploy is the multi-arch manifest (`sha-<40>`, `X.Y.Z`), and it has no attestation. Its SBOM is a workflow artifact that expires after 90 days (spec 280).

## Decision

main's ci run attests the published image manifest (build provenance and one CycloneDX SBOM per architecture) in its own job after the publish; a failed attestation never fails the run

- The subject is the manifest digest, the one `sha-<40>`, `latest` and the release tags name. A release re-tags that digest, so it inherits the attestations and creates none of its own.
- The job `attest` runs after `docker-publish` or `publish-reused`. Neither the dev pin nor any gate depends on it, so attesting never delays dev.
- Attestations are made one after the other and pushed to the registry too, because parallel pushes for one digest can overwrite each other's index entry.
- A user-owned private repository is never tried. Elsewhere GitHub's answer decides: a failure prints one `::notice::` in a private repository and one `::warning::` in a public one, and the run stays green, because a release accepts only a green main run.
- The logic lives in `scripts/image-attest.sh`, one byte-identical copy per image template (like `image-reuse.sh`).

## Consequences

`gh attestation verify oci://ghcr.io/<owner>/<repo>:<tag>` works on every image main publishes in a repository with attestations, and with `--predicate-type https://cyclonedx.org/bom` it returns the SBOMs. A public repository publishes its SBOM and writes the signing record to a public log that cannot be deleted. Nothing refuses an unattested image: admission checks are a later decision (#1540). Images published before a repository takes the change stay unattested. A later change to the publish jobs must keep `attest` after them and outside the dev pin's `needs`. ADR-019's "Not included" item on attestations is superseded for service and web images; cosign signing stays out. Details: `docs/specs/280-service-images-carry-provenance-and-an/design.md`.
