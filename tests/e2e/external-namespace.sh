#!/usr/bin/env bash
# Platform end-to-end test of external components per environment (spec 228, AC-228.7 and AC-228.9; no GitHub, no GHCR):
#   render one system (ext-gitops: a helm component "wid" whose chart ships a CRD, and a kustomize component "kwid", both in dev)
#   → render one cluster repo (e2e-ext) → serve both repos and the chart repo from a local HTTPS git server on the k3d Docker network,
#   point github.com at it in the cluster's CoreDNS → build and bootstrap one k3d cluster with the repo's own cluster-up →
#   1. AC-228.7: create a custom resource of the chart's CRD, then follow the steps of docs/EXTERNAL-COMPONENTS.md ("Turn on skipCrds
#      for an environment that installed the CRDs"): no CRD and no custom resource is deleted, the Application ends Synced Healthy;
#   2. AC-228.9: move the helm component and the kustomize component of the running dev environment to another namespace: render
#      prints UNMANAGED and exits 0; after the sync every resource and PVC (and its data) of the old namespace is still there and the
#      component runs in the new namespace without data copied.
#
# The test has its own kubeconfig file and a unique cluster name; it never touches the current kube context or another cluster.
# Needs: docker (running), k3d, kubectl, git, uv, copier (or uv). Env: E2E_KEEP=1 keeps the cluster and the git server,
#        E2E_EXTNS_PORT (default 8193), E2E_WORK.
set -euo pipefail

root=$(cd "$(dirname "$0")/../.." && pwd)
# shellcheck source=SCRIPTDIR/lib/uv-cache.sh
. "$root/tests/e2e/lib/uv-cache.sh"   # a throwaway uv cache per script run (spec 208)
# shellcheck source=SCRIPTDIR/lib/docker-build.sh
. "$root/tests/e2e/lib/docker-build.sh"   # e2e_docker_build: docker build, retried once on a registry 429 (#1045)
# shellcheck source=SCRIPTDIR/lib/redis-fallback.sh
. "$root/tests/e2e/lib/redis-fallback.sh"   # e2e_redis_fallback: a second source for Argo CD's Redis image
work="${E2E_WORK:-$(mktemp -d)}"
e2e_uv_cache_start
export PATH="$PATH:$HOME/.local/bin"
export GH_TOKEN=e2e-token   # no GitHub: the repository credential is a placeholder (Argo CD pulls from the local git server)
id="$$"
git_name="e2e-extns-git-$id"
git_image=e2e-extns-git
lc="e2e-extns-$id"
port="${E2E_EXTNS_PORT:-8193}"
kc="$work/kubeconfig"
pids=()
fail() { echo "E2E FAIL: $*" >&2; exit 1; }
step() { echo; echo "==> $*"; }

cleanup() {
  rc=$?
  trap - EXIT
  if [ "${E2E_KEEP:-0}" != 1 ]; then
    # an empty array is unbound to bash 3.2 under set -u
    for p in ${pids[@]+"${pids[@]}"}; do kill "$p" >/dev/null 2>&1 || true; done
    docker rm -f "$git_name" >/dev/null 2>&1 || true
    if [ -d "$work/e2e-ext" ]; then
      (cd "$work/e2e-ext" && KUBECONFIG="$kc" LOCAL_CLUSTER="$lc" bash scripts/cluster-down.sh) >/dev/null 2>&1 || true
    fi
    k3d cluster delete "$lc" >/dev/null 2>&1 || true
  fi
  [ $rc -eq 0 ] && echo && echo "E2E EXTERNAL NAMESPACE OK" || echo "E2E EXTERNAL NAMESPACE FAILED (work dir: $work)"
  e2e_uv_cache_end
  exit $rc
}
trap cleanup EXIT

for t in docker k3d kubectl git uv; do command -v $t >/dev/null || fail "$t is required"; done
docker info >/dev/null 2>&1 || fail "docker is not running"
! k3d cluster list "$lc" >/dev/null 2>&1 || fail "the k3d cluster $lc exists already"

copy() { # template destination args...
  local tpl=$1 dest=$2; shift 2
  if command -v copier >/dev/null; then
    copier copy "$root/templates/$tpl" "$dest" --defaults --trust --skip-tasks "$@" >/dev/null
  else
    uv tool run --from copier copier copy "$root/templates/$tpl" "$dest" --defaults --trust --skip-tasks "$@" >/dev/null
  fi
}
kk() { kubectl --kubeconfig "$kc" --context "k3d-$lc" "$@"; }
gitc() { git -c user.name=e2e -c user.email=e2e@example.com -c commit.gpgsign=false "$@"; }

