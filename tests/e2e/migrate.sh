#!/usr/bin/env bash
# Platform end-to-end test of the 5.x -> 6.0 migration (spec 247, AC-247.10; no GitHub, no GHCR):
#   build a 5.x system with the previous release's own cplat and templates (it installs its own CloudNativePG operator) → serve its repo
#   and an empty cluster repo from a local HTTPS git server → build the cluster with the system's own cluster-up (k3d, Argo CD, the operator
#   from operators/root.yaml) → write a row into the in-cluster database → record the UIDs and restart counts of the operator, the CNPG
#   Cluster and its pods
#   → run 1 of `platform update --migrate` (this checkout, local mode): the operator pull request is a branch of the cluster repo; merge it
#   → bootstrap the cluster repo into the same kube context
#   → run 2: the takeover is proved, the system pull request and the registration pull request are branches; merge both
#   → the operator Deployments, the CNPG Cluster and its pods keep their UIDs and restart counts, the row reads back, and the system's
#   `<system>-root` application is managed by the cluster repo's `system-<system>` application under the same name.
#
# The test has its own kubeconfig file and a unique cluster name; it never touches the current kube context or another cluster.
# Needs: docker (running), k3d, kubectl, git, uv, copier (or uv), git with the release tags. Env: E2E_MIGRATE_FROM=<tag> (default: the
# previous release, `scripts/release-check.py from-tag previous`), E2E_MIGRATE_PORT (default 8193), E2E_KEEP=1 keeps the cluster and the
# git server, E2E_WORK.
set -euo pipefail

root=$(cd "$(dirname "$0")/../.." && pwd)
# shellcheck source=SCRIPTDIR/lib/uv-cache.sh
. "$root/tests/e2e/lib/uv-cache.sh"   # a throwaway uv cache per script run (spec 208)
# shellcheck source=SCRIPTDIR/lib/docker-build.sh
. "$root/tests/e2e/lib/docker-build.sh"   # e2e_docker_build: docker build, retried once on a registry 429 (#1045)
work="${E2E_WORK:-$(mktemp -d)}"
e2e_uv_cache_start
export PATH="$PATH:$HOME/.local/bin"
export GH_TOKEN=e2e-token   # no GitHub: the repository credential is a placeholder (Argo CD pulls from the local git server)
export KUBECONFIG="$work/kubeconfig"
id="$$"
git_name="e2e-migrate-git-$id"
git_image=e2e-migrate-git
lc="e2e-mig-$id"
ctx="k3d-$lc"
port="${E2E_MIGRATE_PORT:-8193}"
cplat="uv run $root/scripts/cplat/cplat.py"   # this checkout (the candidate)
org=upg
system=upg
gitops="$work/upg-gitops"
cr="$work/upg-cluster"
fail() { echo "E2E FAIL: $*" >&2; exit 1; }
step() { echo; echo "==> $*"; }

cleanup() {
  rc=$?
  trap - EXIT
  if [ "${E2E_KEEP:-0}" != 1 ]; then
    docker rm -f "$git_name" >/dev/null 2>&1 || true
    if [ -d "$gitops" ]; then
      (cd "$gitops" && LOCAL_CLUSTER="$lc" bash scripts/local-cluster.sh down) >/dev/null 2>&1 || true
    fi
    k3d cluster delete "$lc" >/dev/null 2>&1 || true
    if [ -d "$work/from" ]; then git -C "$root" worktree remove --force "$work/from" >/dev/null 2>&1 || true; fi
  fi
  [ $rc -eq 0 ] && echo && echo "E2E MIGRATE OK" || echo "E2E MIGRATE FAILED (work dir: $work)"
  e2e_uv_cache_end
  exit $rc
}
trap cleanup EXIT

for t in docker k3d kubectl git uv; do command -v $t >/dev/null || fail "$t is required"; done
docker info >/dev/null 2>&1 || fail "docker is not running"
! k3d cluster list "$lc" >/dev/null 2>&1 || fail "the k3d cluster $lc exists already"

