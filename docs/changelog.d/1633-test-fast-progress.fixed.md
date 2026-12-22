`cplat quiet test-fast` no longer stops a slow run that still progresses (#1633): the pytest workers are the CPUs shared by the test-fast runs active now (at least 4), a run detached by `cplat headless` is cut off when no test ended for 10 minutes (3 h ceiling) instead of after a flat hour, the platform's own test runs have the 3-minute hung-test watch, and a give-up names the worker count and tests per minute.

Caused by: unknown