step "Write the chart wid (a CRD in crds/, a Deployment and a PVC) and render the system ext: wid (helm) and kwid (kustomize) in dev"
chart="$work/ext-chart"
mkdir -p "$chart/charts/wid/crds" "$chart/charts/wid/templates"
printf '%s\n' "apiVersion: v2" "name: wid" "version: 0.1.0" > "$chart/charts/wid/Chart.yaml"
printf '%s\n' "image:" "  repository: docker.io/library/busybox" "  tag: latest" > "$chart/charts/wid/values.yaml"
printf '%s\n' \
  "apiVersion: apiextensions.k8s.io/v1" \
  "kind: CustomResourceDefinition" \
  "metadata: {name: widgets.e2e.example.com}" \
  "spec:" \
  "  group: e2e.example.com" \
  "  names: {kind: Widget, plural: widgets, singular: widget}" \
  "  scope: Namespaced" \
  "  versions:" \
  "    - name: v1" \
  "      served: true" \
  "      storage: true" \
  "      schema:" \
  "        openAPIV3Schema: {type: object, x-kubernetes-preserve-unknown-fields: true}" > "$chart/charts/wid/crds/widgets.yaml"
printf '%s\n' \
  "apiVersion: v1" \
  "kind: PersistentVolumeClaim" \
  "metadata: {name: wid}" \
  "spec:" \
  "  accessModes: [ReadWriteOnce]" \
  "  resources: {requests: {storage: 16Mi}}" > "$chart/charts/wid/templates/pvc.yaml"
printf '%s\n' \
  "apiVersion: apps/v1" \
  "kind: Deployment" \
  "metadata: {name: wid}" \
  "spec:" \
  "  replicas: 1" \
  "  selector: {matchLabels: {app: wid}}" \
  "  template:" \
  "    metadata: {labels: {app: wid}}" \
  "    spec:" \
  "      containers:" \
  "        - name: wid" \
  "          image: \"{{ .Values.image.repository }}:{{ .Values.image.tag }}\"" \
  "          command: [tail, -f, /dev/null]" \
  "          volumeMounts: [{name: data, mountPath: /data}]" \
  "      volumes:" \
  "        - name: data" \
  "          persistentVolumeClaim: {claimName: wid}" > "$chart/charts/wid/templates/deployment.yaml"

ext="$work/ext-gitops"
copy system "$ext" --data project_name=ext-gitops --data github_org=e2e
pkg="$ext/applications/ext/kust-pkg"
mkdir -p "$pkg"
printf '%s\n' "apiVersion: kustomize.config.k8s.io/v1beta1" "kind: Kustomization" "resources: [namespace.yaml, pvc.yaml, deployment.yaml]" > "$pkg/kustomization.yaml"
# the package owns its namespace: the overlay's `namespace:` renames this object too (kw-a, later kw-b); Argo CD's CreateNamespace
# only creates the Application's destination namespace (<system>-<env>), not the one the overlay sets
printf '%s\n' "apiVersion: v1" "kind: Namespace" "metadata: {name: placeholder}" > "$pkg/namespace.yaml"
printf '%s\n' \
  "apiVersion: v1" \
  "kind: PersistentVolumeClaim" \
  "metadata: {name: kwid}" \
  "spec:" \
  "  accessModes: [ReadWriteOnce]" \
  "  resources: {requests: {storage: 16Mi}}" > "$pkg/pvc.yaml"
printf '%s\n' \
  "apiVersion: apps/v1" \
  "kind: Deployment" \
  "metadata: {name: kwid}" \
  "spec:" \
  "  replicas: 1" \
  "  selector: {matchLabels: {app: kwid}}" \
  "  template:" \
  "    metadata: {labels: {app: kwid}}" \
  "    spec:" \
  "      containers:" \
  "        - name: kwid" \
  "          image: docker.io/library/busybox" \
  "          command: [tail, -f, /dev/null]" \
  "          volumeMounts: [{name: data, mountPath: /data}]" \
  "      volumes:" \
  "        - name: data" \
  "          persistentVolumeClaim: {claimName: kwid}" > "$pkg/deployment.yaml"

