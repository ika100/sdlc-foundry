**cplat finds the local cluster that runs a system (#1691).** Since 6.0.0 the local cluster is named after the cluster repo, but the ship, the smoke tests, `/instance:secret` and the local URLs still looked for `k3d-<system>-local`. They now take the local cluster whose Argo CD holds the system, and never guess when several fit.
Caused by: #1522
