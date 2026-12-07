**A `--no-merge` ship keeps its setting in every unit session (#1302).** A unit session's `ship start --unit` did not repeat `--no-merge`, so a run whose state was created there merged-by-default and `ship land` escalated at a green PR. The supervisor now sets `CPLAT_NO_MERGE=1` for the unit sessions of a `--no-merge` run, and `ship start` reads it, so the run ends green and unmerged without an escalation.

Caused by: unknown
