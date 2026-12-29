**Unattended runs now refuse raw cluster writes (#1769).**

- Unattended sessions refuse raw `kubectl` and `helm` writes (`kubectl apply`, `delete`, `patch`, `exec`, `rollout restart`; `helm install`, `upgrade`, `uninstall`, `delete`, `rollback`), on every cluster including the local one, and also with `--dry-run`.
- Reads and the `cplat` and `devbox` cluster commands still run.
- The startup check of the refused rules covers the new rules (see the [guide](../run-gates.md)).
