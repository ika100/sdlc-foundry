**cplat works with a repo whose origin is on a GitHub Enterprise host (#1338, #1348).** `cplat next` asked
`gh api repos/<name>/…` and `gh issue list -R <name>` with the repo name alone, so the spec, answer and triage sources were
reported unavailable; `cplat component new` and other commands printed `https://github.com/<owner>/<name>` links for a repo that
lives elsewhere. cplat now reads the host and owner/name from origin (`git@host:owner/name.git` or `https://host/owner/name.git`),
`cplat next` points gh at that host (GH_HOST, unless already set), and the links to the repo, its pull requests, runs, releases and
specs use the real host.
Caused by: unknown
