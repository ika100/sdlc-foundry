#!/usr/bin/env bash
# Lets main reuse the images and the gates of the pull request run instead of a second full run (platform spec 255).
#   image-reuse.sh record   in the PR run, after the image jobs: writes ./image-record.json (digests, commit, tree, PR, run)
#   image-reuse.sh decide   on main: finds the merged PR and its successful ci run, checks every condition in order and
#                           writes reuse=true|false (and the reason of a full run) to $GITHUB_OUTPUT and the job summary.
# `decide` always exits 0: a lookup that fails is a full run, never a failed run. Digests and names it reads are
# untrusted data: a digest must match sha256:<64 hex> before a command sees it. Needs bash, jq, gh and docker only.
# Platform-owned: /platform:update replaces this file.
set -euo pipefail

die() {
  echo "image-reuse record: $1" >&2
  exit 1
}

record() {
  local var
  for var in GITHUB_REPOSITORY GITHUB_SHA GITHUB_RUN_ID GITHUB_RUN_ATTEMPT PR_NUMBER DIGESTS_DIR; do
    [ -n "${!var:-}" ] || die "$var is not set"
  done
  [[ "$PR_NUMBER" =~ ^[1-9][0-9]*$ ]] || die "PR_NUMBER is not a number: $PR_NUMBER"
  [[ "$GITHUB_RUN_ID" =~ ^[1-9][0-9]*$ ]] || die "GITHUB_RUN_ID is not a number: $GITHUB_RUN_ID"
  [[ "$GITHUB_RUN_ATTEMPT" =~ ^[1-9][0-9]*$ ]] || die "GITHUB_RUN_ATTEMPT is not a number: $GITHUB_RUN_ATTEMPT"
  [ -d "$DIGESTS_DIR" ] || die "no digests directory $DIGESTS_DIR"
  local tree sub arch count name images='{}' found=0
  tree="$(git rev-parse 'HEAD^{tree}' 2>/dev/null)" || die "git rev-parse HEAD^{tree} failed"
  for sub in "$DIGESTS_DIR"/digests-*; do
    [ -d "$sub" ] || continue
    found=1
    arch="${sub##*/digests-}"
    count="$(find "$sub" -mindepth 1 -maxdepth 1 | wc -l | tr -d ' ')"
    [ "$count" = 1 ] || die "$sub holds $count entries, expected exactly one digest file"
    name="$(ls -A "$sub")"
    [[ "$name" =~ ^[0-9a-f]{64}$ ]] || die "$sub holds no 64-hex digest file name"
    images="$(printf '%s' "$images" | jq -c --arg a "$arch" --arg d "sha256:$name" '.[$a] = $d')"
  done
  [ "$found" = 1 ] || die "no digests-<arch> directory in $DIGESTS_DIR"
  jq -n --arg repo "$GITHUB_REPOSITORY" --argjson pr "$PR_NUMBER" --argjson run "$GITHUB_RUN_ID" \
    --argjson attempt "$GITHUB_RUN_ATTEMPT" --arg commit "$GITHUB_SHA" --arg tree "$tree" --argjson images "$images" \
    '{schema: 1, repository: $repo, pr: $pr, run_id: $run, run_attempt: $attempt, commit: $commit, tree: $tree, images: $images}' \
    > image-record.json.tmp || die "writing image-record.json failed"
  mv image-record.json.tmp image-record.json
}

