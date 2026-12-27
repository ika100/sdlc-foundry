#!/usr/bin/env bash
# The cluster is managed by the cluster repo that lists this system, never from here (spec 247).
# Prints one pointer line and exits 1; it runs no kubectl, k3d or docker and writes no file.
set -eu
recipe="${1:-cluster-up}"
echo "$recipe: this system's cluster is managed by the cluster repo that lists it; run it there: cd <cluster repo> && devbox run $recipe" >&2
exit 1
