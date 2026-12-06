#!/usr/bin/env bash
# Remove the local k3d cluster of this cluster repo (the one `devbox run cluster-up [<cluster>]` built).
#
#   devbox run cluster-down [<cluster>]    with `clusters` in cluster.yaml the name is required: it never guesses which one to delete
#
# Only this repo's own cluster is ever deleted (#1182): `<cluster>-<name>` (`<cluster>-local` without `clusters`), never the current
# kube context or k3d's only cluster. A name this repo does not list is refused before anything is deleted.
# Environment: LOCAL_CLUSTER (default <cluster>-<name>, <cluster>-local without `clusters`)
set -euo pipefail

cd "$(dirname "$0")/.."

if [ "$#" -gt 1 ]; then
  echo "ERROR: cluster-down takes at most one cluster name, got: $*" >&2
  exit 2
fi
repo_cluster=$(bash scripts/uv-script.sh --quiet scripts/render.py --name)
clusters=$(bash scripts/uv-script.sh --quiet scripts/render.py --clusters)
if [ -z "$repo_cluster" ]; then
  echo "ERROR: cluster.yaml names no cluster; nothing to delete" >&2
  exit 1
fi
want="${1:-}"
suffix=local
if [ -n "$clusters" ]; then
  listed=$(printf '%s\n' "$clusters" | paste -sd, - | sed 's/,/, /g')
  if [ -z "$want" ]; then
    echo "ERROR: name the cluster to delete: devbox run cluster-down <cluster> (clusters: ${listed})" >&2
    exit 2
  fi
  if ! printf '%s\n' "$clusters" | grep -qxF -- "$want"; then
    echo "ERROR: unknown cluster '${want}' (clusters: ${listed}); nothing deleted" >&2
    exit 1
  fi
  suffix="$want"
elif [ -n "$want" ] && [ "$want" != "$repo_cluster" ]; then
  echo "ERROR: unknown cluster '${want}' (this repo has one cluster: ${repo_cluster}); nothing deleted" >&2
  exit 1
fi

name="${LOCAL_CLUSTER:-${repo_cluster}-${suffix}}"
echo "Cluster ${want:-$repo_cluster} of this repo is the local k3d cluster ${name}"
WITH_SYSTEM=0 LOCAL_CLUSTER="$name" bash scripts/local-cluster.sh down
