**Two quick PR edits no longer deadlock the platform CI (#1482).** Two `edited` (or label) events on the same head
started two meta runs in one concurrency group: the second waited behind the first, and the first one's ci-success took
that pending run with no jobs for the commit's full run and waited on it until its 150-minute timeout. A meta run is now
named `meta (<action>): <title>` from the moment it is queued, and `scripts/ci-meta-success.py` never takes a run so
named for the full run; a newer meta run also cancels the older one of its commit (its ci-success still finishes, and
`cplat pr wait` counts the newest run that was not cancelled).
Caused by: #1474