kk() { kubectl --context "$ctx" "$@"; }
gitc() { git -c user.name=e2e -c user.email=e2e@example.com -c commit.gpgsign=false "$@"; }
wait_for() { # <description> <command...>: poll for 10 minutes
  local what=$1; shift
  for _ in $(seq 1 120); do "$@" && return 0; sleep 5; done
  diagnose
  fail "$what"
}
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

from="${E2E_MIGRATE_FROM:-$(uv run "$root/scripts/release-check.py" from-tag previous)}"
case "${from#v}" in
  5.*) ;;
  *) fail "the previous release ($from) is not a 5.x release: there is nothing to migrate" ;;
esac

step "Build the 5.x system $system with $from's own cplat and templates (it installs its own operators)"
# shellcheck source=SCRIPTDIR/lib/upgrade-system.sh
. "$root/tests/e2e/lib/upgrade-system.sh"   # upg_create: system upg, python service upg-api in dev, staging and prod, postgres 16
# This test needs the in-cluster database only: no bucket, cache or broker, so the system installs CloudNativePG and external-secrets.
upg_types() { FROM_TYPES="database"; }
upg_create "$from" "$work" "$port" "k3d-${lc}-registry:5112" || fail "creating the system on $from (lib/upgrade-system.sh) failed"
[ -f "$gitops/operators/root.yaml" ] || fail "the 5.x system has no operators/root.yaml: it does not install its own operators"
[ -f "$gitops/operators/apps/cloudnative-pg.yaml" ] || fail "the 5.x system does not install CloudNativePG itself"
echo "ok   $from rendered $system: operators/root.yaml and operators/apps/cloudnative-pg.yaml"

step "Create the empty cluster repo upg-cluster with this checkout"
$cplat cluster new upg-cluster --org "$org" --no-github --skip-tasks --dir "$work" >/dev/null || fail "cplat cluster new failed"
[ -f "$cr/cluster.yaml" ] || fail "cluster new did not write $cr/cluster.yaml"
[ -f "$cr/.platform-version" ] || fail "cluster new did not stamp the platform version"
echo "ok   $cr"

step "Start the git server: an HTTPS smart-git server for github.com/$org/*, serving both repos"
mkdir -p "$work/git/$org"
for r in upg-gitops upg-cluster; do
  (cd "$work/$r" && git branch -M main && git clone -q --bare . "$work/git/$org/$r" && { git remote remove origin 2>/dev/null || true; } \
    && git remote add origin "$work/git/$org/$r" && git fetch -q origin main && git branch -q --set-upstream-to=origin/main main)
  git -C "$work/$r" config user.name e2e
  git -C "$work/$r" config user.email e2e@example.com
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
  "    location /$org/ {" \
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
  "mkdir -p /run" \
  "fcgiwrap -s unix:/run/fcgiwrap.sock &" \
  "for _ in 1 2 3 4 5 6 7 8 9 10; do [ -S /run/fcgiwrap.sock ] && break; sleep 1; done" \
  "chmod 666 /run/fcgiwrap.sock" \
  "exec nginx -g 'daemon off;'" > "$ctx_dir/start.sh"
e2e_docker_build -q -t "$git_image" "$ctx_dir" >/dev/null
# the repositories are a bind mount: a merge that is pushed to the bare repository is served at once (the migration merges twice)
docker create --name "$git_name" -v "$work/git:/srv/git:ro" "$git_image" >/dev/null
docker start "$git_name" >/dev/null
echo "ok   git server $git_name serves $org/upg-gitops and $org/upg-cluster"

