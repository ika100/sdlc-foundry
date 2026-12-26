#!/usr/bin/env bash
# Bootstrap a cluster: one human, once. Stores one Argo CD credential template for the org, applies the operators root,
# waits for each operator's CRD and Deployments, then applies the systems root. After that, systems and operators change only through
# merged PRs to this repo. Re-running it changes nothing that is in sync.
#
#   KUBE_CONTEXT=<ctx> REPO_TOKEN=<token> devbox run bootstrap [<cluster>]
#
# A repo with `clusters` in cluster.yaml needs the cluster's name: it bootstraps that cluster from its own tree (rendered/<name>/)
# and refuses a context that already runs another cluster of this repo. Without `clusters` the name is optional.
#
# Environment:
#   KUBE_CONTEXT    the cluster to bootstrap (required)
#   REPO_TOKEN      read-only token (Contents: read) for this repo and every system repo under https://github.com/<org> (required)
#   FETCH_TIMEOUT   seconds to wait for the git fetch of origin/main (default 30)
#   CRD_WAIT_TRIES  how often to poll for each CRD, every 3 s (default 200 = 10 minutes)
set -euo pipefail

cd "$(dirname "$0")/.."

if [ -z "${KUBE_CONTEXT:-}" ]; then
  echo "Set KUBE_CONTEXT to the cluster to bootstrap, e.g. KUBE_CONTEXT=my-cluster devbox run bootstrap. Contexts:"
  kubectl config get-contexts -o name || true
  exit 1
fi
ctx="$KUBE_CONTEXT"
org=$(sed -n 's/^github_org:[[:space:]]*//p' .copier-answers.yml | head -1)
if [ -z "${REPO_TOKEN:-}" ]; then
  echo "ERROR: set REPO_TOKEN to a read-only token (Contents: read) for the cluster repo and every system repo under https://github.com/${org}" >&2
  exit 1
fi

clusters=$(bash scripts/uv-script.sh --quiet scripts/render.py --clusters)
cluster_list=$(echo "$clusters" | paste -sd, - | sed 's/,/, /g')
repo_cluster=$(bash scripts/uv-script.sh --quiet scripts/render.py --name)
want="${1:-}"
if [ -n "$clusters" ]; then
  if [ -z "$want" ]; then
    echo "ERROR: name the cluster to bootstrap: devbox run bootstrap <cluster> (clusters: ${cluster_list})" >&2
    exit 1
  fi
  # a here-string, not a pipe: under pipefail `grep -q` closing the pipe early can fail the writer (SIGPIPE), a rare false "unknown cluster"
  if ! grep -qxF -- "$want" <<<"$clusters"; then
    echo "ERROR: unknown cluster '${want}' (clusters: ${cluster_list})" >&2
    exit 1
  fi
  first=${clusters%%$'\n'*}
else
  want="${want:-$repo_cluster}"
  if [ "$want" != "$repo_cluster" ]; then
    echo "ERROR: unknown cluster '${want}' (this repo has one cluster: ${repo_cluster})" >&2
    exit 1
  fi
  first="$repo_cluster"
fi
tree=$(bash scripts/uv-script.sh --quiet scripts/render.py --trees | awk -v c="$want" '$1 == c { print $2 }')
tries="${CRD_WAIT_TRIES:-200}"
k() { kubectl --context "$ctx" "$@"; }

# Spec 142 (AC-142.3): apply what main holds on GitHub, never a stale checkout. A clone of main that is behind origin/main
# fast-forwards first; one that cannot (local commits, another branch) stops and names the commit it is missing.
# The cluster repo is private, so the fetch uses REPO_TOKEN, never asks a credential helper (a macOS Keychain dialog hung it
# unseen), and gives up after FETCH_TIMEOUT seconds (default 30) with one line saying so.
fetch_origin() {
  local limit="${FETCH_TIMEOUT:-30}" auth pid start=$SECONDS
  auth=$(printf 'x-access-token:%s' "$REPO_TOKEN" | base64 | tr -d '\n')
  GIT_TERMINAL_PROMPT=0 GIT_CONFIG_COUNT=2 \
    GIT_CONFIG_KEY_0=credential.helper GIT_CONFIG_VALUE_0= \
    GIT_CONFIG_KEY_1=http.https://github.com/.extraheader GIT_CONFIG_VALUE_1="Authorization: Basic ${auth}" \
    git fetch -q origin main </dev/null 2>/dev/null &
  pid=$!
  while kill -0 "$pid" 2>/dev/null; do
    if [ $((SECONDS - start)) -ge "$limit" ]; then
      kill "$pid" 2>/dev/null || true
      wait "$pid" 2>/dev/null || true
      echo "Skipped the check against origin/main: git fetch took longer than ${limit} s (set FETCH_TIMEOUT to wait longer)." >&2
      return 1
    fi
    sleep 0.2
  done
  wait "$pid"
}
if git rev-parse --git-dir >/dev/null 2>&1 && fetch_origin; then
  behind=$(git rev-list --count HEAD..origin/main 2>/dev/null || echo 0)
  if [ "$behind" != 0 ]; then
    if [ "$(git branch --show-current)" = main ] && git merge -q --ff-only origin/main 2>/dev/null; then
      echo "fast-forwarded main to $(git rev-parse --short HEAD) (it was $behind commit(s) behind origin/main)"
    else
      echo "ERROR: this checkout is $behind commit(s) behind origin/main ($(git rev-parse --short origin/main)), so bootstrap would apply stale files." >&2
      echo "  fix: git switch main && git pull --ff-only, then run it again" >&2
      exit 1
    fi
  fi
