The landing check no longer calls a test lost that `main` gained after the branch was cut: it compares with the merge base of the branch and `origin/main`, so a branch that removed no test is not stopped (#1843).
Caused by: #1525
