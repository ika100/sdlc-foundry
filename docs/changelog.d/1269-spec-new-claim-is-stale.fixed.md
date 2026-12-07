The dispatcher no longer holds a spec as `claimed` because `cplat spec new --tracks` claimed its issue for `feature/<spec>`: a session claim on the spec's own branch with no open pull request and no worktree is stale, so specs made at triage are built once approved (#1269).
Caused by: unknown
