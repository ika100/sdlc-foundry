#!/usr/bin/env bash
# The cluster commands of a 6.0 system repo only point to the cluster repo (AC-247.3): this repo installs no operator and
# owns no cluster. Touches nothing: no kubectl, k3d or docker, no file.
set -eu
echo "${1:-cluster}: this system's cluster is managed by the cluster repo that lists it; run it there: cd <cluster repo> && devbox run ${1:-cluster}" >&2
exit 1