# wire: once the cluster's Docker network, DNS and Argo CD namespace exist, put the git server in reach and mark the org credential (and both
# repositories and the chart repositories of CloudNativePG and external-secrets) insecure, so Argo CD pulls from it as if it were github.com (as tests/e2e/clusters.sh)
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
  kk -n argocd create secret generic github-creds --from-literal=url="https://github.com/$org" --from-literal=username="$org" \
    --from-literal=password=e2e-token --from-literal=insecure=true --dry-run=client -o yaml | kk apply -f - >/dev/null
  kk -n argocd label secret github-creds argocd.argoproj.io/secret-type=repo-creds --overwrite >/dev/null
  for r in upg-gitops upg-cluster; do
    kk -n argocd create secret generic "repo-$r" --from-literal=type=git --from-literal=url="https://github.com/$org/$r" \
      --from-literal=username="$org" --from-literal=password=e2e-token --from-literal=insecure=true --dry-run=client -o yaml \
      | kk apply -f - >/dev/null
    kk -n argocd label secret "repo-$r" argocd.argoproj.io/secret-type=repository --overwrite >/dev/null
  done
  # Both chart indexes name their tarballs on github.com, which is the git server here (it passes everything but /$org/ on).
  local chart name url
  for chart in cloudnative-pg=https://cloudnative-pg.github.io/charts external-secrets=https://charts.external-secrets.io; do
    name=${chart%%=*} url=${chart#*=}
    kk -n argocd create secret generic "repo-$name-charts" --from-literal=type=helm --from-literal=name="$name" \
      --from-literal=url="$url" --from-literal=insecure=true --dry-run=client -o yaml | kk apply -f - >/dev/null
    kk -n argocd label secret "repo-$name-charts" argocd.argoproj.io/secret-type=repository --overwrite >/dev/null
  done
  echo "ok   $lc: github.com resolves to the git server ($ip), the credential is insecure"
}

step "Build the cluster with the 5.x system's own cluster-up: Argo CD, then its operators/root.yaml (CloudNativePG), then its bootstrap/"
(cd "$gitops" && LOCAL_CLUSTER="$lc" LOCAL_HTTP_PORT="$port" bash scripts/local-cluster.sh up >"$work/cluster-up.log" 2>&1) &
up_pid=$!
wire &
wire_pid=$!
wait "$up_pid" || { tail -40 "$work/cluster-up.log" || true; diagnose; fail "the system's cluster-up failed"; }
wait "$wire_pid" || fail "wiring the git server failed"
echo "ok   $ctx is up; operators/root.yaml and bootstrap/ are applied"

step "The operator and the database run (within 10 minutes), and a row is written"
cnpg_ready() { [ -n "$(kk get deploy -A -l app.kubernetes.io/name=cloudnative-pg -o jsonpath='{.items[0].status.readyReplicas}' 2>/dev/null || true)" ]; }
wait_for "the CloudNativePG operator Deployment is not ready" cnpg_ready
db_ns="$system-dev"
db_phase() { kk -n "$db_ns" get clusters.postgresql.cnpg.io -o jsonpath='{.items[0].status.phase}' 2>/dev/null || true; }
db_healthy() { [ "$(db_phase)" = "Cluster in healthy state" ]; }
wait_for "the CNPG Cluster in $db_ns is not healthy (phase '$(db_phase)')" db_healthy
primary() { kk -n "$db_ns" get clusters.postgresql.cnpg.io -o jsonpath='{.items[0].status.currentPrimary}'; }
psql_do() { kk -n "$db_ns" exec "$(primary)" -c postgres -- psql -U postgres -At -c "$1"; }
psql_do "create table migration_check (v text); insert into migration_check values ('survives-the-migration')" >/dev/null \
  || fail "could not write the row into the database"
[ "$(psql_do 'select v from migration_check')" = survives-the-migration ] || fail "the row does not read back before the migration"
echo "ok   $db_ns: the row is written in $(primary)"

