**The rendered pull secret passes the cluster repo's own secrets scan (#1684).** The scan took three field names in `rendered/operators/pull-secret.yaml` for credentials. The render now writes the scan's allow comment on those lines.
Caused by: #1485
