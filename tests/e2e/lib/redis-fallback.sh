# shellcheck shell=bash
# A second source for Argo CD's Redis image, sourced by the e2e scripts that build a cluster with cluster-up.
#
# Argo CD's install manifest pulls Redis from public.ecr.aws, which at times refuses a CI runner's address for longer than a
# cluster-up waits. Asking the same registry again does not help then: the deployment gets the same tag from Google's mirror
# of Docker Hub, once the first source has failed.
#
#   e2e_redis_fallback KUBECTL...   KUBECTL: kubectl with its context bound. Returns when Redis runs, when the image was
#                                   switched, or after E2E_REDIS_TRIES (default 120) looks, 5 s apart. Never fails.

e2e_redis_fallback() {
  local ready reason image other
  for _ in $(seq 1 "${E2E_REDIS_TRIES:-120}"); do
    ready=$("$@" -n argocd get deploy argocd-redis -o jsonpath='{.status.availableReplicas}' 2>/dev/null || true)
    if [ "${ready:-0}" -ge 1 ]; then return 0; fi
    reason=$("$@" -n argocd get pods -l app.kubernetes.io/name=argocd-redis \
      -o jsonpath='{.items[*].status.containerStatuses[*].state.waiting.reason}' 2>/dev/null || true)
    case "$reason" in
      *ErrImagePull*|*ImagePullBackOff*)
        image=$("$@" -n argocd get deploy argocd-redis -o jsonpath='{.spec.template.spec.containers[?(@.name=="redis")].image}' 2>/dev/null || true)
        case "$image" in
          public.ecr.aws/docker/library/*)
            other="mirror.gcr.io/library/${image#public.ecr.aws/docker/library/}"
            if "$@" -n argocd set image deploy/argocd-redis "redis=$other" >/dev/null 2>&1; then
              echo "note: $image could not be pulled; Argo CD's Redis now uses $other"
              return 0
            fi ;;
        esac ;;
    esac
    sleep 5
  done
  return 0
}