# write_system <helm namespace> <helm skipCrds true|false> <kustomize namespace>
write_system() {
  printf '%s\n' \
    "system: ext" \
    "owner: e2e" \
    "environments:" \
    "  dev: {}" \
    "  staging: {}" \
    "  prod: {}" \
    "components:" \
    "  wid:" \
    "    type: service" \
    "    lang: unknown" \
    "    repo: e2e/wid" \
    "    image: docker.io/library/busybox" \
    "    external:" \
    "      helm: {repoURL: https://github.com/e2e/ext-chart, path: charts/wid, revision: main, imageTag: image.tag, skipCrds: {dev: $2}}" \
    "      envNamespace: {dev: $1}" \
    "    instances: {dev: {}}" \
    "  kwid:" \
    "    type: service" \
    "    lang: unknown" \
    "    repo: e2e/kwid" \
    "    image: docker.io/library/busybox" \
    "    external: {kustomize: kust-pkg, namespace: $3}" \
    "    instances: {dev: {}}" > "$ext/applications/ext/system.yaml"
}
RENDER_OUT=""
# render_commit <message>: render the system as `devbox run render` does, keep its output, commit the result, publish it to the git server
render_commit() {
  local rc=0
  RENDER_OUT=$(cd "$ext" && uv run scripts/render.py 2>&1) || rc=$?
  [ "$rc" = 0 ] || { echo "$RENDER_OUT" >&2; fail "render exited $rc ($1)"; }
  (cd "$ext" && git add -A && gitc commit -q -m "$1" && git push -q origin main)
  publish ext-gitops
}
write_system widgets-a false kw-a
(cd "$ext" && uv run scripts/render.py >/dev/null)
[ -f "$ext/applications/ext/overlays/dev/wid/application.yaml" ] || fail "the render did not write the overlay of wid"
grep -q 'namespace: widgets-a' "$ext/applications/ext/overlays/dev/wid/application.yaml" || fail "wid does not deploy into widgets-a"
grep -q 'namespace: kw-a' "$ext/applications/ext/overlays/dev/kwid/kustomization.yaml" || fail "the overlay of kwid does not set namespace kw-a"
echo "ok   ext-gitops: wid (helm, widgets-a) and kwid (kustomize, kw-a) render in dev"

step "Render the cluster repo e2e-ext: one cluster, the system ext"
cr="$work/e2e-ext"
copy cluster-gitops "$cr" --data project_name=e2e-ext --data github_org=e2e
printf '%s\n' \
  "cluster: e2e-ext" \
  "owner: e2e" \
  "server: https://kubernetes.default.svc" \
  "org: e2e" \
  "systems:" \
  "  ext:" \
  "    repo: e2e/ext-gitops" > "$cr/cluster.yaml"
(cd "$cr" && uv run scripts/render.py >/dev/null)
echo "ok   e2e-ext renders"

step "Start the git server: an HTTPS smart-git server for github.com/e2e/*, serving the three repos"
for r in ext-gitops e2e-ext ext-chart; do
  dir="$work/$r"
  (cd "$dir" && git init -q -b main && git add -A && gitc commit -q -m "e2e render" && mkdir -p "$work/git/e2e" \
    && git clone -q --bare . "$work/git/e2e/$r" && git remote add origin "$work/git/e2e/$r" && git fetch -q origin main \
    && git branch -q --set-upstream-to=origin/main main)
done
ctx_dir="$work/gitserver"
mkdir -p "$ctx_dir"
printf '%s\n' \
  "FROM alpine:3.20" \
  "RUN apk add --no-cache git git-daemon nginx fcgiwrap openssl \\" \
  " && git config --system safe.directory '*' \\" \
  " && openssl req -x509 -newkey rsa:2048 -nodes -days 2 -subj /CN=github.com -addext subjectAltName=DNS:github.com \\" \
  "      -keyout /etc/ssl/git.key -out /etc/ssl/git.crt" \
  "COPY nginx.conf /etc/nginx/nginx.conf" \
  "COPY start.sh /start.sh" \
  "CMD [\"sh\", \"/start.sh\"]" > "$ctx_dir/Dockerfile"
