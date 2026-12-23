`bootstrap` and `cluster-down` no longer report a rare false `unknown cluster` for a cluster that is in the list: `grep -q` ended the pipe early and `pipefail` failed the writer (SIGPIPE). They now read the list from a here-string (#1548).
Caused by: unknown
