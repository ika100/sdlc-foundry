#!/usr/bin/env bash
# The cheap CI checks, locally: for contributors without CI minutes and for a quick check before pushing.
#   scripts/ci-local.sh          fast checks; the cplat tests the branch's change can affect (spec 212)
#   scripts/ci-local.sh --full   every cplat test, as CI runs them
#   scripts/ci-local.sh --render also render every template (needs copier: uv tool install copier)
#   scripts/ci-local.sh --site   also build the documentation site (needs node 24: cd site && npm ci first time)
# The flags combine in any order. The cluster test (tests/e2e/run.sh) and the per-template smoke jobs (devbox, Docker,
# Maven, pnpm) stay in CI.
set -euo pipefail
cd "$(dirname "$0")/.."
if [ -z "${TEST_FAST_WORKERS:-}" ] && [ -z "${CI:-}" ]; then   # #1954: a run outside cplat quiet takes its share of the workers too
  exec python3 scripts/claim-workers.py bash scripts/ci-local.sh "$@"
fi

full=0 site=0 render=0
for arg in "$@"; do
  case "$arg" in
    --full) full=1 ;;
    --site) site=1 ;;
    --render) render=1 ;;
    *) echo "usage: scripts/ci-local.sh [--full] [--site] [--render]" >&2; exit 2 ;;
  esac
done

step() { printf '\n==> %s\n' "$*"; }

step "manifest JSON and plugin versions"
jq -e . .claude-plugin/marketplace.json > /dev/null
for plugin in plugins/*/; do
  name=$(basename "$plugin")
  have=$(jq -r .version "${plugin}.claude-plugin/plugin.json")
  want=$(jq -r ".plugins[] | select(.name == \"$name\") | .version" .claude-plugin/marketplace.json)
  [ "$have" = "$want" ] || { echo "version mismatch for $name: plugin.json=$have marketplace.json=$want" >&2; exit 1; }
done
echo "OK: plugin manifests match the marketplace"
python3 scripts/check-plugin-deps.py

step "shape registry, templates, plugins, descriptions"
bash scripts/uv-script.sh scripts/shapes.py check

step "GitHub Actions pinned by SHA, workflows have permissions"
python3 scripts/pin-actions.py --check

step "relative Markdown links"
python3 scripts/check-links.py

step "the platform's allowlist holds the library template's rules (spec 171)"
python3 scripts/check-settings.py

step "every prompt rule is classified, reasoned and marked (spec 168)"
bash scripts/uv-script.sh scripts/cplat/cplat.py platform rules check
step "user docs name only things that exist (spec 161)"
uv run --with-requirements requirements-test.txt python scripts/check-docs.py

step "no \"\$\$\" in a pod command of the e2e scripts (#323)"
python3 scripts/check-e2e-probes.py

step "no fixed sleep in a cplat test (spec 178)"
python3 scripts/check-test-sleeps.py

step "license and copyright metadata (REUSE)"
uvx --quiet --from "reuse[charset-normalizer]" reuse lint | tail -3

step "pull request title and spec rule (skipped without a pull request)"
python3 scripts/check-pr-local.py

step "lint of the templates this branch changes (spec 184)"
uv run scripts/template-lint.py --changed

if [ "$full" -eq 1 ]; then
  step "cplat tests, all of them (Kyverno CLI tests skip without the kyverno binary)"
  selection=$(python3 scripts/testselect.py args --full)
else
  step "cplat tests the change can affect (spec 212; --full runs all; Kyverno CLI tests skip without the kyverno binary)"
  selection=$(python3 scripts/testselect.py args)
fi
# shellcheck disable=SC2086  # the selection is one or two pytest arguments without spaces
uv run --with-requirements requirements-test.txt pytest tests/cplat -q -n "${TEST_FAST_WORKERS:-auto}" $selection

if [ "$site" -eq 1 ]; then
  step "documentation site (unit tests + build with link validation)"
  (cd site && { [ -d node_modules ] || npm ci --ignore-scripts; } && npm test && npm run build)
fi

if [ "$render" -eq 1 ]; then
  step "render every template"
  tmp=$(mktemp -d)
  trap 'rm -rf "$tmp"' EXIT
  for t in service-python library-python service-java library-java service-go service-typescript library-typescript service-dotnet library-dotnet web-nextjs system; do
    copier copy "./templates/$t" "$tmp/$t" --defaults --trust --skip-tasks --data project_name="check-$t" > /dev/null
    echo "rendered $t"
  done
fi
printf '\nOK: local CI checks passed\n'