# snapshot <file>: the UID of every operator Deployment, of the CNPG Cluster, of its instance pods and of the operator pods, with the pods'
# restart counts; sorted, so that two snapshots can be compared with diff
snapshot() {
  {
    kk get deploy -A -l app.kubernetes.io/name=cloudnative-pg -o jsonpath='{range .items[*]}deployment {.metadata.namespace}/{.metadata.name} {.metadata.uid}{"\n"}{end}'
    kk get clusters.postgresql.cnpg.io -A -o jsonpath='{range .items[*]}cluster {.metadata.namespace}/{.metadata.name} {.metadata.uid}{"\n"}{end}'
    kk get pods -A -l cnpg.io/podRole=instance -o jsonpath='{range .items[*]}pod {.metadata.namespace}/{.metadata.name} {.metadata.uid} restarts={range .status.containerStatuses[*]}{.restartCount},{end}{"\n"}{end}'
    kk get pods -A -l app.kubernetes.io/name=cloudnative-pg -o jsonpath='{range .items[*]}pod {.metadata.namespace}/{.metadata.name} {.metadata.uid} restarts={range .status.containerStatuses[*]}{.restartCount},{end}{"\n"}{end}'
  } | sort > "$1"
}
app_uid() { kk -n argocd get application "$1" -o jsonpath='{.metadata.uid}' 2>/dev/null || true; }
# every CNPG Cluster of the system (dev, staging, prod) is healthy with all its instances ready, so that no replica appears after the snapshot
cnpg_states() {
  kk get clusters.postgresql.cnpg.io -A -o jsonpath='{range .items[*]}{.metadata.namespace}/{.metadata.name} {.status.readyInstances}/{.spec.instances} {.status.phase}{"\n"}{end}' 2>/dev/null || true
}
all_cnpg_ready() {
  local states ns line
  states=$(cnpg_states)
  for ns in "$system-dev" "$system-staging" "$system-prod"; do
    printf '%s\n' "$states" | grep -q "^$ns/" || return 1
  done
  while IFS= read -r line; do
    [ -n "$line" ] || continue
    set -- $line
    [ "${2%/*}" = "${2#*/}" ] && [ "${2%/*}" != "" ] || return 1
    [ "${line#* * }" = "Cluster in healthy state" ] || return 1
  done <<<"$states"
}
wait_for "not every CNPG Cluster has all its instances ready: $(cnpg_states | tr '\n' ';')" all_cnpg_ready
# Every environment's database has all its instances before the first snapshot: prod has three, and a pod that starts later would look
# like one the migration created.
databases_complete() {
  local rows
  rows=$(kk get clusters.postgresql.cnpg.io -A -o jsonpath='{range .items[*]}{.spec.instances} {.status.readyInstances} {.status.phase}{"\n"}{end}' 2>/dev/null || true)
  [ "$(printf '%s\n' "$rows" | grep -c .)" = 3 ] || return 1
  printf '%s\n' "$rows" | awk '{phase=$0; sub(/^[^ ]* [^ ]* /, "", phase)} $1 != $2 || phase != "Cluster in healthy state" {bad=1} END {exit bad}'
}
wait_for "a database of dev, staging or prod does not have all its instances" databases_complete
snapshot "$work/before.txt"
for kind in "deployment " "cluster " "pod "; do grep -q "^$kind" "$work/before.txt" || fail "the snapshot has no ${kind% } (see $work/before.txt)"; done
root_uid=$(app_uid "$system-root")
[ -n "$root_uid" ] || fail "no Application $system-root before the migration"
cat "$work/before.txt"
echo "ok   recorded before: $(wc -l < "$work/before.txt" | tr -d ' ') objects, Application $system-root $root_uid"

# commit_main <repo> <branch>: merge a pull request branch into main and serve the result
merge() {
  local repo=$1 branch=$2
  git -C "$repo" show-ref --verify -q "refs/heads/$branch" || fail "$repo has no branch $branch (the pull request)"
  gitc -C "$repo" merge -q --no-edit "$branch" || fail "merging $branch into main of $repo failed"
  git -C "$repo" push -q origin main || fail "serving main of $repo failed"
}

step "Migration run 1: the operator pull request (a branch of the cluster repo)"
(cd "$gitops" && $cplat platform update --repo . --migrate --no-github --cluster-dir "$cr" --context "$ctx" --skip-tasks) | tee "$work/migrate-1.out" \
  || fail "run 1 of platform update --migrate failed"
git -C "$cr" show-ref --verify -q refs/heads/cluster/migrate-$system || fail "run 1 opened no branch cluster/migrate-$system in the cluster repo"
grep -q "cloudnative-pg" "$work/migrate-1.out" || fail "run 1 does not name the operator cloudnative-pg"
[ -d "$gitops/operators" ] || fail "run 1 changed the system repo (operators/ is gone)"
git -C "$gitops" show-ref --verify -q refs/heads/chore/platform-migrate-6 && fail "run 1 opened the system pull request before the takeover"
merge "$cr" "cluster/migrate-$system"
grep -q "cloudnative-pg" "$cr/cluster.yaml" || fail "the cluster repo does not list cloudnative-pg after the merge"
echo "ok   cluster/migrate-$system is merged: the cluster repo lists cloudnative-pg"

