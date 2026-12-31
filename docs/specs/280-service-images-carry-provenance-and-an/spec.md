---
spec_id: 280-service-images-carry-provenance-and-an
title: Service images carry provenance and an SBOM
status: done
priority: P2
shape: platform
tracks: [1535]
---

# 280 — Service images carry provenance and an SBOM

## Problem

Someone who runs a released service or website image cannot check which repository, workflow and commit it came from. They also cannot read its SBOM once the workflow artifact expires after 90 days. Library packages already carry a provenance attestation.

Since spec 255, a pull request's run attests each per-architecture digest it pushes. Three gaps remain in all six image templates:

1. **A full main run attests nothing.** The attest step runs only on pull requests, so an image that main builds itself has no attestation.
2. **The image people deploy has no attestation of its own.** `sha-<40>` and `X.Y.Z` name the multi-arch manifest. Its digest differs from the attested per-architecture digests, so `gh attestation verify` on either tag finds nothing, even when main reused the pull request's image.
3. **The SBOM is not attached to the image.** It exists only as the artifact `sbom-<arch>`, for 90 days.

## Stories

As someone who deploys a released image, I want one documented command that shows which repository, workflow and commit published it, so that I can trust it without reading CI logs.

As a security reviewer, I want to read the SBOM of a released image from the image reference alone, so that I can answer "are we affected?" long after the build.

## Acceptance criteria

"The six templates" are `service-python`, `service-go`, `service-java`, `service-typescript`, `service-dotnet` and `web-nextjs`. "Attestations are available" means that GitHub accepts them for the repository (A1).

- **AC-280.1** Given a repository from one of the six templates where attestations are available, when a push to `main` publishes the image, by a full run or by reusing the pull request's image, then `gh attestation verify oci://ghcr.io/<owner>/<repo>:sha-<40> --repo <owner>/<repo> --signer-workflow <owner>/<repo>/.github/workflows/ci.yml` exits 0 once the run has finished, and its `--format json` output names that repository, the `ci.yml` workflow and main's commit.
- **AC-280.2** Given an image published as in AC-280.1, when the same command runs with `--predicate-type https://cyclonedx.org/bom --format json`, then it exits 0 and returns one CycloneDX SBOM for each architecture in the manifest, and each SBOM names the per-architecture digest it describes.
- **AC-280.3** Given an image published as in AC-280.1, when a `vX.Y.Z` tag releases its commit, then the commands of AC-280.1 and AC-280.2 succeed on `ghcr.io/<owner>/<repo>:X.Y.Z` with the same digest and the same commit, and the release run creates no attestation.
- **AC-280.4** Given a push to `main`, when its run publishes the manifest and dispatches the dev pin, then neither step waits for an attestation: attesting starts only after the manifest is published, in a job that the dev pin does not depend on.
- **AC-280.5** Given a private repository where GitHub refuses attestations, when a push to `main` publishes the image, then the run prints exactly one `::notice::` line saying that the image has no attestation, the run concludes `success`, and a release of that commit goes through as today.
- **AC-280.6** Given a public repository, when attesting the provenance or an SBOM fails or takes longer than 5 minutes, then the run prints one `::warning::` line that names the image digest and says to rerun the attesting job, the run still concludes `success`, and a successful rerun of that job makes AC-280.1 and AC-280.2 hold.
- **AC-280.7** Given the published docs, when a reader looks up how to verify an image, then one section shows the commands of AC-280.1 and AC-280.2, says which repositories have attestations, and says that on a reused image the manifest's attestation names main's run while the per-architecture attestation names the pull request's run that built it.
- **AC-280.8** Given any run that publishes an image, when it finishes, then the artifacts `sbom-<arch>` are still uploaded for 90 days, main still only reports scan findings, and a release is still blocked by fixable HIGH or CRITICAL findings only as before. (guard)

## Non-goals

