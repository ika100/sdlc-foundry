**The merged-PR comment works on a GitHub Enterprise host, and cplat reads PR and run links on any host (#1358).** After a
merge on a GitHub Enterprise host, `cplat spec land` and `cplat pr wait --merge` printed `note: issue comment skipped: #<pr>
pr-merged: 'NoneType' object has no attribute 'group'` on every merge, also when the PR closed no issue, and never posted the
comment: the repository was read from the PR URL with a github.com-only pattern. It is now read on any host, the comment reaches
that host, a PR that closes no issue prints nothing, and a PR that cannot be read is named `PR <n>`, not like an issue. The other
places that read owner/name from a PR, run or remote URL (ship, e2e gate, status, smoke, update, adopt, budget, tokens, journey
timeline, console) and the remaining links to a consumer repo (pull requests, issues, releases, console) use the real host too.
Caused by: unknown