fi

bash scripts/uv-script.sh --quiet scripts/render.py --check || exit 1

if ! k get namespace argocd >/dev/null 2>&1; then
  echo "ERROR: Argo CD is not installed in ${ctx} (it is a cluster prerequisite)" >&2
  exit 1
fi

# Identity guard: a context whose platform-operators already syncs another cluster's tree of this repo is not this cluster.
source=$(k -n argocd get application platform-operators -o jsonpath='{.spec.source.repoURL} {.spec.source.path}' 2>/dev/null || true)
src_repo="${source%% *}"
src_path="${source#* }"
if [ "${src_repo%.git}" = "https://github.com/${org}/${repo_cluster}" ]; then
  other=""
  case "$src_path" in
    cluster/operators | rendered/operators) [ "$want" = "$first" ] || other="$first" ;;
    cluster/*/operators | rendered/*/operators)
      other="${src_path#*/}"
      other="${other%/operators}"
      [ "$other" != "$want" ] || other=""
      ;;
  esac
  if [ -n "$other" ]; then
    echo "ERROR: ${ctx} already runs cluster ${other} of this repo (platform-operators syncs ${src_path}); bootstrapping ${want} there would replace it. Nothing was changed." >&2
    echo "  fix: pass the kube context of ${want}: KUBE_CONTEXT=<its context> devbox run bootstrap ${want}" >&2
    exit 1
  fi
fi

crds=$(bash scripts/uv-script.sh --quiet scripts/render.py --crds "$want")
# Spec 233: an operator installed outside this repo is only checked (one kubectl get crd, no wait), before any change.
while read -r op crd kind; do
  [ "${kind:-}" = external ] || continue
  if ! k get crd "$crd" >/dev/null 2>&1; then
    echo "ERROR: operator ${op} is installed outside this repo, but its CRD ${crd} is missing in ${ctx}; install it there (or declare it rendered in cluster.yaml) and run bootstrap again. Nothing was changed." >&2
    exit 1
  fi
  echo "Found the CRD ${crd} (operator ${op}, installed outside this repo)"
done <<< "$crds"

echo "Storing the repository credential template for https://github.com/${org}"
k -n argocd create secret generic github-creds --from-literal=url="https://github.com/${org}" \
  --from-literal=username="${org}" --from-literal=password="$REPO_TOKEN" --dry-run=client -o yaml | k apply -f - >/dev/null
k -n argocd label secret github-creds argocd.argoproj.io/secret-type=repo-creds --overwrite >/dev/null

echo "Applying the operators"
k apply -n argocd -f "${tree}/operators-root.yaml"

while read -r op crd kind; do
  [ -n "$op" ] || continue
  [ "${kind:-}" != external ] || continue
  echo "Waiting for the CRD ${crd} (operator ${op})"
  i=0
  until k get crd "$crd" >/dev/null 2>&1; do
    i=$((i + 1))
    if [ "$i" -ge "$tries" ]; then
      echo "ERROR: the CRD ${crd} did not appear within 10 minutes." >&2
      echo "  fix: inspect the Argo CD application operator-${op}: kubectl --context ${ctx} -n argocd get application operator-${op} -o yaml" >&2
      exit 1
    fi
    sleep 3
  done
  # #1687: the CRD appears before the operator's pods do. Until its Deployments (the admission webhook above all) are Available,
  # the first sync of a custom resource is refused ("no endpoints available") and the next `cplat system wait` turns red.
  ns=$(k -n argocd get application "operator-${op}" -o jsonpath='{.spec.destination.namespace}' 2>/dev/null || true)
  if [ -n "$ns" ] && [ "$ns" != argocd ]; then
    echo "Waiting for the Deployments of operator ${op} in ${ns}"
    i=0
    until k -n "$ns" wait --for=condition=Available deployment --all --timeout=10s >/dev/null 2>&1; do
      i=$((i + 1))
      if [ "$i" -ge "$tries" ]; then
        echo "ERROR: the Deployments of operator ${op} in ${ns} were not Available within 10 minutes." >&2
        echo "  fix: inspect the pods: kubectl --context ${ctx} -n ${ns} get pods,events" >&2
        exit 1
      fi
      sleep 3
    done
  fi
done <<< "$crds"

echo "Applying the systems"
k apply -n argocd -f "${tree}/systems-root.yaml"
echo "Bootstrapped ${ctx}. From now on, change systems and operators through merged PRs to this repo."