- Signing with cosign.
- Admission checks in the cluster (#1540), or any deploy, promotion or release that refuses an image without an attestation.
- Changing what blocks a release.
- Attesting images published before a repository takes this template change. A release of such a commit has no attestation.
- Changing the pull request's own attestation or main's decision to reuse an image (spec 255).
- Library packages and the system repo template.

## Assumptions

- **A1** Whether attestations are available is learned from GitHub's answer, except for a user-owned private repository, which is never tried. GitHub offers them for public repositories and, for private ones, only on Enterprise Cloud, so an organization-owned private repository on a lower plan gets the notice too (other option: treat every organization-owned repository as supported, as spec 255's condition does; affects AC-280.5).
- **A2** In a private repository every attestation failure gives the notice, because a refusal by plan and a brief outage look alike to the run. In a public repository it gives the warning (other option: tell the two apart by GitHub's error text; affects AC-280.5, AC-280.6).
- **A3** A failed attestation never turns main's run red, because a release accepts only a green main run, so a red one would add a release blocker (other option: fail the run, as the library templates do; affects AC-280.6).
- **A4** Main attests the manifest with its own run and commit, also when it reuses the pull request's image. This is the commit a release tags. The pull request's attestation stays the evidence for who built each architecture (other option: point the reader to the pull request's attestation only; affects AC-280.1, AC-280.7).
- **A5** The SBOMs are attested to the manifest digest, one per architecture, so a reader needs only the tag (other option: attest each to its per-architecture digest, which the reader must look up first; affects AC-280.2).
- **A6** A full main run attests the manifest but not each per-architecture digest (other option: attest those too, two more attestations per run; affects AC-280.1).
- **A7** Attestations are stored at GitHub and also pushed to the registry next to the image, as spec 255 does. This adds a `sha256-<digest>` entry to the package's tag list (other option: GitHub only; affects AC-280.1, AC-280.2).
- **A8** In a public repository the SBOM and the provenance are public, and the signing record goes to a public log that cannot be deleted. Pull requests there already do this for provenance (other option: attach no SBOM in public repositories; affects AC-280.2).
- Answered by the Claude session that runs the dispatcher (2026-12-31, stop of spec-280.1): t9 needs gh (create/push/delete a public sample repo, run view, attestation verify) and a run store for gate-samples capture; this session was refused gh and env calls, so t9 cannot run here. Run t9 in a session with gh access and CPLAT_RUNS_REPO or --runs-repo. Answer: "t9 is done on the branch (commit d86cabe0): both main paths and the release verified on a temporary public repo, exit 0 each; gate samples recaptured, gate-samples.py check passes; the repo and its package are deleted, so the human step is settled. Go on with verification and landing."

## Notes for the architect

- Spec 255 is being amended: on the reused path a job `publish-reused` will publish the manifest and dispatch the dev pin within 60 s of the merge (AC-255.7). Attest beside or after it, never inside it before the dispatch. Read the amended spec before the design.
- On the reused path the SBOMs come from `image-scan`, which runs beside the publish. On a full run they come from `docker`. One attesting job after both could serve both paths.
- Several attestations pushed to the registry for one digest may overwrite each other's index entry when they run in parallel. Attest one after the other.
- `gh attestation verify` checks provenance by default, so reading the SBOM needs a second call with `--predicate-type`. An attested SBOM file may hold at most 16 MB.
- ADR-019 lists attestations as deliberately not included. It needs an update or a successor. `docs/auto-merge.md` still says that no SBOM is written on pull requests, which spec 255 changed.
- Existing repositories receive the change through `/platform:update`. The recorded gate samples need a refresh.

## Open questions

- ~~May the build create a temporary public repository with a sample service, to prove AC-280.1 to AC-280.3 on a real run, and delete it afterwards?~~ Decided by the user (2026-12-26): yes, one repository with a neutral name and no real code; its name stays in the public signing log.

<!-- Priority levels (spec 196) for the product-manager's PRIORITY line: P0 an outage, data loss, a security problem, or something that blocks all other work; P1 a normal bug or feature; the fallback when nothing signals urgency; P2 cosmetic, a convenience, or something with an easy workaround. A reason is "P<n>: <phrase>", one of: P0: outage, data loss, security problem, blocks all other work; P1: normal bug or feature; P2: cosmetic, convenience, easy workaround. -->

## Changelog

- 2026-12-26 created
- 2026-12-26 priority P2 proposed at the triage
- 2026-12-26 approved
- 2026-12-30 building
- 2026-12-31 answer to the stop of spec-280.1 given by the Claude session that runs the dispatcher: "t9 is done on the branch (commit d86cabe0): both main paths and the release verified on a temporary public repo, exit 0 each; gate samples recaptured, gate-samples.py check passes; the repo and its package are deleted, so the human step is settled. Go on with verification and landing."
- 2026-12-31 done
