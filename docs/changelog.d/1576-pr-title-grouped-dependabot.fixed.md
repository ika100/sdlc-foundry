**The `pr-title` check no longer fails grouped Dependabot PRs (#1576).** In every template's CI, a PR opened by `dependabot[bot]` still needs a Conventional Commits type, but its subject may run past 72 characters, which grouped update titles do.

Caused by: none
