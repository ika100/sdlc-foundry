#!/usr/bin/env bash
# Publish the release (spec 217, ADR-125): check that the commit built is the tagged one, build the jar (with its sources and
# javadoc jars) with the tag's version,
# then deploy it to pom.xml's distributionManagement: the GitHub Packages Maven registry of the host the repo lives on
# (maven.pkg.github.com on github.com, <host>/_registry/maven or maven.<host> on GitHub Enterprise Server). GitHub
# Enterprise Cloud with data residency (*.ghe.com) has no Maven registry (#1360): there the jars and the POM are attached
# to the tag's GitHub release instead (needs contents: write). The `publish` CI job runs it on a v* tag, after every gate
# of the same run passed, so the build skips the tests. A failed deploy prints the registry's HTTP status and a hint.
#   devbox run publish vX.Y.Z             check, build, deploy (needs GH_TOKEN with packages: write; *.ghe.com: contents: write)
#   devbox run publish vX.Y.Z --dry-run   check and build only; prints what it would deploy, no registry or release call
# The tag is the version: pom.xml keeps its development version; only the build carries X.Y.Z.
set -euo pipefail

usage() { echo "usage: publish.sh vX.Y.Z [--dry-run]" >&2; exit 2; }
[ $# -ge 1 ] && [ $# -le 2 ] || usage
tag="$1"
dry_run=0
if [ $# -eq 2 ]; then [ "$2" = "--dry-run" ] || usage; dry_run=1; fi
[[ "$tag" =~ ^v[0-9]+\.[0-9]+\.[0-9]+([-.+][0-9A-Za-z.+-]+)?$ ]] || usage
version="${tag#v}"

HELP=org.apache.maven.plugins:maven-help-plugin:3.6.0:evaluate
VERSIONS=org.codehaus.mojo:versions-maven-plugin:2.25.2:set
pom() { mvn -B -q "$HELP" -Dexpression="$1" -DforceStdout; }

manifest=$(pom project.version)

# The version this commit builds: the tag's only when HEAD carries the tag and nothing is changed, else pom.xml's.
built="$manifest"
tagged=$(git rev-parse -q --verify "refs/tags/$tag^{commit}" 2>/dev/null || true)
if [ -n "$tagged" ] && [ "$tagged" = "$(git rev-parse HEAD)" ] && [ -z "$(git status --porcelain)" ]; then
  built="$version"
fi
if [ "$built" != "$version" ]; then
  echo "publish: the built version is $built but the tag is $tag ($version); nothing was published" >&2
  echo "fix: tag the commit you build (git tag $tag on HEAD), fetch the tags (actions/checkout with fetch-depth: 0), and commit or stash local changes" >&2
  exit 1
fi

group=$(pom project.groupId)
artifact=$(pom project.artifactId)
registry=$(pom project.distributionManagement.repository.url 2>/dev/null || true)

# The host the repo lives on: the CI job's server, else origin's host (#1360).
host="${GITHUB_SERVER_URL:-}"
if [ -z "$host" ]; then
  host=$(git remote get-url origin 2>/dev/null || true)
fi
host="${host#*://}"; host="${host#*@}"; host="${host%%[:/]*}"
host=$(printf '%s' "$host" | tr '[:upper:]' '[:lower:]')
target=registry
case "$host" in
  github.com|"") expected="https://maven.pkg.github.com/<owner>/<repo>" ;;
  *.ghe.com) target=release ;;   # GitHub Packages has no Maven registry with data residency: the release takes the jars
  *) expected="https://$host/_registry/maven/<owner>/<repo> (or https://maven.$host/<owner>/<repo> with subdomain isolation)" ;;
esac
if [ "$target" = registry ]; then
  case "$registry" in
    https://maven.pkg.github.com/*/*|https://*/_registry/maven/*/*|https://maven."${host:-none}"/*/*) ;;
    *) echo "publish: pom.xml deploys to '$registry', not to a GitHub Packages Maven registry; nothing was published" >&2
       echo "fix: set distributionManagement/repository (id github) to $expected (ADR-125)" >&2
       exit 1 ;;
  esac
  # A registry of another host never knows the job's token: it answers 401 (#1360).
  registry_host="${registry#https://}"; registry_host="${registry_host%%/*}"
  case "$host:$registry_host" in
    ":"*|github.com:maven.pkg.github.com|*:maven."${host:-none}"|*:"${host:-none}") ;;
    *) echo "publish: pom.xml deploys to $registry_host, but the repo lives on $host (its registry: $expected)" >&2
       if [ -n "${GITHUB_SERVER_URL:-}" ]; then
         echo "fix: point distributionManagement/repository in pom.xml at $expected; nothing was published" >&2
         exit 1
       fi ;;
  esac
else
  echo "publish: $host is GitHub Enterprise Cloud with data residency, which has no GitHub Packages Maven registry; the jars go to the GitHub release $tag instead" >&2
