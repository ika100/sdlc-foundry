**`cplat system wait` no longer turns RED while a restored database copy is still starting (#1706).** An app whose only Degraded resource is a CloudNativePG Cluster now waits 60 s (`DEGRADED_GRACE`) before it is RED; any other Degraded resource is RED at once as before.
Caused by: unknown
