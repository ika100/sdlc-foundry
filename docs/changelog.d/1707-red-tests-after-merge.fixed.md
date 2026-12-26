**A merged ship no longer stays open at `red-tests` when the local feature branch is gone (#1707).** The unit check fell back to `HEAD` and found no acceptance-test commit. It now falls back to the remote feature branch and counts the unit done once the PR is merged.
Caused by: unknown
