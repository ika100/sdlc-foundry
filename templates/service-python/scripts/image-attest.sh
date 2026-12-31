#!/usr/bin/env bash
# Decides what the ci.yml job `attest` attests and prints its one line (spec 280, ADR-185).
#
#   image-attest.sh prepare   resolve the manifest digest, stamp and size-check the SBOMs, find what this run already attested
#   image-attest.sh report    print the run's only notice or warning; always exits 0
#
# prepare prints no annotation. Inputs are env variables, outputs go to GITHUB_OUTPUT (see the job in ci.yml).
set -euo pipefail

MAX_BYTES=16777216
SIGNER_PATH=".github/workflows/ci.yml"
SBOM_TYPE="https://cyclonedx.org/bom"

out() { # key value: one GitHub output
  if [ -n "${GITHUB_OUTPUT:-}" ]; then printf '%s=%s\n' "$1" "$2" >> "$GITHUB_OUTPUT"; fi
}

limited() { # a command with a 60 s limit, where `timeout` exists
  if command -v timeout > /dev/null 2>&1; then timeout 60 "$@"; else "$@"; fi
}

prepare() {
  local repo_lower image digest mode raw
  repo_lower=$(printf '%s' "$REPO" | tr '[:upper:]' '[:lower:]')
  image="ghcr.io/$repo_lower"
  mode=try
  if [ "${PRIVATE:-false}" = "true" ] && [ "${OWNER_TYPE:-}" != "Organization" ]; then mode=never; fi

  if ! raw=$(docker buildx imagetools inspect "$image:sha-$SHA" --raw); then
    echo "image-attest: cannot read the manifest of $image:sha-$SHA" >&2
    exit 1
  fi
  digest="sha256:$(printf '%s' "$raw" | sha256sum | cut -d' ' -f1)"
  echo "image-attest: subject $image@$digest, mode $mode"

  out mode "$mode"
  out image "$image"
  out digest "$digest"

  if [ "$mode" = "never" ]; then
    echo "image-attest: a user-owned private repository is not tried"
    out provenance false
    out sbom_amd64 false
    out sbom_arm64 false
    out missing ""
    return 0
  fi

  mkdir -p "$OUT_DIR"
  local missing=() flag_amd64=false flag_arm64=false path_amd64="" path_arm64=""
  local dir arch per src stamped size mb
  for dir in "$DIGESTS_DIR"/digests-*; do
    [ -d "$dir" ] || continue
    arch=${dir##*/digests-}
    case "$arch" in
      amd64 | arm64) ;;
      *)
        missing+=("sbom $arch: no attest step for this architecture")
        continue
        ;;
    esac
    per=$(ls "$dir" | head -n 1)
    src="$SBOM_DIR/sbom-$arch/sbom-$arch.cdx.json"
    [ -f "$src" ] || src="$SBOM_DIR/sbom-$arch.cdx.json"
    if [ ! -f "$src" ]; then
      missing+=("sbom $arch: no file sbom-$arch.cdx.json")
      continue
    fi
    stamped="$OUT_DIR/sbom-$arch.cdx.json"
    if ! jq --arg arch "$arch" --arg digest "sha256:$per" '
        .metadata.component.properties = (
          [(.metadata.component.properties // [])[] | select((.name | startswith("sdlc-foundry:image:")) | not)]
          + [{"name": "sdlc-foundry:image:arch", "value": $arch}, {"name": "sdlc-foundry:image:digest", "value": $digest}])
      ' "$src" > "$stamped" 2> /dev/null; then
      rm -f "$stamped"
      missing+=("sbom $arch: not a valid CycloneDX JSON file")
      continue
    fi
    size=$(wc -c < "$stamped" | tr -d ' ')
    if [ "$size" -gt "$MAX_BYTES" ]; then
      mb=$(awk -v s="$size" 'BEGIN { printf "%.1f", s / 1048576 }')
      rm -f "$stamped"
      missing+=("sbom $arch: $mb MB is over the 16 MB limit")
      continue
    fi
    if [ "$arch" = "amd64" ]; then flag_amd64=true; path_amd64=$stamped; else flag_arm64=true; path_arm64=$stamped; fi
  done

  # What this run already attested: a failed lookup means "not yet", never an error.
  local prov=true uri="/actions/runs/$RUN_ID/" res
  local verify=(gh attestation verify "oci://$image@$digest" --repo "$REPO" --signer-workflow "$REPO/$SIGNER_PATH" --format json)
  if res=$(limited "${verify[@]}" 2> /dev/null) \
    && printf '%s' "$res" | jq -e --arg uri "$uri" 'any(.[]?; (.verificationResult.signature.certificate.runInvocationURI // "") | contains($uri))' > /dev/null 2>&1; then
    prov=false
    echo "image-attest: the provenance of this run exists already"
  fi
  if res=$(limited "${verify[@]}" --predicate-type "$SBOM_TYPE" 2> /dev/null); then
    for arch in amd64 arm64; do
      if printf '%s' "$res" | jq -e --arg uri "$uri" --arg arch "$arch" '
          any(.[]?; ((.verificationResult.signature.certificate.runInvocationURI // "") | contains($uri))
            and any((.verificationResult.statement.predicate.metadata.component.properties // [])[]?;
                    .name == "sdlc-foundry:image:arch" and .value == $arch))' > /dev/null 2>&1; then
        echo "image-attest: the SBOM of $arch for this run exists already"
        if [ "$arch" = "amd64" ]; then flag_amd64=false; else flag_arm64=false; fi
      fi
    done
  fi

  local joined="" m
  for m in ${missing[@]+"${missing[@]}"}; do
    if [ -n "$joined" ]; then joined="$joined; "; fi
    joined="$joined$m"
  done
  [ -z "$joined" ] || echo "image-attest: not attested: $joined"

  out provenance "$prov"
  out sbom_amd64 "$flag_amd64"
  out sbom_arm64 "$flag_arm64"
  out sbom_amd64_path "$path_amd64"
  out sbom_arm64_path "$path_arm64"
  out missing "$joined"
}

bad() { # an outcome that counts as a problem
  [ "$1" = "failure" ] || [ "$1" = "cancelled" ]
}

report() {
  set +e
  local image=${IMAGE:-} digest=${DIGEST:-} subject line problems="" item
  if [ -z "$image" ]; then image="ghcr.io/$(printf '%s' "${GITHUB_REPOSITORY:-unknown}" | tr '[:upper:]' '[:lower:]')"; fi
  if [ -n "$digest" ]; then subject="$image@$digest"; else subject="$image:sha-${SHA:-unknown}"; fi

  add() { if [ -n "$problems" ]; then problems="$problems; $1"; else problems=$1; fi; }
  local prepare=${PREPARE:-}
  if [ "$prepare" != "success" ]; then add "prepare ${prepare:-skipped}"; fi
  if bad "${PROVENANCE:-}"; then add "provenance $PROVENANCE"; fi
  if bad "${SBOM_AMD64:-}"; then add "sbom amd64 $SBOM_AMD64"; fi
  if bad "${SBOM_ARM64:-}"; then add "sbom arm64 $SBOM_ARM64"; fi
  if [ -n "${MISSING:-}" ]; then add "$MISSING"; fi

  if [ "${MODE:-}" = "never" ]; then
    line="::notice::no attestation for $subject: GitHub offers attestations to a private repository only on Enterprise Cloud, so a user-owned private repository is not tried (spec 280)"
    summary="no attestation for $subject: a user-owned private repository is not tried (spec 280)"
  elif [ -n "$problems" ]; then
    if [ "${PRIVATE:-false}" = "true" ]; then
      line="::notice::no attestation for $subject: GitHub refused or did not finish it ($problems); a private repository has attestations only on GitHub Enterprise Cloud (spec 280)"
    else
      line="::warning::attesting $subject failed or took over 5 minutes ($problems): rerun the job \"attest\" of ${RUN_URL:-this run} (Re-run job); the run stays green (spec 280)"
    fi
    summary="attesting $subject did not finish: $problems"
  else
    local archs=""
    if [ "${SBOM_AMD64:-}" = "success" ]; then archs="amd64"; fi
    if [ "${SBOM_ARM64:-}" = "success" ]; then archs="${archs:+$archs, }arm64"; fi
    if [ "${PROVENANCE:-}" = "success" ] || [ -n "$archs" ]; then
      line="attested $subject: provenance, SBOM ${archs:-none}"
    else
      line="attested $subject: already attested by this run"
    fi
    summary=$line
  fi
  printf '%s\n' "$line"
  if [ -n "${GITHUB_STEP_SUMMARY:-}" ]; then printf '%s\n' "$summary" >> "$GITHUB_STEP_SUMMARY"; fi
  return 0
}

case "${1:-}" in
  prepare) prepare ;;
  report) report; exit 0 ;;
  *)
    echo "usage: image-attest.sh prepare|report" >&2
    exit 2
    ;;
esac
