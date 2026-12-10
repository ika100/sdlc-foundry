**`cplat system release wait` says whether each follow-up PR is merged, and shows the tag image job by its id (#1384).** The result
table showed only the follow-up PR's URL, although the release driver had already merged it, so the coordinator told the person the
PRs were still open; the "Tag image job" cell cut the job's name inside its own parentheses. The driver now records the follow-up PR's
state, the table shows `#6 merged` or `#6 open: <why> <url>` (one `gh pr view` only when no state is recorded), and the job cell shows
the job id, for example `release-image`.
Caused by: #1281