fi
jar="target/$artifact-$version.jar"
# the jar with its sources and javadoc jars: consumers' IDEs show both (#1058)
jars=("$jar" "target/$artifact-$version-sources.jar" "target/$artifact-$version-javadoc.jar")

# set the tag's version for this build only: pom.xml is restored whatever happens
settings=$(mktemp)
cp pom.xml .pom.xml.orig
trap 'mv -f .pom.xml.orig pom.xml; rm -f "$settings"' EXIT
mvn -B -q "$VERSIONS" -DnewVersion="$version" -DgenerateBackupPoms=false >&2
set_to=$(pom project.version)
if [ "$set_to" != "$version" ]; then
  echo "publish: the built version is $set_to but the tag is $tag ($version); nothing was published" >&2
  echo "fix: keep the project's own <version> element in pom.xml so that versions:set can change it" >&2
  exit 1
fi

if [ "$dry_run" -eq 1 ] || [ "$target" = release ]; then
  mvn -B -DskipTests -Djacoco.skip=true package >&2
  for f in "${jars[@]}"; do
    [ -f "$f" ] || { echo "publish: the build wrote no $f" >&2; exit 1; }
  done
fi
if [ "$target" = release ]; then
  pomfile="target/$artifact-$version.pom"
  cp pom.xml "$pomfile"
  if [ "$dry_run" -eq 1 ]; then
    echo "publish: would attach ${jars[0]}, ${jars[1]}, ${jars[2]} and $pomfile ($group:$artifact:$version) to the GitHub release $tag on $host"
    exit 0
  fi
  : "${GH_TOKEN:?publish: GH_TOKEN is not set (the publish CI job passes GITHUB_TOKEN with contents: write)}"
  export GH_HOST="$host"
  gh release view "$tag" >/dev/null 2>&1 || gh release create "$tag" --verify-tag --title "$tag" --generate-notes >&2
  gh release upload "$tag" "${jars[@]}" "$pomfile" --clobber >&2
  echo "publish: attached $group:$artifact:$version (jar, sources, javadoc, POM) to the GitHub release $tag on $host"
  exit 0
fi
if [ "$dry_run" -eq 1 ]; then
  echo "publish: would publish ${jars[0]}, ${jars[1]} and ${jars[2]} as $group:$artifact:$version to $registry"
  exit 0
fi

: "${GH_TOKEN:?publish: GH_TOKEN is not set (the publish CI job passes GITHUB_TOKEN with packages: write)}"
user="${GITHUB_ACTOR:-x-access-token}"
path="$(printf '%s' "$group" | tr . /)/$artifact/$version/$artifact-$version.pom"
if curl -fsS -o /dev/null -u "$user:$GH_TOKEN" "$registry/$path" 2>/dev/null; then
  echo "publish: $group:$artifact:$version is already in $registry; nothing to do (a rerun of the same tag)"
  exit 0
fi
# the token stays in the environment: the settings file names it, it never holds it
cat > "$settings" <<EOF
<settings>
  <servers>
    <server>
      <id>github</id>
      <username>$user</username>
      <password>\${env.GH_TOKEN}</password>
    </server>
  </servers>
</settings>
EOF
log=$(mktemp)
trap 'mv -f .pom.xml.orig pom.xml; rm -f "$settings" "$log"' EXIT
if mvn -B -s "$settings" -DskipTests -Djacoco.skip=true deploy 2>&1 | tee "$log" >&2; then
  echo "publish: published $group:$artifact:$version to $registry"
  exit 0
fi
# Maven names the status but not the registry's response: show both, and what the status usually means (#1360).
status=$(grep -oE 'status code: [0-9]{3}' "$log" | tail -n 1 | grep -oE '[0-9]{3}' || true)
echo "publish: the deploy to $registry failed${status:+ with HTTP $status}; see the Maven output above" >&2
body=$(mktemp)
probe=$(curl -sS -o "$body" -w '%{http_code}' -u "$user:$GH_TOKEN" "$registry/$(printf '%s' "$group" | tr . /)/$artifact/maven-metadata.xml" 2>&1 || true)
echo "publish: probe GET $registry/.../$artifact/maven-metadata.xml answered HTTP ${probe:-none}: $(head -c 400 "$body" 2>/dev/null | tr '\n' ' ')" >&2
rm -f "$body"
code="${status:-$probe}"
case "$code" in
  401) echo "hint: 401: the registry does not accept the token: expired, missing packages: write, or a token of another host (the repo's registry is $expected)" >&2 ;;
  403) echo "hint: 403: the token lacks packages: write (the publish job grants it), or the package belongs to another repo" >&2 ;;
  400|404|422) echo "hint: $code on $registry_host: the registry refused the path; on GitHub Enterprise Server the Maven registry may be off for the instance or the organization (ask its admins), or it lives at the other address (_registry/maven or maven.<host>)" >&2 ;;
  409) echo "hint: 409: this version is already in the registry; a release version cannot be replaced" >&2 ;;
  *) echo "hint: check that $registry is the Maven registry of $host: $expected" >&2 ;;
esac
exit 1
