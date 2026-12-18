#!/usr/bin/env bash
# Local k3d cluster for this cluster repo: Argo CD and the Gateway API as a system's cluster-up, the credentials, then the
# bootstrap (scripts/bootstrap.sh) against it. `devbox run cluster-down` removes it.
#
#   devbox run cluster-up [<cluster>]    the cluster defaults to the first one listed in cluster.yaml `clusters`; an unknown name is refused
#
# Environment: LOCAL_CLUSTER (default <cluster>-<name>, <cluster>-local without `clusters`), LOCAL_HTTP_PORT, GH_TOKEN (default `gh auth token`),
#              REPO_TOKEN and PULL_TOKEN (default GH_TOKEN)
set -euo pipefail

cd "$(dirname "$0")/.."

if [ "$#" -gt 1 ]; then
  echo "ERROR: cluster-up takes at most one cluster name, got: $*" >&2
  exit 2
fi
repo_cluster=$(bash scripts/uv-script.sh --quiet scripts/render.py --name)
want="${1:-$(bash scripts/uv-script.sh --quiet scripts/render.py --clusters | sed -n 1p)}"
want="${want:-$repo_cluster}"
has_clusters=$(bash scripts/uv-script.sh --quiet scripts/render.py --clusters | sed -n 1p)
suffix=local
[ -z "$has_clusters" ] || suffix="$want"
name="${LOCAL_CLUSTER:-${repo_cluster}-${suffix}}"
token="${GH_TOKEN:-}"
[ -n "$token" ] || token=$(gh auth token)
repo_token="${REPO_TOKEN:-$token}"
pull_token="${PULL_TOKEN:-$token}"
org=$(sed -n 's/^github_org:[[:space:]]*//p' .copier-answers.yml | head -1)
ctx="k3d-$name"
k() { kubectl --context "$ctx" "$@"; }
effective=$(bash scripts/uv-script.sh --quiet scripts/render.py --effective)
jq -e --arg c "$want" 'any(.clusters[]; .name == $c)' <<< "$effective" >/dev/null \
  || { echo "ERROR: unknown cluster '$want'" >&2; exit 2; }   # an unknown cluster name stops here, before k3d

GH_TOKEN="$token" REPO_TOKEN="$repo_token" PULL_TOKEN="$pull_token" \
  WITH_SYSTEM=0 WITH_ESO=0 WITH_KYVERNO=0 WITH_LGTM=0 WITH_CNPG=0 WITH_SEAWEEDFS=0 LOCAL_CLUSTER="$name" \
  bash scripts/local-cluster.sh up

key=$(jq -r --arg c "$want" '.clusters[] | select(.name == $c) | .pull.entry // empty' <<< "$effective")
pname=$(jq -r --arg c "$want" '.clusters[] | select(.name == $c) | .pull.name // empty' <<< "$effective")
store=$(jq -r --arg c "$want" '.clusters[] | select(.name == $c) | .store.provider // "other"' <<< "$effective")
if [ -z "$key" ]; then
  echo "No pull secret: private images need pullSecret in cluster.yaml (pullSecret: {key: <store entry>}); see docs/CLUSTERS.md"
elif [ "$store" = "kubernetes" ]; then
  k create namespace secrets-store --dry-run=client -o yaml | k apply -f - >/dev/null
  k -n secrets-store create secret generic "$key" --from-literal=username="$org" --from-file=token=<(printf %s "$pull_token") \
    --dry-run=client -o yaml | k apply -f - >/dev/null
  echo "Pull secret: wrote your token (PULL_TOKEN, default gh auth token) into the local secret store entry $key; Argo CD syncs $pname into every system namespace"
else
  echo "Pull secret: store a read:packages token in the secret store under $key (username, token); cluster-up writes only the default local store"
fi

KUBE_CONTEXT="$ctx" REPO_TOKEN="$repo_token" bash scripts/bootstrap.sh "$want"

port=$(docker port "k3d-${name}-serverlb" 80/tcp 2>/dev/null | head -1 | sed 's/.*://' || true)
urls=$(bash scripts/uv-script.sh --quiet scripts/check.py --urls "$want" || true)
while read -r system host; do
  [ -n "$system" ] || continue
  echo "Exposed: http://${host}:${port}/   (${system}, once the workloads are running)"
done <<< "$urls"
echo "Watch the applications:  kubectl --context ${ctx} -n argocd get applications"
echo "Browse the cluster:      k9s --context ${ctx}"
if [ -n "$has_clusters" ]; then
  echo "Remove it again:         devbox run cluster-down ${want}"
  echo "Record the context for cplat: kube_contexts: {${want}: ${ctx}} in ~/.config/sdlc-foundry/settings.yml"
else
  echo "Remove it again:         devbox run cluster-down"
fi