printf '%s\n' \
  "events {}" \
  "http {" \
  "  access_log /dev/stdout;" \
  "  error_log /dev/stderr info;" \
  "  server {" \
  "    listen 443 ssl;" \
  "    ssl_certificate /etc/ssl/git.crt;" \
  "    ssl_certificate_key /etc/ssl/git.key;" \
  "    client_max_body_size 0;" \
  "    location /e2e/ {" \
  "      include fastcgi_params;" \
  "      fastcgi_param SCRIPT_FILENAME /usr/libexec/git-core/git-http-backend;" \
  "      fastcgi_param GIT_HTTP_EXPORT_ALL \"\";" \
  "      fastcgi_param GIT_PROJECT_ROOT /srv/git;" \
  "      fastcgi_param GIT_PROTOCOL \$http_git_protocol;" \
  "      fastcgi_param PATH_INFO \$uri;" \
  "      fastcgi_pass unix:/run/fcgiwrap.sock;" \
  "    }" \
  "    location / {" \
  "      proxy_pass https://github.com;" \
  "      proxy_ssl_server_name on;" \
  "      proxy_set_header Host github.com;" \
  "      proxy_buffer_size 64k;" \
  "      proxy_buffers 8 64k;" \
  "      proxy_busy_buffers_size 128k;" \
  "    }" \
  "  }" \
  "}" > "$ctx_dir/nginx.conf"
printf '%s\n' \
  "mkdir -p /srv/git /run" \
  "fcgiwrap -s unix:/run/fcgiwrap.sock &" \
  "for _ in 1 2 3 4 5 6 7 8 9 10; do [ -S /run/fcgiwrap.sock ] && break; sleep 1; done" \
  "chmod 666 /run/fcgiwrap.sock" \
  "exec nginx -g 'daemon off;'" > "$ctx_dir/start.sh"
e2e_docker_build -q -t "$git_image" "$ctx_dir" >/dev/null
docker create --name "$git_name" "$git_image" >/dev/null
docker cp "$work/git/." "$git_name:/srv/git/"
docker start "$git_name" >/dev/null
echo "ok   git server $git_name serves e2e/ext-gitops, e2e/e2e-ext and e2e/ext-chart"

# publish <repo>: copy the bare repository (already pushed to) into the running git server, replacing the old one
publish() {
  docker exec "$git_name" rm -rf "/srv/git/e2e/$1"
  docker cp "$work/git/e2e/$1" "$git_name:/srv/git/e2e/"
}

# diagnose: the state needed to find why the cluster did not converge
diagnose() {
  echo "--- applications (sync, health)"
  kk -n argocd get applications -o wide 2>&1 || true
  echo "--- application conditions and operation messages"
  kk -n argocd get applications -o jsonpath='{range .items[*]}{.metadata.name}{": "}{.status.conditions[*].message}{" | "}{.status.operationState.message}{"\n"}{end}' 2>&1 || true
  echo "--- pods"
  kk get pods -A 2>&1 || true
  echo "--- argocd-repo-server log (tail)"
  kk -n argocd logs deploy/argocd-repo-server --tail=60 2>&1 || true
  echo "--- git server log (tail)"
  docker logs --tail 30 "$git_name" 2>&1 || true
}

