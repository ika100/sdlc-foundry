**A ship's land takes `main` in for a PR that conflicts before the land starts (#1648).** GitHub starts no `pull_request` run for a conflicting PR, and when `mergeable` still read `UNKNOWN` the land's check wait ended in `NoChecks` and escalated instead of regenerating generated files or sending the paths it cannot settle back to the build (spec 266). The land now checks the conflict locally in that case and takes `main` in as for any conflict; `cplat pr wait` outside a ship keeps its message.

Caused by: #1568
