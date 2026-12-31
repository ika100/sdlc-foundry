#!/usr/bin/env bash
# Platform-owned (spec 095): the recipes behind `devbox run deps-findings` and `devbox run deps-bump`.
#   deps.sh audit                    the audit recipe (spec 277): govulncheck, minus the findings .trivyignore.yaml accepts
#   deps.sh findings <out-file>      write govulncheck's JSON stream to <out-file>
#   deps.sh bump <module> <version>  move <module> to <version> (go get, go mod tidy)
# Only go.mod and go.sum ever change.
set -euo pipefail

[ "${1:-}" = "--" ] && shift
cmd="${1:-}"
[ $# -gt 0 ] && shift
[ "${1:-}" = "--" ] && shift

findings() {
  local out="${1:-}"
  if [ -z "$out" ]; then
    echo "usage: devbox run deps-findings <out-file>" >&2
    exit 2
  fi
  rm -f "$out"
  # in -json mode govulncheck exits 0 even with findings; a non-zero exit is a scanner failure
  govulncheck -json ./... > "$out" || { echo "deps-findings: govulncheck failed" >&2; exit 1; }
}

audit() {
  local ids report here bin
  here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
  # shellcheck source=audit-accepted.sh
  . "$here/audit-accepted.sh"
  ids="$(mktemp)"
  report="$(mktemp)"
  bin="$(mktemp -d)"
  trap "rm -rf '$ids' '$report' '$bin'" EXIT
  audit_accepted "$ids" || exit 1
  local rc=0
  govulncheck -json ./... > "$report" || rc=$?
  if [ "$rc" -ne 0 ]; then
    echo "audit: govulncheck failed (exit $rc)" >&2
    exit 1
  fi
  # built first: `go run` would add its own "exit status 1" line to the verdict
  go build -o "$bin/verdict" "$here/vulncheck-verdict.go" || { echo "audit: cannot build vulncheck-verdict.go" >&2; exit 1; }
  rc=0
  "$bin/verdict" "$report" "$ids" || rc=$?
  exit "$rc"
}

bump() {
  if [ $# -ne 2 ]; then
    echo "usage: devbox run deps-bump <package> <version>" >&2
    exit 2
  fi
  local mod="$1" ver="$2" have
  if [ ! -f go.sum ] || ! awk -v m="$mod" 'index($0, m " ") == 1 { f = 1 } END { exit !f }' go.sum; then
    echo "deps-bump: $mod is not a dependency of this repo" >&2
    exit 2
  fi
  go get "$mod@$ver" >&2 || { echo "deps-bump: go get failed for $mod" >&2; exit 1; }
  go mod tidy >&2 || { echo "deps-bump: go mod tidy failed" >&2; exit 1; }
  have="$(go list -m -f '{{.Version}}' "$mod")"
  if [ "$(printf '%s\n%s\n' "$ver" "$have" | sort -V | head -n 1)" != "$ver" ]; then
    # tidy dropped the pin of a module whose packages the build does not import: keep it as one `// indirect` require
    go get "$mod@$ver" >&2 || { echo "deps-bump: go get failed for $mod" >&2; exit 1; }
    have="$(go list -m -f '{{.Version}}' "$mod")"
  fi
  if [ "$(printf '%s\n%s\n' "$ver" "$have" | sort -V | head -n 1)" != "$ver" ]; then
    echo "deps-bump: $mod resolves to $have, below $ver" >&2
    exit 1
  fi
}

case "$cmd" in
  audit) audit ;;
  findings) findings "$@" ;;
  bump) bump "$@" ;;
  *) echo "usage: deps.sh audit | findings <out-file> | bump <package> <version>" >&2; exit 2 ;;
esac