decide_body() {
  local out="${GITHUB_OUTPUT:-/dev/null}" summary="${GITHUB_STEP_SUMMARY:-/dev/null}"
  local R="${GITHUB_REPOSITORY:-}" S="${GITHUB_SHA:-}" IMG="${IMAGE:-}" MAT="${MATRIX:-}" ATT="${ATTEST:-false}"
  local tmp errf reason='' RES='' J=''
  tmp="$(mktemp -d)"
  errf="$tmp/err"
  : > "$errf"
  trap 'rm -rf "$tmp"' EXIT

  full_run() {
    reason="$(printf '%s' "$1" | tr '\r\n' '  ')"
    printf 'reuse=false\nreason=%s\n' "$reason" >> "$out"
    printf 'full run: %s\n' "$reason" >> "$summary"
    echo "image-reuse: full run: $reason"
    exit 0
  }
  lookup_fail() { full_run "lookup failed: $1 ($2)"; }
  # run <what> <command...>: the output lands in RES; a failing command is a failed lookup
  run() {
    local what="$1"
    shift
    if ! RES="$("$@" 2>"$errf")"; then lookup_fail "$what" "$(sed -n 1p "$errf")"; fi
  }
  # jqr <what> <filter> [jq options]: filters the JSON in J into RES
  jqr() {
    local what="$1" filter="$2"
    shift 2
    if ! RES="$(printf '%s' "$J" | jq -r "$@" "$filter" 2>"$errf")"; then lookup_fail "$what" "$(sed -n 1p "$errf")"; fi
  }

  local tool
  for tool in gh jq docker; do
    command -v "$tool" > /dev/null 2>&1 || lookup_fail "$tool is not available" "command not found"
  done
  [ -n "$R" ] && [ -n "$S" ] && [ -n "$IMG" ] && [ -n "$MAT" ] || lookup_fail "environment" "GITHUB_REPOSITORY, GITHUB_SHA, IMAGE or MATRIX is not set"
  local s7="${S:0:7}" n head headsha cf

  # 1 the merged pull request
  run "list the pull requests of $s7" gh api "repos/$R/commits/$S/pulls"
  J="$RES"
  jqr "read the pull requests of $s7" '[.[] | select(.merged_at != null and .merge_commit_sha == $s and .base.ref == "main")] | .[0] | if . == null then "" else (.number | tostring) end' --arg s "$S"
  n="$RES"
  [[ "$n" =~ ^[1-9][0-9]*$ ]] || full_run "no pull request was merged as $s7"

  # 2 not from a fork
  run "read pull request #$n" gh api "repos/$R/pulls/$n"
  J="$RES"
  jqr "read pull request #$n" '(.head.repo.full_name // "") + "\n" + (.head.sha // "") + "\n" + (.changed_files | tostring)'
  head="$(printf '%s\n' "$RES" | sed -n 1p)"
  headsha="$(printf '%s\n' "$RES" | sed -n 2p)"
  cf="$(printf '%s\n' "$RES" | sed -n 3p)"
  [ "$head" = "$R" ] || full_run "PR #$n comes from a fork"
  [[ "$headsha" =~ ^[0-9a-f]{40}$ ]] || lookup_fail "read pull request #$n" "head sha is $headsha"

  # 3 the complete file list
  run "list the files of PR #$n" gh api --paginate "repos/$R/pulls/$n/files"
  J="$RES"
  jqr "read the files of PR #$n" 'add // [] | length' -s
  local k="$RES"
  [ "$k" = "$cf" ] || full_run "PR #$n lists $k of $cf changed files"

  # 4 no workflow, Dockerfile or trivy-ignore change
  jqr "read the files of PR #$n" 'add // [] | .[] | .filename, (.previous_filename // empty)' -s
  local bad
  bad="$(printf '%s\n' "$RES" | grep -E -m1 -e '^\.github/workflows/' -e '(^|/)Dockerfile[^/]*$' -e '^\.trivyignore\.yaml$' || true)"
  [ -z "$bad" ] || full_run "PR #$n changes $bad"

  # 5 the successful ci run on the PR's last head. GitHub empties pull_requests of a run once its PR is merged, so an
  # empty list matches too (head_sha and event select the run; check 7 matches the run's record to the PR).
  run "list the ci runs of PR #$n" gh api "repos/$R/actions/workflows/ci.yml/runs?event=pull_request&head_sha=$headsha&per_page=50"
  J="$RES"
  jqr "read the ci runs of PR #$n" '[.workflow_runs[] | select(.conclusion == "success" and (([.pull_requests[]?.number] | length == 0) or ([.pull_requests[]?.number] | index($n) != null)))] | map(.id) | max // empty' --argjson n "$n"
  local id="$RES"
  [[ "$id" =~ ^[1-9][0-9]*$ ]] || full_run "PR #$n has no successful ci run on its head ${headsha:0:7}"

  # 6 every gate job of that run succeeded
  run "list the jobs of run $id" gh api "repos/$R/actions/runs/$id/jobs?per_page=100"
  J="$RES"
  jqr "read the jobs of run $id" '[.jobs[] | .name as $nm | ((["quality", "test", "security", "ci-extra"] | map(select(. as $g | $nm == $g or ($nm | startswith($g + " ")) or (($nm | startswith("$")) and ($nm | test("[^a-z-]" + $g + "[^a-z-]")))))) | .[0]) as $g1 | (if $g1 != null then $g1 elif ($nm | startswith("docker (")) and (($nm | startswith("docker (publish")) | not) then "docker" else null end) as $g | select($g != null) | {gate: $g, name: $nm, url: .html_url, conclusion: (.conclusion // "none")}]' -c
  local jobs="$RES" gate
  for gate in quality test security ci-extra docker; do
    J="$jobs"
    jqr "read the jobs of run $id" '[.[] | select(.gate == $g)] | length' --arg g "$gate"
    [ "$RES" != 0 ] || full_run "PR run $id: no $gate job"
    jqr "read the jobs of run $id" '[.[] | select(.gate == $g and .conclusion != "success")] | .[0] // empty | .name + " concluded " + .conclusion' --arg g "$gate"
    [ -z "$RES" ] || full_run "PR run $id: $RES"
  done

  # 7 the image record of that run
  local dl="$tmp/record"
  mkdir -p "$dl"
  if ! gh run download "$id" -R "$R" -n image-record -D "$dl" > /dev/null 2>"$errf" || [ ! -f "$dl/image-record.json" ]; then
    full_run "PR run $id has no image-record"
  fi
  J="$(cat "$dl/image-record.json")"
  local field want
  for field in schema repository pr run_id; do
    case "$field" in
      schema) want=1 ;;
      repository) want="$R" ;;
      pr) want="$n" ;;
      run_id) want="$id" ;;
    esac
    jqr "read the image-record of run $id" '.[$f] | tostring' --arg f "$field"
    [ "$RES" = "$want" ] || full_run "PR run $id: image-record $field is $RES"
  done

  # 8 the same tree
  jqr "read the image-record of run $id" '.tree // ""'
  local rtree="$RES" rec="$J"
  run "read the tree of $s7" gh api "repos/$R/git/commits/$S" --jq .tree.sha
  [ "$RES" = "$rtree" ] || full_run "PR run $id built tree ${rtree:0:12}, main's commit has tree ${RES:0:12}"

  # 9 an image for every architecture
  J="$MAT"
  jqr "read the architecture matrix" '.[].arch'
  local archs_list="$RES" arch dig
  local -a digs=()
  while IFS= read -r arch; do
    J="$rec"
    jqr "read the image-record of run $id" '.images[$a] // ""' --arg a "$arch"
    dig="$RES"
    [[ "$dig" =~ ^sha256:[0-9a-f]{64}$ ]] || full_run "PR run $id built no $arch image"
    digs+=("$dig")
  done <<< "$archs_list"

  # 10 the digests resolve in GHCR
  for dig in "${digs[@]}"; do
    docker buildx imagetools inspect "$IMG@$dig" > /dev/null 2>&1 || full_run "$IMG@$dig does not resolve in GHCR"
  done

  # 11 the attestations (public repositories and paid plans only). A digest with no attestation at all (the PR run's
  # attest step is refused on a private repository of a plan without them) reuses on the run record, with a notice; a
  # digest whose attestation exists but does not verify is a full run.
  local unattested=false
  if [ "$ATT" = true ]; then
    for dig in "${digs[@]}"; do
      if ! gh attestation verify "oci://$IMG@$dig" --repo "$R" --signer-workflow "$R/.github/workflows/ci.yml" > /dev/null 2>"$errf"; then
        if grep -q -i -E 'no attestations? found' "$errf"; then
          unattested=true
        else
          full_run "attestation of $IMG@$dig not verified"
        fi
      fi
    done
  fi
  if [ "$unattested" = true ]; then
    echo "::notice::reused unattested: the PR run's images have no attestation (private repository on a plan without them); reuse rests on the run record"
  fi

  # reuse
  J="$MAT"
  jqr "read the architecture matrix" '[.[].arch]' -c
  local archs="$RES"
  J="$rec"
  jqr "read the image-record of run $id" '.images as $i | $a | map({key: ., value: $i[.]}) | from_entries' -c --argjson a "$archs"
  local digests="$RES"
  {
    printf 'reuse=true\npr=%s\nrun=%s\nrun_url=%s\ntree=%s\ndigests=%s\narchs=%s\n' \
      "$n" "$id" "${GITHUB_SERVER_URL:-https://github.com}/$R/actions/runs/$id" "$rtree" "$digests" "$archs"
  } >> "$out"
  {
    printf 'reuse: PR #%s run %s on tree %s…\n\n' "$n" "$id" "${rtree:0:12}"
    if [ "$ATT" != true ] || [ "$unattested" = true ]; then
      printf 'no attestation: reuse rests on the run record\n\n'
    fi
    printf '| gate | PR run job | conclusion |\n| --- | --- | --- |\n'
  } >> "$summary"
  J="$jobs"
  jqr "read the jobs of run $id" '.[] | "| " + .gate + " | [" + .name + "](" + .url + ") | " + .conclusion + " |"'
  printf '%s\n' "$RES" >> "$summary"
  exit 0
}

