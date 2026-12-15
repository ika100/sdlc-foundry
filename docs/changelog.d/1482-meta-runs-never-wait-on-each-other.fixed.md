**Two quick PR edits no longer deadlock the platform CI (#1482).** Two `edited` (or label) events on the same head
started two meta runs in one concurrency group without cancel-in-progress: the second queued behind the first, and the
first one's ci-success took that queued run with no jobs for the commit's full run and waited on it until its 150-minute
timeout. A newer meta run now cancels the older one of its commit (`cplat pr wait` counts the newest run that was not
cancelled), and a meta run is named `meta (<action>): <title>`, so `scripts/ci-meta-success.py` never takes a queued
meta run for the full run.
Caused by: #1474
