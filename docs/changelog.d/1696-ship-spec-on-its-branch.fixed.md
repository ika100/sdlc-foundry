**`system ship` finds a repo spec on its branch and no longer shows a dead session as running (#1696).** A component checkout that was back on `main` made `system ship next` and `component ship start` fail with "no single spec matches", crashed the driver and escalated it as `environment`. Both now look for the spec on its `feature/<id>` branch and switch to it; a spec that is still not found escalates that repo with the reason, and a repo whose session has ended shows `session ended` instead of `running`.

Caused by: unknown