# wire: once the cluster's Docker network, DNS and Argo CD namespace exist, put the git server in reach and mark the org credential
# (and each repository) insecure, so Argo CD pulls from it as if it were github.com (the same wiring as tests/e2e/clusters.sh)
wire() {
  local net="k3d-$lc" ip=""
  for _ in $(seq 1 180); do docker network inspect "$net" >/dev/null 2>&1 && break; sleep 5; done
  docker network inspect "$net" >/dev/null 2>&1 || { echo "E2E FAIL: the Docker network $net did not appear" >&2; exit 1; }
  docker network connect "$net" "$git_name" >/dev/null 2>&1 || true
  ip=$(docker inspect -f "{{(index .NetworkSettings.Networks \"$net\").IPAddress}}" "$git_name")
  [ -n "$ip" ] || { echo "E2E FAIL: the git server has no address on $net" >&2; exit 1; }
  for _ in $(seq 1 120); do kk -n kube-system get deploy coredns >/dev/null 2>&1 && break; sleep 5; done
  printf '%s\n' \
    "apiVersion: v1" \
    "kind: ConfigMap" \
    "metadata: {name: coredns-custom, namespace: kube-system}" \
    "data:" \
    "  github.server: |" \
    "    github.com:53 {" \
    "      hosts {" \
    "        $ip github.com" \
    "      }" \
    "    }" | kk apply -f - >/dev/null
  kk -n kube-system rollout restart deploy/coredns >/dev/null
  for _ in $(seq 1 240); do kk get namespace argocd >/dev/null 2>&1 && break; sleep 5; done
  kk get namespace argocd >/dev/null 2>&1 || { echo "E2E FAIL: no namespace argocd in $lc" >&2; exit 1; }
  kk -n argocd create secret generic github-creds --from-literal=url=https://github.com/e2e --from-literal=username=e2e \
    --from-literal=password=e2e-token --from-literal=insecure=true --dry-run=client -o yaml | kk apply -f - >/dev/null
  kk -n argocd label secret github-creds argocd.argoproj.io/secret-type=repo-creds --overwrite >/dev/null
  for r in ext-gitops e2e-ext ext-chart; do
    kk -n argocd create secret generic "repo-$r" --from-literal=type=git --from-literal=url="https://github.com/e2e/$r" \
      --from-literal=username=e2e --from-literal=password=e2e-token --from-literal=insecure=true --dry-run=client -o yaml \
      | kk apply -f - >/dev/null
    kk -n argocd label secret "repo-$r" argocd.argoproj.io/secret-type=repository --overwrite >/dev/null
  done
  echo "ok   $lc: github.com resolves to the git server ($ip), the credential is insecure"
  e2e_redis_fallback kk
}

step "Build and bootstrap the cluster with cluster-up (one k3d cluster with its own Argo CD)"
(cd "$cr" && KUBECONFIG="$kc" LOCAL_CLUSTER="$lc" LOCAL_HTTP_PORT="$port" bash scripts/cluster-up.sh >"$work/cluster-up.log" 2>&1) &
pids+=($!)
(KUBECONFIG="$kc" wire) &
pids+=($!)
for p in "${pids[@]}"; do
  wait "$p" || { echo "--- cluster-up (tail)"; tail -25 "$work/cluster-up.log" || true; diagnose; fail "cluster-up or its wiring failed"; }
done
pids=()
grep -q "Bootstrapped k3d-$lc" "$work/cluster-up.log" || fail "cluster-up did not bootstrap"
echo "ok   the cluster is bootstrapped"

# refresh: ask Argo CD to re-read the git server now, not at its next poll
refresh() {
  kk -n argocd get applications -o name 2>/dev/null \
    | while read -r a; do kk -n argocd annotate "$a" argocd.argoproj.io/refresh=hard --overwrite >/dev/null 2>&1 || true; done
}
poll() { refresh; "$@"; }
wait_for() { # <description> <command...>: poll for 10 minutes
  local what=$1; shift
  for _ in $(seq 1 120); do "$@" && return 0; sleep 5; done
  diagnose
  fail "$what"
}
app_state() { kk -n argocd get application "$1" -o jsonpath='{.status.sync.status} {.status.health.status}' 2>/dev/null || true; }
synced_healthy() { [ "$(app_state "$1")" = "Synced Healthy" ]; }
no_app() { ! kk -n argocd get application "$1" >/dev/null 2>&1; }
ready() { # <namespace> <deployment>: one ready replica
  [ "$(kk -n "$1" get deploy "$2" -o jsonpath='{.status.readyReplicas}' 2>/dev/null || true)" = 1 ]
}
exists() { kk "$@" >/dev/null 2>&1; }   # exists <kubectl get args...>
crd=widgets.e2e.example.com

step "AC-228.7: the chart's CRD and a custom resource are installed (within 10 minutes)"
wait_for "the Application wid-dev-chart is not Synced Healthy" poll synced_healthy wid-dev-chart
wait_for "the CRD $crd is missing" exists get crd "$crd"
printf '%s\n' "apiVersion: e2e.example.com/v1" "kind: Widget" "metadata: {name: w1, namespace: default}" "spec: {size: 1}" | kk apply -f - >/dev/null
crd_uid=$(kk get crd "$crd" -o jsonpath='{.metadata.uid}')
cr_uid=$(kk -n default get widget w1 -o jsonpath='{.metadata.uid}')
[ -n "$crd_uid" ] && [ -n "$cr_uid" ] || fail "no uid for the CRD or the custom resource"
echo "ok   wid-dev-chart Synced Healthy; the CRD ($crd_uid) and the custom resource w1 ($cr_uid) exist"

