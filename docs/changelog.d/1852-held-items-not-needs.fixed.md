**An item put on hold with `cplat dispatch skip` is no longer listed under "needs you" (#1852).** An escalated run of a skipped item stayed in `cplat dispatch status`, `cplat dispatch inbox` and the notices for unanswered needs, although the item was decided and listed under `held`. `needs` now leaves such an escalation out until `cplat dispatch resume <item>`; escalations of items that are not skipped are listed as before.

Caused by: unknown
