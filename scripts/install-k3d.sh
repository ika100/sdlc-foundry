#!/usr/bin/env bash
# Installs the pinned k3d for the e2e workflows: the release binary with its checksum, retried while GitHub answers 5xx.
# The upstream install.sh was fetched from a branch and never retried, so one 503 turned an e2e job red (2026-12-26: four times).
#   install-k3d.sh [target directory]      (default /usr/local/bin; sudo only when it is not writable)
set -euo pipefail
VERSION="${TAG:-v5.8.3}"   # the workflows name it; another version needs its checksums below
target="${1:-/usr/local/bin}"
case "$(uname -s)-$(uname -m)" in
  Linux-x86_64) asset=k3d-linux-amd64 sha256=dbaa79a76ace7f4ca230a1ff41dc7d8a5036a8ad0309e9c54f9bf3836dbe853e ;;
  Linux-aarch64 | Linux-arm64) asset=k3d-linux-arm64 sha256=0b8110f2229631af7402fb828259330985918b08fefd38b7f1b788a1c8687216 ;;
  *) echo "install-k3d: no pinned k3d for $(uname -s) $(uname -m)" >&2; exit 1 ;;
esac
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
curl -fsSL --retry 8 --retry-all-errors --retry-delay 10 --max-time 120 -o "$tmp/k3d" \
  "${K3D_RELEASES:-https://github.com/k3d-io/k3d/releases/download}/$VERSION/$asset"
echo "$sha256  $tmp/k3d" | sha256sum -c - > /dev/null || { echo "install-k3d: the checksum of $asset $VERSION does not match" >&2; exit 1; }
sudo=""; [ -w "$target" ] || sudo=sudo
$sudo install -m 0755 "$tmp/k3d" "$target/k3d"
"$target/k3d" version