step "Bootstrap the cluster repo into the same context ($ctx)"
(cd "$cr" && KUBE_CONTEXT="$ctx" REPO_TOKEN=e2e-token bash scripts/bootstrap.sh) >"$work/bootstrap.log" 2>&1 \
  || { tail -40 "$work/bootstrap.log" || true; diagnose; fail "the cluster repo's bootstrap failed"; }
tail -3 "$work/bootstrap.log"
operators_from_cluster() { [ "$(kk -n argocd get application platform-operators -o jsonpath='{.spec.source.repoURL} {.status.sync.status}' 2>/dev/null || true)" = "https://github.com/$org/upg-cluster Synced" ]; }
refresh() { for a in "$@"; do kk -n argocd annotate application "$a" argocd.argoproj.io/refresh=hard --overwrite >/dev/null 2>&1 || true; done; }
refresh platform-operators
wait_for "platform-operators is not Synced from $org/upg-cluster" operators_from_cluster
echo "ok   platform-operators is Synced from the cluster repo"

step "Migration run 2: the takeover is proved, then the system and the registration pull requests"
(cd "$gitops" && $cplat platform update --repo . --migrate --no-github --cluster-dir "$cr" --context "$ctx" --skip-tasks) | tee "$work/migrate-2.out" \
  || fail "run 2 of platform update --migrate failed"
git -C "$gitops" show-ref --verify -q refs/heads/chore/platform-migrate-6 || fail "run 2 opened no system pull request (chore/platform-migrate-6)"
git -C "$cr" show-ref --verify -q refs/heads/cluster/add-$system || fail "run 2 opened no registration pull request (cluster/add-$system)"
merge "$gitops" chore/platform-migrate-6
merge "$cr" "cluster/add-$system"
[ ! -e "$gitops/operators" ] || fail "operators/ is still in the system repo after the merge"
grep -q "$org/upg-gitops" "$cr/cluster.yaml" || fail "the cluster repo does not list $org/upg-gitops after the merge"
echo "ok   both pull requests are merged: the system repo has no operators/, the cluster repo lists the system"

step "The cluster repo's system-$system application adopts $system-root (within 10 minutes)"
refresh systems-root "system-$system" "$system-root"
adopted() {
  refresh "system-$system" "$system-root"
  local a
  a=$(kk -n argocd get application "$system-root" -o jsonpath='{.metadata.annotations.argocd\.argoproj\.io/tracking-id} {.metadata.labels.app\.kubernetes\.io/instance}' 2>/dev/null || true)
  case "$a" in *"system-$system"*) return 0 ;; esac
  return 1
}
wait_for "$system-root is not managed by system-$system" adopted
synced_system() { [ "$(kk -n argocd get application "system-$system" -o jsonpath='{.status.sync.status}' 2>/dev/null || true)" = Synced ]; }
wait_for "system-$system is not Synced" synced_system
echo "ok   system-$system is Synced and manages $system-root"

step "Nothing was recreated: UIDs and restart counts, the row, the application's name"
snapshot "$work/after.txt"
diff -u "$work/before.txt" "$work/after.txt" || fail "an operator Deployment, the CNPG Cluster or a pod changed its UID or restarted (diff above)"
echo "ok   the operator Deployments, the CNPG Cluster and its pods keep their UIDs; no restart"
[ "$(psql_do 'select v from migration_check')" = survives-the-migration ] || fail "the row does not read back after the migration"
echo "ok   the row reads back"
[ "$(app_uid "$system-root")" = "$root_uid" ] || fail "Application $system-root was recreated (UID $root_uid before, '$(app_uid "$system-root")' after)"
echo "ok   Application $system-root keeps its name and UID $root_uid"
db_healthy || fail "the CNPG Cluster is not healthy after the migration (phase '$(db_phase)')"