step "AC-228.7: turn skipCrds on for dev with the steps of the guide, in their order"
echo "step 1: protect the chart's CRD from pruning"
kk annotate crd "$crd" argocd.argoproj.io/sync-options=Prune=false --overwrite >/dev/null
echo "step 2: merge the skipCrds change and let it sync"
write_system widgets-a true kw-a
render_commit "skipCrds for wid in dev"
skip_set() { [ "$(kk -n argocd get application wid-dev-chart -o jsonpath='{.spec.source.helm.skipCrds}' 2>/dev/null || true)" = true ]; }
wait_for "the Application wid-dev-chart does not set skipCrds" poll skip_set
echo "step 3: no environment keeps the CRDs, so release the old owner"
kk annotate crd "$crd" argocd.argoproj.io/tracking-id- >/dev/null 2>&1 || true
echo "step 4: check the Application and that nothing was deleted"
wait_for "the Application wid-dev-chart is not Synced Healthy with skipCrds" poll synced_healthy wid-dev-chart
[ "$(kk get crd "$crd" -o jsonpath='{.metadata.uid}')" = "$crd_uid" ] || fail "the CRD $crd was deleted and created again"
[ "$(kk -n default get widget w1 -o jsonpath='{.metadata.uid}')" = "$cr_uid" ] || fail "the custom resource w1 was deleted and created again"
echo "ok   skipCrds is on; the CRD and the custom resource w1 are the same objects; wid-dev-chart is Synced Healthy"

step "AC-228.9: put data into the running components, then move both to another namespace"
wait_for "wid is not ready in widgets-a" poll ready widgets-a wid
wait_for "kwid is not ready in kw-a" poll ready kw-a kwid
kk -n widgets-a exec deploy/wid -- sh -c 'echo keep > /data/marker'
kk -n kw-a exec deploy/kwid -- sh -c 'echo keep > /data/marker'
write_system widgets-b true kw-b
render_commit "move wid to widgets-b and kwid to kw-b"
printf '%s\n' "$RENDER_OUT"
printf '%s\n' "$RENDER_OUT" | grep -qxF "UNMANAGED: wid dev: widgets-a -> widgets-b: its resources in widgets-a stay; delete them by hand" \
  || fail "render did not print the UNMANAGED line of wid"
printf '%s\n' "$RENDER_OUT" | grep -qxF "UNMANAGED: kwid dev: kw-a -> kw-b: its resources in kw-a stay; delete them by hand" \
  || fail "render did not print the UNMANAGED line of kwid"
[ -f "$ext/applications/ext/overlays/dev/kwid/retained-kw-a/kustomization.yaml" ] || fail "the kustomize move kept no retained-kw-a copy"
echo "ok   render exited 0 and printed one UNMANAGED line per moved component"

step "AC-228.9: the components run in the new namespaces; everything in the old ones stays (within 10 minutes)"
wait_for "the Application wid-dev-widgets-b-chart is not Synced Healthy" poll synced_healthy wid-dev-widgets-b-chart
wait_for "wid is not ready in widgets-b" poll ready widgets-b wid
wait_for "the old Application wid-dev-chart is still there" no_app wid-dev-chart
wait_for "the Application kwid-dev is not Synced Healthy" poll synced_healthy kwid-dev
wait_for "kwid is not ready in kw-b" poll ready kw-b kwid
for pair in widgets-a:wid kw-a:kwid; do
  ns=${pair%%:*}; name=${pair##*:}
  kk -n "$ns" get deploy "$name" >/dev/null 2>&1 || fail "the Deployment $name in the old namespace $ns is gone"
  kk -n "$ns" get pvc "$name" >/dev/null 2>&1 || fail "the PVC $name in the old namespace $ns is gone"
  [ "$(kk -n "$ns" exec "deploy/$name" -- cat /data/marker)" = keep ] || fail "the data of $name in the old namespace $ns is gone"
  if kk -n "${ns%-a}-b" exec "deploy/$name" -- cat /data/marker >/dev/null 2>&1; then fail "$name in the new namespace has the old data (nothing is copied)"; fi
  echo "ok   $name: Deployment, PVC and data stay in $ns; it runs in ${ns%-a}-b without data copied"
done
[ "$(kk get crd "$crd" -o jsonpath='{.metadata.uid}')" = "$crd_uid" ] || fail "the CRD $crd was deleted by the move"