# kill_tree <pid>: ends a process and everything it started
kill_tree() {
  local child
  for child in $(pgrep -P "$1" 2> /dev/null || true); do kill_tree "$child"; done
  kill "$1" 2> /dev/null || true
}

# decide: runs the decision under an overall deadline (IMAGE_REUSE_DEADLINE_SECONDS, default 30; spec 255, AC-255.3).
# Over it the lookup is cut off and the answer is a full run, never a failed run.
decide() {
  local deadline="${IMAGE_REUSE_DEADLINE_SECONDS:-30}" ticks pid=0 status=0 waited=0
  [[ "$deadline" =~ ^[1-9][0-9]*$ ]] || deadline=30
  ticks=$((deadline * 5))
  decide_body &
  pid=$!
  while kill -0 "$pid" 2> /dev/null; do
    if [ "$waited" -ge "$ticks" ]; then
      kill_tree "$pid"
      wait "$pid" 2> /dev/null || true
      local reason="the reuse decision took over ${deadline} s"
      printf 'reuse=false\nreason=%s\n' "$reason" >> "${GITHUB_OUTPUT:-/dev/null}"
      printf 'full run: %s\n' "$reason" >> "${GITHUB_STEP_SUMMARY:-/dev/null}"
      echo "image-reuse: full run: $reason"
      exit 0
    fi
    sleep 0.2
    waited=$((waited + 1))
  done
  wait "$pid" || status=$?
  exit "$status"
}

case "${1:-}" in
  record) record ;;
  decide) decide ;;
  *)
    echo "usage: image-reuse.sh record|decide" >&2
    exit 2
    ;;
esac
