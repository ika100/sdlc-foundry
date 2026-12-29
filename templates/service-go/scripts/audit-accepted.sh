#!/usr/bin/env bash
# Platform-owned (spec 277): sourced by scripts/deps.sh, so that `devbox run audit` honours .trivyignore.yaml, the
# vulnerabilities this repo accepts after a review. /platform:update replaces this file; the list itself is yours.
#   audit_accepted <ids-file>            check the list, write the ids of its valid entries (one per line) to <ids-file>
#   plain_trivyignore <ids-file> warn|quiet   write the ids of ./.trivyignore that still count to <ids-file>
# The rules stay in scripts/accepted-cves.sh. No .trivyignore.yaml: nothing is written and the audit runs as before.
# The plain .trivyignore counts until the repo's platform version (.platform-version) reaches PLAIN_TRIVYIGNORE_STOPS.
PLAIN_TRIVYIGNORE_STOPS=6.4.0

audit_accepted() {
  local ids="$1" list=".trivyignore.yaml" here out rc=0
  : > "$ids"
  [ -f "$list" ] || return 0
  here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
  out="$(bash "$here/accepted-cves.sh" "$list" 2>&1)" || rc=$?
  if [ "$rc" -ne 0 ]; then
    printf '%s\n' "$out" >&2
    echo "audit: $list has an invalid or expired entry: fix it before the audit can pass" >&2
    return 1
  fi
  [ -z "$out" ] || printf '%s\n' "$out" >&2
  printf '%s\n' "$out" | sed -n 's/^accepted: \([^ ]*\) (until .*/\1/p' > "$ids"
  return 0
}

plain_trivyignore() {
  local ids="$1" mode="${2:-quiet}" stamp="" counts=0 listed="" joined
  : > "$ids"
  [ -f .trivyignore ] || return 0
  if [ -f .platform-version ]; then
    stamp="$(sed -n 's/^platform:[[:space:]]*v\{0,1\}\([0-9][0-9.]*\)[[:space:]]*$/\1/p' .platform-version | head -n 1)"
  fi
  if [ -n "$stamp" ] && [ "$stamp" != "$PLAIN_TRIVYIGNORE_STOPS" ] \
    && [ "$(printf '%s\n%s\n' "$stamp" "$PLAIN_TRIVYIGNORE_STOPS" | sort -V | head -n 1)" = "$stamp" ]; then
    counts=1
  fi
  listed="$(awk '/^[ \t]*(#|$)/ { next } { print $1 }' .trivyignore | tr -d '\r')"
  [ -n "$listed" ] || return 0
  [ "$counts" -eq 1 ] && printf '%s\n' "$listed" > "$ids"
  if [ "$mode" = "warn" ]; then
    joined="$(printf '%s\n' "$listed" | awk 'NR > 1 { printf ", " } { printf "%s", $0 }')"
    local move="move each to .trivyignore.yaml with a statement and an expired_at at most 30 days ahead"
    if [ "$counts" -eq 1 ]; then
      echo "WARNING: .trivyignore lists $joined: $move; .trivyignore stops counting with platform $PLAIN_TRIVYIGNORE_STOPS" >&2
    else
      echo "WARNING: .trivyignore lists $joined: they hide no finding since platform $PLAIN_TRIVYIGNORE_STOPS; $move" >&2
    fi
  fi
  return 0
}
