**`cplat pr wait --merge` ends as merged when GitHub merged the pull request during the wait (#1488).** A pull request that
GitHub's auto-merge (or a person) merged while its checks ran was behind `main` by its own squash commit, so the wait merged
`main` into the merged branch, pushed it and failed with "GitHub does not show the pushed head … run the land again". The land now
reads the pull request's state before it updates or merges the branch: a merged pull request ends the wait as merged (exit 0, with
its merge commit), and nothing is pushed to its branch.
Caused by: unknown
