**`cplat system wait` waits out Argo CD's health error on a new CloudNativePG `Cluster` that has no status yet (#1489).** Right
after the first sync, Argo CD's health check for the `Cluster` failed with the `ComparisonError` "attempt to index a non-table
object(nil) with key 'phaseReason'" until the operator wrote the status, and the wait ended `RED:` at once. A health-script error
on a resource without a status now waits like `Progressing` and turns `RED:` only if it lasts five minutes (or until the timeout,
when that comes first); every other `ComparisonError` without a network cause is still `RED:` at once.
Caused by: unknown
