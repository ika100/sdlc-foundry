**`cplat system wait` waits longer for a restored database copy that is still starting (#1706).** The 60 s grace for a CloudNativePG Cluster that is Degraded while its app is Synced was too short: a copy with three instances needed 86 s to become healthy and the wait ended RED. The grace is now 300 s (`DEGRADED_GRACE`); any other Degraded resource is still RED at once.
Caused by: #1729
